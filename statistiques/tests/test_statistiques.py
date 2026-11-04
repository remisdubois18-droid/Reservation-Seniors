"""Lot 6 — Statistiques (7.6) et export Excel (fichier .xlsx compatible Excel 2019 et ONLYOFFICE)."""

import datetime as dt
import io
import zipfile

import openpyxl
from django.test import Client, TestCase

from core.models import DroitSecteur, FeuillePointage, Inscription, LignePointage
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
    ensemble,
    inscrire_direct,
)
from statistiques import calculs, xlsx


def pointer(seance, presences):
    feuille = FeuillePointage.objects.create(seance=seance, valide_le=seance.fin)
    for participant, present in presences:
        inscrire_direct(participant, seance)
        LignePointage.objects.create(feuille=feuille, participant=participant, present=present)


class Calculs(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.gym = creer_activite("Gym douce", ens=ensemble("Maison des Aînés"))
        self.num = creer_activite("Atelier numérique", ens=ensemble("Université du Temps de Vivre"))
        self.a, self.b, self.c = creer_participant(), creer_participant(), creer_participant()
        s1 = creer_seance(self.gym, date=dt.date(2026, 11, 2), capacite=4)
        s2 = creer_seance(self.gym, date=dt.date(2026, 11, 3), capacite=4)
        s3 = creer_seance(self.num, date=dt.date(2026, 11, 4), capacite=10)
        pointer(s1, [(self.a, True), (self.b, False)])
        pointer(s2, [(self.a, True), (self.b, True)])
        pointer(s3, [(self.c, True)])
        annulee = creer_seance(self.gym, date=dt.date(2026, 11, 5), capacite=50, statut="annulee")
        inscrire_direct(self.c, annulee, statut=Inscription.Statut.RETIRE)
        hors_periode = creer_seance(self.gym, date=dt.date(2026, 10, 30))
        pointer(hors_periode, [(self.c, True)])

    def test_chiffres_de_la_periode(self):
        tous = {self.gym.id, self.num.id}
        stats = calculs.calculer(dt.date(2026, 11, 1), dt.date(2026, 11, 30), tous)
        self.assertEqual(stats.presents, 4)
        self.assertEqual(stats.absents, 1)
        self.assertEqual(stats.personnes, 3)
        self.assertEqual(stats.nb_seances, 3)  # séance annulée exclue
        self.assertAlmostEqual(stats.taux_presence, 80)
        self.assertAlmostEqual(stats.remplissage, 100 * 5 / 18)
        gym = next(a for a in stats.activites if a.activite == self.gym)
        self.assertEqual((gym.presents, gym.absents, gym.personnes, gym.nb_seances), (3, 1, 2, 2))
        self.assertEqual(stats.plus_suivie.activite, self.gym)

    def test_filtre_par_ensemble(self):
        stats = calculs.calculer(dt.date(2026, 11, 1), dt.date(2026, 11, 30), {self.gym.id, self.num.id},
                                 ensemble("Université du Temps de Vivre"))
        self.assertEqual([a.activite for a in stats.activites], [self.num])
        self.assertEqual(stats.presents, 1)

    def test_periodes_prereglees(self):
        jour = dt.date(2026, 11, 10)
        self.assertEqual(calculs.periode_prereglee("mois", jour), (dt.date(2026, 11, 1), dt.date(2026, 11, 30)))
        self.assertEqual(calculs.periode_prereglee("mois_dernier", jour), (dt.date(2026, 10, 1), dt.date(2026, 10, 31)))
        self.assertEqual(calculs.periode_prereglee("annee", jour), (dt.date(2026, 1, 1), dt.date(2026, 12, 31)))
        self.assertEqual(calculs.periode_prereglee("mois", dt.date(2026, 12, 15))[1], dt.date(2026, 12, 31))


class Ecran(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.gym = creer_activite("Gym douce")
        pointer(creer_seance(self.gym, date=dt.date(2026, 11, 2)), [(creer_participant(), True)])

    def test_questions_et_cartes_par_activite(self):
        client = Client()
        connecter(client, creer_agent())
        reponse = client.get("/statistiques/")
        self.assertContains(reponse, "Combien de présences sur la période ?")
        self.assertContains(reponse, "Les activités sont-elles remplies ?")
        self.assertContains(reponse, "Gym douce")
        self.assertContains(reponse, "Exporter pour Excel")
        self.assertEqual(client.get("/statistiques/?debut=2026-01-01&fin=2026-03-31").status_code, 200)
        self.assertEqual(client.get("/statistiques/?debut=n-importe&fin=quoi&ensemble=x").status_code, 200)

    def test_reserve_a_qui_en_a_le_droit(self):
        for profil in ("animateur", "intervenant"):
            client = Client()
            connecter(client, creer_agent(profil))
            self.assertEqual(client.get("/statistiques/").status_code, 403, profil)
            self.assertEqual(client.get("/statistiques/export.xlsx").status_code, 403, profil)

    def test_seulement_les_activites_de_ses_secteurs(self):
        agent = creer_agent(niveau_general="aucun")
        autre = creer_activite("Atelier mémoire")
        DroitSecteur.objects.create(agent=agent, activite=autre, niveau="lecture")
        client = Client()
        connecter(client, agent)
        reponse = client.get("/statistiques/")
        self.assertContains(reponse, "Atelier mémoire")
        self.assertNotContains(reponse, "Gym douce")


class ExportExcel(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.gym = creer_activite("Gym douce")
        self.conf = creer_activite("Conférence : Bien vieillir / santé ?")
        pointer(creer_seance(self.gym, date=dt.date(2026, 11, 2), capacite=10),
                [(creer_participant(), True), (creer_participant(), False)])
        self.client = Client()
        connecter(self.client, creer_agent())

    def test_fichier_xlsx_synthese_et_detail_par_activite(self):
        reponse = self.client.get("/statistiques/export.xlsx?debut=2026-11-01&fin=2026-11-30")
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("spreadsheetml", reponse["Content-Type"])
        self.assertIn("statistiques-2026-11-01-2026-11-30.xlsx", reponse["Content-Disposition"])
        classeur = openpyxl.load_workbook(io.BytesIO(reponse.content))
        self.assertEqual(classeur.sheetnames[0], "Synthèse")
        self.assertIn("Gym douce", classeur.sheetnames)
        synthese = classeur["Synthèse"]
        self.assertEqual(synthese["A6"].value, "Combien de présences sur la période ?")
        self.assertEqual(synthese["B6"].value, 1)
        self.assertEqual(synthese["B2"].value, dt.datetime(2026, 11, 1))
        detail = classeur["Gym douce"]
        self.assertEqual(detail["A3"].value, dt.datetime(2026, 11, 2))
        self.assertEqual(detail["G3"].value, 1)
        self.assertEqual(detail["I3"].value, 0.2)

    def test_pas_de_macro_ni_de_formule(self):
        contenu = self.client.get("/statistiques/export.xlsx").content
        with zipfile.ZipFile(io.BytesIO(contenu)) as z:
            noms = z.namelist()
            self.assertFalse(any("vba" in n.lower() for n in noms))
            for nom in noms:
                if nom.startswith("xl/worksheets/"):
                    self.assertNotIn("<f>", z.read(nom).decode())


class EcritureXlsx(TestCase):
    def test_noms_de_feuilles_nettoyes_et_uniques(self):
        deja = set()
        self.assertEqual(xlsx.nom_de_feuille("Conférence : Bien / vieillir ?", deja), "Conférence   Bien   vieillir")
        self.assertEqual(xlsx.nom_de_feuille("A" * 40, deja), "A" * 31)
        self.assertEqual(xlsx.nom_de_feuille("A" * 40, deja), "A" * 27 + " (2)")

    def test_texte_qui_ressemble_a_une_formule_reste_du_texte(self):
        contenu = xlsx.classeur([("Feuille", [["=1+1", "<script>", "a & b", None, True]], [10])])
        feuille = openpyxl.load_workbook(io.BytesIO(contenu))["Feuille"]
        self.assertEqual(feuille["A1"].value, "=1+1")
        self.assertEqual(feuille["A1"].data_type, "s")
        self.assertEqual(feuille["B1"].value, "<script>")
        self.assertEqual(feuille["C1"].value, "a & b")
        self.assertEqual(feuille["E1"].value, "oui")
        self.assertEqual(xlsx._colonne(27), "AB")
