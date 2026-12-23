"""Kit remis à la DSI (kit-RESSE-<version>.zip) et procédure d'exploitation qui le décrit.

- la procédure (docs/exploitation/dossier-exploitation.md) : versions cohérentes, sommaire qui mène à ses titres,
  messages cités qui existent mot pour mot dans les scripts et les écrans, fichiers de l'annexe 1 mis dans le kit par
  scripts/build_release.sh ;
- le modèle du fichier de réponses (deploy/install.sh --modele) : les mêmes clés que l'installation, rempli pour
  seniors.montlucon.fr ;
- les deux scripts de mise à jour sans question (modèle scripts/mise-a-jour-automatique.sh) : le modèle refuse de
  servir ; une fois rempli, le script de l'application refuse une archive abîmée, ne réinstalle pas la version en
  service, met à jour sinon, ne touche jamais à Debian et ne pose que la question de l'adresse des alertes ; celui du système met à jour Debian sans jamais toucher à
  l'application (essais en root seulement : le script l'exige) ;
- les valeurs communes à tous les documents d'exploitation (audit du 21 décembre 2026, EXP-06) : expéditeur des
  e-mails, fréquence des copies, migrations de chaque version (liste des versions qui ne changent pas la base), statut
  de la procédure ; documents Word sans compte de service nominatif (EXP-07) ni renvoi abîmé.
"""

import hashlib
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path
from unittest import skipUnless

from django.test import SimpleTestCase

from core.tests.test_adresse_alertes import au_clavier
from core.tests.test_relais import BASH, RACINE, bash

DOSSIER = RACINE / "docs" / "exploitation" / "dossier-exploitation.md"
BUILD = RACINE / "scripts" / "build_release.sh"
AUTO = RACINE / "scripts" / "mise-a-jour-automatique.sh"
COMMUN = RACINE / "scripts" / "lib" / "commun.sh"
FICHIERS_DU_CODE = [
    *sorted((RACINE / "deploy").glob("*.sh")),
    *sorted((RACINE / "scripts").glob("*.sh")),
    *sorted((RACINE / "scripts" / "lib").glob("*.sh")),
    *sorted(RACINE.glob("*/management/commands/*.py")),
    *sorted(RACINE.glob("*/*.py")),
    *sorted(RACINE.glob("*/services/*.py")),
    *sorted(RACINE.glob("*/templates/**/*.html")),
    *sorted(RACINE.glob("*/templates/**/*.txt")),
]

# Messages affichés par les scripts ou les écrans, cités tels quels dans la procédure.
MESSAGES = [
    "Activités Seniors : mise à jour de l'APPLICATION seulement, vers la version",
    "Activités Seniors : mise à jour du SYSTÈME seulement (logiciels de Debian), sans question.",
    "(empreinte conforme).",
    "Version en service :",
    "Kit trouvé, mais pas celui attendu",
    "Activités Seniors n'est pas installé sur ce serveur",
    "✓ déjà à jour",
    "Bilan de la mise à jour de l'application :",
    "Bilan de la mise à jour du système :",
    "Mise à jour de l'application terminée.",
    "Mise à jour du système terminée.",
    "INTERVENTION nécessaire",
    "Journal de cette mise à jour :",
    "remise en service",
    "base de données déjà modifiée par la",
    "est plus ancien que la version en service",
    "Une mise à jour est déjà en cours sur ce serveur",
    "NE RÉPOND PAS",
    "Mise à jour vers",
    "Conservation des données des participants, cette nuit à 0 h 20 (définitif) :",
    "Ce script doit être lancé en root",
    "Version installée :",
    "Pour confirmer, tapez",
    "(autre chose = annuler) :",
    "Activités Seniors est désinstallé : plus aucune donnée de l'application sur ce serveur.",
    "Annulé : rien n'a été supprimé.",
    "Pour réinstaller (les réglages gardés seront proposés)",
    "Installer ces mises à jour maintenant ?",
    "L'application peut s'interrompre une minute.",
    "Debian est à jour : aucune mise à jour en attente.",
    "Les dépôts de Debian ne répondent pas",
    "Correctifs automatiques    : actifs (chaque matin)",
    "Correctifs automatiques    : NON actifs",
    "Redémarrage du serveur     : ",
    "Un autre réglage",
    "Serveur du relais (vide = régler plus tard)",
    "Port (587 = STARTTLS, 465 = SSL, 25 = sans chiffrement)",
    "Mot de passe du relais (saisie masquée",
    "Adresse d'expédition",
    "Nom affiché de l'expéditeur",
    "Adresse IP du relais de la DSI placé devant ce serveur (Entrée = aucun)",
    "Le garder ?",
    "Votre choix [1/2/3]",
    "Son adresse e-mail professionnelle",
    "Lancer l'installation ? o = oui, c = corriger une réponse, a = abandonner",
    "Vérifications réussies",
    "Installation terminée : https://",
    "Fichier introuvable ou illisible",
    "Corriger les réglages de la messagerie et réessayer ?",
    "Activités Seniors : ouverture sur l'extérieur",
    "Adresse invalide",
    "Rien à changer : le site est déjà ouvert ainsi.",
    "Informations à donner à la personne qui gère le relais (Nginx Proxy Manager) :",
    "Nom du site (Domain Names)",
    "Adresse du serveur (Forward Hostname / IP)",
    "Écrit : ",
    "Réglages de Rendevo (le site du conservatoire) repris de",
    "Groupe des agents autorisés",
    "Adresse pour l'essai",
    "Enregistrer ? o = oui, c = corriger une réponse, a = abandonner [o/c/a]",
    "trouvée dans l'annuaire",
    "Connexion par l'annuaire prête : l'administrateur peut rattacher les comptes des agents.",
    "Liaison SANS chiffrement",
    "Réglages du conservatoire introuvables",
    "est une adresse IP",
    "Corriger les réglages de l'annuaire et réessayer ?",
    "L'annuaire ne répond pas",
    "Annuaire de la collectivité (mot de passe Windows)",
    "Connexion refusée : vérifiez l’adresse e-mail et le mot de passe.",
    "Votre accès à Activités Seniors",
    "Votre mot de passe est enregistré",
    "Réinitialiser la double authentification",
    "Lien pour choisir le mot de passe",
    "Fiche écrite dans :",
    "Phrase de passe des copies (12 caractères au moins, rien ne s'affiche) :",
    "Deux fichiers chiffrés sont prêts dans",
    "Copie hors du serveur notée le",
    "Les deux saisies diffèrent",
    "La sauvegarde de l'instant a échoué",
    "OK - Activités Seniors : site, sauvegarde (",
    "CRITICAL - Activités Seniors : ",
    "MISE À JOUR ARRÊTÉE pendant",
    "a modifié la base de données",
    "Revenir quand même au code seul, sans restaurer la base ?",
    "Phrase de passe de la dernière copie (12 caractères au moins, rien ne s'affiche) :",
    "La même phrase, une seconde fois :",
    "Dernière copie chiffrée :",
    "Place insuffisante dans",
    "Empreinte de la sauvegarde conforme.",
    "Empreinte SHA-256 de la copie conforme.",
    "Copie restaurée dans la base temporaire.",
    "anonymisée(s) de nouveau.",
    "secret(s) de double authentification lisible(s).",
    "L'application répond.",
    "Clé du serveur différente",
    "Journaux techniques : durée",
    "ancienne(s) base(s) gardée(s)",
]


