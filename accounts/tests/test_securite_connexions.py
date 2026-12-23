"""Chantier 2 de l'audit du 21 décembre 2026 : double authentification activée par un lien reçu par e-mail (AUT-01),
blocage provoqué et appareil reconnu (AUT-02), mots de passe faciles à deviner (AUT-03), connexion sans code d'un
profil limité au pointage (AUT-04), sessions fermées (DRO-04, DRO-10), essais de mots de passe en série (INT-01).

Les essais d'attaque passent par les pages, comme un vrai attaquant, sur la base de test (aucune connexion à un
serveur réel)."""

import datetime as dt
import itertools
import re
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import Client, TestCase, override_settings

from accounts import activation, appareils, totp
from accounts.tests.test_connexion_sans_indice import REFUS as REFUS_CONNEXION
from accounts.validators import MotDePasseCourantValidator
from core import timeutils
from core.models import (
    Agent,
    EmailEnFile,
    Evenement,
    ModeConnexion,
    ModeleDroits,
    Parametres,
    SessionAgent,
    TentativeConnexion,
)
from core.security import PALIERS_FREIN, SEUIL_ALERTE, lire_plages
from core.services import comptes, emails_agents, sessions
from core.tests.fabriques import connecter, creer_agent

MDP = "Mot-de-passe-Solide-1"
RESEAU_INTERNET = "203.0.113.7"
_PAS = itertools.count(1)


def avec_mfa(agent):
    agent.totp_secret = totp.generate_secret()
    agent.totp_confirme_le = timeutils.now()
    agent.save()
    return agent


def chemin(lien):
    return re.sub(r"^https?://[^/]+", "", lien)


def connexion_complete(client, agent, mdp=MDP):
    """Mot de passe puis code : connexion complète (l'appareil devient reconnu)."""
    reponse = client.post("/connexion/", {"email": agent.email, "mot_de_passe": mdp})
    assert reponse.status_code == 302 and reponse["Location"] == "/connexion/code/", reponse
    agent.refresh_from_db()
    with mock.patch.object(totp, "verify", return_value=totp.time_step() + next(_PAS)):
        reponse = client.post("/connexion/code/", {"code": "123456"})
    assert reponse.status_code == 302, reponse
    return reponse


def secret_affiche(page):
    return re.search(r'class="secret center">([A-Z2-7 ]+)<', page.content.decode()).group(1).replace(" ", "")


