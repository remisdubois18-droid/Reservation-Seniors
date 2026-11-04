"""Absences répétées (RG-21 à RG-23), année d'adhésion et renouvellement (RG-24 à RG-27), tâches planifiées."""

import datetime as dt
from io import StringIO

from django.core.management import call_command
from django.test import Client

from core.models import (
    AContacter,
    Adhesion,
    EmailEnFile,
    Evenement,
    FeuillePointage,
    Formule,
    Inscription,
    LignePointage,
    Parametres,
    Participant,
)
from core.services import absences, annee, rgpd
from core.services import inscriptions as regles
from core.services import participants as services_participants
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
    inscrire_direct,
)

S = Inscription.Statut


def absent_au_pointage(participant, seance):
    feuille, _ = FeuillePointage.objects.get_or_create(seance=seance, defaults={"valide_le": seance.fin})
    LignePointage.objects.create(feuille=feuille, participant=participant, present=False)


class AbsencesRepetees(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.agent = creer_agent()
        self.gym = creer_activite("Gym douce")
        self.memo = creer_activite("Atelier mémoire")
        self.p = creer_participant(email="p@exemple.fr")

    def _absences(self, n, activite=None, mois=10):
        for jour in range(1, n + 1):
            absent_au_pointage(self.p, creer_seance(activite or self.gym, date=dt.date(2026, mois, jour)))

    def test_rg21_toutes_activites_confondues_annee_civile(self):
        self._absences(1, self.gym)
        absent_au_pointage(self.p, creer_seance(self.memo, date=dt.date(2026, 10, 20)))
        absent_au_pointage(self.p, creer_seance(self.memo, date=dt.date(2025, 12, 20)))  # autre année : ne compte pas
        self.assertEqual(absences.nombre_absences(self.p), 2)
        self.assertFalse(absences.seuil_atteint(self.p))
        absent_au_pointage(self.p, creer_seance(self.memo, date=dt.date(2026, 10, 21)))
        self.assertTrue(absences.seuil_atteint(self.p))

    def test_rg21_retrait_tardif_non_justifie_compte_justifie_et_24h_non(self):
        tardifs = [creer_seance(self.gym, date=dt.date(2026, 10, j)) for j in (1, 2)]
        inscrire_direct(self.p, tardifs[0], statut=S.RETIRE, statut_avant_retrait=S.INSCRIT, retrait_tardif=True,
                        retrait_justifie=False)
        inscrire_direct(self.p, tardifs[1], statut=S.RETIRE, statut_avant_retrait=S.INSCRIT, retrait_tardif=True,
                        retrait_justifie=True)
        inscrire_direct(self.p, creer_seance(self.gym, date=dt.date(2026, 10, 3)), statut=S.RETIRE,
                        statut_avant_retrait=S.INSCRIT, retrait_tardif=False, retrait_justifie=True)
        self.assertEqual(absences.nombre_absences(self.p), 1)

    def test_rg21_seuil_et_periode_parametrables(self):
        self._absences(2)
        Parametres.objects.filter(pk=1).update(seuil_absences=2)
        self.assertTrue(absences.seuil_atteint(self.p))
        Parametres.objects.filter(pk=1).update(periode_absences="douze_mois")
        absent_au_pointage(self.p, creer_seance(self.memo, date=dt.date(2025, 12, 20)))
        self.assertEqual(absences.nombre_absences(self.p), 3)

    def test_rg21_liste_simple_et_detail(self):
        self._absences(3)
        personnes = absences.personnes_au_seuil()
        self.assertEqual([(x.participant, x.nombre) for x in personnes], [(self.p, 3)])
        detail = absences.detail(self.p)
        self.assertEqual(len(detail), 3)
        self.assertEqual(detail[0].seance.date, dt.date(2026, 10, 3))

    def test_rg22_nouvelles_inscriptions_a_confirmer_sans_place_ni_email(self):
        self._absences(3)
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 12), capacite=1)
        inscription = regles.inscrire(self.agent, self.p, seance)
        self.assertEqual(inscription.statut, S.A_CONFIRMER)
        self.assertEqual(regles.places_libres(seance), 1)  # ne réserve pas de place
        self.assertFalse(EmailEnFile.objects.exists())
        self.assertFalse(Evenement.objects.filter(action="relance").exists())  # aucune action envers la personne
        # Listée avec les absences répétées.
        self.assertEqual(absences.personnes_au_seuil()[0].a_confirmer, [inscription])

    def test_rg22_confirmation_par_un_agent(self):
        self._absences(3)
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 12), capacite=1)
        inscription = regles.inscrire(self.agent, self.p, seance)
        regles.confirmer(self.agent, inscription)
        inscription.refresh_from_db()
        self.assertEqual((inscription.statut, inscription.confirme_par), (S.INSCRIT, self.agent))

    def test_rg22_confirmation_si_complet_liste_d_attente(self):
        self._absences(3)
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 12), capacite=1)
        inscription = regles.inscrire(self.agent, self.p, seance)
        inscrire_direct(creer_participant(), seance)
        regles.confirmer(self.agent, inscription)
        inscription.refresh_from_db()
        self.assertEqual((inscription.statut, inscription.position), (S.EN_ATTENTE, 1))

    def test_rg22_sans_confirmation_pas_inscrite(self):
        self._absences(3)
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 12), debut=(9, 0), fin=(10, 0))
        inscription = regles.inscrire(self.agent, self.p, seance)
        self.regler_heure(2026, 11, 12, 11, 0)
        regles.cloturer_seances_passees()
        self.assertFalse(Inscription.objects.filter(pk=inscription.pk).exists())

    def test_rg22_point_ouvert_reserve_une_place_si_parametre(self):
        Parametres.objects.filter(pk=1).update(a_confirmer_reserve_place=True)
        self._absences(3)
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 12), capacite=1)
        regles.inscrire(self.agent, self.p, seance)
        self.assertEqual(regles.places_libres(seance), 0)
        self.assertEqual(regles.inscrire(self.agent, creer_participant(), seance).statut, S.EN_ATTENTE)

    def test_rg22_ecran_de_confirmation(self):
        self._absences(3)
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 12))
        inscription = regles.inscrire(self.agent, self.p, seance)
        client = Client()
        connecter(client, self.agent)
        self.assertContains(client.get(f"/activites/seance/{seance.uuid}/"), "À confirmer (absences répétées)")
        self.assertContains(client.get(f"/participants/absences-repetees/{self.p.uuid}/"), "Inscriptions à confirmer")
        client.post(f"/activites/inscription/{inscription.uuid}/confirmer/", {})
        inscription.refresh_from_db()
        self.assertEqual(inscription.statut, S.INSCRIT)

    def test_rg23_visible_de_tous_les_agents_sauf_intervenant(self):
        self._absences(3)
        for profil, attendu in (("agent", 200), ("animateur", 200), ("gestionnaire", 200), ("intervenant", 403)):
            client = Client()
            connecter(client, creer_agent(profil))
            reponse = client.get("/participants/absences-repetees/")
            self.assertEqual(reponse.status_code, attendu, profil)
            if attendu == 200:
                self.assertContains(reponse, self.p.nom_affiche)


