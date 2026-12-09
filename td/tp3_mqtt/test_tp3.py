"""TP3 — Tests des notifications MQTT (questions 1 à 4).

Lancement : python test_tp3.py
Les tests démarrent leur propre courtier amqtt sur un port libre : ni Docker ni Mosquitto requis.
"""

from __future__ import annotations

import socket
import sys
import time
import unittest
import uuid
from collections.abc import Callable
from pathlib import Path

from fastapi.testclient import TestClient

from abonne import Abonne
from courtier import CourtierEnFond
from notifieur import Notifieur
from sujets import sujet_beneficiaire, sujet_cotisations

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tp2_grpc_rest"))
from api_rest import creer_app  # noqa: E402  (API REST du TP2)
from registre import Cotisation, Registre  # noqa: E402

TONTINE = "femmes-zogbo"


def port_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def attendre(condition: Callable[[], bool], delai: float = 5.0) -> bool:
    limite = time.monotonic() + delai
    while time.monotonic() < limite:
        if condition():
            return True
        time.sleep(0.05)
    return condition()


def cotisation(membre: str = "M07", montant: int = 2000) -> Cotisation:
    return Cotisation(id=str(uuid.uuid4()), tontine=TONTINE, tour=3, membre=membre,
                      montant=montant, collecteur="C1")