class ActivationParLien(TestCase):
    """AUT-01 : le mot de passe seul ne permet plus d'installer la double authentification."""

    def setUp(self):
        self.agent = creer_agent(email="nouveau@exemple.fr")
        self.client = Client()

    def _mot_de_passe(self):
        return self.client.post("/connexion/", {"email": "nouveau@exemple.fr", "mot_de_passe": MDP})

    def test_mot_de_passe_seul_ne_suffit_pas(self):
        comptes.envoyer_acces(self.agent)
        self.assertRedirects(self._mot_de_passe(), "/connexion/activation/", fetch_redirect_response=False)
        page = self.client.get("/connexion/activation/")
        self.assertContains(page, "Ouvrez d’abord le lien reçu par e-mail")
        self.assertNotContains(page, "data:image/svg+xml")
        self.assertNotContains(page, 'class="secret center"')
        self.client.post("/connexion/activation/", {"code": "123456"})
        self.agent.refresh_from_db()
        self.assertFalse(self.agent.a_double_authentification)

    def test_lien_puis_activation_avertissement_et_journal(self):
        message = comptes.envoyer_acces(self.agent)  # mot de passe déjà choisi : lien d'activation seul
        self.assertEqual(message.code, emails_agents.ACTIVATION)
        self.assertNotIn("/activer/", message.corps)  # le lien n'est jamais gardé
        self.agent.refresh_from_db()
        lien = chemin(activation.lien(self.agent))
        self.assertIn(lien.split("/")[-3], emails_agents.corps_a_envoyer(message))
        self.assertRedirects(self.client.get(lien, REMOTE_ADDR=RESEAU_INTERNET), "/connexion/",
                             fetch_redirect_response=False)
        self._mot_de_passe()
        page = self.client.get("/connexion/activation/")
        reponse = self.client.post("/connexion/activation/", {"code": totp.current_code(secret_affiche(page))},
                                   REMOTE_ADDR=RESEAU_INTERNET)
        self.assertContains(reponse, "Vos codes de secours")
        self.agent.refresh_from_db()
        self.assertTrue(self.agent.a_double_authentification)
        evenement = Evenement.objects.get(action="mfa_activee", cible_agent=self.agent)
        self.assertEqual(evenement.details["ip"], RESEAU_INTERNET)
        avertissement = EmailEnFile.objects.get(agent=self.agent, code=emails_agents.AVIS_COMPTE)
        self.assertIn("la double authentification a été activée", avertissement.corps)
        self.assertIn(RESEAU_INTERNET, avertissement.corps)
        # Le lien ne sert qu'une fois.
        self.assertEqual(Client().get(lien).status_code, 400)

    def test_lien_valable_72_heures(self):
        comptes.envoyer_acces(self.agent)
        self.agent.refresh_from_db()
        lien = chemin(activation.lien(self.agent))
        plus_tard = timeutils.now() + dt.timedelta(hours=72, minutes=1)
        with mock.patch("core.timeutils.now", return_value=plus_tard):
            self.assertContains(self.client.get(lien), "Ce lien ne fonctionne plus", status_code=400)

    def test_preuve_perdue_apres_72_heures(self):
        comptes.envoyer_acces(self.agent)
        self.agent.refresh_from_db()
        self.client.get(chemin(activation.lien(self.agent)))
        plus_tard = timeutils.now() + dt.timedelta(hours=73)
        with mock.patch("core.timeutils.now", return_value=plus_tard):
            self._mot_de_passe()
            page = self.client.get("/connexion/activation/")
        self.assertContains(page, "Le délai de 3 jours pour activer la double authentification est passé")

    def test_nouveau_lien_annule_l_ancien(self):
        comptes.envoyer_acces(self.agent)
        self.agent.refresh_from_db()
        ancien = chemin(activation.lien(self.agent))
        with mock.patch("core.timeutils.now", return_value=timeutils.now() + dt.timedelta(seconds=5)):
            comptes.envoyer_acces(self.agent)
        self.assertEqual(self.client.get(ancien).status_code, 400)

    def test_lien_du_mot_de_passe_prouve_la_boite(self):
        self.agent.set_unusable_password()
        self.agent.save()
        message = comptes.envoyer_acces(self.agent)
        self.assertEqual(message.code, emails_agents.INVITATION)
        lien = chemin(emails_agents.corps_a_envoyer(message).split("\n")[4])
        self.client.post(lien, {"mot_de_passe": "Trois-Pommes-Vertes!", "confirmation": "Trois-Pommes-Vertes!"})
        self.client.post("/connexion/", {"email": "nouveau@exemple.fr", "mot_de_passe": "Trois-Pommes-Vertes!"})
        self.assertContains(self.client.get("/connexion/activation/"), "data:image/svg+xml")

    def test_lien_d_un_autre_compte_refuse(self):
        autre = creer_agent(email="autre@exemple.fr")
        comptes.envoyer_acces(autre)
        comptes.envoyer_acces(self.agent)
        autre.refresh_from_db()
        self.client.get(chemin(activation.lien(autre)))
        self._mot_de_passe()
        self.assertContains(self.client.get("/connexion/activation/"), "Ouvrez d’abord le lien reçu par e-mail")

    def test_compte_de_l_annuaire_recoit_le_lien(self):
        agent = Agent.objects.create(email="jean@ex.fr", nom_complet="Jean", mode_connexion=ModeConnexion.LDAP,
                                     identifiant_externe="guid")
        message = comptes.envoyer_acces(agent)
        self.assertEqual(message.code, emails_agents.BIENVENUE)
        agent.refresh_from_db()
        self.assertIn(chemin(activation.lien(agent)), emails_agents.corps_a_envoyer(message))

    def test_createadmin_ouvre_l_activation(self):
        from io import StringIO

        call_command("createadmin", email="premiere@exemple.fr", nom="Première", sans_email=True,
                     stdout=StringIO())
        self.assertTrue(activation.ouverte(Agent.objects.get(email="premiere@exemple.fr")))

    def test_reinitialisation(self):
        agent = avec_mfa(creer_agent(email="lea@exemple.fr"))
        client_agent = Client()
        connecter(client_agent, agent)
        self.assertEqual(client_agent.get("/accueil/").status_code, 200)
        admin = Client()
        connecter(admin, creer_agent("administrateur"))
        admin.post(f"/administration/collegues/{agent.uuid}/reinitialiser/")
        agent.refresh_from_db()
        self.assertFalse(agent.a_double_authentification)
        self.assertTrue(activation.ouverte(agent))
        codes = set(EmailEnFile.objects.filter(agent=agent).values_list("code", flat=True))
        self.assertEqual(codes, {emails_agents.AVIS_COMPTE, emails_agents.ACTIVATION})
        self.assertEqual(client_agent.get("/accueil/").status_code, 302)  # sessions fermées


