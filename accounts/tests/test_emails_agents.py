"""E-mails aux collègues par la file d'envoi (version 1.5.2 ; audit : SRV-01, COD-01, PUB-03).

Rien ne part pendant la requête : « mot de passe oublié », invitation, renvoi du lien d'accès et avis au DPO d'une
demande sur les données sont mis en file. La page « mot de passe oublié » fait le même travail (mêmes requêtes en base)
que l'adresse soit celle d'un compte ou non, même avec une messagerie qui ne répond pas : elle n'enregistre que
l'empreinte de l'adresse, la minuterie d'envoi fait le reste. Le lien pour choisir son mot de passe n'est jamais gardé
en base, ni montré dans le suivi, ni écrit dans les journaux. Limites par compte et par adresse IP (réseau /64 en
IPv6). Le suivi ne montre les e-mails aux collègues qu'aux comptes concernés.
"""

import datetime as dt
import io
import re
import time

from django.conf import settings
from django.core import mail
from django.core.mail.backends.base import BaseEmailBackend
from django.core.management import call_command
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from core.logs import MasquerJetons
from core.models import DemandeMotDePasse, EmailEnFile, Evenement, ModeleDroits, Niveau, TentativeConnexion
from core.tests.fabriques import connecter, creer_agent, creer_participant

APPELS = []


class MessagerieMuette(BaseEmailBackend):
    """Messagerie qui ne répond pas : chaque envoi échoue comme un relais injoignable (délai dépassé)."""

    attente = 0

    def send_messages(self, email_messages):
        APPELS.append(len(email_messages))
        time.sleep(self.attente)
        raise TimeoutError("timed out")


class MessagerieLente(MessagerieMuette):
    """Messagerie qui met longtemps à répondre."""

    attente = 1.5


MUETTE = "accounts.tests.test_emails_agents.MessagerieMuette"
LENTE = "accounts.tests.test_emails_agents.MessagerieLente"
URL = "/connexion/mot-de-passe-oublie/"
LIEN = re.compile(r"https?://\S+(/connexion/mot-de-passe/\S+/)")
S = EmailEnFile.Statut


def demander(adresse, ip="198.51.100.1"):
    return Client(REMOTE_ADDR=ip).post(URL, {"email": adresse})


def envoyer_la_file():
    """Comme la minuterie seniors-emails : demandes « mot de passe oublié », puis envoi de la file."""
    from accounts.mails import traiter_demandes
    from core.services import emails

    traiter_demandes()
    return emails.envoyer_file()


def traiter():
    from accounts.mails import traiter_demandes

    return traiter_demandes()


