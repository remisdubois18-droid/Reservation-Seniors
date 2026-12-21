"""Suivi des e-mails (RG-32) : partis, en attente, en échec ; qui prévenir ; renvoi ; « non reçu »."""

import datetime as dt
import smtplib
from unittest import mock

from django.core import mail
from django.test import Client

from core import timeutils
from core.models import AContacter, Agent, EmailEnFile, Evenement, ModeleDroits, Niveau
from core.services import emails
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
)

ADRESSE_REFUSEE = smtplib.SMTPRecipientsRefused({"marie@exemple.fr": (550, b"5.1.1 user unknown")})


class SuiviDesEmails(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.seance = creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 12))
        self.marie = creer_participant(prenom="Marie", nom="Durand", email="marie@exemple.fr")
        self.admin = creer_agent("administrateur", nom="Claire Fabre")
        self.client = Client()
        connecter(self.client, self.admin)

    def message(self, **extra):
        message = emails.prevenir(self.marie, self.seance, "seance_modifiee")
        EmailEnFile.objects.filter(pk=message.pk).update(**extra)
        message.refresh_from_db()
        return message

    def echouer(self, erreur=ADRESSE_REFUSEE):
        message = self.message(tentatives=5)
        with mock.patch("django.core.mail.EmailMessage.send", side_effect=erreur):
            emails.envoyer_file()
        message.refresh_from_db()
        return message

    def test_echec_definitif_la_personne_passe_dans_a_contacter(self):
        message = self.echouer()
        self.assertEqual(message.statut, EmailEnFile.Statut.ECHEC)
        self.assertEqual(message.derniere_erreur, "SMTPRecipientsRefused 550")  # jamais le texte du serveur
        ligne = AContacter.objects.get(participant=self.marie)
        self.assertEqual((ligne.raison, ligne.email), (AContacter.Raison.EMAIL_NON_REMIS, message))
        self.assertIn("adresse refusée", ligne.detail)
        page = self.client.get("/participants/a-contacter/")
        self.assertContains(page, "E-mail non remis")
        self.assertContains(page, f"/administration/e-mails-envoyes/{message.uuid}/")

    def test_explications_adresse_ou_serveur(self):
        self.assertEqual(emails.explication_erreur("SMTPRecipientsRefused 550")[0], emails.ADRESSE)
        self.assertEqual(emails.explication_erreur("SMTPAuthenticationError 535")[0], emails.SERVEUR)
        self.assertEqual(emails.explication_erreur("ConnectionError")[0], emails.SERVEUR)
        self.assertEqual(emails.explication_erreur("ValueError"), (emails.AUTRE, "erreur technique (ValueError)"))

    def test_renvoi_reussi_ferme_la_ligne_a_contacter(self):
        message = self.echouer(ConnectionError())
        page = self.client.get(f"/administration/e-mails-envoyes/{message.uuid}/")
        self.assertContains(page, "Le problème vient de la messagerie, pas de la personne")
        self.client.post(f"/administration/e-mails-envoyes/{message.uuid}/renvoyer/")
        message.refresh_from_db()
        self.assertEqual((message.statut, message.tentatives), (EmailEnFile.Statut.A_ENVOYER, 0))
        emails.envoyer_file()
        message.refresh_from_db()
        self.assertEqual(message.statut, EmailEnFile.Statut.ENVOYE)
        ligne = AContacter.objects.get(participant=self.marie)
        self.assertIsNotNone(ligne.prevenu_le)
        self.assertIn("finalement remis", ligne.detail)
        self.assertTrue(Evenement.objects.filter(action="email_renvoye").exists())

    def test_ecran_de_suivi(self):
        self.message(statut=EmailEnFile.Statut.ENVOYE, envoye_le=timeutils.now())
        self.echouer()
        page = self.client.get("/administration/e-mails-envoyes/")
        self.assertContains(page, "Suivi des e-mails")
        self.assertContains(page, "Marie Durand")
        self.assertContains(page, "marie@exemple.fr")
        self.assertContains(page, "Parti le")
        self.assertContains(page, "À prévenir")
        self.assertContains(page, "Les e-mails partent normalement")
        echecs = self.client.get("/administration/e-mails-envoyes/?vue=echec")
        self.assertNotContains(echecs, "Parti le")
        self.assertContains(self.client.get("/administration/"), "Suivre les e-mails envoyés")

    def test_alerte_quand_les_emails_ne_partent_pas(self):
        message = self.message()
        with mock.patch("django.core.mail.EmailMessage.send", side_effect=smtplib.SMTPAuthenticationError(535, b"")):
            emails.envoyer_file()
        page = self.client.get("/administration/e-mails-envoyes/")
        self.assertContains(page, "Des e-mails ne partent pas en ce moment")
        self.assertContains(page, "voir avec la DSI")
        message.refresh_from_db()
        self.assertEqual(message.statut, EmailEnFile.Statut.A_ENVOYER)
        self.assertContains(self.client.get("/administration/"), "1 ne part pas en ce moment")

    def test_lien_personnel_jamais_affiche(self):
        message = self.message(corps="Pour annuler : https://seniors.ville.fr/annuler/jeton-secret-123/ merci")
        page = self.client.get(f"/administration/e-mails-envoyes/{message.uuid}/")
        self.assertNotContains(page, "jeton-secret-123")
        self.assertContains(page, "[lien personnel, masqué]")

    def test_signaler_non_recu(self):
        message = self.message(statut=EmailEnFile.Statut.ENVOYE, envoye_le=timeutils.now())
        self.assertContains(self.client.get(f"/administration/e-mails-envoyes/{message.uuid}/"), "Elle ne l’a pas reçu")
        self.client.post(f"/administration/e-mails-envoyes/{message.uuid}/non-recu/")
        self.client.post(f"/administration/e-mails-envoyes/{message.uuid}/non-recu/")  # pas de doublon
        ligne = AContacter.objects.get(participant=self.marie)
        self.assertIn("non reçu (signalé par Claire Fabre)", ligne.detail)
        self.assertTrue(Evenement.objects.filter(action="email_non_recu").exists())

    def test_renvoyer_les_echecs_encore_utiles(self):
        utile = self.echouer(ConnectionError())
        trop_tard = emails.prevenir(self.marie, creer_seance(date=dt.date(2026, 11, 10), debut=(9, 0), fin=(10, 0)),
                                    "seance_modifiee")
        EmailEnFile.objects.filter(pk=trop_tard.pk).update(statut=EmailEnFile.Statut.ECHEC)
        self.assertContains(self.client.get("/administration/e-mails-envoyes/"), "1 e-mail(s) en échec")
        self.client.post("/administration/e-mails-envoyes/renvoyer-les-echecs/")
        utile.refresh_from_db()
        trop_tard.refresh_from_db()
        self.assertEqual(utile.statut, EmailEnFile.Statut.A_ENVOYER)
        self.assertEqual(trop_tard.statut, EmailEnFile.Statut.ECHEC)

    def test_fiche_et_filtre_par_personne(self):
        self.message()
        emails.prevenir(creer_participant(prenom="Paul", nom="Martin", email="paul@exemple.fr"), self.seance,
                        "seance_modifiee")
        fiche = self.client.get(f"/participants/fiche/{self.marie.uuid}/")
        self.assertContains(fiche, f"/administration/e-mails-envoyes/?personne={self.marie.uuid}")
        page = self.client.get(f"/administration/e-mails-envoyes/?personne={self.marie.uuid}")
        self.assertContains(page, "Marie Durand")
        self.assertNotContains(page, "Paul Martin")


