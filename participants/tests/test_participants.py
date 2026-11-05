"""Participants (7.5) : liste et fiche, droits sur les coordonnées, création, modification, renouvellement,
parcours d'inscription par l'agent (7.3), retraits, à contacter."""

import datetime as dt

from django.test import Client

from core.models import AContacter, Adhesion, Evenement, Formule, Inscription, Parametres, Participant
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


class ListeEtFiche(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent())
        self.p = creer_participant(prenom="Bernard", nom="Dupont", telephone="06 00 00 01 37", email="b@exemple.fr")

    def test_liste_sans_nom_dans_l_adresse(self):
        reponse = self.client.get("/participants/")
        self.assertContains(reponse, "Dupont Bernard")
        self.assertContains(reponse, f"/participants/fiche/{self.p.uuid}/")
        self.assertContains(reponse, 'data-filtre="#liste-fiches"')

    def test_fiche_avec_coordonnees_et_adhesion(self):
        reponse = self.client.get(f"/participants/fiche/{self.p.uuid}/")
        self.assertContains(reponse, "06 00 00 01 37")
        self.assertContains(reponse, "Adhésion 2026 : Formule 1")
        self.assertContains(reponse, "Renouveler (à partir du 15/12)")

    def test_coordonnees_masquees_selon_le_profil(self):
        client = Client()
        connecter(client, creer_agent(acces_coordonnees="aucune"))
        reponse = client.get(f"/participants/fiche/{self.p.uuid}/")
        self.assertContains(reponse, "Coordonnées non visibles avec votre profil")
        self.assertNotContains(reponse, "06 00 00 01 37")

    def test_animateur_n_a_pas_les_fiches_mais_voit_les_absences(self):
        client = Client()
        connecter(client, creer_agent("animateur"))
        self.assertRedirects(client.get("/participants/"), "/participants/absences-repetees/",
                             fetch_redirect_response=False)
        self.assertEqual(client.get(f"/participants/fiche/{self.p.uuid}/").status_code, 403)
        self.assertEqual(client.get("/participants/absences-repetees/").status_code, 200)

    def test_intervenant_aucun_acces(self):
        client = Client()
        connecter(client, creer_agent("intervenant"))
        self.assertEqual(client.get("/participants/").status_code, 403)
        self.assertEqual(client.get("/participants/absences-repetees/").status_code, 403)

    def test_fiche_desactivee_lecture_seule(self):
        p = creer_participant(actif=False)
        reponse = self.client.get(f"/participants/fiche/{p.uuid}/")
        self.assertContains(reponse, "Désactivée")
        self.assertNotContains(reponse, f"/participants/fiche/{p.uuid}/modifier/")
        self.assertEqual(self.client.get(f"/participants/fiche/{p.uuid}/modifier/").status_code, 403)
        self.assertContains(self.client.get("/participants/?vue=desactivees"), p.nom)

    def test_presences_absences_et_historique(self):
        from core.models import FeuillePointage, LignePointage

        seance = creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 3))
        feuille = FeuillePointage.objects.create(seance=seance, valide_le=seance.fin)
        LignePointage.objects.create(feuille=feuille, participant=self.p, present=False)
        reponse = self.client.get(f"/participants/fiche/{self.p.uuid}/")
        self.assertContains(reponse, "Absent(e)")
        self.assertEqual(reponse.context["nb_absences"], 1)


