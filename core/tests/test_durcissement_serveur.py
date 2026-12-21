"""Chantier 16 : durcissement des services systemd (SRV-06), mémoire d'Argon2 (SRV-09), filtrage facultatif des
adresses jointes par l'application (deploy/regler-systeme.sh --filtrer-sorties)."""

import configparser
import subprocess
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from core.tests.test_relais import BASH, RACINE, bash

SYSTEMD = RACINE / "deploy" / "systemd"
APPLICATION = ("seniors.service", "seniors-emails.service", "seniors-quotidien.service")


def reglages(unite):
    """Réglages [Service] d'une unité : {clé: [valeurs]} (une clé peut revenir plusieurs fois)."""
    valeurs = {}
    section = None
    for ligne in (SYSTEMD / unite).read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip()
        if ligne.startswith("["):
            section = ligne
        elif section == "[Service]" and "=" in ligne and not ligne.startswith("#"):
            cle, valeur = ligne.split("=", 1)
            valeurs.setdefault(cle, []).append(valeur)
    return valeurs


class CopieDeSecuriteDurcie(SimpleTestCase):
    """SRV-06 : la copie de sécurité tourne en root, mais avec le strict nécessaire."""

    def test_disque_en_lecture_seule_sauf_le_dossier_des_copies(self):
        service = reglages("seniors-sauvegarde.service")
        self.assertEqual(service["ProtectSystem"], ["strict"])
        self.assertEqual(service["ReadWritePaths"], ["/var/backups/seniors"])
        self.assertIn("+/usr/bin/install -d -m 700 /var/backups/seniors", service["ExecStartPre"])

    def test_privileges_limites_a_ceux_de_runuser(self):
        service = reglages("seniors-sauvegarde.service")
        self.assertEqual(service["CapabilityBoundingSet"], ["CAP_SETUID CAP_SETGID CAP_DAC_OVERRIDE"])
        self.assertEqual(service["AmbientCapabilities"], [""])
        self.assertEqual(service["NoNewPrivileges"], ["yes"])

    def test_ni_reseau_ni_appareils_ni_noyau(self):
        service = reglages("seniors-sauvegarde.service")
        self.assertEqual(service["RestrictAddressFamilies"], ["AF_UNIX"])
        self.assertEqual(service["SystemCallFilter"], ["@system-service"])
        for cle in ("PrivateDevices", "PrivateTmp", "ProtectHome", "ProtectKernelTunables", "ProtectKernelModules",
                    "ProtectKernelLogs", "ProtectControlGroups", "ProtectClock", "RestrictNamespaces",
                    "RestrictSUIDSGID", "MemoryDenyWriteExecute", "LockPersonality"):
            with self.subTest(cle=cle):
                self.assertEqual(service.get(cle), ["yes"])

    def test_unites_lisibles(self):
        for unite in SYSTEMD.glob("*.service"):
            with self.subTest(unite=unite.name):
                lecteur = configparser.ConfigParser(strict=False, interpolation=None)
                lecteur.read_string("\n".join(ligne for ligne in unite.read_text(encoding="utf-8").splitlines()
                                              if not ligne.startswith(" ")))
                self.assertIn("Service", lecteur)


class ApplicationDurcie(SimpleTestCase):
    def test_memoire_jamais_modifiable_et_executable(self):
        # Essai fait avec argon2-cffi, psycopg (ctypes) et gunicorn sous PR_SET_MDWE : tout fonctionne.
        for unite in APPLICATION:
            with self.subTest(unite=unite):
                self.assertEqual(reglages(unite).get("MemoryDenyWriteExecute"), ["yes"])

    def test_memoire_d_argon2_documentee(self):
        """SRV-09 : relever la limite de mémoire avec le nombre de processus, sans baisser le coût d'Argon2."""
        texte = (SYSTEMD / "seniors.service").read_text(encoding="utf-8")
        self.assertIn("--workers 3", texte)
        self.assertIn("150 Mio", texte)
        self.assertIn("MemoryMax=1G", texte)
        self.assertIn("ANSSI", texte)
        self.assertIn("150 Mio", (RACINE / "docs" / "exploitation" / "configuration.md").read_text(encoding="utf-8"))


