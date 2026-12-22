"""Données personnelles : effacement complet, durées de conservation réglées par le délégué à la protection des
données, journal des consultations, effacements gardés hors de la base (audit du 21/12/2026 : RGP-05, RGP-06,
RGP-07, RGP-08, RGP-12, UTI-02)."""

import datetime as dt
import os
import tempfile
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.contrib.sessions.models import Session
from django.core.management import call_command
from django.test import Client, SimpleTestCase, override_settings
from django.utils import timezone

from administration.forms import ParametresForm
from core import timeutils
from core.models import (
    Adhesion,
    Agent,
    Consultation,
    CorrectionPointage,
    Evenement,
    FeuillePointage,
    Intervenant,
    LignePointage,
    Parametres,
    Participant,
)
from core.services import comptes, conservation, effacements, lien_pointage, rgpd
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_intervenant,
    creer_participant,
    creer_seance,
    inscrire_direct,
)
from core.tests.test_relais import bash

CONSERVATION = "/administration/conservation-des-donnees/"


class FichierEffacementsTemporaire(TestAvecHeure):
    """Chaque test écrit sa propre liste des effacements."""

    def setUp(self):
        super().setUp()
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.fichier = Path(dossier.name) / "effacements.txt"
        reglage = override_settings(SENIORS_FICHIER_EFFACEMENTS=str(self.fichier))
        reglage.enable()
        self.addCleanup(reglage.disable)


# --- RGP-05 : une anonymisation qui ne laisse pas de quoi retrouver la personne ----------------------------------


class Rgp05Anonymisation(FichierEffacementsTemporaire):
    def setUp(self):
        super().setUp()
        self.agent = creer_agent("administrateur")
        self.personne = creer_participant(nom="Martin", prenom="Rose", email="rose@exemple.fr")
        self.seance = creer_seance(date=dt.date(2026, 11, 3))
        self.inscription = inscrire_direct(self.personne, self.seance)
        feuille = FeuillePointage.objects.create(seance=self.seance, valide_le=timeutils.now())
        LignePointage.objects.create(feuille=feuille, participant=self.personne, present=True)
        CorrectionPointage.objects.create(feuille=feuille, participant=self.personne, avant=False, apres=True)
        self.evenement = Evenement.objects.create(categorie="fiche", action="x", resume="Fiche modifiée",
                                                  participant=self.personne, details={"note": "texte"})
        self.consultation = Consultation.objects.create(agent=self.agent, type="fiche", participant=self.personne)

    def test_rgp05_journal_detache_adhesions_supprimees_heures_effacees(self):
        with self.captureOnCommitCallbacks(execute=True):
            rgpd.anonymiser(self.agent, self.personne)
        self.evenement.refresh_from_db()
        self.assertIsNone(self.evenement.participant)
        self.assertEqual(self.evenement.details, {})
        self.consultation.refresh_from_db()
        self.assertIsNone(self.consultation.participant)
        self.assertFalse(Adhesion.objects.filter(participant=self.personne).exists())
        self.inscription.refresh_from_db()
        locale = timezone.localtime(self.inscription.cree_le)
        self.assertEqual((locale.hour, locale.minute, locale.second, locale.microsecond), (0, 0, 0, 0))
        correction = CorrectionPointage.objects.get(participant=self.personne)
        self.assertEqual(timezone.localtime(correction.le).time(), dt.time(0, 0))
        # Gardé pour les statistiques : la présence, sans identité.
        self.assertTrue(LignePointage.objects.filter(participant=self.personne, present=True).exists())
        # Seule la ligne « Fiche anonymisée » reste reliée à la fiche anonyme.
        self.assertEqual(list(Evenement.objects.filter(participant=self.personne).values_list("action", flat=True)),
                         ["fiche_anonymisee"])

    def test_rgp05_ecran_de_confirmation_precis(self):
        Parametres.objects.filter(pk=1).update(adresse_service="service@exemple.fr")
        client = Client()
        connecter(client, self.agent)
        page = client.post(f"/administration/donnees-personnelles/{self.personne.uuid}/", {"action": "anonymiser"})
        self.assertContains(page, "les adhésions (années et formules)")
        self.assertContains(page, "l’heure exacte des inscriptions et des pointages : seule la date reste")
        self.assertContains(page, f"Une fiche « Anonyme #{self.personne.pk} »")
        self.assertContains(page, "service@exemple.fr")


# --- RGP-06 : durées pour le journal, les comptes, les intervenants et les sessions ---------------------------------


