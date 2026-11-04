"""Règles de droits (section 9) : chaque règle est prouvée par un test (préfixe DROIT-xx)."""

from django.test import TestCase

from core.models import DroitSecteur, Niveau
from core.permissions import Droits
from core.tests.fabriques import (
    creer_activite,
    creer_agent,
    creer_intervenant,
    creer_participant,
    creer_seance,
    ensemble,
    inscrire_direct,
)


class ProfilsPreregles(TestCase):
    def setUp(self):
        self.gym = creer_activite("Gym douce")
        self.num = creer_activite("Atelier numérique", ens=ensemble("Université du Temps de Vivre"))
        self.seance = creer_seance(self.gym)

    def test_droit_01_agent_par_defaut_tout_comme_admin(self):
        """Remarque métier : le profil Agent, utilisé par tout le service au départ, fait tout comme l'admin."""
        d = Droits(creer_agent("agent"))
        self.assertTrue(d.peut_gerer_seance(self.seance))
        self.assertTrue(d.peut_pointer(self.seance))
        self.assertTrue(d.peut_voir_statistiques())
        self.assertTrue(d.peut_gerer_referentiels())
        self.assertTrue(d.peut_gerer_parametres())
        self.assertTrue(d.peut_voir_journal())
        self.assertTrue(d.peut_gerer_comptes())
        self.assertTrue(d.peut_voir_coordonnees(creer_participant()))
        self.assertEqual([m[0] for m in d.menu()], ["accueil", "activites", "participants", "statistiques", "administration"])

    def test_droit_02_administrateur_tout(self):
        d = Droits(creer_agent("administrateur"))
        self.assertTrue(d.peut_gerer_comptes() and d.peut_gerer_donnees_personnelles() and d.peut_voir_journal())

    def test_droit_03_animateur_pointage_et_lecture_sans_coordonnees_ni_statistiques(self):
        d = Droits(creer_agent("animateur"))
        self.assertTrue(d.peut_pointer(self.seance))
        self.assertTrue(d.peut_voir_seance(self.seance))
        self.assertFalse(d.peut_gerer_seance(self.seance))
        self.assertFalse(d.peut_voir_coordonnees(creer_participant()))
        self.assertFalse(d.peut_voir_statistiques())
        self.assertFalse(d.peut_voir_participants())
        self.assertNotIn("statistiques", [m[0] for m in d.menu()])

    def test_droit_04_intervenant_seulement_ses_seances_et_pointage(self):
        agent = creer_agent("intervenant")
        interv = creer_intervenant(compte=agent)
        sienne = creer_seance(self.gym, intervenant=interv)
        autre = creer_seance(self.gym)
        d = Droits(agent)
        self.assertTrue(d.peut_pointer(sienne))
        self.assertFalse(d.peut_voir_seance(autre))
        self.assertFalse(d.peut_pointer(autre))
        self.assertFalse(d.peut_gerer_seance(sienne))
        self.assertFalse(d.peut_voir_participants())
        self.assertFalse(d.peut_voir_coordonnees(creer_participant()))
        self.assertFalse(d.peut_voir_statistiques())
        self.assertFalse(d.peut_voir_absences())
        self.assertFalse(d.peut_administrer())
        self.assertEqual([m[0] for m in d.menu()], ["accueil"])
        from core.models import Seance

        self.assertEqual(list(d.filtrer_seances(Seance.objects.all())), [sienne])

    def test_droit_05_intervenant_sans_intervenant_associe_ne_voit_rien(self):
        d = Droits(creer_agent("intervenant"))
        from core.models import Seance

        self.assertFalse(d.filtrer_seances(Seance.objects.all()).exists())

    def test_droit_06_intervenant_meme_avec_autres_cases_cochees(self):
        """« Pointage seul » l'emporte sur tout autre réglage."""
        d = Droits(creer_agent("intervenant", statistiques=True, comptes=True, participants=Niveau.MODIFICATION))
        self.assertFalse(d.peut_voir_statistiques())
        self.assertFalse(d.peut_gerer_comptes())
        self.assertFalse(d.peut_voir_participants())

    def test_droit_07_compte_desactive_aucun_droit(self):
        agent = creer_agent("administrateur")
        agent.is_active = False
        d = Droits(agent)
        self.assertFalse(d.peut_voir_seance(self.seance))
        self.assertEqual(d.menu(), [])


