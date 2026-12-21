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


class MotsDePasseDeDemonstration(TestAvecHeure):
    """CHA-07 : jamais de mot de passe connu d'avance ; recette ouverte sur Internet refusée sans confirmation."""

    def charger(self, *args):
        sortie = StringIO()
        call_command("seed_demo", *args, stdout=sortie)
        return sortie.getvalue()

    def mots_affiches(self, texte):
        from core.management.commands.seed_demo import EMAILS_DEMO

        mots = {}
        for ligne in texte.splitlines():
            morceaux = ligne.split()
            if morceaux and morceaux[0] in EMAILS_DEMO:
                mots[morceaux[0]] = morceaux[1]
        return mots

    def test_mot_de_passe_tire_au_hasard_et_affiche(self):
        from core.models import Agent

        premier = self.mots_affiches(self.charger())
        self.assertEqual(set(premier), {"admin@exemple.fr", "agent@exemple.fr", "animateur@exemple.fr"})
        self.assertNotIn("Demo-Seniors-2026!", premier.values())
        self.assertEqual(len(set(premier.values())), 3)  # un mot de passe par compte
        for email, mot in premier.items():
            self.assertTrue(Agent.objects.get(email=email).check_password(mot))
            self.assertGreaterEqual(len(mot), 20)
        second = self.mots_affiches(self.charger("--vider"))
        for email, mot in second.items():
            self.assertNotEqual(mot, premier[email])
            agent = Agent.objects.get(email=email)
            self.assertTrue(agent.check_password(mot))
            self.assertFalse(agent.check_password(premier[email]))

    def test_ancien_mot_de_passe_public_refuse(self):
        from core.models import Agent

        self.charger()
        for agent in Agent.objects.filter(email__endswith="@exemple.fr"):
            self.assertFalse(agent.check_password("Demo-Seniors-2026!"))

    def test_double_authentification_remise_a_zero(self):
        from core.models import Agent

        self.charger()
        admin = Agent.objects.get(email="admin@exemple.fr")
        admin.totp_secret = "JBSWY3DPEHPK3PXP"
        admin.totp_confirme_le = self.maintenant
        admin.save()
        mots = self.mots_affiches(self.charger("--nouveaux-mots-de-passe"))
        admin.refresh_from_db()
        self.assertEqual(admin.totp_secret, "")
        self.assertIsNone(admin.totp_confirme_le)
        self.assertTrue(admin.check_password(mots["admin@exemple.fr"]))
        # Les données ne sont pas rechargées : seuls les mots de passe changent.
        self.assertEqual(Activite.objects.count(), 6)

    def test_sessions_et_codes_de_secours_fermes(self):
        from django.test import Client

        from core.models import Agent, CodeSecours
        from core.tests.fabriques import connecter

        self.charger()
        admin = Agent.objects.get(email="admin@exemple.fr")
        CodeSecours.objects.create(agent=admin, empreinte="x" * 64)
        client = Client()
        connecter(client, admin)
        self.assertEqual(client.get("/administration/").status_code, 200)
        self.charger("--nouveaux-mots-de-passe")
        self.assertFalse(CodeSecours.objects.filter(agent=admin).exists())
        self.assertEqual(client.get("/administration/").status_code, 302)  # session fermée : retour à la connexion

    def test_nouveaux_mots_de_passe_sans_compte_refuse(self):
        with self.assertRaises(CommandError):
            self.charger("--nouveaux-mots-de-passe")

    @override_settings(SENIORS_SITE_URL="https://seniors-recette.ville.fr")
    def test_adresse_publique_refusee_sans_confirmation(self):
        with self.assertRaisesMessage(CommandError, "--acces-filtre"):
            self.charger()
        self.assertFalse(Participant.objects.exists())
        self.assertIn("admin@exemple.fr", self.charger("--acces-filtre"))

    def test_adresses_internes(self):
        from core.management.commands.seed_demo import adresse_interne

        for url in ("http://localhost:8000", "http://127.0.0.1:8000", "https://[::1]/", "https://192.168.10.5",
                    "https://10.0.0.12", "https://172.20.1.1", "https://recette", "https://seniors.internal",
                    "https://seniors.home.arpa", "https://recette.local", "http://[fd12::1]:8000"):
            self.assertTrue(adresse_interne(url), url)
        for url in ("https://seniors-recette.ville.fr", "https://seniors.exemple.fr", "https://8.8.8.8",
                    "https://172.32.0.1", "https://0.0.0.0", "", "https://", "https://localhost.ville.fr",
                    "https://[2a00:1450:4007:80e::200e]", "http://[2001:0:4136:e378:8000:63bf:3fff:fdd2]",
                    "http://[2002:a00:1::]", "http://[::ffff:8.8.8.8]", "http://[::1", "https://100.64.0.1"):
            self.assertFalse(adresse_interne(url), url)


MIGRATION = "core.migrations.0031_comptes_demo_sans_mot_de_passe_connu"


class MigrationDesComptesDeDemonstration(TestCase):
    """CHA-07, bases déjà chargées : la migration core 0031 retire aux trois comptes de démonstration leur ancien mot
    de passe public et leur double authentification, sans toucher aux autres comptes ni à une base de production."""

    def neutraliser(self):
        """Fonction de la migration, avec les modèles tels qu'ils sont à ce point de l'historique des migrations."""
        import importlib

        from django.db import connection
        from django.db.migrations.loader import MigrationLoader

        module = importlib.import_module(MIGRATION)
        noeud = ("core", MIGRATION.rsplit(".", 1)[1])
        apps = MigrationLoader(connection).project_state(noeud, at_end=False).apps
        module.neutraliser(apps, None)

    def preparer(self):
        from core.models import Agent, CodeSecours
        from core.tests.fabriques import creer_agent

        demo = creer_agent("administrateur", email="admin@exemple.fr")
        demo.set_password("Demo-Seniors-2026!")
        demo.totp_secret = "JBSWY3DPEHPK3PXP"
        demo.save()
        CodeSecours.objects.create(agent=demo, empreinte="x" * 64)
        autre = creer_agent("administrateur", email="vraie.personne@ville.fr")
        autre.set_password("Un-Autre-Mot-2026!")
        autre.save()
        return Agent.objects.get(pk=demo.pk), Agent.objects.get(pk=autre.pk)

    def test_base_de_demonstration(self):
        from core.models import Agent

        demo, autre = self.preparer()
        Parametres.objects.filter(pk=Parametres.charger().pk).update(donnees_demo=True)
        self.neutraliser()
        demo = Agent.objects.get(pk=demo.pk)
        self.assertFalse(demo.check_password("Demo-Seniors-2026!"))
        self.assertFalse(demo.has_usable_password())
        self.assertEqual(demo.totp_secret, "")
        self.assertFalse(demo.codes_secours.exists())
        self.assertTrue(Agent.objects.get(pk=autre.pk).check_password("Un-Autre-Mot-2026!"))

    def test_base_sans_donnees_de_demonstration_inchangee(self):
        from core.models import Agent

        demo, _ = self.preparer()
        self.neutraliser()
        self.assertTrue(Agent.objects.get(pk=demo.pk).check_password("Demo-Seniors-2026!"))
