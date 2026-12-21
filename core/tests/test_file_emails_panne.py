"""Chantier 20, MET-03 : file d'e-mails quand le serveur de messagerie ne répond plus.

- une seule connexion au serveur pour toute la passe ;
- serveur injoignable : la passe s'arrête au premier échec, les autres e-mails dus reçoivent le même échec sans
  nouvel essai (une seule attente au lieu d'une par e-mail) et repartent à leur prochaine tentative ;
- une adresse refusée n'arrête pas la passe ;
- les e-mails d'information partent avant les rappels.
"""

import datetime as dt
import smtplib
from unittest import mock

from django.core.mail.backends.base import BaseEmailBackend
from django.test import override_settings

from core import timeutils
from core.models import EmailEnFile
from core.services import emails
from core.tests.fabriques import TestAvecHeure, creer_activite, creer_participant, creer_seance, inscrire_direct

BACKEND = "core.tests.test_file_emails_panne.Messagerie"


class Messagerie(BaseEmailBackend):
    """Serveur de messagerie simulé : compte les connexions ; `panne` (exception à l'ouverture), `refus` (adresses
    refusées), `coupe_apres` (le serveur ferme la connexion après ce nombre d'e-mails)."""

    ouvertures = 0
    envoyes = []
    panne = None
    refus = ()
    coupe_apres = None

    @classmethod
    def remettre(cls):
        cls.ouvertures, cls.envoyes, cls.panne, cls.refus, cls.coupe_apres = 0, [], None, (), None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.ouverte = False
        self.sur_cette_connexion = 0

    def open(self):
        if self.ouverte:
            return False
        type(self).ouvertures += 1
        if type(self).panne is not None:
            raise type(self).panne
        self.ouverte, self.sur_cette_connexion = True, 0
        return True

    def close(self):
        self.ouverte = False

    def send_messages(self, messages):
        cree = self.open()
        for message in messages:
            if not self.ouverte or (self.coupe_apres is not None and self.sur_cette_connexion >= self.coupe_apres):
                self.ouverte = False
                raise smtplib.SMTPServerDisconnected("connexion fermée")
            if message.to[0] in self.refus:
                raise smtplib.SMTPRecipientsRefused({message.to[0]: (550, b"inconnu")})
            type(self).envoyes.append(message.to[0])
            self.sur_cette_connexion += 1
        if cree:
            self.close()
        return len(messages)


@override_settings(EMAIL_BACKEND=BACKEND)
class FileDEmails(TestAvecHeure):
    def setUp(self):
        super().setUp()
        Messagerie.remettre()
        self.seance = creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 12))
        self.personnes = [creer_participant(email=f"p{n}@exemple.fr") for n in range(3)]
        self.messages = [emails.prevenir(p, self.seance, "seance_modifiee") for p in self.personnes]

    def test_une_seule_connexion_pour_toute_la_passe(self):
        self.assertEqual(emails.envoyer_file(), (3, 0, 0))
        self.assertEqual(Messagerie.ouvertures, 1)
        self.assertEqual(len(Messagerie.envoyes), 3)

    def test_serveur_injoignable_passe_arretee_au_premier_echec(self):
        Messagerie.panne = ConnectionRefusedError()
        self.assertEqual(emails.envoyer_file(), (0, 3, 0))
        self.assertEqual(Messagerie.ouvertures, 1)  # un seul essai de connexion, pas un par e-mail
        for message in EmailEnFile.objects.all():
            self.assertEqual(message.statut, EmailEnFile.Statut.A_ENVOYER)
            self.assertEqual(message.tentatives, 1)
            self.assertEqual(message.derniere_erreur, "ConnectionRefusedError")
            self.assertEqual(message.prochaine_tentative, timeutils.now() + dt.timedelta(minutes=5))
        self.assertTrue(emails.messagerie_en_panne())

    def test_serveur_injoignable_abandon_apres_toutes_les_tentatives_comme_avant(self):
        Messagerie.panne = TimeoutError()
        for _ in range(len(emails.DELAIS_MINUTES) + 1):
            EmailEnFile.objects.update(prochaine_tentative=timeutils.now())
            emails.envoyer_file()
        self.assertEqual(EmailEnFile.objects.filter(statut=EmailEnFile.Statut.ECHEC).count(), 3)

    def test_toute_erreur_a_l_ouverture_arrete_la_passe(self):
        Messagerie.panne = smtplib.SMTPException("No suitable authentication method found.")
        self.assertEqual(emails.envoyer_file(), (0, 3, 0))
        self.assertEqual(Messagerie.ouvertures, 1)
        self.assertEqual(Messagerie.envoyes, [])

    def test_adresse_refusee_n_arrete_pas_la_passe(self):
        Messagerie.refus = ("p1@exemple.fr",)
        self.assertEqual(emails.envoyer_file(), (2, 1, 0))
        self.assertEqual(Messagerie.envoyes, ["p0@exemple.fr", "p2@exemple.fr"])
        self.assertEqual(Messagerie.ouvertures, 1)

    def test_connexion_coupee_par_le_serveur_une_reconnexion(self):
        Messagerie.coupe_apres = 2
        self.assertEqual(emails.envoyer_file(), (3, 0, 0))
        self.assertEqual(Messagerie.ouvertures, 2)

    def test_information_avant_les_rappels(self):
        EmailEnFile.objects.all().delete()
        personne = self.personnes[0]
        inscrire_direct(personne, self.seance)
        rappel = emails.mettre_en_file(personne, self.seance, "rappel_seance")
        EmailEnFile.objects.filter(pk=rappel.pk).update(prochaine_tentative=timeutils.now() - dt.timedelta(hours=1),
                                                        destinataire="rappel@exemple.fr")
        confirmation = emails.mettre_en_file(personne, self.seance, "inscription_confirmee")
        EmailEnFile.objects.filter(pk=confirmation.pk).update(destinataire="confirmation@exemple.fr")
        annulee = emails.prevenir(self.personnes[1], self.seance, "seance_annulee")
        EmailEnFile.objects.filter(pk=annulee.pk).update(destinataire="annulee@exemple.fr")
        emails.envoyer_file()
        self.assertEqual(Messagerie.envoyes, ["annulee@exemple.fr", "confirmation@exemple.fr", "rappel@exemple.fr"])

    def test_passe_bornee_dans_le_temps(self):
        with mock.patch.object(emails, "DUREE_MAX_PASSE", dt.timedelta(seconds=-1)):
            self.assertEqual(emails.envoyer_file(), (0, 0, 0))
        self.assertEqual(EmailEnFile.objects.filter(statut=EmailEnFile.Statut.A_ENVOYER).count(), 3)
