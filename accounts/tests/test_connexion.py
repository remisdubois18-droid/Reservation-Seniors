"""Connexion des agents : mot de passe, double authentification obligatoire, codes de secours, verrouillage."""

import datetime as dt
import re
from unittest import mock

from django.core import mail
from django.test import Client, TestCase

from accounts import codes_secours, totp
from accounts.mails import lien_mot_de_passe, traiter_demandes
from core import timeutils
from core.middleware import SESSION_ACTIVITE
from core.models import Agent, EmailEnFile, Evenement, Parametres, TentativeConnexion
from core.services import emails_agents
from core.tests.fabriques import connecter, creer_agent

MDP = "Mot-de-passe-Solide-1"


def avec_mfa(agent):
    agent.totp_secret = totp.generate_secret()
    agent.totp_confirme_le = timeutils.now()
    agent.save()
    return agent


class Connexion(TestCase):
    def setUp(self):
        self.client = Client()
        self.agent = avec_mfa(creer_agent(email="claire@exemple.fr"))

    def _mot_de_passe(self, mdp=MDP, email="claire@exemple.fr"):
        return self.client.post("/connexion/", {"email": email, "mot_de_passe": mdp})

    def test_parcours_complet_mot_de_passe_puis_code(self):
        reponse = self._mot_de_passe()
        self.assertRedirects(reponse, "/connexion/code/", fetch_redirect_response=False)
        # Pas encore connecté : les pages restent fermées.
        self.assertEqual(self.client.get("/accueil/").status_code, 302)
        code = totp.current_code(self.agent.totp_secret)
        reponse = self.client.post("/connexion/code/", {"code": code})
        self.assertRedirects(reponse, "/accueil/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/accueil/").status_code, 200)
        self.assertTrue(Evenement.objects.filter(action="connexion", cible_agent=self.agent).exists())

    def test_mauvais_mot_de_passe(self):
        reponse = self._mot_de_passe("faux")
        self.assertContains(reponse, "Connexion refusée : vérifiez l’adresse e-mail et le mot de passe.")
        self.agent.refresh_from_db()
        self.assertEqual(self.agent.echecs_connexion, 1)

    def test_compte_inconnu_meme_message(self):
        reponse = self._mot_de_passe(email="inconnu@exemple.fr")
        self.assertContains(reponse, "Connexion refusée : vérifiez l’adresse e-mail et le mot de passe.")

    def test_verrouillage_progressif_apres_5_echecs(self):
        for _ in range(5):
            self._mot_de_passe("faux")
        self.agent.refresh_from_db()
        self.assertIsNotNone(self.agent.verrouille_jusqua)
        reponse = self._mot_de_passe()  # même le bon mot de passe est refusé pendant la suspension
        # Même message qu'un mauvais mot de passe : la page ne dit pas que ce compte existe (AUT-05).
        self.assertContains(reponse, "Connexion refusée : vérifiez l’adresse e-mail et le mot de passe.")
        self.assertNotContains(reponse, "Trop d’essais pour ce compte")

    def test_limite_par_adresse_ip(self):
        TentativeConnexion.objects.bulk_create([TentativeConnexion(ip="127.0.0.1") for _ in range(20)])
        reponse = self._mot_de_passe()
        self.assertContains(reponse, "Trop d’essais depuis cet appareil")

    def test_code_rejoue_refuse(self):
        self._mot_de_passe()
        code = totp.current_code(self.agent.totp_secret)
        self.client.post("/connexion/code/", {"code": code})
        self.client.post("/connexion/deconnexion/")
        self._mot_de_passe()
        reponse = self.client.post("/connexion/code/", {"code": code})
        self.assertContains(reponse, "Ce code n’est pas bon")

    def test_code_de_secours(self):
        codes = codes_secours.generer(self.agent)
        self._mot_de_passe()
        reponse = self.client.post("/connexion/code/", {"code": codes[0].lower()})
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(codes_secours.restants(self.agent), 9)
        self.client.post("/connexion/deconnexion/")
        self._mot_de_passe()
        reponse = self.client.post("/connexion/code/", {"code": codes[0]})  # déjà utilisé
        self.assertContains(reponse, "Ce code n’est pas bon")

    def test_etape_code_expire_apres_5_minutes(self):
        self._mot_de_passe()
        plus_tard = timeutils.now() + dt.timedelta(minutes=6)
        with mock.patch("core.timeutils.now", return_value=plus_tard):
            reponse = self.client.get("/connexion/code/")
        self.assertRedirects(reponse, "/connexion/", fetch_redirect_response=False)

    def test_suite_vers_la_page_demandee_et_pas_ailleurs(self):
        self.client.post("/connexion/?suite=/participants/", {"email": "claire@exemple.fr", "mot_de_passe": MDP,
                                                               "suite": "/participants/"})
        reponse = self.client.post("/connexion/code/", {"code": totp.current_code(self.agent.totp_secret)})
        self.assertEqual(reponse["Location"], "/participants/")
        self.client.post("/connexion/deconnexion/")
        self.client.post("/connexion/", {"email": "claire@exemple.fr", "mot_de_passe": MDP,
                                         "suite": "https://pirate.example/"})
        Agent.objects.filter(pk=self.agent.pk).update(totp_dernier_pas=0)
        with mock.patch("accounts.totp.time_step", return_value=totp.time_step() + 1):
            code = totp.hotp(totp.decode_secret(self.agent.totp_secret), totp.time_step() + 1)
            reponse = self.client.post("/connexion/code/", {"code": code})
        self.assertEqual(reponse["Location"], "/accueil/")

    def test_deconnexion_efface_les_donnees_de_l_appareil(self):
        connecter(self.client, self.agent)
        reponse = self.client.post("/connexion/deconnexion/")
        self.assertIn("cache", reponse["Clear-Site-Data"])
        self.assertEqual(self.client.get("/accueil/").status_code, 302)

    def test_deconnexion_apres_inactivite(self):
        connecter(self.client, self.agent)
        session = self.client.session
        session[SESSION_ACTIVITE] = int(timeutils.now().timestamp()) - 61 * 60
        session.save()
        reponse = self.client.get("/accueil/")
        self.assertEqual(reponse.status_code, 302)
        self.assertContains(self.client.get("/connexion/"), "période sans activité")

    def test_delai_d_inactivite_reglable(self):
        Parametres.objects.filter(pk=1).update(inactivite_minutes=120)
        connecter(self.client, self.agent)
        session = self.client.session
        session[SESSION_ACTIVITE] = int(timeutils.now().timestamp()) - 61 * 60
        session.save()
        self.assertEqual(self.client.get("/accueil/").status_code, 200)


