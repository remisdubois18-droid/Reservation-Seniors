"""Adresses de sites dans les textes envoyés aux participants et dans la page publique (audit du 21 décembre 2026,
constat DRO-03).

Un texte qui contient l'adresse d'un site hors de la liste autorisée (cnil.fr, l'adresse de l'application, et les
domaines réglés par l'administrateur dans « Régler les paramètres ») est refusé à l'enregistrement, dans les trois
formulaires : textes des e-mails, e-mails créés, page « Vos données personnelles ». Sur la page publique, une adresse
hors de la liste s'affiche comme simple texte, sans lien. Le droit « Paramètres et textes des e-mails » est réservé à
l'administrateur.
"""

from django.test import Client, TestCase, override_settings

from administration.forms import EmailAutomatiqueForm, ModeleEmailForm, ParametresForm
from core.liens import adresses_refusees, domaines_autorises
from core.models import ModeleDroits, ModeleEmail, Parametres
from core.permissions import peut_donner_droits
from core.tests.fabriques import connecter, creer_agent
from core.views import avec_liens

PIEGES = [
    "https://mairie-montlucon-paiement.example.com/connexion",
    "Cliquez ici : http://evil.example.org.",
    "www.evil-site.com",
    "evil.com/login",
    "Rendez-vous sur bit.ly/abc123",
    "https://www.cnil.fr@evil.example.com/",
    "https://www.cnil.fr\\@evil.example.com/",
    "https://evil.example.com/?r=https://www.cnil.fr",
    "https://cnil.fr.evil.example.com/",
    "ftp://evil.example.com/fichier",
    "Voir HTTPS://EVIL.EXAMPLE.COM",
    "https://xn--mairie-cyrillique.fr/",
    "https://wwwcnil.fr/",
    # Relecture séparée : identifiant avant « @ » caché derrière un faux port, adresses collées à un signe.
    "https://cnil.fr:x@evil.com/login",
    "http://cnil.fr:1@evil.com",
    "www.cnil.fr:x@evil.com",
    "Liens :\n-https://evil.com",
    "_https://evil.com", "+https://evil.com", "1https://evil.com", "éhttps://evil.com",
    "a" * 30 + "https://evil.com",
    "...www.evil.com", ".www.evil.com", "Voir...evil.com", "Site:evil.com",
    "://evil.com/x",
    "piege.nl", "Voir evil.travel pour payer", "evil.agency.", "EVIL.PL", "t.me", "evil．com", "3.2.1.4/page", "piege.de", "mairie-paiement.me",
    "evil.рф", "evil.xn--p1ai", "192.0.2.10", "Allez sur 192.0.2.10/connexion", "192.0.2.10:8080", "http://192.0.2.10",
    "http://3221225994/",
]
ACCEPTES = [
    "Vous pouvez saisir la CNIL (www.cnil.fr).",
    "https://www.cnil.fr/fr/vos-droits",
    "Pour annuler : {annulation}",
    "Écrivez à dpo@mairie.example.fr pour toute question.",
    "Séance à 10 h. Merci.À bientôt",
    "Version 1.5.0 du 12.11.2026, M. Dupont",
    "https://seniors.mairie.example.fr/confidentialite/",
    "Rendez-vous Av.de la Gare, etc.La séance commence à 10 h.",
    "jean.dupont@mairie.example.fr ou M.Dupont@exemple.fr",
    "Tél.04.70.02.55.00 ou 04.70.02.55.00, le 12.11.2026 à 10.30",
    "La séance est terminée.La suite est affichée.Contact à l’accueil.Il est ouvert.Photo offerte.",
    "La séance est terminée.la suite, SÉANCE TERMINÉE.LA SUITE EST AFFICHÉE, voir l’article 3.2.1.4",
    "M.de Villars, Bd.de Courtais, Mme.La directrice, p.ex. un goûter, S.V.P., R.D.V., c.-à-d. demain",
    "contact@evil.example.com",  # une adresse e-mail n'est pas un site
]


