"""TP2 — Client gRPC de démonstration.

Lancement (serveur déjà démarré) : python client_grpc.py [--adresse localhost:50051]

Montre : enregistrement, réémission reconnue comme doublon, lecture du solde,
puis les erreurs INVALID_ARGUMENT. Chaque appel porte un délai d'attente de 2 s.
"""

from __future__ import annotations

import argparse
import uuid
from datetime import UTC, datetime

import grpc

import cotisations_pb2 as pb
import cotisations_pb2_grpc as pb_grpc

DELAI = 2  # secondes : toujours fixer un délai d'attente


def main() -> None:
    parser = argparse.ArgumentParser(description="Client gRPC des cotisations (TP2)")
    parser.add_argument("--adresse", default="localhost:50051")
    args = parser.parse_args()

    with grpc.insecure_channel(args.adresse) as canal:
        souche = pb_grpc.CotisationsStub(canal)

        c = pb.Cotisation(
            id=str(uuid.uuid4()), tontine="femmes-zogbo", tour=3, membre="M07",
            montant=2000, collecteur="C1",
            saisie_le=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )

        accuse = souche.Enregistrer(c, timeout=DELAI)
        print(f"1re émission  : doublon={accuse.doublon}, solde_tour={accuse.solde_tour}")

        # Réémission identique (comme après une réponse perdue) : aucun double comptage.
        accuse = souche.Enregistrer(c, timeout=DELAI)
        print(f"Réémission    : doublon={accuse.doublon}, solde_tour={accuse.solde_tour}")

        solde = souche.Solde(pb.Tour(tontine=c.tontine, tour=c.tour), timeout=DELAI)
        print(f"Solde du tour : {solde.solde} F CFA ({solde.nb_cotisations} cotisation(s))")

        erreurs = {
            "montant nul": pb.Cotisation(
                id=str(uuid.uuid4()), tontine=c.tontine, tour=c.tour, membre="M08", montant=0
            ),
            "même id, autre contenu": pb.Cotisation(
                id=c.id, tontine=c.tontine, tour=c.tour, membre=c.membre, montant=5000,
                collecteur=c.collecteur, saisie_le=c.saisie_le,
            ),
        }
        for cas, requete in erreurs.items():
            try:
                souche.Enregistrer(requete, timeout=DELAI)
                print(f"{cas} : accepté (inattendu)")
            except grpc.RpcError as e:
                print(f"{cas} : {e.code().name} — {e.details()}")


if __name__ == "__main__":
    main()
