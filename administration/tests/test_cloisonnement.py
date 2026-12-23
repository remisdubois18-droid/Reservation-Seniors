"""Cloisonnement par site et gestion des comptes (audit du 21 décembre 2026, constats DRO-01 et DRO-02).

DRO-01 : une personne limitée à un site ne doit pas obtenir les noms, les fiches ou le pointage d'un autre site par le
rôle d'animateur, par le lien de pointage d'un intervenant extérieur, ni par « Voir comme » ou le réglage du compte
d'un animateur d'un autre site.

DRO-02 : le profil « Agent » gère les comptes de ses collègues (version 1.27.0), jamais ceux réservés à l’administrateur
(administrateurs, DPO, responsables) ; seul l'administrateur change l'adresse e-mail
d'un compte ; l'ancienne adresse est prévenue (par la file d'envoi) d'un changement d'adresse, de mode de connexion ou
d'une réinitialisation de la double authentification.
"""

from django.apps import apps as apps_reelles
from django.core import mail
from django.test import Client

from accounts.services import reinitialiser_double_authentification
from core import voir_comme
from core.models import (
    Activite,
    Agent,
    DroitSecteur,
    EmailEnFile,
    Evenement,
    Intervenant,
    ModeConnexion,
    ModeleDroits,
    Niveau,
)
from core.permissions import Droits, droits_en_plus, peut_donner_droits, peut_gerer_compte
from core.services import comptes
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_intervenant,
    ensemble,
)

SITE_A = "Maison des Aînés"
SITE_B = "Université du Temps de Vivre"


def limite_au_site(agent, site, niveau=Niveau.MODIFICATION):
    """Le compte ne voit plus que ce site (niveau général « aucun », exception sur le site)."""
    Agent.objects.filter(pk=agent.pk).update(niveau_general=Niveau.AUCUN)
    DroitSecteur.objects.create(agent=agent, ensemble=ensemble(site), niveau=niveau)
    agent.refresh_from_db()
    return agent


def donnees_activite(activite, **extra):
    return {
        "nom": activite.nom, "ensemble": activite.ensemble_id, "capacite_defaut": str(activite.capacite_defaut),
        "pictogramme": activite.pictogramme, "couleur": activite.couleur,
        "formules": list(activite.formules.values_list("pk", flat=True)), "actif": "on",
        "lieu_defaut": "", "intervenant_defaut": "",
        "animateurs": list(activite.animateurs.values_list("pk", flat=True)), **extra,
    }


class Dro01LienDePointage(TestAvecHeure):
    """Chemin 1 : avec le droit « comptes », un lien de pointage ne s'ouvre que sur les activités que la personne
    connectée peut modifier."""

    def setUp(self):
        super().setUp()
        # Gestionnaire (activités et listes) qui gère aussi les comptes, limité à la Maison des Aînés.
        self.limite = limite_au_site(creer_agent("gestionnaire", comptes=True, nom="Lucie Limitée"), SITE_A)
        self.client = Client()
        connecter(self.client, self.limite)
        self.gym_a = creer_activite("Gym A", ens=ensemble(SITE_A))
        self.chant_b = creer_activite("Chant B", ens=ensemble(SITE_B))

    def test_dro01_lien_refuse_sur_une_activite_d_un_autre_site(self):
        intervenant = creer_intervenant("Paul Prestataire")
        self.client.post(f"/administration/intervenants/{intervenant.uuid}/", {
            "nom": "Paul Prestataire", "actif": "on", "email": "moi@exemple.fr",
            "activites_pointees": [self.gym_a.pk, self.chant_b.pk], "lien_valable_jusqu_au": "2026-12-31",
        })
        self.assertNotIn(self.chant_b.pk, set(intervenant.activites_pointees.values_list("pk", flat=True)))
        page = self.client.get(f"/administration/intervenants/{intervenant.uuid}/")
        self.assertContains(page, "Gym A")
        self.assertNotContains(page, "Chant B")

    def test_dro01_lien_d_un_intervenant_d_un_autre_site_non_reglable(self):
        intervenant = creer_intervenant("Paul Prestataire", email="paul@exemple.fr")
        intervenant.activites_pointees.set([self.chant_b])
        # Changer l'adresse pour s'envoyer le lien : refusé.
        self.client.post(f"/administration/intervenants/{intervenant.uuid}/", {
            "nom": "Paul Prestataire", "actif": "on", "email": "moi@exemple.fr",
            "activites_pointees": [self.chant_b.pk], "lien_valable_jusqu_au": "2026-12-31",
        })
        intervenant.refresh_from_db()
        self.assertEqual(intervenant.email, "paul@exemple.fr")
        reponse = self.client.post(f"/administration/intervenants/{intervenant.uuid}/", {"action": "envoyer_lien"})
        self.assertEqual(reponse.status_code, 403)
        self.assertFalse(EmailEnFile.objects.filter(code="lien_pointage").exists())
        # Rendre le lien inutilisable reste possible (cela ne donne aucun accès).
        self.client.post(f"/administration/intervenants/{intervenant.uuid}/", {"action": "rendre_inutilisable"})
        self.assertIsNone(Intervenant.objects.get(pk=intervenant.pk).pointage_empreinte)


