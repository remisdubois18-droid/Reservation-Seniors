"""Corrections issues de la revue indépendante : règles de gestion et intégrité des données."""

import datetime as dt
from unittest import mock

from django.test import Client

from core.models import (
    AContacter,
    EmailEnFile,
    FeuillePointage,
    Formule,
    Inscription,
    LignePointage,
    Parametres,
    Participant,
)
from core.services import absences, hors_connexion, pointage, rgpd
from core.services import inscriptions as regles
from core.services import participants as services_participants
from core.services import seances as services_seances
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
MARDI = dt.date(2026, 11, 10)
JEUDI = dt.date(2026, 11, 12)


def absences_pointees(participant, n):
    for jour in range(1, n + 1):
        seance = creer_seance(creer_activite(), date=dt.date(2026, 10, jour))
        feuille = FeuillePointage.objects.create(seance=seance, valide_le=seance.fin)
        LignePointage.objects.create(feuille=feuille, participant=participant, present=False)


class SeanceCommencee(TestAvecHeure):
    """Une séance commencée ou passée ne se modifie ni ne s'annule (sinon e-mails à tort, absences incohérentes)."""

    def setUp(self):
        super().setUp()
        self.agent = creer_agent()
        self.seance = creer_seance(creer_activite(), date=MARDI, debut=(8, 0), fin=(9, 0))
        self.p = creer_participant(email="p@exemple.fr")
        inscrire_direct(self.p, self.seance)

    def test_service_refuse(self):
        with self.assertRaises(services_seances.ErreurSeance):
            services_seances.annuler(self.agent, self.seance)
        with self.assertRaises(services_seances.ErreurSeance):
            services_seances.modifier(self.agent, self.seance, dt.time(8, 0), dt.time(9, 30), None, None, 15)
        self.assertFalse(EmailEnFile.objects.exists())

    def test_adresse_directe_refusee(self):
        client = Client()
        connecter(client, self.agent)
        client.post(f"/activites/seance/{self.seance.uuid}/annuler/", {"motif": ""})
        client.post(f"/activites/seance/{self.seance.uuid}/modifier/", {
            "heure_debut": "08:00", "heure_fin": "09:30", "lieu": "", "capacite": "15", "confirme": "1"})
        self.seance.refresh_from_db()
        self.assertFalse(self.seance.annulee)
        self.assertEqual(self.seance.heure_fin, dt.time(9, 0))
        self.assertFalse(AContacter.objects.exists())


class ACompleterReservePlace(TestAvecHeure):
    """Paramètre activé : une inscription « à confirmer » ne réserve une place que s'il en reste (RG-03)."""

    def setUp(self):
        super().setUp()
        Parametres.objects.filter(pk=1).update(a_confirmer_reserve_place=True)
        self.agent = creer_agent()
        self.seance = creer_seance(creer_activite(), date=JEUDI, capacite=2)
        self.absent = creer_participant()
        absences_pointees(self.absent, 3)

    def test_capacite_jamais_depassee(self):
        inscrire_direct(creer_participant(), self.seance)
        inscrire_direct(creer_participant(), self.seance)
        inscription = regles.inscrire(self.agent, self.absent, self.seance)
        self.assertEqual(inscription.statut, S.A_CONFIRMER)
        self.assertFalse(inscription.place_reservee)
        self.assertEqual(regles.places_occupees(self.seance), 2)
        regles.confirmer(self.agent, inscription)
        inscription.refresh_from_db()
        self.assertEqual(inscription.statut, S.EN_ATTENTE)
        self.assertEqual(self.seance.inscriptions.filter(statut=S.INSCRIT).count(), 2)

    def test_place_reservee_puis_confirmee(self):
        inscription = regles.inscrire(self.agent, self.absent, self.seance)
        self.assertTrue(inscription.place_reservee)
        inscrire_direct(creer_participant(), self.seance)
        self.assertEqual(regles.places_libres(self.seance), 0)
        regles.confirmer(self.agent, inscription)
        inscription.refresh_from_db()
        self.assertEqual(inscription.statut, S.INSCRIT)
        self.assertEqual(self.seance.inscriptions.filter(statut=S.INSCRIT).count(), 2)

    def test_ajout_sur_place_d_une_personne_a_confirmer(self):
        seance = creer_seance(creer_activite(), date=MARDI, debut=(9, 30), fin=(10, 30), capacite=1)
        inscription = regles._creer(self.agent, self.absent, seance)  # à confirmer, place réservée
        self.assertTrue(inscription.place_reservee)
        pointage.ajouter_sur_place(self.agent, seance, self.absent)
        inscription.refresh_from_db()
        self.assertEqual((inscription.statut, inscription.ajoute_sur_place), (S.INSCRIT, True))
        self.assertEqual(seance.inscriptions.filter(statut=S.INSCRIT).count(), 1)


