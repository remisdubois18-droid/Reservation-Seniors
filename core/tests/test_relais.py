"""Publication derrière le relais de la DSI (Nginx Proxy Manager) : adresse réelle des visiteurs vue par l'application,
modèle nginx seniors-frontal.conf, fonctions des scripts d'installation (scripts/lib/commun.sh et reponses.sh).

Chaîne en mode relais : visiteur → relais de la DSI (HTTPS) → nginx de ce serveur (HTTPS sur le port 443, ou HTTP sur
le port 80 ; ne sert que le relais ; retrouve l'adresse du visiteur grâce à set_real_ip_from) → gunicorn sur
127.0.0.1:8000, qui reçoit « X-Forwarded-For: <visiteur> » et le protocole annoncé par le relais.
Essais avec un vrai nginx : core/tests/test_ouverture_securite.py.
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

    def test_adresse_reelle_et_protocole_du_relais_transmis(self):
        actives = lignes(self.relais)
        for joker in ("# @FRONTAUX@", "# @RELAIS_DE_CONFIANCE@", "# @TLS@"):
            self.assertEqual([ligne for ligne in self.relais.splitlines() if ligne.strip() == joker],
                             ["    " + joker])
        for attendue in ("real_ip_header X-Forwarded-For;", "real_ip_recursive on;",
                         "proxy_set_header Host $http_host;", "proxy_set_header X-Forwarded-For $remote_addr;",
                         "proxy_set_header X-Forwarded-Proto $seniors_proto;"):
            self.assertIn(attendue, actives)
        # proxy_params enverrait en plus « X-Forwarded-Proto: http » ($scheme) : Django ne lirait que celui-là.
        self.assertNotIn("proxy_params", "\n".join(actives))
        self.assertNotIn("$scheme", "\n".join(actives))

    def test_srv02_protocole_annonce_par_le_relais_et_non_force(self):
        # Avant : « X-Forwarded-Proto https » forcé ; une visite en HTTP simple passait pour du HTTPS (cookies
        # « Secure » envoyés en clair, pas de renvoi vers HTTPS). Maintenant : celui du relais, « http » par défaut.
        actives = lignes(self.relais)
        self.assertNotIn("proxy_set_header X-Forwarded-Proto https;", actives)
        carte = self.relais[self.relais.index('map "$seniors_depuis_relais:$http_x_forwarded_proto"'):]
        carte = carte[:carte.index("}")]
        self.assertEqual(lignes(carte)[1:], ["default http;", '"1:https" https;'])

    def test_srv02_ne_sert_que_le_relais_et_ce_serveur(self):
        # Avant : toute machine du réseau était servie sur le port 80. « allow / deny » ne conviendrait pas (après
        # set_real_ip_from, ils voient l'adresse du visiteur) : l'adresse d'origine de la connexion est comparée.
        actives = lignes(self.relais)
        self.assertIn("geo $realip_remote_addr $seniors_depuis_relais {", actives)
        geo = self.relais[self.relais.index("geo $realip_remote_addr"):]
        self.assertEqual(lignes(geo[:geo.index("}")])[1:], ["default 0;", "127.0.0.1 1;", "::1 1;"])
        serveur = self.relais[self.relais.index("\nserver {"):]
        avant_emplacements = serveur[:serveur.index("    location ")]
        self.assertIn("    if ($seniors_depuis_relais = 0) {\n        return 403;\n    }", avant_emplacements)
        self.assertFalse([ligne for ligne in actives if ligne.split()[0] in ("allow", "deny")])

    def test_en_tetes_herites_par_tous_les_emplacements(self):
        # Un emplacement qui redéfinirait un proxy_set_header perdrait tous ceux du bloc server.
        avant, _, emplacements = self.relais.partition("    location ")
        self.assertIn("proxy_set_header X-Forwarded-Proto $seniors_proto;", avant)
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
        for exigence in ("Host", "X-Forwarded-For", "HTTP vers HTTPS", "Force SSL", "en HTTPS (recommandé)",
                         "réseau dédié, isolé des postes", "ne répond qu'au relais", "/connexion/mot-de-passe/"):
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

    def _lire_site(self, site, fonction):
        with tempfile.TemporaryDirectory() as dossier:
            fichier = Path(dossier) / "seniors"
            fichier.write_text(site, encoding="utf-8")
            return bash(fonction if '"$1"' in fonction else f'{fonction} "$1"', str(fichier))

    def test_site_installe_derriere_le_relais_en_http(self):
        site = bash('site_nginx deploy/nginx/seniors-frontal.conf seniors.ville.fr "$1" http', "192.0.2.10,2001:db8::1")
        self.assertIn("    set_real_ip_from 192.0.2.10;\n    set_real_ip_from 2001:db8::1;\n    real_ip_header", site)
        self.assertIn("    ::1 1;\n    192.0.2.10 1;\n    2001:db8::1 1;\n}", site)
        self.assertIn("server_name seniors.ville.fr;", site)
        self.assertNotIn("exemple.fr", site)
        for joker in ("@FRONTAUX@", "@RELAIS_DE_CONFIANCE@", "@TLS@"):
            self.assertNotIn(f"# {joker}\n", site)
        actives = lignes(site)
        self.assertIn("listen 80;", actives)
        self.assertFalse([ligne for ligne in actives if "443" in ligne or ligne.startswith("ssl_")])
        self.assertEqual(self._lire_site(site, "relais_du_site"), "192.0.2.10,2001:db8::1\n")
        self.assertEqual(self._lire_site(site, "liaison_du_site"), "http\n")
        self.assertEqual(self._lire_site(site, 'site_filtre_le_relais "$1" && echo oui'), "oui\n")
        # Sans liaison indiquée : HTTP, comme avant.
        self.assertEqual(bash('site_nginx deploy/nginx/seniors-frontal.conf seniors.ville.fr "$1"', "192.0.2.10"),
                         bash('site_nginx deploy/nginx/seniors-frontal.conf seniors.ville.fr "$1" http', "192.0.2.10"))

    def test_srv03_site_installe_derriere_le_relais_en_https(self):
        # Liaison chiffrée avec le relais : écoute en 443 avec les réglages TLS de seniors.conf, plus rien en 80.
        site = bash('site_nginx deploy/nginx/seniors-frontal.conf seniors.ville.fr "$1" https', "192.0.2.10")
        actives = lignes(site)
        self.assertIn("listen 443 ssl;", actives)
        self.assertIn("listen [::]:443 ssl;", actives)
        self.assertIn("http2 on;", actives)
        self.assertFalse([ligne for ligne in actives if ligne.startswith("listen") and "80" in ligne])
        tls_https = [ligne for ligne in lignes((NGINX / "seniors.conf").read_text(encoding="utf-8"))
                     if ligne.startswith("ssl_")]
        self.assertEqual([ligne for ligne in actives if ligne.startswith("ssl_")], tls_https)
        self.assertIn("if ($seniors_depuis_relais = 0) {", actives)
        self.assertEqual(self._lire_site(site, "relais_du_site"), "192.0.2.10\n")
        self.assertEqual(self._lire_site(site, "liaison_du_site"), "https\n")

    def test_site_d_une_version_precedente_reconnu(self):
        # Site relais écrit avant ce changement (servait toute machine) : à récrire par regler-ouverture.sh.
        ancien = "server {\n    listen 80;\n    set_real_ip_from 192.0.2.10;\n}\n"
        self.assertEqual(self._lire_site(ancien, 'site_filtre_le_relais "$1" || echo non'), "non\n")
        self.assertEqual(self._lire_site(ancien, "relais_du_site"), "192.0.2.10\n")
        self.assertEqual(self._lire_site(ancien, "liaison_du_site"), "http\n")
        self.assertEqual(self._lire_site(ancien, 'site_a_jour "$1" || echo non'), "non\n")

    def test_sites_de_cette_version_a_jour(self):
        for script in ('site_nginx deploy/nginx/seniors-frontal.conf seniors.ville.fr 192.0.2.10 https',
                       'site_nginx deploy/nginx/seniors-frontal.conf seniors.ville.fr 192.0.2.10 http',
                       'site_nginx deploy/nginx/seniors.conf seniors.ville.fr'):
            with self.subTest(script=script):
                self.assertEqual(self._lire_site(bash(script), 'site_a_jour "$1" && echo oui'), "oui\n")
        # Sans relais, un site d'avant (port 80 et refus sans « if=$seniors_journal ») est aussi à récrire.
        ancien = (bash("site_nginx deploy/nginx/seniors.conf seniors.ville.fr")
                  .replace(" if=$seniors_journal;", ";"))
        self.assertEqual(self._lire_site(ancien, 'site_a_jour "$1" || echo non'), "non\n")

    def test_site_d_une_version_precedente_signale_sans_clavier(self):
        # Fin de mise à jour : sans clavier, rien n'est récrit, la commande à lancer est donnée ; à jour, rien n'est dit.
        a_jour = bash("site_nginx deploy/nginx/seniors-frontal.conf seniors.ville.fr 192.0.2.10 http")
        script = 'SENIORS_SITE_NGINX="$1"; proposer_ouverture 2>&1 </dev/null || echo reste'
        self.assertEqual(self._lire_site(a_jour, script), "")
        ancien = a_jour.replace("limit_req_zone $seniors_essai_connexion", "limit_req_zone $binary_remote_addr")
        dit = self._lire_site(ancien, script)
        self.assertIn("RESTE À FAIRE", dit)
        self.assertIn("/opt/seniors/current/deploy/regler-ouverture.sh", dit)
        self.assertTrue(dit.endswith("reste\n"))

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

    def _infos(self, relais, liaison=""):
        return bash('adresses_ipv4_internes() { echo 10.1.2.3; }; afficher_infos_relais seniors.ville.fr "$1" "$2"',
                    relais, liaison)

    def test_informations_pour_le_relais(self):
        infos = self._infos("192.0.2.10")
        self.assertIn("Informations à donner à la personne qui gère le relais (Nginx Proxy Manager)", infos)
        for attendu in (r"Domain Names\)\s+: seniors\.ville\.fr", r"Forward Hostname / IP\)\s+: 10\.1\.2\.3",
                        r"Scheme\)\s+: https\n", r"Forward Port\)\s+: 443\n", "Block Common Exploits", "Force SSL",
                        "Publicly Accessible", "NE PAS cocher : « Cache Assets », « Websockets Support »",
                        "onglet SSL : « HSTS Enabled »", "Liaison chiffrée", "port 443 de ce serveur doit être joignable"
                        " SEULEMENT depuis le relais"):
            self.assertRegex(infos, attendu)
        # PUB-01 : les lignes à coller dans le relais pour que son journal ne garde pas les liens personnels.
        self.assertIn("Onglet « Advanced »", infos)
        self.assertIn("location ~ ^/(annuler|pointage|connexion/mot-de-passe)/ {", infos)
        self.assertIn("access_log off;", infos)

    def test_informations_pour_le_relais_en_http(self):
        infos = self._infos("192.0.2.10", "http")
        self.assertRegex(infos, r"Scheme\)\s+: http\n")
        self.assertRegex(infos, r"Forward Port\)\s+: 80\n")
        self.assertIn("Liaison EN CLAIR", infos)
        self.assertIn("réseau dédié, isolé des\n  postes", infos)

    def test_informations_sans_relais(self):
        infos = self._infos("")
        self.assertRegex(infos, r"Scheme\)\s+: https\n")
        self.assertRegex(infos, r"Forward Port\)\s+: 443\n")
        self.assertNotIn("Advanced", infos)

    def test_relais_garde_dans_le_fichier_des_reponses(self):
        with tempfile.TemporaryDirectory() as dossier:
            fichier = str(Path(dossier) / "reponses.conf")
            sortie = bash('R_SUPPLEMENTAIRES=(); R_NOM_DU_SITE=seniors.ville.fr; R_RELAIS=192.0.2.10; '
                          'R_RELAIS_LIAISON=https; ecrire_reponses "$1"; unset R_RELAIS R_RELAIS_LIAISON; '
                          'lire_reponses "$1"; echo "$R_RELAIS $R_RELAIS_LIAISON"', fichier)
            self.assertEqual(sortie, "192.0.2.10 https\n")
            self.assertIn("RELAIS=192.0.2.10\nRELAIS_LIAISON=https\n", Path(fichier).read_text(encoding="utf-8"))
