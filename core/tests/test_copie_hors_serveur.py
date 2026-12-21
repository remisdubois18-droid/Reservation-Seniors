"""Copie chiffrée des clés et des sauvegardes hors du serveur (audit du 21 décembre 2026, EXP-02) :
scripts/copie-hors-serveur.sh (commande seniors-copie-hors-serveur), reprise de l'outil du conservatoire.

Rien n'est installé : la sauvegarde de la base est remplacée par un faux backup.sh, les dossiers du serveur par des
dossiers temporaires (variables SENIORS_ESSAI_*). Les essais qui lancent le script demandent root (il l'exige).
"""

import datetime as dt
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from django.test import SimpleTestCase

from core.tests.test_relais import BASH, RACINE

SCRIPT = RACINE / "scripts" / "copie-hors-serveur.sh"
PHRASE = "Phrase d'été très longue, avec « guillemets »"
# Faux pg_dump : écrit ses arguments, puis des octets au hasard.
FAUX_PG_DUMP = """#!/usr/bin/env bash
echo "arguments : $* ; phrase dans l'environnement : ${SENIORS_COPIE_PHRASE:-non}"
head -c 4096 /dev/urandom
"""


@unittest.skipUnless(hasattr(os, "geteuid") and os.geteuid() == 0, "le script exige root")
class CopieHorsServeur(SimpleTestCase):
    def setUp(self):
        self.travail = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.travail, ignore_errors=True)
        for nom in ("config/seniors", "sauvegardes", "maison", "ouverture", "tmp"):
            (self.travail / nom).mkdir(parents=True)
        self.config = self.travail / "config" / "seniors"
        (self.config / "seniors.env").write_text(
            "SENIORS_SECRET_KEY=cle-secrete-tres-reconnaissable\nSENIORS_TOTP_KEY=cle-totp-reconnaissable\n",
            encoding="utf-8")
        self.sauvegardes = self.travail / "sauvegardes"
        self.backup = self.travail / "pg_dump"
        self.backup.write_text(FAUX_PG_DUMP, encoding="utf-8")
        self.backup.chmod(0o755)
        self.dossier = self.travail / "maison" / "seniors-a-copier"

    def lancer(self, *arguments, phrase=PHRASE):
        env = {
            **os.environ, "SENIORS_ESSAI_SAUVEGARDES": str(self.sauvegardes), "SENIORS_ESSAI_CONFIG": str(self.config),
            "SENIORS_ESSAI_PG_DUMP": str(self.backup), "SENIORS_COPIE_DESTINATION": str(self.travail / "maison"),
            "SENIORS_COPIE_OUVERTURE": str(self.travail / "ouverture"), "SENIORS_COPIE_TMP": str(self.travail / "tmp"),
            "SENIORS_COPIE_PHRASE": phrase,
        }
        resultat = subprocess.run(  # noqa: S603
            [BASH, str(SCRIPT), *arguments], env=env, capture_output=True, text=True, timeout=120, check=False,
        )
        return resultat.returncode, resultat.stdout + resultat.stderr

    def fichiers(self):
        cles = next(self.dossier.glob("seniors-cles-*.chiffre"), None)
        sauvegarde = next(self.dossier.glob("seniors-sauvegarde-*.chiffre"), None)
        return cles, sauvegarde

    def ouvert(self, sortie):
        for ligne in sortie.splitlines():
            if "Copie ouverte dans " in ligne:
                return Path(ligne.split("Copie ouverte dans ", 1)[1].rstrip(" :"))
        self.fail(sortie)

    def test_exp02_deux_fichiers_chiffres_separes_lisibles_par_le_seul_compte_choisi(self):
        code, sortie = self.lancer("--pour", "nobody")
        self.assertEqual(code, 0, sortie)
        cles, sauvegarde = self.fichiers()
        self.assertIsNotNone(cles)
        self.assertIsNotNone(sauvegarde)
        for fichier in (cles, sauvegarde):
            infos = fichier.stat()
            self.assertEqual((oct(infos.st_mode & 0o777), infos.st_uid), ("0o400", 65534))
            self.assertNotIn(b"reconnaissable", fichier.read_bytes())
            self.assertTrue(fichier.read_bytes().startswith(b"Salted__"))
        infos = self.dossier.stat()
        self.assertEqual((oct(infos.st_mode & 0o7777), infos.st_uid, infos.st_gid), ("0o750", 0, 65534))
        self.assertIn("support n° 1", sortie)
        self.assertIn("seniors-copie-hors-serveur --fait", sortie)
        # Sauvegarde faite à l'instant, pour cette copie seulement : rien de clair laissé sur le disque.
        self.assertEqual(list(self.sauvegardes.glob("*.dump")), [])
        self.assertEqual(list((self.travail / "tmp").iterdir()), [])
        # Empreintes SHA-256 des deux fichiers chiffrés, déposées avec eux.
        empreintes = next(self.dossier.glob("seniors-empreintes-*.sha256"))
        self.assertEqual(empreintes.stat().st_uid, 65534)
        verification = subprocess.run(  # noqa: S603
            [shutil.which("sha256sum") or "/usr/bin/sha256sum", "--check", "--strict", empreintes.name],
            cwd=self.dossier, capture_output=True, text=True, timeout=30, check=False,
        )
        self.assertEqual(verification.returncode, 0, verification.stdout)
        self.assertEqual(len(empreintes.read_text().splitlines()), 2)
        self.assertIn("seniors-empreintes-", sortie)

    def test_exp02_ouverture_avec_la_bonne_phrase_seulement(self):
        self.lancer("--pour", "nobody")
        cles, sauvegarde = self.fichiers()
        code, sortie = self.lancer("--ouvrir", str(cles))
        self.assertEqual(code, 0, sortie)
        ouvert = self.ouvert(sortie)
        self.assertEqual((ouvert / str(self.config).lstrip("/") / "seniors.env").read_bytes(),
                         (self.config / "seniors.env").read_bytes())
        self.assertRegex(sortie, r"(?m)^    install -d -m 0750 /etc/seniors && cp -a ")
        code, sortie = self.lancer("--ouvrir", str(sauvegarde))
        self.assertEqual(code, 0, sortie)
        self.assertIn("Empreinte du fichier conforme", sortie)
        self.assertIn("Empreinte de la sauvegarde conforme.", sortie)
        # La table des sessions n'est jamais copiée : pg_dump l'a reçue vide.
        ouvert = self.ouvert(sortie)
        dump = next(ouvert.glob("seniors-copie-*.dump")).read_bytes()
        self.assertTrue(dump.startswith(
            b"arguments : --exclude-table-data=django_session --exclude-table-data=core_sessionagent ; "
            b"phrase dans l'environnement : non\n"))
        self.assertRegex(sortie, r"(?m)^    /opt/seniors/current/scripts/restore\.sh /.*seniors-copie-.*\.dump$")
        code, sortie = self.lancer("--ouvrir", str(cles), phrase="Une autre phrase assez longue")
        self.assertEqual(code, 1)
        self.assertIn("phrase de passe différente", sortie)

    def test_exp02_fichier_abime_repere_avant_ouverture(self):
        self.lancer("--pour", "nobody")
        _cles, sauvegarde = self.fichiers()
        sauvegarde.chmod(0o600)
        with sauvegarde.open("r+b") as f:
            f.seek(100)
            f.write(b"\x00\x01\x02")
        code, sortie = self.lancer("--ouvrir", str(sauvegarde))
        self.assertEqual(code, 1)
        self.assertIn("est abîmé ou modifié", sortie)

    def test_exp02_base_injoignable_rien_prepare(self):
        self.backup.write_text("#!/usr/bin/env bash\nexit 1\n")
        code, sortie = self.lancer("--pour", "nobody")
        self.assertEqual(code, 1)
        self.assertIn("La sauvegarde de l'instant a échoué", sortie)
        self.assertFalse(self.dossier.exists())

    def test_exp02_sessions_jamais_copiees(self):
        texte = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("pg_dump --format=custom --no-owner --exclude-table-data=django_session", texte)
        self.assertIn("--exclude-table-data=core_sessionagent --dbname=", texte)
        self.assertNotIn("backup.sh", texte)

    def test_exp02_phrase_trop_courte_refusee(self):
        code, sortie = self.lancer("--pour", "nobody", phrase="courte")
        self.assertEqual(code, 1)
        self.assertIn("12 au moins", sortie)
        self.assertFalse(self.dossier.exists())

    def test_exp02_fait_retire_les_fichiers_et_note_la_date(self):
        self.lancer("--pour", "nobody")
        code, sortie = self.lancer("--etat")
        self.assertEqual(code, 1)
        self.assertIn("jamais faite", sortie)
        code, sortie = self.lancer("--fait")
        self.assertEqual(code, 0, sortie)
        self.assertFalse(self.dossier.exists())
        temoin = self.sauvegardes / "derniere-copie-hors-serveur"
        self.assertEqual(temoin.read_text().strip(), dt.datetime.now(dt.UTC).date().isoformat())
        code, sortie = self.lancer("--etat")
        self.assertEqual(code, 0, sortie)
        self.assertIn("dernière le", sortie)

    def test_exp02_dossier_renomme_par_le_compte_rien_retire(self):
        self.lancer("--pour", "nobody")
        renomme = self.dossier.with_name("autre-nom")
        self.dossier.rename(renomme)
        self.dossier.mkdir()
        (self.dossier / "a-moi").write_text("x")
        code, sortie = self.lancer("--fait")
        self.assertEqual(code, 0, sortie)
        self.assertIn("a été déplacé, renommé ou remplacé : rien n'a été retiré", sortie)
        self.assertTrue((self.dossier / "a-moi").exists())

    def test_exp02_en_retard_au_dela_de_8_jours(self):
        temoin = self.sauvegardes / "derniere-copie-hors-serveur"
        for jours, attendu in ((8, 0), (9, 1)):
            with self.subTest(jours=jours):
                jour = dt.datetime.now(dt.UTC).date() - dt.timedelta(days=jours)
                temoin.write_text(f"{jour.isoformat()}\n")
                self.assertEqual(self.lancer("--etat")[0], attendu)
        temoin.write_text("n'importe quoi\n")
        self.assertIn("date illisible", self.lancer("--etat")[1])

    def test_exp02_copie_par_la_dsi(self):
        code, sortie = self.lancer("--dsi")
        self.assertEqual(code, 0, sortie)
        self.assertIn("la DSI récupère elle-même chaque nuit", sortie)
        code, sortie = self.lancer("--etat")
        self.assertEqual(code, 0)
        self.assertIn("assurée par la DSI", sortie)

    def test_exp02_lien_pose_par_le_compte_ne_detourne_rien(self):
        # Le compte choisi pose, avant la préparation, un lien à la place du dossier de dépôt vers un dossier de root.
        cible = self.travail / "a-root"
        cible.mkdir(mode=0o700)
        (cible / "secret").write_text("ne pas toucher")
        self.dossier.symlink_to(cible)
        code, sortie = self.lancer("--pour", "nobody")
        self.assertEqual(code, 0, sortie)
        self.assertFalse(self.dossier.is_symlink())
        self.assertEqual(oct(cible.stat().st_mode & 0o777), "0o700")
        self.assertEqual(cible.stat().st_uid, 0)
        self.assertEqual([p.name for p in cible.iterdir()], ["secret"])


