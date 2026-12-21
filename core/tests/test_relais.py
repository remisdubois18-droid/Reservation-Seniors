"""Publication derrière le relais de la DSI (Nginx Proxy Manager) : adresse réelle des visiteurs vue par l'application,
modèle nginx seniors-frontal.conf, fonctions des scripts d'installation (scripts/lib/commun.sh et reponses.sh).

Chaîne en mode relais : visiteur → relais de la DSI (HTTPS) → nginx de ce serveur (HTTP, port 80 ; retrouve l'adresse
du visiteur grâce à set_real_ip_from) → gunicorn sur 127.0.0.1:8000, qui reçoit « X-Forwarded-For: <visiteur> ».
"""

import shutil
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

from django.test import Client, RequestFactory, SimpleTestCase, TestCase

from core.models import TentativeConnexion
from core.security import client_ip
from core.tests.fabriques import creer_agent

RACINE = Path(__file__).resolve().parents[2]
NGINX = RACINE / "deploy" / "nginx"
BASH = shutil.which("bash") or "/bin/bash"
VISITEUR = "203.0.113.7"


def bash(script, *arguments):
    """Lance SCRIPT avec les fonctions des scripts d'exploitation chargées ; renvoie la sortie (échec si code ≠ 0)."""
    resultat = subprocess.run(  # noqa: S603
        [BASH, "-c", ". scripts/lib/commun.sh; . scripts/lib/reponses.sh; " + script, "bash", *arguments],
        cwd=RACINE, capture_output=True, text=True, timeout=30, check=False,
    )
    if resultat.returncode != 0:
        raise AssertionError(f"bash a échoué ({resultat.returncode}) : {resultat.stderr}")
    return resultat.stdout


def lignes(texte):
    return [ligne.strip() for ligne in texte.splitlines() if ligne.strip() and not ligne.strip().startswith("#")]


class AdresseDuVisiteur(SimpleTestCase):
    """core.security.client_ip : seul nginx local (127.0.0.1) parle à gunicorn ; son X-Forwarded-For est cru."""

    def _ip(self, remote, forwarded=None):
        extra = {"REMOTE_ADDR": remote}
        if forwarded is not None:
            extra["HTTP_X_FORWARDED_FOR"] = forwarded
        return client_ip(RequestFactory().get("/", **extra))

    def test_derriere_le_relais(self):
        # seniors-frontal.conf transmet seulement l'adresse retrouvée du visiteur.
        self.assertEqual(self._ip("127.0.0.1", VISITEUR), VISITEUR)

    def test_sans_relais_nginx_ajoute_l_adresse_en_dernier(self):
        # seniors.conf (proxy_params) ajoute l'adresse vue par nginx après ce que le visiteur a écrit.
        self.assertEqual(self._ip("127.0.0.1", f"6.6.6.6, {VISITEUR}"), VISITEUR)

    def test_en_tete_d_un_inconnu_ignore(self):
        # Une requête qui n'arrive pas par nginx local : son X-Forwarded-For ne compte pas.
        self.assertEqual(self._ip("192.0.2.10", "6.6.6.6"), "192.0.2.10")

    def test_en_tete_illisible(self):
        self.assertEqual(self._ip("127.0.0.1", "n'importe quoi"), "127.0.0.1")
        self.assertEqual(self._ip("127.0.0.1", ""), "127.0.0.1")

    def test_ipv6(self):
        self.assertEqual(self._ip("::1", "2001:db8::7"), "2001:db8::7")


class LimitationParVisiteur(TestCase):
    """Derrière le relais, chaque visiteur a son propre compteur d'essais (pas un seul pour tout le relais)."""

    def setUp(self):
        creer_agent(email="claire@exemple.fr")

    def _essai(self, visiteur):
        return Client().post("/connexion/", {"email": "claire@exemple.fr", "mot_de_passe": "faux"},
                             HTTP_X_FORWARDED_FOR=visiteur)

    def test_echec_note_a_l_adresse_du_visiteur(self):
        self._essai(VISITEUR)
        self.assertTrue(TentativeConnexion.objects.filter(ip=VISITEUR).exists())
        self.assertFalse(TentativeConnexion.objects.filter(ip="127.0.0.1").exists())

    def test_un_visiteur_bloque_n_empeche_pas_les_autres(self):
        TentativeConnexion.objects.bulk_create([TentativeConnexion(ip=VISITEUR) for _ in range(20)])
        self.assertContains(self._essai(VISITEUR), "Trop d’essais depuis cet appareil")
        self.assertNotContains(self._essai("198.51.100.2"), "Trop d’essais depuis cet appareil")


