"""Correctifs de sécurité du serveur (scripts/mettre-a-jour-systeme.sh, commande seniors-mise-a-jour-systeme) :
lecture des sorties de apt-get, apt-config et needrestart (scripts/lib/commun.sh), branchement dans les scripts
d'installation, de mise à jour et de désinstallation, contrôle repris par verifier-installation.sh.
"""

import subprocess
import tempfile

from django.test import SimpleTestCase

from core.tests.test_relais import BASH, RACINE, bash

SIMULATION_APT = """\
NOTE: This is only a simulation!
Reading package lists...
Calculating upgrade...
The following packages will be upgraded:
  libssl3t64 nginx openssl
Inst libssl3t64 [3.5.1-1] (3.5.1-1+deb13u1 Debian-Security:13/stable-security [amd64])
Inst nginx [1.26.3-3] (1.26.3-3+deb13u1 Debian:13.2/stable [amd64])
Inst openssl [3.5.1-1] (3.5.1-1+deb13u1 Debian:13.2/stable, Debian-Security:13/stable-security [amd64])
Inst linux-image-6.12.57+deb13-amd64 (6.12.57-1 Debian:13.2/stable [amd64])
Conf libssl3t64 (3.5.1-1+deb13u1 Debian-Security:13/stable-security [amd64])
Conf nginx (1.26.3-3+deb13u1 Debian:13.2/stable [amd64])
"""

NEEDRESTART = """\
NEEDRESTART-VER: 3.8
NEEDRESTART-KCUR: 6.12.48+deb13-amd64
NEEDRESTART-KEXP: 6.12.57+deb13-amd64
NEEDRESTART-KSTA: 3
NEEDRESTART-SVC: nginx.service
NEEDRESTART-SVC: seniors.service
"""

ACTIVES = 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n'


def lire(fonction, entree):
    """Passe ENTREE à FONCTION (scripts/lib/commun.sh) ; renvoie (code, sortie)."""
    resultat = subprocess.run(  # noqa: S603
        [BASH, "-c", f". scripts/lib/commun.sh; {fonction}"],
        cwd=RACINE, input=entree, capture_output=True, text=True, timeout=30, check=False,
    )
    return resultat.returncode, resultat.stdout


class LectureDesOutilsDebian(SimpleTestCase):
    def test_paquets_a_mettre_a_jour_avec_les_correctifs_de_securite_marques(self):
        code, sortie = lire("lire_simulation_apt", SIMULATION_APT)
        self.assertEqual(code, 0)
        self.assertEqual(
            sortie.split(), ["libssl3t64*", "nginx", "openssl*", "linux-image-6.12.57+deb13-amd64"],
        )

    def test_rien_a_mettre_a_jour(self):
        self.assertEqual(lire("lire_simulation_apt", "Reading package lists...\n0 upgraded, 0 newly installed.\n"),
                         (0, ""))

    def test_correctifs_automatiques_actifs(self):
        for config in (
            ACTIVES,
            'APT::Periodic::Enable "1";\n' + ACTIVES,
            'APT::Periodic::Update-Package-Lists "always";\nAPT::Periodic::Unattended-Upgrade "1d";\n',
            'APT::Periodic::Unattended-Upgrade "0";\n' + ACTIVES,  # le dernier réglage lu l'emporte
        ):
            with self.subTest(config=config):
                self.assertEqual(lire("maj_auto_dans_config", config)[0], 0)

    def test_correctifs_automatiques_inactifs(self):
        for config in (
            "",
            'APT::Periodic::Update-Package-Lists "1";\n',
            'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "0";\n',
            'APT::Periodic::Update-Package-Lists "0";\nAPT::Periodic::Unattended-Upgrade "1";\n',
            ACTIVES + 'APT::Periodic::Enable "0";\n',
            ACTIVES + 'APT::Periodic::Unattended-Upgrade "0";\n',
        ):
            with self.subTest(config=config):
                self.assertNotEqual(lire("maj_auto_dans_config", config)[0], 0)

    def test_services_a_redemarrer(self):
        self.assertEqual(lire("services_a_redemarrer", NEEDRESTART), (0, "nginx.service\nseniors.service\n"))
        self.assertEqual(lire("services_a_redemarrer", "NEEDRESTART-VER: 3.8\nNEEDRESTART-KSTA: 1\n"), (0, ""))

    def test_nouveau_noyau_en_attente(self):
        self.assertEqual(lire("noyau_a_changer", NEEDRESTART)[0], 0)
        self.assertEqual(lire("noyau_a_changer", NEEDRESTART.replace("KSTA: 3", "KSTA: 2"))[0], 0)
        for etat in ("0", "1"):
            with self.subTest(etat=etat):
                self.assertNotEqual(lire("noyau_a_changer", NEEDRESTART.replace("KSTA: 3", f"KSTA: {etat}"))[0], 0)


