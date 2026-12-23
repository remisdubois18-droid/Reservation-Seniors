"""« Voir comme » un collègue ou un profil : aperçu en lecture seule pour l'administrateur des comptes
(core/voir_comme.py)."""

import datetime as dt
from unittest import mock

from django.db import transaction
from django.test import Client, RequestFactory

from core import journal
from core.models import Agent, Evenement, ModeleDroits, OuverturePointage, Parametres, Participant
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
    inscrire_direct,
)
from core.voir_comme import SESSION_VOIR_COMME, DroitsApercu, agent_transitoire

BANDEAU = "Lecture seule : rien ne peut être modifié."
LECTURE_SEULE = "Aperçu en lecture seule"


class VoirCommeBase(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.admin = creer_agent("administrateur", nom="Alice Admin")
        self.julie = creer_agent("gestionnaire", nom="Julie Rey")
        self.client = Client()
        connecter(self.client, self.admin)

    def voir_compte(self, agent):
        return self.client.post("/administration/voir-comme/", {"compte": str(agent.uuid)})

    def voir_profil(self, code):
        return self.client.post("/administration/voir-comme/", {"profil": code})

    def en_apercu(self):
        return SESSION_VOIR_COMME in self.client.session


class Demarrage(VoirCommeBase):
    def test_bouton_sur_la_fiche_du_compte_et_sur_les_profils(self):
        page = self.client.get(f"/administration/collegues/{self.julie.uuid}/")
        self.assertContains(page, 'action="/administration/voir-comme/"')
        self.assertContains(page, f'name="compte" value="{self.julie.uuid}"')
        page = self.client.get("/administration/profils/")
        self.assertContains(page, 'name="profil" value="animateur"')
        self.assertContains(page, 'name="profil" value="agent"')
        # Les profils qui voient toute l'administration ne sont pas proposés.
        self.assertNotContains(page, 'name="profil" value="administrateur"')
        self.assertNotContains(page, 'name="profil" value="responsable"')

    def test_refuse_sans_le_droit_comptes(self):
        client = Client()
        connecter(client, creer_agent("gestionnaire"))
        reponse = client.post("/administration/voir-comme/", {"compte": str(self.julie.uuid)})
        self.assertEqual(reponse.status_code, 403)
        self.assertNotIn(SESSION_VOIR_COMME, client.session)
        self.assertFalse(Evenement.objects.filter(action="voir_comme_debut").exists())

    def test_get_refuse(self):
        self.assertEqual(self.client.get("/administration/voir-comme/").status_code, 405)
        self.assertFalse(self.en_apercu())

    def test_cible_qui_gere_les_comptes_refusee(self):
        autre_admin = creer_agent("administrateur", nom="Bob Admin")
        reponse = self.voir_compte(autre_admin)
        self.assertRedirects(reponse, f"/administration/collegues/{autre_admin.uuid}/", fetch_redirect_response=False)
        self.assertFalse(self.en_apercu())
        page = self.client.get(reponse.url)
        self.assertContains(page, "voit déjà toute l’administration")
        self.assertNotContains(page, f'name="compte" value="{autre_admin.uuid}"')

    def test_profil_qui_gere_les_comptes_refuse(self):
        for code in ("administrateur", "responsable"):
            self.voir_profil(code)
            self.assertFalse(self.en_apercu(), code)

    def test_soi_meme_desactive_ou_inconnu_refuses(self):
        self.voir_compte(self.admin)
        self.assertFalse(self.en_apercu())
        self.julie.is_active = False
        self.julie.save()
        self.voir_compte(self.julie)
        self.assertFalse(self.en_apercu())
        self.client.post("/administration/voir-comme/", {"compte": "pas-un-uuid"})
        self.client.post("/administration/voir-comme/", {"profil": "inconnu"})
        self.assertFalse(self.en_apercu())
        self.assertFalse(Evenement.objects.filter(action="voir_comme_debut").exists())

    def test_apercu_d_un_compte(self):
        reponse = self.voir_compte(self.julie)
        self.assertRedirects(reponse, "/accueil/", fetch_redirect_response=False)
        page = self.client.get("/accueil/")
        self.assertContains(page, "Aperçu : vous voyez l’outil comme <b>Julie Rey</b> (Gestionnaire). " + BANDEAU)
        self.assertContains(page, 'role="status"')
        self.assertContains(page, "Revenir à mon compte")
        self.assertEqual(page.wsgi_request.user, self.julie)
        self.assertEqual(page.wsgi_request.agent_reel, self.admin)
        self.assertFalse(page.wsgi_request.droits.peut_gerer_comptes())
        # Menu de la cible ; le mode hors connexion n'est pas chargé pendant l'aperçu.
        self.assertNotContains(page, "accueil/hors-connexion.js")
        self.assertEqual(self.client.get("/administration/collegues/").status_code, 403)
        debut = Evenement.objects.get(action="voir_comme_debut")
        self.assertEqual((debut.agent, debut.cible_agent), (self.admin, self.julie))
        self.assertIn("Julie Rey (Gestionnaire)", debut.resume)

    def test_apercu_d_un_profil_avec_agent_transitoire(self):
        nb_agents = Agent.objects.count()
        self.voir_profil("animateur")
        page = self.client.get("/accueil/")
        self.assertContains(page, "Aperçu : vous voyez l’outil comme <b>un compte type</b> (Animateur). " + BANDEAU)
        cible = page.wsgi_request.user
        self.assertIsNone(cible.pk)
        self.assertEqual(cible.niveau_general, ModeleDroits.objects.get(code="animateur").niveau_general)
        self.assertEqual(Agent.objects.count(), nb_agents)
        self.assertEqual(self.client.get("/participants/absences-repetees/").status_code, 200)
        self.assertEqual(Agent.objects.count(), nb_agents)
        debut = Evenement.objects.get(action="voir_comme_debut")
        self.assertEqual((debut.agent, debut.cible_agent, debut.details["profil"]), (self.admin, None, "animateur"))

    def test_agent_transitoire_jamais_enregistre(self):
        agent = agent_transitoire(ModeleDroits.objects.get(code="gestionnaire"))
        with self.assertRaises(Exception):  # noqa: B017 — tout refus convient
            agent.save()
        self.assertIsNone(agent.pk)
        droits = DroitsApercu(agent, self.admin)
        self.assertEqual(droits._exceptions, ({}, {}))
        self.assertEqual(droits._animees, set())
        self.assertFalse(Agent.objects.filter(email=agent.email).exists())

    def test_rien_ne_change_sans_apercu(self):
        page = self.client.get("/accueil/")
        self.assertNotContains(page, BANDEAU)
        self.assertContains(page, "accueil/hors-connexion.js")
        self.assertEqual(page.wsgi_request.user, self.admin)
        self.assertFalse(hasattr(page.wsgi_request, "voir_comme"))


class LectureSeule(VoirCommeBase):
    def setUp(self):
        super().setUp()
        self.voir_compte(self.julie)

    def test_post_refuse(self):
        reponse = self.client.post("/participants/nouvelle-fiche/", {"nom": "Martin", "prenom": "Paul"})
        self.assertContains(reponse, LECTURE_SEULE, status_code=403)
        self.assertFalse(Participant.objects.filter(nom="Martin").exists())
        # Lancer un autre aperçu, ou agir dans l'administration, est aussi refusé.
        autre = creer_agent("animateur")
        self.assertEqual(self.voir_compte(autre).status_code, 403)
        self.assertEqual(self.client.session[SESSION_VOIR_COMME]["cible"], str(self.julie.uuid))

    def test_exports_et_telechargements_refuses(self):
        self.julie.donnees_personnelles = True
        self.julie.save()
        p = creer_participant()
        self.assertContains(self.client.get("/statistiques/export.xlsx"), LECTURE_SEULE, status_code=403)
        reponse = self.client.get(f"/administration/donnees-personnelles/{p.uuid}/?action=exporter")
        self.assertContains(reponse, LECTURE_SEULE, status_code=403)
        self.assertFalse(reponse.has_header("Content-Disposition"))
        copie = self.client.post(f"/administration/donnees-personnelles/{p.uuid}/", {"action": "copie"})
        self.assertContains(copie, LECTURE_SEULE, status_code=403)
        self.assertFalse(Evenement.objects.filter(
            action__in=["export_statistiques", "fiche_exportee", "copie_donnees_preparee"]).exists())
        # La fiche elle-même reste visible.
        self.assertEqual(self.client.get(f"/administration/donnees-personnelles/{p.uuid}/").status_code, 200)

    def test_mon_compte_et_hors_connexion_refuses(self):
        for adresse in ("/mon-compte/", "/mon-compte/mot-de-passe/", "/mon-compte/codes-de-secours/",
                        "/accueil/hors-connexion/"):
            self.assertEqual(self.client.get(adresse).status_code, 403, adresse)
        reponse = self.client.get("/accueil/hors-connexion/donnees/", HTTP_ACCEPT="application/json")
        self.assertEqual(reponse.status_code, 403)
        self.assertEqual(reponse.json()["erreur"], "apercu_lecture_seule")
        self.assertEqual(self.client.get("/accueil/hors-connexion/jeton/").status_code, 403)

    def test_ecriture_en_base_refusee_meme_en_lecture(self):
        def ecrire(jour):
            with transaction.atomic():
                Participant.objects.create(nom="Fantome", prenom="Test")

        with mock.patch("accueil.views.ferie", side_effect=ecrire):
            reponse = self.client.get("/accueil/")
        self.assertContains(reponse, LECTURE_SEULE, status_code=403)
        self.assertFalse(Participant.objects.filter(nom="Fantome").exists())

    def test_ouverture_du_pointage_non_notee(self):
        seance = creer_seance(date=dt.date(2026, 11, 10), debut=(9, 0), fin=(10, 0))
        inscrire_direct(creer_participant(), seance)
        self.assertEqual(self.client.get(f"/accueil/pointage/{seance.uuid}/").status_code, 200)
        self.assertFalse(OuverturePointage.objects.exists())

    def test_pages_en_lecture(self):
        """Toutes les pages courantes s'affichent pendant l'aperçu (aucune n'écrit en base en lecture)."""
        for champ in ("referentiels", "parametres", "journal", "donnees_personnelles"):
            setattr(self.julie, champ, True)
        self.julie.save()
        activite = creer_activite()
        seance = creer_seance(activite=activite, date=dt.date(2026, 11, 10), debut=(9, 0), fin=(10, 0))
        p = creer_participant(telephone="06 00 00 01 37")
        inscrire_direct(p, seance)
        adresses = [
            "/accueil/", "/accueil/?jour=2026-11-12", f"/accueil/pointage/{seance.uuid}/",
            "/accueil/ecarts-hors-connexion/", "/activites/", f"/activites/seance/{seance.uuid}/",
            f"/activites/seance/{seance.uuid}/?onglet=attente", "/activites/nouvelle-seance/",
            "/participants/", f"/participants/fiche/{p.uuid}/", f"/participants/fiche/{p.uuid}/modifier/",
            "/participants/nouvelle-fiche/", "/participants/absences-repetees/",
            f"/participants/absences-repetees/{p.uuid}/", "/participants/a-contacter/",
            "/participants/renouvellement/", "/statistiques/", "/administration/", "/administration/parametres/",
            "/administration/e-mails/", "/administration/e-mails-envoyes/", "/administration/journal/",
            "/administration/sites-et-lieux/", "/administration/activites/",
            f"/administration/activites/{activite.uuid}/", "/administration/intervenants/",
            "/administration/listes/formules/", "/administration/donnees-personnelles/",
            f"/administration/donnees-personnelles/{p.uuid}/",
        ]
        avant = Evenement.objects.count()
        for adresse in adresses:
            reponse = self.client.get(adresse)
            self.assertEqual(reponse.status_code, 200, adresse)
            self.assertContains(reponse, BANDEAU, msg_prefix=adresse)
        self.assertEqual(Evenement.objects.count(), avant)


class PagesDesProfils(VoirCommeBase):
    def test_chaque_profil_propose(self):
        """Agent transitoire : chaque page s'affiche ou est refusée proprement, sans erreur ni écriture."""
        seance = creer_seance(date=dt.date(2026, 11, 10), debut=(9, 0), fin=(10, 0))
        p = creer_participant()
        inscrire_direct(p, seance)
        adresses = ["/accueil/", f"/accueil/pointage/{seance.uuid}/", "/accueil/ecarts-hors-connexion/", "/activites/",
                    f"/activites/seance/{seance.uuid}/", "/participants/", f"/participants/fiche/{p.uuid}/",
                    "/participants/absences-repetees/", "/participants/a-contacter/", "/statistiques/",
                    "/administration/", "/administration/parametres/", "/administration/journal/",
                    "/administration/collegues/", f"/administration/collegues/{self.julie.uuid}/",
                    f"/administration/collegues/{self.admin.uuid}/", "/administration/collegues/ajouter/",
                    f"/administration/collegues/{self.julie.uuid}/droits/", "/administration/profils/",
                    "/administration/profils/creer/", "/administration/intervenants/"]
        nb_agents, nb_evenements = Agent.objects.count(), Evenement.objects.count()
        profils = ModeleDroits.objects.exclude(code__in=("administrateur", "responsable"))
        self.assertTrue(profils.filter(code="agent", comptes=True).exists())
        for profil in profils:
            ModeleDroits.objects.filter(pk=profil.pk).update(donnees_personnelles=True)
            self.voir_profil(profil.code)
            self.assertTrue(self.en_apercu(), profil.code)
            for adresse in adresses:
                reponse = self.client.get(adresse)
                self.assertIn(reponse.status_code, (200, 302, 403), f"{profil.code} {adresse}")
                if reponse.status_code == 200:
                    self.assertContains(reponse, f"({profil.nom}). " + BANDEAU, msg_prefix=adresse)
            self.client.post("/administration/voir-comme/fin/")
            self.assertFalse(self.en_apercu())
        self.assertEqual(Agent.objects.count(), nb_agents)
        nb_profils = profils.count()
        self.assertEqual(Evenement.objects.count(), nb_evenements + 2 * nb_profils)  # début et fin, rien d'autre


class Coordonnees(TestAvecHeure):
    """Un aperçu ne montre jamais plus de coordonnées que ce que l'agent réel voit déjà."""

    def setUp(self):
        super().setUp()
        self.p = creer_participant(telephone="06 00 00 01 37", email="b@exemple.fr")
        self.cible = creer_agent("gestionnaire", nom="Julie Rey", acces_coordonnees="toutes")

    def fiche_en_apercu(self, admin):
        client = Client()
        connecter(client, admin)
        client.post("/administration/voir-comme/", {"compte": str(self.cible.uuid)})
        return client.get(f"/participants/fiche/{self.p.uuid}/")

    def test_cible_et_agent_reel_les_voient(self):
        self.assertContains(self.fiche_en_apercu(creer_agent("administrateur")), "06 00 00 01 37")

    def test_agent_reel_sans_coordonnees(self):
        page = self.fiche_en_apercu(creer_agent("administrateur", acces_coordonnees="aucune"))
        self.assertContains(page, BANDEAU)
        self.assertNotContains(page, "06 00 00 01 37")
        self.assertNotContains(page, "b@exemple.fr")
        self.assertContains(page, "Coordonnées non visibles avec votre profil")

    def test_cible_sans_coordonnees(self):
        self.cible.acces_coordonnees = "aucune"
        self.cible.save()
        self.assertNotContains(self.fiche_en_apercu(creer_agent("administrateur")), "06 00 00 01 37")


class Fin(VoirCommeBase):
    def setUp(self):
        super().setUp()
        self.voir_compte(self.julie)

    def fin(self):
        return Evenement.objects.get(action="voir_comme_fin")

    def test_revenir_a_mon_compte(self):
        reponse = self.client.post("/administration/voir-comme/fin/")
        self.assertRedirects(reponse, f"/administration/collegues/{self.julie.uuid}/", fetch_redirect_response=False)
        self.assertFalse(self.en_apercu())
        page = self.client.get("/accueil/")
        self.assertNotContains(page, BANDEAU)
        self.assertEqual(page.wsgi_request.user, self.admin)
        fin = self.fin()
        self.assertEqual((fin.agent, fin.cible_agent, fin.details["raison"]), (self.admin, self.julie, "manuelle"))

    def test_fin_automatique_apres_30_minutes(self):
        self.regler_heure(2026, 11, 10, 10, 9)  # 10 h 09 : 29 minutes, encore en cours
        self.assertContains(self.client.get("/accueil/"), BANDEAU)
        self.regler_heure(2026, 11, 10, 10, 11)  # 31 minutes
        reponse = self.client.get("/activites/")
        self.assertRedirects(reponse, "/accueil/", fetch_redirect_response=False)
        self.assertFalse(self.en_apercu())
        self.assertEqual(self.fin().details["raison"], "duree")
        page = self.client.get("/accueil/")
        self.assertContains(page, "30 minutes écoulées")
        self.assertNotContains(page, BANDEAU)

    def test_formulaire_envoye_apres_la_fin_jamais_traite(self):
        self.regler_heure(2026, 11, 10, 10, 11)
        reponse = self.client.post("/participants/nouvelle-fiche/", {"nom": "Martin", "prenom": "Paul"})
        self.assertContains(reponse, LECTURE_SEULE, status_code=403)
        self.assertFalse(Participant.objects.filter(nom="Martin").exists())
        self.assertFalse(self.en_apercu())

    def test_cible_desactivee(self):
        Agent.objects.filter(pk=self.julie.pk).update(is_active=False)
        self.client.get("/accueil/")
        self.assertFalse(self.en_apercu())
        self.assertEqual(self.fin().details["raison"], "cible")

    def test_cible_qui_devient_responsable(self):
        Agent.objects.filter(pk=self.julie.pk).update(comptes=True)
        self.client.get("/accueil/")
        self.assertTrue(self.en_apercu())  # comme un agent
        Agent.objects.filter(pk=self.julie.pk).update(journal=True)
        self.client.get("/accueil/")
        self.assertFalse(self.en_apercu())

    def test_cible_supprimee(self):
        Agent.objects.filter(pk=self.julie.pk).delete()
        self.client.get("/accueil/")
        self.assertFalse(self.en_apercu())
        self.assertIsNone(self.fin().cible_agent)

    def test_agent_reel_perd_le_droit_comptes(self):
        Agent.objects.filter(pk=self.admin.pk).update(comptes=False)
        reponse = self.client.get("/accueil/")
        self.assertRedirects(reponse, "/accueil/", fetch_redirect_response=False)
        self.assertFalse(self.en_apercu())
        self.assertEqual(self.fin().details["raison"], "droit")

    def test_profil_supprime(self):
        self.client.post("/administration/voir-comme/fin/")
        self.voir_profil("animateur")
        self.assertTrue(self.en_apercu())
        ModeleDroits.objects.filter(code="animateur").delete()
        self.client.get("/accueil/")
        self.assertFalse(self.en_apercu())

    def test_deconnexion_pour_inactivite(self):
        Parametres.objects.update(inactivite_minutes=15)
        self.regler_heure(2026, 11, 10, 10, 0)
        reponse = self.client.get("/accueil/")
        self.assertTrue(reponse.url.startswith("/connexion/"))
        self.assertEqual(self.fin().details["raison"], "deconnexion")
        self.assertEqual(self.fin().agent, self.admin)

    def test_deconnexion(self):
        reponse = self.client.post("/connexion/deconnexion/")
        self.assertRedirects(reponse, "/connexion/", fetch_redirect_response=False)
        self.assertEqual(self.fin().details["raison"], "deconnexion")
        deconnexion = Evenement.objects.get(action="deconnexion")
        self.assertEqual((deconnexion.agent, deconnexion.cible_agent), (self.admin, self.admin))


class Journal(VoirCommeBase):
    def test_consultation_notee_au_nom_de_l_agent_reel(self):
        self.voir_compte(self.julie)
        requete = RequestFactory().get("/")
        requete.user, requete.client_ip = self.julie, "10.0.0.1"
        jeton = journal.VOIR_COMME.set({"agent_reel": self.admin, "libelle": "Julie Rey (Gestionnaire)"})
        try:
            evenement = journal.noter(requete, journal.C.FICHE, "consultation", "Fiche consultée")
            par_agent = journal.noter(self.julie, journal.C.FICHE, "consultation", "Fiche consultée")
        finally:
            journal.VOIR_COMME.reset(jeton)
        for e in (evenement, par_agent):
            self.assertEqual((e.agent, e.agent_libelle), (self.admin, "Alice Admin"))
            self.assertIn("pendant l’aperçu « Voir comme » Julie Rey (Gestionnaire)", e.resume)
            self.assertEqual(e.details["voir_comme"], "Julie Rey (Gestionnaire)")
        self.assertEqual(evenement.ip, "10.0.0.1")
        # Hors aperçu, rien ne change.
        normal = journal.noter(self.julie, journal.C.FICHE, "consultation", "Fiche consultée")
        self.assertEqual((normal.agent, normal.resume), (self.julie, "Fiche consultée"))

    def test_ecriture_du_journal_pendant_l_apercu(self):
        """Une page qui note une consultation pendant l'aperçu : notée au nom de l'agent réel, jamais de la cible."""
        self.voir_compte(self.julie)

        def consulter(jour):
            journal.noter(None, journal.C.FICHE, "consultation", "Fiche consultée")

        with mock.patch("accueil.views.ferie", side_effect=consulter):
            self.assertEqual(self.client.get("/accueil/").status_code, 200)
        evenement = Evenement.objects.get(action="consultation")
        self.assertEqual(evenement.agent, self.admin)
        self.assertFalse(Evenement.objects.filter(agent=self.julie).exists())


class CorrectionsRelecture(VoirCommeBase):
    """Garde-fous ajoutés à la relecture de la version 1.2.0."""

    def test_cible_avec_plus_de_droits_refusee(self):
        # L'agent réel gère les comptes mais n'a ni le journal ni les statistiques : l'aperçu ne les lui montre pas.
        admin = creer_agent("administrateur", nom="Admin Limité", journal=False, statistiques=False)
        client = Client()
        connecter(client, admin)
        reponse = client.post("/administration/voir-comme/", {"compte": str(self.julie.uuid)})
        self.assertNotIn(SESSION_VOIR_COMME, client.session)
        page = client.get(reponse["Location"])
        self.assertContains(page, "a des droits que vous n’avez pas")
        self.assertContains(page, "les statistiques")
        reponse = client.post("/administration/voir-comme/", {"profil": "gestionnaire"})
        self.assertNotIn(SESSION_VOIR_COMME, client.session)

    def test_cible_qui_gagne_des_droits_pendant_l_apercu(self):
        self.admin.statistiques = False
        self.admin.save()
        self.julie.statistiques = False
        self.julie.save()
        self.voir_compte(self.julie)
        self.assertTrue(self.en_apercu())
        Agent.objects.filter(pk=self.julie.pk).update(statistiques=True)
        self.client.get("/accueil/")
        self.assertFalse(self.en_apercu())
        self.assertEqual(Evenement.objects.get(action="voir_comme_fin").details["raison"], "cible")

    def test_liste_blanche_des_lectures(self):
        from core.voir_comme import est_lecture

        for sql in ("/* x */ UPDATE core_participant SET nom = 'x'", "-- x\nDELETE FROM core_participant",
                    "CALL purge()", "DO $$ BEGIN END $$", "NOTIFY canal", "SET ROLE postgres",
                    'SELECT * INTO copie FROM "core_participant"', 'SELECT 1 FROM "core_seance" FOR SHARE',
                    "SELECT setval('s', 1)", "SELECT pg_advisory_lock(1)", "WITH x AS (DELETE FROM t) SELECT 1", ""):
            with self.subTest(sql=sql):
                self.assertFalse(est_lecture(sql))
        for sql in ('(SELECT 1) UNION (SELECT 2)', 'SAVEPOINT "s1"', 'RELEASE SAVEPOINT "s1"',
                    'SELECT "core_seance"."into_x" FROM "core_seance"', 'INSERT INTO "core_evenement" ("a") VALUES (1)'):
            with self.subTest(sql=sql):
                self.assertTrue(est_lecture(sql))

    def test_nouveau_jeton_a_la_fin(self):
        self.voir_compte(self.julie)
        self.client.get("/accueil/")
        avant = self.client.session.get("_csrftoken") or self.client.cookies[self.nom_cookie_csrf()].value
        self.client.post("/administration/voir-comme/fin/")
        apres = self.client.session.get("_csrftoken") or self.client.cookies[self.nom_cookie_csrf()].value
        self.assertNotEqual(avant, apres)

    def nom_cookie_csrf(self):
        from django.conf import settings

        return settings.CSRF_COOKIE_NAME

    def test_marque_d_apercu_pour_le_pointage(self):
        # pointage.js ne garde ni ne reprend les choix en cours quand la page porte cette marque.
        self.voir_compte(self.julie)
        self.assertContains(self.client.get("/accueil/"), 'data-apercu="1"')
        self.client.post("/administration/voir-comme/fin/")
        self.assertNotContains(self.client.get("/accueil/"), "data-apercu")

    def test_deconnexion_par_la_verification_de_connexion(self):
        from core.middleware import SESSION_MFA

        self.voir_compte(self.julie)
        session = self.client.session
        session[SESSION_MFA] = False  # double authentification à refaire : session fermée
        session.save()
        self.client.get("/accueil/")
        fin = Evenement.objects.get(action="voir_comme_fin")
        self.assertEqual(fin.details["raison"], "deconnexion")

    def test_pages_publiques_hors_apercu(self):
        self.voir_compte(self.julie)
        reponse = self.client.get("/sante")
        self.assertNotIn(BANDEAU, reponse.content.decode(errors="ignore"))
        self.assertTrue(self.en_apercu())  # l'aperçu continue sur les pages de l'outil


class JournalDesConsultations(VoirCommeBase):
    def test_rgp08_fiche_vue_pendant_l_apercu_notee_au_nom_de_l_agent_reel(self):
        from core.models import Consultation

        personne = creer_participant(nom="Martin", prenom="Rose")
        self.voir_profil("agent")
        page = self.client.get(f"/participants/fiche/{personne.uuid}/")
        self.assertEqual(page.status_code, 200)
        consultation = Consultation.objects.get(type=Consultation.Type.FICHE)
        self.assertEqual((consultation.agent, consultation.participant), (self.admin, personne))
