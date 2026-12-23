"""État du serveur pour l'outil de supervision de la DSI (audit du 21 décembre 2026, EXP-01) :
scripts/etat-supervision.sh (écrit chaque nuit), scripts/controle-supervision.sh (commande
seniors-controle-supervision, au format des greffons Nagios).
"""

import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from django.test import SimpleTestCase

from core.models import EmailEnFile, Parametres
from core.tests.test_alertes import SYSTEMD, section
from core.tests.test_relais import BASH, RACINE

ETAT = RACINE / "scripts" / "etat-supervision.sh"
CONTROLE = RACINE / "scripts" / "controle-supervision.sh"
FAUSSE_BASE = """#!/usr/bin/env bash
case "$1" in
    *core_emailenfile*) cat "{dossier}/emails" ;;
    *adresses_alertes*) cat "{dossier}/adresses" ;;
    *pg_database*) cat "{dossier}/bases" 2>/dev/null ;;
esac
"""


def certificat(dossier, jours):
    chemin = Path(dossier) / f"cert-{jours}.pem"
    commande = [shutil.which("openssl") or "/usr/bin/openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                "-days", str(jours), "-subj", "/CN=essai", "-keyout", str(Path(dossier) / "cle.pem"), "-out", str(chemin)]
    subprocess.run(commande, capture_output=True, check=True, timeout=60)  # noqa: S603
    return chemin


@unittest.skipUnless(hasattr(os, "geteuid") and os.geteuid() == 0, "le script exige root")
class EtatDeLaNuit(SimpleTestCase):
    def setUp(self):
        self.travail = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.travail, ignore_errors=True)
        self.etat = self.travail / "etat"
        self.sauvegardes = self.travail / "sauvegardes"
        self.sauvegardes.mkdir()
        self.base = self.travail / "base"
        self.base.mkdir()
        (self.base / "emails").write_text("0\n")
        (self.base / "adresses").write_text("exploitation@exemple.fr, dsi@exemple.fr\n")
        fausse = self.travail / "sql"
        fausse.write_text(FAUSSE_BASE.format(dossier=self.base))
        fausse.chmod(0o755)
        self.sql = fausse
        self.env_fichier = self.travail / "seniors.env"
        self.env_fichier.write_text("SENIORS_ALLOWED_HOSTS=seniors.exemple.fr\n")
        self.sauvegarde(heures=3)
        (self.sauvegardes / "derniere-copie-hors-serveur").write_text(time.strftime("%Y-%m-%d", time.gmtime()) + "\n")
        self.certificat = certificat(self.travail, 365)

    def sauvegarde(self, heures):
        fichier = self.sauvegardes / f"seniors-2026{heures:04d}-013000.dump"
        fichier.write_bytes(b"x")
        instant = time.time() - heures * 3600
        os.utime(fichier, (instant, instant))

    def lancer(self, *arguments):
        env = {**os.environ, "SENIORS_ESSAI_ETAT_DIR": str(self.etat),
               "SENIORS_ESSAI_SAUVEGARDES": str(self.sauvegardes), "SENIORS_ESSAI_SQL": str(self.sql),
               "SENIORS_ESSAI_ENV": str(self.env_fichier), "SENIORS_ESSAI_CERTIFICAT": str(self.certificat),
               "SENIORS_ESSAI_SITE_NGINX": "/nulle-part", "SENIORS_ESSAI_DISQUES": str(self.travail)}
        resultat = subprocess.run(  # noqa: S603
            [BASH, str(ETAT), *arguments], env=env, capture_output=True, text=True, timeout=60, check=False,
        )
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        texte = (self.etat / "etat-supervision.txt").read_text(encoding="utf-8")
        valeurs = dict(ligne.split("=", 1) for ligne in texte.splitlines() if "=" in ligne and ligne[0] != "#"
                       and not ligne.startswith("anomalie="))
        anomalies = [ligne.split("=", 1)[1] for ligne in texte.splitlines() if ligne.startswith("anomalie=")]
        return valeurs, anomalies

    def controle(self, *arguments):
        resultat = subprocess.run(  # noqa: S603
            [BASH, str(CONTROLE), "--fichier", str(self.etat / "etat-supervision.txt"), "--sans-sante", *arguments],
            capture_output=True, text=True, timeout=60, check=False,
        )
        return resultat.returncode, resultat.stdout.strip()

    def test_exp01_tout_va_bien(self):
        valeurs, anomalies = self.lancer()
        self.assertEqual(anomalies, [])
        self.assertEqual(valeurs["etat"], "OK")
        self.assertEqual(valeurs["sauvegarde_age_heures"], "3")
        self.assertTrue(valeurs["copie_hors_serveur"].startswith("dernière le "))
        self.assertEqual(valeurs["emails_en_attente_plus_1h"], "0")
        self.assertRegex(valeurs["place_libre_pourcent"], r"^\d+$")
        self.assertRegex(valeurs["certificat_jours_restants"], r"^36[45]$")
        self.assertEqual(valeurs["site"], "seniors.exemple.fr")
        # Lisible par tous (outil de supervision), à root ; adresses des alertes lisibles du seul service.
        fichier = self.etat / "etat-supervision.txt"
        self.assertEqual((oct(fichier.stat().st_mode & 0o777), fichier.stat().st_uid), ("0o644", 0))
        adresses = self.etat / "adresses-alertes"
        self.assertEqual(adresses.read_text(), "exploitation@exemple.fr, dsi@exemple.fr\n")
        self.assertEqual(oct(adresses.stat().st_mode & 0o777), "0o640")
        code, ligne = self.controle()
        self.assertEqual(code, 0, ligne)
        self.assertTrue(ligne.startswith("OK - Activités Seniors"))
        self.assertTrue(ligne.endswith("| sauvegarde_age_heures=3;;26 emails_en_attente=0;;0 place_libre="
                                       + valeurs["place_libre_pourcent"] + "%;;10:"), ligne)

    def test_exp04_ancienne_base_gardee_trop_longtemps_signalee(self):
        (self.base / "bases").write_text("2\n")
        valeurs, anomalies = self.lancer()
        self.assertEqual(valeurs["etat"], "ALERTE")
        self.assertEqual(len(anomalies), 1, anomalies)
        self.assertIn("2 ancienne(s) base(s) gardée(s) depuis plus de 7 jours", anomalies[0])
        self.assertIn("restore.sh --nettoyer", anomalies[0])
        (self.base / "bases").write_text("0\n")
        self.assertEqual(self.lancer()[1], [])

    def test_exp01_chaque_probleme_est_signale(self):
        for fichier in self.sauvegardes.glob("*.dump"):
            fichier.unlink()
        self.sauvegarde(heures=27)
        (self.sauvegardes / "derniere-copie-hors-serveur").write_text("2026-01-01\n")
        (self.base / "emails").write_text("3\n")
        self.certificat = certificat(self.travail, 10)
        valeurs, anomalies = self.lancer()
        self.assertEqual(valeurs["etat"], "ALERTE")
        self.assertEqual(anomalies[0], "Sauvegarde de la base : la dernière a 27 heures (seniors-sauvegarde.service)")
        self.assertIn("Copie hors du serveur : dernière le 01/01/2026, il y a plus de 8 jours", anomalies[1])
        self.assertIn("E-mails : 3 en attente depuis plus d'une heure", anomalies[2])
        self.assertRegex(anomalies[3], r"^Certificat HTTPS : expire le \d\d/\d\d/\d{4} \(dans (9|10) jours\)$")
        code, ligne = self.controle()
        self.assertEqual(code, 2)
        self.assertTrue(ligne.startswith("CRITICAL - Activités Seniors : Sauvegarde de la base"))

    def test_exp01_aucune_sauvegarde_ni_copie_et_base_muette(self):
        for fichier in self.sauvegardes.iterdir():
            fichier.unlink()
        (self.base / "emails").write_text("")
        (self.base / "adresses").write_text("nouvelle@exemple.fr\n")
        (self.etat).mkdir()
        (self.etat / "adresses-alertes").write_text("ancienne@exemple.fr\n")
        valeurs, anomalies = self.lancer()
        self.assertEqual(valeurs["emails_en_attente_plus_1h"], "inconnu")
        self.assertIn("Sauvegarde de la base : aucune dans", anomalies[0])
        self.assertIn("Copie hors du serveur : jamais faite (à faire chaque semaine", anomalies[1])
        self.assertIn("Base de données : ne répond pas", anomalies[2])
        # Base muette : les adresses relevées la nuit précédente sont gardées.
        self.assertEqual((self.etat / "adresses-alertes").read_text(), "ancienne@exemple.fr\n")

    def test_exp01_seules_les_sauvegardes_de_la_nuit_comptent(self):
        for fichier in self.sauvegardes.glob("*.dump"):
            fichier.unlink()
        (self.sauvegardes / "seniors-avant-maj-20261221-100000.dump").write_bytes(b"x")
        _valeurs, anomalies = self.lancer()
        self.assertIn("Sauvegarde de la base : aucune dans", anomalies[0])
        code, ligne = self.controle()
        self.assertEqual(code, 2)
        self.assertNotIn("sauvegarde_age_heures=", ligne)

    def test_exp01_option_sans_valeur(self):
        resultat = subprocess.run(  # noqa: S603
            [BASH, str(CONTROLE), "--fichier"], capture_output=True, text=True, timeout=10, check=False,
        )
        self.assertEqual(resultat.returncode, 3)

    def test_exp01_copie_assuree_par_la_dsi(self):
        (self.sauvegardes / "derniere-copie-hors-serveur").write_text("dsi 2026-01-01\n")
        valeurs, anomalies = self.lancer()
        self.assertEqual((valeurs["copie_hors_serveur"], anomalies), ("assurée par la DSI", []))

    def test_exp01_etat_trop_ancien_ou_absent(self):
        self.lancer()
        fichier = self.etat / "etat-supervision.txt"
        texte = fichier.read_text()
        ancien = int(time.time()) - 27 * 3600
        fichier.write_text("\n".join(f"ecrit_le_epoch={ancien}" if ligne.startswith("ecrit_le_epoch=") else ligne
                                     for ligne in texte.splitlines()))
        code, ligne = self.controle()
        self.assertEqual(code, 2)
        self.assertIn("état de la nuit vieux de 27 heures", ligne)
        fichier.write_text("etat=OK\n")
        self.assertEqual(self.controle()[0], 3)
        fichier.unlink()
        code, ligne = self.controle()
        self.assertEqual(code, 2)
        self.assertIn("état de la nuit absent", ligne)

    def test_exp01_dossier_remplace_par_un_lien_refuse(self):
        cible = self.travail / "ailleurs"
        cible.mkdir()
        self.etat.symlink_to(cible)
        resultat = subprocess.run(  # noqa: S603
            [BASH, str(ETAT)], env={**os.environ, "SENIORS_ESSAI_ETAT_DIR": str(self.etat)},
            capture_output=True, text=True, timeout=60, check=False,
        )
        self.assertEqual(resultat.returncode, 1)
        self.assertEqual(list(cible.iterdir()), [])