class MotDePasseOublie(TestCase):
    def setUp(self):
        APPELS.clear()
        self.agent = creer_agent(email="connu@exemple.fr", nom="Inès Morin")

    def liens_en_file(self):
        return EmailEnFile.objects.filter(destinataire="connu@exemple.fr", code="agent_mot_de_passe")

    @override_settings(EMAIL_BACKEND=MUETTE)
    def test_messagerie_muette_rien_ne_part_pendant_la_requete(self):
        page = demander("connu@exemple.fr")
        self.assertContains(page, "Regardez votre messagerie")
        self.assertEqual(APPELS, [])  # la messagerie n'a pas été appelée pendant la requête
        self.assertFalse(EmailEnFile.objects.exists())  # ni le compte cherché : seulement une demande anonyme
        empreintes = list(DemandeMotDePasse.objects.values_list("empreinte", flat=True))
        self.assertEqual(len(empreintes), 1)
        self.assertNotIn("connu", empreintes[0])
        traiter()
        self.assertFalse(DemandeMotDePasse.objects.exists())
        message = self.liens_en_file().get()
        self.assertEqual((message.statut, message.agent), (S.A_ENVOYER, self.agent))
        self.assertNotIn("/connexion/mot-de-passe/", message.corps)
        # La minuterie d'envoi essaie, échoue, réessaiera plus tard : le lien n'est toujours pas en base.
        self.assertEqual(envoyer_la_file()[:2], (0, 1))
        self.assertEqual(APPELS, [1])
        message.refresh_from_db()
        self.assertEqual((message.statut, message.tentatives), (S.A_ENVOYER, 1))
        self.assertTrue(message.derniere_erreur.startswith("TimeoutError"))
        self.assertGreater(message.prochaine_tentative, timezone.now())
        self.assertNotIn("/connexion/mot-de-passe/", message.corps)

    def test_meme_travail_que_le_compte_existe_ou_non(self):
        # Mêmes requêtes en base, dans le même ordre, pour un compte, une adresse inconnue et un compte déjà limité :
        # la durée de réponse ne dit rien du compte.
        demander("connu@exemple.fr")
        traiter()
        requetes = {}
        for adresse in ("connu@exemple.fr", "inconnu@exemple.fr", "CONNU@exemple.fr "):
            with CaptureQueriesContext(connection) as capture:
                page = demander(adresse, ip="198.51.100.77")
            requetes[adresse] = [q["sql"].split(" WHERE ")[0][:60] for q in capture.captured_queries]
            self.assertContains(page, "Regardez votre messagerie")
        self.assertEqual(requetes["connu@exemple.fr"], requetes["inconnu@exemple.fr"])
        self.assertEqual(requetes["connu@exemple.fr"], requetes["CONNU@exemple.fr "])
        self.assertFalse([q for q in requetes["connu@exemple.fr"] if "core_agent" in q or "core_emailenfile" in q])

    @override_settings(EMAIL_BACKEND=LENTE)
    def test_meme_temps_que_le_compte_existe_ou_non(self):
        durees = {}
        for adresse in ("connu@exemple.fr", "inconnu@exemple.fr"):
            debut = time.monotonic()
            page = demander(adresse)
            durees[adresse] = time.monotonic() - debut
            self.assertContains(page, "Regardez votre messagerie")
        self.assertEqual(APPELS, [])
        for adresse, duree in durees.items():
            self.assertLess(duree, 1.0, adresse)  # la messagerie lente (1,5 s) n'est pas attendue

    def test_lien_fabrique_a_l_envoi_et_jamais_garde(self):
        demander("connu@exemple.fr")
        traiter()
        message = self.liens_en_file().get()
        self.assertIn("[lien personnel, masqué]", message.corps)
        self.assertEqual(envoyer_la_file()[0], 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["connu@exemple.fr"])
        chemin = LIEN.search(mail.outbox[0].body).group(1)
        self.assertContains(Client().get(chemin), "mot de passe")  # le lien reçu fonctionne
        message.refresh_from_db()
        self.assertEqual(message.statut, S.ENVOYE)
        self.assertNotIn(chemin, message.corps)
        jeton = chemin.rstrip("/").rsplit("/", 1)[-1]
        for evenement in Evenement.objects.all():
            self.assertNotIn(jeton, f"{evenement.resume} {evenement.details}")
        # Écran de suivi : l'e-mail est là, sans le lien.
        client = Client()
        connecter(client, creer_agent("administrateur"))
        page = client.get(f"/administration/e-mails-envoyes/{message.uuid}/")
        self.assertContains(page, "Nouveau mot de passe (collègue)")
        self.assertContains(page, "Inès Morin")
        self.assertNotContains(page, jeton)
        self.assertNotContains(client.get("/administration/e-mails-envoyes/"), jeton)
        # Journaux de l'application (403 de la protection contre la falsification, erreurs…) : jeton masqué.
        with self.assertLogs("django.security.csrf", level="WARNING") as journaux:
            Client(enforce_csrf_checks=True).post(chemin, {})
        record = journaux.records[0]
        self.assertIn(jeton, record.getMessage())  # avant le filtre des journaux du serveur (seniors/settings.py)
        MasquerJetons().filter(record)
        self.assertNotIn(jeton, record.getMessage())
        self.assertIn("/connexion/mot-de-passe/[masqué]", record.getMessage())

    def test_un_lien_par_compte_toutes_les_15_minutes_et_trois_par_heure(self):
        pages = {demander("connu@exemple.fr", ip=f"198.51.100.{n}").content for n in range(1, 4)}
        self.assertEqual(len(pages), 1)  # même page à chaque fois
        traiter()
        self.assertEqual(self.liens_en_file().count(), 1)

        def reculer(minutes):
            for message in self.liens_en_file():
                EmailEnFile.objects.filter(pk=message.pk).update(cree_le=message.cree_le - dt.timedelta(minutes=minutes))

        reculer(16)
        demander("connu@exemple.fr")
        traiter()
        self.assertEqual(self.liens_en_file().count(), 2)
        reculer(16)
        demander("connu@exemple.fr")
        traiter()
        self.assertEqual(self.liens_en_file().count(), 3)
        reculer(16)  # le dernier date de 16 min, mais trois liens dans l'heure : refusé
        self.assertContains(demander("connu@exemple.fr"), "Regardez votre messagerie")
        traiter()
        self.assertEqual(self.liens_en_file().count(), 3)
        reculer(30)
        demander("connu@exemple.fr")
        traiter()
        self.assertEqual(self.liens_en_file().count(), 4)
        self.assertEqual(Evenement.objects.filter(action="mot_de_passe_oublie", cible_agent=self.agent).count(), 4)

    def test_limite_par_adresse_ip_toutes_les_demandes_comptent(self):
        ip = "203.0.113.9"
        for n in range(10):
            demander(f"inconnu{n}@exemple.fr", ip=ip)
        self.assertContains(demander("connu@exemple.fr", ip=ip), "Regardez votre messagerie")
        traiter()
        self.assertFalse(self.liens_en_file().exists())
        self.assertEqual(TentativeConnexion.objects.filter(ip=ip, objet="mot_de_passe").count(), 11)
        # Une autre adresse IP n'est pas gênée, et la connexion depuis la première non plus.
        demander("connu@exemple.fr", ip="203.0.113.10")
        traiter()
        self.assertEqual(self.liens_en_file().count(), 1)
        self.assertFalse(TentativeConnexion.objects.filter(ip=ip, objet="connexion").exists())

    def test_limite_par_reseau_ipv6(self):
        # Un même abonné dispose de tout un réseau /64 : changer d'adresse dedans ne contourne pas la limite.
        for n in range(1, 11):
            demander(f"inconnu{n}@exemple.fr", ip=f"2001:db8:1:2::{n:x}")
        demander("connu@exemple.fr", ip="2001:db8:1:2:ffff::1")
        traiter()
        self.assertFalse(self.liens_en_file().exists())
        demander("connu@exemple.fr", ip="2001:db8:1:3::1")  # autre réseau
        traiter()
        self.assertEqual(self.liens_en_file().count(), 1)

    def test_compte_change_avant_l_envoi_rien_ne_part(self):
        demander("connu@exemple.fr")
        traiter()
        self.agent.is_active = False
        self.agent.save()
        envoyer_la_file()
        self.assertEqual(self.liens_en_file().get().statut, S.INUTILE)
        self.agent.is_active = True
        self.agent.save()
        EmailEnFile.objects.update(cree_le=timezone.now() - dt.timedelta(hours=2))
        demander("connu@exemple.fr")
        traiter()
        self.agent.email = "nouvelle@exemple.fr"
        self.agent.save()
        envoyer_la_file()
        self.assertEqual(list(self.liens_en_file().values_list("statut", flat=True)), [S.INUTILE, S.INUTILE])
        self.assertEqual(len(mail.outbox), 0)

    def test_compte_annuaire_ou_desactive_aucun_lien(self):
        creer_agent(email="annuaire@exemple.fr", mode_connexion="ldap", identifiant_externe="x")
        self.agent.is_active = False
        self.agent.save()
        demander("connu@exemple.fr")
        demander("annuaire@exemple.fr", ip="198.51.100.2")
        self.assertEqual(traiter(), 0)
        self.assertFalse(EmailEnFile.objects.exists())
        self.assertFalse(DemandeMotDePasse.objects.exists())

    def test_demandes_trop_anciennes_ou_en_double_ignorees(self):
        demander("connu@exemple.fr")
        DemandeMotDePasse.objects.update(demandee_le=timezone.now() - dt.timedelta(minutes=31))
        self.assertEqual(traiter(), 0)
        self.assertFalse(DemandeMotDePasse.objects.exists())
        for n in range(1, 4):
            demander("connu@exemple.fr", ip=f"198.51.100.{n}")
        for n in range(30):
            demander(f"inconnu{n}@exemple.fr", ip=f"198.51.101.{n}")
        self.assertEqual(traiter(), 1)
        self.assertFalse(DemandeMotDePasse.objects.exists())
        self.assertEqual(self.liens_en_file().count(), 1)

    def test_minuterie_d_envoi_traite_les_demandes(self):
        demander("connu@exemple.fr")
        call_command("envoyer_emails", stdout=io.StringIO())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["connu@exemple.fr"])

    def test_delai_de_la_messagerie_court(self):
        self.assertEqual(settings.EMAIL_TIMEOUT, 5)