class Dro01Animateur(TestAvecHeure):
    """Chemin 2 : avec le droit « activités et listes », on ne choisit comme animateur que des comptes que l'on peut
    régler, et seulement sur des activités que l'on peut modifier."""

    def setUp(self):
        super().setUp()
        self.gym_a = creer_activite("Gym A", ens=ensemble(SITE_A))
        self.chant_b = creer_activite("Chant B", ens=ensemble(SITE_B))
        # Collègue sans accès propre aux séances (pointage seulement, sur ses activités animées).
        self.collegue = creer_agent("animateur", nom="Coline Collègue", niveau_general=Niveau.AUCUN)

    def test_dro01_se_designer_animateur_d_une_activite_d_un_autre_site(self):
        limite = limite_au_site(creer_agent("gestionnaire", nom="Lucie Limitée"), SITE_A)
        client = Client()
        connecter(client, limite)
        client.post(f"/administration/activites/{self.chant_b.uuid}/",
                    donnees_activite(self.chant_b, animateurs=[limite.pk]))
        self.assertFalse(self.chant_b.animateurs.filter(pk=limite.pk).exists())
        self.assertFalse(Droits(Agent.objects.get(pk=limite.pk)).peut_lire_activite(self.chant_b))

    def test_dro01_sans_le_droit_des_comptes_aucun_animateur_ajoute(self):
        gestionnaire = creer_agent("gestionnaire", nom="Gaston Gestion")
        client = Client()
        connecter(client, gestionnaire)
        client.post(f"/administration/activites/{self.gym_a.uuid}/",
                    donnees_activite(self.gym_a, animateurs=[gestionnaire.pk]))
        self.assertFalse(self.gym_a.animateurs.exists())

    def test_dro01_animateur_reglable_sur_son_site_seulement(self):
        limite = limite_au_site(creer_agent("gestionnaire", comptes=True, nom="Lucie Limitée"), SITE_A)
        client = Client()
        connecter(client, limite)
        # Sur une activité d'un autre site : refusé.
        client.post(f"/administration/activites/{self.chant_b.uuid}/",
                    donnees_activite(self.chant_b, animateurs=[self.collegue.pk]))
        self.assertFalse(self.chant_b.animateurs.exists())
        # Sur une activité de son site, un collègue qu'elle peut régler : accepté.
        self.assertTrue(peut_gerer_compte(limite, self.collegue))
        reponse = client.post(f"/administration/activites/{self.gym_a.uuid}/",
                              donnees_activite(self.gym_a, animateurs=[self.collegue.pk]))
        self.assertEqual(reponse.status_code, 302)
        self.assertTrue(self.gym_a.animateurs.filter(pk=self.collegue.pk).exists())

    def test_dro01_deplacer_une_activite_vers_son_site(self):
        limite = limite_au_site(creer_agent("gestionnaire", nom="Lucie Limitée"), SITE_A)
        client = Client()
        connecter(client, limite)
        client.post(f"/administration/activites/{self.chant_b.uuid}/",
                    donnees_activite(self.chant_b, ensemble=ensemble(SITE_A).pk))
        self.assertEqual(Activite.objects.get(pk=self.chant_b.pk).ensemble, ensemble(SITE_B))


