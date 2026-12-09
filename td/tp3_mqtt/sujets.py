"""TP3 — Sujets MQTT et contenu des messages (contrat du dossier de conception J1, tableau MQTT).

| Sujet                                | QoS | Retenu | Pourquoi                             |
| ------------------------------------ | --- | ------ | ------------------------------------ |
| tontinet/{t}/membres/{m}/cotisations | 1   | non    | un accusé par cotisation (événement) |
| tontinet/{t}/tours/{n}/beneficiaire  | 1   | oui    | un état : le dernier fait foi        |

RG7 : les sujets et les messages ne portent que des identifiants opaques (M07, femmes-zogbo),
jamais de nom ni de numéro de téléphone. Chaque message a un ``event_id`` unique : en QoS 1 un
message peut arriver deux fois, l'abonné ignore un ``event_id`` déjà reçu.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

QOS = 1


def sujet_cotisations(tontine: str, membre: str) -> str:
    return f"tontinet/{tontine}/membres/{membre}/cotisations"


def sujet_beneficiaire(tontine: str, tour: int) -> str:
    return f"tontinet/{tontine}/tours/{tour}/beneficiaire"


def filtre_beneficiaires(tontine: str) -> str:
    """Joker + : un niveau quelconque (tous les tours)."""
    return f"tontinet/{tontine}/tours/+/beneficiaire"


def filtre_tontine(tontine: str) -> str:
    """Joker # : tous les niveaux suivants (tableau de bord)."""
    return f"tontinet/{tontine}/#"


def message_cotisation(cotisation_id: str, montant: int, solde_tour: int) -> dict[str, Any]:
    return {"event_id": str(uuid.uuid4()), "cotisation_id": cotisation_id,
            "montant": montant, "solde_tour": solde_tour}


def message_beneficiaire(membre: str) -> dict[str, Any]:
    return {"event_id": str(uuid.uuid4()), "membre": membre}


def encoder(message: dict[str, Any]) -> bytes:
    return json.dumps(message, ensure_ascii=False).encode()


def decoder(charge: bytes) -> dict[str, Any]:
    valeur: dict[str, Any] = json.loads(charge.decode())
    return valeur
