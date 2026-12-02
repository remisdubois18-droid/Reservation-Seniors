"""Tout compte peut animer une activité : affiché sur la séance, voit et pointe ses séances. Intervenants = extérieurs."""

import datetime as dt
from importlib import import_module

from django.apps import apps as registre
from django.test import Client

from core.models import Activite, Intervenant, Niveau, Seance
from core.permissions import Droits
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_intervenant,
    creer_seance,
)

MARDI = dt.date(2026, 11, 10)


class ToutCompteAnimateur(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.yoga = creer_activite("Yoga")
        self.autre = creer_activite("Chorale")
        self.seance = creer_seance(self.yoga, date=MARDI, debut=(9, 30), fin=(10, 30))
        self.seance_autre = creer_seance(self.autre, date=MARDI, debut=(9, 30), fin=(10, 30))
        # Compte sans aucun accès aux activités ni droit de pointage : seul le fait d'animer lui ouvre « Yoga ».
        self.claire = creer_agent("agent", nom="Claire Fabre", niveau_general=Niveau.AUCUN, peut_pointer=False)

    def test_tout_compte_actif_proposé_comme_animateur(self):
        from administration.forms_referentiels import ActiviteForm

        self.assertIn(self.claire, ActiviteForm(instance=self.yoga).fields["animateurs"].queryset)

    def test_animateur_voit_et_pointe_ses_seances_seulement(self):
        droits = Droits(self.claire)
        self.assertFalse(droits.peut_voir_seance(self.seance))
        self.yoga.animateurs.add(self.claire)
        droits = Droits(self.claire)
        self.assertTrue(droits.peut_voir_seance(self.seance))
        self.assertTrue(droits.peut_pointer(self.seance))
        self.assertFalse(droits.peut_gerer_seance(self.seance))
        self.assertFalse(droits.peut_voir_seance(self.seance_autre))
        self.assertFalse(droits.peut_pointer(self.seance_autre))

    def test_animateurs_et_intervenant_exterieur_affiches_sur_la_seance(self):
        self.yoga.animateurs.add(self.claire)
        self.seance.intervenant = creer_intervenant("Sophie Lambert")
        self.seance.save()
        client = Client()
        connecter(client, creer_agent("administrateur"))
        page = client.get(f"/activites/seance/{self.seance.uuid}/?onglet=seance")
        self.assertContains(page, "Animée par Claire Fabre, Sophie Lambert (intervenant extérieur)")
        self.assertContains(client.get(f"/activites/seance/{self.seance_autre.uuid}/?onglet=seance"),
                            "Animateur non précisé")


class ConversionDesIntervenantsDuService(TestAvecHeure):
    """Migration 0020 : un intervenant « du service » qui a un compte devient animateur de ses activités."""

    def test_conversion(self):
        migration = import_module("core.migrations.0020_intervenants_exterieurs")
        claire = creer_agent("agent", nom="Claire Fabre")
        interne = creer_intervenant("claire fabre", exterieur=False)
        sans_compte = creer_intervenant("Paul Martin", exterieur=False)
        yoga = creer_activite("Yoga", intervenant_defaut=interne)
        seance = creer_seance(yoga, date=MARDI)
        chorale = creer_activite("Chorale", intervenant_defaut=sans_compte)
        migration.convertir(registre, None)
        yoga.refresh_from_db()
        self.assertEqual(list(yoga.animateurs.all()), [claire])
        self.assertIsNone(yoga.intervenant_defaut)
        self.assertIsNone(Seance.objects.get(pk=seance.pk).intervenant)
        interne.refresh_from_db()
        self.assertEqual((interne.exterieur, interne.actif), (True, False))
        sans_compte.refresh_from_db()
        self.assertEqual((sans_compte.exterieur, sans_compte.actif), (True, True))
        self.assertEqual(Activite.objects.get(pk=chorale.pk).intervenant_defaut, sans_compte)
        self.assertFalse(Intervenant.objects.filter(exterieur=False).exists())


class FichesDesInscritsEnLecture(TestAvecHeure):
    """L'animateur voit, en lecture seule, la fiche des personnes inscrites à ses activités, et seulement celles-là."""

    def setUp(self):
        from core.tests.fabriques import creer_participant, inscrire_direct

        super().setUp()
        self.yoga = creer_activite("Yoga")
        self.chorale = creer_activite("Chorale")
        self.marie = creer_participant(prenom="Marie", nom="Durand", telephone="0601020304")
        self.paul = creer_participant(prenom="Paul", nom="Martin")
        self.ancienne = creer_participant(prenom="Ancienne", nom="Roux")
        inscrire_direct(self.marie, creer_seance(self.yoga, date=MARDI))
        inscrire_direct(self.paul, creer_seance(self.chorale, date=MARDI))
        inscrire_direct(self.ancienne, creer_seance(self.yoga, date=dt.date(2025, 6, 3)))  # année passée
        self.animateur = creer_agent("animateur", nom="Luc Animateur")
        self.yoga.animateurs.add(self.animateur)
        self.client = Client()
        connecter(self.client, self.animateur)

    def test_liste_limitee_a_ses_inscrits(self):
        page = self.client.get("/participants/")
        self.assertContains(page, "Personnes inscrites à vos activités, en lecture seule")
        self.assertContains(page, "Durand")
        self.assertNotContains(page, "Martin")
        self.assertNotContains(page, "Roux")
        self.assertNotContains(page, "Créer une fiche")
        self.assertNotContains(self.client.get("/participants/?vue=desactivees"), "Martin")

    def test_fiche_en_lecture_seule_sans_coordonnees(self):
        page = self.client.get(f"/participants/fiche/{self.marie.uuid}/")
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, "0601020304")  # coordonnées : selon ses droits (aucune pour un animateur)
        self.assertNotContains(page, f"/participants/fiche/{self.marie.uuid}/modifier/")
        self.assertEqual(self.client.get(f"/participants/fiche/{self.marie.uuid}/modifier/").status_code, 403)

    def test_pas_les_fiches_des_autres(self):
        self.assertEqual(self.client.get(f"/participants/fiche/{self.paul.uuid}/").status_code, 403)
        self.assertEqual(self.client.get(f"/participants/fiche/{self.ancienne.uuid}/").status_code, 403)

    def test_lien_vers_la_fiche_depuis_la_seance(self):
        seance = self.marie.inscriptions.get().seance
        self.assertContains(self.client.get(f"/activites/seance/{seance.uuid}/"),
                            f'href="/participants/fiche/{self.marie.uuid}/"')

    def test_sans_animer_aucune_fiche(self):
        client = Client()
        connecter(client, creer_agent("animateur"))
        self.assertEqual(client.get(f"/participants/fiche/{self.marie.uuid}/").status_code, 403)
        self.assertRedirects(client.get("/participants/"), "/participants/absences-repetees/",
                             fetch_redirect_response=False)
