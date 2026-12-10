"""Administration → Régler les e-mails → Créer un e-mail : création, contrôles, réglages, aperçu, suppression."""

import datetime as dt

from django.test import Client

from core import timeutils
from core.models import EmailAutomatique, EmailEnFile, EnvoiAutomatique, Evenement
from core.services import emails_automatiques
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
    ensemble,
    inscrire_direct,
)

M = EmailAutomatique.Moment


def donnees(**extra):
    return {
        "nom": "Sortie au musée", "moment": "avant", "delai": "3", "unite": "jours", "destinataires": "inscrits",
        "portee": "toutes", "actif": "on", "sujet": "{activite} : rendez-vous le {date}",
        "corps": "Bonjour {prenom},\nRendez-vous devant le car à {heure}.\n{annulation}", **extra,
    }


class CreerUnEmail(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent("administrateur"))

    def test_page_des_e_mails(self):
        page = self.client.get("/administration/e-mails/")
        self.assertContains(page, "E-mails créés par l’administration")
        self.assertContains(page, 'href="/administration/e-mails/creer/"')
        self.assertContains(self.client.get("/administration/e-mails/creer/"), "Quand l’envoyer ?")

    def test_creer_pour_certaines_activites(self):
        sortie = creer_activite("Sorties culturelles")
        reponse = self.client.post("/administration/e-mails/creer/",
                                   donnees(portee="activites", activites=[sortie.pk]))
        self.assertRedirects(reponse, "/administration/e-mails/", fetch_redirect_response=False)
        email = EmailAutomatique.objects.get()
        self.assertEqual((email.moment, email.delai, email.unite, email.actif), (M.AVANT, 3, "jours", True))
        self.assertEqual(list(email.activites.all()), [sortie])
        self.assertEqual(email.actif_depuis, timeutils.now())
        evenement = Evenement.objects.get(action="email_automatique_cree")
        self.assertEqual(evenement.details["activites"], "Activités : Sorties culturelles")
        page = self.client.get("/administration/e-mails/")
        self.assertContains(page, "Sortie au musée")
        self.assertContains(page, "3 jours avant le début de chaque séance")

    def test_a_l_inscription_sans_delai(self):
        self.client.post("/administration/e-mails/creer/", donnees(moment="inscription", delai=""))
        email = EmailAutomatique.objects.get()
        self.assertEqual((email.moment, email.delai), (M.INSCRIPTION, None))

    def test_controles(self):
        cas = [
            (donnees(delai=""), "Indiquez le délai."),
            (donnees(delai="61"), "Entre 1 et 60 jours."),
            (donnees(delai="200", unite="heures"), "Entre 1 et 168 heures."),
            (donnees(portee="sites"), "Cochez au moins un site."),
            (donnees(portee="activites"), "Cochez au moins une activité."),
            (donnees(corps="Bonjour {prénom} {activté}"), "Repère inconnu : {activté}, {prénom}."),
            (donnees(moment="apres"), "Le lien d’annulation n’a plus de sens après la séance"),
            (donnees(nom="Rappel avant la séance"), "Un e-mail porte déjà ce nom."),
        ]
        for envoi, erreur in cas:
            with self.subTest(erreur):
                self.assertContains(self.client.post("/administration/e-mails/creer/", envoi), erreur)
        self.assertFalse(EmailAutomatique.objects.exists())
        self.client.post("/administration/e-mails/creer/", donnees())
        page = self.client.post("/administration/e-mails/creer/", donnees(nom="  sortie AU musée "))
        self.assertContains(page, "Un e-mail porte déjà ce nom.")

    def test_reserve_aux_parametres(self):
        client = Client()
        connecter(client, creer_agent("gestionnaire"))
        self.assertEqual(client.get("/administration/e-mails/creer/").status_code, 403)


class ModifierUnEmail(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent("administrateur"))
        self.client.post("/administration/e-mails/creer/", donnees(portee="sites", sites=[ensemble().pk]))
        self.email = EmailAutomatique.objects.get()
        self.adresse = f"/administration/e-mails/crees/{self.email.uuid}/"

    def test_apercu_et_reglages(self):
        page = self.client.get(self.adresse)
        self.assertContains(page, "Bonjour Jeanne,")
        self.assertContains(page, "[lien personnel de la personne]")
        self.assertContains(page, 'data-montrer-si="moment=apres"')
        self.client.post(self.adresse, donnees(portee="sites", sites=[ensemble().pk], delai="2"))
        evenement = Evenement.objects.get(action="email_automatique_modifie")
        self.assertEqual(evenement.details, {"delai": [3, 2]})
        self.assertFalse(Evenement.objects.filter(action="texte_email_modifie").exists())

    def test_suspendre_retire_de_la_file(self):
        marie = creer_participant(email="marie@exemple.fr")
        inscrire_direct(marie, creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 12)))
        self.assertEqual(emails_automatiques.preparer(), 1)
        self.client.post(self.adresse, donnees(portee="sites", sites=[ensemble().pk], actif=""))
        self.assertEqual(EmailEnFile.objects.get(code=self.email.code).statut, EmailEnFile.Statut.INUTILE)
        self.assertEqual(emails_automatiques.preparer(), 0)

    def test_nouveau_moment_repart_de_zero(self):
        marie = creer_participant(email="marie@exemple.fr")
        inscrire_direct(marie, creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 12)))
        emails_automatiques.preparer()
        self.assertTrue(EnvoiAutomatique.objects.exists())
        self.regler_heure(2026, 11, 10, 10, 15)  # moins d'une heure : la session reste ouverte
        self.client.post(self.adresse, donnees(moment="apres", delai="1", destinataires="presents",
                                               corps="Merci {prenom} !"))
        self.email.refresh_from_db()
        self.assertEqual((self.email.moment, self.email.destinataires), (M.APRES, "presents"))
        self.assertEqual(self.email.actif_depuis, timeutils.now())
        self.assertFalse(EnvoiAutomatique.objects.exists())
        self.assertTrue(Evenement.objects.filter(action="texte_email_modifie").exists())

    def test_supprimer(self):
        reponse = self.client.post(f"{self.adresse}supprimer/", follow=True)
        self.assertContains(reponse, "E-mail « Sortie au musée » supprimé.")
        self.assertFalse(EmailAutomatique.objects.exists())
        self.assertTrue(Evenement.objects.filter(action="email_automatique_supprime").exists())
        self.assertEqual(self.client.get(f"{self.adresse}supprimer/").status_code, 405)

    def test_nom_dans_le_suivi_des_e_mails(self):
        marie = creer_participant(email="marie@exemple.fr")
        inscrire_direct(marie, creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 12)))
        emails_automatiques.preparer()
        self.assertContains(self.client.get("/administration/e-mails-envoyes/"), "Sortie au musée")
        message = EmailEnFile.objects.get(code=self.email.code)
        self.assertContains(self.client.get(f"/administration/e-mails-envoyes/{message.uuid}/"), "Sortie au musée")
