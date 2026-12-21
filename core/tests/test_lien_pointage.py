"""Lien de pointage d'un intervenant extérieur (sans compte) : DROIT-04 à 06 et DROIT-08, administration, sécurité."""

import datetime as dt
import logging

from django.conf import settings
from django.test import Client, TestCase

from core import jetons, timeutils
from core.logs import MasquerJetons
from core.models import EmailEnFile, Evenement, FeuillePointage, Intervenant, LignePointage
from core.services import lien_pointage
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    corps_envoye,
    creer_activite,
    creer_agent,
    creer_intervenant,
    creer_lieu,
    creer_participant,
    creer_seance,
    donner_lien_pointage,
    inscrire_direct,
)

MARDI = dt.date(2026, 11, 10)


def intervenant_avec_lien(*activites, **extra):
    """Intervenant avec un lien envoyé à l'instant (jeton dans intervenant.jeton)."""
    intervenant = creer_intervenant("Sophie Lambert", email="sophie@exemple.fr",
                                    lien_valable_jusqu_au=dt.date(2026, 12, 31), lien_envoye_le=timeutils.now(),
                                    **extra)
    intervenant.activites_pointees.set(activites)
    intervenant.jeton = donner_lien_pointage(intervenant)
    return intervenant


def jeton_actuel(intervenant):
    fiche = Intervenant.objects.get(pk=intervenant.pk)
    return jetons.jeton_verifie(fiche.pointage_sel, fiche.pointage_empreinte, jetons.POINTAGE)