class Dro01CompteDUnAnimateur(TestAvecHeure):
    """Chemin 3 : l'animation compte comme un droit de lecture sur l'activité (et donne le pointage et la lecture des
    fiches de ses inscrits) : le compte d'un animateur d'un autre site a des droits en plus."""

    def setUp(self):
        super().setUp()
        self.limite = limite_au_site(creer_agent("gestionnaire", comptes=True, nom="Lucie Limitée"), SITE_A)
        self.chant_b = creer_activite("Chant B", ens=ensemble(SITE_B))
        # Animateur sans aucun droit propre, qui anime une activité de l'autre site.
        self.animateur = creer_agent("animateur", nom="Anatole Animateur", niveau_general=Niveau.AUCUN)
        self.chant_b.animateurs.add(self.animateur)

    def test_dro01_droits_en_plus_compte_l_animation(self):
        self.assertIn("niveau_general", droits_en_plus(self.animateur, self.limite))
        self.assertFalse(peut_gerer_compte(self.limite, self.animateur))
        self.assertFalse(peut_donner_droits(self.limite, self.animateur))

    def test_dro01_prendre_le_compte_d_un_animateur_refuse(self):
        client = Client()
        connecter(client, self.limite)
        reponse = client.post(f"/administration/collegues/{self.animateur.uuid}/identite/", {
            "nom_complet": "Anatole Animateur", "email": "moi@exemple.fr", "mode_connexion": "local",
        })
        self.assertEqual(reponse.status_code, 403)
        self.assertNotEqual(Agent.objects.get(pk=self.animateur.pk).email, "moi@exemple.fr")

    def test_dro01_voir_comme_un_animateur_d_un_autre_site_refuse(self):
        with self.assertRaises(voir_comme.CibleRefusee):
            voir_comme.verifier_compte(self.limite, self.animateur)
        self.assertTrue(voir_comme.droits_en_plus(self.limite, self.animateur))

    def test_dro01_animateur_du_meme_site_reste_reglable(self):
        gym_a = creer_activite("Gym A", ens=ensemble(SITE_A))
        autre = creer_agent("animateur", nom="Alix Animatrice", niveau_general=Niveau.AUCUN)
        gym_a.animateurs.add(autre)
        # Une activité animée que la personne connectée peut lire ne compte pas : elle règle les animateurs de son
        # site, les voit comme eux, et peut les choisir pour une autre activité de son site.
        self.assertEqual(droits_en_plus(autre, self.limite), [])
        self.assertTrue(peut_gerer_compte(self.limite, autre))
        voir_comme.verifier_compte(self.limite, autre)
        from administration.forms_referentiels import ActiviteForm

        self.assertIn(autre, ActiviteForm(instance=creer_activite(ens=ensemble(SITE_A)), acteur=self.limite)
                      .fields["animateurs"].queryset)
        # Dès qu'il anime aussi une activité de l'autre site, il n'est plus à sa portée.
        self.chant_b.animateurs.add(autre)
        self.assertFalse(peut_gerer_compte(self.limite, autre))


