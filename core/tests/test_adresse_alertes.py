"""Adresse qui reçoit les alertes, demandée par les scripts du serveur (deploy/install.sh, regler-messagerie.sh,
upgrade.sh et le script de mise à jour du kit) puis écrite par « seniors-manage regler_alertes »."""

import os
import pty
import re
import shutil
import subprocess
import tempfile
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase

from core.models import Evenement, Parametres

RACINE = Path(settings.BASE_DIR)
BASH = shutil.which("bash") or "/bin/bash"
DSI = "dsiinfra@mairie-montlucon.fr"


def au_clavier(commande, frappe, env):
    """Lance une commande avec un clavier simulé (pseudo-terminal) ; renvoie sa sortie et son texte à l'écran."""
    maitre, esclave = pty.openpty()
    try:
        os.write(maitre, frappe.encode())
        resultat = subprocess.run(  # noqa: S603
            commande, stdin=esclave, capture_output=True, text=True, timeout=60, env=env, check=False)
    finally:
        os.close(maitre)
        os.close(esclave)
    return resultat


class ReglerAlertesTests(TestCase):
    def regler(self, *arguments):
        sortie = StringIO()
        call_command("regler_alertes", *arguments, stdout=sortie)
        reglages = Parametres.objects.get(pk=1)
        return reglages.adresses_alertes, reglages.alerte_securite_email, sortie.getvalue()

    def en_place(self, pannes, securite):
        reglages = Parametres.charger()
        reglages.adresses_alertes, reglages.alerte_securite_email = pannes, securite
        reglages.save()

    def test_une_reponse_remplit_les_deux_reglages(self):
        pannes, securite, sortie = self.regler(DSI)
        self.assertEqual((pannes, securite), (DSI, DSI))
        self.assertIn(DSI, sortie)
        self.assertEqual(Evenement.objects.filter(action="parametres_modifies").count(), 1)

    def test_plusieurs_adresses_la_premiere_pour_la_securite(self):
        self.assertEqual(self.regler("a@ville.fr , b@ville.fr")[:2], ("a@ville.fr, b@ville.fr", "a@ville.fr"))

    def test_aucun_retire_les_deux(self):
        self.en_place(DSI, DSI)
        pannes, securite, sortie = self.regler("aucun")
        self.assertEqual((pannes, securite), ("", ""))
        self.assertIn("aucune adresse", sortie)

    def test_adresse_de_securite_reglee_a_part_gardee(self):
        self.en_place("a@ville.fr", "rssi@ville.fr")
        self.assertEqual(self.regler("b@ville.fr")[:2], ("b@ville.fr", "rssi@ville.fr"))

    def test_memes_adresses_redonnees_rien_ne_change(self):
        for pannes, securite in (("a@ville.fr, b@ville.fr", "b@ville.fr"), ("a@ville.fr", "")):
            with self.subTest(securite=securite):
                self.en_place(pannes, securite)
                self.assertEqual(self.regler(pannes)[:2], (pannes, securite))
        self.assertEqual(self.regler("b@ville.fr")[:2], ("b@ville.fr", ""))  # tous les administrateurs : gardé

    def test_si_vide_ne_remplace_pas_une_adresse_de_securite_seule(self):
        self.en_place("", "rssi@ville.fr")
        self.assertEqual(self.regler("--si-vide", DSI)[:2], ("", "rssi@ville.fr"))

    def test_si_vide_ne_remplace_rien(self):
        self.en_place("a@ville.fr", "rssi@ville.fr")
        self.assertEqual(self.regler("--si-vide", DSI)[:2], ("a@ville.fr", "rssi@ville.fr"))
        self.assertFalse(Evenement.objects.filter(action="parametres_modifies").exists())

    def test_adresse_invalide_refusee_sans_rien_changer(self):
        for mauvaise in ("pas une adresse", "a@ville.fr, x"):
            with self.subTest(mauvaise), self.assertRaises(CommandError):
                self.regler(mauvaise)
        self.assertEqual(Parametres.charger().adresses_alertes, "")


