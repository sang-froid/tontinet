"""TP2 — Le même registre exposé en REST (FastAPI).

Lancement : uvicorn api_rest:app --port 8000
Documentation interactive (Swagger UI) : http://localhost:8000/docs
Documentation en lecture (ReDoc)       : http://localhost:8000/redoc
Contrat OpenAPI brut                   : http://localhost:8000/openapi.json

PUT plutôt que POST : l'identifiant est créé par le client (UUID du téléphone),
donc réémettre la même requête ne crée pas de doublon.
"""

from __future__ import annotations

import logging
from typing import Annotated, Any, Protocol

from fastapi import FastAPI, HTTPException, Path
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from registre import ConflitIdentifiant, Cotisation, MontantInvalide, Registre

VERSION = "0.1.0"

journal = logging.getLogger("tontinet.api")


class Notifieur(Protocol):
    """Ce que l'API attend d'un notifieur (TP3 : ``td/tp3_mqtt/notifieur.py``)."""

    def cotisation_enregistree(self, c: Cotisation, solde_tour: int) -> Any: ...

DESCRIPTION = """
API REST du **service des cotisations TontiNet** (TP2, module 2 — communication entre
processus répartis). Elle expose le même registre que le service gRPC `Cotisations`.

## Idempotence des écritures

L'identifiant d'une cotisation est un **UUID créé sur le téléphone du collecteur**, d'où
l'usage de `PUT /cotisations/{id}` plutôt que `POST` :

| Situation | Réponse |
| --- | --- |
| Identifiant inconnu | `200`, `doublon: false`, le solde augmente |
| Même identifiant, **même contenu** (réémission) | `200`, `doublon: true`, solde inchangé |
| Même identifiant, **autre contenu** | `409 Conflict` |
| Données invalides (montant ≤ 0, tour < 1, champ manquant) | `422 Unprocessable Content` |

## Règles de réessai pour le client

- Erreur réseau, délai dépassé ou `5xx` : la requête a pu être traitée ou non.
  **Réémettre la même requête avec le même identifiant** ; c'est sans danger.
- `409` ou `422` : la requête est fautive. **Ne jamais réessayer** sans la corriger.

Montants entiers en **francs CFA** ; dates en ISO 8601 UTC (indicatives seulement).
"""

TAGS = [
    {"name": "Cotisations", "description": "Enregistrement idempotent des cotisations."},
    {"name": "Soldes", "description": "Lecture du solde d'un tour de tontine."},
]

EXEMPLE_ID = "7f3c2a9e-5b1d-4c8e-9a21-0d4e5f6a8b90"


class CotisationIn(BaseModel):
    """Corps de la requête : la cotisation, sans son identifiant (qui est dans l'URL)."""

    model_config = ConfigDict(json_schema_extra={"examples": [{
        "tontine": "femmes-zogbo", "tour": 3, "membre": "M07", "montant": 2000,
        "collecteur": "C1", "saisie_le": "2026-11-21T09:14:03Z",
    }]})

    tontine: str = Field(min_length=1, description="Identifiant de la tontine.")
    tour: int = Field(ge=1, description="Numéro du tour (à partir de 1).")
    membre: str = Field(min_length=1, description="Identifiant opaque du membre (jamais son nom).")
    montant: int = Field(gt=0, description="Montant en francs CFA, entier strictement positif.")
    collecteur: str = Field(default="", description="Identifiant du collecteur qui a saisi.")
    saisie_le: str = Field(
        default="", description="Date de saisie sur le téléphone (ISO 8601 UTC), indicative."
    )


class Accuse(BaseModel):
    """Accusé d'enregistrement."""

    id: str = Field(description="Identifiant de la cotisation.")
    doublon: bool = Field(
        description="`true` si la cotisation était déjà enregistrée à l'identique (réémission)."
    )
    solde_tour: int = Field(description="Solde du tour après l'opération, en francs CFA.")


class SoldeTour(BaseModel):
    """Solde d'un tour de tontine."""

    tontine: str
    tour: int
    solde: int = Field(description="Somme des cotisations du tour, en francs CFA.")
    nb_cotisations: int = Field(description="Nombre de cotisations distinctes du tour.")


class Erreur(BaseModel):
    """Erreur métier."""

    detail: str = Field(description="Explication lisible de l'erreur.")


