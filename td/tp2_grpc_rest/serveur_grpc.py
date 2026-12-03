"""TP2 — Serveur gRPC du service des cotisations.

Lancement : python serveur_grpc.py [--port 50051]
"""

from __future__ import annotations

import argparse
import queue
from collections.abc import Iterator
from concurrent import futures

import grpc

import cotisations_pb2 as pb
import cotisations_pb2_grpc as pb_grpc
from registre import Cotisation, Registre

PORT_PAR_DEFAUT = 50051


def vers_domaine(m: pb.Cotisation) -> Cotisation:
    return Cotisation(
        id=m.id, tontine=m.tontine, tour=m.tour, membre=m.membre,
        montant=m.montant, collecteur=m.collecteur, saisie_le=m.saisie_le,
    )


def vers_message(c: Cotisation) -> pb.Cotisation:
    return pb.Cotisation(
        id=c.id, tontine=c.tontine, tour=c.tour, membre=c.membre,
        montant=c.montant, collecteur=c.collecteur, saisie_le=c.saisie_le,
    )


class ServiceCotisations(pb_grpc.CotisationsServicer):
    """Implémentation du service : traduit les messages Protobuf vers le registre."""

    def __init__(self, registre: Registre) -> None:
        self.registre = registre

    def Enregistrer(self, requete: pb.Cotisation, contexte: grpc.ServicerContext) -> pb.Accuse:
        if not requete.id:
            contexte.abort(grpc.StatusCode.INVALID_ARGUMENT, "identifiant manquant")
        try:
            doublon, solde = self.registre.enregistrer(vers_domaine(requete))
        except ValueError as e:  # MontantInvalide ou ConflitIdentifiant
            contexte.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        return pb.Accuse(id=requete.id, doublon=doublon, solde_tour=solde)

    def Solde(self, requete: pb.Tour, contexte: grpc.ServicerContext) -> pb.SoldeTour:
        solde, nombre = self.registre.solde(requete.tontine, requete.tour)
        return pb.SoldeTour(
            tontine=requete.tontine, tour=requete.tour, solde=solde, nb_cotisations=nombre
        )

    def Suivre(self, requete: pb.Tour, contexte: grpc.ServicerContext) -> Iterator[pb.Cotisation]:
        """Flux serveur : envoie chaque nouvelle cotisation du tour tant que le client écoute."""
        file = self.registre.abonner(requete.tontine, requete.tour)
        contexte.add_callback(lambda: self.registre.desabonner(requete.tontine, requete.tour, file))
        while contexte.is_active():
            try:
                c = file.get(timeout=0.5)  # se réveille régulièrement pour voir si le client est parti
            except queue.Empty:
                continue
            yield vers_message(c)


def demarrer(
    registre: Registre | None = None, adresse: str = f"localhost:{PORT_PAR_DEFAUT}"
) -> tuple[grpc.Server, int]:
    """Démarre le serveur (non bloquant) ; renvoie (serveur, port effectif).

    Avec le port 0, le système choisit un port libre (utile pour les tests).
    """
    serveur = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    pb_grpc.add_CotisationsServicer_to_server(ServiceCotisations(registre or Registre()), serveur)
    port = serveur.add_insecure_port(adresse)  # insecure : acceptable au laboratoire seulement
    serveur.start()
    return serveur, port


def main() -> None:
    parser = argparse.ArgumentParser(description="Serveur gRPC des cotisations (TP2)")
    parser.add_argument("--port", type=int, default=PORT_PAR_DEFAUT)
    args = parser.parse_args()
    serveur, port = demarrer(adresse=f"localhost:{args.port}")
    print(f"Serveur gRPC à l'écoute sur localhost:{port} (Ctrl+C pour arrêter)")
    try:
        serveur.wait_for_termination()
    except KeyboardInterrupt:
        serveur.stop(grace=1)


if __name__ == "__main__":
    main()