class LienDePointage(TestAvecHeure):
    """Heure figée : mardi 10 novembre 2026, 9 h 40."""

    def setUp(self):
        super().setUp()
        self.gym = creer_activite("Gym douce")
        self.yoga = creer_activite("Yoga")
        self.seance = creer_seance(self.gym, date=MARDI, debut=(9, 30), fin=(10, 30), lieu=creer_lieu("Salle 2"))
        self.marie = creer_participant(prenom="Marie", nom="Colin", telephone="06 11 22 33 44",
                                       email="marie@exemple.fr")
        self.jean = creer_participant(prenom="Jean", nom="Petit")
        for p in (self.marie, self.jean):
            inscrire_direct(p, self.seance)
        self.intervenant = intervenant_avec_lien(self.gym)
        self.client = Client()
        self.adresse = f"/pointage/{self.intervenant.jeton}/"

    def test_droit_04_seulement_les_seances_du_jour_de_ses_activites(self):
        yoga = creer_seance(self.yoga, date=MARDI, debut=(9, 0), fin=(10, 0))
        demain = creer_seance(self.gym, date=MARDI + dt.timedelta(days=1), debut=(9, 30), fin=(10, 30))
        page = self.client.get(self.adresse)
        self.assertContains(page, "Bonjour Sophie Lambert")
        self.assertContains(page, "Gym douce")
        self.assertNotContains(page, "Yoga")
        self.assertEqual((page["Referrer-Policy"], page["Cache-Control"]), ("strict-origin", "no-store"))
        pointage = self.client.get(f"{self.adresse}{self.seance.uuid}/")
        self.assertContains(pointage, "Marie Colin")
        self.assertNotContains(pointage, "06 11 22 33 44")
        self.assertNotContains(pointage, "marie@exemple.fr")
        for autre in (yoga, demain):
            self.assertContains(self.client.get(f"{self.adresse}{autre.uuid}/"),
                                "ne fait pas partie de vos séances du jour", status_code=404)

    def test_droit_05_lien_refuse_expire_revoque_desactive_ou_non_exterieur(self):
        for changement in ({"lien_valable_jusqu_au": dt.date(2026, 11, 9)}, {"actif": False},
                           {"exterieur": False}, {"pointage_empreinte": None}):
            Intervenant.objects.filter(pk=self.intervenant.pk).update(
                pointage_empreinte=jetons.empreinte(self.intervenant.jeton),
                lien_valable_jusqu_au=dt.date(2026, 12, 31), actif=True, exterieur=True)
            Intervenant.objects.filter(pk=self.intervenant.pk).update(**changement)
            self.assertContains(self.client.get(self.adresse), "Ce lien de pointage n’est plus valable",
                                status_code=404)
        self.assertEqual(self.client.get("/pointage/pas-un-jeton/").status_code, 404)

    def test_droit_06_pointage_par_le_lien(self):
        envoi = {f"etat-{self.marie.uuid}": "present", f"etat-{self.jean.uuid}": "absent"}
        recap = self.client.post(f"{self.adresse}{self.seance.uuid}/", envoi)
        self.assertContains(recap, "Valider le pointage ?")
        self.assertContains(recap, "Jean Petit")
        self.assertFalse(FeuillePointage.objects.exists())
        self.client.post(f"{self.adresse}{self.seance.uuid}/", {**envoi, "confirme": "1"})
        feuille = FeuillePointage.objects.get(seance=self.seance)
        self.assertEqual((feuille.source, feuille.valide_par_intervenant, feuille.valide_par),
                         (FeuillePointage.Source.LIEN, self.intervenant, None))
        self.assertFalse(LignePointage.objects.get(participant=self.jean).present)
        # RGP-06 : le nom de l'intervenant n'est pas écrit dans le journal, seulement son identifiant.
        evenement = Evenement.objects.get(action="pointage_valide")
        self.assertEqual(evenement.agent_libelle, "Intervenant extérieur (lien de pointage)")
        self.assertEqual(evenement.details["intervenant"], str(self.intervenant.uuid))
        fait = self.client.get(f"{self.adresse}{self.seance.uuid}/")
        self.assertContains(fait, "Pointage enregistré")
        self.assertContains(fait, "1 présent, 1 absent")
        # Rien ne remplace un pointage déjà validé.
        self.client.post(f"{self.adresse}{self.seance.uuid}/",
                         {f"etat-{self.jean.uuid}": "present", "confirme": "1"})
        self.assertFalse(LignePointage.objects.get(participant=self.jean).present)
        agent = Client()
        connecter(agent, creer_agent("agent"))
        self.assertContains(agent.get(f"/accueil/pointage/{self.seance.uuid}/"),
                            "Sophie Lambert (intervenant extérieur, lien de pointage)")

    def test_pointage_pas_encore_ouvert(self):
        plus_tard = creer_seance(self.gym, date=MARDI, debut=(14, 0), fin=(15, 0))
        self.assertContains(self.client.get(self.adresse), "Pointage à partir de 14h00")
        self.assertContains(self.client.get(f"{self.adresse}{plus_tard.uuid}/"), "Le pointage s’ouvre")

    def test_droit_08_ni_ajout_ni_fiches(self):
        page = self.client.get(f"{self.adresse}{self.seance.uuid}/")
        self.assertNotContains(page, "Ajouter")
        self.assertNotContains(page, "/participants/")
        self.assertRedirects(self.client.get("/participants/"), "/connexion/?suite=/participants/",
                             fetch_redirect_response=False)

    def test_confirmation_protegee_et_acceptee_en_https(self):
        client = Client(enforce_csrf_checks=True)
        client.get(f"{self.adresse}{self.seance.uuid}/", secure=True)
        envoi = {"csrfmiddlewaretoken": client.cookies[settings.CSRF_COOKIE_NAME].value, "confirme": "1"}
        self.assertEqual(client.post(f"{self.adresse}{self.seance.uuid}/", envoi, secure=True,
                                     HTTP_ORIGIN="null").status_code, 403)
        reponse = client.post(f"{self.adresse}{self.seance.uuid}/", envoi, secure=True,
                              HTTP_ORIGIN="https://testserver")
        self.assertEqual(reponse.status_code, 302)
        self.assertTrue(FeuillePointage.objects.filter(seance=self.seance).exists())

    def test_jeton_masque_dans_les_journaux(self):
        record = logging.LogRecord("django.request", logging.WARNING, __file__, 1, "%s: %s",
                                   ("Not Found", self.adresse), None)
        MasquerJetons().filter(record)
        self.assertEqual(record.getMessage(), "Not Found: /pointage/[masqué]/")


class LimitationDesEssais(TestCase):
    def test_compteur_separe(self):
        from core.security import ip_bloquee

        client = Client()
        for _ in range(20):
            client.get("/pointage/" + "b" * 43 + "/")
        self.assertContains(client.get("/pointage/" + "c" * 43 + "/"), "Trop d’essais", status_code=429)
        self.assertFalse(ip_bloquee("127.0.0.1"))  # connexion des agents non bloquée
        self.assertEqual(client.get("/annuler/" + "d" * 43 + "/").status_code, 404)  # pas le compteur des liens


