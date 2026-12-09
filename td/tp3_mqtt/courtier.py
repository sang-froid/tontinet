"""TP3 — Courtier MQTT de secours en Python (amqtt), quand Docker et Mosquitto sont absents.

Lancement : python courtier.py            (écoute sur localhost:1883)
            python courtier.py --port 1884

Avec Docker, préférer Mosquitto : docker compose up -d (voir docker-compose.yml).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import threading
from typing import Any

from amqtt.broker import Broker


def configuration(port: int) -> dict[str, Any]:
    return {
        "listeners": {"default": {"type": "tcp", "bind": f"127.0.0.1:{port}"}},
        "plugins": {
            # allow_anonymous=False : tout client qui donne un nom d'utilisateur est accepté (sans
            # mot de passe en TP). amqtt ne garde aucun message hors connexion pour un client
            # anonyme, même en session persistante ; Mosquitto, lui, les garde dans les deux cas.
            "amqtt.plugins.authentication.AnonymousAuthPlugin": {"allow_anonymous": False},
        },
    }


class CourtierEnFond:
    """Courtier amqtt dans un thread : utilisé par les tests et par ``lancer.py``."""

    def __init__(self, port: int = 1883) -> None:
        self.port = port
        self._boucle = asyncio.new_event_loop()
        self._pret = threading.Event()
        self._broker: Broker | None = None
        self._thread = threading.Thread(target=self._executer, daemon=True)

    def _executer(self) -> None:
        asyncio.set_event_loop(self._boucle)

        async def demarrer() -> None:
            self._broker = Broker(configuration(self.port))
            await self._broker.start()

        self._boucle.run_until_complete(demarrer())
        self._pret.set()
        self._boucle.run_forever()

    def demarrer(self, delai: float = 10.0) -> CourtierEnFond:
        self._thread.start()
        if not self._pret.wait(delai):
            raise RuntimeError("le courtier n'a pas démarré")
        return self

    def arreter(self) -> None:
        if self._broker is not None:
            asyncio.run_coroutine_threadsafe(self._broker.shutdown(), self._boucle).result(10)
        self._boucle.call_soon_threadsafe(self._boucle.stop)
        self._thread.join(10)


def main() -> None:
    parser = argparse.ArgumentParser(description="Courtier MQTT de secours (amqtt)")
    parser.add_argument("--port", type=int, default=1883)
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)
    courtier = CourtierEnFond(args.port).demarrer()
    print(f"Courtier MQTT (amqtt) sur localhost:{args.port} — Ctrl+C pour arrêter")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        courtier.arreter()


if __name__ == "__main__":
    main()
