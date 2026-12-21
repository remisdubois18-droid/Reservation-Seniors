"""E-mails de confirmation et de rappel, lien personnel d'annulation, réglages des e-mails, connexion en accueil."""

import datetime as dt
import json
from io import StringIO

from django.conf import settings
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import get_resolver

from core.models import (
    AContacter,
    Agent,
    EmailEnFile,
    Evenement,
    Inscription,
    ModeleEmail,
    Parametres,
    Participant,
)
from core.permissions import Droits
from core.services import absences, emails, rgpd, seances
from core.services import inscriptions as regles
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    corps_envoye,
    creer_activite,
    creer_agent,
    creer_lieu,
    creer_participant,
    creer_seance,
    inscrire_direct,
    jeton_de,
    lien_envoye,
    ouvrir_lien,
)

S = Inscription.Statut
Code = ModeleEmail.Code


def regler_email(code, **valeurs):
    ModeleEmail.objects.filter(code=code).update(**valeurs)


class ConfirmationDInscription(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.agent = creer_agent("agent")
        self.marie = creer_participant(prenom="Marie", email="marie@exemple.fr")
        self.gym = creer_activite("Gym douce")

    def test_un_e_mail_avec_le_lien_personnel(self):
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 19), lieu=creer_lieu("Salle 2"))
        regles.inscrire(self.agent, self.marie, seance)
        email = EmailEnFile.objects.get(code=Code.INSCRIPTION_CONFIRMEE)
        self.assertEqual(email.destinataire, "marie@exemple.fr")
        self.assertEqual(email.copie, "")  # pas de copie au service par défaut pour ce message
        self.assertIn("jeudi 19 novembre de 10h00 à 11h00, Salle 2", email.corps)
        jeton = jeton_de(self.marie)
        self.assertEqual(len(jeton), 43)
        # Le texte gardé dans la file ne contient que le repère ; le lien est mis au moment de l'envoi (PUB-05).
        self.assertNotIn(jeton, email.corps)
        self.assertIn("[lien personnel, masqué]", email.corps)
        self.assertIn(f"/annuler/{jeton}/", corps_envoye(email))

    def test_pas_d_e_mail_en_liste_d_attente_ni_sans_adresse(self):
        seance = creer_seance(self.gym, capacite=1)
        inscrire_direct(creer_participant(), seance)
        regles.inscrire(self.agent, self.marie, seance)  # complet : liste d'attente
        sans_email = creer_participant()
        regles.inscrire(self.agent, sans_email, creer_seance(self.gym, date=dt.date(2026, 11, 13)))
        self.assertFalse(EmailEnFile.objects.exists())
        self.assertFalse(AContacter.objects.exists())  # une confirmation n'est pas à faire par téléphone

    def test_desactive_dans_l_administration(self):
        regler_email(Code.INSCRIPTION_CONFIRMEE, actif=False)
        regles.inscrire(self.agent, self.marie, creer_seance(self.gym))
        self.assertFalse(EmailEnFile.objects.exists())

    def test_un_seul_e_mail_pour_une_inscription_chaque_semaine(self):
        premiere = creer_seance(self.gym, date=dt.date(2026, 11, 12), capacite=1)
        creer_seance(self.gym, date=dt.date(2026, 11, 19), capacite=1)
        inscrire_direct(creer_participant(), creer_seance(self.gym, date=dt.date(2026, 11, 26), capacite=1))
        regles.inscrire_serie(self.agent, self.marie, premiere, dt.date(2026, 11, 30))
        email = EmailEnFile.objects.get(code=Code.INSCRIPTION_CONFIRMEE)
        self.assertIn("jeudi 12 novembre", email.corps)
        self.assertIn("jeudi 19 novembre", email.corps)
        self.assertIn("jeudi 26 novembre de 10h00 à 11h00, Maison des Aînés (salle à confirmer) (liste d’attente, "
                      "position 1", email.corps)

    def test_a_la_confirmation_d_une_inscription_a_confirmer(self):
        inscription = inscrire_direct(self.marie, creer_seance(self.gym), statut=S.A_CONFIRMER)
        regles.confirmer(self.agent, inscription)
        self.assertTrue(EmailEnFile.objects.filter(code=Code.INSCRIPTION_CONFIRMEE).exists())


