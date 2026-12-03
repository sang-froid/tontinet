"""TP2 — Tests du registre, du service gRPC et de l'API REST.

Lancement : python test_tp2.py   (générer d'abord le code : sh generer.sh)
"""

from __future__ import annotations

import json
import threading
import unittest
import uuid
from pathlib import Path

import grpc
from fastapi.testclient import TestClient

import cotisations_pb2 as pb
import cotisations_pb2_grpc as pb_grpc
from api_rest import creer_app
from registre import ConflitIdentifiant, Cotisation, MontantInvalide, Registre
from serveur_grpc import demarrer

DELAI = 2


def cotisation(**champs: object) -> Cotisation:
    valeurs: dict[str, object] = {
        "id": str(uuid.uuid4()), "tontine": "femmes-zogbo", "tour": 3,
        "membre": "M07", "montant": 2000, "collecteur": "C1",
        "saisie_le": "2026-11-21T09:14:03Z",
    }
    valeurs.update(champs)
    return Cotisation(**valeurs)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- registre
class TestRegistre(unittest.TestCase):
    def setUp(self) -> None:
        self.registre = Registre()

    def test_nouvelle_cotisation(self) -> None:
        self.assertEqual(self.registre.enregistrer(cotisation(montant=2000)), (False, 2000))
        self.assertEqual(self.registre.solde("femmes-zogbo", 3), (2000, 1))

    def test_reemission_identique_est_un_doublon_sans_changer_le_solde(self) -> None:
        c = cotisation()
        self.registre.enregistrer(c)
        self.assertEqual(self.registre.enregistrer(c), (True, 2000))
        self.assertEqual(self.registre.solde("femmes-zogbo", 3), (2000, 1))

    def test_meme_id_contenu_different_est_refuse(self) -> None:
        c = cotisation()
        self.registre.enregistrer(c)
        with self.assertRaises(ConflitIdentifiant):
            self.registre.enregistrer(cotisation(id=c.id, montant=5000))
        self.assertEqual(self.registre.solde("femmes-zogbo", 3), (2000, 1))

    def test_montant_nul_ou_negatif_est_refuse(self) -> None:
        for montant in (0, -500):
            with self.assertRaises(MontantInvalide):
                self.registre.enregistrer(cotisation(montant=montant))
        self.assertEqual(self.registre.solde("femmes-zogbo", 3), (0, 0))

    # Tests supplémentaires (consigne 7) -------------------------------------
    def test_deux_tours_differents_ont_des_soldes_separes(self) -> None:
        self.registre.enregistrer(cotisation(tour=3, montant=2000))
        self.registre.enregistrer(cotisation(tour=4, montant=1500))
        self.registre.enregistrer(cotisation(tour=4, montant=500))
        self.assertEqual(self.registre.solde("femmes-zogbo", 3), (2000, 1))
        self.assertEqual(self.registre.solde("femmes-zogbo", 4), (2000, 2))

    def test_reemissions_concurrentes_comptees_une_seule_fois(self) -> None:
        c = cotisation()
        resultats: list[tuple[bool, int]] = []
        fils = [threading.Thread(target=lambda: resultats.append(self.registre.enregistrer(c)))
                for _ in range(50)]
        for f in fils:
            f.start()
        for f in fils:
            f.join()
        self.assertEqual(sum(1 for doublon, _ in resultats if not doublon), 1)
        self.assertEqual(self.registre.solde("femmes-zogbo", 3), (2000, 1))