@override_settings(SENIORS_SITE_URL="https://seniors.mairie.example.fr")
class Dro03Detection(TestCase):
    def test_dro03_adresses_refusees(self):
        domaines = domaines_autorises()
        for texte in PIEGES:
            self.assertTrue(adresses_refusees(texte, domaines), texte)

    def test_dro03_adresses_acceptees(self):
        domaines = domaines_autorises()
        for texte in ACCEPTES:
            self.assertEqual(adresses_refusees(texte, domaines), [], texte)

    def test_dro03_domaine_regle_par_l_administrateur(self):
        Parametres.objects.filter(pk=1).update(domaines_autorises="montlucon.fr\nhttps://www.allier.fr/\n")
        domaines = domaines_autorises()
        self.assertEqual(adresses_refusees("https://www.montlucon.fr/seniors", domaines), [])
        self.assertEqual(adresses_refusees("Voir www.allier.fr.", domaines), [])
        self.assertTrue(adresses_refusees("https://montlucon.fr.evil.example.com", domaines))
        self.assertTrue(adresses_refusees("https://faux-montlucon.fr", domaines))


@override_settings(SENIORS_SITE_URL="https://seniors.mairie.example.fr")
class Dro03Formulaires(TestCase):
    def test_dro03_texte_d_un_e_mail(self):
        modele = ModeleEmail.objects.get(code=ModeleEmail.Code.INSCRIPTION_CONFIRMEE)
        donnees = {"actif": "on", "sujet": modele.sujet, "corps": modele.corps + "\nPayez ici : https://evil.example.com"}
        form = ModeleEmailForm(donnees, instance=modele)
        self.assertFalse(form.is_valid())
        self.assertIn("corps", form.errors)
        self.assertIn("evil.example.com", str(form.errors["corps"]))
        form = ModeleEmailForm({**donnees, "corps": modele.corps, "sujet": "Voir www.evil.com"}, instance=modele)
        self.assertFalse(form.is_valid())
        self.assertIn("sujet", form.errors)
        self.assertTrue(ModeleEmailForm({**donnees, "corps": modele.corps}, instance=modele).is_valid())

    def test_dro03_e_mail_cree(self):
        donnees = {"nom": "Message", "moment": "inscription", "portee": "toutes", "actif": "on",
                   "sujet": "Bienvenue", "corps": "Bonjour {prenom}, voir https://evil.example.com"}
        form = EmailAutomatiqueForm(donnees)
        self.assertFalse(form.is_valid())
        self.assertIn("corps", form.errors)
        form = EmailAutomatiqueForm({**donnees, "corps": "Bonjour {prenom}, voir www.cnil.fr"})
        self.assertTrue(form.is_valid(), form.errors)

    def test_dro03_page_publique(self):
        from administration.forms import TexteInformationForm

        parametres = Parametres.charger()
        texte = parametres.mention_information + "\nPlus d’informations : evil.com/rgpd"
        form = TexteInformationForm({"mention_information": texte}, instance=parametres)
        self.assertFalse(form.is_valid())
        self.assertIn("mention_information", form.errors)
        self.assertTrue(TexteInformationForm({"mention_information": parametres.mention_information},
                                             instance=parametres).is_valid())

    def test_dro03_parametres_publics(self):
        parametres = Parametres.charger()
        donnees = {champ: getattr(parametres, champ) for champ in ParametresForm._meta.fields}
        donnees = {k: ("on" if v is True else "" if v in (False, None) else v) for k, v in donnees.items()}
        donnees["accessibilite_schema_url"] = "https://evil.example.com/schema"
        form = ParametresForm(donnees, instance=parametres, administrateur=True)
        self.assertFalse(form.is_valid())
        self.assertIn("accessibilite_schema_url", form.errors)
        # L'administrateur ajoute le domaine de la collectivité dans le même formulaire.
        donnees["accessibilite_schema_url"] = "https://www.montlucon.fr/schema"
        form = ParametresForm({**donnees, "domaines_autorises": "montlucon.fr"}, instance=parametres,
                              administrateur=True)
        self.assertTrue(form.is_valid(), form.errors)

    def test_dro03_liste_reglable_seulement_par_l_administrateur(self):
        parametres = Parametres.charger()
        self.assertNotIn("domaines_autorises", ParametresForm(instance=parametres).fields)
        self.assertIn("domaines_autorises", ParametresForm(instance=parametres, administrateur=True).fields)
        admin = creer_agent("administrateur")
        client = Client()
        connecter(client, admin)
        self.assertContains(client.get("/administration/parametres/"), "Domaines autorisés dans les liens")
        autre = creer_agent("gestionnaire", parametres=True)
        client = Client()
        connecter(client, autre)
        self.assertNotContains(client.get("/administration/parametres/"), "Domaines autorisés dans les liens")

    def test_dro03_droit_parametres_reserve_a_l_administrateur(self):
        self.assertFalse(ModeleDroits.objects.get(code="agent").parametres)
        responsable = creer_agent("responsable", parametres=True)  # réglé à la main par l'administrateur
        profil = ModeleDroits(nom="Essai", **{**ModeleDroits.objects.get(code="gestionnaire").droits_dict(),
                                              "parametres": True})
        self.assertFalse(peut_donner_droits(responsable, profil))
        self.assertTrue(peut_donner_droits(creer_agent("administrateur"), profil))


