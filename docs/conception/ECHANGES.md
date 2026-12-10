# TontiNet : les échanges 1 à 9 de l'architecture

> Complément de [EXPLICATION.md](EXPLICATION.md). Ce document détaille chaque échange numéroté de la
> figure 1 du [dossier de conception](J1-dossier-conception.pdf) (tableau 1) : qui parle à qui, ce qui
> circule, comment ça marche, ce qui se passe en cas d'échec et pourquoi ce choix.

## Comment lire la figure

- **La couleur de la flèche donne la technologie :**
  - bleu : REST (HTTP + JSON) ;
  - violet : gRPC ;
  - vert : MQTT ;
  - gris en tirets : Raft ;
  - gris en pointillés : métriques.
- **La pastille numérotée renvoie à la ligne correspondante du tableau 1.** Quand un même échange existe
  entre plusieurs paires, une seule de ces liaisons porte la pastille, pour ne pas surcharger la figure.
  C'est le cas du gRPC et de Raft, qui relient en réalité chaque paire de répliques.
- **Tout ce qui vient de l'extérieur passe par Traefik.** C'est la seule porte d'entrée, avec deux ports :
  - **443** pour HTTPS et pour le MQTT sur WebSocket ;
  - **8883** pour le MQTT sur TLS.
- **Les appels qui sortent vers le prestataire ne passent pas par Traefik.** Traefik ne gère que le trafic
  entrant.

```
 Téléphones / navigateur            Service réparti                         Extérieur
 ───────────────────────            ───────────────                         ─────────
 App collecteur ──1──┐                  ┌───────── r1 (LEADER) ──8──► Prestataire
 App membre ─────1──┤                  │   4 ║ 5      4 ║ 5
 Tableau de bord ─2──┼──► TRAEFIK ──►───┤  r2 ═══3═══ r3   (suiveurs)
 App membre ◄────6───┤                  │      │6 (outbox)
 Tableau de bord ◄7──┘◄──────────── Courtier MQTT          Prometheus ──9──► répliques
```

## Les 9 échanges, un par un

### 1 : Application mobile → API (REST, délai 5 s)

**Qui parle à qui.** L'application du collecteur et celle du membre parlent à l'API. Elles passent par
Traefik, qui transmet chaque requête à **n'importe quelle réplique disponible**. C'est de la répartition de
charge.

**Ce qui circule :**

- `PUT /v1/cotisations/{uuid}` : le collecteur envoie une cotisation ;
- `GET /v1/sync` : l'application récupère ce qu'elle n'a pas encore, comme les soldes ou les listes ;
- la connexion et le rafraîchissement du jeton.

**Comment ça marche.** Le **synchroniseur** du téléphone vide sa file d'attente locale (l'outbox) dans
l'ordre de saisie :

- Il envoie une requête à la fois.
- À la première erreur réseau, il s'arrête et réessaie après 2 s, puis 4 s, 8 s… jusqu'à 64 s.

**Si ça échoue.** La requête n'a peut-être pas été reçue, ou c'est la réponse qui s'est perdue. Le
téléphone renvoie alors **le même `PUT` avec le même UUID**, et le serveur répond `doublon: true`. On
réessaie sans risque de compter deux fois.

### 2 : Tableau de bord → API (REST, délai 5 s)

**Qui parle à qui.** Le navigateur de l'organisatrice parle à la même API, via Traefik.

**Ce qui circule.** Ce sont surtout des **opérations d'administration** :

- créer une tontine ;
- inscrire un membre ;
- affecter un collecteur ;
- désigner le bénéficiaire ;
- déclencher le versement ;
- plus les lectures.

**Le point important.** Ces opérations sont **CP** : seul le leader peut les valider. Or Traefik les
envoie peut-être à un suiveur. C'est ce cas que règle l'échange 4.

### 3 : Réplique ↔ réplique, réplication des cotisations (gRPC + mTLS, délai 2 s)

**Qui parle à qui.** Chaque réplique parle aux deux autres, dans les deux sens.

**Comment ça marche, en deux mécanismes.**

**a) La réplication immédiate (W = 2).** Prenons r2, qui vient de recevoir une cotisation par
l'échange 1. Elle l'enregistre chez elle, puis appelle `Repliquer(Lot)` sur r1 et r3 en parallèle.

- **Dès qu'une des deux répond « reçu »**, la cotisation existe sur 2 répliques. C'est le quorum W = 2.
  r2 répond au téléphone avec `"replication": "quorum"`.
- **Si personne ne répond dans les 2 s**, r2 répond quand même, mais avec `"degradee"`. Le téléphone
  renverra la cotisation plus tard, sans danger.

**b) L'anti-entropie, toutes les 5 s.** Les répliques s'échangent un résumé de ce qu'elles possèdent avec
`Comparer(Resume)`.

- Si les résumés diffèrent, celle qui est en retard demande les cotisations manquantes avec `Recuperer`.
  Elle les reçoit en flux.
- Elle fait l'**union** des deux ensembles. Comme un G-Set ne fait qu'ajouter, il n'y a jamais de conflit.

