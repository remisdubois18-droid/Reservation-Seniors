"""E-mails (section 11) : textes modifiables, copie au service, file avec nouvelles tentatives, « À contacter »."""

import datetime as dt
from io import StringIO
from unittest import mock

from django.core import mail
from django.core.management import CommandError, call_command

from core import timeutils
from core.models import AContacter, EmailEnFile, Evenement, ModeleEmail, Parametres
from core.services import emails
from core.tests.fabriques import TestAvecHeure, creer_activite, creer_lieu, creer_participant, creer_seance


class Emails(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.seance = creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 12), lieu=creer_lieu("Salle 2"))

    def test_reperes_remplaces_et_rien_d_autre(self):
        texte = emails.remplacer("{prenom} {inconnu} {prenom.__class__}", {"prenom": "Marie"})
        self.assertEqual(texte, "Marie {inconnu} {prenom.__class__}")

    def test_texte_modifiable_et_copie_au_service(self):
        ModeleEmail.objects.filter(code="inscrit_depuis_attente").update(sujet="Bonne nouvelle {prenom}")
        Parametres.objects.filter(pk=1).update(adresse_service="seniors@exemple.fr")
        participant = creer_participant(prenom="Marie", email="marie@exemple.fr")
        message = emails.prevenir(participant, self.seance, "inscrit_depuis_attente")
        self.assertEqual(message.sujet, "Bonne nouvelle Marie")
        self.assertTrue(EmailEnFile.objects.filter(destinataire="seniors@exemple.fr", sujet=message.sujet).exists())
        modifiee = emails.prevenir(participant, self.seance, "seance_modifiee")  # sans lien : copie dans le message
        self.assertEqual(modifiee.copie, "seniors@exemple.fr")
        self.assertIn("jeudi 12 novembre", message.corps)
        self.assertIn("Salle 2", message.corps)

    def test_sans_email_a_contacter(self):
        participant = creer_participant(email="")
        resultat = emails.prevenir(participant, self.seance, "seance_annulee", detail="Séance annulée")
        self.assertIsInstance(resultat, AContacter)
        self.assertFalse(EmailEnFile.objects.exists())

    def test_envoi_de_la_file(self):
        participant = creer_participant(email="marie@exemple.fr")
        Parametres.objects.filter(pk=1).update(adresse_service="seniors@exemple.fr")
        emails.prevenir(participant, self.seance, "seance_modifiee")
        call_command("envoyer_emails", stdout=StringIO())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].cc, ["seniors@exemple.fr"])
        self.assertEqual(EmailEnFile.objects.get().statut, EmailEnFile.Statut.ENVOYE)

    def test_nouvelles_tentatives_puis_echec_definitif(self):
        participant = creer_participant(email="marie@exemple.fr")
        message = emails.prevenir(participant, self.seance, "seance_modifiee")
        with mock.patch("django.core.mail.EmailMessage.send", side_effect=ConnectionError):
            emails.envoyer_file()
            message.refresh_from_db()
            self.assertEqual(message.statut, EmailEnFile.Statut.A_ENVOYER)
            self.assertEqual(message.tentatives, 1)
            self.assertEqual(message.prochaine_tentative, timeutils.now() + dt.timedelta(minutes=5))
            # Pas de nouvel essai avant l'heure prévue.
            emails.envoyer_file()
            message.refresh_from_db()
            self.assertEqual(message.tentatives, 1)
            for _ in range(10):
                EmailEnFile.objects.filter(pk=message.pk).update(prochaine_tentative=timeutils.now())
                emails.envoyer_file()
            message.refresh_from_db()
        self.assertEqual(message.statut, EmailEnFile.Statut.ECHEC)
        self.assertEqual(message.tentatives, 6)
        self.assertTrue(Evenement.objects.filter(action="email_abandonne", participant=participant).exists())

    def test_commande_en_erreur_si_un_email_est_abandonne(self):
        participant = creer_participant(email="marie@exemple.fr")
        message = emails.prevenir(participant, self.seance, "seance_modifiee")
        EmailEnFile.objects.filter(pk=message.pk).update(tentatives=5)
        with mock.patch("django.core.mail.EmailMessage.send", side_effect=ConnectionError):
            with self.assertRaises(CommandError):
                call_command("envoyer_emails", stdout=StringIO())