class AppareilReconnu(TestCase):
    """AUT-02 : n'importe qui peut faire suspendre un compte, mais plus sur l'appareil habituel de l'agent."""

    def setUp(self):
        self.agent = avec_mfa(creer_agent(email="claire@exemple.fr"))
        self.habituel = Client(REMOTE_ADDR="198.51.100.10")
        connexion_complete(self.habituel, self.agent)
        self.habituel.post("/connexion/deconnexion/")

    def _bloquer_le_compte(self, adresse="203.0.113.50"):
        attaquant = Client(REMOTE_ADDR=adresse)
        for _ in range(5):
            attaquant.post("/connexion/", {"email": "claire@exemple.fr", "mot_de_passe": "faux"})
        self.agent.refresh_from_db()
        self.assertIsNotNone(self.agent.verrouille_jusqua)

    def test_blocage_provoque_sans_effet_sur_l_appareil_habituel(self):
        self._bloquer_le_compte()
        reponse = self.habituel.post("/connexion/", {"email": "claire@exemple.fr", "mot_de_passe": MDP})
        self.assertRedirects(reponse, "/connexion/code/", fetch_redirect_response=False)
        # Un autre appareil reste bloqué.
        autre = Client(REMOTE_ADDR="198.51.100.11")
        reponse = autre.post("/connexion/", {"email": "claire@exemple.fr", "mot_de_passe": MDP})
        self.assertContains(reponse, REFUS_CONNEXION)  # même message que tout refus (AUT-05)

    def test_appareil_habituel_derriere_une_adresse_bloquee(self):
        attaquant = Client(REMOTE_ADDR="198.51.100.10")
        for n in range(20):
            attaquant.post("/connexion/", {"email": f"inconnu{n}@exemple.fr", "mot_de_passe": "faux"})
        self.assertContains(attaquant.post("/connexion/", {"email": "claire@exemple.fr", "mot_de_passe": MDP}),
                            "Trop d’essais depuis cet appareil")
        reponse = self.habituel.post("/connexion/", {"email": "claire@exemple.fr", "mot_de_passe": MDP})
        self.assertRedirects(reponse, "/connexion/code/", fetch_redirect_response=False)

    def test_plafond_propre_a_l_appareil(self):
        for _ in range(appareils.ESSAIS_PAR_QUART_D_HEURE):
            self.habituel.post("/connexion/", {"email": "claire@exemple.fr", "mot_de_passe": "faux"})
        self.agent.refresh_from_db()
        self.assertIsNone(self.agent.verrouille_jusqua)  # échecs comptés pour l'appareil seulement
        for _ in range(5):
            self.habituel.post("/connexion/", {"email": "claire@exemple.fr", "mot_de_passe": "faux"})
        self.agent.refresh_from_db()
        self.assertIsNotNone(self.agent.verrouille_jusqua)  # au-delà du plafond : appareil inconnu
        self.assertTrue(Evenement.objects.filter(action="appareil_plafond").exists())

    def test_cookie_sans_effet_apres_fermeture_des_sessions(self):
        sessions.fermer_toutes_les_sessions(self.agent)
        self._bloquer_le_compte()
        reponse = self.habituel.post("/connexion/", {"email": "claire@exemple.fr", "mot_de_passe": MDP})
        self.assertContains(reponse, REFUS_CONNEXION)  # même message que tout refus (AUT-05)

    def test_cookie_faux_ou_d_un_autre_compte(self):
        self._bloquer_le_compte()
        autre = avec_mfa(creer_agent(email="paul@exemple.fr"))
        client = Client()
        connexion_complete(client, autre)
        client.post("/connexion/deconnexion/")
        reponse = client.post("/connexion/", {"email": "claire@exemple.fr", "mot_de_passe": MDP})
        self.assertContains(reponse, REFUS_CONNEXION)  # même message que tout refus (AUT-05)
        client.cookies[appareils.NOM_COOKIE] = "abc:def"
        reponse = client.post("/connexion/", {"email": "claire@exemple.fr", "mot_de_passe": MDP})
        self.assertContains(reponse, REFUS_CONNEXION)  # même message que tout refus (AUT-05)

    def test_bouton_debloquer(self):
        self._bloquer_le_compte()
        admin = Client()
        connecter(admin, creer_agent("administrateur"))
        self.assertContains(admin.get(f"/administration/collegues/{self.agent.uuid}/"), "Débloquer")
        admin.post(f"/administration/collegues/{self.agent.uuid}/debloquer/")
        self.agent.refresh_from_db()
        self.assertIsNone(self.agent.verrouille_jusqua)
        self.assertEqual(self.agent.echecs_connexion, 0)
        self.assertTrue(Evenement.objects.filter(action="compte_debloque", cible_agent=self.agent).exists())


class MotsDePasseFaciles(TestCase):
    """AUT-03."""

    def setUp(self):
        self.validateur = MotDePasseCourantValidator()

    def refuse(self, mot_de_passe):
        from django.core.exceptions import ValidationError

        with self.assertRaises(ValidationError, msg=mot_de_passe):
            self.validateur.validate(mot_de_passe)

    def test_refuses(self):
        annee = timeutils.today().year
        for mot in ("Azerty123456!", "P@ssw0rd-2026!", f"Montlucon{annee}!", f"Seniors-Mairie-{annee}",
                    "Soleil2026!!!", "Marseille13013!", "SoleilSoleil1!", "Aaaa-Bbbb-1234", "M0tDeP@sse-123",
                    f"M0ntluc0n{annee}", "Abc!Abc!Abc!", "Chouchou-1234!", "Jardin-123456!", "!QAZ2wsx#EDC"):
            with self.subTest(mot):
                self.refuse(mot)

    def test_acceptes(self):
        for mot in ("Trois-Pommes-Vertes!", "Jardin-Lune-Vélo42", "MaisonBleue-Montlucon", "correct-Cheval-agrafe-9"):
            with self.subTest(mot):
                self.validateur.validate(mot)

    def test_compromis_du_fichier_livre(self):
        self.refuse("!QAZxsw2#EDCvfr4")  # dans les listes publiques de mots de passe volés

    def test_fichier_de_la_dsi(self):
        import hashlib
        import tempfile

        from accounts import validators

        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as fichier:
            fichier.write(hashlib.sha1(b"Trois-Pommes-Vertes!").hexdigest().upper() + ":12\n")  # noqa: S324
        with override_settings(SENIORS_EMPREINTES_COMPROMISES=fichier.name):
            self.refuse("Trois-Pommes-Vertes!")
        validators._empreintes_compromises.cache_clear()

    def test_page_choisir_mot_de_passe(self):
        agent = creer_agent()
        agent.set_unusable_password()
        agent.save()
        message = comptes.envoyer_acces(agent)
        lien = chemin(emails_agents.corps_a_envoyer(message).split("\n")[4])
        reponse = Client().post(lien, {"mot_de_passe": "Azerty-123456", "confirmation": "Azerty-123456"})
        self.assertContains(reponse, "trop courant")


