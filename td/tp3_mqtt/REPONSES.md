# TP3 — Notifications MQTT : réponses

Essais faits avec le courtier `amqtt` (`python courtier.py`), Docker n'étant pas disponible ; les
mêmes commandes marchent avec Mosquitto (`docker compose up -d`). Les identifiants (`event_id`,
`cotisation_id`) sont des UUID tirés à chaque essai ; ils sont abrégés ici.

Sujets utilisés (contrat du dossier J1) :

| Sujet | QoS | Retenu | Contenu |
| --- | --- | --- | --- |
| `tontinet/{t}/membres/{m}/cotisations` | 1 | non | `event_id`, `cotisation_id`, `montant`, `solde_tour` |
| `tontinet/{t}/tours/{n}/beneficiaire` | 1 | oui | `event_id`, `membre` |

L'abonné `app-M07` s'abonne à `tontinet/femmes-zogbo/membres/M07/cotisations` et à
`tontinet/femmes-zogbo/tours/+/beneficiaire` (joker `+` : tous les tours).

## Question 1 — Que reçoit l'abonné ?

```text
$ python abonne.py femmes-zogbo M07
abonné app-M07 (session persistante) à : tontinet/femmes-zogbo/membres/M07/cotisations, tontinet/femmes-zogbo/tours/+/beneficiaire
reçu  tontinet/femmes-zogbo/membres/M07/cotisations  {'event_id': '7366…', 'cotisation_id': 'f100…', 'montant': 2000, 'solde_tour': 2000}
reçu  tontinet/femmes-zogbo/tours/3/beneficiaire  {'event_id': 'd8d4…', 'membre': 'M07'}
```

