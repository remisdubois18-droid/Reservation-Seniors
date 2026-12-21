"""Alertes de panne (audit du 21 décembre 2026, EXP-01) : unités systemd, commande alerter_panne, réglage des adresses
dans « Régler les paramètres ».
"""

import datetime as dt
import io
import os
import re
import tempfile
from pathlib import Path
from unittest import mock

from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, override_settings

from core.models import Parametres
from core.services import alertes
from core.tests.fabriques import TestAvecHeure, connecter, creer_agent
from core.tests.test_relais import RACINE

SYSTEMD = RACINE / "deploy" / "systemd"
UNITES_SURVEILLEES = ("seniors", "seniors-emails", "seniors-quotidien", "seniors-sauvegarde")


def section(texte, nom):
    """Lignes de la section [NOM] d'une unité systemd."""
    debut = texte.index(f"[{nom}]")
    suite = re.search(r"^\[", texte[debut + 1:], re.MULTILINE)
    return texte[debut:debut + 1 + suite.start()] if suite else texte[debut:]


class UnitesSystemd(TestAvecHeure):
    def test_exp01_chaque_unite_de_l_application_alerte_en_cas_de_panne(self):
        for nom in UNITES_SURVEILLEES:
            with self.subTest(unite=nom):
                texte = (SYSTEMD / f"{nom}.service").read_text(encoding="utf-8")
                self.assertIn("OnFailure=seniors-alerte@%N.service", section(texte, "Unit"))

    def test_exp01_unite_d_alerte(self):
        texte = (SYSTEMD / "seniors-alerte@.service").read_text(encoding="utf-8")
        # Jamais d'alerte sur l'alerte (boucle).
        self.assertNotRegex(texte, r"(?m)^OnFailure=")
        service = section(texte, "Service")
        # Écrite dans le journal du système AVANT l'application (qui peut être la panne), avec une priorité « crit ».
        self.assertRegex(service, r'ExecStartPre=/bin/echo "<2>ALERTE')
        self.assertIn("ExecStart=/opt/seniors/current/venv/bin/python manage.py alerter_panne %i", service)
        self.assertIn("EnvironmentFile=-/etc/seniors/seniors.env", service)
        self.assertIn("WorkingDirectory=-/opt/seniors/current", service)
        self.assertIn("User=seniors", service)
        self.assertIn("StateDirectory=seniors-alertes", service)
        # Installée par le même « install …/*.service » que les autres unités, retirée par la désinstallation.
        self.assertIn('"$SOURCE"/deploy/systemd/*.service', (RACINE / "deploy" / "install.sh").read_text(encoding="utf-8"))
        # Mise à jour et retour arrière : unités de la version mise en service (scripts/lib/commun.sh).
        self.assertIn('installer_unites_et_commandes "$SOURCE"', (RACINE / "deploy" / "upgrade.sh").read_text(encoding="utf-8"))
        self.assertIn('"$dossier"/deploy/systemd/*.service', (RACINE / "scripts" / "lib" / "commun.sh").read_text(encoding="utf-8"))

    def test_exp01_le_site_finit_par_etre_declare_en_panne(self):
        # Sans limite, Restart=on-failure redémarre sans fin : l'unité n'est jamais « failed » et l'alerte ne part pas.
        unite = section((SYSTEMD / "seniors.service").read_text(encoding="utf-8"), "Unit")
        self.assertIn("StartLimitIntervalSec=15min", unite)
        self.assertIn("StartLimitBurst=10", unite)