@override_settings(SENIORS_OIDC_TRUST_MFA=False)
class ConnexionSansCodeLimitee(TestCase):
    """AUT-04 : sans code seulement depuis le réseau de la collectivité ou une tablette reconnue."""

    def setUp(self):
        ModeleDroits.objects.filter(code="animateur").update(double_authentification=False)
        self.agent = creer_agent("animateur", email="lea@exemple.fr")

    def _connexion(self, client):
        return client.post("/connexion/", {"email": "lea@exemple.fr", "mot_de_passe": MDP})

    def test_depuis_internet_le_code_est_demande(self):
        client = Client(REMOTE_ADDR=RESEAU_INTERNET)
        self.assertRedirects(self._connexion(client), "/connexion/activation/", fetch_redirect_response=False)
        self.assertEqual(client.get("/accueil/").status_code, 302)

    def test_depuis_le_reseau_de_la_collectivite(self):
        Parametres.objects.update_or_create(pk=1, defaults={"reseau_collectivite": "203.0.113.0/24"})
        client = Client(REMOTE_ADDR=RESEAU_INTERNET)
        self.assertRedirects(self._connexion(client), "/accueil/", fetch_redirect_response=False)

    def test_depuis_une_tablette_reconnue(self):
        tablette = Client(REMOTE_ADDR=RESEAU_INTERNET)
        collegue = avec_mfa(creer_agent(email="paul@exemple.fr"))
        connexion_complete(tablette, collegue)
        tablette.post("/connexion/deconnexion/")
        self.assertRedirects(self._connexion(tablette), "/accueil/", fetch_redirect_response=False)
        self.assertTrue(SessionAgent.objects.filter(agent=self.agent, sans_code=True).exists())

    def test_tablette_partagee_reste_reconnue(self):
        tablette = Client(REMOTE_ADDR=RESEAU_INTERNET)
        collegue = avec_mfa(creer_agent(email="paul@exemple.fr"))
        connexion_complete(tablette, collegue)
        tablette.post("/connexion/deconnexion/")
        for _ in range(appareils.ESSAIS_PAR_JOUR + 1):
            self.assertRedirects(self._connexion(tablette), "/accueil/", fetch_redirect_response=False)
            tablette.post("/connexion/deconnexion/")

    def test_plages_validees(self):
        self.assertEqual([str(p) for p in lire_plages("192.0.2.0/24\n# commentaire\n2001:db8::/48")],
                         ["192.0.2.0/24", "2001:db8::/48"])
        for faux in ("192.0.2.0/33", "pas une adresse", "0.0.0.0/0", "::/8"):
            with self.subTest(faux), self.assertRaises(ValueError):
                lire_plages(faux)

    def test_ecran_reserve_a_l_administrateur(self):
        gestionnaire = Client()
        connecter(gestionnaire, creer_agent("gestionnaire", comptes=True, parametres=True))
        self.assertEqual(gestionnaire.get("/administration/parametres/securite/").status_code, 403)
        self.assertNotContains(gestionnaire.get("/administration/parametres/"), "sécurité des connexions")
        admin = Client()
        connecter(admin, creer_agent("administrateur"))
        reponse = admin.post("/administration/parametres/securite/",
                             {"alerte_securite_email": "", "reseau_collectivite": "0.0.0.0/0"})
        self.assertContains(reponse, "trop large")
        admin.post("/administration/parametres/securite/",
                   {"alerte_securite_email": "dsi@exemple.fr", "reseau_collectivite": "192.0.2.7/24"})
        parametres = Parametres.charger()
        self.assertEqual(parametres.reseau_collectivite, "192.0.2.0/24")
        self.assertEqual(parametres.alerte_securite_email, "dsi@exemple.fr")

    def test_avertissement_rouge_sur_le_profil(self):
        admin = Client()
        connecter(admin, creer_agent("administrateur"))
        page = admin.get("/administration/profils/animateur/")
        self.assertContains(page, "Double authentification facultative : à réserver aux tablettes de pointage")
        self.assertContains(page, 'class="notice r mt16"')