def ouvrir_le_lien_d_activation(client, agent):
    """Comme l'agent : l'administration envoie l'accès, il ouvre le lien reçu dans ce navigateur (AUT-01)."""
    from accounts import activation
    from core.services import comptes

    comptes.envoyer_acces(agent)
    agent.refresh_from_db()
    client.get(activation.lien(agent).replace("http://localhost:8000", ""))


class PremiereConnexion(TestCase):
    def test_activation_obligatoire_puis_codes_de_secours(self):
        agent = creer_agent(email="nouveau@exemple.fr")
        client = Client()
        ouvrir_le_lien_d_activation(client, agent)
        reponse = client.post("/connexion/", {"email": "nouveau@exemple.fr", "mot_de_passe": MDP})
        self.assertRedirects(reponse, "/connexion/activation/", fetch_redirect_response=False)
        page = client.get("/connexion/activation/")
        self.assertContains(page, "data:image/svg+xml")
        secret = re.search(r'class="secret center">([A-Z2-7 ]+)<', page.content.decode()).group(1).replace(" ", "")
        reponse = client.post("/connexion/activation/", {"code": totp.current_code(secret)})
        self.assertContains(reponse, "Vos codes de secours")
        agent.refresh_from_db()
        self.assertTrue(agent.a_double_authentification)
        self.assertEqual(codes_secours.restants(agent), 10)
        self.assertEqual(client.get("/accueil/").status_code, 200)

    def test_mauvais_code_d_activation(self):
        agent = creer_agent(email="nouveau@exemple.fr")
        client = Client()
        ouvrir_le_lien_d_activation(client, agent)
        client.post("/connexion/", {"email": "nouveau@exemple.fr", "mot_de_passe": MDP})
        reponse = client.post("/connexion/activation/", {"code": "000000"})
        self.assertContains(reponse, "Ce code n’est pas bon")