class TestTP3(unittest.TestCase):
    courtier: CourtierEnFond
    port: int

    @classmethod
    def setUpClass(cls) -> None:
        cls.port = port_libre()
        cls.courtier = CourtierEnFond(cls.port).demarrer()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.courtier.arreter()

    def setUp(self) -> None:
        self.notifieur = Notifieur(port=self.port)
        self.abonnes: list[Abonne] = []

    def tearDown(self) -> None:
        for a in self.abonnes:
            a.arreter()
        self.notifieur.fermer()

    def abonne(self, membre: str, **options: object) -> Abonne:
        a = Abonne(TONTINE, membre, port=self.port, **options).demarrer()  # type: ignore[arg-type]
        self.abonnes.append(a)
        time.sleep(0.2)  # laisse le temps au SUBACK
        return a

    def sujets_recus(self, a: Abonne) -> list[str]:
        return [sujet for sujet, _, _ in a.recus]

    # --- Question 1 ---------------------------------------------------------------------
    def test_q1_abonne_recoit_accuse_et_beneficiaire(self) -> None:
        a = self.abonne("M01")
        c = cotisation("M01")
        self.notifieur.cotisation_enregistree(c, solde_tour=2000)
        self.notifieur.beneficiaire_designe(TONTINE, 3, "M01")
        self.assertTrue(attendre(lambda: len(a.recus) == 2))
        (s1, m1, _), (s2, m2, _) = a.recus
        self.assertEqual(s1, sujet_cotisations(TONTINE, "M01"))
        self.assertEqual((m1["cotisation_id"], m1["montant"], m1["solde_tour"]), (c.id, 2000, 2000))
        self.assertEqual(s2, sujet_beneficiaire(TONTINE, 3))
        self.assertEqual(m2["membre"], "M01")

    # --- Question 2 ---------------------------------------------------------------------
    def test_q2_session_persistante_recoit_les_messages_manques(self) -> None:
        self.notifieur.beneficiaire_designe(TONTINE, 3, "M02")
        a = self.abonne("M02")
        a.arreter()
        self.abonnes.remove(a)
        c = cotisation("M02", 3000)
        self.notifieur.cotisation_enregistree(c, solde_tour=5000)  # publié pendant l'absence

        b = self.abonne("M02")
        self.assertTrue(attendre(lambda: sujet_cotisations(TONTINE, "M02")
                                 in self.sujets_recus(b)))
        accuse = next(m for s, m, _ in b.recus if s == sujet_cotisations(TONTINE, "M02"))
        self.assertEqual(accuse["cotisation_id"], c.id)
        self.assertIn(sujet_beneficiaire(TONTINE, 3), self.sujets_recus(b))

    def test_q2_session_non_persistante_ne_recoit_que_le_message_retenu(self) -> None:
        self.notifieur.beneficiaire_designe(TONTINE, 3, "M03")
        a = self.abonne("M03", persistant=False)
        a.arreter()
        self.abonnes.remove(a)
        self.notifieur.cotisation_enregistree(cotisation("M03"), solde_tour=2000)

        b = self.abonne("M03", persistant=False)
        self.assertTrue(attendre(lambda: len(b.recus) >= 1))
        time.sleep(0.5)  # laisse arriver un éventuel accusé (qui ne doit pas venir)
        self.assertEqual(self.sujets_recus(b), [sujet_beneficiaire(TONTINE, 3)])
        self.assertTrue(b.recus[0][2], "le bénéficiaire arrive comme message retenu")

    # --- Question 3 ---------------------------------------------------------------------
    def test_q3_filtre_diese_recoit_tous_les_evenements_de_la_tontine(self) -> None:
        tdb = self.abonne("TDB", filtres=[f"tontinet/{TONTINE}/#"])
        autre = self.abonne("TDB-autre", filtres=["tontinet/autre-tontine/#"])
        self.notifieur.cotisation_enregistree(cotisation("M04"), solde_tour=2000)
        self.notifieur.cotisation_enregistree(cotisation("M05"), solde_tour=4000)
        self.notifieur.beneficiaire_designe(TONTINE, 4, "M05")
        attendus = {sujet_cotisations(TONTINE, "M04"), sujet_cotisations(TONTINE, "M05"),
                    sujet_beneficiaire(TONTINE, 4)}
        self.assertTrue(attendre(lambda: attendus <= set(self.sujets_recus(tdb))))
        self.assertEqual(autre.recus, [])

    # --- Question 4 ---------------------------------------------------------------------
    def test_q4_rest_notifie_une_seule_fois(self) -> None:
        a = self.abonne("M06")
        client = TestClient(creer_app(Registre(), self.notifieur))
        corps = {"tontine": TONTINE, "tour": 3, "membre": "M06", "montant": 2000}
        id_ = str(uuid.uuid4())

        r = client.put(f"/cotisations/{id_}", json=corps)
        self.assertEqual((r.status_code, r.json()["doublon"]), (200, False))
        r = client.put(f"/cotisations/{id_}", json=corps)  # réémission : doublon
        self.assertEqual((r.status_code, r.json()["doublon"]), (200, True))
        r = client.put(f"/cotisations/{id_}", json={**corps, "montant": 9000})  # conflit
        self.assertEqual(r.status_code, 409)
        r = client.put(f"/cotisations/{uuid.uuid4()}", json={**corps, "montant": 0})
        self.assertEqual(r.status_code, 422)

        self.assertTrue(attendre(lambda: len(a.recus) >= 1))
        time.sleep(0.5)  # aucune autre notification ne doit arriver
        accuses = [m for s, m, _ in a.recus if s == sujet_cotisations(TONTINE, "M06")]
        self.assertEqual(len(accuses), 1)
        self.assertEqual((accuses[0]["cotisation_id"], accuses[0]["solde_tour"]), (id_, 2000))

    def test_q4_panne_du_notifieur_ne_bloque_pas_l_enregistrement(self) -> None:
        class NotifieurEnPanne:
            def cotisation_enregistree(self, c: Cotisation, solde_tour: int) -> None:
                raise TimeoutError("courtier injoignable")

        registre = Registre()
        client = TestClient(creer_app(registre, NotifieurEnPanne()))
        corps = {"tontine": TONTINE, "tour": 3, "membre": "M07", "montant": 2000}
        r = client.put(f"/cotisations/{uuid.uuid4()}", json=corps)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(registre.solde(TONTINE, 3), (2000, 1))

    # --- RG7 ----------------------------------------------------------------------------
    def test_rg7_ni_nom_ni_telephone_dans_les_messages(self) -> None:
        a = self.abonne("M08")
        self.notifieur.cotisation_enregistree(cotisation("M08"), solde_tour=2000)
        sujet = sujet_cotisations(TONTINE, "M08")
        self.assertTrue(attendre(lambda: sujet in self.sujets_recus(a)))
        message = next(m for s, m, _ in a.recus if s == sujet)
        self.assertEqual(set(message), {"event_id", "cotisation_id", "montant", "solde_tour"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