class SessionsFermees(TestCase):
    """DRO-04 et DRO-10 : les sessions ouvertes ne survivent plus aux changements du compte."""

    def setUp(self):
        self.agent = creer_agent(email="claire@exemple.fr")
        self.client_agent = Client()
        connecter(self.client_agent, self.agent)
        self.admin = Client()
        connecter(self.admin, creer_agent("administrateur"))

    def connecte(self):
        return self.client_agent.get("/accueil/").status_code == 200

    def test_desactivation_puis_reactivation(self):
        self.assertTrue(self.connecte())
        self.admin.post(f"/administration/collegues/{self.agent.uuid}/desactiver/")
        self.admin.post(f"/administration/collegues/{self.agent.uuid}/reactiver/")
        self.assertFalse(self.connecte())

    def test_changement_d_adresse(self):
        comptes.modifier_identite(None, self.agent, self.agent.nom_complet, "nouvelle@exemple.fr",
                                  ModeConnexion.LOCAL, "")
        self.assertFalse(self.connecte())

    def test_perte_de_droits(self):
        droits = {**self.agent.droits_dict(), "statistiques": False}
        comptes.regler_droits(None, self.agent, droits, {})
        self.assertFalse(self.connecte())

    def test_droits_en_plus_ne_ferment_pas(self):
        agent = creer_agent("animateur")
        client = Client()
        connecter(client, agent)
        comptes.regler_droits(None, agent, {**agent.droits_dict(), "statistiques": True}, {})
        self.assertEqual(client.get("/accueil/").status_code, 200)

    def test_mot_de_passe_choisi_par_lien(self):
        from accounts.mails import lien_mot_de_passe

        Client().post(chemin(lien_mot_de_passe(self.agent)),
                      {"mot_de_passe": "Trois-Pommes-Vertes!", "confirmation": "Trois-Pommes-Vertes!"})
        self.assertFalse(self.connecte())

    def test_changer_son_mot_de_passe_garde_cette_session(self):
        autre = Client()
        connecter(autre, self.agent)
        self.client_agent.post("/mon-compte/mot-de-passe/", {
            "actuel": MDP, "mot_de_passe": "Trois-Pommes-Vertes!", "confirmation": "Trois-Pommes-Vertes!"})
        self.assertTrue(self.connecte())
        self.assertEqual(autre.get("/accueil/").status_code, 302)

    def test_liste_et_fermeture_pour_tous_les_modes(self):
        for mode in (ModeConnexion.LOCAL, ModeConnexion.LDAP, ModeConnexion.OIDC):
            with self.subTest(mode):
                agent = creer_agent(email=f"{mode}@exemple.fr")
                Agent.objects.filter(pk=agent.pk).update(mode_connexion=mode,
                                                         identifiant_externe="" if mode == "local" else "id")
                tablette = Client(REMOTE_ADDR="198.51.100.20", HTTP_USER_AGENT=(
                    "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"))
                connecter(tablette, agent)
                session = tablette.session
                from django.test import RequestFactory

                requete = RequestFactory().get("/", REMOTE_ADDR="198.51.100.20",
                                               HTTP_USER_AGENT="Mozilla/5.0 (Linux; Android 14) Chrome/131.0")
                requete.session = session
                requete.client_ip = "198.51.100.20"
                sessions.enregistrer(requete, agent)
                session.save()
                fiche = self.admin.get(f"/administration/collegues/{agent.uuid}/")
                self.assertContains(fiche, "Chrome sur Android")
                self.assertContains(fiche, "198.51.100.20")
                self.admin.post(f"/administration/collegues/{agent.uuid}/fermer-sessions/")
                self.assertEqual(tablette.get("/accueil/").status_code, 302)
                self.assertContains(self.admin.get(f"/administration/collegues/{agent.uuid}/"),
                                    "Aucune session ouverte en ce moment")

    def test_copie_ancienne_du_compte_ne_rouvre_pas_les_sessions(self):
        copie = Agent.objects.get(pk=self.agent.pk)
        sessions.fermer_toutes_les_sessions(self.agent)
        copie.nom_complet = "Claire Martin"
        copie.save()  # enregistrement complet d'une copie lue avant la fermeture
        self.assertFalse(self.connecte())

    def test_deconnexion_retire_la_ligne(self):
        agent = avec_mfa(creer_agent(email="paul@exemple.fr"))
        client = Client()
        connexion_complete(client, agent)
        self.assertEqual(SessionAgent.objects.filter(agent=agent).count(), 1)
        client.post("/connexion/deconnexion/")
        self.assertEqual(SessionAgent.objects.filter(agent=agent).count(), 0)

    def test_etape_du_code_fermee_aussi(self):
        agent = avec_mfa(creer_agent(email="paul@exemple.fr"))
        client = Client()
        client.post("/connexion/", {"email": agent.email, "mot_de_passe": MDP})
        sessions.fermer_toutes_les_sessions(agent)
        self.assertRedirects(client.get("/connexion/code/"), "/connexion/", fetch_redirect_response=False)


