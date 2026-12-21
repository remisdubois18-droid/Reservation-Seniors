"""Questions « Annuaire de la collectivité » de deploy/install.sh : contrôles des réponses, filtre du groupe, réglages
écrits dans seniors.env et relus (scripts/lib/commun.sh et reponses.sh)."""

import subprocess
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from accounts import directory
from core.tests.test_relais import BASH, RACINE, bash

GROUPE = "CN=GG_Seniors,OU=Groupes,DC=montlucon,DC=local"


def vrai(fonction, valeur):
    return bash(f'if {fonction} "$1"; then echo oui; else echo non; fi', valeur) == "oui\n"


class ReponsesControlees(SimpleTestCase):
    def test_serveur(self):
        cas = {
            "dc01.montlucon.local": "dc01.montlucon.local \n",
            "DC01.Montlucon.Local:636": "dc01.montlucon.local 636\n",
            "ldaps://dc02.montlucon.local:3269/": "dc02.montlucon.local 3269\n",
        }
        for saisie, attendu in cas.items():
            with self.subTest(saisie):
                self.assertEqual(bash('decouper_serveur_annuaire "$1"', saisie), attendu)
        # ldap:// est lu comme les autres formes : le chiffrement se décide à part (schema_annuaire, SENIORS_LDAP_TLS).
        self.assertEqual(bash('decouper_serveur_annuaire "$1"', "ldap://DC01.montlucon.local:389"),
                         "dc01.montlucon.local 389\n")
        for refuse in ("ldap://", "dc01:0", "dc01:70000", "dc_01.local", "dc01..local"):
            with self.subTest(refuse):
                self.assertFalse(vrai("serveur_annuaire_ou_vide", refuse))
        self.assertTrue(vrai("serveur_annuaire_ou_vide", ""))
        self.assertTrue(vrai("est_adresse_ipv4", "10.0.0.5"))
        self.assertFalse(vrai("est_adresse_ipv4", "dc01.montlucon.local"))

    def test_noms_complets_et_compte_de_service(self):
        for valide in (GROUPE, "OU=Comptes de service,DC=montlucon,DC=local", r"CN=Dupont\, Jean,OU=A,DC=x"):
            with self.subTest(valide):
                self.assertTrue(vrai("nom_complet_valide", valide))
        for invalide in ("GG_Seniors", "CN=a,,DC=x", "CN=a,", "", "CN=,DC=x"):
            with self.subTest(invalide):
                self.assertFalse(vrai("nom_complet_valide", invalide))
        self.assertTrue(vrai("nom_complet_ou_vide", ""))
        for valide in ("svc-seniors@montlucon.local", r"MONTLUCON\svc-seniors", "CN=svc,OU=S,DC=montlucon,DC=local"):
            with self.subTest(valide):
                self.assertTrue(vrai("compte_service_valide", valide))
        for invalide in ("svc-seniors", "svc@montlucon", ""):
            with self.subTest(invalide):
                self.assertFalse(vrai("compte_service_valide", invalide))

    def test_endroit_propose(self):
        cas = [
            ("CN=svc,OU=S,DC=montlucon,DC=local", "dc01.autre.fr", "DC=montlucon,DC=local\n"),
            ("svc@messagerie.fr", "dc01.montlucon.local", "DC=montlucon,DC=local\n"),
            ("svc@montlucon.local", "10.0.0.5", "DC=montlucon,DC=local\n"),
            (r"MONTLUCON\svc", "dc01", ""),
        ]
        for compte, serveur, attendu in cas:
            with self.subTest(compte):
                self.assertEqual(bash('base_proposee_annuaire "$1" "$2"', compte, serveur), attendu)

    def test_adresses_des_serveurs(self):
        self.assertEqual(bash('uri_annuaire "$1" "$2"', "dc01.montlucon.local", ""),
                         "ldaps://dc01.montlucon.local:636\n")
        self.assertEqual(bash('uri_annuaire "$1" "$2" "$3"', "dc01.montlucon.local", "636", "dc02.montlucon.local"),
                         "ldaps://dc01.montlucon.local:636 ldaps://dc02.montlucon.local:636\n")
        self.assertEqual(bash('uri_annuaire "$1" "$2" "$3"', "dc01.x.local", "636", "dc02.x.local:3269"),
                         "ldaps://dc01.x.local:636 ldaps://dc02.x.local:3269\n")


