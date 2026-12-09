"""TP3 — Abonné : l'application d'un membre qui reçoit ses notifications.

Lancement :
    python abonne.py femmes-zogbo M07                 # session persistante (clean_session=False)
    python abonne.py femmes-zogbo M07 --clean         # session non persistante
    python abonne.py femmes-zogbo TDB --filtre "tontinet/femmes-zogbo/#"   # question 3

L'abonné s'abonne à ses accusés de cotisation et aux bénéficiaires de tous les tours (joker +).
Il se réabonne à chaque (re)connexion et ignore un ``event_id`` déjà reçu (QoS 1 : doublons
possibles).
"""

from __future__ import annotations

import argparse
import sys
import threading
from collections.abc import Callable
from typing import Any

import paho.mqtt.client as mqtt

from sujets import QOS, decoder, filtre_beneficiaires, sujet_cotisations

Recu = tuple[str, dict[str, Any], bool]  # (sujet, message, retenu)


class Abonne:
    def __init__(
        self,
        tontine: str,
        membre: str,
        hote: str = "localhost",
        port: int = 1883,
        persistant: bool = True,
        filtres: list[str] | None = None,
        sur_message: Callable[[Recu], None] | None = None,
    ) -> None:
        self.filtres = filtres or [sujet_cotisations(tontine, membre),
                                   filtre_beneficiaires(tontine)]
        self.recus: list[Recu] = []
        self._vus: set[str] = set()
        self._sur_message = sur_message
        self._verrou = threading.Lock()
        self.connecte = threading.Event()
        # Même client_id à chaque lancement : le courtier retrouve ainsi la session.
        self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"app-{membre}",
                                   clean_session=not persistant)
        self._client.username_pw_set(f"app-{membre}")  # client identifié (voir courtier.py)
        self._client.on_connect = self._a_la_connexion
        self._client.on_message = self._a_la_reception
        self._hote, self._port = hote, port

    def _a_la_connexion(self, client: mqtt.Client, _u: Any, _f: Any, code: Any, _p: Any) -> None:
        if code.is_failure:
            return
        # Se réabonner à chaque (re)connexion ; QoS 1 pour que le courtier garde les messages.
        client.subscribe([(f, QOS) for f in self.filtres])
        self.connecte.set()

    def _a_la_reception(self, _c: mqtt.Client, _u: Any, msg: mqtt.MQTTMessage) -> None:
        # Ne garder que ce qui correspond à nos filtres : amqtt 0.12 envoie à la connexion les
        # messages retenus des abonnements des *autres* clients.
        if not any(mqtt.topic_matches_sub(f, msg.topic) for f in self.filtres):
            return
        message = decoder(msg.payload)
        with self._verrou:
            event_id = message.get("event_id")
            if event_id in self._vus:
                return  # doublon QoS 1 : déjà traité
            if event_id:
                self._vus.add(event_id)
            recu = (msg.topic, message, bool(msg.retain))
            self.recus.append(recu)
        if self._sur_message:
            self._sur_message(recu)

    def demarrer(self, delai: float = 5.0) -> Abonne:
        self._client.connect(self._hote, self._port)
        self._client.loop_start()
        if not self.connecte.wait(delai):
            raise TimeoutError("connexion au courtier impossible")
        return self

    def arreter(self) -> None:
        self._client.disconnect()  # envoie DISCONNECT avant d'arrêter la boucle réseau
        self._client.loop_stop()


def afficher(recu: Recu) -> None:
    sujet, message, retenu = recu
    print(f"reçu  {sujet}{'  (retenu)' if retenu else ''}  {message}", flush=True)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Abonné MQTT d'un membre TontiNet")
    p.add_argument("tontine")
    p.add_argument("membre")
    p.add_argument("--hote", default="localhost")
    p.add_argument("--port", type=int, default=1883)
    p.add_argument("--clean", action="store_true", help="session non persistante")
    p.add_argument("--filtre", action="append", help="filtre à utiliser à la place des sujets")
    a = p.parse_args()

    abonne = Abonne(a.tontine, a.membre, a.hote, a.port, persistant=not a.clean,
                    filtres=a.filtre, sur_message=afficher)
    abonne.demarrer()
    session = "non persistante" if a.clean else "persistante"
    print(f"abonné app-{a.membre} (session {session}) à : {', '.join(abonne.filtres)}")
    print("Ctrl+C pour arrêter", flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        abonne.arreter()


if __name__ == "__main__":
    main()