class AdministrationDuLien(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent("administrateur"))
        self.gym = creer_activite("Gym douce")
        self.intervenant = creer_intervenant("Sophie Lambert")

    def enregistrer(self, **extra):
        donnees = {"nom": "Sophie Lambert", "exterieur": "on", "actif": "on", "email": "sophie@exemple.fr",
                   "activites_pointees": [self.gym.pk], "lien_valable_jusqu_au": "2026-12-31", **extra}
        return self.client.post(f"/administration/intervenants/{self.intervenant.uuid}/", donnees)

    def test_ecran_et_envoi_du_lien(self):
        self.assertContains(self.client.get("/administration/"), "Intervenants et liens de pointage")
        page = self.client.get(f"/administration/intervenants/{self.intervenant.uuid}/")
        self.assertContains(page, "Lien de pointage (intervenant extérieur)")
        self.assertContains(page, 'value="2027-01-10"')  # date de fin proposée : dans deux mois
        self.enregistrer()
        self.client.post(f"/administration/intervenants/{self.intervenant.uuid}/", {"action": "envoyer_lien"})
        jeton = jeton_actuel(self.intervenant)
        self.assertEqual(len(jeton), 43)
        email = EmailEnFile.objects.get(code="lien_pointage")
        self.assertEqual(email.destinataire, "sophie@exemple.fr")
        self.assertNotIn(jeton, email.corps)
        self.assertIn(f"/pointage/{jeton}/", corps_envoye(email))
        self.assertIn("Gym douce", email.corps)
        self.assertIn("31 décembre 2026", email.corps)
        self.assertTrue(Evenement.objects.filter(action="lien_pointage_envoye").exists())
        self.assertContains(self.client.get("/administration/intervenants/"), "valable jusqu’au 31/12/2026")

    def test_lien_impossible_sans_email_ni_activite(self):
        self.enregistrer(email="", activites_pointees=[])
        reponse = self.client.post(f"/administration/intervenants/{self.intervenant.uuid}/",
                                   {"action": "envoyer_lien"}, follow=True)
        self.assertContains(reponse, "Indiquez d’abord son adresse e-mail.")
        self.assertFalse(EmailEnFile.objects.exists())

    def test_rendre_inutilisable_et_changement_d_adresse(self):
        self.enregistrer()
        self.client.post(f"/administration/intervenants/{self.intervenant.uuid}/", {"action": "envoyer_lien"})
        ancien = jeton_actuel(self.intervenant)
        self.enregistrer(email="sophie.lambert@exemple.fr")
        self.assertIsNone(Intervenant.objects.get(pk=self.intervenant.pk).pointage_empreinte)
        self.assertEqual(Client().get(f"/pointage/{ancien}/").status_code, 404)
        self.client.post(f"/administration/intervenants/{self.intervenant.uuid}/", {"action": "envoyer_lien"})
        self.assertIsNotNone(jeton_actuel(self.intervenant))
        self.client.post(f"/administration/intervenants/{self.intervenant.uuid}/", {"action": "rendre_inutilisable"})
        self.assertIsNone(Intervenant.objects.get(pk=self.intervenant.pk).pointage_empreinte)
        self.assertTrue(Evenement.objects.filter(action="lien_pointage_revoque").exists())

    def test_le_lien_exige_le_droit_des_comptes(self):
        client = Client()
        connecter(client, creer_agent("gestionnaire"))  # activités et listes, pas les comptes
        page = client.get(f"/administration/intervenants/{self.intervenant.uuid}/")
        self.assertContains(page, "L’intervenant")
        self.assertNotContains(page, "Lien de pointage (intervenant extérieur)")
        reponse = client.post(f"/administration/intervenants/{self.intervenant.uuid}/", {"action": "envoyer_lien"})
        self.assertEqual(reponse.status_code, 403)
        sans_droit = Client()
        connecter(sans_droit, creer_agent("animateur"))
        self.assertEqual(sans_droit.get("/administration/intervenants/").status_code, 403)

    def test_service_refuse_un_intervenant_du_service(self):
        Intervenant.objects.filter(pk=self.intervenant.pk).update(exterieur=False, email="x@exemple.fr",
                                                                  lien_valable_jusqu_au=dt.date(2026, 12, 31))
        self.intervenant.refresh_from_db()
        self.intervenant.activites_pointees.set([self.gym])
        with self.assertRaises(lien_pointage.LienImpossible):
            lien_pointage.envoyer(None, self.intervenant)