class Rgp06Conservation(FichierEffacementsTemporaire):
    def test_rgp06_rien_n_est_supprime_tant_que_le_dpo_n_a_rien_regle(self):
        ancien = creer_agent("agent", nom="Ancien Collègue")
        comptes.activer(creer_agent("administrateur"), ancien, False)
        intervenant = creer_intervenant(actif=False, desactive_le=timeutils.now() - dt.timedelta(days=3000))
        Agent.objects.filter(pk=ancien.pk).update(desactive_le=timeutils.now() - dt.timedelta(days=3000))
        conservation.appliquer()
        self.assertTrue(Agent.objects.filter(pk=ancien.pk).exists())
        self.assertTrue(Intervenant.objects.filter(pk=intervenant.pk).exists())

    def test_rgp06_comptes_desactives_supprimes_nom_garde_au_journal(self):
        admin = creer_agent("administrateur")
        ancien = creer_agent("agent", nom="Ancien Collègue")
        comptes.activer(admin, ancien, False)
        ancien.refresh_from_db()
        self.assertEqual(ancien.desactive_le, timeutils.now())
        Evenement.objects.create(agent=ancien, agent_libelle="Ancien Collègue", categorie="fiche", action="x",
                                 resume="Fiche créée")
        # Horloge figée des tests : la ligne du journal est datée comme la désactivation.
        Evenement.objects.filter(action="compte_desactive").update(le=timeutils.now())
        Parametres.objects.filter(pk=1).update(conservation_comptes_desactives_mois=6)
        conservation.appliquer()
        self.assertTrue(Agent.objects.filter(pk=ancien.pk).exists())  # désactivé aujourd'hui : gardé
        self.regler_heure(2027, 6, 1)
        rapport = conservation.appliquer()
        self.assertEqual(rapport["comptes"], 1)
        self.assertFalse(Agent.objects.filter(pk=ancien.pk).exists())
        self.assertTrue(Evenement.objects.filter(agent_libelle="Ancien Collègue", resume="Fiche créée").exists())
        desactivation = Evenement.objects.get(action="compte_desactive")
        self.assertEqual(desactivation.cible_libelle, "Ancien Collègue")
        client = Client()
        connecter(client, admin)
        self.assertContains(client.get("/administration/journal/"), "compte : Ancien Collègue (supprimé)")

    def test_rgp06_reactivation_remet_le_compteur_a_zero(self):
        admin = creer_agent("administrateur")
        ancien = creer_agent("agent")
        comptes.activer(admin, ancien, False)
        comptes.activer(admin, ancien, True)
        ancien.refresh_from_db()
        self.assertIsNone(ancien.desactive_le)

    def test_rgp06_intervenants_desactives_supprimes_sauf_seance_a_venir(self):
        Parametres.objects.filter(pk=1).update(conservation_intervenants_inactifs_mois=12)
        ancien = timeutils.now() - dt.timedelta(days=400)
        parti = creer_intervenant(actif=False, desactive_le=ancien)
        attendu = creer_intervenant(actif=False, desactive_le=ancien)
        creer_seance(date=dt.date(2026, 12, 1), intervenant=attendu)
        recent = creer_intervenant(actif=False, desactive_le=timeutils.now())
        rapport = conservation.appliquer()
        self.assertEqual(rapport["intervenants"], 1)
        self.assertFalse(Intervenant.objects.filter(pk=parti.pk).exists())
        self.assertTrue(Intervenant.objects.filter(pk__in=[attendu.pk, recent.pk]).count() == 2)

    def test_rgp06_desactivation_d_un_intervenant_datee(self):
        intervenant = creer_intervenant(nom="Paul Prestataire")
        client = Client()
        connecter(client, creer_agent("administrateur"))
        client.post(f"/administration/intervenants/{intervenant.uuid}/", {"nom": "Paul Prestataire"})
        intervenant.refresh_from_db()
        self.assertFalse(intervenant.actif)
        self.assertEqual(intervenant.desactive_le, timeutils.now())
        evenement = Evenement.objects.get(action="intervenant_modifie")
        self.assertNotIn("Paul", evenement.resume)
        self.assertNotIn("Paul", str(evenement.details))

    def test_rgp06_journal_et_consultations_purges_apres_leur_duree(self):
        vieux = timeutils.now() - dt.timedelta(days=200)
        evenement = Evenement.objects.create(categorie="fiche", action="x", resume="Vieille action")
        consultation = Consultation.objects.create(type="liste", nombre=3)
        Evenement.objects.filter(pk=evenement.pk).update(le=vieux)
        Consultation.objects.filter(pk=consultation.pk).update(le=vieux)
        conservation.appliquer()
        self.assertTrue(Consultation.objects.filter(pk=consultation.pk).exists())
        Parametres.objects.filter(pk=1).update(conservation_journal_mois=6, conservation_consultations_mois=6)
        rapport = conservation.appliquer()
        self.assertEqual(rapport["consultations_supprimees"], 1)
        self.assertFalse(Evenement.objects.filter(pk=evenement.pk).exists())
        self.assertFalse(Consultation.objects.filter(pk=consultation.pk).exists())

    def test_rgp06_compte_reactive_puis_desactive_par_une_ancienne_version_garde(self):
        admin = creer_agent("administrateur")
        ancien = creer_agent("agent")
        Parametres.objects.filter(pk=1).update(conservation_comptes_desactives_mois=6)
        # Date de désactivation périmée (ancienne version remise en service), mais désactivation récente au journal.
        Agent.objects.filter(pk=ancien.pk).update(is_active=False,
                                                  desactive_le=timeutils.now() - dt.timedelta(days=400))
        Evenement.objects.create(agent=admin, categorie="compte", action="compte_desactive", resume="Compte désactivé",
                                 cible_agent=ancien)
        self.assertEqual(conservation.appliquer()["comptes"], 0)

    def test_rgp06_intervenant_par_defaut_d_une_activite_active_garde(self):
        Parametres.objects.filter(pk=1).update(conservation_intervenants_inactifs_mois=12)
        intervenant = creer_intervenant(actif=False, desactive_le=timeutils.now() - dt.timedelta(days=400))
        creer_activite(intervenant_defaut=intervenant)
        self.assertEqual(conservation.appliquer()["intervenants"], 0)

    def test_rgp06_pas_de_nom_d_intervenant_dans_les_changements_de_seance(self):
        from core.services import seances

        ancien, nouveau = creer_intervenant(nom="Paul Prestataire"), creer_intervenant(nom="Pia Prestataire")
        seance = creer_seance(date=dt.date(2026, 11, 20), intervenant=ancien)
        seances.modifier(creer_agent("administrateur"), seance, seance.heure_debut, seance.heure_fin, seance.lieu,
                         nouveau, seance.capacite)
        evenement = Evenement.objects.get(action="seance_modifiee")
        self.assertEqual(evenement.details["changements"], ["Intervenant changé"])

    def test_rgp06_anciennes_lignes_du_journal_sans_nom_d_intervenant(self):
        import importlib

        from django.apps import apps

        migration = importlib.import_module("core.migrations.0042_conservation_dpo_et_consultations")
        paul = creer_intervenant(nom="Paul Prestataire")
        Evenement.objects.create(categorie="compte", action="lien_pointage_envoye",
                                 resume="Lien de pointage envoyé à l’intervenant extérieur Paul Prestataire")
        Evenement.objects.create(categorie="compte", action="lien_pointage_revoque",
                                 resume="Lien de pointage de l’intervenant extérieur Paul Prestataire rendu "
                                        "inutilisable (adresse e-mail changée)")
        Evenement.objects.create(categorie="parametres", action="intervenant_modifie",
                                 resume="Intervenant « Paul Prestataire » modifié", details={"nom": "Paul P"})
        Evenement.objects.create(categorie="pointage", action="pointage_valide", resume="Pointage validé",
                                 agent_libelle="Paul Prestataire (lien de pointage)", details={"absents": []})
        migration.sans_nom_d_intervenant(apps, None)
        for e in Evenement.objects.all():
            self.assertNotIn("Paul", e.resume + e.agent_libelle + str(e.details))
            self.assertEqual(e.details.get("intervenant"), str(paul.uuid))
        self.assertTrue(Evenement.objects.filter(
            resume="Lien de pointage d’un intervenant extérieur rendu inutilisable (adresse e-mail changée)").exists())

    def test_rgp06_dpo_ne_voit_pas_les_ecarts_de_pointage(self):
        from core.models import EnvoiHorsConnexion

        EnvoiHorsConnexion.objects.create(identifiant_client="x", seance=creer_seance(),
                                          valide_sur_appareil_le=timeutils.now(),
                                          issue=EnvoiHorsConnexion.Issue.CONFLIT)
        for profil, voit in (("dpo", False), ("administrateur", True)):
            client = Client()
            connecter(client, creer_agent(profil))
            page = client.get("/administration/")
            with self.subTest(profil=profil):
                (self.assertContains if voit else self.assertNotContains)(
                    page, "Régler les écarts de pointage hors connexion")

    def test_rgp06_sessions_expirees_supprimees_la_nuit(self):
        Session.objects.create(session_key="a" * 32, session_data="",
                               expire_date=timezone.now() - dt.timedelta(days=1))
        call_command("taches_quotidiennes", stdout=StringIO())
        self.assertFalse(Session.objects.filter(session_key="a" * 32).exists())

    def test_rgp06_nom_de_l_intervenant_absent_du_texte_du_journal(self):
        activite = creer_activite()
        intervenant = creer_intervenant(nom="Paul Prestataire", email="paul@exemple.fr",
                                        lien_valable_jusqu_au=dt.date(2026, 12, 31))
        intervenant.activites_pointees.add(activite)
        admin = creer_agent("administrateur")
        lien_pointage.envoyer(admin, intervenant)
        lien_pointage.rendre_inutilisable(admin, intervenant)
        for evenement in Evenement.objects.filter(action__startswith="lien_pointage"):
            self.assertNotIn("Paul", evenement.resume)
            self.assertEqual(evenement.details["intervenant"], str(intervenant.uuid))
        client = Client()
        connecter(client, admin)
        self.assertContains(client.get("/administration/journal/"), "intervenant : Paul Prestataire")

    def test_rgp06_rappel_aux_seuls_comptes_qui_ont_les_donnees_personnelles(self):
        for profil, rappel in (("administrateur", True), ("dpo", True), ("agent", False)):
            client = Client()
            connecter(client, creer_agent(profil))
            page = client.get("/administration/")
            with self.subTest(profil=profil):
                if rappel:
                    self.assertContains(page, "Durées de conservation pas encore renseignées")
                else:
                    self.assertNotContains(page, "Durées de conservation pas encore renseignées")
        Parametres.objects.filter(pk=1).update(
            conservation_participants_minimum_mois=12, conservation_journal_mois=12,
            conservation_consultations_mois=12, conservation_comptes_desactives_mois=12,
            conservation_intervenants_inactifs_mois=12)
        client = Client()
        connecter(client, creer_agent("dpo"))
        self.assertNotContains(client.get("/administration/"), "Durées de conservation pas encore renseignées")