@override_settings(SENIORS_SITE_URL="https://seniors.mairie.example.fr")
class Dro03PagePublique(TestCase):
    def test_dro03_avec_liens_n_ouvre_que_les_sites_autorises(self):
        html = avec_liens("Saisir la CNIL (www.cnil.fr) ou voir https://evil.example.com/rgpd.")
        self.assertIn('href="https://www.cnil.fr"', html)
        self.assertNotIn("evil.example.com/rgpd\"", html)
        self.assertNotIn('href="https://evil.example.com', html)
        self.assertIn("https://evil.example.com/rgpd", html)  # affichée comme simple texte

    def test_dro03_page_publique_identifiant_avant_arobase(self):
        html = avec_liens("Voir https://cnil.fr:x@evil.com/login et www.cnil.fr:x@evil.com")
        self.assertNotIn("href", html)

    def test_dro03_page_publique_sans_lien_piege(self):
        Parametres.objects.filter(pk=1).update(mention_information="Qui ?\nVoir https://evil.example.com/rgpd")
        page = Client().get("/vos-donnees/")
        self.assertNotContains(page, 'href="https://evil.example.com')
        self.assertContains(page, "https://evil.example.com/rgpd")


@override_settings(SENIORS_SITE_URL="https://seniors.mairie.example.fr")
class Dro03TextesRepris(TestCase):
    """Relecture séparée : d'autres textes saisis par un agent sont repris dans les e-mails aux participants."""

    def test_dro03_motif_d_annulation(self):
        from activites.forms import AnnulerSeanceForm

        self.assertFalse(AnnulerSeanceForm({"motif": "Motif : https://evil.example.com"}).is_valid())
        self.assertTrue(AnnulerSeanceForm({"motif": "Salle inondée"}).is_valid())

    def test_dro03_noms_de_l_activite_du_site_et_du_lieu(self):
        from administration.forms_referentiels import EnsembleForm, LieuForm

        form = EnsembleForm({"nom": "Annexe", "adresse": "voir evil.com/plan", "ordre": "3", "actif": "on"})
        self.assertFalse(form.is_valid())
        self.assertIn("adresse", form.errors)
        from core.models import Ensemble

        form = LieuForm({"nom": "www.evil.com", "sites": [Ensemble.objects.first().pk], "actif": "on"})
        self.assertFalse(form.is_valid())
        self.assertIn("nom", form.errors)

