"""Textes des e-mails gardés au journal, avis aux administrateurs et au DPO, texte d'origine (audit du 21 décembre
2026, constat DRO-06)."""

from django.core import mail
from django.test import Client

from core.models import Agent, EmailAutomatique, EmailEnFile, Evenement, ModeleEmail, Parametres
from core.services import emails, emails_agents, textes_emails
from core.tests.fabriques import TestAvecHeure, connecter, creer_agent

AVIS = emails_agents.AVIS_TEXTES


def donnees_email_cree(**extra):
    return {
        "nom": "Sortie au musée", "moment": "avant", "delai": "3", "unite": "jours", "destinataires": "inscrits",
        "portee": "toutes", "actif": "on", "sujet": "Sortie : {activite}",
        "corps": "Bonjour {prenom},\nRendez-vous devant le car.", **extra,
    }


class Dro06TextesEtAvis(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.admin = creer_agent("administrateur", nom="Claire Fabre", email="claire@exemple.fr")
        self.client = Client()
        connecter(self.client, self.admin)

    def avis(self):
        return EmailEnFile.objects.filter(code=AVIS)

    def regler_dpo(self, adresse):
        Parametres.objects.filter(pk=1).update(adresse_dpo=adresse)

    # --- Journal ------------------------------------------------------------------------------------------

    def test_dro06_modification_du_texte_d_un_email_du_service_gardee_au_journal(self):
        avant = ModeleEmail.objects.get(code="seance_annulee")
        self.client.post("/administration/e-mails/seance_annulee/", {
            "sujet": "Annulation : {activite}", "corps": "Bonjour {prenom}, c'est annulé.", "actif": "on",
            "copie_service": "on",
        })
        ligne = Evenement.objects.get(action="texte_email_modifie")
        self.assertEqual(ligne.details["sujet_avant"], avant.sujet)
        self.assertEqual(ligne.details["texte_avant"], avant.corps)
        self.assertEqual(ligne.details["sujet_apres"], "Annulation : {activite}")
        self.assertEqual(ligne.details["texte_apres"], "Bonjour {prenom}, c'est annulé.")
        journal = self.client.get("/administration/journal/").content.decode()
        self.assertIn("Voir l’ancien et le nouveau texte", journal)
        self.assertIn("c&#x27;est annulé.", journal)

    def test_dro06_creation_d_un_email_gardee_au_journal_avec_son_texte(self):
        self.client.post("/administration/e-mails/creer/", donnees_email_cree())
        ligne = Evenement.objects.get(action="email_automatique_cree")
        self.assertEqual(ligne.details["sujet_apres"], "Sortie : {activite}")
        self.assertEqual(ligne.details["texte_apres"], "Bonjour {prenom},\nRendez-vous devant le car.")

    def test_dro06_modification_d_un_email_cree_gardee_au_journal(self):
        self.client.post("/administration/e-mails/creer/", donnees_email_cree())
        email = EmailAutomatique.objects.get()
        self.client.post(f"/administration/e-mails/crees/{email.uuid}/",
                         donnees_email_cree(corps="Nouveau texte."))
        ligne = Evenement.objects.get(action="texte_email_modifie")
        self.assertEqual(ligne.details["texte_avant"], "Bonjour {prenom},\nRendez-vous devant le car.")
        self.assertEqual(ligne.details["texte_apres"], "Nouveau texte.")

    # --- Avis -----------------------------------------------------------------------------------------------

    def test_dro06_avis_aux_administrateurs_et_au_dpo(self):
        autre_admin = creer_agent("administrateur", email="admin2@exemple.fr")
        creer_agent("agent", email="agent@exemple.fr")  # pas administrateur : pas prévenu
        inactif = creer_agent("administrateur", email="parti@exemple.fr")
        Agent.objects.filter(pk=inactif.pk).update(is_active=False)
        self.regler_dpo("dpo@exemple.fr")
        self.client.post("/administration/e-mails/creer/", donnees_email_cree())
        self.assertEqual(sorted(self.avis().values_list("destinataire", flat=True)),
                         ["admin2@exemple.fr", "claire@exemple.fr", "dpo@exemple.fr"])
        self.assertEqual(self.avis().get(destinataire="dpo@exemple.fr").agent, None)
        self.assertEqual(self.avis().get(destinataire="admin2@exemple.fr").agent, autre_admin)
        emails.envoyer_file()
        partis = {m.to[0]: m for m in mail.outbox}
        self.assertEqual(set(partis), {"admin2@exemple.fr", "claire@exemple.fr", "dpo@exemple.fr"})
        corps = partis["dpo@exemple.fr"].body
        self.assertIn("E-mail « Sortie au musée » créé", corps)
        self.assertIn("par Claire Fabre", corps)
        self.assertIn("> Rendez-vous devant le car.", corps)

    def test_dro06_sans_adresse_du_dpo_seuls_les_administrateurs(self):
        self.client.post("/administration/e-mails/seance_annulee/", {
            "sujet": "Annulation : {activite}", "corps": "Texte changé.", "actif": "on", "copie_service": "on",
        })
        self.assertEqual(list(self.avis().values_list("destinataire", flat=True)), ["claire@exemple.fr"])
        corps = self.avis().get().corps
        self.assertIn("Texte de l’e-mail « Annulation de séance » modifié", corps)
        self.assertIn("> Texte changé.", corps)

    def test_dro06_pas_d_avis_si_seuls_les_reglages_changent(self):
        modele = ModeleEmail.objects.get(code="seance_annulee")
        self.client.post("/administration/e-mails/seance_annulee/", {
            "sujet": modele.sujet, "corps": modele.corps, "copie_service": "on",  # « envoyer » décoché
        })
        self.assertFalse(self.avis().exists())

    def test_dro06_changement_de_la_page_publique(self):
        self.regler_dpo("dpo@exemple.fr")
        avant = Parametres.charger().mention_information
        self.client.post("/administration/donnees-personnelles/texte-information/",
                         {"mention_information": "Quelles données ?\nNom et prénom.", "adresse_dpo": "dpo@exemple.fr"})
        self.assertEqual(self.avis().count(), 2)
        corps = self.avis().get(destinataire="dpo@exemple.fr").corps
        self.assertIn("> Nom et prénom.", corps)
        self.assertIn(avant.split("\n")[0], corps)
        ligne = Evenement.objects.get(action="texte_information_modifie")
        self.assertEqual(ligne.details["texte_avant"], avant)

    def test_dro06_adresse_du_dpo_reglee_par_le_dpo_ou_l_administrateur_seulement(self):
        page = "/administration/donnees-personnelles/texte-information/"
        texte = Parametres.charger().mention_information
        self.client.post(page, {"mention_information": texte, "adresse_dpo": "DPO@Exemple.fr "})
        self.assertEqual(Parametres.charger().adresse_dpo, "dpo@exemple.fr")
        self.assertTrue(Evenement.objects.filter(action="adresse_dpo_modifiee").exists())
        dpo = Client()
        connecter(dpo, creer_agent("dpo"))
        dpo.post(page, {"mention_information": texte, "adresse_dpo": "nouveau.dpo@exemple.fr"})
        self.assertEqual(Parametres.charger().adresse_dpo, "nouveau.dpo@exemple.fr")
        # L'ancienne adresse est prévenue du changement.
        self.assertTrue(self.avis().filter(destinataire="dpo@exemple.fr",
                                           sujet__contains="délégué à la protection des données").exists())
        # Un compte qui règle les paramètres sans « Données personnelles » ne la change pas.
        reglages = Client()
        connecter(reglages, creer_agent("agent", parametres=True))
        self.assertEqual(reglages.post(page, {"mention_information": texte, "adresse_dpo": "pirate@exemple.fr"})
                         .status_code, 403)
        self.assertEqual(Parametres.charger().adresse_dpo, "nouveau.dpo@exemple.fr")

    def test_dro06_avis_du_dpo_sans_compte_visible_au_suivi(self):
        self.regler_dpo("dpo@exemple.fr")
        self.client.post("/administration/e-mails/creer/", donnees_email_cree())
        page = self.client.get("/administration/e-mails-envoyes/").content.decode()
        self.assertIn("Délégué à la protection des données", page)

    def test_dro06_avis_sans_compte_seulement_pour_ce_genre(self):
        with self.assertRaises(ValueError):
            emails_agents.mettre_en_file(None, emails_agents.AVIS_COMPTE, "x", "y", destinataire="a@exemple.fr")

    # --- Texte d'origine ------------------------------------------------------------------------------------

    def test_dro06_textes_d_origine_identiques_a_ceux_des_migrations(self):
        for modele in ModeleEmail.objects.all():
            with self.subTest(code=modele.code):
                self.assertEqual((modele.sujet, modele.corps), textes_emails.TEXTES_D_ORIGINE[modele.code])
        self.assertEqual(set(textes_emails.TEXTES_D_ORIGINE), set(ModeleEmail.Code.values))

    def test_dro06_retablir_le_texte_d_origine(self):
        adresse = "/administration/e-mails/rappel_seance/"
        self.assertNotContains(self.client.get(adresse), "Rétablir le texte d’origine")
        origine = textes_emails.TEXTES_D_ORIGINE["rappel_seance"]
        modele = ModeleEmail.objects.get(code="rappel_seance")
        ModeleEmail.objects.filter(pk=modele.pk).update(sujet="Objet piégé", corps="Texte piégé", delai_heures=12)
        self.assertContains(self.client.get(adresse), "Rétablir le texte d’origine")
        reponse = self.client.post(f"{adresse}texte-d-origine/")
        self.assertRedirects(reponse, adresse, fetch_redirect_response=False)
        modele.refresh_from_db()
        self.assertEqual((modele.sujet, modele.corps), origine)
        self.assertEqual(modele.delai_heures, 12)  # les réglages ne changent pas
        ligne = Evenement.objects.get(action="texte_email_modifie")
        self.assertEqual((ligne.details["texte_avant"], ligne.details["texte_apres"]), ("Texte piégé", origine[1]))
        self.assertIn("rétabli", ligne.resume)
        self.assertTrue(self.avis().exists())

    def test_dro06_retablir_demande_le_droit_des_parametres_et_un_envoi(self):
        adresse = "/administration/e-mails/rappel_seance/texte-d-origine/"
        ModeleEmail.objects.filter(code="rappel_seance").update(corps="Texte changé")
        self.assertEqual(self.client.get(adresse).status_code, 405)
        agent = Client()
        connecter(agent, creer_agent("agent"))  # profil « Agent » : pas les textes des e-mails (DRO-02)
        self.assertEqual(agent.post(adresse).status_code, 403)
        self.assertEqual(ModeleEmail.objects.get(code="rappel_seance").corps, "Texte changé")

    # --- Après relecture --------------------------------------------------------------------------------------

    def test_dro06_avis_sans_compte_seulement_a_l_adresse_du_dpo(self):
        self.regler_dpo("dpo@exemple.fr")
        self.client.post("/administration/e-mails/creer/", donnees_email_cree())
        # Le compte d'un administrateur prévenu est supprimé avant l'envoi : rien ne part à son ancienne adresse.
        autre = creer_agent("administrateur", email="supprime@exemple.fr")
        message = emails_agents.mettre_en_file(autre, AVIS, "Avis", "Texte")
        autre.delete()
        message.refresh_from_db()
        self.assertIsNone(message.agent)
        self.assertFalse(emails_agents.encore_utile(message))
        self.assertTrue(emails_agents.encore_utile(self.avis().get(destinataire="dpo@exemple.fr")))
        # Adresse du DPO changée en direct (sans passer par l'écran) : l'ancienne ne reçoit plus les avis en file.
        self.regler_dpo("autre.dpo@exemple.fr")
        self.assertFalse(emails_agents.encore_utile(self.avis().get(destinataire="dpo@exemple.fr")))

    def test_dro06_ancienne_adresse_du_dpo_recoit_l_avis_de_changement(self):
        page = "/administration/donnees-personnelles/texte-information/"
        texte = Parametres.charger().mention_information
        self.regler_dpo("ancien.dpo@exemple.fr")
        self.client.post(page, {"mention_information": texte, "adresse_dpo": "nouveau.dpo@exemple.fr"})
        ancien = self.avis().get(destinataire="ancien.dpo@exemple.fr")
        self.assertIn("Adresse avant : ancien.dpo@exemple.fr", ancien.corps)
        self.assertIn("Adresse maintenant : nouveau.dpo@exemple.fr", ancien.corps)
        emails.envoyer_file()
        self.assertIn("ancien.dpo@exemple.fr", [m.to[0] for m in mail.outbox])

    def test_dro06_page_ouverte_avant_la_mise_a_jour_garde_l_adresse_du_dpo(self):
        self.regler_dpo("dpo@exemple.fr")
        self.client.post("/administration/donnees-personnelles/texte-information/",
                         {"mention_information": "Quelles données ?\nNom."})
        self.assertEqual(Parametres.charger().adresse_dpo, "dpo@exemple.fr")
        self.assertFalse(Evenement.objects.filter(action="adresse_dpo_modifiee").exists())

    def test_dro06_suppression_d_un_email_cree_signalee(self):
        self.client.post("/administration/e-mails/creer/", donnees_email_cree())
        email = EmailAutomatique.objects.get()
        EmailEnFile.objects.filter(code=AVIS).delete()
        self.client.post(f"/administration/e-mails/crees/{email.uuid}/supprimer/")
        self.assertIn("> Rendez-vous devant le car.", self.avis().get().corps)