Une réplique restée débranchée une heure se remet donc à niveau toute seule.

**Pourquoi gRPC.**

- Il y a un contrat strict (`.proto`), donc pas de malentendu entre répliques.
- Les données sont binaires et compactes.
- Le délai de 2 s est transmis avec l'appel.
- Le flux (`stream`) permet de renvoyer de gros rattrapages.

Le mTLS fait que chaque réplique prouve son identité : un intrus ne peut pas se faire passer pour r3.

### 4 : Suiveur → leader, opérations CP (gRPC + mTLS, délai 2 s)

**Qui parle à qui.** Un suiveur (r2 ou r3) parle au leader (r1).

**Comment ça marche.** Prenons l'organisatrice qui clique « Désigner M07 bénéficiaire du tour 3 », avec
Traefik qui envoie la requête à r2.

1. r2 n'est pas leader, donc elle ne peut pas décider seule.
2. Elle **transfère** la commande au leader avec `Coordination.Transmettre(CommandeCP)`.
3. Le leader l'inscrit dans le journal Raft (échange 5) et attend la majorité.
4. Il renvoie le résultat à r2 : accepté, 409 (conflit, un autre bénéficiaire est déjà désigné) ou 503
   (pas de majorité).
5. r2 transmet ce résultat au navigateur.

**Pourquoi ce transfert plutôt que dire au navigateur « va voir r1 » ?** Le navigateur ne connaît que
Traefik : le leader n'est pas joignable de l'extérieur. On garde ainsi **une seule porte d'entrée**.

### 5 : Consensus entre répliques (Raft de PySyncObj, délai d'élection de 1,5 à 3 s)

**Qui parle à qui.** Les trois répliques entre elles, en permanence.

**Comment ça marche :**

- **En temps normal.** Le leader envoie régulièrement des **battements de cœur** aux suiveurs (« je suis
  toujours là ») ainsi que les nouvelles entrées du journal. Une entrée est **validée dès que 2 répliques
  sur 3 l'ont écrite**. Elle est alors appliquée partout, dans le même ordre.
- **Si le leader tombe.** Les suiveurs n'entendent plus de battement de cœur. Au bout d'un délai tiré au
  hasard entre 1,5 et 3 s, l'un se porte candidat. Il devient leader s'il obtient la majorité des votes.
- **Si une réplique est isolée.** Elle ne peut plus réunir de majorité, donc elle refuse les opérations CP
  avec une erreur 503. C'est le choix CP : **mieux vaut refuser que se tromper**.

**Ce qui passe par Raft :**

- les paramètres de la tontine ;
- l'affectation des collecteurs ;
- l'état des tours ;
- le bénéficiaire ;
- **l'état de chaque étape de la saga de versement.** Un nouveau leader peut ainsi reprendre un versement
  là où l'ancien s'était arrêté.

**Pourquoi pas gRPC ici.** La bibliothèque PySyncObj utilise son propre protocole sur TCP. C'est imposé
par la décision ADR-03.

### 6 : Réplique → courtier → application membre (MQTT 5 sur TLS, QoS 1)

**Qui parle à qui.** Deux étapes :

1. La réplique publie vers le courtier Mosquitto (flèche verte verticale, « publication asynchrone
   (outbox) »).
2. Le courtier livre à l'application du membre, en passant par Traefik sur le port 8883.

**Comment ça marche, étape par étape :**

1. La réplique qui a reçu la cotisation écrit, **dans la même transaction**, la cotisation et une ligne de
   notification dans sa table outbox. Les deux sont enregistrées ensemble, ou aucune ne l'est.
2. Un processus en arrière-plan lit l'outbox et publie le message sur le sujet
   `tontinet/{t}/membres/{m}/cotisations` en **QoS 1**.
3. Le courtier répond **PUBACK**, et la ligne d'outbox est marquée « publiée ». Sans PUBACK, on republie.
4. Le courtier livre le message à l'application du membre.
   - **Si le téléphone est éteint**, sa **session persistante** (7 jours) garde les messages, livrés à la
     reconnexion.
   - **Les sujets « retenus »** (bénéficiaire, état du tour) gardent toujours le dernier message. Une
     application qui s'abonne reçoit immédiatement l'état actuel.
5. Le QoS 1 peut livrer un message deux fois. L'application ignore donc un `event_id` déjà vu.

**Pourquoi MQTT.** Les téléphones sont souvent hors ligne. Avec REST, il faudrait que le téléphone
interroge sans arrêt le serveur (« du nouveau ? »), ce qui use la batterie et les données. Avec MQTT, il
s'abonne une fois et reçoit ce qui arrive.

**Pourquoi l'outbox.** Si la réplique publiait directement et plantait entre l'enregistrement et la
publication, la notification serait perdue. Avec l'outbox, **toute cotisation enregistrée finit par être
notifiée**.

### 7 : Courtier → tableau de bord (MQTT sur WebSocket sécurisé, QoS 0)

