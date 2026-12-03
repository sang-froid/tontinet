# Référence de l'API gRPC — service des cotisations (TP2)

> Générée par `python generer_doc.py` à partir de `cotisations.proto` (paquet `tontinet.tp2`). Ne pas modifier à la main.

## Service `Cotisations`

Service des cotisations. Chaque appel doit porter un délai d'attente (2 s au TP). Erreurs : INVALID_ARGUMENT si le montant est <= 0 ou si l'identifiant existe déjà avec un contenu différent ; ne pas réessayer dans ce cas.

| Méthode | Requête | Réponse | Type d'appel | Description |
| --- | --- | --- | --- | --- |
| `Enregistrer` | `Cotisation` | `Accuse` | unaire | Enregistre une cotisation. Idempotent par l'id : une réémission identique renvoie doublon = true sans changer le solde ; on peut donc réessayer après DEADLINE_EXCEEDED. |
| `Solde` | `Tour` | `SoldeTour` | unaire | Renvoie le solde et le nombre de cotisations d'un tour (0 si le tour est vide). |
| `Suivre` | `Tour` | `stream Cotisation` | flux serveur | Diffuse chaque nouvelle cotisation du tour tant que le client écoute ; les doublons ne sont jamais diffusés. |

## Messages

### `Cotisation`

Une cotisation, identifiée par un UUID créé sur le téléphone du collecteur.

| N° | Champ | Type | Description |
| --- | --- | --- | --- |
| 1 | `id` | `string` | UUID choisi par le client : rend Enregistrer idempotent |
| 2 | `tontine` | `string` | ex. "femmes-zogbo" |
| 3 | `tour` | `int32` | numéro du tour (>= 1) |
| 4 | `membre` | `string` | identifiant opaque du membre, ex. "M07" |
| 5 | `montant` | `int64` | en francs CFA, entier strictement positif |
| 6 | `collecteur` | `string` | ex. "C1" |
| 7 | `saisie_le` | `string` | date ISO 8601 UTC, indicative seulement |

### `Accuse`

Réponse à Enregistrer.

| N° | Champ | Type | Description |
| --- | --- | --- | --- |
| 1 | `id` | `string` | identifiant de la cotisation |
| 2 | `doublon` | `bool` | true si la cotisation était déjà enregistrée à l'identique |
| 3 | `solde_tour` | `int64` | solde du tour après l'opération |

### `Tour`

Désigne un tour d'une tontine (paramètre de Solde et de Suivre).

| N° | Champ | Type | Description |
| --- | --- | --- | --- |
| 1 | `tontine` | `string` | identifiant de la tontine |
| 2 | `tour` | `int32` | numéro du tour |

### `SoldeTour`

Réponse à Solde.

| N° | Champ | Type | Description |
| --- | --- | --- | --- |
| 1 | `tontine` | `string` | identifiant de la tontine |
| 2 | `tour` | `int32` | numéro du tour |
| 3 | `solde` | `int64` | somme des cotisations du tour, en francs CFA |
| 4 | `nb_cotisations` | `int32` | nombre de cotisations distinctes du tour |

## Codes d'état

| Code | Quand | Le client doit… |
| --- | --- | --- |
| `OK` | Succès (y compris une réémission : `doublon = true`) | — |
| `INVALID_ARGUMENT` | Montant ≤ 0, identifiant manquant, ou même identifiant avec un autre contenu | corriger la requête, **ne pas réessayer** |
| `DEADLINE_EXCEEDED` | Le délai d'attente (2 s) est dépassé | réessayer : `Enregistrer` est idempotent |
| `UNAVAILABLE` | Serveur injoignable | réessayer plus tard, avec recul |
