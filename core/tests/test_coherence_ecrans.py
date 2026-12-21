"""Chantier 28 : cohérence et finition des écrans (DES-04 à DES-11, UTI-04)."""

import datetime as dt
import re
from pathlib import Path

from django.test import Client, SimpleTestCase

from core.models import AContacter, Adhesion, Inscription, Participant
from core.templatetags.seniors import date_courte, nom_liste, nom_phrase, premier_mot
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
    inscrire_direct,
)

RACINE = Path(__file__).resolve().parents[2]


def _gabarits():
    return [p for p in RACINE.rglob("*.html")
            if ".venv" not in p.parts and "docs" not in p.parts and "outils" not in p.parts]


class RegleDesNoms(SimpleTestCase):
    def test_des06_nom_liste_en_capitales_et_nom_phrase(self):
        p = Participant(nom="Dupré", prenom="Hélène")
        self.assertEqual(nom_liste(p), "DUPRÉ Hélène")
        self.assertEqual(nom_phrase(p), "Hélène Dupré")
        self.assertEqual(premier_mot("Marc Durand"), "Marc")

    def test_des06_date_courte(self):
        self.assertEqual(date_courte(dt.date(2026, 12, 22)), "mar. 22 déc.")
        self.assertEqual(date_courte(dt.date(2027, 3, 4)), "jeu. 4 mars")
        self.assertEqual(date_courte(None), "")


class ChartesDesGabarits(SimpleTestCase):
    def test_des04_plus_de_bouton_de_sortie_annuler(self):
        for chemin in _gabarits():
            self.assertNotIn(">Annuler<", chemin.read_text(encoding="utf-8"), chemin)

    def test_des07_une_seule_couleur_de_validation_et_une_seule_classe_rouge(self):
        for chemin in _gabarits() + list(RACINE.rglob("static/**/*.js")) + [RACINE / "core/static/core/seniors.css"]:
            texte = chemin.read_text(encoding="utf-8")
            self.assertNotIn("btn-green", texte, chemin)
            self.assertNotIn("btn-danger", texte, chemin)

    def test_des08_aucune_taille_de_texte_sous_16_px_et_sept_tailles_au_plus(self):
        css = (RACINE / "core/static/core/seniors.css").read_text(encoding="utf-8")
        css = re.sub(r"@media print\{.*", "", css)  # l'impression se règle en points
        tailles = {float(t) for t in re.findall(r"font-size:([0-9.]+)px", css)}
        self.assertGreaterEqual(min(tailles), 16)
        self.assertLessEqual(len(tailles), 7, sorted(tailles))