class ModeleNginxRelais(SimpleTestCase):
    """deploy/nginx/seniors-frontal.conf : HTTP seulement, et pour le reste comme seniors.conf."""

    def setUp(self):
        self.relais = (NGINX / "seniors-frontal.conf").read_text(encoding="utf-8")
        self.https = (NGINX / "seniors.conf").read_text(encoding="utf-8")

    def test_http_seulement_sans_certificat(self):
        actives = lignes(self.relais)
        self.assertIn("listen 80;", actives)
        for interdit in ("443", "ssl", "certificate", "return 301"):
            self.assertFalse([ligne for ligne in actives if interdit in ligne], interdit)

    def test_adresse_reelle_et_https_transmis(self):
        actives = lignes(self.relais)
        self.assertEqual([ligne for ligne in self.relais.splitlines() if ligne.strip() == "# @FRONTAUX@"],
                         ["    # @FRONTAUX@"])
        for attendue in ("real_ip_header X-Forwarded-For;", "real_ip_recursive on;",
                         "proxy_set_header Host $http_host;", "proxy_set_header X-Forwarded-For $remote_addr;",
                         "proxy_set_header X-Forwarded-Proto https;"):
            self.assertIn(attendue, actives)
        # proxy_params enverrait en plus « X-Forwarded-Proto: http » ($scheme) : Django ne lirait que celui-là.
        self.assertNotIn("proxy_params", "\n".join(actives))
        self.assertNotIn("$scheme", "\n".join(actives))

    def test_en_tetes_herites_par_tous_les_emplacements(self):
        # Un emplacement qui redéfinirait un proxy_set_header perdrait tous ceux du bloc server.
        avant, _, emplacements = self.relais.partition("    location ")
        self.assertIn("proxy_set_header X-Forwarded-Proto https;", avant)
        self.assertNotIn("proxy_set_header", emplacements)

    def test_memes_emplacements_limitations_et_journaux(self):
        directives = ("location", "limit_req", "limit_conn", "log_format", "access_log", "error_log", "alias", "expires",
                      "add_header", "client_max_body_size", "server_tokens", "proxy_pass", "proxy_read_timeout",
                      "proxy_headers_hash")

        def communes(texte):
            # HSTS ajouté par nginx : seulement quand il gère lui-même HTTPS (derrière le relais, posé par l'application).
            return Counter(ligne for ligne in lignes(texte) if ligne.split()[0].startswith(directives)
                           and "Strict-Transport-Security" not in ligne)

        # seniors.conf : réglages généraux, puis le bloc HTTPS (le premier bloc ne fait que rediriger vers HTTPS).
        generaux, _redirection, bloc_https = self.https.split("\nserver {")
        self.assertEqual(communes(self.relais), communes(generaux + bloc_https))

    def test_exigences_vis_a_vis_du_relais_en_tete(self):
        en_tete = self.relais.split("# ====", 2)[1]
        for exigence in ("Host", "X-Forwarded-For", "HTTP vers HTTPS", "port 80", "QUE depuis le relais"):
            self.assertIn(exigence, en_tete)