class RappelAvantLaSeance(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.marie = creer_participant(prenom="Marie", email="marie@exemple.fr")
        self.gym = creer_activite("Gym douce")

    def test_envoye_48_heures_avant_une_seule_fois(self):
        self.assertEqual(ModeleEmail.objects.get(code=Code.RAPPEL_SEANCE).delai_heures, 48)  # migration 0012
        jeudi = creer_seance(self.gym, date=dt.date(2026, 11, 12), debut=(9, 30), fin=(10, 30))
        plus_tard = creer_seance(self.gym, date=dt.date(2026, 11, 12), debut=(10, 0), fin=(11, 0))
        for seance in (jeudi, plus_tard):
            inscrire_direct(self.marie if seance is jeudi else creer_participant(email="jean@exemple.fr"), seance)
        self.assertEqual(emails.preparer_rappels(), 1)  # 9h30 jeudi : dans les 48 h ; 10h00 : pas encore
        email = EmailEnFile.objects.get(code=Code.RAPPEL_SEANCE)
        self.assertEqual(email.sujet, "Rappel : Gym douce le jeudi 12 novembre à 9h30")
        self.assertIn("/annuler/", corps_envoye(email))
        self.assertEqual(emails.preparer_rappels(), 0)  # pas deux fois
        self.regler_heure(2026, 11, 10, 10, 1)
        self.assertEqual(emails.preparer_rappels(), 1)

    def test_delai_reglable_et_desactivable(self):
        inscrire_direct(self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 13), debut=(9, 0), fin=(10, 0)))
        self.assertEqual(emails.preparer_rappels(), 0)  # dans 71 h : pas encore avec 48 h
        regler_email(Code.RAPPEL_SEANCE, delai_heures=72)
        regler_email(Code.RAPPEL_SEANCE, actif=False)
        self.assertEqual(emails.preparer_rappels(), 0)
        regler_email(Code.RAPPEL_SEANCE, actif=True)
        self.assertEqual(emails.preparer_rappels(), 1)

    def test_ni_seance_annulee_ni_commencee_ni_attente_ni_sans_adresse(self):
        demain = dt.date(2026, 11, 11)
        inscrire_direct(self.marie, creer_seance(self.gym, date=demain, debut=(8, 0), fin=(9, 0), statut="annulee"))
        inscrire_direct(self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 10), debut=(9, 0), fin=(10, 0)))
        inscrire_direct(self.marie, creer_seance(self.gym, date=demain, debut=(7, 0), fin=(8, 0)),
                        statut=S.EN_ATTENTE, position=1)
        inscrire_direct(creer_participant(), creer_seance(self.gym, date=demain, debut=(6, 0), fin=(7, 0)))
        self.assertEqual(emails.preparer_rappels(), 0)

    def test_inutile_apres_une_confirmation_dans_les_24_heures(self):
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 11), debut=(9, 0), fin=(10, 0))
        regles.inscrire(creer_agent("agent"), self.marie, seance)
        self.assertEqual(emails.preparer_rappels(), 0)
        self.assertEqual(EmailEnFile.objects.count(), 1)

    def test_refait_apres_un_changement_d_horaire(self):
        regler_email(Code.RAPPEL_SEANCE, delai_heures=24)
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 11), debut=(9, 0), fin=(10, 0))
        inscrire_direct(self.marie, seance)
        emails.preparer_rappels()
        seances.modifier(creer_agent("agent"), seance, dt.time(15, 0), dt.time(16, 0), seance.lieu, None,
                         seance.capacite)
        self.assertIsNone(Inscription.objects.get(participant=self.marie).rappel_le)
        self.regler_heure(2026, 11, 10, 15, 0)
        self.assertEqual(emails.preparer_rappels(), 1)

    def test_commande_d_envoi(self):
        inscrire_direct(self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 11), debut=(9, 0), fin=(10, 0)))
        sortie = StringIO()
        call_command("envoyer_emails", stdout=sortie)
        self.assertEqual(EmailEnFile.objects.get(code=Code.RAPPEL_SEANCE).statut, EmailEnFile.Statut.ENVOYE)
        self.assertIn("1 rappel", sortie.getvalue())


