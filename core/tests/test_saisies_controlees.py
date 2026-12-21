"""Chantier 16 : valeurs mal formées reçues dans l'adresse ou un envoi (INJ-01, INJ-02, INJ-03).

Une valeur envoyée exprès (adresse de retour vers un autre site, identifiant qui n'en est pas un, date de l'an 1 ou
de l'an 9999, octet nul, retour à la ligne) doit donner un refus propre ou la valeur par défaut, jamais une erreur
du serveur ni une redirection hors de l'application.
"""

import datetime as dt
import json

from django.test import Client

from core import saisie
from core.models import EmailEnFile, Inscription, Intervenant, Parametres
from core.services import lien_pointage
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
    inscrire_direct,
)

Statut = Inscription.Statut
MARDI = dt.date(2026, 11, 10)
AUTRES_SITES = ("//evil.invalid", "//evil.invalid/activites/", "https://evil.invalid/", "/\\evil.invalid",
                "\\\\evil.invalid", "javascript:alert(1)")
DATES_EXTREMES = ("0001-01-01", "9999-12-31", "1999-12-31", "2101-01-01")


class Base(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.admin = creer_agent("administrateur")
        self.client = Client()
        connecter(self.client, self.admin)
        self.seance = creer_seance(creer_activite("Gym douce"), date=MARDI, debut=(9, 30), fin=(10, 30))
        self.marie = creer_participant(prenom="Marie", nom="Colin")


class RetourVersUnAutreSite(Base):
    """INJ-01 : « Confirmer » et « Justifié / Non justifié » ne renvoient jamais hors de l'application."""

    def test_confirmer_refuse_un_retour_vers_un_autre_site(self):
        attendu = f"/activites/seance/{self.seance.uuid}/"
        for retour in AUTRES_SITES:
            with self.subTest(retour=retour):
                inscription = inscrire_direct(creer_participant(), self.seance, statut=Statut.A_CONFIRMER)
                reponse = self.client.post(f"/activites/inscription/{inscription.uuid}/confirmer/",
                                           {"retour": retour})
                self.assertEqual(reponse.status_code, 302)
                self.assertEqual(reponse["Location"], attendu)

    def test_confirmer_garde_un_retour_dans_l_application(self):
        inscription = inscrire_direct(self.marie, self.seance, statut=Statut.A_CONFIRMER)
        retour = f"/participants/fiche/{self.marie.uuid}/"
        reponse = self.client.post(f"/activites/inscription/{inscription.uuid}/confirmer/", {"retour": retour})
        self.assertEqual(reponse["Location"], retour)

    def test_justification_refuse_un_retour_vers_un_autre_site(self):
        attendu = f"/participants/fiche/{self.marie.uuid}/"
        inscription = inscrire_direct(self.marie, self.seance, statut=Statut.RETIRE, retrait_tardif=True)
        for retour in AUTRES_SITES:
            with self.subTest(retour=retour):
                reponse = self.client.post(f"/activites/inscription/{inscription.uuid}/justification/",
                                           {"justifie": "oui", "retour": retour})
                self.assertEqual(reponse.status_code, 302)
                self.assertEqual(reponse["Location"], attendu)


class AdressesMalFormees(Base):
    """INJ-02 : identifiants, dates et textes mal formés ne provoquent pas d'erreur du serveur."""

    def test_suivi_des_emails_avec_une_personne_qui_n_est_pas_un_identifiant(self):
        for valeur in ("pas-un-identifiant", "1", "' OR 1=1 --", "\x00"):
            with self.subTest(valeur=valeur):
                reponse = self.client.get("/administration/e-mails-envoyes/", {"personne": valeur})
                self.assertEqual(reponse.status_code, 200)

    def test_recherche_du_suivi_des_emails_avec_un_octet_nul(self):
        reponse = self.client.get("/administration/e-mails-envoyes/", {"q": "Ma\x00rie"})
        self.assertEqual(reponse.status_code, 200)

    def test_profil_depuis_un_code_avec_un_octet_nul(self):
        reponse = self.client.get("/administration/profils/creer/", {"depuis": "agent\x00"})
        self.assertEqual(reponse.status_code, 200)

    def test_dates_extremes_dans_l_adresse(self):
        pages = (("/accueil/", "jour"), ("/activites/", "semaine"))
        for page, parametre in pages:
            for valeur in DATES_EXTREMES:
                with self.subTest(page=page, valeur=valeur):
                    self.assertEqual(self.client.get(page, {parametre: valeur}).status_code, 200)

    def test_dates_extremes_des_statistiques_et_du_journal(self):
        for debut, fin in (("0001-01-01", "9999-12-31"), ("9999-12-31", "0001-01-01"), ("2026-01-01", "9999-12-31")):
            with self.subTest(debut=debut, fin=fin):
                parametres = {"debut": debut, "fin": fin}
                self.assertEqual(self.client.get("/statistiques/", parametres).status_code, 200)
                self.assertEqual(self.client.get("/statistiques/export.xlsx", parametres).status_code, 200)
                self.assertEqual(self.client.get("/administration/journal/", parametres).status_code, 200)

    def test_statistiques_gardent_une_periode_valable(self):
        reponse = self.client.get("/statistiques/", {"debut": "2026-01-01", "fin": "2026-06-30"})
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual((reponse.context["debut"], reponse.context["fin"]), (dt.date(2026, 1, 1), dt.date(2026, 6, 30)))

    def test_ajout_sur_place_avec_une_personne_qui_n_est_pas_un_identifiant(self):
        reponse = self.client.post(f"/accueil/pointage/{self.seance.uuid}/ajouter/", {"participant": "pas-un-id"})
        self.assertEqual(reponse.status_code, 404)

    def _envoyer_hors_connexion(self, **remplace):
        corps = {"id_client": "abcdef0123456789", "seance": str(self.seance.uuid),
                 "valide_le": self.maintenant.isoformat(), "presences": {str(self.marie.uuid): True}, **remplace}
        return self.client.post("/accueil/hors-connexion/envoyer/", json.dumps(corps),
                                content_type="application/json", HTTP_ACCEPT="application/json")

    def test_pointage_hors_connexion_avec_une_seance_qui_n_est_pas_un_identifiant(self):
        for seance in ("pas-un-identifiant", "", "0" * 40):
            with self.subTest(seance=seance):
                reponse = self._envoyer_hors_connexion(seance=seance)
                self.assertEqual(reponse.status_code, 400)
                self.assertEqual(reponse.json()["issue"], "refuse")

    def test_pointage_hors_connexion_avec_une_date_extreme(self):
        for valide_le in ("0001-01-01T00:00:00", "9999-12-31T23:59:59", "9999-12-31T23:59:59+00:00"):
            with self.subTest(valide_le=valide_le):
                reponse = self._envoyer_hors_connexion(valide_le=valide_le)
                self.assertEqual(reponse.status_code, 400)

    def test_pointage_hors_connexion_avec_une_personne_qui_n_est_pas_un_identifiant(self):
        # Gardée telle quelle dans l'envoi, une clé avec un octet nul serait refusée par PostgreSQL.
        for cle in ("\x00", "pas-un-identifiant"):
            with self.subTest(cle=cle):
                reponse = self._envoyer_hors_connexion(presences={cle: True})
                self.assertEqual(reponse.status_code, 400)

    def test_ajout_rapide_avec_une_formule_qui_n_est_pas_un_nombre(self):
        reponse = self.client.post(f"/accueil/pointage/{self.seance.uuid}/ajouter/",
                                   {"rapide": "1", "nom": "Martin", "prenom": "Rose", "formule": "²"})
        self.assertEqual(reponse.status_code, 302)

    def test_profil_avec_un_octet_nul(self):
        agent = creer_agent()
        reponse = self.client.post(f"/administration/collegues/{agent.uuid}/droits/", {"modele": "agent\x00"})
        self.assertEqual(reponse.status_code, 404)
        reponse = self.client.post("/administration/voir-comme/", {"profil": "agent\x00"})
        self.assertNotEqual(reponse.status_code, 500)

    def test_lecture_prudente(self):
        self.assertIsNone(saisie.identifiant("pas-un-identifiant"))
        self.assertEqual(saisie.identifiant(str(self.marie.uuid)), self.marie.uuid)
        self.assertIsNone(saisie.date("0001-01-01"))
        self.assertIsNone(saisie.date("2026-02-30"))
        self.assertEqual(saisie.date("2026-11-10"), MARDI)
        self.assertEqual(saisie.texte(" Ma\x00rie\n ", 80), "Ma rie")
        self.assertEqual(saisie.code("agent\x00", 50), "")
        self.assertEqual(saisie.code("agent", 50), "agent")


class NomDuServiceSurUneLigne(Base):
    """INJ-03 : le nom du service tient sur une ligne ; l'objet du lien de pointage aussi."""

    def _parametres(self, nom_service):
        return {
            "nom_service": nom_service, "adresse_service": "", "delai_retrait_heures": "48",
            "seuil_absences": "3", "periode_absences": "annee_civile", "inactivite_minutes": "60", "marge_hors_reseau_heures": "2",
            "renouvellement_jour": "15", "renouvellement_mois": "12", "rappel_renouvellement_jour": "20",
            "rappel_renouvellement_mois": "12", "rappel_renouvellement_destinataires": "comptes",
            "conservation_participants_mois": "24", "mention_information": "Qui ?\nLa Ville.",
        }

    def test_nom_du_service_sur_plusieurs_lignes_refuse(self):
        for nom in ("Service\nSeniors", "Service\r\nBcc: x@exemple.fr", "Service\tSeniors", "Service\x1bSeniors"):
            with self.subTest(nom=nom):
                reponse = self.client.post("/administration/parametres/", self._parametres(nom))
                self.assertEqual(reponse.status_code, 200)
                self.assertContains(reponse, "doit tenir sur une seule ligne")
                self.assertEqual(Parametres.charger().nom_service, "Service Seniors")

    def test_nom_du_service_sur_une_ligne_accepte(self):
        self.client.post("/administration/parametres/", self._parametres("Service Seniors de la Ville"))
        self.assertEqual(Parametres.charger().nom_service, "Service Seniors de la Ville")

    def test_objet_du_lien_de_pointage_sur_une_ligne(self):
        # Valeur déjà enregistrée avant la correction (ou écrite hors de l'écran des paramètres).
        Parametres.objects.filter(pk=1).update(nom_service="Service\nSeniors")
        intervenant = Intervenant.objects.create(nom="Jean Martin", exterieur=True, email="jean@exemple.fr",
                                                 lien_valable_jusqu_au=dt.date(2026, 12, 31))
        intervenant.activites_pointees.set([self.seance.activite])
        lien_pointage.envoyer(None, intervenant)
        message = EmailEnFile.objects.get(code="lien_pointage")
        self.assertEqual(message.sujet, "Votre lien pour faire le pointage — Service Seniors")
