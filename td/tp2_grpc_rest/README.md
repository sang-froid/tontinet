# TP2 — Service des cotisations en gRPC et en REST (séance S3)

Service d'enregistrement des cotisations TontiNet à partir d'un contrat Protobuf, exposé en gRPC
puis en REST, avec des écritures idempotentes (OS2).

## Fichiers

| Fichier | Rôle |
| --- | --- |
| `cotisations.proto` | Contrat : messages `Cotisation`, `Accuse`, `Tour`, `SoldeTour` ; service `Cotisations` |
| `generer.sh` | Génère le code Python depuis le `.proto` (fichiers non versionnés) |
| `registre.py` | Registre en mémoire partagé par gRPC et REST ; règle d'idempotence |
| `serveur_grpc.py` | Serveur gRPC : `Enregistrer`, `Solde`, flux `Suivre` |
| `client_grpc.py` | Client de démonstration (délai de 2 s sur chaque appel) |
| `api_rest.py` | API REST FastAPI : `PUT /cotisations/{id}`, `GET /tontines/{tontine}/tours/{tour}/solde` |
| `lancer.py` | Lance gRPC (50051) et REST (8000) sur le même registre |
| `test_tp2.py` | 17 tests : registre, gRPC (dont le flux), REST (200, 409, 422), documentation |
| `generer_doc.py` | Génère la documentation des deux API dans `doc/` |
| `doc/` | Documentation générée : `openapi.json`, `api-rest.html` (Swagger), `api-grpc.md` |

## Installation et lancement (PowerShell, depuis ce dossier)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
sh generer.sh
python test_tp2.py
```

- gRPC : `python serveur_grpc.py`, puis dans un autre terminal `python client_grpc.py`
- REST : `uvicorn api_rest:app --port 8000`, puis ouvrir <http://localhost:8000/docs>
- Les deux sur le même registre : `python lancer.py`

## Documentation des API

**API REST : Swagger (OpenAPI 3).** FastAPI produit le contrat OpenAPI à partir du code
(modèles, descriptions, exemples, codes 200/409/422) :

- interactive, API lancée : <http://localhost:8000/docs> (Swagger UI, bouton « Try it out ») et
  <http://localhost:8000/redoc> (ReDoc, pour la lecture) ;
- sans lancer l'API : [`doc/api-rest.html`](doc/api-rest.html), à ouvrir dans un navigateur (Swagger UI
  est chargé depuis Internet) ; le contrat brut est dans [`doc/openapi.json`](doc/openapi.json).

**API gRPC : le `.proto` est le contrat.** Swagger ne décrit que les API HTTP ; la référence
[`doc/api-grpc.md`](doc/api-grpc.md) est générée à partir des commentaires de `cotisations.proto`
(service, méthodes, messages, champs) et liste les codes d'état.

Après toute modification de `api_rest.py` ou de `cotisations.proto`, régénérer la doc
(un test échoue si `doc/openapi.json` est périmé) :

```powershell
python generer_doc.py
```

## Réponses aux consignes

1. **Code généré.** `cotisations_pb2.py` contient les classes des messages.
   `cotisations_pb2_grpc.py` contient la **souche** `CotisationsStub` (côté client : empaquette
   les paramètres et envoie la requête), la classe de base **`CotisationsServicer`** (côté
   serveur, dont hérite `ServiceCotisations`) et `add_CotisationsServicer_to_server`.
2. **Idempotence** (`Registre.enregistrer`) : montant ≤ 0 → `MontantInvalide` ; même identifiant
   et même contenu → `doublon = True`, solde inchangé ; même identifiant et autre contenu →
   `ConflitIdentifiant`. Un verrou rend la vérification et l'écriture atomiques.
3. **Erreurs gRPC** : les deux erreurs deviennent `INVALID_ARGUMENT`. Le client ne doit pas
   réessayer, car la requête elle-même est fautive.
4. **`Suivre`** : chaque appel s'abonne à une file du registre. Seules les nouvelles cotisations
   du tour sont diffusées, jamais les doublons. Le désabonnement se fait quand le client coupe.
5. **Réémission** : `client_grpc.py` renvoie la même cotisation et obtient `doublon=True` avec le
   même solde. Réémettre après `DEADLINE_EXCEEDED` est sans danger, car `Enregistrer` est
   idempotent par l'UUID (ce ne serait pas le cas d'un `AjouterMontant`).
6. **REST** : `PUT` plutôt que `POST`, puisque l'identifiant vient du client. Réponses : 200 (nouvel
   enregistrement ou doublon), 409 (même id, autre contenu), 422 (données invalides).
7. **Tests supplémentaires** : deux tours différents, et 50 réémissions concurrentes comptées
   une seule fois. **Chaque membre doit encore ajouter son propre test.**
