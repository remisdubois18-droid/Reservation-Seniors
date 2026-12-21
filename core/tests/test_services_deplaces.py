"""Règles de gestion sorties des vues (audit du 21 décembre 2026, constat COD-06) : changement de mot de passe,
renouvellement du lien personnel, création et suppression d'un e-mail créé par l'administration.

Chaque opération et son écriture au journal sont dans la même transaction : si le journal ne peut pas être écrit,
rien n'est enregistré (une action sensible n'est jamais faite sans trace).
"""

from unittest import mock

from django.test import Client, RequestFactory

from core import journal
from core.models import EmailAutomatique, EmailEnFile, Evenement, Participant, SessionAgent
from core.services import comptes, emails_automatiques, lien_personnel, rgpd
from core.tests.fabriques import TestAvecHeure, connecter, creer_activite, creer_agent, creer_participant
from core.tests.test_emails_automatiques import creer_email

M = EmailAutomatique.Moment


def journal_en_panne():
    return mock.patch.object(journal, "noter", side_effect=RuntimeError("journal indisponible"))


class ChangerMotDePasse(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.agent = creer_agent()
        self.agent.echecs_connexion = 4
        self.agent.save()

    def test_cod06_par_lien_debloque_ferme_tout_et_note(self):
        avant = self.agent.version_session
        comptes.changer_mot_de_passe(self.agent, "Nouveau-mot-de-passe-1")
        self.agent.refresh_from_db()
        self.assertTrue(self.agent.check_password("Nouveau-mot-de-passe-1"))
        self.assertEqual(self.agent.echecs_connexion, 0)
        self.assertEqual(self.agent.version_session, avant + 1)
        self.assertTrue(Evenement.objects.filter(action="mot_de_passe_choisi", cible_agent=self.agent).exists())

    def test_cod06_son_propre_mot_de_passe_garde_cette_session(self):
        client, autre = Client(), Client()
        connecter(client, self.agent)
        connecter(autre, self.agent)
        requete = client.get("/accueil/").wsgi_request
        comptes.changer_mot_de_passe(self.agent, "Nouveau-mot-de-passe-1", par=requete, garder=requete)
        self.agent.refresh_from_db()
        self.assertEqual(requete.session["version_session"], self.agent.version_session)
        self.assertEqual(self.agent.echecs_connexion, 4)  # pas un déblocage
        self.assertTrue(Evenement.objects.filter(action="mot_de_passe_change", cible_agent=self.agent).exists())
        self.assertFalse(SessionAgent.objects.filter(agent=self.agent).exclude(version=self.agent.version_session)
                         .exists())

    def test_cod06_journal_en_panne_rien_n_est_change(self):
        with journal_en_panne(), self.assertRaises(RuntimeError):
            comptes.changer_mot_de_passe(self.agent, "Nouveau-mot-de-passe-1")
        self.agent.refresh_from_db()
        self.assertTrue(self.agent.check_password("Mot-de-passe-Solide-1"))
        self.assertEqual(self.agent.echecs_connexion, 4)


class RenouvelerLien(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.agent = creer_agent("administrateur")
        self.personne = creer_participant(email="jeanne@exemple.fr")
        Participant.objects.filter(pk=self.personne.pk).update(jeton_annulation=lien_personnel.nouveau_jeton())
        self.personne.refresh_from_db()

    def test_cod06_ancien_lien_inutilisable_et_note(self):
        ancien = self.personne.jeton_annulation
        self.assertTrue(rgpd.renouveler_lien(self.agent, self.personne))
        self.personne.refresh_from_db()
        self.assertNotEqual(self.personne.jeton_annulation, ancien)
        self.assertTrue(Evenement.objects.filter(action="lien_annulation_renouvele", participant=self.personne).exists())

    def test_cod06_sans_lien_rien_a_faire(self):
        Participant.objects.filter(pk=self.personne.pk).update(jeton_annulation=None)
        self.personne.refresh_from_db()
        self.assertFalse(rgpd.renouveler_lien(self.agent, self.personne))
        self.assertFalse(Evenement.objects.filter(action="lien_annulation_renouvele").exists())

    def test_cod06_journal_en_panne_ancien_lien_garde(self):
        ancien = self.personne.jeton_annulation
        with journal_en_panne(), self.assertRaises(RuntimeError):
            rgpd.renouveler_lien(self.agent, self.personne)
        self.personne.refresh_from_db()
        self.assertEqual(self.personne.jeton_annulation, ancien)


class EmailsCreesParLAdministration(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.agent = creer_agent("administrateur")
        self.requete = RequestFactory().post("/")
        self.requete.user = self.agent
        self.requete.client_ip = "127.0.0.1"

    def nouveau(self, **valeurs):
        return EmailAutomatique(nom="Infos pratiques", moment=M.AVANT, delai=2, unite="jours",
                                sujet="{activite}", corps="Bonjour {prenom}", **valeurs)

    def test_cod06_creation_notee_et_mise_en_service(self):
        email = emails_automatiques.enregistrer(self.requete, self.nouveau(actif=True), None)
        self.assertEqual((email.cree_par, email.modifie_par), (self.agent, self.agent))
        self.assertEqual(email.actif_depuis, self.maintenant)
        self.assertTrue(Evenement.objects.filter(action="email_automatique_cree").exists())

    def test_cod06_modification_notee_champ_par_champ(self):
        email = creer_email(actif=True)
        avant = emails_automatiques.etat(email)
        email.delai = 3
        email.corps = "Autre texte"
        emails_automatiques.enregistrer(self.requete, email, avant)
        modifie = Evenement.objects.get(action="email_automatique_modifie")
        self.assertEqual(modifie.details, {"delai": [2, 3]})
        self.assertTrue(Evenement.objects.filter(action="texte_email_modifie").exists())

    def test_cod06_suspendu_la_file_ne_part_pas(self):
        email = creer_email(actif=True)
        en_file = EmailEnFile.objects.create(code=email.code, destinataire="a@exemple.fr", sujet="s", corps="c",
                                             prochaine_tentative=self.maintenant)
        avant = emails_automatiques.etat(email)
        email.actif = False
        emails_automatiques.enregistrer(self.requete, email, avant)
        en_file.refresh_from_db()
        self.assertEqual(en_file.statut, EmailEnFile.Statut.INUTILE)

    def test_cod06_journal_en_panne_rien_n_est_enregistre(self):
        with journal_en_panne(), self.assertRaises(RuntimeError):
            emails_automatiques.enregistrer(self.requete, self.nouveau(actif=True), None)
        self.assertFalse(EmailAutomatique.objects.exists())
        email = creer_email()
        with journal_en_panne(), self.assertRaises(RuntimeError):
            emails_automatiques.supprimer(self.requete, email)
        self.assertTrue(EmailAutomatique.objects.filter(pk=email.pk).exists())

    def test_cod06_suppression_notee(self):
        creer_activite()
        email = creer_email()
        emails_automatiques.supprimer(self.requete, email)
        self.assertFalse(EmailAutomatique.objects.filter(pk=email.pk).exists())
        self.assertTrue(Evenement.objects.filter(action="email_automatique_supprime").exists())


class RenvoyerAccesEtPrevenu(TestAvecHeure):
    def test_cod06_renvoyer_acces_note_et_journal_en_panne_rien_en_file(self):
        par, agent = creer_agent("administrateur"), creer_agent()
        comptes.renvoyer_acces(par, agent)
        self.assertTrue(Evenement.objects.filter(action="acces_renvoye", cible_agent=agent).exists())
        en_file = EmailEnFile.objects.filter(agent=agent).count()
        with journal_en_panne(), self.assertRaises(RuntimeError):
            comptes.renvoyer_acces(par, agent)
        self.assertEqual(EmailEnFile.objects.filter(agent=agent).count(), en_file)

    def test_cod06_prevenu_une_seule_fois(self):
        from core.models import AContacter
        from core.services import participants

        agent = creer_agent()
        ligne = AContacter.objects.create(participant=creer_participant(), raison=AContacter.Raison.choices[0][0])
        self.assertTrue(participants.marquer_prevenu(agent, ligne))
        self.assertFalse(participants.marquer_prevenu(agent, ligne))
        self.assertEqual(Evenement.objects.filter(action="prevenu").count(), 1)
        ligne.refresh_from_db()
        self.assertEqual(ligne.prevenu_par, agent)