def _exemples(**exemples: tuple[str, Any]) -> dict[str, Any]:
    """Construit le bloc `content` OpenAPI avec plusieurs exemples nommés."""
    return {"application/json": {"examples": {
        nom: {"summary": resume, "value": valeur} for nom, (resume, valeur) in exemples.items()
    }}}


REPONSES_PUT: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "Cotisation enregistrée, ou réémission reconnue comme doublon.",
        "content": _exemples(
            nouvelle=("Première émission",
                      {"id": EXEMPLE_ID, "doublon": False, "solde_tour": 14000}),
            doublon=("Réémission identique (réponse précédente perdue)",
                     {"id": EXEMPLE_ID, "doublon": True, "solde_tour": 14000}),
        ),
    },
    409: {
        "model": Erreur,
        "description": "L'identifiant existe déjà avec un contenu différent. Ne pas réessayer.",
        "content": _exemples(conflit=("Même id, autre montant", {
            "detail": f"identifiant {EXEMPLE_ID} déjà utilisé avec un contenu différent"})),
    },
    422: {"description": "Données invalides (montant ≤ 0, tour < 1, champ manquant…). "
                         "Ne pas réessayer sans corriger."},
}


def creer_app(registre: Registre | None = None, notifieur: Notifieur | None = None) -> FastAPI:
    """Fabrique l'application ; on peut lui passer un registre partagé (tests, lancer.py).

    TP3 : avec un ``notifieur``, chaque cotisation **nouvelle** (pas un doublon) déclenche une
    notification au membre (RG6). Un échec de notification ne fait pas échouer l'enregistrement.
    """
    registre = registre or Registre()
    app = FastAPI(
        title="TontiNet — service des cotisations (TP2)",
        version=VERSION,
        description=DESCRIPTION,
        openapi_tags=TAGS,
        swagger_ui_parameters={"docExpansion": "list", "defaultModelsExpandDepth": 0},
    )
    app.state.registre = registre
    app.state.notifieur = notifieur

    @app.get("/", include_in_schema=False)
    def accueil() -> RedirectResponse:
        return RedirectResponse(url="/docs")

    @app.put(
        "/cotisations/{id}",
        tags=["Cotisations"],
        summary="Enregistrer une cotisation (idempotent)",
        response_model=Accuse,
        responses=REPONSES_PUT,
    )
    def enregistrer(
        id: Annotated[str, Path(min_length=1, description="UUID de la cotisation, créé par le "
                                "téléphone. Le réutiliser à chaque réémission.",
                                examples=[EXEMPLE_ID])],
        corps: CotisationIn,
    ) -> Accuse:
        """Enregistre la cotisation `id`.

        Réémettre **exactement la même requête** (même identifiant, même contenu) ne la compte
        pas deux fois : la réponse vaut alors `doublon: true` et le solde est inchangé.
        """
        cotisation = Cotisation(id=id, **corps.model_dump())
        try:
            doublon, solde = registre.enregistrer(cotisation)
        except ConflitIdentifiant as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
        except MontantInvalide as e:  # normalement déjà refusé par la validation (gt=0)
            raise HTTPException(status_code=422, detail=str(e)) from e
        if notifieur is not None and not doublon:  # TP3, RG6 : notifier une seule fois
            try:
                notifieur.cotisation_enregistree(cotisation, solde)
            except Exception:  # noqa: BLE001 — la cotisation est enregistrée quoi qu'il arrive
                journal.warning("notification non envoyée pour la cotisation %s", id,
                                exc_info=True)
        return Accuse(id=id, doublon=doublon, solde_tour=solde)

    @app.get(
        "/tontines/{tontine}/tours/{tour}/solde",
        tags=["Soldes"],
        summary="Consulter le solde d'un tour",
        response_model=SoldeTour,
    )
    def solde(
        tontine: Annotated[str, Path(description="Identifiant de la tontine.",
                                     examples=["femmes-zogbo"])],
        tour: Annotated[int, Path(ge=1, description="Numéro du tour.", examples=[3])],
    ) -> SoldeTour:
        """Renvoie la somme et le nombre de cotisations du tour.

        Opération de lecture : sûre et idempotente, on peut la réessayer librement.
        Un tour sans cotisation renvoie un solde de 0.
        """
        montant, nombre = registre.solde(tontine, tour)
        return SoldeTour(tontine=tontine, tour=tour, solde=montant, nb_cotisations=nombre)

    return app


app = creer_app()