class FiltreDuGroupe(SimpleTestCase):
    GROUPES = ["", GROUPE, r"CN=Seniors (agents)\, *x,OU=G,DC=ex,DC=fr", "CN=Aînés,OU=G,DC=ex,DC=fr"]

    def test_filtre_ecrit(self):
        self.assertEqual(
            bash('filtre_annuaire "$1"', GROUPE),
            f"(&(objectClass=user)(objectCategory=person)(memberOf:1.2.840.113556.1.4.1941:={GROUPE})"
            "(!(userAccountControl:1.2.840.113556.1.4.803:=2)))\n",
        )
        self.assertEqual(
            bash('filtre_annuaire ""'),
            "(&(objectClass=user)(objectCategory=person)(!(userAccountControl:1.2.840.113556.1.4.803:=2)))\n",
        )

    def test_aller_retour_et_lecture_par_l_application(self):
        for groupe in self.GROUPES:
            with self.subTest(groupe):
                filtre = bash('filtre_annuaire "$1"', groupe).rstrip("\n")
                self.assertEqual(bash('groupe_du_filtre "$1"', filtre).rstrip("\n"), groupe)
                # L'application (contrôle pas à pas) retrouve le même groupe dans ce filtre.
                self.assertEqual(directory.groupe_du_filtre(filtre), groupe)

    def test_filtre_ecrit_a_la_main_garde(self):
        self.assertFalse(vrai("groupe_du_filtre", f"(&(objectClass=user)(memberOf={GROUPE}))"))
        self.assertTrue(vrai("groupe_du_filtre", ""))


