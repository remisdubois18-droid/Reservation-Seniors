"""Chantier 20, MET-04 : la page Participants et les fiches n'envoient plus la liste complète des personnes.

- liste paginée (50 par page) ;
- recherche faite par le serveur à partir de 2 lettres, sans tenir compte des accents ; le texte cherché part dans
  l'en-tête X-Recherche ou un formulaire POST, jamais dans l'adresse ; seules les fiches trouvées sont envoyées ;
- cloisonnement : l'animateur sans accès aux fiches ne trouve que ses inscrits ;
- journal des consultations : le nombre de fiches réellement montrées ;
- une fiche s'ouvre sans la liste ;
- renouvellement paginé : l'enregistrement ne touche que les fiches affichées.
"""

import datetime as dt
from urllib.parse import quote

from django.test import Client

from core.models import Adhesion, Consultation, Participant
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
    inscrire_direct,
)
from participants import views


def _creer(nombre):
    return [Participant.objects.create(nom=f"Nom{n:03d}", prenom=f"Prénom{n:03d}") for n in range(nombre)]


class ListeLegere(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent())

    def _chercher(self, texte, client=None):
        return (client or self.client).get("/participants/", HTTP_X_RECHERCHE=quote(texte))

    def test_liste_paginee(self):
        _creer(60)
        page = self.client.get("/participants/")
        self.assertContains(page, "NOM000 ")
        self.assertContains(page, "NOM049 ")
        self.assertNotContains(page, "NOM050 ")
        self.assertContains(page, "60 personnes")
        self.assertContains(page, "Page 1 sur 2")
        self.assertEqual(Consultation.objects.latest("pk").nombre, 50)
        suite = self.client.get("/participants/?page=2")
        self.assertContains(suite, "NOM059 ")
        self.assertNotContains(suite, "NOM000 ")

    def test_recherche_par_le_serveur_seules_les_fiches_trouvees(self):
        _creer(10)
        helene = creer_participant(nom="Dupré", prenom="Hélène")
        reponse = self._chercher("helene dup")
        self.assertContains(reponse, "DUPRÉ Hélène")
        self.assertContains(reponse, f"/participants/fiche/{helene.uuid}/")
        self.assertNotContains(reponse, "Nom001")
        self.assertNotContains(reponse, "<html")  # la liste seule, pour recherche.js
        self.assertEqual(Consultation.objects.latest("pk").nombre, 1)

    def test_recherche_sans_javascript_par_formulaire_post(self):
        creer_participant(nom="Martin", prenom="Paul")
        creer_participant(nom="Durand", prenom="Anne")
        reponse = self.client.post("/participants/", {"q": "mart"})
        self.assertContains(reponse, "MARTIN Paul")
        self.assertNotContains(reponse, "DURAND Anne")

    def test_une_seule_lettre_ne_cherche_pas(self):
        creer_participant(nom="Martin", prenom="Paul")
        creer_participant(nom="Durand", prenom="Anne")
        reponse = self._chercher("m")
        self.assertContains(reponse, "DURAND Anne")  # la première page de la liste

    def test_resultats_limites(self):
        _creer(views.RESULTATS_MAX + 5)
        reponse = self._chercher("nom0")
        self.assertContains(reponse, f"{views.RESULTATS_MAX + 5} résultats")
        self.assertContains(reponse, "précisez la recherche")
        self.assertEqual(reponse.content.decode().count("/participants/fiche/"), views.RESULTATS_MAX)

    def test_animateur_ne_trouve_que_ses_inscrits(self):
        animateur = creer_agent("animateur")
        gym = creer_activite("Gym")
        gym.animateurs.add(animateur)
        inscrit = creer_participant(nom="Martin", prenom="Paul")
        inscrire_direct(inscrit, creer_seance(gym, date=dt.date(2026, 11, 19)))
        creer_participant(nom="Martineau", prenom="Luc")
        client = Client()
        connecter(client, animateur)
        reponse = self._chercher("martin", client=client)
        self.assertContains(reponse, "MARTIN Paul")
        self.assertNotContains(reponse, "Martineau")

    def test_fiche_sans_la_liste(self):
        personne = creer_participant(nom="Martin", prenom="Paul")
        autre = creer_participant(nom="Durand", prenom="Anne")
        page = self.client.get(f"/participants/fiche/{personne.uuid}/")
        self.assertContains(page, "Martin")
        self.assertNotContains(page, "DURAND")
        self.assertNotContains(page, str(autre.uuid))
        self.assertContains(page, 'id="recherche-fiches"')


class RenouvellementPagine(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.regler_heure(2026, 12, 15)
        self.agent = creer_agent()
        self.client = Client()
        connecter(self.client, self.agent)

    def test_liste_paginee_et_enregistrement_limite_a_la_page(self):
        personnes = [creer_participant(nom=f"Nom{n:03d}") for n in range(views.PAR_PAGE + 2)]
        derniere = personnes[-1]
        nouvelle = Adhesion.objects.create(participant=derniere, annee=2027)  # déjà renouvelée, en page 2
        page = self.client.get("/participants/renouvellement/")
        self.assertContains(page, "Page 1 sur 2")
        self.assertNotContains(page, "Nom051")
        affiches = [str(p.uuid) for p in personnes[:views.PAR_PAGE]]
        self.client.post("/participants/renouvellement/", {"affiches": affiches, "confirme": "1"})
        self.assertTrue(Adhesion.objects.filter(pk=nouvelle.pk).exists())  # page 2 non touchée

    def test_recherche(self):
        creer_participant(nom="Martin", prenom="Paul")
        creer_participant(nom="Durand", prenom="Anne")
        reponse = self.client.post("/participants/renouvellement/", {"chercher": "1", "q": "durand"})
        self.assertContains(reponse, "DURAND Anne")
        self.assertNotContains(reponse, "MARTIN Paul")