@override_settings(EMAIL_BACKEND=MUETTE)
class AutresEmailsAuxCollegues(TestCase):
    def setUp(self):
        APPELS.clear()
        self.admin = creer_agent("administrateur", email="alice@exemple.fr")
        self.client = Client()
        connecter(self.client, self.admin)

    def test_invitation_et_renvoi_mis_en_file(self):
        donnees = {"nom_complet": "Inès Morin", "email": "ines@exemple.fr", "mode_connexion": "local",
                   "profil": ModeleDroits.objects.get(code="agent").pk, "confirme": "1"}
        self.assertContains(self.client.post("/administration/collegues/ajouter/", donnees), "Le compte est créé")
        invitation = EmailEnFile.objects.get(destinataire="ines@exemple.fr")
        self.assertEqual(invitation.code, "agent_invitation")
        self.assertNotIn("/connexion/mot-de-passe/", invitation.corps)
        page = self.client.post(f"/administration/collegues/{invitation.agent.uuid}/renvoyer/", follow=True)
        self.assertContains(page, "E-mail mis en file")
        self.assertEqual(EmailEnFile.objects.filter(destinataire="ines@exemple.fr").count(), 2)
        self.assertEqual(APPELS, [])

    def test_avis_au_dpo_mis_en_file(self):
        from core.tests.fabriques import ouvrir_lien

        rose = creer_participant(prenom="Rose", email="rose@exemple.fr")
        client = Client()
        ouvrir_lien(client, rose)  # le lien des e-mails ouvre la page, puis le formulaire est envoyé sans le jeton
        page = client.post("/annuler/mes-donnees/", {"type": "copie", "personne": str(rose.uuid)})
        self.assertEqual(page.status_code, 302)
        avis = EmailEnFile.objects.get(code="agent_demande_donnees")
        self.assertEqual((avis.agent, avis.destinataire), (self.admin, "alice@exemple.fr"))
        self.assertNotIn("Rose", avis.corps)
        self.assertEqual(APPELS, [])