class ReglagesEtReponses(SimpleTestCase):
    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.dossier = Path(dossier.name)

    def test_reglages_relus_comme_reponses(self):
        env = self.dossier / "seniors.env"
        env.write_text("SENIORS_LDAP_URI=\nSENIORS_LDAP_BIND_PASSWORD=\n", encoding="utf-8")
        groupe = r"CN=Seniors (agents)\, Ville,OU=G,DC=montlucon,DC=local"
        sortie = bash(
            'f="$1"; regler "$f" SENIORS_LDAP_URI "$(uri_annuaire dc01.montlucon.local 636 dc02.montlucon.local)"; '
            'regler "$f" SENIORS_LDAP_BIND_DN "CN=svc,OU=S,DC=montlucon,DC=local"; '
            'regler "$f" SENIORS_LDAP_BIND_PASSWORD "secret\\"\\$x"; '
            'regler "$f" SENIORS_LDAP_BASE_DN "DC=montlucon,DC=local"; '
            'regler "$f" SENIORS_LDAP_USER_FILTER "$(filtre_annuaire "$2")"; '
            'regler "$f" SENIORS_LDAP_LOGIN_ATTRIBUTE userPrincipalName; '
            'regler "$f" SENIORS_LDAP_CA_FILE /etc/seniors/annuaire-ca.pem; '
            'R_LDAP_TEST=agent@montlucon.fr; reponses_annuaire "$f"; '
            'printf "%s|" "$R_LDAP_SERVEUR" "$R_LDAP_SECOURS" "$R_LDAP_PORT" "$R_LDAP_COMPTE" "$R_LDAP_BASE" '
            '"$R_LDAP_GROUPE" "$R_LDAP_FILTRE" "$R_LDAP_ATTRIBUT" "$R_LDAP_CERTIFICAT" "$R_LDAP_TEST"',
            str(env), groupe,
        )
        self.assertEqual(sortie.split("|")[:-1], [
            "dc01.montlucon.local", "dc02.montlucon.local", "636", "CN=svc,OU=S,DC=montlucon,DC=local",
            "DC=montlucon,DC=local", groupe, "", "userPrincipalName", "/etc/seniors/annuaire-ca.pem",
            "agent@montlucon.fr",
        ])
        # Le filtre écrit pour systemd (barres obliques inverses doublées entre guillemets) est relu à l'identique.
        self.assertIn('SENIORS_LDAP_USER_FILTER="(&', env.read_text(encoding="utf-8"))

    def test_aucun_mot_de_passe_dans_le_fichier_des_reponses(self):
        env = self.dossier / "seniors.env"
        env.write_text(
            "SENIORS_ALLOWED_HOSTS=seniors.ville.fr\nSENIORS_LDAP_URI=ldaps://dc01.ville.local:636\n"
            "SENIORS_LDAP_BIND_DN=svc@ville.local\nSENIORS_LDAP_BIND_PASSWORD=Tres-Secret-1\n"
            f"SENIORS_LDAP_BASE_DN=DC=ville,DC=local\nSENIORS_LDAP_USER_FILTER=(&(objectClass=user)(memberOf={GROUPE}))\n"
            "SENIORS_LDAP_LOGIN_ATTRIBUTE=mail\n",
            encoding="utf-8",
        )
        reponses = self.dossier / "reponses.conf"
        bash('lire_reponses "$2"; reponses_depuis_config "$1" /dev/null; ecrire_reponses "$2"', str(env), str(reponses))
        texte = reponses.read_text(encoding="utf-8")
        self.assertNotIn("Tres-Secret-1", texte)
        self.assertNotIn("SENIORS_LDAP", texte)
        for attendu in ("LDAP_SERVEUR=dc01.ville.local\n", "LDAP_PORT=636\n", "LDAP_COMPTE=svc@ville.local\n",
                        "LDAP_GROUPE=\n", f"LDAP_FILTRE=(&(objectClass=user)(memberOf={GROUPE}))\n"):
            self.assertIn(attendu, texte)

    def test_ancien_fichier_des_reponses_converti(self):
        reponses = self.dossier / "reponses.conf"
        reponses.write_text(
            "NOM_DU_SITE=seniors.ville.fr\n# Réglages supplémentaires recopiés dans /etc/seniors/seniors.env :\n"
            "SENIORS_LDAP_URI=ldaps://dc01.ville.local\nSENIORS_LDAP_BASE_DN=OU=Agents,DC=ville,DC=local\n"
            "SENIORS_RECETTE=1\n",
            encoding="utf-8",
        )
        sortie = bash('lire_reponses "$1"; echo "$R_LDAP_SERVEUR|$R_LDAP_BASE|${R_SUPPLEMENTAIRES[*]}"; '
                      'ecrire_reponses "$1"', str(reponses))
        self.assertEqual(sortie, "dc01.ville.local|OU=Agents,DC=ville,DC=local|SENIORS_RECETTE=1\n")
        texte = reponses.read_text(encoding="utf-8")
        self.assertIn("LDAP_SERVEUR=dc01.ville.local\n", texte)
        self.assertNotIn("SENIORS_LDAP", texte)

    def test_personne_jamais_gardee_ni_pre_remplie(self):
        # Premier administrateur et adresse de l'essai : jamais proposés à l'écran, jamais écrits dans le fichier
        # gardé ; avec --oui (OUI=1), le fichier modèle rempli par la DSI fait foi.
        reponses = self.dossier / "reponses.conf"
        reponses.write_text("NOM_DU_SITE=seniors.ville.fr\nADMIN_EMAIL=camille.durand@ville.fr\n"
                            "ADMIN_NOM=Camille Durand\nLDAP_TEST=camille.durand@ville.fr\n", encoding="utf-8")
        lus = 'lire_reponses "$1"; echo "$R_NOM_DU_SITE|$R_ADMIN_EMAIL|$R_ADMIN_NOM|$R_LDAP_TEST"'
        self.assertEqual(bash(lus, str(reponses)), "seniors.ville.fr|||\n")
        self.assertEqual(bash("OUI=1; " + lus, str(reponses)),
                         "seniors.ville.fr|camille.durand@ville.fr|Camille Durand|camille.durand@ville.fr\n")
        bash('OUI=1; lire_reponses "$1"; ecrire_reponses "$1"', str(reponses))
        texte = reponses.read_text(encoding="utf-8")
        self.assertNotIn("camille", texte.lower())
        for attendu in ("NOM_DU_SITE=seniors.ville.fr\n", "ADMIN_EMAIL=\n", "ADMIN_NOM=\n", "LDAP_TEST=\n"):
            self.assertIn(attendu, texte)