# --------------------------------------------------------------------------- gRPC
class TestGrpc(unittest.TestCase):
    def setUp(self) -> None:
        self.serveur, port = demarrer(Registre(), "localhost:0")
        self.canal = grpc.insecure_channel(f"localhost:{port}")
        self.souche = pb_grpc.CotisationsStub(self.canal)

    def tearDown(self) -> None:
        self.canal.close()
        self.serveur.stop(grace=None)

    @staticmethod
    def message(**champs: object) -> pb.Cotisation:
        c = cotisation(**champs)
        return pb.Cotisation(**c.__dict__)

    def test_enregistrer_puis_reemettre_donne_doublon(self) -> None:
        m = self.message()
        accuse = self.souche.Enregistrer(m, timeout=DELAI)
        self.assertFalse(accuse.doublon)
        self.assertEqual(accuse.solde_tour, 2000)
        accuse = self.souche.Enregistrer(m, timeout=DELAI)
        self.assertTrue(accuse.doublon)
        self.assertEqual(accuse.solde_tour, 2000)

    def test_solde(self) -> None:
        self.souche.Enregistrer(self.message(montant=2000), timeout=DELAI)
        self.souche.Enregistrer(self.message(montant=1000), timeout=DELAI)
        solde = self.souche.Solde(pb.Tour(tontine="femmes-zogbo", tour=3), timeout=DELAI)
        self.assertEqual((solde.solde, solde.nb_cotisations), (3000, 2))

    def test_erreurs_traduites_en_invalid_argument(self) -> None:
        m = self.message()
        self.souche.Enregistrer(m, timeout=DELAI)
        for invalide in (self.message(montant=0), self.message(id=m.id, montant=9999)):
            with self.assertRaises(grpc.RpcError) as ctx:
                self.souche.Enregistrer(invalide, timeout=DELAI)
            self.assertEqual(ctx.exception.code(), grpc.StatusCode.INVALID_ARGUMENT)

    def test_suivre_recoit_les_nouvelles_cotisations_mais_pas_les_doublons(self) -> None:
        flux = self.souche.Suivre(pb.Tour(tontine="femmes-zogbo", tour=3), timeout=5)
        recues: list[pb.Cotisation] = []
        pret = threading.Event()

        def lire() -> None:
            try:
                for c in flux:
                    recues.append(c)
                    if len(recues) == 2:
                        break
            finally:
                pret.set()

        lecteur = threading.Thread(target=lire, daemon=True)
        lecteur.start()
        # Laisser au flux le temps de s'abonner avant d'écrire.
        threading.Event().wait(0.5)
        a, b = self.message(membre="M07"), self.message(membre="M08")
        self.souche.Enregistrer(a, timeout=DELAI)
        self.souche.Enregistrer(a, timeout=DELAI)  # doublon : ne doit pas être diffusé
        self.souche.Enregistrer(self.message(tour=4), timeout=DELAI)  # autre tour : ignoré
        self.souche.Enregistrer(b, timeout=DELAI)
        self.assertTrue(pret.wait(5), "le flux Suivre n'a rien reçu")
        flux.cancel()
        self.assertEqual([c.id for c in recues], [a.id, b.id])


# --------------------------------------------------------------------------- REST
class TestRest(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(creer_app(Registre()))
        self.corps = {"tontine": "femmes-zogbo", "tour": 3, "membre": "M07",
                      "montant": 2000, "collecteur": "C1", "saisie_le": "2026-11-21T09:14:03Z"}

    def test_put_puis_reemission_idempotente(self) -> None:
        url = f"/cotisations/{uuid.uuid4()}"
        r = self.client.put(url, json=self.corps)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["doublon"], False)
        r = self.client.put(url, json=self.corps)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"id": url.rsplit("/", 1)[1], "doublon": True, "solde_tour": 2000})

    def test_meme_id_contenu_different_renvoie_409(self) -> None:
        url = f"/cotisations/{uuid.uuid4()}"
        self.client.put(url, json=self.corps)
        r = self.client.put(url, json={**self.corps, "montant": 5000})
        self.assertEqual(r.status_code, 409)

    def test_donnees_invalides_renvoient_422(self) -> None:
        for corps in ({**self.corps, "montant": 0}, {**self.corps, "tour": 0},
                      {k: v for k, v in self.corps.items() if k != "membre"}):
            r = self.client.put(f"/cotisations/{uuid.uuid4()}", json=corps)
            self.assertEqual(r.status_code, 422, corps)

    def test_get_solde(self) -> None:
        self.client.put(f"/cotisations/{uuid.uuid4()}", json=self.corps)
        self.client.put(f"/cotisations/{uuid.uuid4()}", json={**self.corps, "montant": 500})
        r = self.client.get("/tontines/femmes-zogbo/tours/3/solde")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"tontine": "femmes-zogbo", "tour": 3,
                                    "solde": 2500, "nb_cotisations": 2})

    def test_solde_d_un_tour_vide_vaut_zero(self) -> None:
        r = self.client.get("/tontines/femmes-zogbo/tours/9/solde")
        self.assertEqual(r.json()["solde"], 0)

    def test_documentation_openapi_disponible(self) -> None:
        self.assertEqual(self.client.get("/docs").status_code, 200)
        self.assertEqual(self.client.get("/redoc").status_code, 200)
        spec = self.client.get("/openapi.json").json()
        put = spec["paths"]["/cotisations/{id}"]["put"]
        self.assertEqual(put["tags"], ["Cotisations"])
        self.assertIn("409", put["responses"])
        self.assertIn("doublon", put["responses"]["200"]["content"]["application/json"]["examples"])

    def test_doc_exportee_a_jour(self) -> None:
        """doc/openapi.json doit correspondre au code : sinon relancer python generer_doc.py."""
        fichier = Path(__file__).with_name("doc") / "openapi.json"
        exportee = json.loads(fichier.read_text(encoding="utf-8"))
        exportee.pop("servers", None)
        self.assertEqual(exportee, creer_app().openapi(),
                         "doc/openapi.json est périmé : relancer python generer_doc.py")


if __name__ == "__main__":
    unittest.main(verbosity=2)