# --- RGP-07 et UTI-02 : conservation réservée au droit « Données personnelles », baisse confirmée --------------------


class Rgp07ReglagesDuDpo(TestAvecHeure):
    def test_rgp07_agent_ne_change_ni_la_duree_ni_le_texte(self):
        client = Client()
        connecter(client, creer_agent("agent"))  # droit « Paramètres », sans « Données personnelles »
        self.assertEqual(client.get(CONSERVATION).status_code, 403)
        reponse = client.post(CONSERVATION, {"conservation_participants_mois": "1", "confirme": "1",
                                             "mention_information": "Autre texte"})
        self.assertEqual(reponse.status_code, 403)
        donnees = {champ: getattr(Parametres.charger(), champ) or "" for champ in ParametresForm.Meta.fields}
        donnees.update(conservation_participants_mois="1", mention_information="Autre texte",
                       conservation_journal_mois="1")
        client.post("/administration/parametres/", {k: v for k, v in donnees.items() if v is not False})
        parametres = Parametres.charger()
        self.assertEqual(parametres.conservation_participants_mois, 24)
        self.assertIsNone(parametres.conservation_journal_mois)
        self.assertNotEqual(parametres.mention_information, "Autre texte")

    def test_rgp07_dpo_regle_durees_et_texte(self):
        client = Client()
        connecter(client, creer_agent("dpo"))
        self.assertContains(client.get("/administration/"), "Régler la conservation des données")
        client.post(CONSERVATION, {
            "conservation_participants_mois": "24", "conservation_participants_minimum_mois": "12",
            "conservation_journal_mois": "12", "conservation_consultations_mois": "12",
            "conservation_comptes_desactives_mois": "6", "conservation_intervenants_inactifs_mois": "6",
            "mention_information": "Combien de temps ?\nDonnées conservées 24 mois après la date.", "confirme": "1",
        })
        parametres = Parametres.charger()
        self.assertEqual((parametres.conservation_journal_mois, parametres.conservation_comptes_desactives_mois),
                         (12, 6))
        self.assertTrue(Evenement.objects.filter(action="conservation_modifiee", categorie="rgpd").exists())

    def test_rgp07_page_publique_suit_la_duree_reglee(self):
        Parametres.objects.filter(pk=1).update(conservation_participants_mois=36)
        page = Client().get("/vos-donnees/")
        self.assertContains(page, "conservées 36 mois après la date")
        self.assertNotContains(page, "24 mois")
        Parametres.objects.filter(pk=1).update(mention_information="Qui ?\nLe service.")
        self.assertContains(Client().get("/vos-donnees/"), "sont conservées 36 mois après la date")

    def test_uti02_minimum_fixe_par_le_dpo(self):
        Parametres.objects.filter(pk=1).update(conservation_participants_minimum_mois=24)
        client = Client()
        connecter(client, creer_agent("administrateur"))
        page = client.post(CONSERVATION, {"conservation_participants_mois": "2", "confirme": "1",
                                          "conservation_participants_minimum_mois": "24",
                                          "mention_information": Parametres.charger().mention_information})
        self.assertContains(page, "ne peut pas être plus courte que le minimum fixé (24 mois)")
        self.assertEqual(Parametres.charger().conservation_participants_mois, 24)

    def test_uti02_hausse_enregistree_sans_confirmation(self):
        client = Client()
        connecter(client, creer_agent("administrateur"))
        client.post(CONSERVATION, {"conservation_participants_mois": "36",
                                   "mention_information": Parametres.charger().mention_information})
        self.assertEqual(Parametres.charger().conservation_participants_mois, 36)

    def test_uti02_nouvelle_duree_du_journal_confirmee_si_elle_supprime(self):
        evenement = Evenement.objects.create(categorie="fiche", action="x", resume="Vieille action")
        Evenement.objects.filter(pk=evenement.pk).update(le=timeutils.now() - dt.timedelta(days=400))
        client = Client()
        connecter(client, creer_agent("administrateur"))
        donnees = {"conservation_participants_mois": "24", "conservation_journal_mois": "12",
                   "mention_information": Parametres.charger().mention_information}
        page = client.post(CONSERVATION, donnees)
        self.assertContains(page, "1 ligne(s) du journal des actions seront supprimées")
        self.assertIsNone(Parametres.charger().conservation_journal_mois)


    def test_uti02_confirmation_redemandee_si_la_duree_change_entre_temps(self):
        inscrire_direct(creer_participant(), creer_seance(date=dt.date(2025, 6, 1)))
        client = Client()
        connecter(client, creer_agent("administrateur"))
        texte = Parametres.charger().mention_information
        page = client.post(CONSERVATION, {"conservation_participants_mois": "20", "mention_information": texte})
        cle = page.context["cle_confirmation"]
        # Confirmation montrée pour 20 mois, mais 1 mois envoyé avec elle : rien n'est enregistré, nouveaux chiffres.
        page = client.post(CONSERVATION, {"conservation_participants_mois": "1", "mention_information": texte,
                                          "confirme": cle})
        self.assertContains(page, "1 séance(s) perdront les noms des personnes")
        self.assertEqual(Parametres.charger().conservation_participants_mois, 24)

    def test_uti02_minimum_pas_retire_en_meme_temps_que_la_baisse(self):
        Parametres.objects.filter(pk=1).update(conservation_participants_minimum_mois=24)
        client = Client()
        connecter(client, creer_agent("administrateur"))
        texte = Parametres.charger().mention_information
        page = client.post(CONSERVATION, {"conservation_participants_mois": "1",
                                          "conservation_participants_minimum_mois": "", "mention_information": texte})
        self.assertContains(page, "Baissez d’abord le minimum et enregistrez, puis baissez la durée.")
        self.assertEqual(Parametres.charger().conservation_participants_minimum_mois, 24)
        # En deux temps, c'est possible (choix délibéré du délégué à la protection des données).
        client.post(CONSERVATION, {"conservation_participants_mois": "24",
                                   "conservation_participants_minimum_mois": "", "mention_information": texte})
        self.assertIsNone(Parametres.charger().conservation_participants_minimum_mois)

    def test_rgp07_seule_la_phrase_des_inscriptions_suit_la_duree(self):
        Parametres.objects.filter(pk=1).update(
            conservation_participants_mois=36,
            mention_information="Combien de temps ?\nLe journal des connexions est conservé 12 mois.\n"
                                "Les inscriptions sont conservées 24 mois.\nVos droits ?\nConservation : 3 mois.")
        page = Client().get("/vos-donnees/")
        self.assertContains(page, "conservé 12 mois")
        self.assertContains(page, "Les inscriptions sont conservées 36 mois.")
        self.assertContains(page, "Conservation : 3 mois.")
        self.assertContains(page, "Combien de temps ?", count=1)