def texte_du_code():
    return "\n".join(f.read_text(encoding="utf-8", errors="replace") for f in FICHIERS_DU_CODE if f.is_file())


class ProcedureExploitation(SimpleTestCase):
    def setUp(self):
        self.texte = DOSSIER.read_text(encoding="utf-8")

    def test_versions_coherentes(self):
        version = re.search(r'^version-document: "(\d+\.\d+)"$', self.texte, re.M).group(1)
        historique = self.texte.split("::: {.tableau .historique}", 1)[1].split(":::", 1)[0]
        premiere = [ligne for ligne in historique.splitlines() if ligne.startswith("|")][2]
        self.assertTrue(premiere.startswith(f"| {version} "), premiere)
        self.assertIn("## 1. Ce qui change dans la version @VERSION@ {#change}", self.texte)
        self.assertLessEqual(set(re.findall(r"@[A-Z]+@", self.texte)), {"@VERSION@", "@DOCVERSION@"})
        self.assertIn("@VERSION@", self.texte)

    def test_sommaire_mene_aux_titres(self):
        sommaire = self.texte.split("::: sommaire", 1)[1].split(":::", 1)[0]
        liens = re.findall(r"\]\(#([a-z0-9-]+)\)", sommaire)
        self.assertGreaterEqual(len(liens), 10)
        for ident in liens:
            self.assertRegex(self.texte, rf"(?m)^## .*\{{#{ident}( [^}}]*)?\}}$", f"aucun titre {{#{ident}}}")

    def test_messages_cites_existent_dans_le_code(self):
        code = texte_du_code()
        # Lignes de la procédure recollées : un message peut y être coupé en fin de ligne.
        procedure = re.sub(r"[ \t]*\n[ \t]*", " ", self.texte)
        for message in MESSAGES:
            with self.subTest(message=message):
                self.assertIn(message, procedure, "message absent de la procédure (liste à tenir à jour)")
                self.assertIn(message, code, "message cité par la procédure mais absent des scripts et des écrans")

    def test_fichiers_de_l_annexe_mis_dans_le_kit(self):
        annexe = self.texte.split("{#annexe-1", 1)[1].split("## Annexe 2", 1)[0]
        fichiers = re.findall(r"(?m)^\| `([^`]+)`", annexe)
        self.assertGreaterEqual(len(fichiers), 13)
        build = BUILD.read_text(encoding="utf-8")
        attendus = {
            "seniors-@VERSION@.tar.gz": 'NOM="seniors-$VERSION"',
            "seniors-@VERSION@-source.tar.gz": 'SOURCE_NOM="$NOM-source"',
            "Seniors-mise-a-jour-application-@VERSION@.sh": 'SCRIPT_APPLI="Seniors-mise-a-jour-application-$VERSION.sh"',
            "Seniors-mise-a-jour-systeme-@VERSION@.sh": 'SCRIPT_SYSTEME="Seniors-mise-a-jour-systeme-$VERSION.sh"',
            "PRJ-RESSE-Procedure-Exploitation-v1.0.docx": 'PROCEDURE_WORD="docs/exploitation/PRJ-RESSE-Procedure-Exploitation-v1.0.docx"',
        }
        for chemin in fichiers:
            fichier = chemin.rsplit("/", 1)[-1]
            with self.subTest(fichier=chemin):
                self.assertIn(attendus.get(fichier, fichier), build)
        word = (RACINE / "scripts" / "fabriquer-procedure-word.sh").read_text(encoding="utf-8")
        self.assertIn('DOCX="$SORTIE/DSI_Procedure-Exploitation-Seniors_v$VERSION_DOC.docx"', word)
        self.assertIn('KIT="kit-RESSE-$VERSION.zip"', build)

    def test_kit_range_en_deux_parties_comme_le_conservatoire(self):
        # Même forme que le kit de Rendevo : serveur/ (ce qui sert sur le serveur) et documentation/ (ce qui se lit).
        build = BUILD.read_text(encoding="utf-8")
        self.assertIn('KIT_SERVEUR="$KIT_DOSSIER/serveur"', build)
        self.assertIn('KIT_DOC="$KIT_DOSSIER/documentation"', build)
        self.assertIn('"$KIT_SERVEUR/seniors-fiche-infos.sh"', build)
        self.assertIn('"$KIT_DOC/code-source/"', build)
        annexe = self.texte.split("{#annexe-1", 1)[1].split("## Annexe 2", 1)[0]
        for chemin in ("serveur/seniors-fiche-infos.sh", "serveur/SHA256SUMS", "documentation/GUIDE-INSTALLATION-SIMPLE.md"):
            self.assertIn(f"`{chemin}`", annexe)
        for script in ("assistant.sh", "regler-systeme.sh", "regler-annuaire.sh", "regler-ouverture.sh"):
            self.assertTrue((RACINE / "deploy" / script).is_file(), script)

    def test_rien_n_est_depose_hors_de_root(self):
        # Les fichiers copiés par la personne vont dans /root/ ; la procédure ne fait rien déposer ailleurs.
        for ligne in self.texte.splitlines():
            if ligne.startswith("**Faire :**") and "copier" in ligne and "/root/" not in ligne:
                self.assertNotRegex(ligne, r"dans `/(?!root)", ligne)