class FiltrageDesSorties(SimpleTestCase):
    """Facultatif : l'application ne joint que ce serveur, le relais d'envoi des e-mails, l'annuaire et le DNS."""

    def _env(self, dossier, **valeurs):
        env = Path(dossier) / "seniors.env"
        env.write_text("".join(f"{cle}={valeur}\n" for cle, valeur in valeurs.items()), encoding="utf-8")
        resolv = Path(dossier) / "resolv.conf"
        resolv.write_text("search exemple.fr\nnameserver 192.0.2.53\n", encoding="utf-8")
        return env, f'SENIORS_SYSTEMD_DIR="{dossier}/systemd"; SENIORS_RESOLV="{resolv}"; '

    def test_adresses_du_relais_de_l_annuaire_et_du_dns(self):
        with tempfile.TemporaryDirectory() as dossier:
            env, prefixe = self._env(dossier, SENIORS_SMTP_HOST="198.51.100.25",
                                     SENIORS_LDAP_URI="ldaps://192.0.2.10:636 ldaps://[2001:db8::10]:636")
            bash(prefixe + f'ecrire_filtrage_sorties "{env}" essai')
            for unite in APPLICATION:
                with self.subTest(unite=unite):
                    texte = (Path(dossier) / "systemd" / f"{unite}.d" / "seniors-sorties.conf").read_text()
                    self.assertIn("[Service]\nIPAddressDeny=any\nIPAddressAllow=localhost\n", texte)
                    for adresse in ("198.51.100.25", "192.0.2.10", "2001:db8::10", "192.0.2.53"):
                        self.assertIn(f"IPAddressAllow={adresse}\n", texte)
            self.assertEqual(bash(prefixe + "filtrage_sorties_actif && echo oui").strip(), "oui")
            bash(prefixe + "retirer_filtrage_sorties")
            self.assertFalse((Path(dossier) / "systemd" / "seniors.service.d").exists())

    def test_serveurs_de_l_annuaire_separes_par_des_virgules_et_zone_ipv6(self):
        with tempfile.TemporaryDirectory() as dossier:
            env, prefixe = self._env(dossier, SENIORS_LDAP_URI="ldaps://192.0.2.10:636,ldaps://192.0.2.11:636")
            Path(dossier, "resolv.conf").write_text("nameserver fe80::1%eth0\n", encoding="utf-8")
            bash(prefixe + f'ecrire_filtrage_sorties "{env}" essai')
            texte = (Path(dossier) / "systemd" / "seniors.service.d" / "seniors-sorties.conf").read_text()
            for adresse in ("192.0.2.10", "192.0.2.11", "fe80::1"):
                self.assertIn(f"IPAddressAllow={adresse}\n", texte)
            self.assertNotIn("%", texte)

    def test_nom_introuvable_rien_n_est_ecrit(self):
        with tempfile.TemporaryDirectory() as dossier:
            env, prefixe = self._env(dossier, SENIORS_SMTP_HOST="relais.invalid")
            resultat = subprocess.run(  # noqa: S603
                [BASH, "-c", ". scripts/lib/commun.sh; . scripts/lib/reponses.sh; " + prefixe
                 + f'ecrire_filtrage_sorties "{env}" essai'],
                cwd=RACINE, capture_output=True, text=True, timeout=30, check=False,
            )
            self.assertEqual(resultat.returncode, 1)
            self.assertIn("relais.invalid", resultat.stderr)
            self.assertFalse((Path(dossier) / "systemd").exists())

    def test_retire_si_la_connexion_microsoft_est_reglee(self):
        with tempfile.TemporaryDirectory() as dossier:
            env, prefixe = self._env(dossier, SENIORS_SMTP_HOST="198.51.100.25")
            bash(prefixe + f'ecrire_filtrage_sorties "{env}" essai')
            with env.open("a", encoding="utf-8") as fichier:
                fichier.write("SENIORS_OIDC_CLIENT_ID=00000000-0000-0000-0000-000000000000\n")
            bash(prefixe + f'SENIORS_ENV_FICHIER="{env}"; rafraichir_filtrage_sorties essai')
            self.assertFalse((Path(dossier) / "systemd" / "seniors.service.d").exists())

    def test_option_de_regler_systeme_et_mise_a_jour_par_l_installation(self):
        aide = subprocess.run(  # noqa: S603
            [BASH, str(RACINE / "deploy" / "regler-systeme.sh"), "--aide"],
            capture_output=True, text=True, timeout=30, check=True,
        ).stdout
        self.assertIn("--filtrer-sorties", aide)
        self.assertIn("--sans-filtrer-sorties", aide)
        installation = (RACINE / "deploy" / "install.sh").read_text(encoding="utf-8")
        # À chaque écriture de la messagerie ou de l'annuaire (installation complète, nouvel essai, --messagerie,
        # --annuaire), et quand les réglages d'avant sont remis.
        for fonction in ("ecrire_messagerie() {", "ecrire_annuaire() {"):
            with self.subTest(fonction=fonction):
                corps = installation[installation.index(fonction):]
                corps = corps[:corps.index("\n}\n")]
                self.assertIn("filtrage_apres_reglage", corps)
        self.assertEqual(installation.count("filtrage_apres_reglage\n"), 5)
