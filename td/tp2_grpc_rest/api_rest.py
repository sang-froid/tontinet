"""TP2 — Le même registre exposé en REST (FastAPI).

Lancement : uvicorn api_rest:app --port 8000   puis documentation sur http://localhost:8000/docs

PUT plutôt que POST : l'identifiant est créé par le client (UUID du téléphone),
donc réémettre la même requête ne crée pas de doublon.
"""

from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from registre import Cotisation, ConflitIdentifiant, MontantInvalide, Registre


class CotisationIn(BaseModel):
    tontine: str = Field(min_length=1, examples=["femmes-zogbo"])
    tour: int = Field(ge=1, examples=[3])
    membre: str = Field(min_length=1, examples=["M07"])
    montant: int = Field(gt=0, description="En francs CFA", examples=[2000])
    collecteur: str = Field(default="", examples=["C1"])
    saisie_le: str = Field(default="", description="ISO 8601 UTC, indicatif",
                           examples=["2026-11-21T09:14:03Z"])


class Accuse(BaseModel):
    id: str
    doublon: bool
    solde_tour: int


class SoldeTour(BaseModel):
    tontine: str
    tour: int
    solde: int
    nb_cotisations: int


def creer_app(registre: Registre | None = None) -> FastAPI:
    """Fabrique l'application ; on peut lui passer un registre partagé (tests, lancer.py)."""
    registre = registre or Registre()
    app = FastAPI(title="TontiNet — service des cotisations (TP2)", version="0.1.0")
    app.state.registre = registre

    @app.put(
        "/cotisations/{id}",
        response_model=Accuse,
        responses={409: {"description": "Identifiant déjà utilisé avec un contenu différent"},
                   422: {"description": "Données invalides (montant <= 0, champ manquant…)"}},
    )
    def enregistrer(id: str, corps: CotisationIn) -> Accuse:
        try:
            doublon, solde = registre.enregistrer(Cotisation(id=id, **corps.model_dump()))
        except ConflitIdentifiant as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
        except MontantInvalide as e:  # normalement déjà refusé par la validation (gt=0)
            raise HTTPException(status_code=422, detail=str(e)) from e
        return Accuse(id=id, doublon=doublon, solde_tour=solde)

    @app.get("/tontines/{tontine}/tours/{tour}/solde", response_model=SoldeTour)
    def solde(tontine: str, tour: int) -> SoldeTour:
        montant, nombre = registre.solde(tontine, tour)
        return SoldeTour(tontine=tontine, tour=tour, solde=montant, nb_cotisations=nombre)

    return app


app = creer_app()
