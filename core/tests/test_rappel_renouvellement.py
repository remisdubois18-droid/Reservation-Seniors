"""UTI-01 : rappel du renouvellement de fin d'année (bandeau sur l'Accueil et « Je veux… », e-mail une fois par an)."""

from io import StringIO

from django.core.management import call_command
from django.test import Client

from administration.forms import ParametresForm
from core.models import Adhesion, EmailEnFile, Evenement, Formule, Niveau, Parametres
from core.services import annee
from core.services import participants as services_participants
from core.tests.fabriques import TestAvecHeure, connecter, creer_agent, creer_participant

BANDEAU = "Renouvellement : 2 fiches à traiter avant le 1er janvier"
Choix = Parametres.DestinatairesRappel


class RappelRenouvellement(TestAvecHeure):
    def setUp(self):
        super().setUp()
        # Installation passée : seul le rappel nous intéresse ici, pas la bascule.
        Parametres.objects.filter(pk=1).update(derniere_bascule_annuelle=2026)
        self.agent = creer_agent("agent", email="agent@exemple.fr")
        self.renouvele = creer_participant()
        services_participants.renouveler(self.agent, self.renouvele, [Formule.objects.get(nom="Formule 1")], 2027)
        self.a_traiter = [creer_participant(), creer_participant()]
        creer_participant(actif=False)  # déjà désactivée : pas comptée

    def page(self, adresse, agent=None):
        client = Client()
        connecter(client, agent or self.agent)
        return client.get(adresse)

    def test_uti01_nombre_de_fiches_a_traiter(self):
        self.assertEqual(annee.fiches_a_renouveler(2027).count(), 2)
        # Une adhésion 2027 désactivée ne protège pas la fiche (même règle que la bascule).
        self.a_traiter[0].adhesions.create(annee=2027, statut=Adhesion.Statut.DESACTIVEE)
        self.assertEqual(annee.fiches_a_renouveler(2027).count(), 2)

    def test_uti01_bandeau_de_l_ouverture_au_31_decembre(self):
        self.regler_heure(2026, 12, 14)
        self.assertNotContains(self.page("/accueil/"), "fiches à traiter avant le 1er janvier")
        self.regler_heure(2026, 12, 15)
        for adresse in ("/accueil/", "/administration/"):
            page = self.page(adresse)
            self.assertContains(page, BANDEAU)
            self.assertContains(page, 'href="/participants/renouvellement/"')
        self.regler_heure(2026, 12, 31, 18)
        self.assertContains(self.page("/accueil/"), BANDEAU)
        # Après la bascule, plus de bandeau (le renouvellement de l'année suivante n'est pas ouvert).
        self.regler_heure(2027, 1, 2)
        self.assertNotContains(self.page("/accueil/"), "fiches à traiter avant le 1er janvier")

    def test_uti01_bandeau_suit_la_date_d_ouverture_reglee(self):
        Parametres.objects.filter(pk=1).update(renouvellement_jour=1)
        self.regler_heure(2026, 12, 2)
        self.assertContains(self.page("/accueil/"), BANDEAU)

    def test_uti01_bandeau_seulement_pour_qui_peut_renouveler(self):
        self.regler_heure(2026, 12, 16)
        lecteur = creer_agent("agent", participants=Niveau.LECTURE)
        self.assertNotContains(self.page("/accueil/", lecteur), "fiches à traiter avant le 1er janvier")

    def test_uti01_pas_de_bandeau_si_tout_est_renouvele(self):
        for p in self.a_traiter:
            services_participants.renouveler(self.agent, p, [Formule.objects.get(nom="Formule 1")], 2027)
        self.regler_heure(2026, 12, 16)
        self.assertNotContains(self.page("/accueil/"), "à traiter avant le 1er janvier")

    def test_uti01_email_mis_en_file_le_20_decembre_une_seule_fois(self):
        creer_agent("agent", participants=Niveau.LECTURE, email="lecteur@exemple.fr")
        creer_agent("agent", email="ancien@exemple.fr", is_active=False)
        self.regler_heure(2026, 12, 19, 2)
        call_command("taches_quotidiennes", stdout=StringIO())
        self.assertFalse(EmailEnFile.objects.filter(code=annee.CODE_RAPPEL).exists())
        self.regler_heure(2026, 12, 20, 2)
        call_command("taches_quotidiennes", stdout=StringIO())
        emails = EmailEnFile.objects.filter(code=annee.CODE_RAPPEL)
        adresses = set(emails.values_list("destinataire", flat=True))
        self.assertIn("agent@exemple.fr", adresses)
        self.assertNotIn("lecteur@exemple.fr", adresses)  # ne peut pas renouveler
        self.assertNotIn("ancien@exemple.fr", adresses)  # compte désactivé
        message = emails.first()
        self.assertEqual(message.sujet, "Renouvellement 2027 : 2 fiches à traiter avant le 1er janvier")
        self.assertIn("/participants/renouvellement/", message.corps)
        self.assertIsNone(message.participant)
        self.assertTrue(Evenement.objects.filter(action="rappel_renouvellement").exists())
        # Une seule fois par an.
        nombre = emails.count()
        self.regler_heure(2026, 12, 21, 2)
        call_command("taches_quotidiennes", stdout=StringIO())
        self.assertEqual(EmailEnFile.objects.filter(code=annee.CODE_RAPPEL).count(), nombre)

    def test_uti01_rattrapage_si_serveur_arrete_le_jour_du_rappel(self):
        self.regler_heure(2026, 12, 27, 2)
        self.assertGreater(annee.preparer_rappel_renouvellement(), 0)
        # L'année suivante, le rappel repart à sa date.
        self.regler_heure(2027, 12, 20, 2)
        self.assertIsNotNone(annee.preparer_rappel_renouvellement())

    def test_uti01_date_et_destinataires_reglables(self):
        Parametres.objects.filter(pk=1).update(
            rappel_renouvellement_jour=16, rappel_renouvellement_destinataires=Choix.SERVICE,
            adresse_service="service@exemple.fr",
        )
        self.regler_heure(2026, 12, 16, 2)
        self.assertEqual(annee.preparer_rappel_renouvellement(), 1)
        self.assertEqual(list(EmailEnFile.objects.values_list("destinataire", flat=True)), ["service@exemple.fr"])

    def test_uti01_les_deux_et_personne(self):
        p = Parametres.charger()
        p.adresse_service = "service@exemple.fr"
        p.rappel_renouvellement_destinataires = Choix.LES_DEUX
        self.assertEqual(annee.destinataires_rappel(p), ["agent@exemple.fr", "service@exemple.fr"])
        Parametres.objects.filter(pk=1).update(rappel_renouvellement_destinataires=Choix.AUCUN)
        self.regler_heure(2026, 12, 20, 2)
        self.assertEqual(annee.preparer_rappel_renouvellement(), 0)
        self.assertFalse(EmailEnFile.objects.exists())

    def test_uti01_rien_a_traiter_pas_d_email(self):
        for p in self.a_traiter:
            services_participants.renouveler(self.agent, p, [Formule.objects.get(nom="Formule 1")], 2027)
        self.regler_heure(2026, 12, 20, 2)
        self.assertEqual(annee.preparer_rappel_renouvellement(), 0)
        self.assertFalse(EmailEnFile.objects.exists())

    def test_uti01_reglage_dans_les_parametres(self):
        admin = creer_agent("administrateur")
        page = self.page("/administration/parametres/", admin)
        self.assertContains(page, "Rappel du renouvellement par e-mail")
        self.assertContains(page, "Les collègues qui peuvent préparer le renouvellement")

    def test_uti01_rappel_pas_avant_l_ouverture(self):
        donnees = {champ: getattr(Parametres.charger(), champ) for champ in ParametresForm.Meta.fields}
        donnees.update(rappel_renouvellement_jour=10, conservation_journal_mois="")
        form = ParametresForm(data=donnees, instance=Parametres.charger())
        self.assertFalse(form.is_valid())
        self.assertIn("rappel_renouvellement_jour", form.errors)
        donnees.update(rappel_renouvellement_jour=20, rappel_renouvellement_destinataires=Choix.SERVICE,
                       adresse_service="")
        form = ParametresForm(data=donnees, instance=Parametres.charger())
        self.assertFalse(form.is_valid())
        self.assertIn("rappel_renouvellement_destinataires", form.errors)