class DroitsParSecteur(TestCase):
    def setUp(self):
        self.mda = ensemble("Maison des Aînés")
        self.utv = ensemble("Université du Temps de Vivre")
        self.gym = creer_activite("Gym douce", ens=self.mda)
        self.memo = creer_activite("Atelier mémoire", ens=self.mda)
        self.num = creer_activite("Atelier numérique", ens=self.utv)

    def test_droit_10_niveau_general_par_defaut(self):
        d = Droits(creer_agent("agent", niveau_general=Niveau.LECTURE))
        self.assertTrue(d.peut_lire_activite(self.gym))
        self.assertFalse(d.peut_modifier_activite(self.gym))

    def test_droit_11_exception_sur_un_ensemble(self):
        agent = creer_agent("agent", niveau_general=Niveau.AUCUN)
        DroitSecteur.objects.create(agent=agent, ensemble=self.mda, niveau=Niveau.MODIFICATION)
        d = Droits(agent)
        self.assertTrue(d.peut_modifier_activite(self.gym))
        self.assertFalse(d.peut_lire_activite(self.num))
        self.assertEqual(d.activites_lisibles, {self.gym.id, self.memo.id})

    def test_droit_12_activite_prioritaire_sur_ensemble(self):
        agent = creer_agent("agent", niveau_general=Niveau.MODIFICATION)
        DroitSecteur.objects.create(agent=agent, ensemble=self.mda, niveau=Niveau.LECTURE)
        DroitSecteur.objects.create(agent=agent, activite=self.memo, niveau=Niveau.AUCUN)
        d = Droits(agent)
        self.assertEqual(d.niveau_activite(self.gym), Niveau.LECTURE)
        self.assertEqual(d.niveau_activite(self.memo), Niveau.AUCUN)
        self.assertEqual(d.niveau_activite(self.num), Niveau.MODIFICATION)

    def test_droit_13_seance_hors_secteur_invisible(self):
        agent = creer_agent("agent", niveau_general=Niveau.AUCUN)
        DroitSecteur.objects.create(agent=agent, activite=self.gym, niveau=Niveau.LECTURE)
        d = Droits(agent)
        self.assertTrue(d.peut_voir_seance(creer_seance(self.gym)))
        self.assertFalse(d.peut_voir_seance(creer_seance(self.num)))
        self.assertFalse(d.peut_gerer_seance(creer_seance(self.gym)))

    def test_droit_14_coordonnees_de_ses_secteurs(self):
        agent = creer_agent("agent", niveau_general=Niveau.AUCUN, acces_coordonnees="secteurs")
        DroitSecteur.objects.create(agent=agent, activite=self.gym, niveau=Niveau.LECTURE)
        dans = creer_participant()
        hors = creer_participant()
        inscrire_direct(dans, creer_seance(self.gym))
        inscrire_direct(hors, creer_seance(self.num))
        d = Droits(agent)
        self.assertTrue(d.peut_voir_coordonnees(dans))
        self.assertFalse(d.peut_voir_coordonnees(hors))

    def test_droit_15_coordonnees_aucune(self):
        d = Droits(creer_agent("agent", acces_coordonnees="aucune"))
        self.assertFalse(d.peut_voir_coordonnees(creer_participant()))

    def test_droit_16_pointage_exige_le_reglage(self):
        d = Droits(creer_agent("agent", peut_pointer=False))
        self.assertFalse(d.peut_pointer(creer_seance(self.gym)))

    def test_droit_17_sans_aucun_secteur_pas_d_ecran_activites_ni_statistiques(self):
        d = Droits(creer_agent("agent", niveau_general=Niveau.AUCUN))
        self.assertFalse(d.peut_voir_activites())
        self.assertFalse(d.peut_voir_statistiques())
        self.assertFalse(d.peut_creer_seances())

    def test_droit_18_reglages_administration_un_par_un(self):
        agent = creer_agent(
            "agent", comptes=False, parametres=False, journal=False, referentiels=True, donnees_personnelles=False
        )
        d = Droits(agent)
        self.assertFalse(d.peut_gerer_comptes())
        self.assertFalse(d.peut_gerer_parametres())
        self.assertFalse(d.peut_voir_journal())
        self.assertTrue(d.peut_gerer_referentiels())
        self.assertTrue(d.peut_administrer())