**Qui parle à qui.** Le courtier parle au navigateur de l'organisatrice, via Traefik sur le port 443. Un
navigateur ne sait pas faire du MQTT « brut » : on l'encapsule donc dans un WebSocket (WSS).

**Comment ça marche.** Le tableau de bord s'abonne à `tontinet/{t}/tableau`. Chaque nouvelle cotisation y
apparaît en direct, avec le solde du tour, sans recharger la page.

**Pourquoi QoS 0** (« au plus une fois », sans accusé de réception) :

- Un message perdu n'est pas grave : le suivant contient le solde à jour, et un rafraîchissement passe de
  toute façon par l'échange 2.
- Le QoS 0 est plus léger.

**Pourquoi passer par le courtier.** Si le navigateur était connecté par WebSocket à une réplique précise
et que celle-ci tombait, le direct s'arrêterait. Le courtier ne dépend d'aucune réplique.

### 8 : Leader → prestataire de paiement (REST + Idempotency-Key, délai 5 s, disjoncteur)

**Qui parle à qui.** **Seul le leader** parle au prestataire, qui est externe (simulé en FastAPI dans le
projet).

**Comment ça marche.** C'est le cœur de la **saga de versement** :

1. **T1, geler le tour.** Plus aucune cotisation n'est acceptée pour ce tour. Cette étape passe par Raft
   (échange 5).
2. **T2, débiter** le compte de la tontine. C'est un appel au prestataire avec l'en-tête
   `Idempotency-Key: {versement_id}:T2`.
3. **T3, créditer** le bénéficiaire. Même principe, avec la clé `:T3`.
4. **T4, marquer le tour comme payé**, via Raft.

Chaque étape terminée est notée dans Raft. **Si T3 échoue**, on compense dans l'ordre inverse :

- **C2** rembourse le débit (clé `:C2`) ;
- **C1** dégèle le tour.

**Pourquoi l'Idempotency-Key.** Imaginons que le débit réussisse mais que la réponse se perde. Le leader
réessaie avec **la même clé**, et le prestataire répond « déjà fait » au lieu de débiter une seconde fois.

**Le disjoncteur.** Si le prestataire échoue plusieurs fois de suite, on arrête de l'appeler pendant un
moment au lieu de le surcharger. La saga attend, puis reprend.

**Pourquoi une saga plutôt qu'un « commit à deux phases ».** Ce protocole exige que le prestataire accepte
de « préparer puis valider » sur ordre, ce qu'un service externe ne fait pas. De plus, il bloque tout si un
participant tombe au mauvais moment (ADR-04).

### 9 : Prometheus → répliques (HTTP `GET /metrics`, délai 5 s)

**Qui parle à qui.** Prometheus interroge chaque réplique à intervalle régulier. C'est un modèle « pull » :
c'est Prometheus qui va chercher les données. La flèche en pointillés va donc de Prometheus vers les
répliques.

**Ce qui circule.** Des chiffres :

- le nombre de requêtes et leur durée ;
- qui est leader ;
- la taille de l'outbox ;
- la part des réplications en mode « degradee ».

Grafana en fait des courbes. Si une réplique ne répond plus, Prometheus le voit tout de suite.

**Hors du chemin métier.** Si la supervision tombe, l'application continue de fonctionner normalement.

## Comment les échanges s'enchaînent : trois scénarios

### A. Le collecteur enregistre une cotisation

1. Il saisit la cotisation, enregistrée sur le téléphone même sans réseau.
2. **1** : le réseau revient et le `PUT` arrive sur r2.
3. **3** : r2 réplique vers r1 et r3 ; le premier accusé donne W = 2.
4. **1** : r2 répond `200` au téléphone.
5. **6** : l'outbox publie, et le membre M07 reçoit « cotisation reçue ».
6. **7** : le tableau de bord se met à jour en direct.
7. **9** : en arrière-plan, Prometheus compte la requête.

Raft (5) n'intervient pas : la collecte est AP.

### B. L'organisatrice déclenche le versement du tour 3

1. **2** : la requête arrive sur r3, qui est suiveur.
2. **4** : r3 transfère au leader r1.
3. **5** : r1 inscrit le versement dans le journal Raft, avec la majorité.
4. **8** : la saga se déroule (T1 → T2 → T3 → T4), chaque étape étant journalisée par **5**.
5. **6** et **7** : les sujets retenus « état du tour » et « bénéficiaire » sont publiés.
6. **4** puis **2** : r3 renvoie la réponse à l'organisatrice.

### C. Une panne en plein milieu

- **Si r1 tombe pendant le versement :**
  1. **5** : r2 et r3 élisent un nouveau leader en quelques secondes.
  2. Le nouveau leader relit le journal Raft et voit, par exemple, « T2 fait, T3 pas fait ».
  3. **8** : il relance T3 avec la même clé idempotente.
- **Si r3 est coupée du réseau :**
  1. **3** : les cotisations reçues par r1 et r2 sont quand même en quorum, puisque 2 sur 3 suffisent.
  2. Au retour de r3, l'anti-entropie lui fait rattraper ce qu'elle a manqué.
