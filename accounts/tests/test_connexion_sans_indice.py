"""Audit du 21 décembre 2026, AUT-05 : la page de connexion ne dit pas si un compte existe.

Adresse inconnue, compte désactivé, compte suspendu (même avec le bon mot de passe), compte qui se connecte avec
Microsoft, compte de l'annuaire et mauvais mot de passe : même message, même travail (une empreinte de mot de passe
vérifiée, l'essai compté pour l'adresse IP). Le bouton Microsoft s'affiche pour tous, sans dire quel compte l'utilise.
"""

import datetime as dt
import re
from unittest import mock

from django.contrib.auth.hashers import get_hasher
from django.test import Client, TestCase, override_settings

from accounts import directory
from accounts.tests.test_annuaire_microsoft import GUID, LDAP, OIDC
from core import timeutils
from core.models import Agent, ModeConnexion, TentativeConnexion
from core.tests.fabriques import creer_agent

MDP = "Mot-de-passe-Solide-1"
REFUS = "Connexion refusée : vérifiez l’adresse e-mail et le mot de passe."


def message_d_erreur(reponse):
    trouve = re.search(r'role="alert">.*?<div class="grow">(.*?)</div>', reponse.content.decode(), re.S)
    return trouve.group(1).strip() if trouve else None


class MemeReponsePourTous(TestCase):
    def setUp(self):
        self.local = creer_agent(email="claire@exemple.fr")
        self.suspendu = creer_agent(email="suspendu@exemple.fr")
        self.suspendu.verrouille_jusqua = timeutils.now() + dt.timedelta(minutes=15)
        self.suspendu.save()
        self.desactive = creer_agent(email="parti@exemple.fr", is_active=False)
        self.microsoft = Agent.objects.create(email="ines@exemple.fr", nom_complet="Inès Morin",
                                              mode_connexion=ModeConnexion.OIDC, identifiant_externe="oid-1")
        self.annuaire_suspendu = Agent.objects.create(
            email="jean@exemple.fr", nom_complet="Jean Dupré", mode_connexion=ModeConnexion.LDAP,
            identifiant_externe=GUID, verrouille_jusqua=timeutils.now() + dt.timedelta(minutes=30))

    CAS = {
        "adresse inconnue": ("personne@exemple.fr", MDP),
        "mauvais mot de passe": ("claire@exemple.fr", "faux-mot-de-passe"),
        "compte suspendu, bon mot de passe": ("suspendu@exemple.fr", MDP),
        "compte désactivé, bon mot de passe": ("parti@exemple.fr", MDP),
        "compte Microsoft": ("ines@exemple.fr", MDP),
        "compte de l'annuaire suspendu": ("jean@exemple.fr", "Annuaire-1"),
    }

    def _essai(self, email, mot_de_passe):
        return Client().post("/connexion/", {"email": email, "mot_de_passe": mot_de_passe})

    def test_aut05_meme_message_et_meme_page(self):
        pages = {}
        for cas, (email, mot_de_passe) in self.CAS.items():
            with self.subTest(cas):
                reponse = self._essai(email, mot_de_passe)
                self.assertEqual(reponse.status_code, 200)
                self.assertTrue((message_d_erreur(reponse) or "").startswith(REFUS), message_d_erreur(reponse))
                self.assertNotContains(reponse, "Trop d’essais pour ce compte")
                self.assertNotContains(reponse, "Ce compte se connecte")
                # Page identique au jeton de protection et à l'adresse tapée (réaffichée) près.
                page = re.sub(r'name="csrfmiddlewaretoken" value="[^"]+"', "", reponse.content.decode())
                pages[cas] = page.replace(f'value="{email}"', "")
        self.assertEqual(len(set(pages.values())), 1, list(pages))

    def test_aut05_meme_travail_une_empreinte_et_l_essai_compte_pour_l_ip(self):
        hasher = type(get_hasher())
        for cas, (email, mot_de_passe) in self.CAS.items():
            with self.subTest(cas), mock.patch.object(hasher, "verify", autospec=True,
                                                      side_effect=hasher.verify) as verify:
                avant = TentativeConnexion.objects.count()
                self._essai(email, mot_de_passe)
                self.assertEqual(verify.call_count, 1)
                self.assertEqual(TentativeConnexion.objects.count(), avant + 1)

    def test_aut05_suspension_ni_allongee_ni_levee(self):
        fin = self.suspendu.verrouille_jusqua
        self._essai("suspendu@exemple.fr", MDP)
        self._essai("suspendu@exemple.fr", "faux")
        self.suspendu.refresh_from_db()
        self.assertEqual(self.suspendu.verrouille_jusqua, fin)
        self.assertEqual(self.suspendu.echecs_connexion, 0)

    @override_settings(**LDAP)
    def test_aut05_annuaire_jamais_sollicite_pour_un_compte_suspendu(self):
        with mock.patch.object(directory, "authentifier") as authentifier:
            reponse = self._essai("jean@exemple.fr", "Annuaire-1")
        authentifier.assert_not_called()
        self.assertIn(REFUS, message_d_erreur(reponse))


@override_settings(**OIDC)
class BoutonMicrosoft(TestCase):
    def test_aut05_bouton_pour_tous_sans_nommer_de_compte(self):
        Agent.objects.create(email="ines@exemple.fr", nom_complet="Inès Morin", mode_connexion=ModeConnexion.OIDC,
                             identifiant_externe="oid-1")
        creer_agent(email="claire@exemple.fr")
        page = Client().get("/connexion/")
        self.assertContains(page, "Se connecter avec le compte Microsoft")
        microsoft = Client().post("/connexion/", {"email": "ines@exemple.fr", "mot_de_passe": MDP})
        inconnu = Client().post("/connexion/", {"email": "personne@exemple.fr", "mot_de_passe": MDP})
        mauvais = Client().post("/connexion/", {"email": "claire@exemple.fr", "mot_de_passe": "faux"})
        self.assertEqual(message_d_erreur(microsoft), message_d_erreur(inconnu))
        self.assertEqual(message_d_erreur(microsoft), message_d_erreur(mauvais))
        # Le message renvoie vers le bouton, pour tout le monde.
        self.assertIn("compte Microsoft de la collectivité", message_d_erreur(microsoft))