@override_settings(DEFAULT_FROM_EMAIL="Serveur <serveur@exemple.fr>")
class Alerter(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.dossier = Path(tempfile.mkdtemp())
        self.reperes = Path(tempfile.mkdtemp())
        self.lignes = []

    def alerter(self, nom="seniors-emails"):
        return alertes.alerter(nom, dossier_etat=self.dossier, dossier_reperes=self.reperes,
                               ecrire=self.lignes.append)

    def regler(self, adresses):
        parametres = Parametres.charger()
        parametres.adresses_alertes = adresses
        parametres.save()

    def test_exp01_alerte_envoyee_aux_adresses_reglees_et_ecrite_au_journal(self):
        self.regler("exploitation@exemple.fr, dsi@exemple.fr")
        self.assertTrue(self.alerter())
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["exploitation@exemple.fr", "dsi@exemple.fr"])
        self.assertIn("des e-mails ne partent pas", message.subject)
        self.assertIn("journalctl -u seniors-emails", message.body)
        self.assertIn("10/11/2026 à 9h40", message.body)
        self.assertTrue(self.lignes[0].startswith("<2>ALERTE : [Activités Seniors] Alerte "))
        self.assertIn("envoyée par e-mail à 2 adresse(s)", self.lignes[-1])

    def test_exp01_sans_adresse_l_alerte_reste_dans_le_journal(self):
        self.assertTrue(self.alerter("seniors-sauvegarde"))
        self.assertEqual(mail.outbox, [])
        self.assertIn("la sauvegarde de la nuit a échoué", self.lignes[0])
        self.assertIn("Aucune adresse ne reçoit les alertes", self.lignes[-1])

    def test_exp01_messagerie_en_panne_alerte_dans_le_journal(self):
        self.regler("exploitation@exemple.fr")
        with mock.patch("django.core.mail.EmailMessage.send", side_effect=ConnectionRefusedError):
            self.assertFalse(self.alerter())
        self.assertIn("<2>ALERTE NON ENVOYÉE PAR E-MAIL (messagerie indisponible : ConnectionRefusedError)",
                      self.lignes[-1])
        # Pas compté comme envoyé : l'essai suivant renvoie.
        self.assertTrue(self.alerter())
        self.assertEqual(len(mail.outbox), 1)

    def test_exp01_une_alerte_par_heure_au_plus(self):
        self.regler("exploitation@exemple.fr")
        self.alerter()
        self.maintenant += dt.timedelta(minutes=30)
        self.alerter()
        self.alerter("seniors")  # autre panne : envoyée
        self.assertEqual(len(mail.outbox), 2)
        self.assertTrue(any("déjà partie par e-mail il y a moins d’une heure" in ligne for ligne in self.lignes))
        self.maintenant += dt.timedelta(minutes=31)
        self.alerter()
        self.assertEqual(len(mail.outbox), 3)

    def test_exp01_base_indisponible_adresses_relevees_la_nuit(self):
        (self.dossier / alertes.FICHIER_ADRESSES).write_text("releve@exemple.fr\n", encoding="utf-8")
        with mock.patch("core.models.Parametres.charger", side_effect=RuntimeError("base indisponible")):
            self.assertTrue(self.alerter("seniors"))
        self.assertEqual(mail.outbox[0].to, ["releve@exemple.fr"])
        self.assertIn("relevé de la nuit", self.lignes[-1])

    def test_exp01_controle_de_la_nuit_detaille(self):
        self.regler("exploitation@exemple.fr")
        (self.dossier / alertes.FICHIER_ETAT).write_text(
            "# état\netat=ALERTE\nanomalie=Copie hors du serveur : jamais faite\n"
            "anomalie=Place libre : 4 % sur /\n", encoding="utf-8")
        self.alerter("etat")
        corps = mail.outbox[0].body
        self.assertIn("  - Copie hors du serveur : jamais faite\n  - Place libre : 4 % sur /", corps)
        self.assertIn("<2>  - Place libre : 4 % sur /", self.lignes)

    def test_exp01_nom_d_unite_controle(self):
        self.regler("exploitation@exemple.fr")
        self.alerter("../../etc/passwd")
        self.assertIn("l’unité inconnue a échoué", mail.outbox[0].subject)
        self.assertFalse(any(Path(self.reperes).glob("*passwd*")))

    def test_exp01_commande(self):
        self.regler("exploitation@exemple.fr")
        erreurs = io.StringIO()
        # Hors systemd, la priorité « <2> » n'est pas affichée (le poste de l'intégration continue, lui, tourne sous
        # systemd : JOURNAL_STREAM retiré le temps de l'appel).
        with mock.patch.dict("os.environ"):
            os.environ.pop("JOURNAL_STREAM", None)
            call_command("alerter_panne", "seniors-quotidien.service", "--dossier-etat", str(self.dossier),
                         stderr=erreurs)
        self.assertIn("les tâches de la nuit ont échoué", mail.outbox[0].subject)
        self.assertTrue(erreurs.getvalue().startswith("ALERTE : "))
        with mock.patch("django.core.mail.EmailMessage.send", side_effect=OSError), \
                mock.patch.dict("os.environ", {"JOURNAL_STREAM": "8:1234"}), self.assertRaises(CommandError):
            call_command("alerter_panne", "seniors", "--dossier-etat", str(self.dossier), stderr=erreurs)
        self.assertIn("<2>ALERTE NON ENVOYÉE", erreurs.getvalue())