class Renouvellement(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.regler_heure(2026, 12, 15)
        self.client = Client()
        connecter(self.client, creer_agent())

    def test_des04_fiche_deja_renouvelee(self):
        p = creer_participant(nom="Martin", prenom="Paul")
        self.client.post("/participants/renouvellement/", {"affiches": [str(p.uuid)], "renouveler": [str(p.uuid)],
                                                         "confirme": "1"})
        page = self.client.get(f"/participants/fiche/{p.uuid}/renouveler/")
        self.assertContains(page, "Déjà renouvelée pour 2027")
        self.assertContains(page, "Formule 1")
        self.assertContains(page, "Modifier les formules")
        self.assertContains(page, "Ne pas enregistrer")

    def test_des05_filtre_pas_encore_renouvelees(self):
        deja = creer_participant(nom="Deja", prenom="Anne")
        creer_participant(nom="Pasencore", prenom="Luc")
        self.client.post("/participants/renouvellement/", {"affiches": [str(deja.uuid)],
                                                         "renouveler": [str(deja.uuid)], "confirme": "1"})
        tout = self.client.get("/participants/renouvellement/")
        self.assertContains(tout, "DEJA Anne")
        filtre = self.client.get("/participants/renouvellement/?vue=a_faire")
        self.assertContains(filtre, "PASENCORE Luc")
        self.assertNotContains(filtre, "DEJA Anne")

    def test_des05_cocher_tout_le_filtre_avec_confirmation_chiffree(self):
        for n in range(53):
            creer_participant(nom=f"Nom{n:03d}")
        page = self.client.get("/participants/renouvellement/")
        self.assertContains(page, "Cocher les 53 fiches de toutes les pages")
        self.assertContains(page, 'id="cocher-page"')
        recap = self.client.post("/participants/renouvellement/", {"tout_filtre": "1"})
        self.assertContains(recap, "<b>53</b>")
        self.assertContains(recap, "Toutes les pages sont concernées : 53 fiches")
        self.assertEqual(Adhesion.objects.filter(annee=2027).count(), 0)  # rien tant que ce n'est pas confirmé
        self.client.post("/participants/renouvellement/", {"tout_filtre": "1", "confirme": "1", "nombre_attendu": "53"})
        self.assertEqual(Adhesion.objects.filter(annee=2027).count(), 53)

    def test_des05_confirmation_refusee_si_le_chiffre_a_change(self):
        for n in range(3):
            creer_participant(nom=f"Nom{n}")
        recap = self.client.post("/participants/renouvellement/", {"tout_filtre": "1"})
        self.assertContains(recap, 'name="nombre_attendu" value="3"')
        creer_participant(nom="Arrivee", prenom="Tardive")
        reponse = self.client.post("/participants/renouvellement/",
                                   {"tout_filtre": "1", "confirme": "1", "nombre_attendu": "3"})
        self.assertContains(reponse, 'name="nombre_attendu" value="4"')
        self.assertEqual(Adhesion.objects.filter(annee=2027).count(), 0)

    def test_des05_tout_cocher_ignore_si_le_renouvellement_est_ferme(self):
        self.regler_heure(2026, 6, 1)
        creer_participant(nom="Martin")
        self.client.post("/participants/renouvellement/", {"tout_filtre": "1", "confirme": "1", "nombre_attendu": "53"})
        self.assertEqual(Adhesion.objects.filter(annee=2027).count(), 0)


class ListesDePersonnes(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent("administrateur"))

    def test_des05_rgpd_pages_de_50_et_recherche_des_2_lettres(self):
        for n in range(60):
            Participant.objects.create(nom=f"Nom{n:03d}", prenom="Zoé")
        Participant.objects.create(nom="Anonyme", prenom="Zoé", anonymise_le=dt.datetime(2026, 1, 1, tzinfo=dt.UTC))
        page = self.client.get("/administration/donnees-personnelles/")
        self.assertContains(page, "NOM049")
        self.assertNotContains(page, "NOM050")
        self.assertNotContains(page, "ANONYME")
        self.assertContains(page, "Page 1 sur 2")
        suite = self.client.get("/administration/donnees-personnelles/?page=2")
        self.assertContains(suite, "NOM059")
        trouve = self.client.post("/administration/donnees-personnelles/", {"chercher": "1", "q": "nom059"})
        self.assertContains(trouve, "NOM059")
        self.assertNotContains(trouve, "NOM058")
        self.assertEqual(trouve.status_code, 200)
        une_lettre = self.client.post("/administration/donnees-personnelles/", {"chercher": "1", "q": "n"})
        self.assertContains(une_lettre, "Page 1 sur 2")


class RetraitEtInscription(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.regler_heure(2026, 11, 2)
        self.client = Client()
        connecter(self.client, creer_agent("administrateur"))
        self.seance = creer_seance(creer_activite("Gym douce", capacite=1), date=dt.date(2026, 11, 20))
        self.inscrit = creer_participant(nom="Premier", prenom="Paul")
        self.attend = creer_participant(nom="Suivant", prenom="Anne", email="anne@exemple.fr")
        inscrire_direct(self.inscrit, self.seance)

    def test_uti04_message_de_retrait_nomme_la_personne_qui_prend_la_place(self):
        i = Inscription.objects.get(participant=self.inscrit)
        inscrire_direct(self.attend, self.seance, statut=Inscription.Statut.EN_ATTENTE, position=1)
        page = self.client.post(f"/activites/inscription/{i.uuid}/retirer/", {"motif": ""}, follow=True)
        self.assertContains(page, "Paul Premier est retiré(e).")
        self.assertContains(page, "Sa place est donnée à Anne Suivant (prévenu(e) par e-mail).")

    def test_uti04_sans_e_mail_la_personne_est_a_appeler(self):
        sans = creer_participant(nom="Sansmail", prenom="Lise", email="")
        i = Inscription.objects.get(participant=self.inscrit)
        inscrire_direct(sans, self.seance, statut=Inscription.Statut.EN_ATTENTE, position=1)
        page = self.client.post(f"/activites/inscription/{i.uuid}/retirer/", {"motif": ""}, follow=True)
        self.assertContains(page, "Sa place est donnée à Lise Sansmail (à appeler).")
        self.assertTrue(AContacter.objects.filter(participant=sans).exists())

    def test_uti04_retrait_de_la_liste_d_attente_sans_phrase_de_place(self):
        inscrire_direct(self.attend, self.seance, statut=Inscription.Statut.EN_ATTENTE, position=1)
        i = Inscription.objects.get(participant=self.attend)
        page = self.client.post(f"/activites/inscription/{i.uuid}/retirer/", {"motif": ""}, follow=True)
        self.assertContains(page, "Anne Suivant est retiré(e).")
        self.assertNotContains(page, "Sa place est donnée")

    def test_des11_toute_la_ligne_mene_a_la_fiche_et_retirer_reste_a_part(self):
        page = self.client.get(f"/activites/seance/{self.seance.uuid}/?onglet=inscrits")
        html = page.content.decode()
        self.assertRegex(html, r'<a class="prow-a" href="/participants/fiche/[^"]+/"><span class="avatar">')
        self.assertIn("Retirer</a>", html)
        self.assertNotRegex(html, r'prow-a[^>]*>(?:(?!</a>).)*Retirer')
