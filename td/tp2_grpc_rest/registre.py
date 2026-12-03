"""TP2 — Registre des cotisations, partagé par le serveur gRPC et l'API REST.

Règle d'idempotence (le cœur du TP) :
- identifiant inconnu            -> on enregistre, doublon = False ;
- même identifiant, même contenu -> réémission : doublon = True, solde inchangé ;
- même identifiant, autre contenu -> erreur (ConflitIdentifiant).
"""

from __future__ import annotations

import queue
import threading
from collections import defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class Cotisation:
    id: str
    tontine: str
    tour: int
    membre: str
    montant: int
    collecteur: str = ""
    saisie_le: str = ""


class MontantInvalide(ValueError):
    """Le montant d'une cotisation doit être strictement positif."""


class ConflitIdentifiant(ValueError):
    """L'identifiant existe déjà avec un contenu différent."""


class Registre:
    """Registre en mémoire, sûr en accès concurrent (le serveur gRPC utilise un pool de threads)."""

    def __init__(self) -> None:
        self._verrou = threading.Lock()
        self._cotisations: dict[str, Cotisation] = {}
        self._soldes: dict[tuple[str, int], int] = defaultdict(int)
        self._nombres: dict[tuple[str, int], int] = defaultdict(int)
        self._abonnes: dict[tuple[str, int], list[queue.Queue[Cotisation]]] = defaultdict(list)

    def enregistrer(self, c: Cotisation) -> tuple[bool, int]:
        """Enregistre la cotisation ; renvoie (doublon, solde du tour)."""
        if c.montant <= 0:
            raise MontantInvalide(f"montant invalide : {c.montant} (doit être > 0)")
        cle = (c.tontine, c.tour)
        with self._verrou:
            existante = self._cotisations.get(c.id)
            if existante is not None:
                if existante == c:
                    return True, self._soldes[(existante.tontine, existante.tour)]
                raise ConflitIdentifiant(f"identifiant {c.id} déjà utilisé avec un contenu différent")
            self._cotisations[c.id] = c
            self._soldes[cle] += c.montant
            self._nombres[cle] += 1
            solde = self._soldes[cle]
            abonnes = list(self._abonnes[cle])
        # Notification hors verrou : une file pleine ou lente ne bloque pas les écritures.
        for file in abonnes:
            file.put(c)
        return False, solde

    def solde(self, tontine: str, tour: int) -> tuple[int, int]:
        """Renvoie (solde, nombre de cotisations) du tour ; (0, 0) si le tour est inconnu."""
        with self._verrou:
            return self._soldes.get((tontine, tour), 0), self._nombres.get((tontine, tour), 0)

    def abonner(self, tontine: str, tour: int) -> queue.Queue[Cotisation]:
        """Renvoie une file qui recevra chaque nouvelle cotisation (non doublon) du tour."""
        file: queue.Queue[Cotisation] = queue.Queue()
        with self._verrou:
            self._abonnes[(tontine, tour)].append(file)
        return file

    def desabonner(self, tontine: str, tour: int, file: queue.Queue[Cotisation]) -> None:
        with self._verrou:
            abonnes = self._abonnes.get((tontine, tour), [])
            if file in abonnes:
                abonnes.remove(file)