L'abonné reçoit les **deux messages publiés par `notifieur.py`** : l'accusé de sa cotisation
(montant 2 000 F, solde du tour 2 000 F) et le bénéficiaire du tour 3. Le notifieur ne connaît
pas l'abonné : il publie sur un sujet, et c'est le **courtier** qui remet le message à tous les
abonnés dont le filtre correspond (découplage dans l'espace et dans le temps). Le bénéficiaire
arrive sans l'indicateur « retenu » parce que l'abonné était connecté au moment de la publication :
il le reçoit comme un message ordinaire.

## Question 2 — Session persistante ou non

**Session persistante** (`clean_session=False`, par défaut dans `abonne.py`) : on arrête
l'abonné, on relance `notifieur.py --montant 3000`, puis on relance l'abonné.

```text
reçu  tontinet/femmes-zogbo/membres/M07/cotisations  (retenu)  {'event_id': '54a0…', 'cotisation_id': '8109…', 'montant': 3000, 'solde_tour': 3000}
reçu  tontinet/femmes-zogbo/tours/3/beneficiaire  (retenu)  {'event_id': 'f6af…', 'membre': 'M07'}
```

**Session non persistante** (`--clean`, soit `clean_session=True`) : même essai.

```text
reçu  tontinet/femmes-zogbo/tours/3/beneficiaire  (retenu)  {'event_id': '4b66…', 'membre': 'M07'}
```

**Explication.**

- Avec une **session persistante**, le courtier retrouve la session grâce au même `client_id`
  (`app-M07`) : il a gardé les abonnements et a **mis de côté les messages QoS 1** publiés pendant
  l'absence. À la reconnexion, l'abonné reçoit l'accusé manqué, puis le message retenu du
  bénéficiaire.
- Avec une **session non persistante**, le courtier efface la session à chaque connexion : rien
  n'a été gardé pour ce client, l'accusé publié pendant l'absence est **perdu pour lui**. Il ne
  reçoit que le **message retenu**, que le courtier remet à tout nouvel abonné, quelle que soit sa
  session.
- D'où les choix de TontiNet : un **état** (le bénéficiaire) est publié avec `retain=True` ; un
  **événement** (l'accusé) en QoS 1 sans `retain`, et l'application du membre utilise une session
  persistante (7 jours dans le dossier J1) pour ne rien manquer pendant que le téléphone est éteint.

Remarques sur le courtier `amqtt` 0.12 :

- il ne garde rien hors connexion pour un client **anonyme**, même en session persistante : les
  clients s'identifient donc par un nom d'utilisateur (`app-M07`, `notifieur`), voir `courtier.py`.
  Mosquitto garde les messages dans les deux cas ;
- il marque « retenu » l'accusé remis après coup, alors que Mosquitto le remet sans cet indicateur ;
- à la connexion, il envoie les messages retenus des abonnements des autres clients : `abonne.py`
  ignore donc tout message qui ne correspond pas à ses propres filtres.

## Question 3 — Deuxième client abonné à `tontinet/femmes-zogbo/#`

```text
$ python abonne.py femmes-zogbo TDB --filtre "tontinet/femmes-zogbo/#"
reçu  tontinet/femmes-zogbo/tours/3/beneficiaire  (retenu)  {'event_id': '4b66…', 'membre': 'M07'}
reçu  tontinet/femmes-zogbo/membres/M03/cotisations  {'event_id': '5014…', 'cotisation_id': '6d63…', 'montant': 2000, 'solde_tour': 2000}
reçu  tontinet/femmes-zogbo/tours/4/beneficiaire  {'event_id': '6cc5…', 'membre': 'M03'}
```

Le joker `#` remplace **tous les niveaux suivants** : ce client reçoit **tous les événements de
la tontine**, quels que soient le membre et le tour (accusés de tous les membres, bénéficiaires de
tous les tours), plus, dès l'abonnement, le bénéficiaire retenu du tour 3. C'est l'abonnement du
**tableau de bord** de l'organisatrice. Le joker `+`, lui, ne remplace qu'un seul niveau
(`tours/+/beneficiaire`). Un même message est remis à tous les abonnés concernés : `app-M07` et le
tableau de bord le reçoivent chacun.

## Question 4 — Notifier après chaque enregistrement réussi (RG6)

Modification de `td/tp2_grpc_rest/api_rest.py` : `creer_app(registre, notifieur)` accepte un
notifieur. Après `registre.enregistrer(...)` :

```python
if notifieur is not None and not doublon:  # TP3, RG6 : notifier une seule fois
    try:
        notifieur.cotisation_enregistree(cotisation, solde)
    except Exception:
        journal.warning("notification non envoyée pour la cotisation %s", id, exc_info=True)
```

| Cas | Réponse HTTP | Notification |
| --- | --- | --- |
| Nouvelle cotisation | 200, `doublon: false` | **oui**, une fois |
| Réémission identique | 200, `doublon: true` | non : le membre a déjà été notifié |
| Même identifiant, autre contenu | 409 | non : rien n'est enregistré |
| Données invalides | 422 | non |
| Courtier injoignable | 200 (la cotisation est enregistrée) | perdue, avertissement dans le journal |

Lancement : `python lancer.py --courtier`, puis <http://localhost:8000/docs> et, dans un autre
terminal, `python abonne.py femmes-zogbo M07`.

**Limite.** Si le serveur tombe entre l'enregistrement et la publication, ou si le courtier est
injoignable, la notification est perdue alors que la cotisation est enregistrée. Le dossier J1
prévoit la parade pour le projet : une **outbox**, où la notification est écrite dans la même
transaction que la cotisation, puis republiée jusqu'au PUBACK. En QoS 1, un message peut alors
arriver deux fois : l'abonné ignore un `event_id` déjà reçu (`abonne.py` le fait).

## Question 5 — Validation

```text
$ python test_tp3.py
Ran 7 tests … OK
```

Les 7 tests démarrent leur propre courtier sur un port libre et vérifient les questions 1 à 4,
plus RG7 (les messages ne portent que des identifiants opaques, jamais de nom ni de numéro).
Les 17 tests du TP2 (`python test_tp2.py`) passent toujours après la modification de `api_rest.py`.
