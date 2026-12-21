"""Motifs en texte libre (RGP-01) et texte de la page « Vos données personnelles » (DES-03), audit du 21 décembre 2026.

RGP-01 : le motif d'un retrait n'est montré qu'aux comptes qui voient les coordonnées de la personne ; un
avertissement sous les champs « Motif » (retrait, annulation d'une séance) rappelle de ne jamais noter de raison
médicale ; le motif d'annulation d'une séance est effacé quand la séance perd les noms des personnes.

DES-03 : le délégué à la protection des données (profil DPO, droit « Données personnelles ») corrige lui-même le texte
de la page publique, depuis l'administration ; ce texte n'est plus dans « Régler les paramètres ».
"""

import datetime as dt

from django.test import Client
from django.urls import reverse

from core.models import Evenement, Inscription, Parametres, Seance
from core.services import conservation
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
MOTIF = "Hospitalisée pour une opération"
AVERTISSEMENT = "Ne notez jamais de raison médicale"


class MotifDeRetraitSurLaFiche(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.yoga = creer_activite("Yoga")
        self.marie = creer_participant(prenom="Marie", nom="Durand", telephone="0601020304")
        inscrire_direct(self.marie, creer_seance(self.yoga, date=dt.date(2026, 11, 17)))
        inscrire_direct(self.marie, creer_seance(self.yoga, date=dt.date(2026, 11, 3)), statut=S.RETIRE,
                        statut_avant_retrait=S.INSCRIT, motif_retrait=MOTIF)
        self.adresse = reverse("participants:fiche", args=[self.marie.uuid])

    def _page(self, agent):
        client = Client()
        connecter(client, agent)
        page = client.get(self.adresse)
        self.assertEqual(page.status_code, 200)
        return page

    def test_animateur_sans_les_coordonnees_ne_voit_pas_le_motif(self):
        animateur = creer_agent("animateur", nom="Luc Animateur")
        self.yoga.animateurs.add(animateur)
        page = self._page(animateur)
        self.assertContains(page, "Coordonnées non visibles avec votre profil")
        self.assertContains(page, "Retiré(e)")
        self.assertNotContains(page, MOTIF)

    def test_compte_avec_les_fiches_mais_sans_les_coordonnees_ne_voit_pas_le_motif(self):
        page = self._page(creer_agent("agent", acces_coordonnees="aucune"))
        self.assertNotContains(page, "0601020304")
        self.assertNotContains(page, MOTIF)

    def test_compte_qui_voit_les_coordonnees_voit_le_motif(self):
        page = self._page(creer_agent("agent"))
        self.assertContains(page, "0601020304")
        self.assertContains(page, f"Retiré(e) : {MOTIF}")


class AvertissementSousLesMotifs(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent("agent"))
        self.seance = creer_seance(date=dt.date(2026, 11, 20))

    def test_retrait_d_une_inscription(self):
        inscription = inscrire_direct(creer_participant(), self.seance)
        page = self.client.get(reverse("activites:retirer", args=[inscription.uuid]))
        self.assertContains(page, AVERTISSEMENT)
        # Lu par les lecteurs d'écran avec le champ.
        self.assertContains(page, 'aria-describedby="id_motif_helptext"')
        self.assertContains(page, 'id="id_motif_helptext"')

    def test_annulation_d_une_seance(self):
        page = self.client.get(reverse("activites:annuler_seance", args=[self.seance.uuid]))
        self.assertContains(page, "Motif (il sera indiqué aux inscrits)")
        self.assertContains(page, AVERTISSEMENT)
        self.assertContains(page, 'id="id_motif_helptext"')


class MotifDAnnulationEfface(TestAvecHeure):
    def test_efface_quand_la_seance_perd_les_noms(self):
        ancienne = creer_seance(date=dt.date(2024, 6, 4), statut=Seance.Statut.ANNULEE,
                                motif_annulation="Intervenante malade")
        recente = creer_seance(date=dt.date(2026, 6, 2), statut=Seance.Statut.ANNULEE,
                               motif_annulation="Salle indisponible")
        conservation.appliquer()
        ancienne.refresh_from_db()
        recente.refresh_from_db()
        self.assertIsNotNone(ancienne.anonymisee_le)
        self.assertEqual(ancienne.motif_annulation, "")
        self.assertEqual(recente.motif_annulation, "Salle indisponible")


class TexteVosDonneesParLeDpo(TestAvecHeure):
    ADRESSE = "/administration/donnees-personnelles/texte-information/"
    TEXTE = "Quelles données ?\nNom, prénom, e-mail et téléphone."

    def _client(self, agent):
        client = Client()
        connecter(client, agent)
        return client

    def test_le_dpo_corrige_le_texte_lui_meme(self):
        client = self._client(creer_agent("dpo", nom="Delphine Dpo"))
        accueil = client.get("/administration/")
        self.assertContains(accueil, "Modifier le texte « Vos données personnelles »")
        page = client.get(self.ADRESSE)
        self.assertContains(page, "Qui est responsable de vos données ?")
        self.assertContains(page, "la page « Mes données personnelles »")
        self.assertContains(page, "24 mois après chaque activité")
        reponse = client.post(self.ADRESSE, {"mention_information": self.TEXTE}, follow=True)
        self.assertContains(reponse, "Texte enregistré.")
        self.assertEqual(Parametres.charger().mention_information, self.TEXTE)
        self.assertContains(Client().get("/vos-donnees/"), "Nom, prénom, e-mail et téléphone.")
        ligne = Evenement.objects.get(action="texte_information_modifie")
        self.assertEqual((ligne.agent.nom_complet, ligne.categorie), ("Delphine Dpo", Evenement.Categorie.RGPD))

    def test_l_administrateur_aussi(self):
        client = self._client(creer_agent("administrateur"))
        self.assertEqual(client.get(self.ADRESSE).status_code, 200)
        self.assertContains(client.get("/administration/parametres/"), self.ADRESSE)

    def test_texte_vide_refuse(self):
        client = self._client(creer_agent("dpo"))
        avant = Parametres.charger().mention_information
        page = client.post(self.ADRESSE, {"mention_information": "  "})
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Erreur : ")
        self.assertEqual(Parametres.charger().mention_information, avant)

    def test_sans_le_droit_donnees_personnelles_refuse(self):
        agent = creer_agent("agent", parametres=True)  # règle les paramètres, sans les données personnelles
        self.assertTrue(agent.parametres)
        self.assertFalse(agent.donnees_personnelles)
        client = self._client(agent)
        self.assertEqual(client.get(self.ADRESSE).status_code, 403)
        self.assertEqual(client.post(self.ADRESSE, {"mention_information": self.TEXTE}).status_code, 403)
        self.assertNotEqual(Parametres.charger().mention_information, self.TEXTE)
        self.assertNotContains(client.get("/administration/"), "Modifier le texte « Vos données personnelles »")

    def test_plus_modifiable_par_regler_les_parametres(self):
        agent = creer_agent("agent", parametres=True)
        client = self._client(agent)
        page = client.get("/administration/parametres/")
        self.assertNotContains(page, 'name="mention_information"')
        self.assertNotContains(page, self.ADRESSE)
        avant = Parametres.charger().mention_information
        donnees = {
            "nom_service": "Service Seniors", "delai_retrait_heures": "24", "seuil_absences": "3",
            "periode_absences": "annee_civile", "inactivite_minutes": "60", "marge_hors_reseau_heures": "2", "attente_valable_apres_seuil": "on",
            "renouvellement_jour": "15", "renouvellement_mois": "12", "rappel_renouvellement_jour": "20",
            "rappel_renouvellement_mois": "12", "rappel_renouvellement_destinataires": "comptes",
            "conservation_participants_mois": "24", "mention_information": self.TEXTE,
        }
        reponse = client.post("/administration/parametres/", donnees, follow=True)
        self.assertContains(reponse, "Paramètres enregistrés.")
        self.assertEqual(Parametres.charger().mention_information, avant)

    def test_enregistrer_le_texte_ne_touche_pas_aux_autres_reglages(self):
        Parametres.objects.filter(pk=1).update(seuil_absences=7)
        client = self._client(creer_agent("dpo"))
        client.post(self.ADRESSE, {"mention_information": self.TEXTE})
        self.assertEqual(Parametres.charger().seuil_absences, 7)

    def test_texte_inchange_envoye_par_un_navigateur_pas_note_au_journal(self):
        client = self._client(creer_agent("dpo"))
        texte = Parametres.charger().mention_information
        client.post(self.ADRESSE, {"mention_information": texte.replace("\n", "\r\n")})
        self.assertFalse(Evenement.objects.filter(action="texte_information_modifie").exists())
        self.assertEqual(Parametres.charger().mention_information, texte)


class MigrationDesSeancesDejaAnonymisees(TestAvecHeure):
    def test_motif_efface_des_seances_qui_avaient_deja_perdu_les_noms(self):
        import importlib

        from django.apps import apps

        migration = importlib.import_module("core.migrations.0030_effacer_motifs_seances_anonymisees")
        deja = creer_seance(date=dt.date(2024, 6, 4), statut=Seance.Statut.ANNULEE,
                            motif_annulation="Intervenante malade", anonymisee_le=self.maintenant)
        recente = creer_seance(date=dt.date(2026, 6, 2), statut=Seance.Statut.ANNULEE,
                               motif_annulation="Salle indisponible")
        migration.effacer(apps, None)
        deja.refresh_from_db()
        recente.refresh_from_db()
        self.assertEqual((deja.motif_annulation, recente.motif_annulation), ("", "Salle indisponible"))