class ScriptsDuKit(SimpleTestCase):
    def test_aides_et_refus_hors_root(self):
        for script in (RACINE / "scripts" / "seniors-fiche-infos.sh", RACINE / "deploy" / "regler-systeme.sh",
                       RACINE / "deploy" / "assistant.sh"):
            with self.subTest(script=script.name):
                aide = subprocess.run([BASH, str(script), "--aide"], capture_output=True, text=True,  # noqa: S603
                                      timeout=30, check=True)
                self.assertIn("Activités Seniors" if script.name != "seniors-fiche-infos.sh" else "Montluçon",
                              aide.stdout)
        if os.geteuid() != 0:
            refus = subprocess.run([BASH, str(RACINE / "scripts" / "seniors-fiche-infos.sh")],  # noqa: S603
                                   capture_output=True, text=True, timeout=30, check=False)
            self.assertEqual(refus.returncode, 1)
            self.assertIn("À lancer en root", refus.stderr)

    @skipUnless(os.geteuid() == 0, "essai en root seulement")
    def test_fiche_sans_secret(self):
        with tempfile.TemporaryDirectory() as tmp:
            racine = Path(tmp) / "opt"
            (racine / "current").mkdir(parents=True)
            (racine / "current" / "VERSION").write_text("1.0.0\n")
            env = Path(tmp) / "seniors.env"
            env.write_text(
                "SENIORS_SITE_URL=https://seniors.montlucon.fr\nSENIORS_SMTP_HOST=mail.montlucon.com\n"
                "SENIORS_SMTP_PASSWORD=secret-a-ne-pas-montrer\nSENIORS_LDAP_URI=ldap://dc01.montlucon.local:389\n"
                "SENIORS_LDAP_TLS=non\nSENIORS_LDAP_BIND_PASSWORD=autre-secret\n"
            )
            resultat = subprocess.run(  # noqa: S603
                [BASH, str(RACINE / "scripts" / "seniors-fiche-infos.sh")], capture_output=True, text=True,
                timeout=60, check=False,
                env={**os.environ, "SENIORS_FICHE_ENV": str(env), "SENIORS_FICHE_RACINE": str(racine),
                     "SENIORS_FICHE_SORTIE": tmp},
            )
            self.assertEqual(resultat.returncode, 0, resultat.stderr)
            self.assertIn("seniors.montlucon.fr", resultat.stdout)
            self.assertIn("Connexion sans chiffrement décidée par la DSI", resultat.stdout)
            self.assertIn("Fiche écrite dans :", resultat.stdout)
            self.assertNotIn("secret", resultat.stdout)


class ModeleDesReponses(SimpleTestCase):
    def test_memes_cles_que_l_installation_et_site_rempli(self):
        modele = subprocess.run(  # noqa: S603
            [BASH, str(RACINE / "deploy" / "install.sh"), "--modele"],
            capture_output=True, text=True, check=True, timeout=30,
        ).stdout
        cles = re.findall(r"(?m)^([A-Z_]+)=", modele)
        self.assertEqual(cles, bash('printf "%s\\n" "${REPONSES_CLES[@]}"').split())
        self.assertIn("NOM_DU_SITE=seniors.montlucon.fr\n", modele)
        self.assertNotRegex(modele, r"(?m)^[A-Z_]*(PASSWORD|MDP)[A-Z_]*=")
        with tempfile.NamedTemporaryFile("w", suffix=".conf", encoding="utf-8") as fichier:
            fichier.write(modele)
            fichier.flush()
            lu = bash('lire_reponses "$1"; echo "$R_NOM_DU_SITE|$R_COLLECTIVITE|$R_EXPEDITEUR_NOM"', fichier.name)
        self.assertEqual(lu.strip(), "seniors.montlucon.fr|Ville de Montluçon|Service Seniors")


