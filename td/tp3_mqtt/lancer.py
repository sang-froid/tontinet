"""TP3 — Lance l'API REST du TP2 avec les notifications MQTT (question 4).

Lancement :
    python lancer.py               # courtier déjà démarré (Mosquitto ou python courtier.py)
    python lancer.py --courtier    # démarre aussi le courtier amqtt dans le même processus

Puis : http://localhost:8000/docs, et dans un autre terminal : python abonne.py femmes-zogbo M07
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import uvicorn

from courtier import CourtierEnFond
from notifieur import Notifieur

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tp2_grpc_rest"))
from api_rest import creer_app  # noqa: E402
from registre import Registre  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser(description="API REST du TP2 + notifications MQTT")
    p.add_argument("--courtier", action="store_true", help="démarrer le courtier amqtt")
    p.add_argument("--port-mqtt", type=int, default=1883)
    p.add_argument("--port-rest", type=int, default=8000)
    a = p.parse_args()

    courtier = CourtierEnFond(a.port_mqtt).demarrer() if a.courtier else None
    notifieur = Notifieur(port=a.port_mqtt)
    print(f"MQTT : localhost:{a.port_mqtt}   REST : http://localhost:{a.port_rest}/docs")
    try:
        uvicorn.run(creer_app(Registre(), notifieur), host="localhost", port=a.port_rest)
    finally:
        notifieur.fermer()
        if courtier:
            courtier.arreter()


if __name__ == "__main__":
    main()
