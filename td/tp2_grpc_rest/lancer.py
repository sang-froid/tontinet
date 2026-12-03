"""TP2 — Lance gRPC (port 50051) et REST (port 8000) sur un même registre.

Une cotisation enregistrée en REST est ainsi visible en gRPC (Solde, Suivre) et inversement.
Lancement : python lancer.py
"""

from __future__ import annotations

import uvicorn

from api_rest import creer_app
from registre import Registre
from serveur_grpc import demarrer


def main() -> None:
    registre = Registre()
    serveur, port = demarrer(registre)
    print(f"gRPC : localhost:{port}   REST : http://localhost:8000/docs")
    try:
        uvicorn.run(creer_app(registre), host="localhost", port=8000)
    finally:
        serveur.stop(grace=1)


if __name__ == "__main__":
    main()