class SuiviDesEmailsAuxCollegues(TestCase):
    """L'écran de suivi ne montre les e-mails aux collègues qu'aux comptes concernés, et ne les renvoie pas."""

    def setUp(self):
        from core.services import emails_agents

        self.ines = creer_agent(email="ines@exemple.fr", nom="Inès Morin")
        self.invitation = emails_agents.mettre_en_file(self.ines, emails_agents.INVITATION, "Votre accès",
                                                       f"Bonjour Inès Morin, {emails_agents.LIEN}")
        self.avis = emails_agents.mettre_en_file(creer_agent("dpo"), emails_agents.DEMANDE_DONNEES,
                                                 "Demande sur les données personnelles", "Demande : copie")
        EmailEnFile.objects.update(statut=EmailEnFile.Statut.ECHEC)

    def voir(self, agent):
        client = Client()
        connecter(client, agent)
        return client

    def test_agent_qui_voit_les_fiches_sans_regler_les_comptes(self):
        client = self.voir(creer_agent("agent", participants=Niveau.MODIFICATION, comptes=False,
                                       donnees_personnelles=False))
        liste = client.get("/administration/e-mails-envoyes/")
        self.assertEqual(liste.status_code, 200)
        self.assertNotContains(liste, "Inès Morin")
        self.assertNotContains(liste, "Demande sur les données personnelles")
        for message in (self.invitation, self.avis):
            self.assertEqual(client.get(f"/administration/e-mails-envoyes/{message.uuid}/").status_code, 404)
            self.assertEqual(client.post(f"/administration/e-mails-envoyes/{message.uuid}/renvoyer/").status_code,
                             404)
        client.post("/administration/e-mails-envoyes/renvoyer-les-echecs/")
        self.assertEqual(set(EmailEnFile.objects.values_list("statut", flat=True)), {EmailEnFile.Statut.ECHEC})

    def test_administrateur_voit_sans_renvoyer(self):
        client = self.voir(creer_agent("administrateur"))
        page = client.get(f"/administration/e-mails-envoyes/{self.invitation.uuid}/")
        self.assertContains(page, "Collègue : Inès Morin")
        self.assertContains(page, "ines@exemple.fr")
        self.assertNotContains(page, "Renvoyer cet e-mail")
        self.assertContains(client.get(f"/administration/e-mails-envoyes/{self.avis.uuid}/"), "Demande : copie")
        client.post(f"/administration/e-mails-envoyes/{self.invitation.uuid}/renvoyer/")
        self.invitation.refresh_from_db()
        self.assertEqual(self.invitation.statut, EmailEnFile.Statut.ECHEC)