class CorrectionsDeLaRelecture(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.marie = creer_participant(prenom="Marie", email="marie@exemple.fr")
        self.gym = creer_activite("Gym douce")

    def test_confirmation_protegee_et_acceptee_en_https(self):
        # « Referrer-Policy: strict-origin » : le navigateur envoie l'origine réelle à la confirmation ; avec
        # « no-referrer », il enverrait « Origin: null », refusé par la protection contre la falsification de requête.
        inscription = inscrire_direct(self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 19)))
        adresse = "/annuler/"
        client = Client(enforce_csrf_checks=True)
        ouvrir_lien(client, self.marie, secure=True)
        client.get(f"{adresse}?confirmer={inscription.uuid}", secure=True)  # étape de confirmation (formulaire protégé)
        envoi = {"csrfmiddlewaretoken": client.cookies[settings.CSRF_COOKIE_NAME].value, "inscription": str(inscription.uuid),
                 "confirme": "1", "personne": str(self.marie.uuid)}
        self.assertEqual(client.post(adresse, envoi, secure=True, HTTP_ORIGIN="null").status_code, 403)
        self.assertEqual(Inscription.objects.get(pk=inscription.pk).statut, S.INSCRIT)
        reponse = client.post(adresse, envoi, secure=True, HTTP_ORIGIN="https://testserver")
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(Inscription.objects.get(pk=inscription.pk).statut, S.RETIRE)

    def test_la_racine_n_accepte_pas_les_connexions(self):
        self.assertEqual(Client().post("/", {"email": "a@exemple.fr", "mot_de_passe": "x"}).status_code, 405)

    def test_copie_au_service_sans_le_lien(self):
        Parametres.objects.filter(pk=1).update(adresse_service="seniors@exemple.fr")
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 19))
        emails.prevenir(self.marie, seance, Code.INSCRIT_DEPUIS_ATTENTE)
        personne, service = EmailEnFile.objects.order_by("id")
        self.assertEqual((personne.destinataire, personne.copie), ("marie@exemple.fr", ""))
        self.assertIn(f"/annuler/{jeton_de(self.marie)}/", corps_envoye(personne))
        self.assertEqual(service.destinataire, "seniors@exemple.fr")
        self.assertNotIn("/annuler/", service.corps)
        self.assertIn("non reproduit ici", service.corps)
        regler_email(Code.SEANCE_ANNULEE, copie_service=True)
        self.assertEqual(emails.prevenir(self.marie, seance, Code.SEANCE_ANNULEE).copie, "seniors@exemple.fr")

    def test_vingt_quatre_heures_reelles_au_changement_d_heure(self):
        # Passage à l'heure d'été le dimanche 29 mars 2026 : 24 h avant 10 h (heure d'été) = samedi 9 h (heure
        # d'hiver), soit 8 h en temps universel. À 8 h 30 (temps universel), le rappel est dû : la confirmation
        # envoyée à ce moment en tient lieu, pas de second e-mail.
        regler_email(Code.RAPPEL_SEANCE, delai_heures=24)
        self.maintenant = dt.datetime(2026, 3, 28, 8, 30, tzinfo=dt.UTC)
        seance = creer_seance(self.gym, date=dt.date(2026, 3, 29), debut=(10, 0), fin=(11, 0))
        regles.inscrire(creer_agent("agent"), self.marie, seance)
        self.assertEqual(emails.preparer_rappels(), 0)
        self.maintenant = dt.datetime(2026, 3, 28, 7, 59, tzinfo=dt.UTC)
        jean = creer_participant(email="jean@exemple.fr")
        inscrire_direct(jean, seance)
        self.assertEqual(emails.preparer_rappels(), 0)  # 24 h 01 réelles avant : pas encore
        self.maintenant = dt.datetime(2026, 3, 28, 8, 0, tzinfo=dt.UTC)
        self.assertEqual(emails.preparer_rappels(), 1)

    def test_seances_commencees_ne_bloquent_pas_les_rappels(self):
        for heure in (8, 9):  # séances du jour déjà commencées, sans rappel noté
            inscrire_direct(creer_participant(email=f"p{heure}@exemple.fr"),
                            creer_seance(self.gym, date=dt.date(2026, 11, 10), debut=(heure, 0), fin=(heure, 30)))
        inscrire_direct(self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 11), debut=(9, 0), fin=(10, 0)))
        self.assertEqual(emails.preparer_rappels(limite=1), 1)

    def test_lien_jamais_efface_par_un_enregistrement(self):
        ancienne = Participant.objects.get(pk=self.marie.pk)
        jeton = emails.jeton_annulation(self.marie)
        ancienne.telephone = "0600000000"
        ancienne.save()
        self.assertEqual(jeton_de(self.marie), jeton)

    def test_rappel_en_file_qui_n_a_plus_lieu_d_etre(self):
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 11), debut=(9, 0), fin=(10, 0))
        inscription = inscrire_direct(self.marie, seance)
        emails.preparer_rappels()
        regles.retirer(None, inscription, justifie=True)
        emails.envoyer_file()
        self.assertEqual(EmailEnFile.objects.get(code=Code.RAPPEL_SEANCE).statut, EmailEnFile.Statut.INUTILE)

    def test_commande_envoie_meme_si_les_rappels_echouent(self):
        from unittest import mock

        from django.core.management.base import CommandError

        EmailEnFile.objects.create(destinataire="marie@exemple.fr", sujet="Test", corps="Bonjour",
                                   prochaine_tentative=self.maintenant)
        with mock.patch("core.management.commands.envoyer_emails.preparer_rappels", side_effect=RuntimeError):
            with self.assertRaises(CommandError):
                call_command("envoyer_emails", stdout=StringIO())
        self.assertEqual(EmailEnFile.objects.get().statut, EmailEnFile.Statut.ENVOYE)

    def test_rien_a_qualifier_si_la_personne_est_reinscrite(self):
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 11))
        inscrire_direct(self.marie, seance, statut=S.RETIRE, retrait_tardif=True, retrait_justifie=None,
                        statut_avant_retrait=S.INSCRIT)
        self.assertEqual(absences.retraits_a_qualifier().count(), 1)
        inscrire_direct(self.marie, seance)
        self.assertEqual(absences.retraits_a_qualifier().count(), 0)

    def test_jeton_masque_dans_les_journaux(self):
        import logging

        from core.logs import MasquerJetons

        jeton = emails.jeton_annulation(self.marie)
        record = logging.LogRecord("django.request", logging.WARNING, __file__, 1, "%s: %s",
                                   ("Not Found", f"/annuler/{jeton}/"), None)
        MasquerJetons().filter(record)
        self.assertEqual(record.getMessage(), "Not Found: /annuler/[masqué]/")