class Dro02ProfilAgent(TestAvecHeure):
    def test_dro02_profil_agent_livre_avec_les_comptes_sans_parametres_ni_journal(self):
        agent = ModeleDroits.objects.get(code="agent")
        self.assertTrue(agent.comptes)  # choix du propriétaire, version 1.27.0
        for champ in ("parametres", "journal", "donnees_personnelles"):
            self.assertFalse(getattr(agent, champ), champ)
        compte = creer_agent("agent")
        d = Droits(compte)
        self.assertTrue(d.peut_gerer_comptes())
        self.assertFalse(d.peut_gerer_parametres())
        self.assertFalse(d.peut_voir_journal())
        client = Client()
        connecter(client, compte)
        for adresse in ("/administration/collegues/", "/administration/collegues/ajouter/"):
            self.assertEqual(client.get(adresse).status_code, 200, adresse)
        for adresse in ("/administration/parametres/", "/administration/journal/", "/administration/e-mails/"):
            self.assertEqual(client.get(adresse).status_code, 403, adresse)

    def test_dro02_profil_responsable_choisi_par_l_administrateur(self):
        responsable = ModeleDroits.objects.get(code="responsable")
        self.assertTrue(responsable.comptes)
        self.assertTrue(responsable.double_authentification)
        self.assertFalse(responsable.parametres)
        self.assertFalse(responsable.donnees_personnelles)
        admin = creer_agent("administrateur")
        chef = creer_agent("responsable")
        self.assertTrue(peut_donner_droits(admin, responsable))
        # Un responsable ne donne pas le profil Responsable, et ne règle pas un autre responsable.
        self.assertFalse(peut_donner_droits(chef, responsable))
        self.assertFalse(peut_gerer_compte(chef, creer_agent("responsable")))
        self.assertTrue(peut_gerer_compte(chef, creer_agent("agent")))

    def test_dro02_migration_retire_les_droits_du_profil_agent(self):
        from importlib import import_module

        migration = import_module("core.migrations.0036_droits_resserres")
        profil = ModeleDroits.objects.get(code="agent")
        ancien = {**migration.AGENT_AVANT}
        ModeleDroits.objects.filter(pk=profil.pk).update(**ancien)
        creer_agent("administrateur")  # il reste un administrateur
        agent = creer_agent("agent")
        Agent.objects.filter(pk=agent.pk).update(**ancien)
        ajuste = creer_agent("agent")
        Agent.objects.filter(pk=ajuste.pk).update(**{**ancien, "statistiques": False}, profil_ajuste=True)
        migration.resserrer(apps_reelles, None)
        profil.refresh_from_db()
        agent.refresh_from_db()
        ajuste.refresh_from_db()
        for champ in ("comptes", "parametres", "journal"):
            self.assertFalse(getattr(profil, champ), champ)
            self.assertFalse(getattr(agent, champ), champ)
            # Un compte « Agent » ajusté (par exemple limité à un site) perd aussi ces droits, noté au journal.
            self.assertFalse(getattr(ajuste, champ), champ)
        self.assertFalse(agent.profil_ajuste)
        self.assertTrue(ajuste.profil_ajuste)
        self.assertTrue(Evenement.objects.filter(action="droits_modifies", cible_agent=ajuste).exists())
        migration.rendre(apps_reelles, None)
        profil.refresh_from_db()
        agent.refresh_from_db()
        self.assertTrue(profil.comptes and agent.comptes and agent.parametres and agent.journal)

    def test_dro02_migration_sans_administrateur_rien_ne_change_pour_les_comptes(self):
        from importlib import import_module

        migration = import_module("core.migrations.0036_droits_resserres")
        ModeleDroits.objects.filter(code="agent").update(**migration.AGENT_AVANT)
        Agent.objects.all().delete()
        agent = creer_agent("agent")
        migration.resserrer(apps_reelles, None)
        agent.refresh_from_db()
        self.assertTrue(agent.comptes and agent.parametres and agent.journal)
        self.assertTrue(agent.profil_ajuste)


