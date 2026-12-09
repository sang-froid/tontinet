"""TP3 — Notifieur : publie les accusés de cotisation et le bénéficiaire d'un tour (RG6).

Lancement (démonstration de la question 1) :
    python notifieur.py                       # tontine femmes-zogbo, membre M07, tour 3
    python notifieur.py --port 1884 --membre M03

Chaque publication est en QoS 1 : ``publier`` attend l'accusé du courtier (PUBACK).
"""

from __future__ import annotations

import argparse
import sys
import uuid
from typing import Any, Protocol

import paho.mqtt.client as mqtt

from sujets import (
    QOS,
    encoder,
    message_beneficiaire,
    message_cotisation,
    sujet_beneficiaire,
    sujet_cotisations,
)


class CotisationLike(Protocol):
    id: str
    tontine: str
    membre: str
    montant: int


class Notifieur:
    """Client MQTT de publication, partagé par le serveur REST (question 4)."""

    def __init__(self, hote: str = "localhost", port: int = 1883, delai: float = 5.0) -> None:
        self.delai = delai
        self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                   client_id=f"notifieur-{uuid.uuid4().hex[:8]}")
        self._client.username_pw_set("notifieur")
        self._client.connect(hote, port)
        self._client.loop_start()  # thread réseau : envois, PUBACK, reconnexions

    def publier(self, sujet: str, message: dict[str, Any], retenu: bool = False) -> None:
        info = self._client.publish(sujet, encoder(message), qos=QOS, retain=retenu)
        info.wait_for_publish(timeout=self.delai)  # QoS 1 : attend le PUBACK
        if not info.is_published():
            raise TimeoutError(f"pas d'accusé du courtier pour {sujet}")

    def cotisation_enregistree(self, c: CotisationLike, solde_tour: int) -> dict[str, Any]:
        """Accusé envoyé au membre : un événement, donc non retenu."""
        message = message_cotisation(c.id, c.montant, solde_tour)
        self.publier(sujet_cotisations(c.tontine, c.membre), message, retenu=False)
        return message

    def beneficiaire_designe(self, tontine: str, tour: int, membre: str) -> dict[str, Any]:
        """Bénéficiaire du tour : un état, donc retenu pour les futurs abonnés."""
        message = message_beneficiaire(membre)
        self.publier(sujet_beneficiaire(tontine, tour), message, retenu=True)
        return message

    def fermer(self) -> None:
        self._client.disconnect()  # envoie DISCONNECT avant d'arrêter la boucle réseau
        self._client.loop_stop()


class _Demo:
    """Cotisation de démonstration (mêmes champs que celle du TP2)."""

    def __init__(self, tontine: str, membre: str, montant: int) -> None:
        self.id = str(uuid.uuid4())
        self.tontine, self.membre, self.montant = tontine, membre, montant


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Publie un accusé de cotisation et un bénéficiaire")
    p.add_argument("--hote", default="localhost")
    p.add_argument("--port", type=int, default=1883)
    p.add_argument("--tontine", default="femmes-zogbo")
    p.add_argument("--membre", default="M07")
    p.add_argument("--tour", type=int, default=3)
    p.add_argument("--montant", type=int, default=2000)
    a = p.parse_args()

    notifieur = Notifieur(a.hote, a.port)
    try:
        c = _Demo(a.tontine, a.membre, a.montant)
        m = notifieur.cotisation_enregistree(c, solde_tour=a.montant)
        print(f"publié  {sujet_cotisations(a.tontine, a.membre)}  {m}")
        m = notifieur.beneficiaire_designe(a.tontine, a.tour, a.membre)
        print(f"publié  {sujet_beneficiaire(a.tontine, a.tour)}  (retenu)  {m}")
    finally:
        notifieur.fermer()


if __name__ == "__main__":
    main()
