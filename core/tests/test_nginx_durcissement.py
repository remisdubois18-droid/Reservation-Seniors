"""Chantier 16 (SRV-05) : réglages de nginx. Version cachée partout, visites sans le nom du site refusées (serveur
par défaut « noms inconnus »), délais de réception courts, en-tête X-Forwarded-Proto plus en double, HSTS sur les
réponses que nginx sert seul. Dans les modèles, et ajoutés par la mise à jour au site déjà installé
(scripts/lib/commun.sh : durcir_site_nginx, installer_noms_inconnus)."""

import subprocess

from django.test import SimpleTestCase

from core.tests.test_relais import BASH, NGINX, RACINE, lignes

DIRECT, FRONTAL = "seniors.conf", "seniors-frontal.conf"
DELAIS = ("client_header_timeout 15s;", "client_body_timeout 15s;")
HSTS = "add_header Strict-Transport-Security $seniors_hsts always;"


def modele(nom):
    return (NGINX / nom).read_text(encoding="utf-8")


def filtrer(texte, fonction="limites_nginx | durcir_site_nginx", **env):
    """Passe TEXTE dans les fonctions de scripts/lib/commun.sh (comme la mise à jour d'un site en place)."""
    resultat = subprocess.run(  # noqa: S603
        [BASH, "-c", f"SENIORS_ENV_FICHIER=/nulle-part; . scripts/lib/commun.sh; {fonction}"],
        cwd=RACINE, input=texte, capture_output=True, text=True, timeout=30, check=True,
        env={"PATH": "/usr/bin:/bin", **env},
    )
    return resultat.stdout


def avant_srv05(texte):
    """Le modèle tel qu'il était avant cette version (1.13.0) : sans les protections de SRV-05."""
    debut = texte.index("    # Délais courts pour recevoir la demande")
    texte = texte[:debut] + texte[texte.index("    client_body_timeout 15s;\n") + len("    client_body_timeout 15s;\n"):]
    texte = texte.replace("    server_tokens off;\n    location /.well-known", "    location /.well-known")
    texte = texte.replace("        include /etc/nginx/proxy_params;\n",
                          "        include /etc/nginx/proxy_params;\n        proxy_set_header X-Forwarded-Proto $scheme;\n")
    if "seniors_hsts" in texte:
        debut = texte.index("\n# En-tête HSTS des réponses que nginx sert seul") + 1
        texte = texte[:debut - 1] + texte[texte.index("}\n", debut) + 2:]
        texte = texte.replace(f"        {HSTS}\n", "").replace(f"    {HSTS}\n", "")
        texte = texte.replace(
            "    # L'en-tête HSTS et la politique de sécurité du contenu sont posés par l'application ; nginx ajoute le "
            "premier\n    # seulement à ses propres réponses (voir « map » plus haut).\n",
            "    # L'en-tête HSTS et la politique de sécurité du contenu sont posés par l'application.\n")
    return texte


class Modeles(SimpleTestCase):
    def test_version_cachee_dans_chaque_bloc(self):
        for nom in (DIRECT, FRONTAL):
            with self.subTest(modele=nom):
                texte = modele(nom)
                self.assertEqual(texte.count("server_tokens off;"), texte.count("\nserver {"))

    def test_delais_de_reception_courts(self):
        for nom in (DIRECT, FRONTAL):
            for delai in DELAIS:
                with self.subTest(modele=nom, delai=delai):
                    self.assertEqual(lignes(modele(nom)).count(delai), 1)

    def test_x_forwarded_proto_une_seule_fois(self):
        # /etc/nginx/proxy_params l'envoie déjà (X-Forwarded-Proto $scheme) ; derrière le relais, une seule ligne fixe.
        self.assertNotIn("X-Forwarded-Proto", "\n".join(lignes(modele(DIRECT))))
        self.assertIn("include /etc/nginx/proxy_params;", modele(DIRECT))
        self.assertEqual("\n".join(lignes(modele(FRONTAL))).count("X-Forwarded-Proto"), 1)
        self.assertNotIn("include /etc/nginx/proxy_params;", "\n".join(lignes(modele(FRONTAL))))

    def test_hsts_sur_les_reponses_de_nginx_jamais_en_double(self):
        actives = lignes(modele(DIRECT))
        self.assertIn("map $upstream_http_strict_transport_security $seniors_hsts {", actives)
        self.assertIn('"" "max-age=31536000";', actives)
        self.assertIn('default "";', actives)
        # Bloc 443 (pages, refus, erreurs) et fichiers statiques (qui ont leurs propres add_header).
        self.assertEqual(actives.count(HSTS), 2)
        statiques = modele(DIRECT).split("    location /static/ {\n", 1)[1].split("    }\n", 1)[0]
        self.assertIn(HSTS, statiques)
        # Derrière le relais : HTTP seulement, HSTS posé par l'application (et transmis par le relais).
        self.assertNotIn("seniors_hsts", modele(FRONTAL))