class EssaisEnSerie(TestCase):
    """INT-01 : un mot de passe courant essayé sur beaucoup de comptes, depuis beaucoup d'adresses.

    Reproduction de l'attaque mesurée lors de l'audit : 60 essais sur 30 comptes, deux essais par adresse IP. Avant la
    correction, aucun n'était refusé avant la vérification du mot de passe et personne n'était prévenu."""

    def setUp(self):
        self.comptes = [creer_agent(email=f"agent{n}@essai.fr") for n in range(30)]
        self.admin = creer_agent("administrateur", email="admin@exemple.fr")

    def attaque(self, essais=60):
        freines = 0
        for n in range(essais):
            client = Client(REMOTE_ADDR=f"198.51.100.{n // 2 + 1}")
            reponse = client.post("/connexion/", {"email": self.comptes[n % 30].email, "mot_de_passe": "Soleil2026!"})
            freines += "Beaucoup d’essais de connexion en ce moment" in reponse.content.decode()
        return freines

    def test_attaque_freinee_et_administrateur_prevenu(self):
        freines = self.attaque()
        self.assertGreater(freines, 0)
        for agent in self.comptes:
            agent.refresh_from_db()
            self.assertIsNone(agent.verrouille_jusqua)  # le verrou par compte, seul, ne voyait rien
        alerte = Evenement.objects.get(action="essais_en_serie")
        self.assertGreaterEqual(alerte.details["echecs"], SEUIL_ALERTE)
        courriel = EmailEnFile.objects.get(code=emails_agents.ALERTE_SECURITE)
        self.assertEqual(courriel.agent, self.admin)

    def test_une_seule_alerte_par_heure_vers_l_adresse_reglee(self):
        Parametres.objects.update_or_create(pk=1, defaults={"alerte_securite_email": "dsi@exemple.fr"})
        self.attaque()
        self.attaque()
        courriels = EmailEnFile.objects.filter(code=emails_agents.ALERTE_SECURITE)
        self.assertEqual([c.destinataire for c in courriels], ["dsi@exemple.fr"])
        self.assertIsNone(courriels[0].agent)
        self.assertTrue(emails_agents.encore_utile(courriels[0]))

    def test_l_appareil_reconnu_n_est_pas_freine(self):
        agent = avec_mfa(creer_agent(email="claire@exemple.fr"))
        habituel = Client(REMOTE_ADDR="192.0.2.44")
        connexion_complete(habituel, agent)
        habituel.post("/connexion/deconnexion/")
        TentativeConnexion.objects.bulk_create(
            [TentativeConnexion(ip=f"198.51.100.{n % 200 + 1}") for n in range(PALIERS_FREIN[0][0])])
        bloque = Client(REMOTE_ADDR="192.0.2.45")
        bloque.post("/connexion/", {"email": "x@exemple.fr", "mot_de_passe": "faux"})
        reponse = bloque.post("/connexion/", {"email": agent.email, "mot_de_passe": MDP})
        self.assertContains(reponse, "Beaucoup d’essais de connexion en ce moment")
        reponse = habituel.post("/connexion/", {"email": agent.email, "mot_de_passe": MDP})
        self.assertRedirects(reponse, "/connexion/code/", fetch_redirect_response=False)

    def test_sans_attaque_pas_de_frein(self):
        client = Client()
        for _ in range(3):
            client.post("/connexion/", {"email": "agent1@essai.fr", "mot_de_passe": "faux"})
        reponse = client.post("/connexion/", {"email": "agent1@essai.fr", "mot_de_passe": MDP})
        self.assertNotContains(reponse, "Beaucoup d’essais", status_code=302)
        self.assertFalse(Evenement.objects.filter(action="essais_en_serie").exists())