class ReglageDesAdresses(TestAvecHeure):
    DONNEES = {
        "nom_service": "Service Seniors", "delai_retrait_heures": "24", "seuil_absences": "3",
        "periode_absences": "annee_civile", "inactivite_minutes": "60", "marge_hors_reseau_heures": "2", "attente_valable_apres_seuil": "on",
        "renouvellement_jour": "15", "renouvellement_mois": "12", "rappel_renouvellement_jour": "20",
        "rappel_renouvellement_mois": "12", "rappel_renouvellement_destinataires": "comptes",
        "conservation_participants_mois": "24", "mention_information": "Qui ?\nLa Ville.",
    }

    def setUp(self):
        super().setUp()
        self.client = Client()

    def test_exp01_reglable_par_qui_gere_les_parametres(self):
        connecter(self.client, creer_agent("administrateur"))
        page = self.client.get("/administration/")
        self.assertContains(page, "À renseigner : l’adresse qui reçoit les alertes de panne")
        self.assertContains(self.client.get("/administration/parametres/"),
                            "Adresses qui reçoivent les alertes de panne")
        self.client.post("/administration/parametres/", {
            **self.DONNEES, "adresses_alertes": " exploitation@exemple.fr ;dsi@exemple.fr\nexploitation@exemple.fr",
        })
        self.assertEqual(Parametres.charger().adresses_alertes, "exploitation@exemple.fr, dsi@exemple.fr")
        self.assertNotContains(self.client.get("/administration/"), "À renseigner : l’adresse")

    def test_exp01_adresse_invalide_refusee(self):
        connecter(self.client, creer_agent("administrateur"))
        page = self.client.post("/administration/parametres/", {**self.DONNEES, "adresses_alertes": "dsi@, x@y.fr"})
        self.assertContains(page, "« dsi@ » n’est pas une adresse e-mail valide.")
        self.assertEqual(Parametres.charger().adresses_alertes, "")

    def test_exp01_trop_long_apres_mise_en_forme_refuse(self):
        connecter(self.client, creer_agent("administrateur"))
        domaine = "d" * (49 - len("personne00@") - len(".fr")) + ".fr"
        adresses = " ".join(f"personne{n:02d}@{domaine}" for n in range(10))
        self.assertLessEqual(len(adresses), 500)
        self.assertGreater(len(", ".join(adresses.split())), 500)
        page = self.client.post("/administration/parametres/", {**self.DONNEES, "adresses_alertes": adresses})
        self.assertContains(page, "500 caractères au plus")

    def test_exp01_rappel_absent_pour_qui_ne_regle_pas_les_parametres(self):
        connecter(self.client, creer_agent("agent", parametres=False))
        self.assertNotContains(self.client.get("/administration/"), "alertes de panne")
