"""Signalement des failles de sécurité (audit du 21 décembre 2026, constat CHA-09) : /.well-known/security.txt
(RFC 9116), publié seulement quand le service a renseigné le contact du RSSI et sa date de validité."""

import datetime as dt
from pathlib import Path

from django.conf import settings
from django.test import Client, override_settings
from django.urls import reverse

from core.models import Parametres
from core.tests.fabriques import TestAvecHeure, connecter, creer_agent

ADRESSE = "/.well-known/security.txt"


class FichierSecurityTxt(TestAvecHeure):
    def regler(self, **valeurs):
        Parametres.objects.filter(pk=Parametres.charger().pk).update(**valeurs)

    def test_absent_tant_que_le_contact_n_est_pas_renseigne(self):
        reponse = Client().get(ADRESSE)
        self.assertEqual(reponse.status_code, 404)
        self.assertNotIn(b"Contact:", reponse.content)
        # Une date seule ne suffit pas, un contact seul non plus : rien d'inventé.
        self.regler(securite_expiration=dt.date(2027, 6, 30))
        self.assertEqual(Client().get(ADRESSE).status_code, 404)
        self.regler(securite_expiration=None, securite_contact="rssi@ville.fr")
        self.assertEqual(Client().get(ADRESSE).status_code, 404)

    @override_settings(SENIORS_SITE_URL="https://seniors.ville.fr")
    def test_publie_sans_compte_au_format_de_la_norme(self):
        self.regler(securite_contact="rssi@ville.fr", securite_expiration=dt.date(2027, 6, 30),
                    securite_delai_reponse="5 jours ouvrés")
        reponse = Client().get(ADRESSE)
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse["Content-Type"], "text/plain; charset=utf-8")
        lignes = reponse.content.decode().splitlines()
        self.assertIn("Contact: mailto:rssi@ville.fr", lignes)
        # 30 juin 2027, 23 h 59 min 59 s à Paris (heure d'été) = 21 h 59 min 59 s en temps universel.
        self.assertIn("Expires: 2027-06-30T21:59:59Z", lignes)
        self.assertIn("Canonical: https://seniors.ville.fr/.well-known/security.txt", lignes)
        self.assertIn("# Délai de première réponse : 5 jours ouvrés", lignes)
        for ligne in lignes:
            self.assertRegex(ligne, r"^(#.*|[A-Z][A-Za-z-]+: \S.*)$")
        self.assertEqual(sum(ligne.startswith("Expires:") for ligne in lignes), 1)

    def test_sans_delai_pas_de_ligne_vide_ni_inventee(self):
        self.regler(securite_contact="rssi@ville.fr", securite_expiration=dt.date(2027, 1, 31))
        texte = Client().get(ADRESSE).content.decode()
        self.assertNotIn("Délai", texte)
        self.assertIn("Expires: 2027-01-31T22:59:59Z", texte)  # heure d'hiver

    def test_aucun_champ_ajoute_par_les_reglages(self):
        """Un retour à la ligne glissé dans un réglage (nom du service, délai) n'ajoute jamais de champ au fichier."""
        self.regler(securite_contact="rssi@ville.fr", securite_expiration=dt.date(2027, 6, 30),
                    nom_service="Service Seniors\nContact: mailto:pirate@exemple.org\nExpires: 2099-01-01T00:00:00Z",
                    securite_delai_reponse="5 jours\u2028Contact: mailto:autre@exemple.org\x85Policy: x")
        texte = Client().get(ADRESSE).content.decode()
        lignes = texte.split("\n")
        self.assertEqual(sum(ligne.startswith("Contact:") for ligne in lignes), 1)
        self.assertEqual(sum(ligne.startswith("Expires:") for ligne in lignes), 1)
        self.assertFalse(any(ligne.startswith("Policy:") for ligne in lignes))
        self.assertEqual(texte.splitlines(), lignes[:-1])  # aucun séparateur de ligne caché (U+2028, U+0085)

    def test_post_refuse(self):
        self.regler(securite_contact="rssi@ville.fr", securite_expiration=dt.date(2027, 6, 30))
        self.assertEqual(Client().post(ADRESSE).status_code, 405)


class ReglageDuContact(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent("administrateur"))

    def envoyer(self, **valeurs):
        from administration.forms import ParametresForm

        instance = Parametres.charger()
        form = ParametresForm(instance=instance)
        donnees = {}
        for nom, champ in form.fields.items():
            valeur = form.initial.get(nom)
            if isinstance(valeur, bool):
                if valeur:
                    donnees[nom] = "on"
            elif valeur is not None:
                donnees[nom] = valeur
        donnees.update(valeurs)
        return self.client.post(reverse("administration:parametres"), donnees)

    def test_rappel_aux_administrateurs_tant_que_rien_n_est_publie(self):
        page = self.client.get(reverse("administration:parametres")).content.decode()
        self.assertIn("Pas encore publié", page)
        self.assertNotIn("Voir le fichier publié", page)

    def test_enregistre_et_publie(self):
        reponse = self.envoyer(securite_contact="rssi@ville.fr", securite_expiration="2027-06-30",
                               securite_delai_reponse="5 jours ouvrés")
        self.assertEqual(reponse.status_code, 302)
        parametres = Parametres.charger()
        self.assertEqual(parametres.securite_contact, "rssi@ville.fr")
        self.assertEqual(parametres.securite_expiration, dt.date(2027, 6, 30))
        page = self.client.get(reverse("administration:parametres")).content.decode()
        self.assertIn("Voir le fichier publié", page)
        self.assertNotIn("Pas encore publié", page)
        self.assertEqual(Client().get(ADRESSE).status_code, 200)

    def test_date_obligatoire_avec_le_contact_et_dans_moins_d_un_an(self):
        for date in ("", "2026-11-10", "2026-01-01", "2027-11-11"):
            with self.subTest(date=date):
                reponse = self.envoyer(securite_contact="rssi@ville.fr", securite_expiration=date)
                self.assertEqual(reponse.status_code, 200)
        self.assertEqual(Parametres.charger().securite_contact, "")

    def test_delai_sur_une_seule_ligne(self):
        for delai in ("5 jours\nContact: mailto:pirate@exemple.fr", "5 jours\u2028Contact: x", "5 jours\x85x"):
            with self.subTest(delai=delai):
                reponse = self.envoyer(securite_contact="rssi@ville.fr", securite_expiration="2027-06-30",
                                       securite_delai_reponse=delai)
                self.assertEqual(reponse.status_code, 200)
                self.assertEqual(Parametres.charger().securite_delai_reponse, "")

    def test_date_passee_rappel_et_reste_publiee(self):
        Parametres.objects.filter(pk=Parametres.charger().pk).update(
            securite_contact="rssi@ville.fr", securite_expiration=dt.date(2026, 10, 1))
        page = self.client.get(reverse("administration:parametres")).content.decode()
        self.assertIn("La date de validité est passée", page)
        # Les autres réglages s'enregistrent sans devoir changer la date.
        self.assertEqual(self.envoyer(seuil_absences="4").status_code, 302)
        self.assertEqual(Parametres.charger().seuil_absences, 4)


class DocumentSecurite(TestAvecHeure):
    def test_security_md_renvoie_au_reglage(self):
        texte = Path(settings.BASE_DIR, "SECURITY.md").read_text(encoding="utf-8")
        self.assertIn("/.well-known/security.txt", texte)
        self.assertIn("Régler les paramètres", texte)
        readme = Path(settings.BASE_DIR, "README.md").read_text(encoding="utf-8")
        self.assertIn("SECURITY.md", readme)
