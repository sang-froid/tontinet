# TP3 — Notifications MQTT (séance S4, module 2)

Publication/abonnement avec MQTT : sujets, filtres, QoS, messages retenus, sessions persistantes
(OS2). Les notifications sont branchées sur l'API REST du TP2 (RG6).

## Fichiers

| Fichier | Rôle |
| --- | --- |
| [`REPONSES.md`](REPONSES.md) | Réponses aux questions 1 à 5, avec les sorties obtenues |
| `sujets.py` | Sujets, filtres et contenu des messages (contrat du dossier J1) |
| `notifieur.py` | Publie l'accusé de cotisation (QoS 1) et le bénéficiaire du tour (QoS 1, retenu) |
| `abonne.py` | Application d'un membre : session persistante ou non, filtres, doublons ignorés |
| `courtier.py` | Courtier MQTT de secours en Python (amqtt), si Docker est absent |
| `docker-compose.yml`, `mosquitto/` | Courtier Mosquitto |
| `lancer.py` | API REST du TP2 avec notifications (question 4) |
| `test_tp3.py` | 7 tests : questions 1 à 4 et RG7 |

La question 4 modifie aussi `../tp2_grpc_rest/api_rest.py` (paramètre `notifieur` de `creer_app`).

## Installation (PowerShell, depuis ce dossier)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python test_tp3.py
```

## Déroulement du TP

1. Courtier : `docker compose up -d` (Mosquitto) ou, sans Docker, `python courtier.py`.
2. Terminal 1 : `python abonne.py femmes-zogbo M07`. Terminal 2 : `python notifieur.py`.
3. Arrêter l'abonné (Ctrl+C), relancer `python notifieur.py`, relancer l'abonné ; refaire avec
   `python abonne.py femmes-zogbo M07 --clean`.
4. `python abonne.py femmes-zogbo TDB --filtre "tontinet/femmes-zogbo/#"`.
5. `python lancer.py` (ou `python lancer.py --courtier` sans courtier lancé), puis enregistrer
   une cotisation sur <http://localhost:8000/docs> : l'abonné de M07 reçoit l'accusé.