class RenouvellementEtBascule(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.agent = creer_agent()
        self.f1 = Formule.objects.get(nom="Formule 1")

    def test_rg24_fiche_active_du_1er_janvier_au_31_decembre(self):
        p = creer_participant(annee=2026)
        seance_dec = creer_seance(creer_activite(), date=dt.date(2026, 12, 31))
        seance_jan = creer_seance(creer_activite(), date=dt.date(2027, 1, 4))
        self.assertIsNotNone(regles.adhesion_valide(p, seance_dec.date.year))
        self.assertIsNone(regles.adhesion_valide(p, seance_jan.date.year))

    def test_rg25_ecran_preparer_le_renouvellement(self):
        renouvele, reste = creer_participant(nom="Aaa"), creer_participant(nom="Bbb")
        client = Client()
        connecter(client, self.agent)
        page = client.get("/participants/renouvellement/")
        self.assertContains(page, "Le renouvellement s’ouvre le 15/12/2026")
        self.regler_heure(2026, 12, 15)
        connecter(client, self.agent)
        recap = client.post("/participants/renouvellement/", {"renouveler": [str(renouvele.uuid)]})
        self.assertContains(recap, "Enregistrer ces changements ?")
        client.post("/participants/renouvellement/", {"renouveler": [str(renouvele.uuid)], "confirme": "1"})
        self.assertEqual(renouvele.adhesions.get(annee=2026).statut, Adhesion.Statut.RENOUVELEE)
        self.assertTrue(renouvele.adhesions.filter(annee=2027).exists())
        self.assertFalse(reste.adhesions.filter(annee=2027).exists())
        # Décocher annule le renouvellement.
        client.post("/participants/renouvellement/", {"confirme": "1"})
        self.assertFalse(renouvele.adhesions.filter(annee=2027).exists())

    def test_rg26_bascule_du_1er_janvier(self):
        Parametres.objects.filter(pk=1).update(derniere_bascule_annuelle=2026)
        renouvele = creer_participant(email="r@exemple.fr")
        non_renouvele = creer_participant()
        attente = creer_participant(email="a@exemple.fr")
        services_participants.renouveler(self.agent, renouvele, [self.f1], 2027)
        services_participants.renouveler(self.agent, attente, [self.f1], 2027)
        seance = creer_seance(creer_activite(), date=dt.date(2027, 1, 7), capacite=1)
        inscrire_direct(non_renouvele, seance)
        inscrire_direct(attente, seance, statut=S.EN_ATTENTE, position=1)
        self.regler_heure(2027, 1, 1, 0, 15)
        call_command("taches_quotidiennes", stdout=StringIO())
        non_renouvele.refresh_from_db()
        renouvele.refresh_from_db()
        self.assertFalse(non_renouvele.actif)
        self.assertTrue(renouvele.actif)
        self.assertEqual(non_renouvele.adhesions.get(annee=2026).statut, Adhesion.Statut.DESACTIVEE)
        # Inscription future annulée, place libérée, la liste d'attente avance.
        self.assertEqual(Inscription.objects.get(participant=non_renouvele).statut, S.RETIRE)
        self.assertEqual(Inscription.objects.get(participant=attente).statut, S.INSCRIT)
        rapport = Evenement.objects.get(action="bascule_annuelle")
        self.assertEqual(rapport.details["fiches_desactivees"], 1)
        # Une seule fois par an.
        self.assertIsNone(annee.bascule_annuelle())
        # La fiche désactivée reste consultable.
        client = Client()
        connecter(client, self.agent)
        self.assertContains(client.get(f"/participants/fiche/{non_renouvele.uuid}/"), "Désactivée")

    def test_rg26_rattrapage_si_serveur_arrete_le_1er_janvier(self):
        Parametres.objects.filter(pk=1).update(derniere_bascule_annuelle=2026)
        p = creer_participant()
        self.regler_heure(2027, 1, 5)
        self.assertTrue(annee.bascule_due())
        annee.bascule_annuelle()
        p.refresh_from_db()
        self.assertFalse(p.actif)

    def test_premiere_installation_ne_desactive_rien(self):
        Parametres.objects.filter(pk=1).update(derniere_bascule_annuelle=None)
        p = creer_participant(annee=2025)
        self.assertTrue(annee.premiere_execution_marquee())
        self.assertFalse(annee.bascule_due())
        p.refresh_from_db()
        self.assertTrue(p.actif)

    def test_rg27_purge_inactive_tant_que_les_durees_ne_sont_pas_reglees(self):
        p = creer_participant(actif=False, desactive_le=self.maintenant - dt.timedelta(days=4000))
        sortie = StringIO()
        call_command("purger_donnees", stdout=sortie)
        self.assertIn("rien n'est supprimé", sortie.getvalue())
        p.refresh_from_db()
        self.assertEqual(p.anonymise_le, None)

    def test_rg27_purge_selon_les_durees(self):
        ancien = creer_participant(nom="Ancien", actif=False, desactive_le=self.maintenant - dt.timedelta(days=800))
        recent = creer_participant(nom="Récent", actif=False, desactive_le=self.maintenant - dt.timedelta(days=30))
        vieux = Evenement.objects.create(categorie="systeme", action="x", resume="vieux")
        Evenement.objects.filter(pk=vieux.pk).update(le=self.maintenant - dt.timedelta(days=4000))
        Parametres.objects.filter(pk=1).update(conservation_fiches_mois=24, conservation_journal_mois=60)
        rapport = annee.purger()
        ancien.refresh_from_db()
        recent.refresh_from_db()
        self.assertEqual(ancien.nom, "Anonyme")
        self.assertEqual(recent.nom, "Récent")
        self.assertEqual(rapport["evenements_supprimes"], 1)


class DroitsDesPersonnes(TestAvecHeure):
    def test_export_et_anonymisation(self):
        agent = creer_agent()
        p = creer_participant(nom="Dupont", prenom="Bernard", email="b@exemple.fr", telephone="06")
        seance = creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 12))
        regles.inscrire(agent, p, seance)
        AContacter.objects.create(participant=p, raison="seance_modifiee")
        donnees = rgpd.exporter(p)
        self.assertEqual(donnees["fiche"]["nom"], "Dupont")
        self.assertEqual(donnees["inscriptions"][0]["activite"], "Gym douce")
        rgpd.anonymiser(agent, p)
        p.refresh_from_db()
        self.assertEqual((p.nom, p.email, p.telephone), ("Anonyme", "", ""))
        self.assertFalse(AContacter.objects.filter(participant=p).exists())
        self.assertEqual(Inscription.objects.get(participant=p).statut, S.RETIRE)
        self.assertFalse(Participant.objects.filter(nom="Dupont").exists())
        self.assertFalse(Evenement.objects.filter(participant=p).exclude(details={}).exists())
