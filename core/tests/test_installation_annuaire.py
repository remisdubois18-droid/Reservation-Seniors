"""Questions « Annuaire de la collectivité » de deploy/install.sh : contrôles des réponses, filtre du groupe, réglages
écrits dans seniors.env et relus (scripts/lib/commun.sh et reponses.sh)."""

import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from accounts import directory
from core.tests.test_relais import bash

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
        for refuse in ("ldap://dc01.montlucon.local", "dc01:0", "dc01:70000", "dc_01.local", "dc01..local"):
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