class SecondeRelecture(TestAvecHeure):
    """Constats confirmés par la relecture contradictoire."""

    def setUp(self):
        super().setUp()
        self.marie = creer_participant(prenom="Marie", email="marie@exemple.fr")
        self.gym = creer_activite("Gym douce")
        self.agent = creer_agent("agent")

    def test_adresse_corrigee_nouveau_lien(self):
        from core.services import participants as fiches

        ancien = lien_envoye(self.marie)
        fiches.modifier(self.agent, self.marie, {"email": "marie.dupond@exemple.fr"})
        self.assertNotEqual(f"/annuler/{jeton_de(self.marie)}/", ancien)
        self.assertEqual(Client().get(ancien).status_code, 404)

    def test_rappel_en_file_refait_apres_modification(self):
        lieu = creer_lieu("Salle 2")
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 11), debut=(9, 0), fin=(10, 0), lieu=lieu)
        inscrire_direct(self.marie, seance)
        emails.preparer_rappels()  # rappel en file, pas encore parti
        seances.modifier(self.agent, seance, seance.heure_debut, seance.heure_fin, creer_lieu("Salle 5"), None,
                         seance.capacite)
        ancien = EmailEnFile.objects.get(code=Code.RAPPEL_SEANCE, statut=EmailEnFile.Statut.INUTILE)
        self.assertIn("Salle 2", ancien.corps)
        self.assertEqual(emails.preparer_rappels(), 1)
        self.assertIn("Salle 5", EmailEnFile.objects.get(code=Code.RAPPEL_SEANCE,
                                                          statut=EmailEnFile.Statut.A_ENVOYER).corps)

    def test_copie_non_comptee_et_abandon_sans_appel(self):
        from unittest import mock

        Parametres.objects.filter(pk=1).update(adresse_service="seniors@exemple.fr")
        regler_email(Code.INSCRIPTION_CONFIRMEE, copie_service=True)
        regles.inscrire(self.agent, self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 19)))
        copie = EmailEnFile.objects.get(destinataire="seniors@exemple.fr")
        self.assertTrue(copie.est_copie)
        EmailEnFile.objects.filter(pk=copie.pk).update(tentatives=5)
        EmailEnFile.objects.exclude(pk=copie.pk).update(statut=EmailEnFile.Statut.ENVOYE, envoye_le=self.maintenant)
        with mock.patch("core.services.emails.EmailMessage.send", side_effect=OSError):
            emails.envoyer_file()
        self.assertTrue(Evenement.objects.filter(action="copie_abandonnee").exists())
        self.assertFalse(Evenement.objects.filter(action="email_abandonne").exists())
        client = Client()
        connecter(client, creer_agent("administrateur"))
        self.assertContains(client.get("/administration/e-mails/"), "1 envoyé ces 30 derniers jours")

    def test_objet_sur_une_ligne(self):
        regler_email(Code.INSCRIPTION_CONFIRMEE, sujet="Inscription {seances}")
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 19))
        email = emails.confirmer_inscriptions(self.marie, [inscrire_direct(self.marie, seance)])
        self.assertNotIn("\n", email.sujet)

    def test_pages_d_erreur_de_la_page_publique(self):
        from django.test import override_settings

        client = Client(enforce_csrf_checks=True)
        reponse = client.post("/annuler/", {"inscription": "x"})
        self.assertContains(reponse, "Page expirée", status_code=403)
        self.assertNotContains(reponse, 'href="/"', status_code=403)
        self.assertEqual((reponse["Referrer-Policy"], reponse["Cache-Control"]), ("strict-origin", "no-store"))
        with override_settings(DEBUG=False):
            self.assertContains(Client().get("/annuler/a/b/"), "Ce lien n’est plus valable", status_code=404)

    def test_session_d_agent_expiree_le_lien_s_ouvre(self):
        client = Client()
        connecter(client, self.agent)
        self.regler_heure(2026, 11, 10, 15, 0)  # plus d'une heure sans activité
        self.assertContains(client.get(lien_envoye(self.marie), follow=True), "Bonjour Marie")
        from accounts.services import suite_sure

        self.assertIsNone(suite_sure(client.get("/").wsgi_request, f"/annuler/{jeton_de(self.marie)}/"))

    def test_donnees_personnelles_lien_envoye_ou_non(self):
        client = Client()
        connecter(client, creer_agent("administrateur"))
        adresse = f"/administration/donnees-personnelles/{self.marie.uuid}/"
        self.assertContains(client.get(adresse), "Aucun lien envoyé pour l’instant")
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 19))
        emails.confirmer_inscriptions(self.marie, [inscrire_direct(self.marie, seance)])
        self.assertContains(client.get(adresse), "en cours d’envoi")
        EmailEnFile.objects.update(statut=EmailEnFile.Statut.ENVOYE)
        self.assertContains(client.get(adresse), "a reçu par e-mail un lien")
        EmailEnFile.objects.update(statut=EmailEnFile.Statut.A_ENVOYER)
        ancien = jeton_de(self.marie)
        client.post(adresse, {"action": "renouveler_lien"})
        nouveau = jeton_de(self.marie)
        email = EmailEnFile.objects.get(code=Code.INSCRIPTION_CONFIRMEE)
        self.assertNotIn(ancien, corps_envoye(email))
        self.assertIn(nouveau, corps_envoye(email))

    def test_quitter_l_attente_message_juste(self):
        attente = inscrire_direct(self.marie, creer_seance(self.gym, date=dt.date(2026, 12, 1)),
                                  statut=S.EN_ATTENTE, position=1)
        client = Client()
        ouvrir_lien(client, self.marie)
        reponse = client.post("/annuler/", {"inscription": str(attente.uuid), "confirme": "1",
                                            "personne": str(self.marie.uuid)}, follow=True)
        self.assertContains(reponse, "Vous n’êtes plus sur la liste d’attente de l’activité « Gym douce » du mardi 1er "
                            "décembre")

    def test_fiche_retrait_sans_effet_si_reinscrite(self):
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 11))
        inscrire_direct(self.marie, seance, statut=S.RETIRE, retrait_tardif=True, retrait_justifie=None,
                        statut_avant_retrait=S.INSCRIT, retire_par_la_personne=True)
        inscrire_direct(self.marie, seance)
        client = Client()
        connecter(client, self.agent)
        fiche = client.get(f"/participants/fiche/{self.marie.uuid}/")
        self.assertContains(fiche, "Retrait tardif sans effet")
        self.assertNotContains(fiche, "Retrait tardif à qualifier")

    def test_hors_connexion_personne_inscrite_apres_le_chargement(self):
        from core.services import hors_connexion

        self.regler_heure(2026, 11, 10, 10, 15)
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 10), debut=(10, 0), fin=(11, 0))
        inscrire_direct(self.marie, seance)
        jean = creer_participant(prenom="Jean")
        inscrire_direct(jean, seance)  # arrivé(e) après le chargement de la tablette
        paul = creer_participant(prenom="Paul")
        inscrire_direct(paul, seance, statut=S.RETIRE)  # retiré après le chargement, coché présent sur l'appareil
        client = Client()
        connecter(client, self.agent)
        reponse = client.post("/accueil/hors-connexion/envoyer/", json.dumps({
            "id_client": "test-inscrit-apres-chargement", "seance": str(seance.uuid),
            "presences": {str(self.marie.uuid): True, str(paul.uuid): True},
            "valide_le": self.maintenant.isoformat()}), content_type="application/json").json()
        self.assertEqual(reponse["issue"], "applique")
        self.assertIn("1 personne inscrite après le chargement de la tablette", reponse["message"])
        self.assertIn("1 personne retirée entre-temps", reponse["message"])
        envoi = hors_connexion.EnvoiHorsConnexion.objects.get(identifiant_client="test-inscrit-apres-chargement")
        self.assertEqual(envoi.donnees["a_verifier"],
                         {"presentes_par_defaut": [jean.pk], "retirees_vues_presentes": [paul.pk]})
        self.assertTrue(Evenement.objects.filter(action="pointage_hors_connexion_a_verifier").exists())

    def test_hors_connexion_ajout_sur_place_pas_a_verifier(self):
        from core.services import hors_connexion

        self.regler_heure(2026, 11, 10, 10, 15)
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 10), debut=(10, 0), fin=(11, 0))
        inscrire_direct(self.marie, seance)
        inscrire_direct(creer_participant(), seance, ajoute_sur_place=True)
        envoi = hors_connexion.recevoir(self.agent, Droits(self.agent), {
            "id_client": "test-sur-place", "seance": str(seance.uuid),
            "presences": {str(self.marie.uuid): True}, "valide_le": self.maintenant.isoformat()})
        self.assertEqual(envoi.issue, "applique")
        self.assertNotIn("a_verifier", envoi.donnees)

    def test_adresse_corrigee_e_mails_en_file(self):
        from core.services import participants as fiches

        seance = creer_seance(self.gym, date=dt.date(2026, 11, 19))
        regles.inscrire(self.agent, self.marie, seance)  # confirmation en file
        fiches.modifier(self.agent, self.marie, {"email": "marie.dupond@exemple.fr"})
        email = EmailEnFile.objects.get(code=Code.INSCRIPTION_CONFIRMEE)
        self.assertEqual(email.destinataire, "marie.dupond@exemple.fr")
        self.assertIn(jeton_de(self.marie), corps_envoye(email))
        emails.prevenir(self.marie, seance, Code.SEANCE_MODIFIEE)
        fiches.modifier(self.agent, Participant.objects.get(pk=self.marie.pk), {"email": ""})
        self.assertEqual(EmailEnFile.objects.filter(statut=EmailEnFile.Statut.A_ENVOYER).count(), 0)
        self.assertEqual(AContacter.objects.get(participant=self.marie).detail, "Adresse e-mail retirée")

    def test_page_d_erreur_publique_sans_base(self):
        from unittest import mock

        from core.views import erreur_500

        requete = Client().get("/").wsgi_request
        requete.path = f"/annuler/{emails.jeton_annulation(self.marie)}/"
        with mock.patch("core.models.Parametres.charger", side_effect=RuntimeError):
            reponse = erreur_500(requete)
        self.assertEqual(reponse.status_code, 500)
        self.assertIn("Un problème est survenu", reponse.content.decode())

    def test_demonstration_sans_rappels(self):
        from core.models import Inscription as I

        call_command("seed_demo", vider=True, stdout=StringIO())
        self.assertTrue(I.objects.filter(statut=S.INSCRIT).exists())
        self.assertFalse(I.objects.filter(statut=S.INSCRIT, rappel_le__isnull=True).exists())


