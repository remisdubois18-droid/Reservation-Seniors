"""Données de démonstration (section 13)."""

from io import StringIO

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from core.models import Activite, FeuillePointage, Inscription, Parametres, Participant
from core.tests.fabriques import TestAvecHeure


class SeedDemo(TestAvecHeure):
    def test_charge_des_donnees_fictives(self):
        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(
            set(Activite.objects.values_list("nom", flat=True)),
            {"Gym douce", "Atelier mémoire", "Atelier numérique", "Marche santé", "Atelier nutrition",
             "Conférence Bien vieillir"},
        )
        self.assertGreaterEqual(Participant.objects.count(), 30)
        self.assertTrue(FeuillePointage.objects.exists())
        self.assertTrue(Parametres.charger().donnees_demo)
        # Aucune séance ne dépasse sa capacité.
        for activite in Activite.objects.all():
            for seance in activite.seances.all():
                inscrits = seance.inscriptions.filter(statut=Inscription.Statut.INSCRIT).count()
                self.assertLessEqual(inscrits, seance.capacite)
        # Toutes les adresses sont dans le domaine réservé exemple.fr.
        self.assertFalse(Participant.objects.exclude(email="").exclude(email__endswith="@exemple.fr").exists())

    def test_refuse_si_des_participants_existent(self):
        call_command("seed_demo", stdout=StringIO())
        with self.assertRaises(CommandError):
            call_command("seed_demo", stdout=StringIO())
        call_command("seed_demo", "--vider", stdout=StringIO())


class SeedDemoProduction(TestCase):
    @override_settings(SENIORS_ENV="production")
    def test_refuse_en_production(self):
        with self.assertRaises(CommandError):
            call_command("seed_demo", stdout=StringIO())