class Dro02Identite(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.admin = creer_agent("administrateur", nom="Alice Admin")
        self.chef = creer_agent("responsable", nom="Romane Responsable")
        self.agent = creer_agent("agent", nom="Claire Fabre", email="claire@exemple.fr")

    def test_dro02_non_administrateur_ne_change_pas_l_email(self):
        with self.assertRaises(comptes.ErreurCompte):
            comptes.modifier_identite(self.chef, self.agent, "Claire Fabre", "moi@exemple.fr", ModeConnexion.LOCAL, "")
        client = Client()
        connecter(client, self.chef)
        client.post(f"/administration/collegues/{self.agent.uuid}/identite/", {
            "nom_complet": "Claire Fabre", "email": "moi@exemple.fr", "mode_connexion": "local",
        })
        self.assertEqual(Agent.objects.get(pk=self.agent.pk).email, "claire@exemple.fr")
        # Le nom reste modifiable.
        client.post(f"/administration/collegues/{self.agent.uuid}/identite/", {
            "nom_complet": "Claire Fabre-Martin", "email": "claire@exemple.fr", "mode_connexion": "local",
        })
        self.assertEqual(Agent.objects.get(pk=self.agent.pk).nom_complet, "Claire Fabre-Martin")

    def test_dro02_non_administrateur_ne_change_ni_le_mode_ni_le_compte_rattache(self):
        # Passer un collègue en connexion Microsoft avec son propre « ID d'objet », puis réinitialiser sa double
        # authentification : ce serait prendre sa place.
        for mode, identifiant in ((ModeConnexion.OIDC, "11111111-2222-3333-4444-555555555555"),
                                  (ModeConnexion.LDAP, "cn=moi")):
            with self.assertRaises(comptes.ErreurCompte):
                comptes.modifier_identite(self.chef, self.agent, "Claire Fabre", "claire@exemple.fr", mode,
                                          identifiant)
        Agent.objects.filter(pk=self.agent.pk).update(mode_connexion=ModeConnexion.OIDC, identifiant_externe="a-b")
        self.agent.refresh_from_db()
        with self.assertRaises(comptes.ErreurCompte):
            comptes.modifier_identite(self.chef, self.agent, "Claire Fabre", "claire@exemple.fr", ModeConnexion.OIDC,
                                      "11111111-2222-3333-4444-555555555555")
        client = Client()
        connecter(client, self.chef)
        client.post(f"/administration/collegues/{self.agent.uuid}/identite/", {
            "nom_complet": "Claire F.", "email": "moi@exemple.fr", "mode_connexion": "local",
            "identifiant_microsoft": "11111111-2222-3333-4444-555555555555",
        })
        self.agent.refresh_from_db()
        self.assertEqual((self.agent.nom_complet, self.agent.email, self.agent.mode_connexion,
                          self.agent.identifiant_externe), ("Claire F.", "claire@exemple.fr", "oidc", "a-b"))

    def test_dro02_avis_a_l_ancienne_adresse_par_la_file(self):
        mail.outbox.clear()
        comptes.modifier_identite(self.admin, self.agent, "Claire Fabre", "claire.fabre@exemple.fr",
                                  ModeConnexion.LOCAL, "")
        avis = EmailEnFile.objects.get(code="agent_avis_compte")
        self.assertEqual(avis.destinataire, "claire@exemple.fr")
        self.assertIn("claire.fabre@exemple.fr", avis.corps)
        self.assertIn("Alice Admin", avis.corps)
        self.assertNotIn("http", avis.corps)  # aucun lien dans l'avis
        self.assertEqual(mail.outbox, [])  # rien n'est envoyé pendant la requête

    def test_dro02_avis_au_changement_de_mode_et_a_la_reinitialisation(self):
        mail.outbox.clear()
        Agent.objects.filter(pk=self.agent.pk).update(mode_connexion=ModeConnexion.LDAP, identifiant_externe="cf")
        self.agent.refresh_from_db()
        comptes.modifier_identite(self.admin, self.agent, "Claire Fabre", "claire@exemple.fr", ModeConnexion.LOCAL, "")
        reinitialiser_double_authentification(self.agent, par=self.chef)
        avis = list(EmailEnFile.objects.filter(code="agent_avis_compte").order_by("cree_le", "pk"))
        self.assertEqual([a.destinataire for a in avis], ["claire@exemple.fr", "claire@exemple.fr"])
        self.assertIn("mode de connexion", avis[0].corps)
        self.assertIn("double authentification", avis[1].corps)
        self.assertEqual(mail.outbox, [])

    def test_dro02_rien_ne_change_pas_d_avis(self):
        comptes.modifier_identite(self.admin, self.agent, "Claire Fabre", "claire@exemple.fr", ModeConnexion.LOCAL, "")
        self.assertFalse(EmailEnFile.objects.filter(code="agent_avis_compte").exists())