class MiseAJourAutomatique(SimpleTestCase):
    def test_le_modele_refuse_de_servir(self):
        resultat = subprocess.run([BASH, str(AUTO)], capture_output=True, text=True, timeout=30, check=False)  # noqa: S603
        self.assertEqual(resultat.returncode, 1)
        self.assertIn("modèle des scripts de mise à jour", resultat.stderr)

    def test_aide(self):
        resultat = subprocess.run([BASH, str(AUTO), "--aide"], capture_output=True, text=True, timeout=30, check=True)  # noqa: S603
        self.assertIn("Seule question possible, une seule fois", resultat.stdout)

    # --- Essais complets, en root (le script l'exige) ----------------------------------------------------------------

    def _preparer(self, dossier, en_service="0.2.3", upgrade_reussit=True, base_modifiee=False, debian_ko=False,
                  meme_code=True, partie="application", noyau_nouveau=False,
                  questions=False):
        """Faux serveur (racine de l'application) et faux kit 9.9.9 ; renvoie le script rempli et son environnement."""
        racine = dossier / "opt"
        (racine / "releases" / en_service).mkdir(parents=True)
        (racine / "releases" / en_service / "VERSION").write_text(en_service + "\n")
        (racine / "current").symlink_to(racine / "releases" / en_service)
        source = dossier / "construction" / "seniors-9.9.9"
        (source / "deploy").mkdir(parents=True)
        (source / "scripts").mkdir()
        if upgrade_reussit:
            corps = (f'mkdir -p "{racine}/releases/9.9.9" && echo 9.9.9 > "{racine}/releases/9.9.9/VERSION"\n'
                     f'ln -sfn "{racine}/releases/9.9.9" "{racine}/current"\n'
                     'echo " ok Mise à jour vers 9.9.9 terminée." >&2\n')
        else:
            repere = f'echo 9.9.9 > "{racine}/.base-modifiee-par-maj"\n' if base_modifiee else ""
            corps = f'{repere}echo "ÉCHEC Mise à jour annulée." >&2; exit 1\n'
        if questions:
            # Vraies fonctions de la question sur les alertes ; upgrade.sh note la réponse reçue.
            shutil.copytree(RACINE / "scripts" / "lib", source / "scripts" / "lib")
            shutil.copy(RACINE / "deploy" / "install.sh", source / "deploy")
            corps = f'printf %s "$SENIORS_ALERTES_EMAIL" > "{dossier}/alertes.txt"\n{corps}'
        (source / "deploy" / "upgrade.sh").write_text(f'[[ "$1" == --oui ]] || exit 9\n{corps}')
        debian = 'echo "    Application                : version 9.9.9, NE RÉPOND PAS" >&2; exit 1\n' if debian_ko else ""
        (source / "scripts" / "mettre-a-jour-systeme.sh").write_text(
            f'[[ "$1" == --oui ]] || exit 9\ntouch "{dossier}/debian-mis-a-jour"\n'
            f'echo "    Redémarrage du serveur     : {"À FAIRE" if noyau_nouveau else "pas nécessaire"}" >&2\n{debian}')
        if meme_code:
            # Code en service identique à celui du kit (empreinte notée à l'installation, scripts/lib/commun.sh).
            empreinte_code = subprocess.run(  # noqa: S603
                [BASH, "-c", '. "$1"; empreinte_code "$2"', "_", str(COMMUN), str(source)],
                capture_output=True, text=True, timeout=30, check=True,
            ).stdout.strip()
            (racine / "releases" / en_service / ".empreinte-code").write_text(empreinte_code + "\n")
        kit = dossier / "kit"
        kit.mkdir()
        archive = kit / "seniors-9.9.9.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(source, arcname="seniors-9.9.9")
        empreinte = hashlib.sha256(archive.read_bytes()).hexdigest()
        script = kit / f"Seniors-mise-a-jour-{partie}-9.9.9.sh"
        script.write_text(AUTO.read_text(encoding="utf-8").replace("@VERSION@", "9.9.9")
                          .replace("@EMPREINTE@", empreinte).replace("@PARTIE@", partie))
        env = {**os.environ, "SENIORS_RACINE": str(racine), "SENIORS_KIT_DOSSIERS": str(dossier / "vide"),
               "SENIORS_MAJ_TRAVAIL": str(dossier / "travail"), "SENIORS_MAJ_JOURNAUX": str(dossier / "journaux")}
        return script, env, racine, archive

    def _lancer(self, script, env, *options):
        return subprocess.run(  # noqa: S603
            [BASH, str(script), *(options or ("--sans-redemarrage",))], capture_output=True, text=True, timeout=60,
            env=env, stdin=subprocess.DEVNULL, check=False,
        )

    def _faux_systemctl(self, dossier, env):
        """systemctl remplacé : chaque appel est noté dans dossier/systemctl.txt."""
        bin_ = dossier / "bin"
        bin_.mkdir()
        (bin_ / "systemctl").write_text(f'#!/bin/bash\necho "$*" >> "{dossier}/systemctl.txt"\n')
        (bin_ / "systemctl").chmod(0o755)
        return {**env, "PATH": f"{bin_}:{env['PATH']}"}

    def test_partie_inconnue_refusee(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "partie-inconnue.sh"
            script.write_text(AUTO.read_text(encoding="utf-8").replace("@VERSION@", "9.9.9")
                              .replace("@EMPREINTE@", "0" * 64).replace("@PARTIE@", "tout"))
            resultat = subprocess.run([BASH, str(script)], capture_output=True, text=True, timeout=30, check=False)  # noqa: S603
            self.assertEqual(resultat.returncode, 1)
            self.assertIn("modèle des scripts de mise à jour", resultat.stderr)

    def test_deux_scripts_dans_le_kit(self):
        build = BUILD.read_text(encoding="utf-8")
        self.assertIn('-e "s/@PARTIE@/$partie/g"', build)
        self.assertIn("for partie in application systeme; do", build)
        self.assertIn('sha256sum "$NOM.tar.gz" "$SCRIPT_APPLI" "$SCRIPT_SYSTEME"', build)
        self.assertNotIn("automatique-$VERSION", build)

    @skipUnless(os.geteuid() == 0, "le script de mise à jour se lance en root")
    def test_application_seule(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, env, racine, _ = self._preparer(Path(tmp))
            resultat = self._lancer(script, env)
            self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
            self.assertIn("(empreinte conforme).", resultat.stdout)
            self.assertIn("Application            : mise à jour vers 9.9.9", resultat.stdout)
            self.assertIn("Debian                 : non demandé", resultat.stdout)
            self.assertIn("Mise à jour de l'application terminée.", resultat.stdout)
            self.assertEqual((racine / "current" / "VERSION").read_text().strip(), "9.9.9")
            self.assertFalse((Path(tmp) / "debian-mis-a-jour").exists(), "Debian touché par le script de l'application")
            self.assertEqual(len(list((Path(tmp) / "journaux").iterdir())), 1)
            laisses = [f.name for f in (Path(tmp) / "travail").iterdir() if f.name != ".verrou"]
            self.assertEqual(laisses, [], "dossier de travail laissé")

    @skipUnless(os.geteuid() == 0, "le script de mise à jour se lance en root")
    def test_adresse_des_alertes_demandee_une_fois_puis_passee_a_la_mise_a_jour(self):
        """Seule question du script de l'application : posée au clavier, passée à upgrade.sh ; jamais sans clavier."""
        for frappe, attendu in (("\n", "dsiinfra@mairie-montlucon.fr"), ("dsi@ville.fr\n", "dsi@ville.fr"), (None, "")):
            with self.subTest(frappe=frappe), tempfile.TemporaryDirectory() as tmp:
                script, env, _, _ = self._preparer(Path(tmp), questions=True)
                resultat = (self._lancer(script, env) if frappe is None
                            else au_clavier([BASH, str(script), "--sans-redemarrage"], frappe, env))
                self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
                self.assertEqual((Path(tmp) / "alertes.txt").read_text(), attendu)
                self.assertEqual("Adresse e-mail prévenue des pannes" in resultat.stdout, frappe is not None)

    @skipUnless(os.geteuid() == 0, "le script de mise à jour se lance en root")
    def test_systeme_seul(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, env, racine, _ = self._preparer(Path(tmp), partie="systeme")
            resultat = self._lancer(script, env)
            self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
            self.assertIn("Application            : non demandé", resultat.stdout)
            self.assertIn("Debian                 : à jour", resultat.stdout)
            self.assertIn("Mise à jour du système terminée.", resultat.stdout)
            self.assertTrue((Path(tmp) / "debian-mis-a-jour").exists())
            self.assertEqual((racine / "current" / "VERSION").read_text().strip(), "0.2.3",
                             "application mise à jour par le script du système")

    @skipUnless(os.geteuid() == 0, "le script de mise à jour se lance en root")
    def test_systeme_redemarre_si_debian_le_demande(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, env, _, _ = self._preparer(Path(tmp), partie="systeme", noyau_nouveau=True)
            env = self._faux_systemctl(Path(tmp), env)
            resultat = subprocess.run([BASH, str(script)], capture_output=True, text=True, timeout=60, env=env,  # noqa: S603
                                      stdin=subprocess.DEVNULL, check=False)
            self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
            self.assertIn("reboot", (Path(tmp) / "systemctl.txt").read_text())
            (Path(tmp) / "systemctl.txt").unlink()
            resultat = self._lancer(script, env)
            self.assertIn("À FAIRE à un moment calme", resultat.stdout)
            self.assertFalse((Path(tmp) / "systemctl.txt").exists(), "redémarrage malgré --sans-redemarrage")

    @skipUnless(os.geteuid() == 0, "le script de mise à jour se lance en root")
    def test_application_ne_redemarre_jamais(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, env, _, _ = self._preparer(Path(tmp), noyau_nouveau=True)
            env = self._faux_systemctl(Path(tmp), env)
            resultat = subprocess.run([BASH, str(script)], capture_output=True, text=True, timeout=60, env=env,  # noqa: S603
                                      stdin=subprocess.DEVNULL, check=False)
            self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
            self.assertIn("aucun (le serveur n'est pas touché)", resultat.stdout)
            self.assertFalse((Path(tmp) / "systemctl.txt").exists(), "le script de l'application a redémarré")

    @skipUnless(os.geteuid() == 0, "le script de mise à jour se lance en root")
    def test_systeme_avec_un_kit_plus_ancien(self):
        # Le script du système ne change pas l'application : un kit plus ancien ne le bloque pas.
        with tempfile.TemporaryDirectory() as tmp:
            script, env, racine, _ = self._preparer(Path(tmp), en_service="10.0.0", partie="systeme")
            resultat = self._lancer(script, env)
            self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
            self.assertEqual((racine / "current" / "VERSION").read_text().strip(), "10.0.0")

    @skipUnless(os.geteuid() == 0, "le script de mise à jour se lance en root")
    def test_archive_abimee_refusee_sans_rien_changer(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, env, racine, archive = self._preparer(Path(tmp))
            with archive.open("ab") as fichier:
                fichier.write(b"abime")
            resultat = self._lancer(script, env)
            self.assertEqual(resultat.returncode, 1)
            self.assertIn("Kit trouvé, mais pas celui attendu", resultat.stdout)
            self.assertIn("Rien n'a été modifié.", resultat.stdout)
            self.assertEqual((racine / "current" / "VERSION").read_text().strip(), "0.2.3")

    @skipUnless(os.geteuid() == 0, "le script de mise à jour se lance en root")
    def test_version_deja_en_service_pas_reinstallee(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, env, _, _ = self._preparer(Path(tmp), en_service="9.9.9")
            resultat = self._lancer(script, env)
            self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
            self.assertIn("✓ déjà à jour", resultat.stdout)

    @skipUnless(os.geteuid() == 0, "le script de mise à jour se lance en root")
    def test_meme_numero_autre_code_remplace(self):
        # Ancienne version d'essai au même numéro que le kit : elle n'est jamais prise pour la nouvelle.
        with tempfile.TemporaryDirectory() as tmp:
            script, env, racine, _ = self._preparer(Path(tmp), en_service="9.9.9", meme_code=False)
            resultat = self._lancer(script, env)
            self.assertNotIn("✓ déjà à jour", resultat.stdout)
            self.assertIn("son code est différent", resultat.stdout)
            self.assertIn("Mise à jour vers 9.9.9 terminée", resultat.stdout)

    def test_meme_empreinte_dans_les_deux_scripts(self):
        # La mise à jour automatique recalcule l'empreinte comme scripts/lib/commun.sh (empreinte_code).
        commun = COMMUN.read_text(encoding="utf-8")
        auto = AUTO.read_text(encoding="utf-8")
        for morceau in ("! -path './wheels/*' ! -path './venv/*' ! -path './static_collected/*'",
                        "! -path './.git/*' ! -path './dist/*' ! -name '.empreinte-code' ! -name '*.pyc' -print0",
                        "| LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -c1-12"):
            with self.subTest(morceau=morceau):
                self.assertIn(morceau, commun)
                self.assertIn(morceau, auto)

    @skipUnless(os.geteuid() == 0, "le script de mise à jour se lance en root")
    def test_echec_avec_ancienne_version_remise(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, env, racine, _ = self._preparer(Path(tmp), upgrade_reussit=False)
            resultat = self._lancer(script, env)
            self.assertEqual(resultat.returncode, 1)
            self.assertIn("ancienne version 0.2.3 remise en service", resultat.stdout)
            self.assertEqual((racine / "current" / "VERSION").read_text().strip(), "0.2.3")

    @skipUnless(os.geteuid() == 0, "le script de mise à jour se lance en root")
    def test_serveur_sans_application(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, env, racine, _ = self._preparer(Path(tmp))
            (racine / "current").unlink()
            resultat = self._lancer(script, env)
            self.assertEqual(resultat.returncode, 1)
            self.assertIn("Activités Seniors n'est pas installé sur ce serveur", resultat.stdout)

    @skipUnless(os.geteuid() == 0, "le script de mise à jour se lance en root")
    def test_kit_plus_ancien_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, env, racine, _ = self._preparer(Path(tmp), en_service="10.0.0")
            resultat = self._lancer(script, env)
            self.assertEqual(resultat.returncode, 1)
            self.assertIn("est plus ancien que la version en service", resultat.stdout)
            self.assertEqual((racine / "current" / "VERSION").read_text().strip(), "10.0.0")

    @skipUnless(os.geteuid() == 0, "le script de mise à jour se lance en root")
    def test_echec_apres_changement_de_la_base(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, env, racine, _ = self._preparer(Path(tmp), upgrade_reussit=False, base_modifiee=True)
            resultat = self._lancer(script, env)
            self.assertEqual(resultat.returncode, 2)
            self.assertIn("base de données déjà modifiée par la 9.9.9", resultat.stdout)
            self.assertIn("INTERVENTION nécessaire", resultat.stdout)

    @skipUnless(os.geteuid() == 0, "le script de mise à jour se lance en root")
    def test_application_qui_ne_repond_plus_apres_debian(self):
        with tempfile.TemporaryDirectory() as tmp:
            script, env, _, _ = self._preparer(Path(tmp), debian_ko=True, partie="systeme")
            resultat = self._lancer(script, env)
            self.assertEqual(resultat.returncode, 2)
            self.assertIn("NE RÉPOND PAS", resultat.stdout)


def _outils_word():
    return subprocess.run(  # noqa: S603
        [BASH, str(RACINE / "scripts" / "fabriquer-procedure-word.sh"), "--verifier"],
        capture_output=True, timeout=30, check=False,
    ).returncode == 0


class ProcedureDuKit(SimpleTestCase):
    """La procédure remise dans le kit : au format validé pour Rendevo, aux valeurs du site senior."""

    def test_procedure_au_numero_du_kit_et_sans_trace_du_conservatoire(self):
        chemin = RACINE / "docs" / "exploitation" / "PRJ-RESSE-Procedure-Exploitation-v1.0.docx"
        with zipfile.ZipFile(chemin) as z:
            texte = re.sub(r"<[^>]+>", "", z.read("word/document.xml").decode("utf-8"))
            entete = " ".join(
                re.sub(r"<[^>]+>", " ", z.read(n).decode("utf-8")) for n in z.namelist() if "header" in n
            )
        self.assertIn("seniors.montlucon.fr", texte)
        self.assertIn("PRJ-RESSE", texte)
        self.assertIn("Mairie de Montluçon", entete)
        for etape in ("A1", "A6", "C1", "C9", "B1", "B11", "D1", "D2", "E1", "E2", "F1", "F2"):
            self.assertIn(etape, texte)
        for trace in ("Rendevo", "resco-", "planning-des-messagers", "permanences", "conservatoire", "GG_RESCO"):
            self.assertNotIn(trace, texte)
        version = (RACINE / "VERSION").read_text(encoding="utf-8").strip()
        citees = set(re.findall(r"kit-RESSE-(\d+(?:\.\d+)+)\.zip", texte))
        self.assertTrue(citees, "La procédure Word ne cite aucun kit.")
        self.assertEqual(len(citees), 1, f"La procédure Word cite plusieurs kits : {sorted(citees)}")
        if citees != {version}:
            # Le document Word est mis au numéro de la version au moment de construire le kit (fait à la main, à la
            # charte de la DSI) ; scripts/build_release.sh refuse de construire tant que ce n'est pas fait.
            self.skipTest(f"Procédure Word encore au kit {citees.pop()} : à mettre au numéro {version} avant de "
                          "construire le kit (build_release.sh le refuse sinon).")
        build = BUILD.read_text(encoding="utf-8")
        self.assertIn('PROCEDURE_WORD="docs/exploitation/PRJ-RESSE-Procedure-Exploitation-v1.0.docx"', build)


class ProcedureEnWord(SimpleTestCase):
    """Le document Word du kit : modifiable, à la charte (A4, en-tête et pied de page, versions cohérentes)."""

    @skipUnless(_outils_word(), "pandoc ou python-docx absents (outils du poste qui construit la livraison)")
    def test_document_word_a_la_charte(self):
        from docx import Document  # outil de développement (requirements-dev.txt)

        with tempfile.TemporaryDirectory() as tmp:
            resultat = subprocess.run(  # noqa: S603
                [BASH, str(RACINE / "scripts" / "fabriquer-procedure-word.sh"), "--sortie", tmp],
                capture_output=True, text=True, timeout=120, check=True,
            )
            chemin = Path(resultat.stdout.strip().splitlines()[-1])
            version_doc = re.search(r'^version-document: "(\d+\.\d+)"$', DOSSIER.read_text(encoding="utf-8"), re.M)[1]
            self.assertEqual(chemin.name, f"DSI_Procedure-Exploitation-Seniors_v{version_doc}.docx")
            document = Document(str(chemin))
            section = document.sections[0]
            self.assertEqual((round(section.page_width.cm, 1), round(section.page_height.cm, 1)), (21.0, 29.7))
            entete = " ".join(c.text for t in section.header.tables for c in t.rows[0].cells)
            self.assertIn("Mairie de Montluçon", entete)
            self.assertIn(f"Version {version_doc}", entete)
            pied = " ".join(c.text for t in section.footer.tables for c in t.rows[0].cells)
            self.assertIn("Usage interne", pied)
            version = (RACINE / "VERSION").read_text(encoding="utf-8").strip()
            self.assertIn(f"Activités Seniors {version}", pied)
            texte = "\n".join(p.text for p in document.paragraphs)
            self.assertNotIn("@VERSION@", texte)
            self.assertNotIn("-->", texte)
            self.assertIn("PROCÉDURE D’EXPLOITATION", texte.replace("'", "’"))
            titres = [p.text for p in document.paragraphs if p.style.name == "Heading 2"]
            self.assertIn("7. Partie E — Connexion par l’annuaire de la collectivité", [t.replace("'", "’") for t in titres])
            historique = next(t for t in document.tables if t.rows[0].cells[0].text == "Version")
            self.assertEqual(historique.rows[1].cells[0].text, version_doc)
            self.assertFalse([p.text for p in document.paragraphs if p.style.name == "Definition Term"],
                             "une ligne commençant par « : » a été lue comme une définition")


class ChangementDeVersionDeLaProcedureWord(SimpleTestCase):
    """scripts/changer-version-procedure-word.py : le numéro de version seul, jamais un morceau d'adresse IP."""

    def test_numero_entier_seulement(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("changer_version",
                                                      RACINE / "scripts" / "changer-version-procedure-word.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        texte = "kit-RESSE-1.10.1.zip, version 1.10.1. Relais 10.1.10.154, serveur 10.1.10.1, version 1.10.10"
        resultat, nombre = module.numero_entier("1.10.1").subn("1.10.2", texte)
        self.assertEqual(nombre, 2)
        self.assertEqual(resultat, "kit-RESSE-1.10.2.zip, version 1.10.2. Relais 10.1.10.154, serveur 10.1.10.1, "
                                   "version 1.10.10")

    def test_aucune_adresse_ip_abimee_dans_la_procedure_word(self):
        # De 1.11.0 à 1.13.0, l'ancien remplacement avait changé l'adresse de l'annuaire 10.1.10.154 en 10.1.11.054,
        # puis 10.1.12.054… : une adresse IP n'a jamais de zéro en tête d'un nombre.
        import re
        import zipfile

        with zipfile.ZipFile(RACINE / "docs" / "exploitation" / "PRJ-RESSE-Procedure-Exploitation-v1.0.docx") as word:
            texte = word.read("word/document.xml").decode("utf-8")
        self.assertEqual(re.findall(r"\b\d{1,3}(?:\.\d{1,3}){2}\.0\d+\b|\b\d{1,3}\.0\d+\.\d{1,3}\.\d{1,3}\b", texte), [])


# Migrations de la base apportées par chaque version stable (core/migrations ; celles d'avant la 1.0.0 : 0001 à 0026).
# À compléter à chaque version, même sans migration (tuple vide) : la liste des versions qui ne changent pas la base
# (docs/exploitation/procedure-mise-a-jour.md) et les migrations citées par la procédure d'exploitation en découlent.
MIGRATIONS_PAR_VERSION = {
    "1.0.0": (),
    "1.2.0": (),
    "1.3.0": (),
    "1.4.2": ("0027",),
    "1.4.3": ("0028",),
    "1.5.0": ("0029",),
    "1.5.1": ("0030",),
    "1.5.2": ("0031",),
    "1.6.0": ("0032",),
    "1.7.0": ("0033",),
    "1.7.1": (),
    "1.8.0": (),
    "1.8.1": (),
    "1.9.0": ("0034", "0035"),
    "1.10.0": ("0036",),
    "1.10.1": (),
    "1.11.0": (),
    "1.12.0": ("0037",),
    "1.13.0": ("0038",),
    "1.13.1": (),
    "1.14.0": ("0039",),
    "1.15.0": (),
    "1.16.0": ("0040",),
    "1.17.0": (),
    "1.18.0": ("0041",),
    "1.18.1": (),
    "1.19.0": ("0042", "0043"),
    "1.20.0": ("0044",),
    "1.21.0": ("0045",),
    "1.22.0": ("0046",),
    "1.22.1": (),
    "1.22.2": (),
    "1.23.0": (),
    "1.24.0": ("0047",),
    "1.24.1": (),
    "1.25.0": (),
    "1.26.0": (),
    "1.26.1": (),
    "1.26.2": (),
    "1.27.1": ("0048",),
}
DERNIERE_AVANT_1_0_0 = 26
PROCEDURE_MAJ = RACINE / "docs" / "exploitation" / "procedure-mise-a-jour.md"
PROCEDURE_WORD = RACINE / "docs" / "exploitation" / "PRJ-RESSE-Procedure-Exploitation-v1.0.docx"
FICHE_SAUVEGARDE = RACINE / "docs" / "projet" / "PRJ-RESSE_Fiche_Sauvegarde_Restauration_v1.4.docx"
DAT = RACINE / "docs" / "projet" / "PRJ-RESSE_Dossier_Architecture_Technique_DAT_v1.3.docx"


def texte_word(chemin):
    """Texte d'un document Word, un paragraphe par ligne (tableaux, en-têtes et pieds de page compris)."""
    with zipfile.ZipFile(chemin) as word:
        xml = "".join(word.read(n).decode("utf-8") for n in word.namelist()
                      if re.fullmatch(r"word/(document|header\d*|footer\d*)\.xml", n))
    xml = re.sub(r"</w:p>", "\n", xml)
    return re.sub(r"<[^>]+>", "", xml).replace("&apos;", "'").replace("&amp;", "&")


def version_cle(version):
    return tuple(int(n) for n in version.split("."))


class VersionsEtMigrations(SimpleTestCase):
    """La liste des versions « sans changement de base » ne peut plus se tromper : elle est comparée aux migrations."""

    def test_chaque_migration_rattachee_a_sa_version(self):
        reelles = {f.name[:4] for f in (RACINE / "core" / "migrations").glob("[0-9][0-9][0-9][0-9]_*.py")}
        rattachees = [m for migrations in MIGRATIONS_PAR_VERSION.values() for m in migrations]
        self.assertEqual(len(rattachees), len(set(rattachees)), "une migration rattachée à deux versions")
        self.assertEqual({m for m in reelles if int(m) > DERNIERE_AVANT_1_0_0}, set(rattachees),
                         "migration sans version dans MIGRATIONS_PAR_VERSION (core/tests/test_kit.py)")
        version = (RACINE / "VERSION").read_text(encoding="utf-8").strip()
        self.assertIn(version, MIGRATIONS_PAR_VERSION, "version en cours absente de MIGRATIONS_PAR_VERSION")
        self.assertEqual(max(MIGRATIONS_PAR_VERSION, key=version_cle), version)

    def test_liste_des_versions_sans_changement_de_base(self):
        texte = re.sub(r"\s+", " ", PROCEDURE_MAJ.read_text(encoding="utf-8"))
        liste = re.search(r"\(les versions ([0-9., et]+) ne changent pas la base ;", texte)
        self.assertIsNotNone(liste, "liste des versions qui ne changent pas la base introuvable")
        citees = re.findall(r"\d+\.\d+\.\d+", liste.group(1))
        attendues = sorted((v for v, m in MIGRATIONS_PAR_VERSION.items() if not m), key=version_cle)
        self.assertEqual(citees, attendues)

    def test_nouveautes_disent_si_la_base_change(self):
        texte = PROCEDURE_MAJ.read_text(encoding="utf-8")
        for version, corps in re.findall(r"\*\*Nouveauté de la (\d+\.\d+\.\d+) :\*\*(.*?)(?=\n\n)", texte, re.S):
            if version not in MIGRATIONS_PAR_VERSION:
                continue
            corps = re.sub(r"\s+", " ", corps)
            with self.subTest(version=version):
                if MIGRATIONS_PAR_VERSION[version]:
                    self.assertNotRegex(corps, r"[Ll]a base ne change pas|[Aa]ucun changement de la base")
                else:
                    self.assertNotRegex(corps, r"[Ll]a base change")

    def test_migrations_citees_par_la_procedure_d_exploitation(self):
        texte = DOSSIER.read_text(encoding="utf-8")
        historique = texte.split("::: {.tableau .historique}", 1)[1].split("\n:::", 1)[0]
        for ligne in historique.splitlines():
            version = re.search(r"\| Version (\d+\.\d+\.\d+) :", ligne)
            if not version or version[1] not in MIGRATIONS_PAR_VERSION:
                continue
            with self.subTest(version=version[1]):
                attendues = MIGRATIONS_PAR_VERSION[version[1]]
                self.assertEqual(tuple(re.findall(r"`core (\d{4})`", ligne)), attendues)
        actuelle = (RACINE / "VERSION").read_text(encoding="utf-8").strip()
        nouveau = re.search(rf"- \*\*Nouveau en {re.escape(actuelle)}\b(.*?)(?=\n- \*\*|\n## )", texte, re.S)
        self.assertIsNotNone(nouveau, f"section 1 : aucun « Nouveau en {actuelle} »")
        corps = re.sub(r"\s+", " ", nouveau[1])
        attendues = MIGRATIONS_PAR_VERSION[actuelle]
        self.assertEqual(tuple(re.findall(r"`core (\d{4})`", corps)), attendues)
        if not attendues:
            self.assertRegex(corps, r"[Aa]ucune migration")


class ValeursCommunesDesDocuments(SimpleTestCase):
    """Audit du 21 décembre 2026, EXP-06 : un seul document de référence, et les mêmes valeurs partout."""

    def test_exp06_expediteur_le_meme_partout(self):
        modele = (RACINE / "deploy" / "install.sh").read_text(encoding="utf-8")
        expediteur = re.search(r"^EXPEDITEUR_ADRESSE=(\S+)$", modele, re.M)[1]
        self.assertIn(f"| Expéditeur des e-mails | `{expediteur}`",
                      re.sub(r" {2,}", " ", DOSSIER.read_text(encoding="utf-8")))
        documents = {
            chemin.name: chemin.read_text(encoding="utf-8")
            for chemin in (RACINE / "docs" / "exploitation").glob("*.md")
        }
        documents[PROCEDURE_WORD.name] = texte_word(PROCEDURE_WORD)
        for nom, texte in documents.items():
            with self.subTest(document=nom):
                adresses = set(re.findall(r"[\w.+-]+@mairie-montlucon\.fr", texte))
                adresses_d_envoi = {a for a in adresses if a.startswith("rendevo")}
                self.assertLessEqual(adresses_d_envoi, {expediteur})
        mots = texte_word(PROCEDURE_WORD).splitlines()
        valeurs = [mots[i + 1].strip() for i, mot in enumerate(mots) if mot.strip() == "Adresse d'expédition"]
        self.assertTrue(valeurs)
        self.assertEqual(set(valeurs), {expediteur})

    def test_exp06_frequence_des_copies_la_meme_partout(self):
        commun = COMMUN.read_text(encoding="utf-8")
        jours = re.search(r"^SENIORS_COPIE_MAX_JOURS=(\d+)", commun, re.M)[1]
        minuterie = (RACINE / "deploy" / "systemd" / "seniors-sauvegarde.timer").read_text(encoding="utf-8")
        self.assertRegex(minuterie, r"OnCalendar=\*-\*-\* 01:30")
        for chemin in (DOSSIER, RACINE / "docs" / "exploitation" / "sauvegarde-restauration.md",
                       RACINE / "docs" / "exploitation" / "supervision.md", RACINE / "docs" / "securite" / "mesures.md"):
            texte = re.sub(r"\s+", " ", chemin.read_text(encoding="utf-8"))
            with self.subTest(document=chemin.name):
                self.assertIn(f"au-delà de {jours} jours", texte)
        for chemin in (DOSSIER, RACINE / "docs" / "exploitation" / "sauvegarde-restauration.md"):
            texte = re.sub(r"\s+", " ", chemin.read_text(encoding="utf-8"))
            self.assertIn("1 h 30", texte)
            self.assertIn("chaque semaine", texte.lower())
        fiche = re.sub(r"\s+", " ", texte_word(FICHE_SAUVEGARDE))
        self.assertNotIn("Au moins chaque jour", fiche)
        self.assertIn("Chaque semaine", fiche)
        self.assertIn("1 h 30", fiche)
        self.assertIn(f"{jours} jours", fiche)

    def test_exp06_statut_a_valider_tant_que_des_champs_manquent(self):
        texte = DOSSIER.read_text(encoding="utf-8")
        synthese = texte.split("::: {.tableau .synthese}", 1)[1].split("\n:::", 1)[0]
        statut = re.search(r"^\| Statut +\| (.*?) *\|$", synthese, re.M)[1]
        if "[À compléter]" in synthese:
            self.assertEqual(statut, "[À valider]{.pastille .orange}")

    def test_exp06_guides_renvoient_a_la_procedure_sans_passage_perime(self):
        guide = re.sub(r"\s+", " ", (RACINE / "docs" / "exploitation" / "guide-installation-simple.md")
                       .read_text(encoding="utf-8"))
        self.assertNotIn("Une seule commande fait tout", guide)
        sauvegarde = (RACINE / "docs" / "exploitation" / "sauvegarde-restauration.md").read_text(encoding="utf-8")
        self.assertNotIn("une fois par an", sauvegarde)
        self.assertIn("dossier-exploitation.md", sauvegarde)
        procedure = DOSSIER.read_text(encoding="utf-8")
        for etape in ("[F4]{.num} Avant l'ouverture, puis tous les 6 mois : essai de restauration",
                      "[F5]{.num} Une fois : plan de reprise", "[F6]{.num} Une fois : durée des journaux techniques"):
            self.assertIn(etape, procedure)

    def test_exp05_plan_de_reprise_sans_valeur_inventee(self):
        # Criticité, durée de reprise et perte acceptées : fixées par la DSI et le Service Seniors, jamais par le kit ;
        # aucun essai déclaré fait.
        procedure = DOSSIER.read_text(encoding="utf-8")
        plan = procedure.split("[F5]{.num}", 1)[1].split("### ", 1)[0]
        for ligne in ("| Durée de reprise acceptée ", "| Perte de données acceptée "):
            rangee = next(r for r in plan.splitlines() if r.startswith(ligne))
            self.assertEqual(rangee.count("[À compléter]{.vide}"), 2, rangee)
        # Criticité : celle déjà choisie dans la fiche sauvegarde et restauration (liste de la charte), à confirmer.
        rangee = next(r for r in plan.splitlines() if r.startswith("| Criticité du service "))
        self.assertIn("Standard (fiche sauvegarde et restauration", rangee)
        self.assertTrue(rangee.rstrip().endswith("[À compléter]{.vide} |"))
        self.assertIn("Standard", re.sub(r"\s+", " ", texte_word(FICHE_SAUVEGARDE)))
        essai = procedure.split("[F4]{.num}", 1)[1].split("### ", 1)[0]
        fiche = essai.split("::: {.tableau .fiche}", 1)[1].split("\n:::", 1)[0]
        rangees = [r for r in fiche.splitlines() if r.startswith("| [")]
        self.assertEqual(len(rangees), 2)
        for rangee in rangees:
            self.assertEqual(set(re.findall(r"\| ([^|]*?) +(?=\|)", rangee)), {"[À compléter]{.vide}"})
        mots = re.sub(r"\s+", " ", texte_word(FICHE_SAUVEGARDE))
        self.assertIn("tous les 6 mois", mots)
        self.assertNotIn("Une journée (sauvegarde chaque nuit)", mots)

    def test_exp07_aucun_compte_nominatif_dans_la_procedure_word(self):
        mots = texte_word(PROCEDURE_WORD).splitlines()
        self.assertNotIn("lcruch", "\n".join(mots))
        valeurs = [mots[i + 1].strip() for i, mot in enumerate(mots) if mot.strip() == "Compte de service"]
        self.assertEqual(len(valeurs), 3)
        for valeur in valeurs:
            self.assertNotRegex(valeur, r"@", "un compte de service n'est pas l'adresse d'une personne")
            self.assertIn("compte de service dédié", valeur)

    def test_renvois_intacts_dans_les_documents_word(self):
        # La 1.13.1 avait remplacé « § » par « . » dans des documents Markdown : les documents Word n'ont pas de renvoi
        # abîmé de cette façon (« (. 7) », « md, . 7 »).
        for chemin in (PROCEDURE_WORD, FICHE_SAUVEGARDE, DAT):
            with self.subTest(document=chemin.name):
                self.assertEqual(re.findall(r"(?:\(|,|md|section|partie) ?\. ?\d", texte_word(chemin)), [])