# --- RGP-08 : journal des consultations, lisible par le DPO ---------------------------------------------------------


class Rgp08Consultations(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.agent = creer_agent("agent", nom="Agathe Agent")
        self.personne = creer_participant(nom="Martin", prenom="Rose", telephone="0601020304")
        self.client = Client()
        connecter(self.client, self.agent)

    def test_rgp08_ouvrir_une_fiche_est_trace_sans_la_donnee(self):
        self.client.get(f"/participants/fiche/{self.personne.uuid}/")
        consultation = Consultation.objects.get(type=Consultation.Type.FICHE)
        self.assertEqual((consultation.agent, consultation.participant, consultation.agent_libelle),
                         (self.agent, self.personne, "Agathe Agent"))
        self.assertNotIn("0601020304", str(consultation.__dict__))

    def test_rgp08_liste_modification_et_pages_rgpd_tracees(self):
        self.client.get("/participants/")
        self.assertEqual(Consultation.objects.get(type=Consultation.Type.LISTE).nombre, 1)
        self.client.get(f"/participants/fiche/{self.personne.uuid}/modifier/")
        self.assertTrue(Consultation.objects.filter(type=Consultation.Type.MODIFICATION).exists())
        dpo = Client()
        connecter(dpo, creer_agent("dpo"))
        dpo.get("/administration/donnees-personnelles/")
        dpo.get(f"/administration/donnees-personnelles/{self.personne.uuid}/")
        dpo.post(f"/administration/donnees-personnelles/{self.personne.uuid}/", {"action": "fichier"})
        for type_ in (Consultation.Type.RGPD_RECHERCHE, Consultation.Type.RGPD_FICHE, Consultation.Type.EXPORT):
            self.assertTrue(Consultation.objects.filter(type=type_).exists(), type_)

    def test_rgp08_rien_pour_une_requete_head(self):
        self.client.head(f"/participants/fiche/{self.personne.uuid}/")
        self.assertFalse(Consultation.objects.exists())

    def test_rgp08_dpo_lit_les_consultations_et_le_journal_des_donnees_personnelles(self):
        self.client.get(f"/participants/fiche/{self.personne.uuid}/")
        Evenement.objects.create(categorie="rgpd", action="fiche_exportee", resume="Export des données")
        Evenement.objects.create(categorie="fiche", action="fiche_modifiee", resume="Fiche modifiée en secret")
        dpo = Client()
        connecter(dpo, creer_agent("dpo"))
        page = dpo.get(f"/administration/consultations/?personne={self.personne.uuid}")
        self.assertContains(page, "Agathe Agent")
        self.assertContains(page, "Fiche d’un participant")
        journal = dpo.get("/administration/journal/")
        self.assertContains(journal, "Export des données")
        self.assertNotContains(journal, "Fiche modifiée en secret")
        self.assertNotContains(dpo.get("/administration/journal/?categorie=fiche"), "Fiche modifiée en secret")

    def test_rgp08_absences_d_une_personne_tracees(self):
        self.client.get(f"/participants/absences-repetees/{self.personne.uuid}/")
        self.assertTrue(Consultation.objects.filter(type=Consultation.Type.ABSENCES, participant=self.personne)
                        .exists())

    def test_rgp08_une_version_anterieure_peut_supprimer_une_fiche_consultee(self):
        from django.db import connection

        self.client.get(f"/participants/fiche/{self.personne.uuid}/")
        consultation = Consultation.objects.get()
        with connection.cursor() as curseur:  # ce que ferait une version qui ne connaît pas cette table
            curseur.execute("DELETE FROM core_adhesion_formules WHERE adhesion_id IN "
                            "(SELECT id FROM core_adhesion WHERE participant_id = %s)", [self.personne.pk])
            curseur.execute("DELETE FROM core_adhesion WHERE participant_id = %s", [self.personne.pk])
            curseur.execute("DELETE FROM core_participant WHERE id = %s", [self.personne.pk])
            curseur.execute("SET CONSTRAINTS ALL IMMEDIATE")
        consultation.refresh_from_db()
        self.assertIsNone(consultation.participant_id)

    def test_rgp08_dates_extremes_sans_erreur(self):
        dpo = Client()
        connecter(dpo, creer_agent("dpo"))
        for adresse in ("/administration/consultations/", "/administration/journal/"):
            page = dpo.get(adresse, {"debut": "0001-01-01", "fin": "9999-12-31"})
            self.assertContains(page, "Indiquez une date entre 2000 et 2100.")

    def test_rgp08_consultations_refusees_sans_le_droit_donnees_personnelles(self):
        self.assertEqual(self.client.get("/administration/consultations/").status_code, 403)


# --- RGP-12 : une copie restaurée ne fait pas revenir une personne anonymisée ---------------------------------------


class Rgp12Restauration(FichierEffacementsTemporaire):
    def test_rgp12_identifiant_note_hors_base_puis_reapplique(self):
        agent = creer_agent("administrateur")
        personne = creer_participant(nom="Martin", prenom="Rose", email="rose@exemple.fr")
        with self.captureOnCommitCallbacks(execute=True):
            rgpd.anonymiser(agent, personne)
        self.assertEqual(self.fichier.read_text(encoding="utf-8"), f"{personne.uuid}\n")
        # Restauration d'une copie faite avant l'anonymisation : la fiche revient en clair.
        Participant.objects.filter(pk=personne.pk).update(nom="Martin", prenom="Rose", email="rose@exemple.fr",
                                                          anonymise_le=None, actif=True)
        sortie = StringIO()
        call_command("reappliquer_effacements", stdout=sortie)
        personne.refresh_from_db()
        self.assertEqual((personne.nom, personne.email), ("Anonyme", ""))
        self.assertIsNotNone(personne.anonymise_le)
        self.assertIn("1 anonymisée(s) de nouveau", sortie.getvalue())
        # Relancée : rien ne change, rien n'est ajouté deux fois.
        call_command("reappliquer_effacements", stdout=StringIO())
        self.assertEqual(self.fichier.read_text(encoding="utf-8"), f"{personne.uuid}\n")

    def test_rgp12_anonymisation_annulee_jamais_notee(self):
        personne = creer_participant()
        with self.captureOnCommitCallbacks(execute=False) as rappels:
            rgpd.anonymiser(None, personne)
        self.assertFalse(self.fichier.exists())  # écrit seulement après l'enregistrement en base
        self.assertEqual(len(rappels), 1)

    def test_rgp12_rattrapage_de_nuit(self):
        personne = creer_participant()
        Participant.objects.filter(pk=personne.pk).update(anonymise_le=timeutils.now())
        call_command("taches_quotidiennes", stdout=StringIO())
        self.assertEqual(effacements.lire(self.fichier), {str(personne.uuid)})

    def test_rgp12_lignes_illisibles_ignorees(self):
        personne = creer_participant()
        self.fichier.write_text(f"pas un identifiant\n{personne.uuid}\n\n", encoding="utf-8")
        self.assertEqual(effacements.rejouer(), 1)


class Rgp12Scripts(SimpleTestCase):
    """La restauration réapplique les effacements AVANT de redémarrer l'application ; le fichier est au même endroit
    pour l'application (réglage) et pour les scripts (commun.sh), dans le dossier d'état des services."""

    def lire(self, chemin):
        return (Path(settings.BASE_DIR) / chemin).read_text(encoding="utf-8")

    def test_rgp12_restauration_reapplique_avant_le_redemarrage(self):
        texte = self.lire("scripts/restore.sh")
        self.assertLess(texte.index("\ngerer migrate"), texte.index("\ngerer reappliquer_effacements"))
        self.assertLess(texte.index("\ngerer reappliquer_effacements"), texte.index("\nsystemctl start"))
        retour = self.lire("deploy/rollback.sh")
        appel = retour.index("then reappliquer_effacements; fi")
        self.assertLess(retour.index('activer_version "$VERSION_CIBLE"'), appel)
        self.assertLess(appel, retour.index("systemctl restart seniors.service"))

    def test_rgp12_meme_fichier_pour_l_application_et_les_scripts(self):
        self.assertEqual(bash('printf %s "$SENIORS_EFFACEMENTS"'), "/var/lib/seniors-effacements/effacements.txt")
        self.assertIn('"/var/lib/seniors-effacements/effacements.txt" if IS_PRODUCTION_LIKE', self.lire("seniors/settings.py"))
        for unite in ("seniors.service", "seniors-quotidien.service"):
            self.assertIn("StateDirectory=seniors-effacements\nStateDirectoryMode=0700\n",
                          self.lire(f"deploy/systemd/{unite}"))

    def test_rgp12_echec_de_la_reapplication_arrete_la_restauration(self):
        with tempfile.TemporaryDirectory() as dossier:
            Path(dossier, "core/management/commands").mkdir(parents=True)
            Path(dossier, "core/management/commands/reappliquer_effacements.py").touch()
            with self.assertRaises(AssertionError):
                bash('gerer() { return 1; }; SENIORS_DOSSIER_GESTION="$1" reappliquer_effacements', dossier)
            sortie = bash('gerer() { echo "lancé : $*"; }; SENIORS_DOSSIER_GESTION="$1" reappliquer_effacements',
                          dossier)
            self.assertEqual(sortie, "lancé : reappliquer_effacements\n")
            # Version qui ne connaît pas la commande : rien à refaire si la liste est vide ; sinon, arrêt.
            liste = Path(dossier, "effacements.txt")
            self.assertEqual(bash('gerer() { echo lancé; }; SENIORS_EFFACEMENTS="$1" '
                                  'SENIORS_DOSSIER_GESTION=/nulle-part reappliquer_effacements', str(liste)), "")
            liste.write_text("6f1c4c3e-6a51-4cf4-9a43-5c2c1f0f2a10\n", encoding="utf-8")
            with self.assertRaises(AssertionError):
                bash('gerer() { echo lancé; }; SENIORS_EFFACEMENTS="$1" SENIORS_DOSSIER_GESTION=/nulle-part '
                     'reappliquer_effacements', str(liste))

    def test_retour_avec_la_base_fiches_deja_anonymisees_avant_la_mise_a_jour(self):
        # Seules comptent les fiches anonymisées depuis la copie d'avant la mise à jour : les autres le sont aussi dedans.
        avant, apres = "6f1c4c3e-6a51-4cf4-9a43-5c2c1f0f2a10", "0b9d3f58-0d0a-4f0e-8d57-3c1f7a0c9e11"
        script = ('SENIORS_RACINE="$1"; SENIORS_EFFACEMENTS="$1/liste"; SENIORS_EFFACEMENTS_AVANT_MAJ="$1/avant"; '
                  'runuser() { [[ ! -e "$SENIORS_RACINE/panne" ]] && cat "$SENIORS_RACINE/base"; }; '
                  'effacements_depuis_la_maj && echo refus || echo permis')
        with tempfile.TemporaryDirectory() as racine:
            def ecrire(nom, texte, age=0):
                chemin = Path(racine, nom)
                chemin.write_text(texte, encoding="utf-8")
                os.utime(chemin, (1_800_000_000 - age,) * 2)

            def resultat():
                return bash(script, racine).strip()

            ecrire("copie", "x")
            ecrire(".derniere-sauvegarde-avant-maj", str(Path(racine, "copie")))
            ecrire("base", f"{avant}\n")
            self.assertEqual(resultat(), "refus")  # pas de liste d'avant : toute fiche compte, même pas encore notée
            ecrire("liste", f"{avant}\n")
            self.assertEqual(resultat(), "refus")
            ecrire("avant", f"{avant}\n", age=5)
            self.assertEqual(resultat(), "permis")
            ecrire("liste", f"{avant}\n{apres}\n")
            self.assertEqual(resultat(), "refus")  # demande d'effacement depuis la mise à jour
            ecrire("liste", "")
            ecrire("base", f"{avant}\n{apres}\n")
            self.assertEqual(resultat(), "refus")  # pas encore notée hors de la base
            ecrire("avant", "", age=5)
            ecrire("base", "")
            self.assertEqual(resultat(), "permis")
            ecrire("base", f"{apres}\n")
            self.assertEqual(resultat(), "refus")
            ecrire("avant", f"{apres}\n", age=-5)
            ecrire("liste", f"{apres}\n")
            self.assertEqual(resultat(), "refus")  # liste plus récente que la copie : elle ne la décrit pas
            ecrire("avant", f"{apres}\n", age=5)
            ecrire("panne", "")
            self.assertEqual(resultat(), "refus")  # base illisible : prudence

    def test_liste_des_effacements_completee_avant_de_remplacer_la_base(self):
        script = ('SENIORS_EFFACEMENTS="$1/dossier/liste"; install() { [[ "$1" == -d ]] && mkdir "${@: -1}" || touch '
                  '"${@: -1}"; }; runuser() { cat "$BASE"; }; BASE="$1/base"; '
                  'completer_liste_effacements && cat "$SENIORS_EFFACEMENTS" || echo échec')
        with tempfile.TemporaryDirectory() as racine:
            self.assertEqual(bash(script, racine), "échec\n")  # base illisible
            Path(racine, "base").write_text("a\nb\n", encoding="utf-8")
            self.assertEqual(bash(script, racine), "a\nb\n")
            Path(racine, "base").write_text("b\nc\n", encoding="utf-8")
            self.assertEqual(bash(script, racine), "a\nb\nc\n")

    def test_rgp12_retour_arriere_avec_la_base_refuse_vers_une_version_trop_ancienne(self):
        texte = self.lire("deploy/rollback.sh")
        self.assertLess(texte.index("sait_reappliquer_effacements"), texte.index('confirmer "Continuer ?"'))