class SansChiffrementEtHosts(SimpleTestCase):
    """Liaison en clair (SENIORS_LDAP_TLS=non) et serveurs inscrits dans /etc/hosts, comme Rendevo 0.7.0-rc9/rc10."""

    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.dossier = Path(dossier.name)
        self.hosts = self.dossier / "hosts"
        self.hosts.write_text("127.0.0.1\tlocalhost\n10.9.9.9  dc09.ville.local  # Rendevo : contrôleur de l'annuaire\n",
                              encoding="utf-8")

    def h(self, script, *arguments):
        return bash(f'SENIORS_HOSTS="{self.hosts}"; ' + script, *arguments)

    def test_schema_et_adresses(self):
        self.assertEqual(bash('schema_annuaire "$1"', "LDAP://dc01.x.local"), "ldap\n")
        self.assertEqual(bash('schema_annuaire "$1"', "ldaps://dc01.x.local"), "ldaps\n")
        self.assertEqual(bash('schema_annuaire "$1"', "dc01.x.local"), "ldaps\n")
        self.assertEqual(bash('uri_annuaire dc01.x.local "" "" oui'), "ldap://dc01.x.local:389\n")
        self.assertEqual(bash('uri_annuaire dc01.x.local 389 dc02.x.local oui'),
                         "ldap://dc01.x.local:389 ldap://dc02.x.local:389\n")
        self.assertEqual(bash('uri_annuaire dc01.x.local "" dc02.x.local ""'),
                         "ldaps://dc01.x.local:636 ldaps://dc02.x.local:636\n")

    def test_ipv4(self):
        for valide in ("10.0.0.5", "192.168.1.254", ""):
            with self.subTest(valide):
                self.assertTrue(vrai("ipv4_ou_vide", valide))
        for invalide in ("10.0.0.256", "127.0.0.1", "0.0.0.0", "dc01", "10.0.0", "::1"):  # noqa: S104
            with self.subTest(invalide):
                self.assertFalse(vrai("ipv4_ou_vide", invalide))

    def test_inscrire_remplacer_retirer(self):
        self.h('inscrire_dans_hosts 10.0.0.5 DC01.ville.local')
        self.assertEqual(self.h('adresse_dans_hosts dc01.ville.local'), "10.0.0.5\n")
        self.h('inscrire_dans_hosts 10.0.0.6 dc01.ville.local')
        texte = self.hosts.read_text(encoding="utf-8")
        self.assertEqual(texte.count("dc01.ville.local"), 1)
        self.assertIn("10.0.0.6  dc01.ville.local  # Activités Seniors : serveur de l'annuaire", texte)
        self.h('retirer_de_hosts dc01.ville.local')
        texte = self.hosts.read_text(encoding="utf-8")
        self.assertNotIn("dc01.ville.local", texte)
        self.assertIn("127.0.0.1\tlocalhost", texte)

    def test_ligne_d_un_autre_jamais_touchee(self):
        # Ligne de Rendevo (même serveur) : laissée telle quelle, même avec une autre adresse.
        self.h('inscrire_dans_hosts 10.9.9.9 dc09.ville.local')
        self.h('inscrire_dans_hosts 10.1.1.1 dc09.ville.local')
        self.h('retirer_de_hosts dc09.ville.local')
        texte = self.hosts.read_text(encoding="utf-8")
        self.assertIn("10.9.9.9  dc09.ville.local  # Rendevo", texte)
        self.assertNotIn("10.1.1.1", texte)

    def test_desinstallation_retire_seulement_nos_lignes(self):
        self.h('inscrire_dans_hosts 10.0.0.5 dc01.ville.local; inscrire_dans_hosts 10.0.0.6 dc02.ville.local')
        self.h('retirer_marques_de_hosts')
        texte = self.hosts.read_text(encoding="utf-8")
        self.assertNotIn("Activités Seniors", texte)
        self.assertIn("127.0.0.1\tlocalhost", texte)
        self.assertIn("10.9.9.9  dc09.ville.local  # Rendevo", texte)

    def test_hosts_jamais_vide_par_une_lecture_ratee(self):
        """Garde-fou : un contenu qui a perdu plusieurs lignes ne remplace pas /etc/hosts."""
        provisoire = self.dossier / "provisoire"
        provisoire.write_text("", encoding="utf-8")
        avant = self.hosts.read_text(encoding="utf-8")
        self.assertEqual(self.h('_remplacer_hosts "$1" 2>/dev/null && echo oui || echo non', str(provisoire)), "non\n")
        self.assertEqual(self.hosts.read_text(encoding="utf-8"), avant)

    def test_reglages_en_clair_relus(self):
        env = self.dossier / "seniors.env"
        env.write_text("SENIORS_LDAP_URI=ldap://dc09.ville.local:389\nSENIORS_LDAP_TLS=non\n"
                       "SENIORS_LDAP_EN_CLAIR_JUSQUAU=2027-01-31\n"
                       "SENIORS_LDAP_CA_FILE=/etc/seniors/annuaire-ca.pem\n", encoding="utf-8")
        sortie = self.h('reponses_annuaire "$1"; printf "%s|" "$R_LDAP_SERVEUR" "$R_LDAP_PORT" '
                        '"$R_LDAP_SANS_CHIFFREMENT" "$R_LDAP_IP" "$R_LDAP_CERTIFICAT" "$R_LDAP_EN_CLAIR_JUSQUAU" '
                        '"$R_LDAP_STARTTLS"', str(env))
        self.assertEqual(sortie.split("|")[:-1], ["dc09.ville.local", "389", "oui", "10.9.9.9", "", "2027-01-31", ""])

    def test_aut07_starttls_relu(self):
        env = self.dossier / "seniors.env"
        env.write_text("SENIORS_LDAP_URI=ldap://dc09.ville.local:389 ldap://dc10.ville.local:389\n"
                       "SENIORS_LDAP_TLS=starttls\nSENIORS_LDAP_CA_FILE=/etc/seniors/annuaire-ca.pem\n",
                       encoding="utf-8")
        sortie = self.h('reponses_annuaire "$1"; printf "%s|" "$R_LDAP_SERVEUR" "$R_LDAP_PORT" "$R_LDAP_SECOURS" '
                        '"$R_LDAP_STARTTLS" "$R_LDAP_SANS_CHIFFREMENT" "$R_LDAP_CERTIFICAT"', str(env))
        self.assertEqual(sortie.split("|")[:-1], ["dc09.ville.local", "389", "dc10.ville.local", "oui", "",
                                                  "/etc/seniors/annuaire-ca.pem"])
        self.assertEqual(bash('uri_annuaire dc09.ville.local 389 dc10.ville.local oui'),
                         "ldap://dc09.ville.local:389 ldap://dc10.ville.local:389\n")

    def test_aut07_date_de_fin_controlee(self):
        aujourdhui = bash("date +%F").strip()
        dans_92 = bash("date -d '+92 days' +%F").strip()
        for valide in (aujourdhui, dans_92):
            with self.subTest(valide):
                self.assertTrue(vrai("date_fin_en_clair_valide", valide))
        for invalide in ("", bash("date -d '-1 day' +%F").strip(), bash("date -d '+93 days' +%F").strip(),
                         "2027-02-30", "31/12/2026", "2027-1-5", "demain"):
            with self.subTest(invalide):
                self.assertFalse(vrai("date_fin_en_clair_valide", invalide))
        self.assertEqual(bash('jour_francais 2027-01-31'), "31/01/2027\n")

    def test_aut07_mise_a_jour_fixe_une_date_de_fin(self):
        """Liaison en clair réglée par une version d'avant, sans date : 90 jours, annoncés ; le reste n'est pas touché."""
        env = self.dossier / "seniors.env"
        cas = {
            "en clair sans date": ("SENIORS_LDAP_URI=ldap://dc09.ville.local:389\nSENIORS_LDAP_TLS=non\n",
                                   bash("date -d '+90 days' +%F").strip()),
            "en clair avec date": ("SENIORS_LDAP_URI=ldap://dc09.ville.local:389\nSENIORS_LDAP_TLS=non\n"
                                   "SENIORS_LDAP_EN_CLAIR_JUSQUAU=2027-01-31\n", "2027-01-31"),
            "StartTLS": ("SENIORS_LDAP_URI=ldap://dc09.ville.local:389\nSENIORS_LDAP_TLS=starttls\n", ""),
            "LDAPS": ("SENIORS_LDAP_URI=ldaps://dc09.ville.local:636\nSENIORS_LDAP_TLS=\n", ""),
            "sans annuaire": ("SENIORS_LDAP_URI=\nSENIORS_LDAP_TLS=non\n", ""),
        }
        for nom, (texte, attendu) in cas.items():
            with self.subTest(nom):
                env.write_text(texte, encoding="utf-8")
                sortie = subprocess.run(  # noqa: S603
                    [BASH, "-c", '. scripts/lib/commun.sh; . scripts/lib/reponses.sh; borner_annuaire_en_clair "$1"; '
                     'valeur_dans "$1" SENIORS_LDAP_EN_CLAIR_JUSQUAU', "bash", str(env)],
                    cwd=RACINE, capture_output=True, text=True, timeout=30, check=True,
                )
                self.assertEqual(sortie.stdout.strip(), attendu)
                self.assertEqual("coupée" in sortie.stderr, bool(attendu) and nom == "en clair sans date")


