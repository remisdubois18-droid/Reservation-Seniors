"""Journaux techniques (audit du 21 décembre 2026, constat EXP-08) : les journaux du site (nginx) ont leur propre
dossier et leur propre règle de rotation (un fichier par jour, compressé), sans contredire celle de Debian ; la durée
de conservation, fixée par le RSSI et le DPO, est une valeur du serveur (SENIORS_JOURNAUX_JOURS), appliquée aussi au
journal du système (journald). Sans valeur, rien n'est inventé : règles de Debian et de systemd.
"""

import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import skipUnless

from django.test import SimpleTestCase

from core.tests.test_relais import RACINE, bash

LOGROTATE = shutil.which("logrotate") or ("/usr/sbin/logrotate" if Path("/usr/sbin/logrotate").exists() else None)


class JournauxTechniques(SimpleTestCase):
    def setUp(self):
        self.racine = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.racine, ignore_errors=True)
        self.env = self.racine / "seniors.env"

    def installer(self, contenu=""):
        self.env.write_text(contenu, encoding="utf-8")
        return bash('SENIORS_ENV_FICHIER="$1"; installer_regles_journaux "$2"', str(self.env), str(self.racine))

    def test_exp08_journaux_du_site_dans_leur_propre_dossier(self):
        for modele in ("seniors.conf", "seniors-frontal.conf"):
            texte = (RACINE / "deploy" / "nginx" / modele).read_text(encoding="utf-8")
            self.assertNotIn("/var/log/nginx/seniors-", texte)
            self.assertIn("access_log /var/log/nginx/seniors/seniors-access.log", texte)
        # Site écrit par une version plus ancienne : déplacé à la mise à jour.
        ancien = ("    access_log /var/log/nginx/seniors-access.log seniors if=$seniors_journal;\n"
                  "    error_log /var/log/nginx/seniors-error.log warn;\n")
        self.assertEqual(bash('printf %s "$1" | journaux_du_site_a_part', ancien),
                         "    access_log /var/log/nginx/seniors/seniors-access.log seniors if=$seniors_journal;\n"
                         "    error_log /var/log/nginx/seniors/seniors-error.log warn;\n")
        self.assertIn("journaux_du_site_a_part", bash("declare -f mettre_a_jour_site_nginx"))

    def test_exp08_sans_duree_fixee_regles_de_debian(self):
        self.assertIn("non fixée", self.installer(""))
        regle = (self.racine / "etc" / "logrotate.d" / "seniors").read_text(encoding="utf-8")
        self.assertIn("/var/log/nginx/seniors/seniors-*.log {", regle)
        for ligne in ("\tdaily\n", "\trotate 14\n", "\tcompress\n", "\tmissingok\n"):
            self.assertIn(ligne, regle)
        self.assertFalse((self.racine / "etc" / "systemd" / "journald.conf.d" / "seniors.conf").exists())
        self.assertTrue((self.racine / "var" / "log" / "nginx" / "seniors").is_dir())

    def test_exp08_duree_du_serveur_appliquee_partout(self):
        self.assertEqual(self.installer('SENIORS_JOURNAUX_JOURS="365"\nSENIORS_JOURNAL_SYSTEME_TAILLE=2G\n'),
                         "365 jours\n")
        regle = (self.racine / "etc" / "logrotate.d" / "seniors").read_text(encoding="utf-8")
        self.assertIn("\trotate 365\n\tmaxage 365\n", regle)
        journald = (self.racine / "etc" / "systemd" / "journald.conf.d" / "seniors.conf").read_text(encoding="utf-8")
        self.assertIn("[Journal]\nMaxRetentionSec=365day\nSystemMaxUse=2G\n", journald)
        # Valeur retirée : le réglage du journal du système disparaît.
        self.installer("SENIORS_JOURNAUX_JOURS=\n")
        self.assertFalse((self.racine / "etc" / "systemd" / "journald.conf.d" / "seniors.conf").exists())

    def test_exp08_valeurs_invalides_ignorees(self):
        for jours in ("0", "4000", "abc", "30; rm -rf /", "-5"):
            with self.assertRaises(AssertionError):
                bash('duree_journaux_valide "$1"', jours)
        for taille in ("2T", "0G", "1.5G", "G"):
            with self.assertRaises(AssertionError):
                bash('taille_journal_valide "$1"', taille)
        self.installer("SENIORS_JOURNAUX_JOURS=abc\n")
        self.assertIn("\trotate 14\n", (self.racine / "etc" / "logrotate.d" / "seniors").read_text(encoding="utf-8"))

    @skipUnless(LOGROTATE, "logrotate absent")
    def test_exp08_aucun_conflit_avec_la_regle_de_debian(self):
        self.installer('SENIORS_JOURNAUX_JOURS=90\n')
        journaux = self.racine / "var" / "log" / "nginx"
        (journaux / "seniors" / "seniors-access.log").write_text("x\n")
        (journaux / "access.log").write_text("x\n")
        regles = self.racine / "regles"
        regles.mkdir()
        (regles / "nginx").write_text(f"{journaux}/*.log {{\n\tdaily\n\trotate 14\n\tmissingok\n}}\n")
        (regles / "seniors").write_text(
            (self.racine / "etc" / "logrotate.d" / "seniors").read_text().replace("/var/log/nginx", str(journaux)))
        resultat = subprocess.run(  # noqa: S603
            [LOGROTATE, "-d", "-s", str(self.racine / "etat"), str(regles)],
            capture_output=True, text=True, timeout=60, check=False,
        )
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertNotIn("duplicate", resultat.stderr)
        self.assertIn("(90 rotations)", resultat.stderr)

    def test_exp08_reglable_par_les_scripts_d_installation(self):
        systeme = (RACINE / "deploy" / "regler-systeme.sh").read_text(encoding="utf-8")
        self.assertIn("--journaux-jours", systeme)
        self.assertIn("regler \"$SENIORS_ENV_FICHIER\" SENIORS_JOURNAUX_JOURS", systeme)
        for script in ("regler-systeme.sh", "install.sh", "upgrade.sh"):
            self.assertIn('installer_regles_journaux ""', (RACINE / "deploy" / script).read_text(encoding="utf-8"))
        modele = (RACINE / "deploy" / "env" / "seniors.env.example").read_text(encoding="utf-8")
        self.assertIn("\nSENIORS_JOURNAUX_JOURS=\n", modele)

    def test_exp08_documents_a_jour(self):
        from core.tests.test_kit import DAT, texte_word

        dat = texte_word(DAT)
        self.assertIn("/var/log/nginx/seniors/", dat)
        self.assertIn("SENIORS_JOURNAUX_JOURS", dat)
        self.assertNotIn("Selon la DSI", dat.split("Journal de l'application", 1)[1].split("Journal des actions", 1)[0])
        procedure = (RACINE / "docs" / "exploitation" / "dossier-exploitation.md").read_text(encoding="utf-8")
        self.assertIn("--journaux-jours <jours>", procedure)
        self.assertIn("serveur de journaux", procedure)

    def test_exp08_anciens_journaux_ranges_pour_etre_purges(self):
        # Relecture séparée : sans ce rangement, les rotations de l'ancien emplacement resteraient sans fin.
        ancien = self.racine / "var" / "log" / "nginx"
        nouveau = ancien / "seniors"
        nouveau.mkdir(parents=True)
        (nouveau / "seniors-access.log").write_text("nouveau\n")
        for nom, contenu in (("seniors-access.log", "courant"), ("seniors-access.log.1", "un"),
                             ("seniors-access.log.2.gz", "deux"), ("seniors-access.log.14.gz", "quatorze"),
                             ("seniors-error.log", "erreurs"), ("access.log", "autre site")):
            (ancien / nom).write_text(contenu)
        bash('SENIORS_JOURNAUX_SITE=/var/log/nginx/seniors; ranger_anciens_journaux_du_site "$1"', str(self.racine))
        self.assertEqual(sorted(p.name for p in ancien.iterdir() if p.is_file()), ["access.log"])
        attendus = {"seniors-access.log": "nouveau\n", "seniors-access.log.1": "courant",
                    "seniors-access.log.2": "un", "seniors-access.log.3.gz": "deux",
                    "seniors-access.log.15.gz": "quatorze", "seniors-error.log.1": "erreurs"}
        self.assertEqual({p.name: p.read_text() for p in nouveau.iterdir()}, attendus)
        # Deuxième passage : rien ne bouge.
        (ancien / "seniors-access.log.1").write_text("ne pas toucher")
        bash('SENIORS_JOURNAUX_SITE=/var/log/nginx/seniors; ranger_anciens_journaux_du_site "$1"', str(self.racine))
        self.assertEqual((nouveau / "seniors-access.log.2").read_text(), "un")
        self.assertIn('ranger_anciens_journaux_du_site ""', bash("declare -f mettre_a_jour_site_nginx"))

    def test_exp08_duree_appliquee_meme_aux_journaux_vides(self):
        # maxage n'agit que les jours de rotation : un journal d'erreurs souvent vide tourne quand même chaque jour.
        self.installer("SENIORS_JOURNAUX_JOURS=30\n")
        regle = (self.racine / "etc" / "logrotate.d" / "seniors").read_text(encoding="utf-8")
        self.assertIn("\tifempty\n", regle)
        self.assertNotIn("notifempty", regle)
        # Aucun reste du fichier provisoire là où logrotate lit ses règles.
        self.assertEqual(sorted(p.name for p in (self.racine / "etc" / "logrotate.d").iterdir()), ["seniors"])
        self.assertEqual([p.name for p in (self.racine / "etc").iterdir() if p.name.startswith(".seniors")], [])
