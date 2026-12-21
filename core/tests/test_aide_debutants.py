"""Aide aux débutants (UTI-05 à UTI-08) : connexion, téléphone et doublon, données de démonstration, glossaire."""

from io import StringIO

from django.core.management import call_command
from django.test import Client, TestCase

from accounts import views
from core.models import Activite, Formule, Intervenant
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_agent,
    creer_participant,
)


class ConnexionDebutants(TestCase):
    def test_messages_de_blocage_sans_duree_floue(self):
        self.assertNotIn("quelques minutes", views.message_refus())
        self.assertIn("jusqu’à une heure", views.message_refus())
        self.assertNotIn("quelques minutes", views.MESSAGES[views.services.SUSPENDU])
        self.assertIn("appelez l’administrateur", views.MESSAGES[views.services.SUSPENDU])

    def test_page_de_connexion_porte_le_meme_message_pour_tous(self):
        reponse = Client().post("/connexion/", {"email": "inconnu@exemple.fr", "mot_de_passe": "x"})
        self.assertContains(reponse, "jusqu’à une heure")

    def test_champ_code_ouvre_le_pave_numerique(self):
        from accounts.forms import CodeForm
        self.assertEqual(CodeForm().fields["code"].widget.attrs["inputmode"], "numeric")


class FicheDebutants(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent())
        self.f1 = Formule.objects.get(nom="Formule 1")

    def _poster(self, **plus):
        donnees = {"prenom": "Paul", "nom": "Martin", "formules": [self.f1.pk], **plus}
        return self.client.post("/participants/nouvelle-fiche/", donnees)

    def test_telephone_invalide_refuse_avec_message_clair(self):
        self.assertContains(self._poster(telephone="12345"), "Ce numéro n’est pas valide")

    def test_telephones_valides(self):
        for i, numero in enumerate(("04 70 00 00 00", "0470000000", "04.70.00.00.00", "+33 4 70 00 00 00")):
            with self.subTest(numero=numero):
                reponse = self._poster(telephone=numero, prenom=f"Prénom{'abcd'[i]}")
                self.assertEqual(reponse.status_code, 302)

    def test_doublon_avec_lien_vers_la_fiche(self):
        existante = creer_participant(prenom="Paul", nom="Martin")
        reponse = self._poster()
        self.assertContains(reponse, "Une fiche existe déjà")
        self.assertContains(reponse, "Ouvrir cette fiche")
        self.assertContains(reponse, f"/participants/fiche/{existante.uuid}/")


class DemoEtGlossaire(TestAvecHeure):
    def test_collegues_animateurs_et_non_intervenants(self):
        call_command("seed_demo", stdout=StringIO())
        self.assertFalse(Intervenant.objects.filter(exterieur=False).exists())
        self.assertFalse(Intervenant.objects.filter(nom__in=["Claire Fabre", "Julien Rey"]).exists())
        memoire = Activite.objects.get(nom="Atelier mémoire")
        self.assertEqual([a.nom_complet for a in memoire.animateurs.all()], ["Claire Fabre"])

    def test_page_intervenants_n_ecrit_exterieur_que_si_vrai(self):
        Intervenant.objects.create(nom="Collègue Test", exterieur=False)
        client = Client()
        connecter(client, creer_agent(profil="administrateur"))
        page = client.get("/administration/intervenants/")
        self.assertContains(page, "Collègue Test")
        self.assertNotContains(page, ">Intervenant extérieur<")

    def test_glossaire_dans_l_aide(self):
        client = Client()
        connecter(client, creer_agent())
        page = client.get("/aide/glossaire/")
        self.assertContains(page, "Université du Temps de Vivre")
        self.assertContains(page, "Formule")