class RelaisEnHttps(SimpleTestCase):
    def test_pas_de_hsts_de_nginx_derriere_le_relais_meme_en_https(self):
        # Relais joint en HTTPS (« listen 443 ») : HSTS reste l'affaire de l'application et du relais.
        site = subprocess.run(  # noqa: S603
            [BASH, "-c", "SENIORS_ENV_FICHIER=/nulle-part; . scripts/lib/commun.sh; "
             "site_nginx deploy/nginx/seniors-frontal.conf seniors.exemple.fr 192.0.2.7 https"],
            cwd=RACINE, capture_output=True, text=True, timeout=30, check=True, env={"PATH": "/usr/bin:/bin"},
        ).stdout
        self.assertIn("listen 443 ssl;", site)
        self.assertNotIn("seniors_hsts", site)
        self.assertIn("client_header_timeout 15s;", site)
        self.assertEqual(filtrer(site, "durcir_site_nginx"), site)


class MiseAJourDuSiteEnPlace(SimpleTestCase):
    def test_site_d_avant_complete_a_l_identique(self):
        for nom in (DIRECT, FRONTAL):
            with self.subTest(modele=nom):
                ancien = avant_srv05(modele(nom))
                self.assertNotIn("client_header_timeout", ancien)
                self.assertEqual(filtrer(ancien), modele(nom))
                self.assertEqual(filtrer(modele(nom)), modele(nom))  # déjà à jour : rien ne change
        self.assertIn("X-Forwarded-Proto $scheme", avant_srv05(modele(DIRECT)))
        self.assertNotIn("server_tokens off;\n    location /.well-known", avant_srv05(modele(DIRECT)))

    def test_duree_hsts_de_seniors_env(self):
        sortie = filtrer(modele(DIRECT), "durcir_site_nginx", SENIORS_HSTS_SECONDS="600")
        self.assertIn('    "" "max-age=600";\n', sortie)
        # 0 : pas d'en-tête HSTS (comme l'application) ; on peut le remettre ensuite.
        sans = filtrer(modele(DIRECT), "durcir_site_nginx", SENIORS_HSTS_SECONDS="0")
        self.assertIn('    "" "";\n', sans)
        self.assertIn('    "" "max-age=31536000";\n', filtrer(sans, "durcir_site_nginx"))

    def test_appele_a_l_installation_et_a_la_mise_a_jour(self):
        commun = (RACINE / "scripts" / "lib" / "commun.sh").read_text(encoding="utf-8")
        self.assertIn("| limites_nginx | durcir_site_nginx", commun)
        self.assertIn('durcir_site_nginx < "$provisoire.limites" | journaux_du_site_a_part > "$provisoire"', commun)
        for script in ("deploy/install.sh", "deploy/upgrade.sh"):
            with self.subTest(script=script):
                texte = (RACINE / script).read_text(encoding="utf-8")
                self.assertIn('installer_noms_inconnus "$SOURCE/deploy/nginx/seniors-noms-inconnus.conf"', texte)
        self.assertIn("seniors-noms-inconnus", (RACINE / "deploy" / "desinstaller.sh").read_text(encoding="utf-8"))
        self.assertIn("nom-inconnu.invalid",
                      (RACINE / "scripts" / "verifier-installation.sh").read_text(encoding="utf-8"))


class NomsInconnus(SimpleTestCase):
    MODELE = NGINX / "seniors-noms-inconnus.conf"

    def test_refus_sans_reponse_ni_certificat(self):
        actives = lignes(self.MODELE.read_text(encoding="utf-8"))
        for attendu in ("listen 80 default_server;", "listen 443 ssl default_server;  # @HTTPS@",
                        "ssl_reject_handshake on;  # @HTTPS@", "server_name _;", "server_tokens off;", "return 444;"):
            with self.subTest(attendu=attendu):
                self.assertIn(attendu, actives)

    def test_derriere_le_relais_rien_sur_le_port_443(self):
        # Même transformation que installer_noms_inconnus : lignes « @HTTPS@ » retirées derrière le relais, gardées
        # (sans la marque) sinon.
        commun = (RACINE / "scripts" / "lib" / "commun.sh").read_text(encoding="utf-8")
        self.assertIn("grep -v '# @HTTPS@' \"$modele\"", commun)
        self.assertIn("sed 's/  # @HTTPS@$//' \"$modele\"", commun)
        texte = self.MODELE.read_text(encoding="utf-8")
        relais = [ligne for ligne in texte.splitlines() if "# @HTTPS@" not in ligne]
        self.assertFalse([ligne for ligne in relais if "443" in ligne and not ligne.lstrip().startswith("#")])

    def test_jamais_deux_serveurs_par_defaut(self):
        # Un autre site du serveur (Rendevo…) déjà serveur par défaut : celui d'Activités Seniors n'est pas installé.
        commun = (RACINE / "scripts" / "lib" / "commun.sh").read_text(encoding="utf-8")
        fonction = commun[commun.index("installer_noms_inconnus() {"):]
        self.assertLess(fonction.index("autre_serveur_par_defaut"), fonction.index("install -m 644"))