class Branchements(SimpleTestCase):
    def test_exp01_etat_ecrit_apres_les_taches_et_la_sauvegarde_de_la_nuit(self):
        quotidien = section((SYSTEMD / "seniors-quotidien.service").read_text(encoding="utf-8"), "Service")
        self.assertIn("ExecStopPost=-+/opt/seniors/current/scripts/etat-supervision.sh --alerter", quotidien)
        sauvegarde = section((SYSTEMD / "seniors-sauvegarde.service").read_text(encoding="utf-8"), "Service")
        self.assertIn("ExecStopPost=-+/opt/seniors/current/scripts/etat-supervision.sh\n", sauvegarde)

    def test_exp01_requetes_du_script_conformes_aux_modeles(self):
        texte = ETAT.read_text(encoding="utf-8")
        self.assertEqual(EmailEnFile._meta.db_table, "core_emailenfile")
        self.assertEqual(EmailEnFile.Statut.A_ENVOYER, "a_envoyer")
        self.assertIn("FROM core_emailenfile WHERE statut = 'a_envoyer' AND cree_le < now() - interval '1 hour'",
                      texte)
        self.assertEqual(Parametres._meta.db_table, "core_parametres")
        Parametres._meta.get_field("adresses_alertes")
        self.assertIn("SELECT adresses_alertes FROM core_parametres WHERE id = 1", texte)
        self.assertIn("default_transaction_read_only = on", texte)

    def test_exp01_controle_installe_et_documente(self):
        commande = "/usr/local/bin/seniors-controle-supervision"
        self.assertIn(f'"$SOURCE/scripts/controle-supervision.sh" {commande}',
                      (RACINE / "deploy" / "install.sh").read_text(encoding="utf-8"))
        # Mise à jour et retour arrière : commandes de la version mise en service (scripts/lib/commun.sh).
        self.assertIn('installer_unites_et_commandes "$SOURCE"', (RACINE / "deploy" / "upgrade.sh").read_text(encoding="utf-8"))
        self.assertIn('"$dossier/scripts/controle-supervision.sh" "$commandes/seniors-controle-supervision"',
                      (RACINE / "scripts" / "lib" / "commun.sh").read_text(encoding="utf-8"))
        self.assertIn(commande, (RACINE / "deploy" / "desinstaller.sh").read_text(encoding="utf-8"))
        doc = (RACINE / "docs" / "exploitation" / "supervision.md").read_text(encoding="utf-8")
        for attendu in ("seniors-controle-supervision", "/sante", "etat-supervision.txt", "seniors-alerte@",
                        "16 h 20"):
            self.assertIn(attendu, doc)

    def test_exp01_aide(self):
        for script, attendus in ((ETAT, ("--alerter", "26 heures", "8 jours", "21 jours", "10 %")),
                                 (CONTROLE, ("CRITICAL", "UNKNOWN", "--sans-sante", "NRPE"))):
            sortie = subprocess.run(  # noqa: S603
                [BASH, str(script), "--aide"], capture_output=True, text=True, timeout=30, check=True,
            ).stdout
            for attendu in attendus:
                with self.subTest(script=script.name, attendu=attendu):
                    self.assertIn(attendu, sortie)