class ScriptCopieHorsServeur(SimpleTestCase):
    def test_exp02_aide_et_commande_installee(self):
        sortie = subprocess.run(  # noqa: S603
            [BASH, str(SCRIPT), "--aide"], capture_output=True, text=True, timeout=30, check=True,
        ).stdout
        for attendu in ("seniors-copie-hors-serveur --pour", "--fait", "--dsi", "--ouvrir", "PBKDF2",
                        "8 jours", "SENIORS_COPIE_PHRASE"):
            self.assertIn(attendu, sortie)
        commande = "/usr/local/bin/seniors-copie-hors-serveur"
        self.assertIn(f'"$SOURCE/scripts/copie-hors-serveur.sh" {commande}',
                      (RACINE / "deploy" / "install.sh").read_text(encoding="utf-8"))
        # Mise à jour et retour arrière : commandes de la version mise en service (scripts/lib/commun.sh).
        self.assertIn('installer_unites_et_commandes "$SOURCE"', (RACINE / "deploy" / "upgrade.sh").read_text(encoding="utf-8"))
        self.assertIn('"$dossier/scripts/copie-hors-serveur.sh" "$commandes/seniors-copie-hors-serveur"',
                      (RACINE / "scripts" / "lib" / "commun.sh").read_text(encoding="utf-8"))
        self.assertIn(commande, (RACINE / "deploy" / "desinstaller.sh").read_text(encoding="utf-8"))
        # Sauvegardes gardées à la désinstallation : la date de la dernière copie ne masque pas l'alerte après.
        self.assertIn('rm -f "$SENIORS_SAUVEGARDES/derniere-copie-hors-serveur"',
                      (RACINE / "deploy" / "desinstaller.sh").read_text(encoding="utf-8"))

    def test_exp02_la_phrase_ne_passe_jamais_par_la_ligne_de_commande(self):
        texte = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("-pass fd:3", texte)
        self.assertNotIn("-pass pass:", texte)
        self.assertNotIn("-k ", texte)
        self.assertIn("-pbkdf2 -iter 600000", texte)

    def test_exp02_aucune_cle_de_chiffrement_dans_le_depot(self):
        # Aucune phrase de passe ni clé de chiffrement des copies dans le dépôt : elle est tapée à l'écran.
        git = [shutil.which("git") or "/usr/bin/git", "ls-files"]
        suivis = subprocess.run(  # noqa: S603
            git, cwd=RACINE, capture_output=True, text=True, timeout=30, check=False,
        ).stdout.split()
        self.assertEqual([f for f in suivis if f.endswith((".chiffre", ".key", "privkey.pem"))], [])
        self.assertNotIn("SENIORS_COPIE_PHRASE=", (RACINE / "deploy" / "env" / "seniors.env.example").read_text())