class ReglagesDesEmailsDInformation(TestAvecHeure):
    def test_desactive_la_personne_est_a_contacter(self):
        marie = creer_participant(email="marie@exemple.fr")
        seance = creer_seance(date=dt.date(2026, 11, 12))
        inscrire_direct(marie, seance)
        regler_email(Code.SEANCE_ANNULEE, actif=False)
        seances.annuler(creer_agent("agent"), seance)
        self.assertFalse(EmailEnFile.objects.exists())
        self.assertIn("e-mail désactivé", AContacter.objects.get(participant=marie).detail.lower())

    def test_copie_au_service_reglable(self):
        Parametres.objects.filter(pk=1).update(adresse_service="seniors@exemple.fr")
        marie = creer_participant(email="marie@exemple.fr")
        seance = creer_seance(date=dt.date(2026, 11, 12))
        regler_email(Code.SEANCE_MODIFIEE, copie_service=False)
        self.assertEqual(emails.prevenir(marie, seance, Code.SEANCE_MODIFIEE).copie, "")
        self.assertEqual(emails.prevenir(marie, seance, Code.SEANCE_ANNULEE).copie, "seniors@exemple.fr")


class AnnulationParLaPersonne(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        self.marie = creer_participant(prenom="Marie", email="marie@exemple.fr")
        self.gym = creer_activite("Gym douce")
        self.seance = creer_seance(self.gym, date=dt.date(2026, 11, 19))
        self.inscription = inscrire_direct(self.marie, self.seance)
        self.lien = ouvrir_lien(self.client, self.marie, self.seance.date)
        self.adresse = "/annuler/"

    def envoyer(self, inscription=None, confirme=True):
        donnees = {"inscription": str((inscription or self.inscription).uuid), "personne": str(self.marie.uuid)}
        if confirme:
            donnees["confirme"] = "1"
        return self.client.post(self.adresse, donnees)

    def test_page_sans_compte_qui_n_annule_rien_a_l_affichage(self):
        page = self.client.get(self.adresse)
        self.assertContains(page, "Bonjour Marie")
        self.assertContains(page, "Gym douce")
        self.assertEqual(page["Cache-Control"], "no-store")
        self.assertEqual(page["Referrer-Policy"], "strict-origin")
        self.assertNotContains(page, self.marie.nom)  # seul le prénom est affiché
        self.assertEqual(Inscription.objects.get(pk=self.inscription.pk).statut, S.INSCRIT)
        confirmation = self.client.get(f"{self.adresse}?confirmer={self.inscription.uuid}")
        self.assertContains(confirmation, "Oui, j’annule")
        self.assertContains(self.envoyer(confirme=False), "Oui, j’annule")
        self.assertEqual(Inscription.objects.get(pk=self.inscription.pk).statut, S.INSCRIT)

    def test_annulation_libere_la_place_et_est_journalisee(self):
        attente = creer_participant(email="jean@exemple.fr")
        self.seance.capacite = 1
        self.seance.save()
        inscrire_direct(attente, self.seance, statut=S.EN_ATTENTE, position=1)
        reponse = self.envoyer()
        self.assertRedirects(reponse, f"/annuler/?annulee={self.inscription.uuid}")
        self.assertContains(self.client.get(reponse["Location"]), "C’est noté")
        retrait = Inscription.objects.get(pk=self.inscription.pk)
        self.assertEqual((retrait.statut, retrait.retire_par_la_personne, retrait.retrait_justifie),
                         (S.RETIRE, True, True))
        evenement = Evenement.objects.get(action="retrait")
        self.assertEqual(evenement.agent_libelle, "La personne (lien de l’e-mail)")
        self.assertIsNone(evenement.ip)
        self.assertEqual(Inscription.objects.get(participant=attente).statut, S.INSCRIT)
        self.assertTrue(EmailEnFile.objects.filter(code=Code.INSCRIT_DEPUIS_ATTENTE, destinataire="jean@exemple.fr"))

    def test_annulation_tardive_a_qualifier_par_un_agent(self):
        self.regler_heure(2026, 11, 18, 18, 0)  # moins de 24 h avant
        ouvrir_lien(self.client, self.marie, self.seance.date)  # la session du lien dure deux heures
        self.assertContains(self.envoyer(confirme=False), "le service verra si cette annulation compte")
        self.envoyer()
        retrait = Inscription.objects.get(pk=self.inscription.pk)
        self.assertTrue(retrait.a_qualifier)
        self.assertEqual(absences.nombre_absences(self.marie), 0)
        agent = Client()
        connecter(agent, creer_agent("agent"))
        self.assertContains(agent.get("/accueil/"), "1 annulation tardive à qualifier")
        self.assertContains(agent.get("/participants/absences-repetees/"), "Annulations tardives à qualifier")
        fiche = agent.get(f"/participants/fiche/{self.marie.uuid}/")
        self.assertContains(fiche, "Retrait tardif à qualifier · annulé par la personne")
        agent.post(f"/activites/inscription/{retrait.uuid}/justification/", {"justifie": "non"})
        self.assertEqual(absences.nombre_absences(self.marie), 1)

    def test_reglage_non_justifiee_d_office(self):
        Parametres.objects.filter(pk=1).update(annulation_tardive_lien="non_justifiee")
        self.regler_heure(2026, 11, 18, 18, 0)
        ouvrir_lien(self.client, self.marie, self.seance.date)
        self.envoyer()
        self.assertEqual(absences.nombre_absences(self.marie), 1)

    def test_quitter_une_liste_d_attente(self):
        attente = inscrire_direct(self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 26)),
                                  statut=S.EN_ATTENTE, position=1)
        self.assertContains(self.client.get(self.adresse), "Ne plus attendre")
        self.envoyer(attente)
        self.assertEqual(Inscription.objects.get(pk=attente.pk).statut, S.RETIRE)

    def test_on_ne_peut_annuler_que_ses_propres_seances_a_venir(self):
        autre = inscrire_direct(creer_participant(), self.seance)
        commencee = inscrire_direct(self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 10), debut=(9, 0),
                                                              fin=(10, 0)))
        for inscription in (autre, commencee):
            self.assertContains(self.envoyer(inscription), "ne peut plus être annulée en ligne")
        self.assertEqual(Inscription.objects.filter(statut=S.RETIRE).count(), 0)
        self.assertNotContains(self.client.get(self.adresse), "10 novembre")

    def test_jeton_faux(self):
        self.assertEqual(self.client.get("/annuler/pas-un-jeton/").status_code, 404)
        self.assertEqual(self.client.get("/annuler/" + "a" * 43 + "/").status_code, 404)

    def test_fiche_desactivee_ou_anonymisee(self):
        Participant.objects.filter(pk=self.marie.pk).update(actif=False)
        self.assertContains(self.client.get(self.adresse), "Ce lien n’est plus valable", status_code=404)
        Participant.objects.filter(pk=self.marie.pk).update(actif=True)
        rgpd.anonymiser(None, Participant.objects.get(pk=self.marie.pk))
        self.assertIsNone(Participant.objects.get(pk=self.marie.pk).lien_empreinte)
        self.assertContains(self.client.get(self.adresse), "Page expirée", status_code=403)  # session fermée
        self.assertEqual(self.client.get(self.lien).status_code, 404)

    def test_annulation_en_ligne_desactivee(self):
        Parametres.objects.filter(pk=1).update(annulation_par_lien=False)
        self.assertContains(self.client.get(self.adresse), "Annulation en ligne indisponible")
        self.envoyer()
        self.assertEqual(Inscription.objects.get(pk=self.inscription.pk).statut, S.INSCRIT)
        texte = emails.phrase_annulation(self.marie, Parametres.charger())
        self.assertNotIn("/annuler/", texte)
        self.assertIn("Merci de prévenir le Service Seniors", texte)