class LiensParEmail(TestCase):
    def test_invitation_choisir_son_mot_de_passe(self):
        agent = creer_agent()
        agent.set_unusable_password()
        agent.save()
        lien = lien_mot_de_passe(agent).replace("http://localhost:8000", "")
        client = Client()
        reponse = client.post(lien, {"mot_de_passe": "Nouveau-Secret-42", "confirmation": "Nouveau-Secret-42"})
        self.assertRedirects(reponse, "/connexion/", fetch_redirect_response=False)
        agent.refresh_from_db()
        self.assertTrue(agent.check_password("Nouveau-Secret-42"))
        # Le lien ne sert qu'une fois (le mot de passe a changé).
        self.assertEqual(client.get(lien).status_code, 400)

    def test_mot_de_passe_trop_faible_refuse(self):
        agent = creer_agent()
        lien = lien_mot_de_passe(agent).replace("http://localhost:8000", "")
        reponse = Client().post(lien, {"mot_de_passe": "abc", "confirmation": "abc"})
        self.assertEqual(reponse.status_code, 200)
        self.assertContains(reponse, "erreur")

    def test_mot_de_passe_oublie_meme_reponse_pour_inconnu(self):
        creer_agent(email="connu@exemple.fr")
        connu = Client().post("/connexion/mot-de-passe-oublie/", {"email": "connu@exemple.fr"})
        reponse = Client().post("/connexion/mot-de-passe-oublie/", {"email": "inconnu@exemple.fr"})
        self.assertContains(reponse, "Regardez votre messagerie")
        self.assertEqual(connu.content, reponse.content)
        # Rien ne part pendant la requête ; la minuterie d'envoi met en file le lien du seul compte connu.
        self.assertEqual(len(mail.outbox), 0)
        traiter_demandes()
        self.assertEqual(EmailEnFile.objects.filter(code=emails_agents.MOT_DE_PASSE).count(), 1)

    def test_lien_invalide(self):
        agent = creer_agent()
        self.assertEqual(Client().get(f"/connexion/mot-de-passe/{agent.uuid}/faux-jeton/").status_code, 400)
        self.assertEqual(Client().get("/connexion/mot-de-passe/pas-un-uuid/x/").status_code, 400)


class MonCompte(TestCase):
    def test_changer_son_mot_de_passe(self):
        agent = avec_mfa(creer_agent())
        client = Client()
        connecter(client, agent)
        reponse = client.post(
            "/mon-compte/mot-de-passe/",
            {"actuel": MDP, "mot_de_passe": "Encore-Plus-Solide-9", "confirmation": "Encore-Plus-Solide-9"},
        )
        self.assertRedirects(reponse, "/mon-compte/", fetch_redirect_response=False)
        agent.refresh_from_db()
        self.assertTrue(agent.check_password("Encore-Plus-Solide-9"))

    def test_nouveaux_codes_de_secours_apres_un_code(self):
        agent = avec_mfa(creer_agent())
        anciens = codes_secours.generer(agent)
        client = Client()
        connecter(client, agent)
        reponse = client.post("/mon-compte/codes-de-secours/", {"code": totp.current_code(agent.totp_secret)})
        self.assertContains(reponse, "Vos codes de secours")
        self.assertFalse(codes_secours.consommer(agent, anciens[0]))

    def test_createadmin(self):
        from io import StringIO

        from django.core.management import call_command

        sortie = StringIO()
        call_command("createadmin", "--email", "admin@exemple.fr", "--nom", "Admin Test", stdout=sortie)
        agent = Agent.objects.get(email="admin@exemple.fr")
        self.assertTrue(agent.comptes)
        self.assertEqual(agent.profil.code, "administrateur")
        self.assertIn("/connexion/mot-de-passe/", sortie.getvalue())
        self.assertIn("mis en file d'envoi", sortie.getvalue())
        self.assertEqual(EmailEnFile.objects.get().code, emails_agents.INVITATION)
        self.assertEqual(len(mail.outbox), 0)

    def test_lienmotdepasse(self):
        from io import StringIO

        from django.core.management import call_command

        creer_agent(email="admin2@exemple.fr")
        sortie = StringIO()
        call_command("lienmotdepasse", stdout=sortie)
        self.assertIn("admin2@exemple.fr", sortie.getvalue())
        sortie = StringIO()
        call_command("lienmotdepasse", "--email", "ADMIN2@exemple.fr", stdout=sortie)
        self.assertIn("/connexion/mot-de-passe/", sortie.getvalue())

    def test_resetmfa(self):
        from django.core.management import call_command

        agent = avec_mfa(creer_agent(email="perdu@exemple.fr"))
        call_command("resetmfa", "--email", "perdu@exemple.fr")
        agent.refresh_from_db()
        self.assertFalse(agent.a_double_authentification)


class Totp(TestCase):
    def test_vecteur_rfc6238(self):
        # RFC 6238, annexe B (SHA-1) : secret « 12345678901234567890 », T = 59 s → 94287082 (8 chiffres)
        cle = b"12345678901234567890"
        self.assertEqual(totp.hotp(cle, 1), "287082")

    def test_fenetre_et_format(self):
        secret = totp.generate_secret()
        self.assertIsNone(totp.verify(secret, "abc"))
        self.assertIsNotNone(totp.verify(secret, totp.current_code(secret)))
        self.assertIn("otpauth://totp/", totp.provisioning_uri(secret, "a@b.fr", "Activités Seniors"))
