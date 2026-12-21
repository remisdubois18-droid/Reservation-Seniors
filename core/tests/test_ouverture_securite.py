"""Ouverture du site : sécurité du mode relais et journaux d'accès (constats SRV-02, SRV-03, PUB-01 de l'audit).

- NginxReel : les modèles deploy/nginx/*.conf, tels qu'install.sh les écrit, chargés dans un vrai nginx lancé sur
  127.0.0.1 (ports libres, dossier temporaire). Le relais est joué par 127.0.0.2, une autre machine du réseau par
  127.0.0.3, l'application par un petit serveur qui renvoie les en-têtes reçus. Sautés si nginx manque.
- PareFeuLocal : règles nftables écrites par regles_parefeu (scripts/lib/commun.sh) et pose avec retrait automatique
  (scripts/lib/parefeu.sh), avec des commandes nft, systemctl, systemd-run et ss simulées : rien n'est appliqué au
  système qui lance les tests.
- JournauxSansLiensPersonnels : documentation du réglage du relais et contrôles de verifier-installation.sh.
"""

import http.client
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import skipUnless

from django.test import SimpleTestCase

RACINE = Path(__file__).resolve().parents[2]
NGINX = RACINE / "deploy" / "nginx"
BASH = shutil.which("bash") or "/bin/bash"
NGINX_BIN = shutil.which("nginx") or next((c for c in ("/usr/sbin/nginx",) if Path(c).exists()), None)
OPENSSL = shutil.which("openssl")
RELAIS = "127.0.0.2"
AUTRE = "127.0.0.3"
VISITEUR = "203.0.113.7"
NOM = "seniors.ville.fr"
# Lignes de /etc/nginx/proxy_params (Debian), absentes là où nginx n'est pas installé en paquet.
PROXY_PARAMS = (
    "proxy_set_header Host $http_host;\n"
    "proxy_set_header X-Real-IP $remote_addr;\n"
    "proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;\n"
    "proxy_set_header X-Forwarded-Proto $scheme;\n"
)


def bash(script, *arguments, entree="", env=None):
    """Lance SCRIPT avec les fonctions des scripts d'exploitation chargées ; renvoie (code, sortie, erreurs)."""
    resultat = subprocess.run(  # noqa: S603
        [BASH, "-c", ". scripts/lib/commun.sh; . scripts/lib/reponses.sh; " + script, "bash", *arguments],
        cwd=RACINE, capture_output=True, text=True, timeout=60, check=False, input=entree,
        env={**os.environ, **(env or {})},
    )
    return resultat.returncode, resultat.stdout, resultat.stderr


def sortie(script, *arguments, **options):
    code, texte, erreurs = bash(script, *arguments, **options)
    if code != 0:
        raise AssertionError(f"bash a échoué ({code}) : {erreurs}")
    return texte


def port_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def source_utilisable(adresse):
    """Vrai si l'on peut ouvrir une connexion depuis ADRESSE (127.0.0.2… : vrai sous Linux, pas partout)."""
    try:
        with socket.socket() as s:
            s.bind((adresse, 0))
        return True
    except OSError:
        return False


class Application(BaseHTTPRequestHandler):
    """Joue gunicorn : répond 200 avec les en-têtes reçus de nginx."""

    vus = []

    def do_GET(self):  # noqa: N802 (nom imposé par http.server)
        recu = {"proto": self.headers.get("X-Forwarded-Proto"), "xff": self.headers.get("X-Forwarded-For"),
                "host": self.headers.get("Host"), "chemin": self.path}
        Application.vus.append(recu)
        corps = json.dumps(recu).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def log_message(self, *arguments):
        pass