class RepriseDuConservatoire(SimpleTestCase):
    """deploy/regler-annuaire.sh --depuis-conservatoire : les réglages RESCO_LDAP_* de Rendevo deviennent les réponses."""

    FILTRE_CONSERVATOIRE = (
        "(&(objectCategory=person)(objectClass=user)(!(userAccountControl:1.2.840.113556.1.4.803:=2))"
        "(memberOf:1.2.840.113556.1.4.1941:=CN=GG_Conservatoire,OU=Groupes,DC=ville,DC=local))"
    )
    GROUPE_SENIORS = "CN=GG_Seniors,OU=Groupes,DC=ville,DC=local"

    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.dossier = Path(dossier.name)

    def reprendre(self, lignes, groupe_en_place=""):
        fichier = self.dossier / "resco.env"
        fichier.write_text("\n".join(lignes) + "\n", encoding="utf-8")
        sortie = bash(
            f'SENIORS_HOSTS="{self.dossier}/hosts"; LDAP_MDP=""; R_LDAP_GROUPE="$2"; R_LDAP_FILTRE=""; '
            'reponses_depuis_conservatoire "$1"; '
            'printf "%s|" "$R_LDAP_SERVEUR" "$R_LDAP_PORT" "$R_LDAP_SANS_CHIFFREMENT" "$R_LDAP_IP" "$R_LDAP_CERTIFICAT" '
            '"$R_LDAP_COMPTE" "$R_LDAP_BASE" "$R_LDAP_GROUPE" "$R_LDAP_FILTRE" "$R_LDAP_ATTRIBUT" "$LDAP_MDP"',
            str(fichier), groupe_en_place,
        )
        return sortie.split("|")[:-1]

    def test_sans_chiffrement_groupe_du_conservatoire_jamais_repris(self):
        """Les agents du site senior ne sont pas ceux du conservatoire : le groupe en place reste, celui de Rendevo non."""
        valeurs = self.reprendre([
            "RESCO_LDAP_URI=ldap://dc1.ville.local:389", "RESCO_LDAP_TLS=non", "RESCO_LDAP_CA_FILE=",
            "RESCO_LDAP_BIND_DN=CN=svc-resco,OU=Services,DC=ville,DC=local", "RESCO_LDAP_BIND_PASSWORD=a$b#c!d",
            "RESCO_LDAP_BASE_DN=OU=Agents,DC=ville,DC=local",
            f"RESCO_LDAP_USER_FILTER={self.FILTRE_CONSERVATOIRE}",
            "RESCO_LDAP_LOGIN_ATTRIBUTE=userPrincipalName", "RESCO_LDAP_AD_LOCKOUT_THRESHOLD=5",
            "ANNUAIRE_IP=10.1.2.3",
        ], groupe_en_place=self.GROUPE_SENIORS)
        self.assertEqual(valeurs, [
            "dc1.ville.local", "389", "oui", "10.1.2.3", "", "CN=svc-resco,OU=Services,DC=ville,DC=local",
            "OU=Agents,DC=ville,DC=local", self.GROUPE_SENIORS, "", "userPrincipalName", "a$b#c!d",
        ])

    def test_ldaps_avec_autorite_filtre_du_conservatoire_ignore(self):
        filtre = "(&(objectClass=user)(department=Seniors))"
        valeurs = self.reprendre([
            "RESCO_LDAP_URI=ldaps://dc1.ville.local:636", "RESCO_LDAP_TLS=",
            "RESCO_LDAP_CA_FILE=/etc/resco/ldap-ca.pem", "RESCO_LDAP_BIND_DN=svc@ville.local",
            "RESCO_LDAP_BASE_DN=DC=ville,DC=local", f"RESCO_LDAP_USER_FILTER={filtre}",
        ])
        self.assertEqual(valeurs, [
            "dc1.ville.local", "636", "", "", "/etc/resco/ldap-ca.pem", "svc@ville.local", "DC=ville,DC=local", "",
            "", "mail", "",
        ])

    def test_starttls_repris_tel_quel(self):
        """Rendevo en ldap:// chiffré = StartTLS : repris tel quel depuis l'audit du 21 décembre 2026 (AUT-07)."""
        fichier = self.dossier / "resco.env"
        fichier.write_text("RESCO_LDAP_URI=ldap://dc1.ville.local:389\nRESCO_LDAP_TLS=\n"
                           "RESCO_LDAP_BIND_DN=svc@ville.local\n", encoding="utf-8")
        sortie = bash('SENIORS_HOSTS=/dev/null; reponses_depuis_conservatoire "$1"; '
                      'printf "%s|" "$R_LDAP_PORT" "$R_LDAP_STARTTLS" "$R_LDAP_SANS_CHIFFREMENT"', str(fichier))
        self.assertEqual(sortie.split("|")[:-1], ["389", "oui", ""])

    def test_serveur_de_secours_repris(self):
        """Rendevo avec deux serveurs : le second devient le secours, avec son adresse IP exportée."""
        fichier = self.dossier / "resco.env"
        fichier.write_text(
            "RESCO_LDAP_URI=ldaps://dc1.ville.local:636 ldaps://dc2.ville.local:636\n"
            "RESCO_LDAP_BIND_DN=svc@ville.local\nANNUAIRE_IP=10.1.2.3\nANNUAIRE_SECOURS_IP=10.1.2.4\n",
            encoding="utf-8",
        )
        sortie = bash(
            'SENIORS_HOSTS=/dev/null; reponses_depuis_conservatoire "$1"; '
            'printf "%s|" "$R_LDAP_SERVEUR" "$R_LDAP_PORT" "$R_LDAP_IP" "$R_LDAP_SECOURS" "$R_LDAP_SECOURS_IP"',
            str(fichier),
        )
        self.assertEqual(sortie.split("|")[:-1], ["dc1.ville.local", "636", "10.1.2.3", "dc2.ville.local", "10.1.2.4"])

    def test_mot_de_passe_garde_seulement_pour_le_meme_compte(self):
        """Fichier sans mot de passe : celui en place reste pour le même compte, il est à taper pour un autre."""
        fichier = self.dossier / "resco.env"
        fichier.write_text("RESCO_LDAP_URI=ldaps://dc1.ville.local\nRESCO_LDAP_BIND_DN=svc@ville.local\n",
                           encoding="utf-8")
        script = ('SENIORS_HOSTS=/dev/null; R_LDAP_COMPTE="$2"; LDAP_MDP=ancien; '
                  'reponses_depuis_conservatoire "$1"; printf "%s" "$LDAP_MDP"')
        self.assertEqual(bash(script, str(fichier), "SVC@ville.local"), "ancien")
        self.assertEqual(bash(script, str(fichier), "autre@ville.local"), "")

    def test_annuaire_absent(self):
        fichier = self.dossier / "resco.env"
        fichier.write_text("RESCO_LDAP_URI=\n", encoding="utf-8")
        self.assertFalse(vrai("reponses_depuis_conservatoire", str(fichier)))

    def exporter(self, *options):
        """Fichier de réglages de Rendevo (avec un mot de passe), exporté dans un dossier neuf ; renvoie ce dossier."""
        resco = self.dossier / "resco-export.env"
        resco.write_text(
            "RESCO_LDAP_URI=ldaps://dc1.ville.local:636\nRESCO_LDAP_BIND_DN=svc@ville.local\n"
            "RESCO_LDAP_BIND_PASSWORD=Mdp$#1\nRESCO_LDAP_BASE_DN=DC=ville,DC=local\n",
            encoding="utf-8",
        )
        sortie = Path(tempfile.mkdtemp(dir=self.dossier))
        resultat = subprocess.run(  # noqa: S603
            [BASH, "scripts/exporter-annuaire-conservatoire.sh", *options], cwd=RACINE, check=True,
            capture_output=True, text=True,
            env={"PATH": "/usr/bin:/bin", "RESCO_ENV_FILE": str(resco), "EXPORT_DOSSIER": str(sortie)},
        )
        return sortie, resultat.stdout

    def test_export_sans_mot_de_passe_par_defaut(self):
        """CHA-06 : le mot de passe du compte de service partagé n'est plus recopié dans un fichier, sauf demande."""
        sortie, message = self.exporter()
        texte = (sortie / "annuaire-conservatoire.conf").read_text(encoding="utf-8")
        self.assertNotIn("Mdp$#1", texte)
        self.assertNotIn("RESCO_LDAP_BIND_PASSWORD", texte)
        self.assertIn("RESCO_LDAP_BIND_DN=svc@ville.local", texte)
        self.assertIn("non compris", message)
        self.assertIn("compte propre à Activités Seniors", message)
        # Relu ici : le mot de passe reste à taper (vide), le compte est repris.
        valeurs = bash(
            f'SENIORS_HOSTS=/dev/null; LDAP_MDP=""; reponses_depuis_conservatoire "{sortie}/annuaire-conservatoire.conf"'
            ' 2>/dev/null; printf "%s|" "$R_LDAP_COMPTE" "$LDAP_MDP"'
        ).split("|")[:-1]
        self.assertEqual(valeurs, ["svc@ville.local", ""])
        sortie, _ = self.exporter("--sans-mot-de-passe")
        self.assertNotIn("Mdp$#1", (sortie / "annuaire-conservatoire.conf").read_text(encoding="utf-8"))

    def test_export_du_serveur_du_conservatoire(self):
        """scripts/exporter-annuaire-conservatoire.sh --avec-mot-de-passe écrit un fichier relu à l'identique (mot de
        passe compris, sur demande expresse seulement)."""
        resco = self.dossier / "resco.env"
        ca = self.dossier / "ldap-ca.pem"
        ca.write_text("-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----\n", encoding="utf-8")
        resco.write_text(
            "RESCO_SECRET_KEY=ne-doit-pas-sortir\nRESCO_LDAP_URI=ldaps://dc1.ville.local:636\n"
            f"RESCO_LDAP_CA_FILE={ca}\nRESCO_LDAP_BIND_DN=svc@ville.local\nRESCO_LDAP_BIND_PASSWORD=Mdp$#1\n"
            "RESCO_LDAP_BASE_DN=DC=ville,DC=local\nRESCO_LDAP_USER_FILTER=(memberOf=CN=GG_Conservatoire)\n",
            encoding="utf-8",
        )
        sortie = self.dossier / "export"
        sortie.mkdir()
        # Un ancien export lisible par tous : recréé en 600, jamais réécrit avec ses droits.
        (sortie / "annuaire-conservatoire.conf").write_text("ancien\n", encoding="utf-8")
        (sortie / "annuaire-conservatoire.conf").chmod(0o644)
        subprocess.run(  # noqa: S603
            [BASH, "scripts/exporter-annuaire-conservatoire.sh", "--avec-mot-de-passe"], cwd=RACINE, check=True,
            capture_output=True,
            env={"PATH": "/usr/bin:/bin", "RESCO_ENV_FILE": str(resco), "EXPORT_DOSSIER": str(sortie)},
        )
        texte = (sortie / "annuaire-conservatoire.conf").read_text(encoding="utf-8")
        self.assertNotIn("ne-doit-pas-sortir", texte)
        self.assertNotIn("RESCO_LDAP_USER_FILTER", texte)  # groupe des agents du conservatoire : jamais exporté
        self.assertEqual((sortie / "annuaire-conservatoire.conf").stat().st_mode & 0o777, 0o600)
        self.assertTrue((sortie / "annuaire-conservatoire-ca.pem").is_file())
        valeurs = bash(
            f'SENIORS_HOSTS=/dev/null; LDAP_MDP=""; reponses_depuis_conservatoire "{sortie}/annuaire-conservatoire.conf"; '
            'printf "%s|" "$R_LDAP_CERTIFICAT" "$LDAP_MDP"'
        ).split("|")[:-1]
        self.assertEqual(valeurs, [f"{sortie}/annuaire-conservatoire-ca.pem", "Mdp$#1"])
