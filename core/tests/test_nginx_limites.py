"""Protections nginx de la version 1.5.2 (audit : SRV-08, et lien de mot de passe hors des journaux) : débit des pages et
connexions simultanées par adresse IP, emplacement /connexion/mot-de-passe/ sans journal, dans les deux modèles
(seniors.conf, seniors-frontal.conf), réglables dans seniors.env et ajoutées par la mise à jour au site nginx déjà
installé (scripts/lib/commun.sh : limites_nginx, mettre_a_jour_site_nginx)."""

import subprocess
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from core.tests.test_relais import BASH, NGINX, RACINE, bash, lignes

MODELES = ("seniors.conf", "seniors-frontal.conf")
AJOUTEES = (
    "limit_req_zone $binary_remote_addr zone=seniors_site:10m rate=10r/s;",
    "limit_conn_zone $binary_remote_addr zone=seniors_simultanees:10m;",
    "limit_conn seniors_simultanees 20;",
    "limit_conn_status 429;",
    "limit_req_status 429;",
    "limit_req zone=seniors_site burst=20 nodelay;",
)


def modele(nom):
    return (NGINX / nom).read_text(encoding="utf-8")


def sans_limites_generales(texte):
    """Le modèle tel qu'il était avant 1.5.2 : sans les lignes (ni leurs commentaires) des limites générales."""
    debut = texte.index("# Limite générale par adresse")
    fin = texte.index("limit_conn_zone", debut)
    texte = texte[:debut] + texte[texte.index("\n\n", fin) + 2:]
    debut = texte.index("    # Connexions simultanées par adresse")
    fin = texte.index("    limit_req_status 429;\n") + len("    limit_req_status 429;\n")
    texte = texte[:debut] + texte[fin:]
    texte = texte.replace("        limit_req zone=seniors_site burst=20 nodelay;\n", "")
    debut = texte.index("    # Lien reçu par e-mail pour choisir son mot de passe")
    return texte[:debut] + texte[texte.index("    location /connexion/ {"):]


def limites(texte, env_fichier="/nulle-part", **reglages):
    """limites_nginx comme dans les scripts d'exploitation (set -Eeuo pipefail), sur TEXTE ; seniors.env :
    ENV_FICHIER."""
    with tempfile.TemporaryDirectory() as dossier:
        fichier = Path(dossier) / "site"
        fichier.write_text(texte, encoding="utf-8")
        env = " ".join(f"{nom}={valeur}" for nom, valeur in reglages.items())
        return bash(f'set -Eeuo pipefail; SENIORS_ENV_FICHIER="$2"; {env} limites_nginx < "$1"', str(fichier),
                    env_fichier)


