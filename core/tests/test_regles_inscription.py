"""Règles d'inscription, de retrait et de liste d'attente : RG-01 à RG-11 et RG-17 à RG-20.

Chaque test porte l'identifiant de la règle qu'il prouve. Heure figée : mardi 10 novembre 2026, 9 h 40.
"""

import datetime as dt

from core.models import AContacter, EmailEnFile, Evenement, Formule, Inscription, Parametres
from core.services import absences
from core.services import inscriptions as regles
from core.tests.fabriques import (
    TestAvecHeure,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
    inscrire_direct,
)

S = Inscription.Statut
JEUDI = dt.date(2026, 11, 12)


class Base(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.agent = creer_agent()
        self.gym = creer_activite("Gym douce", formules=Formule.objects.filter(nom__in=["Formule 1", "Formule 2"]))
        self.seance = creer_seance(self.gym, date=JEUDI, debut=(9, 30), fin=(10, 30), capacite=2)


class Inscription_RG01_RG05(Base):
    def test_rg01_seul_un_agent_inscrit_et_journal(self):
        p = creer_participant()
        inscription = regles.inscrire(self.agent, p, self.seance)
        self.assertEqual(inscription.statut, S.INSCRIT)
        self.assertEqual(inscription.cree_par, self.agent)
        self.assertTrue(Evenement.objects.filter(action="inscription", participant=p).exists())

    def test_rg01_adhesion_active_obligatoire_pour_l_annee_de_la_seance(self):
        sans = creer_participant(annee=None)
        with self.assertRaises(regles.Refus) as ctx:
            regles.inscrire(self.agent, sans, self.seance)
        self.assertEqual(ctx.exception.code, "adhesion")
        # Adhésion 2026 mais séance en 2027 : refus aussi.
        p = creer_participant(annee=2026)
        janvier = creer_seance(self.gym, date=dt.date(2027, 1, 7))
        with self.assertRaises(regles.Refus):
            regles.inscrire(self.agent, p, janvier)

    def test_rg01_adhesion_desactivee_ou_fiche_desactivee(self):
        p = creer_participant()
        p.adhesions.update(statut="desactivee")
        with self.assertRaises(regles.Refus):
            regles.inscrire(self.agent, p, self.seance)
        q = creer_participant(actif=False)
        with self.assertRaises(regles.Refus) as ctx:
            regles.inscrire(self.agent, q, self.seance)
        self.assertEqual(ctx.exception.code, "fiche_desactivee")

    def test_rg01_adhesion_renouvelee_reste_valable(self):
        p = creer_participant()
        p.adhesions.update(statut="renouvelee")
        self.assertEqual(regles.inscrire(self.agent, p, self.seance).statut, S.INSCRIT)

    def test_rg02_formule_non_autorisee_message_clair(self):
        p = creer_participant(formules=("UTV",))
        with self.assertRaises(regles.Refus) as ctx:
            regles.inscrire(self.agent, p, self.seance)
        self.assertEqual(ctx.exception.code, "formule")
        self.assertIn("UTV", ctx.exception.message)

    def test_rg03_capacite_jamais_depassee_liste_d_attente_a_la_suite(self):
        p1, p2, p3, p4 = (creer_participant() for _ in range(4))
        regles.inscrire(self.agent, p1, self.seance)
        regles.inscrire(self.agent, p2, self.seance)
        i3 = regles.inscrire(self.agent, p3, self.seance)
        i4 = regles.inscrire(self.agent, p4, self.seance)
        self.assertEqual((i3.statut, i3.position), (S.EN_ATTENTE, 1))
        self.assertEqual((i4.statut, i4.position), (S.EN_ATTENTE, 2))
        self.assertEqual(regles.places_occupees(self.seance), 2)

    def test_rg03_deja_inscrit(self):
        p = creer_participant()
        regles.inscrire(self.agent, p, self.seance)
        with self.assertRaises(regles.Refus) as ctx:
            regles.inscrire(self.agent, p, self.seance)
        self.assertEqual(ctx.exception.code, "deja_inscrit")

    def test_rg04_pas_deux_seances_qui_se_chevauchent(self):
        p = creer_participant()
        memo = creer_activite("Atelier mémoire")
        autre = creer_seance(memo, date=JEUDI, debut=(10, 0), fin=(11, 0))
        regles.inscrire(self.agent, p, self.seance)
        with self.assertRaises(regles.Refus) as ctx:
            regles.inscrire(self.agent, p, autre)
        self.assertEqual(ctx.exception.code, "conflit")
        # À la suite, sans chevauchement : autorisé.
        apres = creer_seance(memo, date=JEUDI, debut=(10, 30), fin=(11, 30))
        self.assertEqual(regles.inscrire(self.agent, p, apres).statut, S.INSCRIT)

    def test_rg04_seance_annulee_ne_compte_pas(self):
        p = creer_participant()
        regles.inscrire(self.agent, p, self.seance)
        self.seance.statut = "annulee"
        self.seance.save()
        autre = creer_seance(creer_activite(), date=JEUDI, debut=(9, 0), fin=(10, 0))
        self.assertEqual(regles.inscrire(self.agent, p, autre).statut, S.INSCRIT)

    def test_rg05_liste_d_attente_sur_plusieurs_seances(self):
        p = creer_participant()
        complete2 = creer_seance(self.gym, date=dt.date(2026, 11, 19), capacite=1)
        for s in (self.seance, complete2):
            for _ in range(s.capacite):
                inscrire_direct(creer_participant(), s)
        self.assertEqual(regles.inscrire(self.agent, p, self.seance).statut, S.EN_ATTENTE)
        self.assertEqual(regles.inscrire(self.agent, p, complete2).statut, S.EN_ATTENTE)

    def test_seance_commencee_ou_annulee_refusee(self):
        self.regler_heure(2026, 11, 12, 9, 45)
        with self.assertRaises(regles.Refus) as ctx:
            regles.inscrire(self.agent, creer_participant(), self.seance)
        self.assertEqual(ctx.exception.code, "seance_commencee")


class InscriptionRepetee_RG06_RG07(Base):
    def setUp(self):
        super().setUp()
        self.seances = [self.seance] + [
            creer_seance(self.gym, date=JEUDI + dt.timedelta(weeks=n), debut=(9, 30), fin=(10, 30), capacite=2)
            for n in (1, 2, 3)
        ]
        # Une séance le même jour à une autre heure, ou un autre jour : pas dans la série.
        creer_seance(self.gym, date=JEUDI + dt.timedelta(weeks=1), debut=(14, 0), fin=(15, 0))
        creer_seance(self.gym, date=dt.date(2026, 11, 13), debut=(9, 30), fin=(10, 30))

    def test_rg06_recapitulatif_puis_creation(self):
        p = creer_participant()
        complete = self.seances[2]
        inscrire_direct(creer_participant(), complete)
        inscrire_direct(creer_participant(), complete)
        conflit = creer_seance(creer_activite(), date=self.seances[3].date, debut=(10, 0), fin=(11, 0))
        inscrire_direct(p, conflit)
        prevision = regles.prevoir_serie(p, self.seance, dt.date(2026, 12, 31))
        self.assertEqual([ligne.issue for ligne in prevision], ["inscrit", "inscrit", "en_attente", "conflit"])
        self.assertFalse(Inscription.objects.filter(participant=p, seance__activite=self.gym).exists())
        serie, lignes = regles.inscrire_serie(self.agent, p, self.seance, dt.date(2026, 12, 31))
        self.assertEqual(serie.inscriptions.count(), 3)
        self.assertEqual([ligne.issue for ligne in lignes], ["inscrit", "inscrit", "en_attente", "conflit"])

    def test_rg06_jusqu_a_une_date_choisie(self):
        prevision = regles.prevoir_serie(creer_participant(), self.seance, JEUDI + dt.timedelta(weeks=1))
        self.assertEqual(len(prevision), 2)
        self.assertEqual(regles.date_fin_par_defaut(self.seance), dt.date(2026, 12, 31))

    def test_rg07_retirer_une_seule_seance_ou_toute_la_serie(self):
        p = creer_participant()
        serie, _ = regles.inscrire_serie(self.agent, p, self.seance, dt.date(2026, 12, 31))
        deuxieme = serie.inscriptions.get(seance=self.seances[1])
        regles.retirer(self.agent, deuxieme)
        self.assertEqual(serie.inscriptions.exclude(statut=S.RETIRE).count(), 3)
        troisieme = serie.inscriptions.get(seance=self.seances[2])
        retirees = regles.retirer_serie(self.agent, troisieme)
        self.assertEqual(len(retirees), 2)
        self.assertEqual(serie.inscriptions.exclude(statut=S.RETIRE).count(), 1)


class Retrait_RG08_RG11(Base):
    def test_rg08_retrait_24h_avant_justifie_d_office(self):
        p = creer_participant()
        inscription = regles.inscrire(self.agent, p, self.seance)  # séance jeudi 9 h 30, on est mardi 9 h 40
        self.assertFalse(regles.justification_requise(inscription))
        regles.retirer(self.agent, inscription)
        inscription.refresh_from_db()
        self.assertEqual(inscription.statut, S.RETIRE)
        self.assertFalse(inscription.retrait_tardif)
        self.assertTrue(inscription.retrait_justifie)
        self.assertEqual(absences.nombre_absences(p), 0)

    def test_rg08_delai_parametrable(self):
        Parametres.objects.filter(pk=1).update(delai_retrait_heures=72)
        inscription = regles.inscrire(self.agent, creer_participant(), self.seance)
        self.assertTrue(regles.justification_requise(inscription))

    def test_rg09_retrait_tardif_choix_obligatoire(self):
        inscription = regles.inscrire(self.agent, creer_participant(), self.seance)
        self.regler_heure(2026, 11, 11, 18, 0)  # 15 h 30 avant
        with self.assertRaises(regles.Refus) as ctx:
            regles.retirer(self.agent, inscription)
        self.assertEqual(ctx.exception.code, "justification_requise")

    def test_rg09_non_justifie_compte_comme_absence_justifie_non(self):
        p, q = creer_participant(), creer_participant()
        i_p = regles.inscrire(self.agent, p, self.seance)
        i_q = regles.inscrire(self.agent, q, self.seance)
        self.regler_heure(2026, 11, 11, 18, 0)
        regles.retirer(self.agent, i_p, justifie=False)
        regles.retirer(self.agent, i_q, justifie=True)
        self.assertEqual(absences.nombre_absences(p), 1)
        self.assertEqual(absences.nombre_absences(q), 0)

    def test_rg09_choix_journalise_et_modifiable(self):
        p = creer_participant()
        inscription = regles.inscrire(self.agent, p, self.seance)
        self.regler_heure(2026, 11, 11, 18, 0)
        regles.retirer(self.agent, inscription, justifie=False)
        self.assertTrue(Evenement.objects.filter(action="retrait", details__justifie=False).exists())
        regles.modifier_justification(self.agent, inscription, True)
        self.assertEqual(absences.nombre_absences(p), 0)
        self.assertTrue(Evenement.objects.filter(action="justification_modifiee").exists())

    def test_rg09_retrait_impossible_une_fois_la_seance_commencee(self):
        inscription = regles.inscrire(self.agent, creer_participant(), self.seance)
        self.regler_heure(2026, 11, 12, 9, 35)
        with self.assertRaises(regles.Refus):
            regles.retirer(self.agent, inscription, justifie=True)

    def test_rg10_motif_facultatif(self):
        inscription = regles.inscrire(self.agent, creer_participant(), self.seance)
        regles.retirer(self.agent, inscription, motif="Rendez-vous médical")
        inscription.refresh_from_db()
        self.assertEqual(inscription.motif_retrait, "Rendez-vous médical")

    def test_rg11_place_liberee_passage_automatique(self):
        a, b = creer_participant(), creer_participant()
        attente = creer_participant(email="attente@exemple.fr")
        ia = regles.inscrire(self.agent, a, self.seance)
        regles.inscrire(self.agent, b, self.seance)
        regles.inscrire(self.agent, attente, self.seance)
        regles.retirer(self.agent, ia)
        promue = Inscription.objects.get(participant=attente, seance=self.seance)
        self.assertEqual(promue.statut, S.INSCRIT)
        self.assertTrue(promue.depuis_liste_attente)
        self.assertEqual(regles.places_occupees(self.seance), 2)

    def test_retrait_de_la_liste_d_attente_renumerote(self):
        for _ in range(2):
            regles.inscrire(self.agent, creer_participant(), self.seance)
        premiers = [regles.inscrire(self.agent, creer_participant(), self.seance) for _ in range(3)]
        regles.retirer(self.agent, premiers[0])
        self.assertEqual([i.position for i in regles.liste_attente(self.seance)], [1, 2])


class ListeAttente_RG17_RG20(Base):
    def _remplir(self):
        return [regles.inscrire(self.agent, creer_participant(), self.seance) for _ in range(2)]

    def test_rg17_liste_videe_apres_la_seance_et_journalisee(self):
        self._remplir()
        p = creer_participant()
        regles.inscrire(self.agent, p, self.seance)
        self.regler_heure(2026, 11, 12, 11, 0)
        self.assertEqual(regles.cloturer_seances_passees(), 1)
        self.assertFalse(regles.liste_attente(self.seance).exists())
        self.assertTrue(Evenement.objects.filter(action="attente_videe", participant=p).exists())

    def test_rg17_seance_pas_terminee_non_videe(self):
        self._remplir()
        regles.inscrire(self.agent, creer_participant(), self.seance)
        self.regler_heure(2026, 11, 12, 10, 0)
        self.assertEqual(regles.cloturer_seances_passees(), 0)

    def test_rg18_premiere_personne_passee_si_conflit_adhesion_ou_formule(self):
        inscrits = self._remplir()
        conflit = creer_participant(email="c@exemple.fr")
        sans_adhesion = creer_participant(email="s@exemple.fr")
        mauvaise_formule = creer_participant(email="f@exemple.fr")
        bonne = creer_participant(email="b@exemple.fr")
        for p in (conflit, sans_adhesion, mauvaise_formule, bonne):
            regles.inscrire(self.agent, p, self.seance)
        # Entre-temps : conflit d'horaire, adhésion désactivée, formule changée.
        autre = creer_seance(creer_activite(), date=JEUDI, debut=(10, 0), fin=(11, 0))
        inscrire_direct(conflit, autre)
        sans_adhesion.adhesions.update(statut="desactivee")
        mauvaise_formule.adhesions.get().formules.set(Formule.objects.filter(nom="UTV"))
        regles.retirer(self.agent, inscrits[0])
        self.assertEqual(Inscription.objects.get(participant=bonne, seance=self.seance).statut, S.INSCRIT)
        # Les personnes passées restent sur la liste, renumérotées.
        self.assertEqual(
            [(i.participant, i.position) for i in regles.liste_attente(self.seance)],
            [(conflit, 1), (sans_adhesion, 2), (mauvaise_formule, 3)],
        )
        self.assertEqual(Evenement.objects.filter(action="attente_passee").count(), 3)

    def test_rg18_personne_ne_convient_place_reste_libre(self):
        inscrits = self._remplir()
        p = creer_participant()
        regles.inscrire(self.agent, p, self.seance)
        p.adhesions.update(statut="desactivee")
        regles.retirer(self.agent, inscrits[0])
        self.assertEqual(regles.places_libres(self.seance), 1)

    def test_rg19_email_avec_adresse_du_service_en_copie(self):
        Parametres.objects.filter(pk=1).update(adresse_service="seniors@exemple.fr")
        inscrits = self._remplir()
        p = creer_participant(prenom="Marie", email="marie@exemple.fr")
        regles.inscrire(self.agent, p, self.seance)
        regles.retirer(self.agent, inscrits[0])
        email = EmailEnFile.objects.get(destinataire="marie@exemple.fr")
        self.assertIn("Marie", email.corps)
        self.assertIn("Gym douce", email.sujet)
        # Le texte contient le lien personnel d'annulation : la copie au service part à part, sans le lien.
        copie = EmailEnFile.objects.get(destinataire="seniors@exemple.fr")
        self.assertEqual(copie.sujet, email.sujet)
        self.assertNotIn("/annuler/", copie.corps)

    def test_rg20_sans_email_liste_a_contacter(self):
        inscrits = self._remplir()
        p = creer_participant(email="")
        regles.inscrire(self.agent, p, self.seance)
        regles.retirer(self.agent, inscrits[0])
        ligne = AContacter.objects.get(participant=p)
        self.assertEqual(ligne.raison, "inscrit_depuis_attente")
        self.assertEqual(ligne.seance, self.seance)
        self.assertFalse(EmailEnFile.objects.exists())

    def test_rg03_deux_places_liberees_deux_promotions(self):
        inscrits = self._remplir()
        attente = [regles.inscrire(self.agent, creer_participant(), self.seance) for _ in range(3)]
        regles.retirer(self.agent, inscrits[0])
        regles.retirer(self.agent, inscrits[1])
        statuts = [Inscription.objects.get(pk=i.pk).statut for i in attente]
        self.assertEqual(statuts, [S.INSCRIT, S.INSCRIT, S.EN_ATTENTE])
        self.assertEqual(regles.liste_attente(self.seance).get().position, 1)