class LimitationDesEssais(TestCase):
    """Sans heure figée : la limitation compte les essais des 15 dernières minutes, à l'heure réelle."""

    def test_trop_de_jetons_faux_depuis_une_adresse(self):
        marie = creer_participant(prenom="Marie", email="marie@exemple.fr")
        adresse = lien_envoye(marie)
        client = Client()
        self.assertEqual(client.get(adresse).status_code, 302)
        for _ in range(20):
            client.get("/annuler/" + "b" * 43 + "/")
        self.assertContains(client.get("/annuler/" + "c" * 43 + "/"), "Trop d’essais", status_code=429)
        # Un lien valable s'ouvre toujours, même depuis cette adresse (PUB-06).
        self.assertEqual(client.get(adresse).status_code, 302)
        from core.security import ip_bloquee

        self.assertFalse(ip_bloquee("127.0.0.1"))  # la connexion des agents n'est pas bloquée pour autant


class LienRenduInutilisable(TestAvecHeure):
    def test_par_les_donnees_personnelles(self):
        client = Client()
        connecter(client, creer_agent("administrateur"))
        marie = creer_participant(email="marie@exemple.fr")
        adresse = lien_envoye(marie)
        self.assertEqual(Client().get(adresse).status_code, 302)
        page = client.get(f"/administration/donnees-personnelles/{marie.uuid}/")
        self.assertContains(page, "Rendre inutilisable son lien d’annulation")
        client.post(f"/administration/donnees-personnelles/{marie.uuid}/", {"action": "renouveler_lien"})
        self.assertEqual(Client().get(adresse).status_code, 404)
        self.assertTrue(Evenement.objects.filter(action="lien_annulation_renouvele").exists())
        self.assertNotEqual(emails.jeton_annulation(Participant.objects.get(pk=marie.pk)), adresse.split("/")[2])