class LimitesGenerales(SimpleTestCase):
    def test_dans_les_deux_modeles(self):
        for nom in MODELES:
            with self.subTest(modele=nom):
                actives = lignes(modele(nom))
                for attendue in AJOUTEES:
                    self.assertEqual(actives.count(attendue), 1, attendue)
                # Le débit s'applique aux pages de l'application (emplacement « / ») ; les limites plus strictes de
                # /connexion/, /annuler/ et /pointage/ restent les leurs.
                page = modele(nom).split("    location / {\n", 1)[1]
                self.assertTrue(page.startswith("        limit_req zone=seniors_site burst=20 nodelay;"))
                self.assertIn("limit_req zone=seniors_essais burst=30 nodelay;", actives)
                self.assertIn("limit_req zone=seniors_annulation burst=20 nodelay;", actives)

    def test_connexion_seuls_les_envois_comptent(self):
        # Ouvrir la page de connexion ne compte pas dans la limite des essais : toute la mairie sort par une adresse.
        for nom in MODELES:
            with self.subTest(modele=nom):
                self.assertIn('map $request_method $seniors_essai_connexion {\n    POST $binary_remote_addr;\n'
                              '    default "";\n}\n', modele(nom))

    def test_site_d_avant_complete_a_l_identique(self):
        # Mise à jour d'un serveur installé avant 1.5.2 : le site en place reçoit exactement les lignes du modèle.
        for nom in MODELES:
            with self.subTest(modele=nom):
                ancien = sans_limites_generales(modele(nom))
                self.assertNotIn("seniors_site", ancien)
                self.assertNotIn("limit_conn", ancien)
                self.assertEqual(limites(ancien), modele(nom))
                self.assertEqual(limites(modele(nom)), modele(nom))  # déjà à jour : rien ne change

    def test_reglages_de_seniors_env(self):
        site = limites(modele("seniors-frontal.conf"), SENIORS_NGINX_REQUETES=25, SENIORS_NGINX_CONNEXIONS=60)
        actives = lignes(site)
        self.assertIn("limit_req_zone $binary_remote_addr zone=seniors_site:10m rate=25r/s;", actives)
        self.assertIn("limit_req zone=seniors_site burst=50 nodelay;", actives)
        self.assertIn("limit_conn seniors_simultanees 60;", actives)
        # Les autres limites ne bougent pas.
        self.assertIn("limit_req_zone $seniors_essai_connexion zone=seniors_essais:10m rate=30r/m;", actives)
        # Revenir aux valeurs par défaut.
        self.assertEqual(limites(site), modele("seniors-frontal.conf"))

    def test_valeur_fautive_ignoree(self):
        for valeur in ("0", "abc", "-3", "99999999", "10;evil"):
            with self.subTest(valeur=valeur):
                self.assertEqual(limites(modele("seniors.conf"), SENIORS_NGINX_CONNEXIONS=f"'{valeur}'"),
                                 modele("seniors.conf"))

    def test_site_installe_avec_les_limites(self):
        site = bash('SENIORS_NGINX_REQUETES=12 site_nginx deploy/nginx/seniors-frontal.conf seniors.ville.fr "$1"',
                    "192.0.2.10")
        self.assertIn("set_real_ip_from 192.0.2.10;", site)
        self.assertIn("rate=12r/s;", site)
        self.assertIn("limit_conn seniors_simultanees 20;", site)

    def test_valeurs_lues_dans_seniors_env(self):
        with tempfile.TemporaryDirectory() as dossier:
            env = Path(dossier) / "seniors.env"
            env.write_text('SENIORS_ENV=production\nSENIORS_NGINX_REQUETES="30"\nSENIORS_NGINX_CONNEXIONS=45\n',
                           encoding="utf-8")
            actives = lignes(limites(modele("seniors.conf"), env_fichier=str(env)))
        self.assertIn("limit_req_zone $binary_remote_addr zone=seniors_site:10m rate=30r/s;", actives)
        self.assertIn("limit_conn seniors_simultanees 45;", actives)


class LienDeMotDePasseHorsJournal(SimpleTestCase):
    def test_emplacement_sans_journal_et_limite(self):
        for nom in MODELES:
            with self.subTest(modele=nom):
                texte = modele(nom)
                bloc = texte.split("    location ^~ /connexion/mot-de-passe/ {\n", 1)[1].split("\n    }\n", 1)[0]
                self.assertIn("access_log off;", bloc)
                self.assertIn("error_log /var/log/nginx/seniors/seniors-error.log crit;", bloc)
                self.assertIn("limit_req zone=seniors_essais burst=30 nodelay;", bloc)
                # Même transmission à l'application que /connexion/ (copie de son emplacement).
                connexion = texte.split("    location /connexion/ {\n", 1)[1].split("\n    }\n", 1)[0]
                self.assertEqual(bloc.split("\n")[2:], connexion.split("\n"))
                # « mot-de-passe-oublie/ » n'est pas pris par cet emplacement (préfixe avec « / » final).
                self.assertNotIn("location ^~ /connexion/mot-de-passe {", texte)


class SiteModifieALaMain(SimpleTestCase):
    def test_site_incomplet_complete_piece_par_piece(self):
        # Site où une partie seulement des protections est déjà là : les autres sont ajoutées.
        partiel = modele("seniors.conf").replace("        limit_req zone=seniors_site burst=20 nodelay;\n", "")
        self.assertEqual(limites(partiel), modele("seniors.conf"))

    def test_ajout_impossible_rien_ne_change(self):
        ancien = sans_limites_generales(modele("seniors-frontal.conf"))
        for retouche in (lambda t: t.replace("    client_max_body_size 1m;\n", ""),
                         lambda t: t.replace("    location / {\n", "    location / {   # application\n"),
                         lambda t: t.replace("server {", "server{")):
            with self.subTest():
                texte = retouche(ancien)
                with tempfile.TemporaryDirectory() as dossier:
                    fichier = Path(dossier) / "site"
                    fichier.write_text(texte, encoding="utf-8")
                    resultat = subprocess.run(  # noqa: S603
                        [BASH, "-c", ". scripts/lib/commun.sh; limites_nginx < \"$1\"", "bash", str(fichier)],
                        cwd=RACINE, capture_output=True, text=True, timeout=30, check=False)
                self.assertEqual(resultat.returncode, 1)
                self.assertEqual(resultat.stdout, texte)
                self.assertIn("protections non ajoutées", resultat.stderr)
