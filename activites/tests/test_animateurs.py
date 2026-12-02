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