class ScriptMiseAJourSysteme(SimpleTestCase):
    SCRIPT = RACINE / "scripts" / "mettre-a-jour-systeme.sh"

    def test_aide(self):
        sortie = subprocess.run(  # noqa: S603
            [BASH, str(self.SCRIPT), "--aide"], capture_output=True, text=True, timeout=30, check=True,
        ).stdout
        for attendu in ("seniors-mise-a-jour-systeme", "unattended-upgrades", "needrestart", "--sans-automatique",
                        "systemctl reboot", "deploy/upgrade.sh"):
            self.assertIn(attendu, sortie)

    def test_option_inconnue_refusee(self):
        resultat = subprocess.run(  # noqa: S603
            [BASH, str(self.SCRIPT), "--nimporte"], capture_output=True, text=True, timeout=30, check=False,
        )
        self.assertEqual(resultat.returncode, 1)
        self.assertIn("Option inconnue", resultat.stderr)

    def test_reglages_gardes_et_attente_des_correctifs_automatiques(self):
        texte = self.SCRIPT.read_text(encoding="utf-8")
        # Jamais de question sur un fichier de réglages modifié : celui du serveur est gardé.
        self.assertIn("--force-confdef", texte)
        self.assertIn("--force-confold", texte)
        self.assertIn("DPkg::Lock::Timeout", texte)
        # Rien n'est retiré : « upgrade » (pas « full-upgrade » ni « dist-upgrade »), nouveaux paquets acceptés (noyau).
        self.assertIn("upgrade --with-new-pkgs", texte)
        self.assertNotIn("full-upgrade", texte)
        self.assertNotIn("dist-upgrade", texte)
        # Copie de sécurité de la base avant toute installation.
        self.assertLess(texte.index("backup.sh"), texte.index('"${APT_OPTIONS[@]}" upgrade'))

    def test_commande_installee_mise_a_jour_et_retiree(self):
        commande = "/usr/local/bin/seniors-mise-a-jour-systeme"
        self.assertIn(f'"$SOURCE/scripts/mettre-a-jour-systeme.sh" {commande}',
                      (RACINE / "deploy" / "install.sh").read_text(encoding="utf-8"))
        # Mise à jour et retour arrière : commandes de la version mise en service (scripts/lib/commun.sh).
        self.assertIn('installer_unites_et_commandes "$SOURCE"',
                      (RACINE / "deploy" / "upgrade.sh").read_text(encoding="utf-8"))
        self.assertIn('"$dossier/scripts/mettre-a-jour-systeme.sh" "$commandes/seniors-mise-a-jour-systeme"',
                      (RACINE / "scripts" / "lib" / "commun.sh").read_text(encoding="utf-8"))
        self.assertIn(commande, (RACINE / "deploy" / "desinstaller.sh").read_text(encoding="utf-8"))

    def test_verification_lit_les_reglages_comme_le_script(self):
        # verifier-installation.sh est livré seul dans le kit : il recopie la lecture de maj_auto_dans_config.
        commun = (RACINE / "scripts" / "lib" / "commun.sh").read_text(encoding="utf-8")
        verification = (RACINE / "scripts" / "verifier-installation.sh").read_text(encoding="utf-8")
        debut = commun.index("maj_auto_dans_config() {")
        fonction = commun[debut:commun.index("\n}\n", debut)]
        regles = [ligne.strip() for ligne in fonction.splitlines() if ligne.strip().startswith(("function", "/^APT"))]
        self.assertEqual(len(regles), 4)
        for regle in regles:
            with self.subTest(regle=regle):
                self.assertIn(regle, verification)

    def test_fichiers_de_reglages_a_part(self):
        # Les fichiers de Debian (20auto-upgrades, 50unattended-upgrades, needrestart.conf) ne sont pas modifiés.
        self.assertEqual(
            bash('echo "$SENIORS_APT_AUTO $SENIORS_NEEDRESTART"').split(),
            ["/etc/apt/apt.conf.d/52seniors-mises-a-jour-auto", "/etc/needrestart/conf.d/seniors.conf"],
        )


class CorrectifsAutomatiquesDesLInstallation(SimpleTestCase):
    """SRV-07 : l'installation rend automatiques les correctifs de sécurité de Debian, sauf avis contraire de la DSI."""

    INSTALL = RACINE / "deploy" / "install.sh"

    def test_option_pour_la_dsi_dans_l_aide(self):
        sortie = subprocess.run(  # noqa: S603
            [BASH, str(self.INSTALL), "--aide"], capture_output=True, text=True, timeout=30, check=True,
        ).stdout
        self.assertIn("--sans-correctifs-automatiques", sortie)
        self.assertIn("unattended-upgrades", sortie)

    def test_activees_des_l_etape_1(self):
        texte = self.INSTALL.read_text(encoding="utf-8")
        etape1, etape2 = texte.index('etape 1 "Paquets Debian"'), texte.index('etape 2 "Utilisateur et dossiers"')
        self.assertLess(etape1, texte.index('ecrire_correctifs_automatiques "deploy/install.sh"'), etape2)
        self.assertIn("--sans-correctifs-automatiques) CORRECTIFS_AUTO=0", texte)

    def test_reglages_ecrits_lus_comme_actifs(self):
        with tempfile.TemporaryDirectory() as dossier:
            sortie = bash(
                f'SENIORS_APT_AUTO="{dossier}/apt.conf"; SENIORS_NEEDRESTART="{dossier}/nr/seniors.conf"; '
                'ecrire_correctifs_automatiques "essai" && maj_auto_dans_config < "$SENIORS_APT_AUTO" && echo actifs; '
                'cat "$SENIORS_NEEDRESTART"'
            )
        self.assertIn("actifs", sortie)
        self.assertIn("$nrconf{restart} = 'a';", sortie)

    def test_memes_reglages_que_seniors_mise_a_jour_systeme(self):
        # scripts/mettre-a-jour-systeme.sh garde sa propre copie (il peut tourner avec une bibliothèque plus ancienne).
        commun = (RACINE / "scripts" / "lib" / "commun.sh").read_text(encoding="utf-8")
        maj = (RACINE / "scripts" / "mettre-a-jour-systeme.sh").read_text(encoding="utf-8")
        for ligne in ('APT::Periodic::Enable "1";', 'APT::Periodic::Update-Package-Lists "1";',
                      'APT::Periodic::Unattended-Upgrade "1";', "$nrconf{restart} = 'a';"):
            with self.subTest(ligne=ligne):
                self.assertIn(ligne, maj)
                self.assertIn(ligne.replace("$", "\\$"), commun)