class EcransDesReglages(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent("administrateur"))

    def test_liste_et_reglages_d_un_e_mail(self):
        page = self.client.get("/administration/e-mails/")
        for code in Code:
            self.assertContains(page, code.label)
        self.assertContains(page, "48 heures avant le début")
        modele = ModeleEmail.objects.get(code=Code.RAPPEL_SEANCE)
        self.client.post("/administration/e-mails/rappel_seance/", {
            "copie_service": "on", "delai_heures": "48", "sujet": modele.sujet, "corps": modele.corps})
        modele.refresh_from_db()
        self.assertEqual((modele.actif, modele.copie_service, modele.delai_heures), (False, True, 48))
        self.assertIsNone(modele.modifie_par)  # le texte n'a pas changé
        details = Evenement.objects.get(action="reglage_email_modifie").details
        self.assertEqual(details["actif"], [True, False])
        self.assertContains(self.client.get("/administration/e-mails/"), "Pas envoyé")

    def test_delai_obligatoire_pour_le_rappel(self):
        modele = ModeleEmail.objects.get(code=Code.RAPPEL_SEANCE)
        reponse = self.client.post("/administration/e-mails/rappel_seance/", {
            "actif": "on", "delai_heures": "", "sujet": modele.sujet, "corps": modele.corps})
        self.assertContains(reponse, "Ce champ est obligatoire")

    def test_reglage_du_lien(self):
        self.assertContains(self.client.get("/administration/"), "Choisir les e-mails envoyés aux participants")
        self.client.post("/administration/e-mails/lien-d-annulation/", {"annulation_tardive_lien": "justifiee"})
        parametres = Parametres.charger()
        self.assertEqual((parametres.annulation_par_lien, parametres.annulation_tardive_lien), (False, "justifiee"))
        self.assertTrue(Evenement.objects.filter(action="parametres_modifies").exists())

    def test_reserve_aux_parametres(self):
        client = Client()
        connecter(client, creer_agent("agent", parametres=False))
        self.assertEqual(client.get("/administration/e-mails/").status_code, 403)