class FileReutilisable(TestCase):
    def test_repere_du_lien_exige(self):
        from core.services import emails_agents

        agent = creer_agent()
        with self.assertRaises(ValueError):
            emails_agents.mettre_en_file(agent, emails_agents.MOT_DE_PASSE, "Sujet", "Sans repère")
        with self.assertRaises(ValueError):
            emails_agents.mettre_en_file(agent, emails_agents.DEMANDE_DONNEES, "Sujet", emails_agents.LIEN)

    def test_retour_a_une_version_d_avant(self):
        from core.services import emails_agents

        agent = creer_agent()
        emails_agents.mettre_en_file(agent, emails_agents.MOT_DE_PASSE, "Sujet", emails_agents.LIEN)
        DemandeMotDePasse.objects.create(empreinte="x")
        call_command("retirer_emails_agents", stdout=io.StringIO())
        self.assertEqual(EmailEnFile.objects.get().statut, EmailEnFile.Statut.INUTILE)
        self.assertFalse(DemandeMotDePasse.objects.exists())

    def test_acces_par_l_annuaire_sans_lien(self):
        from core.services import comptes

        agent = creer_agent(email="annuaire@exemple.fr", mode_connexion="ldap", identifiant_externe="x")
        comptes.envoyer_acces(agent)
        self.assertEqual(EmailEnFile.objects.get().code, "agent_bienvenue")
        envoyer_la_file()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("le mot de passe de l'annuaire", mail.outbox[0].body)
        # Pas de lien pour choisir un mot de passe ; seulement le lien d'activation de la double authentification.
        self.assertNotRegex(mail.outbox[0].body, r"/connexion/mot-de-passe/[0-9a-f-]{36}/")
        self.assertIn("/connexion/mot-de-passe/activer/", mail.outbox[0].body)