class CorrectionsApresRelecture(TestCase):
    """Défauts trouvés par la relecture séparée du chantier 2."""

    def test_un_attaquant_ne_prend_pas_la_part_des_autres(self):
        """Frein : l'attaquant qui tape sans cesse l'adresse d'un compte suspendu ne bloque pas les autres réseaux."""
        victime = creer_agent(email="victime@exemple.fr")
        Agent.objects.filter(pk=victime.pk).update(verrouille_jusqua=timeutils.now() + dt.timedelta(hours=1))
        TentativeConnexion.objects.bulk_create([TentativeConnexion(ip=f"198.51.100.{n}") for n in range(1, 40)])
        attaquant = Client(REMOTE_ADDR="203.0.113.9")
        legitime = creer_agent(email="legit@exemple.fr")
        base = timeutils.now()
        freines = 0
        for i in range(10):
            t = base + dt.timedelta(seconds=i * 3)
            with mock.patch("core.timeutils.now", return_value=t):
                attaquant.post("/connexion/", {"email": "victime@exemple.fr", "mot_de_passe": "x"})
            with mock.patch("core.timeutils.now", return_value=t + dt.timedelta(milliseconds=10)):
                reponse = Client(REMOTE_ADDR="192.0.2.1").post(
                    "/connexion/", {"email": legitime.email, "mot_de_passe": MDP})
            freines += "Beaucoup d’essais" in reponse.content.decode()
        self.assertLessEqual(freines, 1)  # le premier essai de ce réseau a pu tomber dans l'intervalle
        # Les essais sur un compte suspendu comptent comme des échecs pour l'adresse de l'attaquant.
        self.assertGreaterEqual(TentativeConnexion.objects.filter(ip="203.0.113.9").count(), 1)

    def test_meme_reseau_freine(self):
        TentativeConnexion.objects.bulk_create([TentativeConnexion(ip=f"198.51.100.{n}") for n in range(1, 40)])
        premier = Client(REMOTE_ADDR="203.0.113.10").post("/connexion/", {"email": "x@e.fr", "mot_de_passe": "x"})
        second = Client(REMOTE_ADDR="203.0.113.11").post("/connexion/", {"email": "y@e.fr", "mot_de_passe": "x"})
        self.assertNotContains(premier, "Beaucoup d’essais")
        self.assertContains(second, "Beaucoup d’essais")

    def test_reseau_de_la_collectivite_jamais_freine(self):
        Parametres.objects.update_or_create(pk=1, defaults={"reseau_collectivite": "203.0.113.0/24"})
        TentativeConnexion.objects.bulk_create([TentativeConnexion(ip=f"198.51.100.{n}") for n in range(1, 40)])
        for n in (10, 11, 12):
            reponse = Client(REMOTE_ADDR=f"203.0.113.{n}").post("/connexion/", {"email": "x@e.fr", "mot_de_passe": "x"})
            self.assertNotContains(reponse, "Beaucoup d’essais")

    def test_appliquer_un_profil_qui_retire_un_secteur_ferme_les_sessions(self):
        from core.models import DroitSecteur, Ensemble

        agent = creer_agent("animateur", email="a@exemple.fr")
        DroitSecteur.objects.create(agent=agent, ensemble=Ensemble.objects.first(), niveau="modification")
        client = Client()
        connecter(client, agent)
        comptes.appliquer_modele(None, agent, ModeleDroits.objects.get(code="animateur"))
        self.assertEqual(client.get("/accueil/").status_code, 302)

    @override_settings(SENIORS_OIDC_TRUST_MFA=False)
    def test_session_sans_code_ne_rend_pas_l_appareil_reconnu(self):
        ModeleDroits.objects.filter(code="animateur").update(double_authentification=False)
        Parametres.objects.update_or_create(pk=1, defaults={"reseau_collectivite": "192.0.2.0/24"})
        agent = creer_agent("animateur", email="lea@exemple.fr")
        portable = Client(REMOTE_ADDR="192.0.2.5")
        self.assertEqual(portable.post("/connexion/", {"email": agent.email, "mot_de_passe": MDP})["Location"],
                         "/accueil/")
        portable.post("/mon-compte/mot-de-passe/", {"actuel": MDP, "mot_de_passe": "Trois-Pommes-Vertes!",
                                                    "confirmation": "Trois-Pommes-Vertes!"})
        self.assertNotIn(appareils.NOM_COOKIE, portable.cookies)

    def test_rappel_du_reseau_a_indiquer(self):
        # Comptes sans code et réseau de la collectivité vide : dit à l'administrateur et à la fin de la mise à jour.
        def dit():
            sortie = StringIO()
            call_command("verifier_comptes_sans_code", stdout=sortie)
            return sortie.getvalue()

        administrateur = Client()
        connecter(administrateur, creer_agent("administrateur", email="chef@exemple.fr"))
        creer_agent("animateur", email="lea@exemple.fr")
        self.assertEqual(dit(), "")
        self.assertNotContains(administrateur.get("/administration/"), "sans code de sécurité")
        ModeleDroits.objects.filter(code="animateur").update(double_authentification=False)
        self.assertIn("1 compte(s) dispensé(s)", dit())
        self.assertContains(administrateur.get("/administration/"), "1 collègue se connecte sans code de sécurité")
        Parametres.objects.update_or_create(pk=1, defaults={"reseau_collectivite": "192.0.2.0/24"})
        self.assertEqual(dit(), "")
        self.assertNotContains(administrateur.get("/administration/"), "sans code de sécurité")

    @override_settings(SENIORS_OIDC_TRUST_MFA=False)
    def test_pointeur_protege_sur_la_tablette(self):
        ModeleDroits.objects.filter(code="animateur").update(double_authentification=False)
        agent = creer_agent("animateur", email="lea@exemple.fr")
        tablette = Client(REMOTE_ADDR=RESEAU_INTERNET)
        connexion_complete(tablette, avec_mfa(creer_agent(email="paul@exemple.fr")))
        tablette.post("/connexion/deconnexion/")
        attaquant = Client(REMOTE_ADDR="198.51.100.77")
        for _ in range(5):
            attaquant.post("/connexion/", {"email": agent.email, "mot_de_passe": "faux"})
        agent.refresh_from_db()
        self.assertIsNotNone(agent.verrouille_jusqua)
        reponse = tablette.post("/connexion/", {"email": agent.email, "mot_de_passe": MDP})
        self.assertRedirects(reponse, "/accueil/", fetch_redirect_response=False)

    def test_plafond_de_la_tablette_pour_le_pointeur(self):
        ModeleDroits.objects.filter(code="animateur").update(double_authentification=False)
        agent = creer_agent("animateur", email="lea@exemple.fr")
        tablette = Client(REMOTE_ADDR=RESEAU_INTERNET)
        connexion_complete(tablette, avec_mfa(creer_agent(email="paul@exemple.fr")))
        tablette.post("/connexion/deconnexion/")
        for _ in range(appareils.ESSAIS_PAR_QUART_D_HEURE):
            tablette.post("/connexion/", {"email": agent.email, "mot_de_passe": "faux"})
        agent.refresh_from_db()
        self.assertIsNone(agent.verrouille_jusqua)  # échecs comptés pour la tablette seulement
        for _ in range(5):
            tablette.post("/connexion/", {"email": agent.email, "mot_de_passe": "faux"})
        agent.refresh_from_db()
        self.assertIsNotNone(agent.verrouille_jusqua)  # au-delà du plafond, règles ordinaires

    def test_une_connexion_ne_compte_qu_un_essai(self):
        from core.models import EssaiAppareil

        agent = avec_mfa(creer_agent(email="claire@exemple.fr"))
        client = Client()
        connexion_complete(client, agent)
        client.post("/connexion/deconnexion/")
        EssaiAppareil.objects.all().delete()
        connexion_complete(client, agent)
        self.assertEqual(EssaiAppareil.objects.count(), 1)
        client.post("/connexion/deconnexion/")
        client.post("/connexion/", {"email": agent.email, "mot_de_passe": MDP})
        client.post("/connexion/code/", {"code": "000000"})  # code faux : compté
        self.assertEqual(EssaiAppareil.objects.count(), 3)

    def test_compte_de_l_annuaire_reste_suspendu_sur_l_appareil_reconnu(self):
        from accounts import services

        agent = avec_mfa(creer_agent(email="jean@exemple.fr"))
        client = Client()
        connexion_complete(client, agent)
        client.post("/connexion/deconnexion/")
        Agent.objects.filter(pk=agent.pk).update(mode_connexion=ModeConnexion.LDAP, identifiant_externe="guid",
                                                 verrouille_jusqua=timeutils.now() + dt.timedelta(minutes=30))
        agent.refresh_from_db()
        with mock.patch.object(services.directory, "authentifier") as annuaire:
            reponse = client.post("/connexion/", {"email": agent.email, "mot_de_passe": MDP})
        self.assertContains(reponse, REFUS_CONNEXION)  # même message que tout refus (AUT-05)
        annuaire.assert_not_called()

    def test_preuve_dans_une_nouvelle_session(self):
        agent = creer_agent(email="nouveau@exemple.fr")
        comptes.envoyer_acces(agent)
        agent.refresh_from_db()
        client = Client()
        client.get("/connexion/")
        posee = client.session.session_key
        client.get(chemin(activation.lien(agent)))
        self.assertNotEqual(client.session.session_key, posee)

    def test_lien_d_activation_masque_dans_les_journaux(self):
        import logging

        from core.logs import MasquerJetons

        agent = creer_agent(email="nouveau@exemple.fr")
        comptes.envoyer_acces(agent)
        agent.refresh_from_db()
        lien = chemin(activation.lien(agent))
        self.assertTrue(lien.startswith("/connexion/mot-de-passe/"))
        enregistrement = logging.LogRecord("x", logging.INFO, "", 0, f"GET {lien} 200", None, None)
        MasquerJetons().filter(enregistrement)
        self.assertNotIn(lien.split("/")[-2], enregistrement.getMessage())

    def test_plages_qui_contiennent_le_frontal_refusees(self):
        for faux in ("127.0.0.0/8", "::ffff:192.0.2.0/120"):
            with self.subTest(faux), self.assertRaises(ValueError):
                lire_plages(faux)
        with self.assertRaises(ValueError):
            lire_plages("10.1.2.0/24", mandataires=["10.1.2.3"])

    def test_acces_externe_deja_active_sans_lien(self):
        agent = avec_mfa(Agent.objects.create(email="ines@ex.fr", nom_complet="Inès",
                                              mode_connexion=ModeConnexion.OIDC, identifiant_externe="oid"))
        message = comptes.envoyer_acces(agent)
        self.assertNotIn(emails_agents.LIEN, message.corps)
        self.assertTrue(emails_agents.encore_utile(message))

    def test_lien_d_acces_externe_perime_n_est_pas_envoye(self):
        agent = Agent.objects.create(email="ines@ex.fr", nom_complet="Inès", mode_connexion=ModeConnexion.OIDC,
                                     identifiant_externe="oid")
        message = comptes.envoyer_acces(agent)
        with mock.patch("core.timeutils.now", return_value=timeutils.now() + dt.timedelta(hours=73)):
            self.assertFalse(emails_agents.encore_utile(message))