class ConnexionEnAccueil(TestAvecHeure):
    def test_la_racine_est_la_page_de_connexion(self):
        page = Client().get("/")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Se connecter")
        self.assertContains(page, "Il n’est pas possible d’en créer un ici")
        client = Client()
        connecter(client, creer_agent("agent"))
        self.assertRedirects(client.get("/"), "/accueil/")

    def test_aucune_page_sans_compte(self):
        for adresse in ("/accueil/", "/activites/", "/participants/", "/administration/", "/statistiques/"):
            self.assertRedirects(Client().get(adresse), f"/connexion/?suite={adresse}", fetch_redirect_response=False)

    def test_pas_d_inscription_seul(self):
        from accounts.urls import urlpatterns

        pages_de_connexion = {motif.name for motif in urlpatterns}
        self.assertEqual(pages_de_connexion, {
            "login", "code", "activation", "activer", "logout", "mot_de_passe_oublie", "choisir_mot_de_passe",
            "oidc_depart", "oidc_retour", "mon_compte", "changer_mot_de_passe", "nouveaux_codes"})
        noms = {motif.name for motif in get_resolver().url_patterns if getattr(motif, "name", None)}
        # Pages sans compte : connexion, santé, mention d’information des participants, déclaration
        # d’accessibilité et contact de sécurité (texte seul).
        self.assertEqual(noms, {"racine", "sante", "confidentialite", "accessibilite", "security_txt"})
        avant = Agent.objects.count()
        reponse = Client().post("/connexion/", {"email": "nouveau@exemple.fr", "mot_de_passe": "Nimporte-quoi-12"})
        self.assertContains(reponse, "Connexion refusée : vérifiez l’adresse e-mail et le mot de passe.")
        self.assertEqual(Agent.objects.count(), avant)

    def test_le_premier_compte_par_la_commande_d_installation(self):
        call_command("createadmin", email="premiere@exemple.fr", nom="Première Admin", sans_email=True,
                     stdout=StringIO())
        self.assertTrue(Agent.objects.get(email="premiere@exemple.fr").comptes)