class ScriptsRelais(SimpleTestCase):
    """Fonctions de scripts/lib/commun.sh utilisées par install.sh, verifier-installation.sh, seniors-infos-relais."""

    def test_adresses_du_relais_acceptees(self):
        for texte in ("", "192.0.2.10", " 192.0.2.10 , 192.0.2.11 ", "2001:db8::10", "1:2:3:4:5:6:7:8"):
            with self.subTest(texte=texte):
                self.assertEqual(bash('relais_valide "$1" && echo oui', texte), "oui\n")

    def test_adresses_du_relais_refusees(self):
        for texte in ("192.0.2.256", "127.0.0.1", "0.0.0.0", "010.1.1.1", "192.0.2.0/24", "::1", "::", "1:2:3",  # noqa: S104
                      "1::2::3", "192.0.2.10,", ",192.0.2.10", "192.0.2.10,,192.0.2.11", "relais.ville.fr",
                      "192.0.2.10;"):
            with self.subTest(texte=texte):
                self.assertEqual(bash('relais_valide "$1" || echo non', texte), "non\n")

    def test_adresses_normalisees(self):
        self.assertEqual(bash('normaliser_relais "$1"', " 192.0.2.10 , 2001:DB8::1 "), "192.0.2.10,2001:db8::1\n")

    def test_site_installe_derriere_le_relais(self):
        site = bash('site_nginx deploy/nginx/seniors-frontal.conf seniors.ville.fr "$1"', "192.0.2.10,192.0.2.11")
        self.assertIn("    set_real_ip_from 192.0.2.10;\n    set_real_ip_from 192.0.2.11;\n    real_ip_header", site)
        self.assertIn("server_name seniors.ville.fr;", site)
        self.assertNotIn("exemple.fr", site)
        self.assertNotIn("# @FRONTAUX@\n", site)
        with tempfile.TemporaryDirectory() as dossier:
            fichier = Path(dossier) / "seniors"
            fichier.write_text(site, encoding="utf-8")
            self.assertEqual(bash('relais_du_site "$1"', str(fichier)), "192.0.2.10,192.0.2.11\n")

    def test_site_sans_relais_inchange(self):
        # Sans relais, le site installé est exactement celui d'avant (seniors.conf, nom du site remplacé).
        attendu = (NGINX / "seniors.conf").read_text(encoding="utf-8").replace("seniors.exemple.fr", "seniors.ville.fr")
        site = bash("site_nginx deploy/nginx/seniors.conf seniors.ville.fr")
        self.assertEqual(site, attendu)
        with tempfile.TemporaryDirectory() as dossier:
            fichier = Path(dossier) / "seniors"
            fichier.write_text(site, encoding="utf-8")
            self.assertEqual(bash('relais_du_site "$1"', str(fichier)), "")
            self.assertEqual(bash('relais_du_site "$1"', str(Path(dossier) / "absent")), "")

    def test_adresses_internes_sans_boucle_ni_docker(self):
        sortie_ip = (
            "1: lo    inet 127.0.0.1/8 scope host lo\\       valid_lft forever preferred_lft forever\n"
            "2: eth0    inet 10.1.2.3/24 brd 10.1.2.255 scope global eth0\\       valid_lft forever\n"
            "3: docker0    inet 172.17.0.1/16 brd 172.17.255.255 scope global docker0\\       valid_lft forever\n"
            "4: br-1a2b3c4d    inet 172.18.0.1/16 scope global br-1a2b3c4d\\       valid_lft forever\n"
            "5: veth12ab@if4    inet 169.254.3.1/16 scope link veth12ab\\       valid_lft forever\n"
            "6: ens19    inet 192.168.10.5/24 scope global ens19\\       valid_lft forever\n"
        )
        self.assertEqual(bash('printf "%s" "$1" | filtrer_adresses_ipv4', sortie_ip), "10.1.2.3\n192.168.10.5\n")

    def _infos(self, relais):
        return bash('adresses_ipv4_internes() { echo 10.1.2.3; }; afficher_infos_relais seniors.ville.fr "$1"', relais)

    def test_informations_pour_le_relais(self):
        infos = self._infos("192.0.2.10")
        self.assertIn("Informations à donner à la personne qui gère le relais (Nginx Proxy Manager)", infos)
        for attendu in (r"Domain Names\)\s+: seniors\.ville\.fr", r"Forward Hostname / IP\)\s+: 10\.1\.2\.3",
                        r"Scheme\)\s+: http\n", r"Forward Port\)\s+: 80\n", "Block Common Exploits", "Force SSL",
                        "Publicly Accessible", "NE PAS cocher : « Cache Assets », « Websockets Support »",
                        "onglet SSL : « HSTS Enabled »"):
            self.assertRegex(infos, attendu)

    def test_informations_sans_relais(self):
        infos = self._infos("")
        self.assertRegex(infos, r"Scheme\)\s+: https\n")
        self.assertRegex(infos, r"Forward Port\)\s+: 443\n")

    def test_relais_garde_dans_le_fichier_des_reponses(self):
        with tempfile.TemporaryDirectory() as dossier:
            fichier = str(Path(dossier) / "reponses.conf")
            sortie = bash('R_SUPPLEMENTAIRES=(); R_NOM_DU_SITE=seniors.ville.fr; R_RELAIS=192.0.2.10; '
                          'ecrire_reponses "$1"; unset R_RELAIS; lire_reponses "$1"; echo "$R_RELAIS"', fichier)
            self.assertEqual(sortie, "192.0.2.10\n")
            self.assertIn("RELAIS=192.0.2.10\n", Path(fichier).read_text(encoding="utf-8"))