@skipUnless(NGINX_BIN, "nginx absent : essais avec un vrai nginx sautés")
class NginxReel(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not (source_utilisable(RELAIS) and source_utilisable(AUTRE)):
            raise cls.skipException("connexions depuis 127.0.0.2 / 127.0.0.3 impossibles ici")
        version = subprocess.run([NGINX_BIN, "-v"], capture_output=True, text=True, check=False).stderr  # noqa: S603
        trouve = re.search(r"nginx/(\d+)\.(\d+)\.(\d+)", version)
        cls.http2_on = not trouve or tuple(map(int, trouve.groups())) >= (1, 25, 1)
        cls.application = ThreadingHTTPServer(("127.0.0.1", 0), Application)
        threading.Thread(target=cls.application.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.application.shutdown()
        cls.application.server_close()
        super().tearDownClass()

    def setUp(self):
        Application.vus.clear()

    # --- Lancement d'un nginx avec le site tel qu'install.sh l'écrit -----------------------------------------------
    def demarrer(self, site):
        """Lance nginx avec SITE (texte du site installé), adapté pour tourner dans un dossier temporaire."""
        dossier = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, dossier, True)
        for sous in ("logs", "logs/seniors", "static", "ssl", "www", "tmp"):
            (dossier / sous).mkdir()
        self.ports = {"80": port_libre(), "443": port_libre()}
        if "/etc/ssl/seniors/" in site:
            if not OPENSSL:
                self.skipTest("openssl absent")
            subprocess.run(  # noqa: S603
                [OPENSSL, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", f"/CN={NOM}",
                 "-keyout", str(dossier / "ssl" / "privkey.pem"), "-out", str(dossier / "ssl" / "fullchain.pem")],
                check=True, capture_output=True, timeout=60)
        remplacements = {
            "/var/log/nginx/": f"{dossier}/logs/", "/opt/seniors/current/static_collected/": f"{dossier}/static/",
            "/etc/ssl/seniors/": f"{dossier}/ssl/", "/var/www/html": f"{dossier}/www",
            "http://127.0.0.1:8000": f"http://127.0.0.1:{self.application.server_address[1]}",
            "include /etc/nginx/proxy_params;": PROXY_PARAMS,
        }
        for avant, apres in remplacements.items():
            site = site.replace(avant, apres)
        site = re.sub(r"^\s*listen \[::\]:\d+( ssl)?;\n", "", site, flags=re.MULTILINE)
        if not self.http2_on:
            # « http2 on; » : nginx 1.25.1 et suivants (Debian 13 : 1.26) ; retiré pour un nginx plus ancien.
            site = site.replace("    http2 on;\n", "")
        site = re.sub(r"listen (80|443)( ssl)?;", lambda m: f"listen 127.0.0.1:{self.ports[m[1]]}{m[2] or ''};", site)
        (dossier / "site.conf").write_text(site, encoding="utf-8")
        temporaires = "".join(f"    {nom}_temp_path {dossier}/tmp/{nom};\n"
                              for nom in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi"))
        (dossier / "nginx.conf").write_text(
            ("user root;\n" if os.geteuid() == 0 else "")
            + f"worker_processes 1;\npid {dossier}/nginx.pid;\nerror_log {dossier}/logs/principal.log warn;\n"
            "events { worker_connections 64; }\n"
            f"http {{\n    access_log {dossier}/logs/general.log combined;\n{temporaires}"
            f"    include {dossier}/site.conf;\n}}\n", encoding="utf-8")
        nginx = subprocess.Popen(  # noqa: S603
            [NGINX_BIN, "-p", str(dossier), "-c", str(dossier / "nginx.conf"), "-e", str(dossier / "logs/demarrage.log"),
             "-g", "daemon off;"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self.addCleanup(self._arreter, nginx)
        ports = [self.ports[p] for p in ("80", "443") if f":{self.ports[p]}" in site]
        for _ in range(100):
            if nginx.poll() is not None:
                self.fail(f"nginx refuse la configuration : {nginx.stderr.read().decode()}")
            try:
                for port in ports:
                    socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.05)
        else:
            self.fail("nginx ne démarre pas")
        self.dossier = dossier
        return dossier

    @staticmethod
    def _arreter(nginx):
        nginx.terminate()
        try:
            nginx.wait(timeout=10)
        except subprocess.TimeoutExpired:
            nginx.kill()
        nginx.stderr.close()

    def demander(self, port, chemin="/connexion/", source=RELAIS, en_tetes=None, tls=False):
        """Requête GET envoyée depuis SOURCE ; renvoie (code, ce que l'application a reçu ou None)."""
        avant = len(Application.vus)
        if tls:
            contexte = ssl.create_default_context()
            contexte.check_hostname = False
            contexte.verify_mode = ssl.CERT_NONE
            connexion = http.client.HTTPSConnection("127.0.0.1", self.ports[port], timeout=5,
                                                    source_address=(source, 0), context=contexte)
        else:
            connexion = http.client.HTTPConnection("127.0.0.1", self.ports[port], timeout=5,
                                                   source_address=(source, 0))
        try:
            connexion.request("GET", chemin, headers={"Host": NOM, **(en_tetes or {})})
            reponse = connexion.getresponse()
            reponse.read()
        finally:
            connexion.close()
        recu = Application.vus[-1] if len(Application.vus) > avant else None
        return reponse.status, recu

    def journaux(self):
        return "".join(f.read_text(encoding="utf-8", errors="replace") for f in sorted((self.dossier / "logs").rglob("*")) if f.is_file())

    def site_relais(self, liaison):
        return sortie('site_nginx deploy/nginx/seniors-frontal.conf "$1" "$2" "$3"', NOM, RELAIS, liaison)

    # --- SRV-02 : mode relais en HTTP -----------------------------------------------------------------------------
    def test_srv02_relais_transmet_adresse_et_protocole_du_visiteur(self):
        self.demarrer(self.site_relais("http"))
        code, recu = self.demander("80", en_tetes={"X-Forwarded-For": VISITEUR, "X-Forwarded-Proto": "https"})
        self.assertEqual(code, 200)
        self.assertEqual((recu["xff"], recu["proto"], recu["host"]), (VISITEUR, "https", NOM))

    def test_srv02_protocole_non_force(self):
        # Avant : « https » forcé. Visite annoncée en HTTP par le relais (sans « Force SSL ») : l'application reçoit
        # « http » et renvoie vers HTTPS.
        self.demarrer(self.site_relais("http"))
        for en_tetes in ({"X-Forwarded-For": VISITEUR}, {"X-Forwarded-For": VISITEUR, "X-Forwarded-Proto": "http"}):
            with self.subTest(en_tetes=en_tetes):
                code, recu = self.demander("80", en_tetes=en_tetes)
                self.assertEqual((code, recu["proto"]), (200, "http"))

    def test_srv02_autre_machine_refusee(self):
        # Avant : toute machine du réseau était servie et pouvait se faire passer pour n'importe quel visiteur.
        self.demarrer(self.site_relais("http"))
        for en_tetes in ({}, {"X-Forwarded-For": RELAIS, "X-Forwarded-Proto": "https"},
                         {"X-Forwarded-For": f"{VISITEUR}, {RELAIS}"}):
            for chemin in ("/connexion/", "/", "/static/x.css", "/annuler/jeton/"):
                with self.subTest(en_tetes=en_tetes, chemin=chemin):
                    self.assertEqual(self.demander("80", chemin, source=AUTRE, en_tetes=en_tetes), (403, None))

    def test_srv02_ce_serveur_lui_meme_servi(self):
        # Contrôles locaux (install.sh, verifier-installation.sh) : depuis 127.0.0.1, comme le relais.
        self.demarrer(self.site_relais("http"))
        code, recu = self.demander("80", source="127.0.0.1", en_tetes={"X-Forwarded-Proto": "https"})
        self.assertEqual((code, recu["proto"], recu["xff"]), (200, "https", "127.0.0.1"))

    # --- SRV-03 : mode relais en HTTPS ----------------------------------------------------------------------------
    def test_srv03_liaison_chiffree_avec_le_relais(self):
        self.demarrer(self.site_relais("https"))
        code, recu = self.demander("443", tls=True, en_tetes={"X-Forwarded-For": VISITEUR, "X-Forwarded-Proto": "https"})
        self.assertEqual((code, recu["xff"], recu["proto"]), (200, VISITEUR, "https"))
        self.assertEqual(self.demander("443", tls=True, source=AUTRE, en_tetes={"X-Forwarded-Proto": "https"}),
                         (403, None))
        # Plus rien en clair : le port 80 n'est pas ouvert.
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", self.ports["80"]), timeout=1).close()

    # --- PUB-01 : liens personnels hors des journaux ----------------------------------------------------------------
    LIENS = ("/connexion/mot-de-passe/MQ/JETON-MDP-1/", "/annuler/JETON-ANNULATION-2/", "/pointage/JETON-POINTAGE-3/")

    def test_pub01_relais_liens_personnels_hors_journal(self):
        self.demarrer(self.site_relais("http"))
        for lien in self.LIENS:
            code, recu = self.demander("80", lien, en_tetes={"X-Forwarded-For": VISITEUR})
            self.assertEqual((code, recu["chemin"]), (200, lien))
        self.demander("80", "/connexion/", en_tetes={"X-Forwarded-For": VISITEUR})
        # Refusés avant d'atteindre leur emplacement (autre machine que le relais) : pas écrits non plus.
        for lien in self.LIENS:
            self.assertEqual(self.demander("80", lien, source=AUTRE), (403, None))
        self.demander("80", "/activites/", source=AUTRE)
        journaux = self.journaux()
        self.assertIn('"GET /connexion/ HTTP/1.1"', journaux)
        self.assertIn('"GET /activites/ HTTP/1.1" 403', journaux)
        self.assertNotIn("JETON", journaux)

    def test_pub01_relais_https_lien_refuse_hors_journal(self):
        self.demarrer(self.site_relais("https"))
        for lien in self.LIENS:
            self.assertEqual(self.demander("443", lien, source=AUTRE, tls=True), (403, None))
        self.assertNotIn("JETON", self.journaux())

    def test_pub01_sans_relais_liens_personnels_hors_journal(self):
        site = sortie('site_nginx deploy/nginx/seniors.conf "$1"', NOM)
        self.demarrer(site)
        for lien in self.LIENS:
            # Port 80 : renvoyé vers HTTPS, sans rien écrire (avant : journal général de nginx, adresse complète).
            self.assertEqual(self.demander("80", lien, source="127.0.0.1"), (301, None))
            code, recu = self.demander("443", lien, source="127.0.0.1", tls=True)
            self.assertEqual((code, recu["chemin"]), (200, lien))
        self.assertEqual(self.demander("80", "/activites/", source="127.0.0.1"), (301, None))
        journaux = self.journaux()
        self.assertNotIn("JETON", journaux)
        # Le reste du port 80 va dans le journal du site (sans Referer), plus dans le journal général.
        self.assertIn('"GET /activites/ HTTP/1.1" 301', (self.dossier / "logs" / "seniors" / "seniors-access.log").read_text())
        self.assertNotIn("/activites/", (self.dossier / "logs" / "general.log").read_text()
                         if (self.dossier / "logs" / "general.log").exists() else "")


class PareFeuLocal(SimpleTestCase):
    """SRV-02 : pare-feu nftables proposé par regler-ouverture.sh (refus par défaut, SSH depuis l'administration)."""

    def regles(self, mode, relais="192.0.2.10", admin="10.1.0.0/16", ssh="22", autres=""):
        return sortie('regles_parefeu "$@"', mode, relais, admin, ssh, autres)

    def acceptations(self, regles):
        return [ligne.strip() for ligne in regles.splitlines() if ligne.strip().endswith('"') and " accept " in ligne]

    def test_refus_par_defaut_et_ssh_depuis_l_administration_seulement(self):
        for mode in ("direct", "https", "http"):
            with self.subTest(mode=mode):
                regles = self.regles(mode, admin="10.1.0.0/16,2001:db8:a::/48", ssh="22,2222")
                self.assertIn("type filter hook input priority filter; policy drop;", regles)
                self.assertIn("ct state established,related accept", regles)
                self.assertIn('iif "lo" accept', regles)
                ssh = [ligne for ligne in self.acceptations(regles) if "SSH" in ligne]
                self.assertEqual(ssh, [
                    "ip saddr { 10.1.0.0/16 } tcp dport { 22, 2222 } accept comment \"SSH, depuis le réseau d'administration\"",
                    "ip6 saddr { 2001:db8:a::/48 } tcp dport { 22, 2222 } accept comment \"SSH, depuis le réseau "
                    "d'administration\""])

    def test_site_selon_le_mode(self):
        attendus = {
            "direct": ['tcp dport { 80, 443 } accept comment "site, pour tous"'],
            "https": ['ip saddr { 192.0.2.10 } tcp dport { 443 } accept comment "site, depuis le relais seulement"'],
            "http": ['ip saddr { 192.0.2.10 } tcp dport { 80 } accept comment "site, depuis le relais seulement"'],
        }
        for mode, attendu in attendus.items():
            with self.subTest(mode=mode):
                site = [ligne for ligne in self.acceptations(self.regles(mode)) if "site" in ligne]
                self.assertEqual(site, attendu)

    def test_relais_ipv6_et_autres_ports(self):
        regles = self.regles("https", relais="192.0.2.10,2001:db8::10", autres="10050,161")
        self.assertIn('ip6 saddr { 2001:db8::10 } tcp dport { 443 } accept comment "site, depuis le relais seulement"',
                      regles)
        self.assertIn("ip saddr { 10.1.0.0/16 } tcp dport { 10050, 161 } accept", regles)

    def test_reglages_relus(self):
        with tempfile.TemporaryDirectory() as dossier:
            fichier = Path(dossier) / "parefeu.nft"
            fichier.write_text(self.regles("http", autres="10050"), encoding="utf-8")
            lus = sortie('for n in MODE RELAIS ADMINISTRATION SSH AUTRES_PORTS; do reglage_parefeu "$n" "$1"; done',
                         str(fichier))
            self.assertEqual(lus, "http\n192.0.2.10\n10.1.0.0/16\n22\n10050\n")

    @skipUnless(shutil.which("nft"), "nftables absent")
    def test_regles_acceptees_par_nftables(self):
        with tempfile.TemporaryDirectory() as dossier:
            for mode in ("direct", "https", "http"):
                fichier = Path(dossier) / f"{mode}.nft"
                fichier.write_text(self.regles(mode, relais="192.0.2.10,2001:db8::10",
                                               admin="10.1.0.0/16,2001:db8:a::/48", autres="10050"), encoding="utf-8")
                controle = subprocess.run([shutil.which("nft"), "-c", "-f", str(fichier)],  # noqa: S603
                                          capture_output=True, text=True, timeout=30, check=False)
                if controle.returncode != 0 and "Operation not permitted" in controle.stderr:
                    self.skipTest("nft -c demande des droits ici")
                self.assertEqual(controle.returncode, 0, controle.stderr)

    def test_reseaux_d_administration(self):
        for texte in ("10.1.0.0/16", " 10.1.0.0/16 , 192.0.2.5 ", "2001:db8::/48", "10.1.2.3/24"):
            with self.subTest(texte=texte):
                self.assertEqual(bash('reseaux_valides "$1"', texte)[0], 0)
        for texte in ("", "0.0.0.0/0", "::/0", "127.0.0.1", "::1", "10.1.0.0/33", "tout", "10.1.0.0/16;", "10.1.0.0,"):
            with self.subTest(texte=texte):
                self.assertNotEqual(bash('reseaux_valides "$1"', texte)[0], 0)
        self.assertEqual(sortie('normaliser_reseaux "$1"', "10.1.2.3/24, 2001:DB8::1"), "10.1.2.0/24,2001:db8::1/128\n")

    def test_poste_dans_le_reseau(self):
        for adresse, attendu in (("10.1.4.5", 0), ("::ffff:10.1.4.5", 0), ("10.2.4.5", 1), ("2001:db8::9", 0)):
            with self.subTest(adresse=adresse):
                self.assertEqual(bash('adresse_dans_reseaux "$1" "$2"', adresse, "10.1.0.0/16,2001:db8::/32")[0], attendu)

    def test_ports(self):
        for texte, attendu in (("", 0), ("10050", 0), ("22, 10050", 0), ("0", 1), ("65536", 1), ("80-90", 1)):
            with self.subTest(texte=texte):
                self.assertEqual(bash('ports_valides "$1"', texte)[0], attendu)

    def test_services_qui_seraient_fermes_et_connexions_ssh(self):
        ecoute = ("LISTEN 0 4096 0.0.0.0:22 0.0.0.0:*\nLISTEN 0 4096 127.0.0.1:5432 0.0.0.0:*\n"
                  "LISTEN 0 4096 [::]:10050 [::]:*\nLISTEN 0 4096 [::1]:25 [::]:*\nLISTEN 0 511 0.0.0.0:443 0.0.0.0:*\n"
                  "LISTEN 0 4096 *:9100 *:*\nLISTEN 0 4096 127.0.0.1:8000 0.0.0.0:*\n")
        self.assertEqual(sortie('printf "%s" "$1" | ports_a_fermer 22', ecoute), "9100,10050\n")
        self.assertEqual(sortie('printf "%s" "$1" | ports_a_fermer 22 9100', ecoute), "10050\n")
        etablies = ("ESTAB 0 0 10.1.2.3:22 10.1.9.9:51234\nESTAB 0 0 [::ffff:10.1.2.3]:22 [::ffff:10.1.9.8]:5555\n"
                    "ESTAB 0 0 [2001:db8::1]:22 [2001:db8::9]:5555\n")
        self.assertEqual(sortie('printf "%s" "$1" | filtrer_pairs', etablies), "10.1.9.8\n10.1.9.9\n2001:db8::9\n")

    # --- Pose : jamais gardé sans confirmation ----------------------------------------------------------------------
    def simuler(self, script, entree="", connexion_ssh="10.1.9.9", parefeu_avant=None):
        """Lance SCRIPT avec parefeu.sh chargé et nft, systemctl, systemd-run, ss, sshd simulés ; renvoie
        (code, journal des commandes simulées, dossier)."""
        dossier = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, dossier, True)
        commandes = dossier / "bin"
        commandes.mkdir()
        (dossier / "unites").mkdir()
        journal = dossier / "commandes.log"
        for nom in ("nft", "systemctl", "systemd-run"):
            (commandes / nom).write_text(f'#!/bin/sh\necho "{nom} $*" >> "{journal}"\n'
                                         + ('[ "$1 $2" = "is-active --quiet" ] && exit 3\n' if nom == "systemctl" else "")
                                         + "exit 0\n")
        (commandes / "ss").write_text("#!/bin/sh\n"
                                      + (f'echo "ESTAB 0 0 10.1.2.3:22 {connexion_ssh}:51234"\n' if connexion_ssh else ""))
        (commandes / "sshd").write_text("#!/bin/sh\nexit 1\n")
        for fichier in commandes.iterdir():
            fichier.chmod(0o755)
        if parefeu_avant:
            (dossier / "parefeu.nft").write_text(parefeu_avant, encoding="utf-8")
        outils = (
            "titre() { :; }; explication() { :; }\n"
            'oui_non() { local r; read -r r || r=""; r="${r:-$2}"; [[ "$r" =~ ^[oO] ]]; }\n'
            'demander_valide() { local r; read -r r || r=""; [[ -z "$r" ]] && r="${!1:-}"; printf -v "$1" "%s" "$r";'
            ' "$3" "$r" || return 1; }\n'
        )
        # commun.sh remet le PATH du système : les commandes simulées passent devant APRÈS son chargement, et l'on
        # s'arrête (code 99) si ce n'était pas le cas, pour ne jamais toucher au pare-feu de la machine des tests.
        code, _, erreurs = bash(
            'export PATH="$BIN:$PATH"; for c in nft systemctl systemd-run ss; do'
            ' [[ "$(command -v "$c")" == "$BIN/$c" ]] || exit 99; done; '
            f'. scripts/lib/parefeu.sh; {outils} OUI="${{OUI:-0}}"; TRAVAIL="$D"; SOURCE="$PWD"; ' + script,
            entree=entree,
            env={"BIN": str(commandes), "D": str(dossier),
                 "SENIORS_PAREFEU_FICHIER": str(dossier / "parefeu.nft"), "SENIORS_DOSSIER_UNITES": str(dossier / "unites")})
        self.assertNotEqual(code, 99, "commandes simulées introuvables : essai arrêté")
        return code, (journal.read_text() if journal.exists() else ""), dossier, erreurs

    def test_srv02_sans_confirmation_le_pare_feu_est_retire(self):
        # Réponse « non », ou pas de réponse (session coupée : fin de l'entrée) : remis comme avant, rien de gardé.
        for entree in ("n\n", ""):
            with self.subTest(entree=entree):
                code, journal, dossier, erreurs = self.simuler(
                    'regles_parefeu http 192.0.2.10 10.1.0.0/16 > "$D/nouveau.nft"; appliquer_parefeu "$D/nouveau.nft"',
                    entree=entree)
                self.assertEqual(code, 0, erreurs)
                lignes_journal = journal.splitlines()
                secours = next(i for i, ligne in enumerate(lignes_journal) if ligne.startswith("systemd-run"))
                pose = lignes_journal.index(f"nft -f {dossier}/nouveau.nft")
                # Le retrait automatique est programmé AVANT la pose, par systemd (survit à la coupure de la session).
                self.assertLess(secours, pose)
                self.assertRegex(lignes_journal[secours], r"--on-active=180 /bin/sh -c \S*nft delete table inet "
                                                          r"seniors_parefeu$")
                self.assertTrue([ligne for ligne in lignes_journal[pose:] if ligne.endswith("delete table inet "
                                                                                             "seniors_parefeu")])
                self.assertFalse((dossier / "parefeu.nft").exists())
                self.assertFalse((dossier / "unites" / "seniors-parefeu.service").exists())
                self.assertNotIn("enable", journal)

    def test_srv02_avec_confirmation_le_pare_feu_est_garde(self):
        code, journal, dossier, erreurs = self.simuler(
            'regles_parefeu http 192.0.2.10 10.1.0.0/16 > "$D/nouveau.nft"; appliquer_parefeu "$D/nouveau.nft"',
            entree="o\n")
        self.assertEqual(code, 0, erreurs)
        self.assertIn("systemctl stop seniors-parefeu-secours.timer", journal)
        # Démarré tout de suite : sinon un rechargement de nftables (« flush ruleset ») effacerait les règles.
        self.assertIn("systemctl enable --now seniors-parefeu.service", journal)
        self.assertNotIn("delete table", journal.split(f"nft -f {dossier}/nouveau.nft", 1)[1])
        self.assertEqual((dossier / "parefeu.nft").read_text(), (dossier / "nouveau.nft").read_text())
        self.assertTrue((dossier / "unites" / "seniors-parefeu.service").exists())

    def test_srv02_changement_sans_confirmation_remet_le_pare_feu_d_avant(self):
        avant = self.regles("http", admin="10.1.0.0/16")
        code, journal, dossier, erreurs = self.simuler(
            'regles_parefeu http 192.0.2.10 10.2.0.0/16 > "$D/nouveau.nft"; appliquer_parefeu "$D/nouveau.nft"',
            entree="n\n", parefeu_avant=avant)
        self.assertEqual(code, 0, erreurs)
        self.assertRegex(journal, rf"systemd-run .*--on-active=180 /bin/sh -c \S*nft -f {dossier}/parefeu.nft")
        self.assertEqual((dossier / "parefeu.nft").read_text(), avant)

    def test_srv02_poste_hors_du_reseau_d_administration(self):
        # Connexion SSH en cours depuis 10.9.9.9, réseau indiqué 10.1.0.0/16 : rien n'est posé sans « oui » explicite.
        code, journal, _dossier, erreurs = self.simuler(
            "RELAIS=192.0.2.10; LIAISON=https; proposer_parefeu", entree="o\n10.1.0.0/16\n\n\n", connexion_ssh="10.9.9.9")
        self.assertEqual(code, 0, erreurs)
        self.assertNotIn("nft -f", journal)
        self.assertNotIn("systemd-run", journal)

    def test_srv02_poste_dans_le_reseau_d_administration(self):
        code, journal, dossier, erreurs = self.simuler(
            "RELAIS=192.0.2.10; LIAISON=https; proposer_parefeu", entree="o\n10.1.0.0/16\n\no\no\n")
        self.assertEqual(code, 0, erreurs)
        self.assertIn(f"nft -f {dossier}/parefeu.nft", journal.replace(f"nft -c -f {dossier}/parefeu.nft", ""))
        regles = (dossier / "parefeu.nft").read_text()
        self.assertIn("# @MODE=https\n# @RELAIS=192.0.2.10\n# @ADMINISTRATION=10.1.0.0/16\n", regles)

    def test_srv02_jamais_pose_sans_question(self):
        # --oui : aucune pose (il faut une confirmation de vive voix).
        code, journal, _dossier, erreurs = self.simuler("OUI=1; RELAIS=192.0.2.10; LIAISON=https; proposer_parefeu")
        self.assertEqual(code, 0, erreurs)
        self.assertEqual(journal, "")
        # Proposé, mais refusé (réponse par défaut) : rien non plus.
        code, journal, _dossier, erreurs = self.simuler("RELAIS=192.0.2.10; LIAISON=https; proposer_parefeu",
                                                        entree="\n")
        self.assertEqual(code, 0, erreurs)
        self.assertNotIn("nft", journal)

    def test_pare_feu_en_place_suit_l_ouverture_avec_le_meme_acces_ssh(self):
        avant = self.regles("http", admin="10.1.0.0/16", autres="10050")
        code, journal, dossier, erreurs = self.simuler(
            "RELAIS=192.0.2.10; LIAISON=https; mettre_a_jour_parefeu", parefeu_avant=avant)
        self.assertEqual(code, 0, erreurs)
        apres = (dossier / "parefeu.nft").read_text()
        self.assertEqual(apres, self.regles("https", admin="10.1.0.0/16", autres="10050"))
        self.assertIn("nft -f", journal)

    def test_service_de_demarrage(self):
        unite = (RACINE / "deploy" / "systemd" / "seniors-parefeu.service").read_text(encoding="utf-8")
        for attendu in ("ConditionPathExists=/etc/seniors/parefeu.nft", "After=nftables.service",
                        "PartOf=nftables.service", "ExecStart=/usr/sbin/nft -f /etc/seniors/parefeu.nft",
                        "ExecStop=-/usr/sbin/nft delete table inet seniors_parefeu", "Before=network-pre.target"):
            self.assertIn(attendu, unite)
        self.assertNotIn("seniors-parefeu.service", sortie('echo "${SENIORS_UNITES[*]}"'))


class JournauxSansLiensPersonnels(SimpleTestCase):
    """PUB-01 : réglage du journal du relais documenté, emplacements sans journal dans les deux sites nginx."""

    def test_pub01_mot_de_passe_hors_journal_dans_les_deux_sites(self):
        for modele in ("seniors.conf", "seniors-frontal.conf"):
            with self.subTest(modele=modele):
                texte = (NGINX / modele).read_text(encoding="utf-8")
                bloc = texte[texte.index("    location ^~ /connexion/mot-de-passe/ {"):]
                bloc = bloc[:bloc.index("    }")]
                self.assertIn("access_log off;", bloc)
                self.assertIn("error_log /var/log/nginx/seniors/seniors-error.log crit;", bloc)
                self.assertIn("limit_req zone=seniors_connexion", bloc)

    def test_pub01_port_80_sans_relais(self):
        texte = (NGINX / "seniors.conf").read_text(encoding="utf-8")
        bloc_80 = texte[texte.index("server {"):texte.index("server {", texte.index("server {") + 1)]
        self.assertIn("access_log /var/log/nginx/seniors/seniors-access.log seniors if=$seniors_journal;", bloc_80)
        self.assertIn("location ~ ^/(annuler|pointage|connexion/mot-de-passe)/ {\n        access_log off;", bloc_80)

    def test_pub01_reglage_du_relais_documente(self):
        bloc = sortie("bloc_journal_relais")
        installation = (RACINE / "docs" / "exploitation" / "installation.md").read_text(encoding="utf-8")
        self.assertIn(bloc, installation)
        self.assertIn("Journal d'accès du relais", installation)

    def test_controles_de_verifier_installation(self):
        script = (RACINE / "scripts" / "verifier-installation.sh").read_text(encoding="utf-8")
        for attendu in ("nginx ne sert que le relais", "Visite venant d'une autre machine que le relais refusée",
                        "renvoyée vers HTTPS par l'application", "Pare-feu local actif", "Liaison EN CLAIR",
                        "lien de mot de passe hors journal", "liens personnels hors journal même refusés", "Pare-feu local réglé pour l'ouverture en place"):
            self.assertIn(attendu, script)