class CreationModification(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        self.agent = creer_agent()
        connecter(self.client, self.agent)

    def test_creer_une_fiche_avec_adhesion_de_l_annee(self):
        f1 = Formule.objects.get(nom="Formule 1")
        reponse = self.client.post("/participants/nouvelle-fiche/", {
            "prenom": "Odette", "nom": "Chevalier", "telephone": "", "email": "", "note": "", "formules": [f1.pk],
        })
        p = Participant.objects.get(nom="Chevalier")
        self.assertRedirects(reponse, f"/participants/fiche/{p.uuid}/", fetch_redirect_response=False)
        self.assertEqual(list(p.adhesions.get(annee=2026).formules.all()), [f1])
        self.assertTrue(Evenement.objects.filter(action="fiche_creee", participant=p).exists())

    def test_homonyme_signale(self):
        creer_participant(prenom="Paul", nom="Martin")
        f1 = Formule.objects.get(nom="Formule 1")
        donnees = {"prenom": "Paul", "nom": "Martin", "formules": [f1.pk]}
        self.assertContains(self.client.post("/participants/nouvelle-fiche/", donnees), "Une fiche existe déjà")
        self.client.post("/participants/nouvelle-fiche/", {**donnees, "homonyme_confirme": "on"})
        self.assertEqual(Participant.objects.filter(nom="Martin").count(), 2)

    def test_modifier_journalise_sans_le_contenu(self):
        p = creer_participant(telephone="01")
        f2 = Formule.objects.get(nom="Formule 2")
        self.client.post(f"/participants/fiche/{p.uuid}/modifier/", {
            "prenom": p.prenom, "nom": p.nom, "telephone": "02", "email": "", "note": "", "formules": [f2.pk],
        })
        p.refresh_from_db()
        self.assertEqual(p.telephone, "02")
        evenement = Evenement.objects.get(action="fiche_modifiee")
        self.assertEqual(evenement.details["telephone"], "modifié")
        self.assertEqual(evenement.details["formules"]["apres"], ["Formule 2"])

    def test_retour_vers_l_inscription_apres_creation(self):
        seance = creer_seance(creer_activite(), date=dt.date(2026, 11, 12))
        f1 = Formule.objects.get(nom="Formule 1")
        suite = f"/activites/seance/{seance.uuid}/inscrire/"
        reponse = self.client.post("/participants/nouvelle-fiche/", {
            "prenom": "Yvette", "nom": "Roux", "formules": [f1.pk], "suite": suite,
        })
        p = Participant.objects.get(nom="Roux")
        self.assertEqual(reponse["Location"], f"{suite}{p.uuid}/")

    def test_renouveler_a_partir_de_mi_decembre(self):
        p = creer_participant()
        self.assertEqual(self.client.get(f"/participants/fiche/{p.uuid}/renouveler/").status_code, 403)
        self.regler_heure(2026, 12, 16)
        connecter(self.client, self.agent)
        utv = Formule.objects.get(nom="UTV")
        self.client.post(f"/participants/fiche/{p.uuid}/renouveler/", {"formules": [utv.pk]})
        self.assertEqual(p.adhesions.get(annee=2026).statut, Adhesion.Statut.RENOUVELEE)
        self.assertEqual(list(p.adhesions.get(annee=2027).formules.all()), [utv])
        # L'adhésion en cours reste valable pour les séances de 2026.
        from core.services import inscriptions as regles

        self.assertIsNotNone(regles.adhesion_valide(p, 2026))
        self.client.post(f"/participants/fiche/{p.uuid}/renouveler/", {"annuler": "1"})
        self.assertFalse(p.adhesions.filter(annee=2027).exists())
        self.assertEqual(p.adhesions.get(annee=2026).statut, Adhesion.Statut.ACTIVE)

    def test_reactiver_une_fiche_desactivee(self):
        p = creer_participant(actif=False, annee=2025)
        f1 = Formule.objects.get(nom="Formule 1")
        # PO-09 : désactivé par défaut (la fiche reste en lecture seule).
        self.assertEqual(self.client.get(f"/participants/fiche/{p.uuid}/reactiver/").status_code, 403)
        self.assertNotContains(self.client.get(f"/participants/fiche/{p.uuid}/"), "Réactiver la fiche")
        Parametres.objects.filter(pk=1).update(reactivation_fiches=True)
        self.client.post(f"/participants/fiche/{p.uuid}/reactiver/", {"formules": [f1.pk]})
        p.refresh_from_db()
        self.assertTrue(p.actif)
        self.assertTrue(p.adhesions.filter(annee=2026).exists())


class ParcoursInscription(TestAvecHeure):
    """7.3 : l'agent touche une séance → « Inscrire une personne » → nom → fiche → confirmation."""

    def setUp(self):
        super().setUp()
        self.client = Client()
        self.agent = creer_agent()
        connecter(self.client, self.agent)
        self.seance = creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 12), capacite=1)
        self.p = creer_participant(prenom="Marie", nom="Colin")

    def test_recherche_puis_fiche_puis_confirmation(self):
        liste = self.client.get(f"/activites/seance/{self.seance.uuid}/inscrire/")
        self.assertContains(liste, "Colin Marie")
        fiche = self.client.get(f"/activites/seance/{self.seance.uuid}/inscrire/{self.p.uuid}/")
        self.assertContains(fiche, "Adhésion 2026")
        self.assertContains(fiche, "Inscrire chaque semaine")
        reponse = self.client.post(f"/activites/seance/{self.seance.uuid}/inscrire/{self.p.uuid}/", {})
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(Inscription.objects.get(participant=self.p).statut, S.INSCRIT)

    def test_complet_annonce_la_liste_d_attente(self):
        inscrire_direct(creer_participant(), self.seance)
        fiche = self.client.get(f"/activites/seance/{self.seance.uuid}/inscrire/{self.p.uuid}/")
        self.assertContains(fiche, "position <b>1</b>")

    def test_refus_affiche_clairement(self):
        sans = creer_participant(annee=None)
        fiche = self.client.get(f"/activites/seance/{self.seance.uuid}/inscrire/{sans.uuid}/")
        self.assertContains(fiche, "Inscription impossible")
        self.assertContains(fiche, "Pas d’adhésion active pour 2026")

    def test_inscription_chaque_semaine_avec_recapitulatif(self):
        creer_seance(self.seance.activite, date=dt.date(2026, 11, 19), capacite=1)
        url = f"/activites/seance/{self.seance.uuid}/inscrire/{self.p.uuid}/"
        recap = self.client.post(url, {"chaque_semaine": "on", "jusqu_au": "2026-12-31"})
        self.assertContains(recap, "Vérifiez avant de confirmer")
        self.assertFalse(Inscription.objects.exists())
        self.client.post(url, {"chaque_semaine": "on", "jusqu_au": "2026-12-31", "confirme": "1"})
        self.assertEqual(Inscription.objects.filter(participant=self.p, statut=S.INSCRIT).count(), 2)

    def test_retrait_tardif_deux_boutons_sans_preselection(self):
        inscription = inscrire_direct(self.p, self.seance)
        self.regler_heure(2026, 11, 11, 18, 0)
        connecter(self.client, self.agent)
        page = self.client.get(f"/activites/inscription/{inscription.uuid}/retirer/")
        self.assertContains(page, "Justifié")
        self.assertContains(page, "Non justifié")
        self.assertNotContains(page, "checked")
        reponse = self.client.post(f"/activites/inscription/{inscription.uuid}/retirer/", {"motif": ""})
        self.assertContains(reponse, "Choisissez « Justifié » ou « Non justifié »")
        self.client.post(f"/activites/inscription/{inscription.uuid}/retirer/", {"justification": "non"})
        inscription.refresh_from_db()
        self.assertEqual((inscription.statut, inscription.retrait_justifie), (S.RETIRE, False))

    def test_changer_la_justification_depuis_la_fiche(self):
        inscription = inscrire_direct(self.p, self.seance, statut=S.RETIRE, statut_avant_retrait=S.INSCRIT,
                                      retrait_tardif=True, retrait_justifie=False)
        self.client.post(f"/activites/inscription/{inscription.uuid}/justification/", {"justifie": "oui"})
        inscription.refresh_from_db()
        self.assertTrue(inscription.retrait_justifie)


class AContacterEcran(TestAvecHeure):
    def test_liste_et_prevenu(self):
        client = Client()
        connecter(client, creer_agent())
        p = creer_participant(prenom="Odette", telephone="06 11")
        ligne = AContacter.objects.create(participant=p, raison="seance_annulee")
        page = client.get("/participants/a-contacter/")
        self.assertContains(page, "Odette")
        self.assertContains(page, "06 11")
        client.post(f"/participants/a-contacter/{ligne.uuid}/prevenu/")
        ligne.refresh_from_db()
        self.assertIsNotNone(ligne.prevenu_le)
        self.assertTrue(Evenement.objects.filter(action="prevenu").exists())