class QuestionAlertesTests(SimpleTestCase):
    """Fonctions de scripts/lib/reponses.sh et de deploy/install.sh, avec une base remplacée."""

    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.dossier = Path(dossier.name)
        # Base du serveur remplacée : l'adresse « déjà réglée » est celle du fichier en-place.
        self.env = {**os.environ, "EN_PLACE": str(self.dossier / "en-place")}

    def commande(self, corps, *arguments):
        debut = ('. "$1/scripts/lib/commun.sh"; . "$1/scripts/lib/reponses.sh"; '
                 'runuser() { cat "$EN_PLACE" 2>/dev/null; }; '
                 f'ALERTES_REPERE="{self.dossier}/repere"; ')
        return [BASH, "-c", debut + corps, "_", str(RACINE), *arguments]

    def question(self, frappe):
        return au_clavier(self.commande('question_alertes_mise_a_jour "$1"'), frappe, self.env)

    def test_entree_garde_l_adresse_proposee(self):
        resultat = self.question("\n")
        self.assertEqual(resultat.stdout.strip(), DSI, resultat.stderr)

    def test_autre_reponse_et_erreur_de_frappe(self):
        self.assertEqual(self.question("a@ville.fr, b@ville.fr\n").stdout.strip(), "a@ville.fr, b@ville.fr")
        self.assertEqual(self.question("aucun\n").stdout.strip(), "aucun")
        resultat = self.question("faute\ndsi@ville.fr\n")
        self.assertEqual(resultat.stdout.strip(), "dsi@ville.fr")
        self.assertIn("Adresse e-mail invalide", resultat.stderr)

    def test_pas_de_question_si_deja_reglee_ou_deja_posee(self):
        (self.dossier / "en-place").write_text("dsi@ville.fr\n")
        self.assertEqual(self.question("\n").stdout, "")
        (self.dossier / "en-place").unlink()
        (self.dossier / "repere").touch()
        self.assertEqual(self.question("\n").stdout, "")

    def test_pas_de_question_sans_clavier(self):
        resultat = subprocess.run(  # noqa: S603
            self.commande('question_alertes_mise_a_jour "$1"'), stdin=subprocess.DEVNULL, capture_output=True,
            text=True, timeout=30, env=self.env, check=False)
        self.assertEqual((resultat.returncode, resultat.stdout), (0, ""), resultat.stderr)

    def installation(self, frappe, *, oui="0", gardee="", fichier="/root/gardees"):
        """Reprise puis question de deploy/install.sh ; renvoie la réponse retenue."""
        texte = (RACINE / "deploy" / "install.sh").read_text(encoding="utf-8")
        fonctions = "\n".join(re.search(rf"(?ms)^{nom}\(\) \{{.*?^\}}", texte)[0]
                              for nom in ("reprendre_alertes", "question_alertes"))
        corps = (f'set -Eeuo pipefail; SOURCE="$1"; SEULEMENT_MESSAGERIE=0; OUI={oui}; R_ALERTES_EMAIL="{gardee}"\n'
                 f'SENIORS_REPONSES=/root/gardees; FICHIER_REPONSES="{fichier}"\n{fonctions}\n'
                 'reprendre_alertes; question_alertes; echo "=$R_ALERTES_EMAIL"')
        resultat = au_clavier(self.commande(corps), frappe, self.env)
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        return resultat.stdout.strip()[1:]

    def test_installation_adresse_de_l_application_avant_la_reponse_gardee(self):
        self.assertEqual(self.installation("\n"), DSI)
        self.assertEqual(self.installation("\n", gardee="ancienne@ville.fr"), "ancienne@ville.fr")
        self.assertEqual(self.installation("", oui="1"), "")
        (self.dossier / "en-place").write_text("nouvelle@ville.fr\n")
        self.assertEqual(self.installation("\n", gardee="ancienne@ville.fr"), "nouvelle@ville.fr")
        self.assertEqual(self.installation("", oui="1", gardee="ancienne@ville.fr"), "")  # rien d'écrit
        self.assertEqual(self.installation("", oui="1", gardee="dsi@ville.fr", fichier="/root/choisi"), "dsi@ville.fr")

    def test_reponses_entre_crochets_jamais_en_double(self):
        """La procédure dit d'écrire la réponse en entier, même si elle est proposée."""
        texte = (RACINE / "deploy" / "install.sh").read_text(encoding="utf-8")
        fonctions = "\n".join(re.search(rf"(?ms)^{nom}\(\) \{{.*?^\}}", texte)[0]
                              for nom in ("demander", "demander_valide"))
        fonctions = "explication() { :; }; " + fonctions
        corps = (f'set -Eeuo pipefail; OUI=0; port() {{ [[ "$1" =~ ^[0-9]+$ && "$1" -le 65535 ]]; }}\n{fonctions}\n'
                 'R=587; demander_valide R Port port "Port invalide"; echo "=$R"')
        for frappe, attendu in (("587\n", "587"), ("\n", "587"), ("25\n", "25"), ("faux\n\n", "587"), ("aucun\n\n", "587")):
            with self.subTest(frappe):
                resultat = au_clavier(self.commande(corps), frappe, self.env)
                self.assertEqual(resultat.stdout.strip().splitlines()[-1], f"={attendu}", resultat.stderr)
        corps = f'set -Eeuo pipefail; OUI=0\n{fonctions}\nR=10.0.0.5; demander R Relais; echo "=$R"'
        self.assertEqual(au_clavier(self.commande(corps), "aucun\n", self.env).stdout.strip().splitlines()[-1], "=")

    def test_repere_garde_seulement_pour_aucun(self):
        """Une base restaurée sans adresse doit faire reposer la question : seul « aucun » la retient."""
        for reponse, attendu in (("aucun", True), (DSI, False)):
            with self.subTest(reponse):
                subprocess.run(  # noqa: S603
                    self.commande('gerer() { echo fait; }; regler_alertes "$2"', reponse), timeout=30, env=self.env,
                    capture_output=True, check=True)
                self.assertEqual((self.dossier / "repere").exists(), attendu)

    def test_echec_d_ecriture_annonce_sans_arreter(self):
        resultat = subprocess.run(  # noqa: S603
            self.commande('set -Eeuo pipefail; gerer() { echo "base absente"; return 1; }; regler_alertes "$2"; echo suite',
                          DSI), timeout=30, env=self.env, capture_output=True, text=True, check=False)
        self.assertEqual((resultat.returncode, resultat.stdout.strip()), (0, "suite"))
        self.assertIn("base absente", resultat.stderr)

    def test_reponses_acceptees(self):
        dix = ",".join(f"a{n}@ville.fr" for n in range(10))
        cas = {"": True, "aucun": True, "Aucun": True, DSI: True, "a@ville.fr, b@ville.fr": True, dix: True,
               dix + ",z@ville.fr": False, "faute": False, "a@ville..fr": False, "a@ville.fr;b@ville.fr": False, "a@ville.fr,,b@ville.fr": False,
               "a@ville.fr\nb@ville.fr": False}
        for texte, attendu in cas.items():
            with self.subTest(texte):
                code = subprocess.run(  # noqa: S603
                    self.commande('alertes_valides "$2"', texte), timeout=30, env=self.env, check=False).returncode
                self.assertEqual(code == 0, attendu)

    def test_adresse_proposee_ecrite_a_un_seul_endroit(self):
        """Une proposition du modèle de réponses, jamais une valeur en dur dans l'application ou un autre script."""
        fichiers = [f for dossier in ("deploy", "scripts", "core", "accueil", "config") if (RACINE / dossier).is_dir()
                    for f in (RACINE / dossier).rglob("*")
                    if f.suffix in (".py", ".sh", ".html") and "tests" not in f.parts]
        trouves = [(f.relative_to(RACINE).as_posix(), ligne) for f in fichiers
                   for ligne in f.read_text(encoding="utf-8").splitlines() if DSI in ligne]
        self.assertEqual(trouves, [("deploy/install.sh", f"ALERTES_EMAIL={DSI}")])