class DroitsDuSuivi(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.marie = creer_participant(prenom="Marie", nom="Durand", email="marie@exemple.fr")
        self.message = emails.prevenir(self.marie, creer_seance(date=dt.date(2026, 11, 12)), "seance_modifiee")

    def test_sans_acces_aux_coordonnees_l_adresse_est_masquee(self):
        client = Client()
        connecter(client, creer_agent("agent", participants=Niveau.LECTURE, acces_coordonnees="aucune"))
        page = client.get("/administration/e-mails-envoyes/")
        self.assertContains(page, "Marie Durand")
        self.assertNotContains(page, "marie@exemple.fr")
        self.assertNotContains(client.get(f"/administration/e-mails-envoyes/{self.message.uuid}/"), "marie@exemple.fr")
        # Lecture seule : ni renvoi ni signalement.
        self.assertEqual(client.post(f"/administration/e-mails-envoyes/{self.message.uuid}/non-recu/").status_code,
                         403)

    def test_sans_acces_aux_fiches_pas_de_suivi(self):
        client = Client()
        connecter(client, creer_agent("animateur"))
        self.assertEqual(client.get("/administration/e-mails-envoyes/").status_code, 403)


class EmailsAuxCollegues(TestAvecHeure):
    def test_echec_signale_a_l_ecran_et_au_journal(self):
        client = Client()
        connecter(client, creer_agent("administrateur"))
        donnees = {"nom_complet": "Inès Morin", "email": "ines@exemple.fr", "mode_connexion": "local",
                   "profil": ModeleDroits.objects.get(code="agent").pk, "confirme": "1"}
        with mock.patch("core.services.emails.EmailMessage.send", side_effect=TimeoutError) as envoi:
            deja_en_reessai = EmailEnFile.objects.create(
                code="agent_invitation", destinataire="autre@exemple.fr", sujet="x", corps="x", tentatives=1,
                prochaine_tentative=timeutils.now() + dt.timedelta(hours=1))
            page = client.post("/administration/collegues/ajouter/", donnees)
            # La page répond sans attendre la messagerie, et prévient qu'elle est en panne.
            self.assertEqual(envoi.call_count, 0)
            self.assertContains(page, "Le compte est créé")
            self.assertContains(page, "La messagerie de l’application ne répond pas en ce moment")
            deja_en_reessai.delete()
            agent = Agent.objects.get(email="ines@exemple.fr")
            message = EmailEnFile.objects.get(agent=agent)
            for _ in range(len(emails.DELAIS_MINUTES) + 1):
                emails.envoyer_file()
                self.maintenant += dt.timedelta(hours=13)
        message.refresh_from_db()
        self.assertEqual(message.statut, EmailEnFile.Statut.ECHEC)
        evenement = Evenement.objects.get(action="email_agent_non_envoye")
        self.assertEqual(evenement.cible_agent, agent)
        self.assertIn("serveur de messagerie injoignable", evenement.resume)
        self.assertNotIn("/connexion/mot-de-passe/", evenement.resume)
        self.assertNotIn("/connexion/mot-de-passe/", message.corps)
        self.assertEqual(len(mail.outbox), 0)
        # Le collègue en échec n'est pas une personne « à contacter » ; pas de renvoi depuis le suivi (« Renvoyer le
        # lien d'accès » sur sa fiche).
        self.assertFalse(AContacter.objects.exists())
        self.assertFalse(emails.peut_etre_renvoye(message))