class AjoutSurPlace(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.agent = creer_agent()
        self.seance = creer_seance(creer_activite(), date=MARDI, debut=(9, 30), fin=(10, 30), capacite=1)
        self.client = Client()
        connecter(self.client, self.agent)

    def test_personne_en_attente_ajoutee_garde_le_bon_statut_d_origine(self):
        Parametres.objects.filter(pk=1).update(a_confirmer_reserve_place=False)
        p = creer_participant()
        attente = inscrire_direct(p, self.seance, statut=S.EN_ATTENTE, position=1)
        pointage.ajouter_sur_place(self.agent, self.seance, p)
        attente.refresh_from_db()
        self.assertEqual((attente.statut, attente.statut_avant_retrait), (S.RETIRE, S.EN_ATTENTE))

    def test_creation_rapide_annulee_si_la_seance_est_complete(self):
        Parametres.objects.filter(pk=1).update(creation_rapide_pointage=True)
        inscrire_direct(creer_participant(), self.seance)
        formule = self.seance.activite.formules.first()
        self.client.post(f"/accueil/pointage/{self.seance.uuid}/ajouter/",
                         {"rapide": "1", "nom": "Neuf", "prenom": "A", "formule": formule.pk})
        self.assertFalse(Participant.objects.filter(nom="Neuf").exists())

    def test_creation_rapide_sans_nom_refusee_sans_fiche(self):
        Parametres.objects.filter(pk=1).update(creation_rapide_pointage=True)
        self.client.post(f"/accueil/pointage/{self.seance.uuid}/ajouter/", {"rapide": "1", "nom": " ", "prenom": ""})
        self.assertEqual(Participant.objects.count(), 0)


class Absences(TestAvecHeure):
    def test_fiche_anonymisee_absente_de_la_liste(self):
        p = creer_participant()
        absences_pointees(p, 3)
        self.assertEqual(len(absences.personnes_au_seuil()), 1)
        rgpd.anonymiser(creer_agent(), p)
        self.assertEqual(absences.personnes_au_seuil(), [])

    def test_retrait_tardif_non_justifie_puis_venue_ne_compte_pas(self):
        agent = creer_agent()
        p = creer_participant()
        seance = creer_seance(creer_activite(), date=MARDI, debut=(9, 30), fin=(10, 30), capacite=5)
        inscrire_direct(p, seance, statut=S.RETIRE, statut_avant_retrait=S.INSCRIT, retrait_tardif=True,
                        retrait_justifie=False)
        self.assertEqual(absences.nombre_absences(p), 1)
        pointage.ajouter_sur_place(agent, seance, p)
        pointage.valider(agent, seance, {})
        self.assertEqual(absences.nombre_absences(p), 0)


class ListeAttentePrioritaire(TestAvecHeure):
    """Une place libre revient d'abord à la liste d'attente ; un obstacle levé relance le passage (RG-18)."""

    def setUp(self):
        super().setUp()
        self.agent = creer_agent()
        self.s1 = creer_seance(creer_activite("Gym"), date=JEUDI, debut=(10, 0), fin=(11, 0), capacite=1)
        self.s2 = creer_seance(creer_activite("Mémoire"), date=JEUDI, debut=(10, 0), fin=(11, 0), capacite=5)

    def test_conflit_leve_la_personne_passe_avant_un_nouveau_venu(self):
        premier = creer_participant()
        a = creer_participant(email="a@exemple.fr")
        i_premier = regles.inscrire(self.agent, premier, self.s1)
        regles.inscrire(self.agent, a, self.s1)  # en attente
        i_a_s2 = regles.inscrire(self.agent, a, self.s2)  # inscrite au même créneau ailleurs
        regles.retirer(self.agent, i_premier)  # a est passée (conflit) : la place reste libre
        self.assertEqual(regles.places_libres(self.s1), 1)
        regles.retirer(self.agent, i_a_s2)  # le conflit disparaît : a passe sur s1
        self.assertEqual(Inscription.objects.get(participant=a, seance=self.s1).statut, S.INSCRIT)

    def test_nouveau_venu_apres_la_liste_d_attente(self):
        premier = creer_participant()
        a = creer_participant(email="a@exemple.fr")
        i_premier = regles.inscrire(self.agent, premier, self.s1)
        regles.inscrire(self.agent, a, self.s1)
        a.adhesions.update(statut="desactivee")
        regles.retirer(self.agent, i_premier)  # a passée (adhésion), place libre
        a.adhesions.update(statut="active")
        b = creer_participant()
        inscription_b = regles.inscrire(self.agent, b, self.s1)  # tente d'abord la liste d'attente
        self.assertEqual(Inscription.objects.get(participant=a, seance=self.s1).statut, S.INSCRIT)
        self.assertEqual(inscription_b.statut, S.EN_ATTENTE)

    def _a_passee_pour_conflit(self):
        premier = creer_participant()
        a = creer_participant(email="a@exemple.fr")
        i_premier = regles.inscrire(self.agent, premier, self.s1)
        regles.inscrire(self.agent, a, self.s1)  # en attente
        regles.inscrire(self.agent, a, self.s2)  # inscrite au même créneau ailleurs
        regles.retirer(self.agent, i_premier)  # a est passée (conflit) : la place reste libre
        self.assertEqual(Inscription.objects.get(participant=a, seance=self.s1).statut, S.EN_ATTENTE)
        return a

    def test_annulation_de_la_seance_en_conflit_relance_les_attentes(self):
        a = self._a_passee_pour_conflit()
        services_seances.annuler(self.agent, self.s2, "Intervenant absent")
        self.assertEqual(Inscription.objects.get(participant=a, seance=self.s1).statut, S.INSCRIT)

    def test_changement_d_horaire_de_la_seance_en_conflit_relance_les_attentes(self):
        a = self._a_passee_pour_conflit()
        services_seances.modifier(self.agent, self.s2, dt.time(14, 0), dt.time(15, 0), self.s2.lieu,
                                  self.s2.intervenant, self.s2.capacite)
        self.assertEqual(Inscription.objects.get(participant=a, seance=self.s1).statut, S.INSCRIT)

    def test_renouvellement_relance_les_attentes(self):
        janvier = creer_seance(creer_activite(), date=dt.date(2027, 1, 7), capacite=1)
        occupant = creer_participant(annee=2027)
        a = creer_participant(email="a@exemple.fr")  # adhésion 2026 seulement
        i_occ = inscrire_direct(occupant, janvier)
        inscrire_direct(a, janvier, statut=S.EN_ATTENTE, position=1)
        regles.retirer(self.agent, i_occ)
        self.assertEqual(Inscription.objects.get(participant=a).statut, S.EN_ATTENTE)
        services_participants.renouveler(self.agent, a, list(Formule.objects.filter(nom="Formule 1")), 2027)
        self.assertEqual(Inscription.objects.get(participant=a).statut, S.INSCRIT)


class ConfirmationDejaTraitee(TestAvecHeure):
    def test_ne_pas_inscrire_n_annule_pas_une_inscription_confirmee(self):
        agent = creer_agent()
        p = creer_participant()
        seance = creer_seance(creer_activite(), date=JEUDI)
        inscription = inscrire_direct(p, seance)  # déjà inscrite (confirmée)
        client = Client()
        connecter(client, agent)
        client.post(f"/activites/inscription/{inscription.uuid}/confirmer/", {"decision": "refuser"})
        inscription.refresh_from_db()
        self.assertEqual(inscription.statut, S.INSCRIT)


class EnvoiHorsConnexionSimultane(TestAvecHeure):
    def test_validation_concurrente_devient_un_ecart_et_pas_une_erreur(self):
        agent = creer_agent()
        seance = creer_seance(creer_activite(), date=MARDI, debut=(9, 30), fin=(10, 30))
        p = creer_participant()
        inscrire_direct(p, seance)
        pointage.valider(creer_agent(), seance, {p.pk: True})
        feuille = FeuillePointage.objects.get()
        from core.permissions import Droits

        corps = {"id_client": "simultane0001", "seance": str(seance.uuid), "valide_le": self.maintenant.isoformat(),
                 "presences": {str(p.uuid): False}}
        with mock.patch.object(pointage, "feuille_de", side_effect=[None, feuille]):
            envoi = hors_connexion.recevoir(agent, Droits(agent), corps)
        self.assertEqual(envoi.issue, "conflit")
