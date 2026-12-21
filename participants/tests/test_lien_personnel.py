"""Lien personnel des e-mails (constat PUB-02) : échangé contre une session puis retiré de l'adresse, durée de validité
limitée et réglable par le DPO, e-mail de confirmation après chaque annulation faite avec le lien."""

import datetime as dt
import importlib

from django.core import mail
from django.test import Client

from core.models import EmailEnFile, Evenement, Inscription, ModeleEmail, Parametres, Participant
from core.services import emails, lien_personnel
from core.services import inscriptions as regles
from core.tests import fabriques
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    corps_envoye,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
    inscrire_direct,
    lien_envoye,
    ouvrir_lien,
)

S = Inscription.Statut
Code = ModeleEmail.Code


def jeton_de(adresse):
    return adresse.split("/")[2]


def historiques(migration):
    """Modèles de l'application tels qu'ils étaient juste après `migration`."""
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    return MigrationExecutor(connection).loader.project_state(("core", migration)).apps


class JetonEchangeContreUneSession(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.marie = creer_participant(prenom="Marie", email="marie@exemple.fr")
        self.seance = creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 19))
        self.inscription = inscrire_direct(self.marie, self.seance)
        self.client = Client()

    def test_l_adresse_avec_le_jeton_redirige_vers_une_adresse_sans_jeton(self):
        lien = lien_envoye(self.marie, self.seance.date)
        reponse = self.client.get(lien)
        self.assertRedirects(reponse, "/annuler/", fetch_redirect_response=False)
        self.assertNotIn(jeton_de(lien), reponse["Location"])
        self.assertEqual((reponse["Referrer-Policy"], reponse["Cache-Control"]), ("strict-origin", "no-store"))
        page = self.client.get("/annuler/")
        self.assertContains(page, "Bonjour Marie")
        self.assertContains(page, "Gym douce")
        self.assertNotContains(page, jeton_de(lien))  # ni dans les liens ni dans les formulaires de la page
        self.assertNotIn(jeton_de(lien), str(dict(self.client.session)))  # la session ne garde pas le jeton

    def test_page_mes_donnees_aussi(self):
        lien = lien_envoye(self.marie, self.seance.date)
        reponse = self.client.get(f"{lien}mes-donnees/")
        self.assertRedirects(reponse, "/annuler/mes-donnees/", fetch_redirect_response=False)
        page = self.client.get("/annuler/mes-donnees/")
        self.assertContains(page, "Mes données personnelles")
        self.assertNotContains(page, jeton_de(lien))

    def test_sans_lien_ouvert_rien_n_est_montre(self):
        for adresse in ("/annuler/", "/annuler/mes-donnees/"):
            page = Client().get(adresse)
            self.assertContains(page, "Ouvrez le lien de votre e-mail", status_code=403)
            self.assertNotContains(page, "Gym douce", status_code=403)
        reponse = Client().post("/annuler/", {"inscription": str(self.inscription.uuid), "confirme": "1",
                                              "personne": str(self.marie.uuid)})
        self.assertEqual(reponse.status_code, 403)
        self.assertEqual(Inscription.objects.get(pk=self.inscription.pk).statut, S.INSCRIT)

    def test_aucun_envoi_de_formulaire_a_l_adresse_avec_le_jeton(self):
        lien = lien_envoye(self.marie, self.seance.date)
        reponse = Client().post(lien, {"inscription": str(self.inscription.uuid), "confirme": "1"})
        self.assertEqual(reponse.status_code, 405)
        self.assertEqual(Inscription.objects.get(pk=self.inscription.pk).statut, S.INSCRIT)

    def test_session_limitee_a_deux_heures(self):
        ouvrir_lien(self.client, self.marie, self.seance.date)
        self.regler_heure(2026, 11, 10, 11, 39)
        self.assertContains(self.client.get("/annuler/"), "Bonjour Marie")
        self.regler_heure(2026, 11, 10, 11, 41)
        self.assertContains(self.client.get("/annuler/"), "Page expirée", status_code=403)

    def test_lien_rendu_inutilisable_ferme_les_sessions_ouvertes(self):
        ouvrir_lien(self.client, self.marie, self.seance.date)
        lien_personnel.rendre_inutilisable(self.marie)
        self.assertContains(self.client.get("/annuler/"), "Page expirée", status_code=403)

    def test_adresse_corrigee_ferme_les_sessions_ouvertes(self):
        from core.services import participants as fiches

        ouvrir_lien(self.client, self.marie, self.seance.date)
        fiches.modifier(creer_agent("agent"), self.marie, {"email": "marie.dupond@exemple.fr"})
        self.assertEqual(self.client.get("/annuler/").status_code, 403)

    def test_deux_liens_dans_le_meme_navigateur(self):
        jean = creer_participant(prenom="Jean", email="jean@exemple.fr")
        inscrire_direct(jean, self.seance)
        ouvrir_lien(self.client, self.marie, self.seance.date)
        ouvrir_lien(self.client, jean, self.seance.date)  # un second lien remplace le premier
        # Formulaire resté ouvert sur la page de Marie : rien n'est fait au nom de Jean ni de Marie.
        reponse = self.client.post("/annuler/", {"inscription": str(self.inscription.uuid), "confirme": "1",
                                                 "personne": str(self.marie.uuid)})
        self.assertContains(reponse, "Un autre lien a été ouvert", status_code=409)
        self.assertFalse(Inscription.objects.filter(statut=S.RETIRE).exists())
        self.assertContains(self.client.get("/annuler/"), "Bonjour Jean")

    def test_jetons_faux_toujours_limites(self):
        for _ in range(20):
            self.client.get("/annuler/" + "b" * 43 + "/")
        self.assertContains(self.client.get("/annuler/" + "c" * 43 + "/"), "Trop d’essais", status_code=429)
        # Audit du 21 décembre 2026 (PUB-06) : un lien valable s'ouvre toujours, même depuis cette adresse.
        self.assertRedirects(self.client.get(lien_envoye(self.marie)), "/annuler/", fetch_redirect_response=False)


class DureeDeValidite(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.agent = creer_agent("agent")
        self.marie = creer_participant(prenom="Marie", email="marie@exemple.fr")
        self.gym = creer_activite("Gym douce")

    def lien_de_l_email(self):
        email = EmailEnFile.objects.filter(participant=self.marie, est_copie=False).latest("id")
        corps = corps_envoye(email)  # le lien est mis au moment de l'envoi
        debut = corps.index("/annuler/")
        return corps[debut:corps.index("\n", debut)]

    def test_trente_jours_apres_la_derniere_seance_citee(self):
        premiere = creer_seance(self.gym, date=dt.date(2026, 11, 12))
        creer_seance(self.gym, date=dt.date(2026, 11, 19))
        regles.inscrire_serie(self.agent, self.marie, premiere, dt.date(2026, 11, 20))  # e-mail : 12 et 19 nov.
        lien = self.lien_de_l_email()
        self.assertEqual(Participant.objects.get(pk=self.marie.pk).lien_derniere_seance, dt.date(2026, 11, 19))
        self.regler_heure(2026, 12, 19, 20, 0)
        self.assertEqual(Client().get(lien).status_code, 302)
        self.regler_heure(2026, 12, 20, 8, 0)
        self.assertContains(Client().get(lien), "Ce lien n’est plus valable", status_code=404)
        self.assertEqual(Client().get(f"{lien}mes-donnees/").status_code, 404)

    def test_un_lien_expire_ne_revit_jamais(self):
        regles.inscrire(self.agent, self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 12)))
        ancien = self.lien_de_l_email()
        self.regler_heure(2026, 12, 20, 9, 0)  # expiré depuis le 12 décembre
        regles.inscrire(self.agent, self.marie, creer_seance(self.gym, date=dt.date(2026, 12, 28)))
        nouveau = self.lien_de_l_email()
        self.assertNotEqual(ancien, nouveau)
        self.assertEqual(Client().get(ancien).status_code, 404)
        self.assertEqual(Client().get(nouveau).status_code, 302)

    def test_un_lien_valable_est_prolonge_sans_changer(self):
        regles.inscrire(self.agent, self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 12)))
        premier = self.lien_de_l_email()
        regles.inscrire(self.agent, self.marie, creer_seance(self.gym, date=dt.date(2026, 12, 3)))
        self.assertEqual(self.lien_de_l_email(), premier)  # les e-mails déjà reçus restent bons
        self.assertEqual(Participant.objects.get(pk=self.marie.pk).lien_derniere_seance, dt.date(2026, 12, 3))
        # Un e-mail sur une séance plus proche ne raccourcit pas la validité.
        regles.inscrire(self.agent, self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 13)))
        self.assertEqual(Participant.objects.get(pk=self.marie.pk).lien_derniere_seance, dt.date(2026, 12, 3))

    def test_une_duree_plus_longue_ne_rouvre_pas_un_lien_expire(self):
        regles.inscrire(self.agent, self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 12)))
        lien = self.lien_de_l_email()
        self.regler_heure(2026, 12, 15, 9, 0)  # expiré depuis le 12 décembre
        lien_personnel.changer_duree(365)
        self.assertEqual(Parametres.charger().lien_personnel_jours, 365)
        self.assertEqual(Client().get(lien).status_code, 404)

    def test_raccourcie_puis_rallongee_le_lien_reste_expire(self):
        regles.inscrire(self.agent, self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 12)))
        lien = self.lien_de_l_email()
        self.regler_heure(2026, 11, 20, 9, 0)
        lien_personnel.changer_duree(5)  # aussitôt expiré (12 + 5 = 17 novembre)
        self.assertEqual(Client().get(lien).status_code, 404)
        lien_personnel.changer_duree(30)
        self.assertEqual(Client().get(lien).status_code, 404)

    def test_raccourcie_les_liens_expires_sont_remplaces(self):
        regles.inscrire(self.agent, self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 12)))
        lien = self.lien_de_l_email()
        self.regler_heure(2026, 11, 20, 9, 0)
        lien_personnel.changer_duree(5)
        self.assertNotIn(lien_personnel.empreinte(jeton_de(lien)),
                         Participant.objects.values_list("lien_empreinte", flat=True))

    def test_les_autres_reglages_n_ecrasent_pas_la_duree(self):
        perimes = Parametres.charger()  # chargés par un autre écran avant le changement
        lien_personnel.changer_duree(5)
        perimes.nom_service = "Service Seniors de la ville"
        perimes.save()
        parametres = Parametres.charger()
        self.assertEqual((parametres.nom_service, parametres.lien_personnel_jours), ("Service Seniors de la ville", 5))

    def test_fiche_anonymisee_jamais_de_nouveau_jeton(self):
        from core.services import rgpd

        rgpd.anonymiser(None, Participant.objects.get(pk=self.marie.pk))
        self.assertIsNone(lien_personnel.pour_un_email(self.marie, dt.date(2026, 11, 12)))
        self.assertIsNone(lien_personnel.jeton_actuel(Participant.objects.get(pk=self.marie.pk)))
        fiche = Participant.objects.get(pk=self.marie.pk)
        self.assertEqual((fiche.lien_sel, fiche.lien_empreinte, fiche.lien_derniere_seance), (None, None, None))

    def test_lien_remplace_pendant_la_preparation_de_l_e_mail(self):
        from unittest import mock

        regles.inscrire(self.agent, self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 12)))
        lue = Participant.objects.get(pk=self.marie.pk)  # lecture faite juste avant que le lien soit remplacé
        lien_personnel.rendre_inutilisable(self.marie)
        nouveau = Participant.objects.get(pk=self.marie.pk).lien_empreinte
        vraie = Participant.objects.get(pk=self.marie.pk)
        with mock.patch("core.services.lien_personnel.Participant.objects.only") as only:
            only.return_value.get.side_effect = [lue, vraie]
            self.assertEqual(lien_personnel.pour_un_email(self.marie, dt.date(2026, 11, 19)), nouveau)

    def test_une_duree_plus_longue_prolonge_un_lien_encore_valable(self):
        regles.inscrire(self.agent, self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 12)))
        lien = self.lien_de_l_email()
        lien_personnel.changer_duree(60)
        self.regler_heure(2027, 1, 5, 9, 0)
        self.assertEqual(Client().get(lien).status_code, 302)

    def test_e_mail_apres_la_seance_lien_valable_a_l_arrivee(self):
        Parametres.objects.update(lien_personnel_jours=1)
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 1))
        modele = ModeleEmail.objects.get(code=Code.RAPPEL_SEANCE)
        emails.mettre_en_file(self.marie, seance, Code.RAPPEL_SEANCE, modele=modele)
        self.assertEqual(Client().get(self.lien_de_l_email()).status_code, 302)

    def test_fiche_chargee_avant_ne_defait_pas_le_lien(self):
        ancienne = Participant.objects.get(pk=self.marie.pk)
        regles.inscrire(self.agent, self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 12)))
        lien = self.lien_de_l_email()
        ancienne.telephone = "0600000000"
        ancienne.save()
        fiche = Participant.objects.get(pk=self.marie.pk)
        self.assertEqual((fiche.telephone, fiche.lien_derniere_seance), ("0600000000", dt.date(2026, 11, 12)))
        self.assertEqual(Client().get(lien).status_code, 302)

    def test_adresse_corrigee_pendant_la_preparation_d_un_e_mail(self):
        from core.services import participants as fiches

        seance = creer_seance(self.gym, date=dt.date(2026, 11, 12))
        lien_envoye(self.marie, seance.date)
        perimee = Participant.objects.get(pk=self.marie.pk)  # chargée par la tâche des rappels
        fiches.modifier(self.agent, Participant.objects.get(pk=self.marie.pk), {"email": "marie.dupond@exemple.fr"})
        email = emails.mettre_en_file(perimee, seance, Code.RAPPEL_SEANCE)
        nouveau = fabriques.jeton_de(self.marie)
        self.assertEqual(email.destinataire, "marie.dupond@exemple.fr")  # jamais l'ancienne adresse avec le lien
        self.assertIn(nouveau, corps_envoye(email))

    def test_adresse_corrigee_les_e_mails_en_echec_gardent_l_ancien_lien(self):
        from core.services import participants as fiches

        regles.inscrire(self.agent, self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 12)))
        ancien = fabriques.jeton_de(self.marie)
        EmailEnFile.objects.update(statut=EmailEnFile.Statut.ECHEC)
        fiches.modifier(self.agent, Participant.objects.get(pk=self.marie.pk), {"email": "marie.dupond@exemple.fr"})
        echec = EmailEnFile.objects.get()
        self.assertEqual(echec.destinataire, "marie@exemple.fr")
        # Renvoyé à l'ancienne adresse, il ne porte ni l'ancien lien (inutilisable) ni le nouveau.
        self.assertEqual(echec.lien_empreinte, lien_personnel.empreinte(ancien))
        self.assertNotIn(fabriques.jeton_de(self.marie), corps_envoye(echec))
        self.assertIn(emails.LIEN_REMPLACE, corps_envoye(echec))
        self.assertEqual(Client().get(f"/annuler/{ancien}/").status_code, 404)

    def test_lien_rendu_inutilisable_aussi_dans_les_e_mails_a_renvoyer(self):
        regles.inscrire(self.agent, self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 12)))
        EmailEnFile.objects.update(statut=EmailEnFile.Statut.ECHEC)
        _, nouveau = lien_personnel.rendre_inutilisable(self.marie)
        self.assertEqual(EmailEnFile.objects.get().lien_empreinte, nouveau)
        self.assertIn(fabriques.jeton_de(self.marie), corps_envoye(EmailEnFile.objects.get()))

    def test_jeton_jamais_envoye_ne_fonctionne_pas(self):
        jeton = emails.jeton_annulation(self.marie)
        self.assertIsNotNone(jeton)
        self.assertEqual(Client().get(f"/annuler/{jeton}/").status_code, 404)

    def test_e_mail_sans_le_lien_ne_prolonge_rien(self):
        ModeleEmail.objects.filter(code=Code.INSCRIPTION_CONFIRMEE).update(corps="Bonjour {prenom}")
        regles.inscrire(self.agent, self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 12)))
        self.assertIsNone(Participant.objects.get(pk=self.marie.pk).lien_derniere_seance)

    def test_duree_reglee_par_le_dpo(self):
        regles.inscrire(self.agent, self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 12)))
        lien = self.lien_de_l_email()
        dpo = Client()
        connecter(dpo, creer_agent("dpo"))
        page = dpo.get("/administration/donnees-personnelles/")
        self.assertContains(page, "Lien personnel des e-mails")
        self.assertContains(page, "Par défaut : 30 jours")
        self.assertEqual(dpo.post("/administration/donnees-personnelles/", {"lien_personnel_jours": "0"}).status_code,
                         400)
        dpo.post("/administration/donnees-personnelles/", {"lien_personnel_jours": "5"})
        self.assertEqual(Parametres.charger().lien_personnel_jours, 5)
        evenement = Evenement.objects.get(action="parametres_modifies")
        self.assertEqual(evenement.details, {"lien_personnel_jours": "5"})
        self.regler_heure(2026, 11, 18, 9, 0)  # 6 jours après la séance : la nouvelle durée vaut aussi pour ce lien
        self.assertEqual(Client().get(lien).status_code, 404)

    def test_duree_reservee_au_dpo_et_a_l_administrateur(self):
        gestion = Client()
        connecter(gestion, creer_agent("gestionnaire"))
        self.assertEqual(gestion.post("/administration/donnees-personnelles/", {"lien_personnel_jours": "365"})
                         .status_code, 403)
        gestion.post("/administration/parametres/", {"lien_personnel_jours": "365"})
        self.assertEqual(Parametres.charger().lien_personnel_jours, 30)
        admin = Client()
        connecter(admin, creer_agent("administrateur"))
        self.assertNotContains(admin.get("/administration/parametres/"), "lien_personnel_jours")
        admin.post("/administration/donnees-personnelles/", {"lien_personnel_jours": "60"})
        self.assertEqual(Parametres.charger().lien_personnel_jours, 60)

    def test_export_des_donnees(self):
        from core.services import rgpd

        regles.inscrire(self.agent, self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 12)))
        fiche = rgpd.exporter(Participant.objects.get(pk=self.marie.pk))["fiche"]
        self.assertEqual((fiche["lien_personnel_d_annulation"], fiche["lien_personnel_valable_jusqu_au"]),
                         ("actif", "2026-12-12"))
        self.regler_heure(2026, 12, 13, 9, 0)
        fiche = rgpd.exporter(Participant.objects.get(pk=self.marie.pk))["fiche"]
        self.assertEqual(fiche["lien_personnel_d_annulation"], "inactif")

    def test_fiche_donnees_personnelles_dit_jusqu_a_quand(self):
        regles.inscrire(self.agent, self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 12)))
        admin = Client()
        connecter(admin, creer_agent("administrateur"))
        adresse = f"/administration/donnees-personnelles/{self.marie.uuid}/"
        self.assertContains(admin.get(adresse), "Il fonctionne jusqu’au 12/12/2026")
        self.regler_heure(2026, 12, 13, 9, 0)
        connecter(admin, creer_agent("administrateur"))
        self.assertContains(admin.get(adresse), "Il ne fonctionne plus depuis le 12/12/2026")

    def test_anonymisation_efface_la_date(self):
        from core.services import rgpd

        lien_envoye(self.marie)
        rgpd.anonymiser(None, Participant.objects.get(pk=self.marie.pk))
        self.assertIsNone(Participant.objects.get(pk=self.marie.pk).lien_derniere_seance)

    def test_fiches_existantes_a_la_mise_a_jour(self):
        migration = importlib.import_module("core.migrations.0038_lien_personnel_limite")
        inscrire_direct(self.marie, creer_seance(self.gym, date=dt.date(2026, 10, 1)))
        inscrire_direct(self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 26)), statut=S.EN_ATTENTE)
        sans_inscription = creer_participant(email="jean@exemple.fr")
        ModeleEmail.objects.filter(code=Code.ANNULATION_PAR_LIEN).delete()
        # Modèles tels qu'ils étaient à cette migration (le jeton en clair, dont la colonne vidée reste en base).
        anciens = historiques("0038_lien_personnel_limite")
        anciens.get_model("core", "Participant").objects.update(jeton_annulation=None)
        for fiche in (self.marie, sans_inscription):
            anciens.get_model("core", "Participant").objects.filter(pk=fiche.pk).update(
                jeton_annulation=f"{fiche.pk:x}".rjust(43, "j"))
        migration.remplir(anciens, None)
        self.assertEqual(Participant.objects.get(pk=self.marie.pk).lien_derniere_seance, dt.date(2026, 11, 26))
        self.assertIsNone(Participant.objects.get(pk=sans_inscription.pk).lien_derniere_seance)
        self.assertTrue(ModeleEmail.objects.filter(code=Code.ANNULATION_PAR_LIEN).exists())


class EmailDeConfirmationDeLAnnulation(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.marie = creer_participant(prenom="Marie", email="marie@exemple.fr")
        self.seance = creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 19))
        self.client = Client()

    def annuler(self, inscription):
        return self.client.post("/annuler/", {"inscription": str(inscription.uuid), "confirme": "1",
                                              "personne": str(self.marie.uuid)})

    def test_mis_en_file_jamais_envoye_pendant_la_requete(self):
        inscription = inscrire_direct(self.marie, self.seance)
        ouvrir_lien(self.client, self.marie, self.seance.date)
        self.assertEqual(self.annuler(inscription).status_code, 302)
        email = EmailEnFile.objects.get(code=Code.ANNULATION_PAR_LIEN)
        self.assertEqual((email.destinataire, email.statut), ("marie@exemple.fr", EmailEnFile.Statut.A_ENVOYER))
        self.assertEqual(mail.outbox, [])
        self.assertIn("Votre annulation est bien enregistrée", email.corps)
        self.assertIn("jeudi 19 novembre de 10h00 à 11h00", email.corps)
        self.assertIn("Si vous n’êtes pas à l’origine de cette annulation", email.corps)
        self.assertNotIn("/annuler/", email.corps)  # court, sans le lien
        emails.envoyer_file()
        self.assertEqual(len(mail.outbox), 1)

    def test_aussi_pour_quitter_une_liste_d_attente(self):
        attente = inscrire_direct(self.marie, self.seance, statut=S.EN_ATTENTE, position=1)
        ouvrir_lien(self.client, self.marie, self.seance.date)
        self.annuler(attente)
        self.assertTrue(EmailEnFile.objects.filter(code=Code.ANNULATION_PAR_LIEN).exists())

    def test_toujours_envoye_seul_le_texte_se_regle(self):
        ModeleEmail.objects.filter(code=Code.ANNULATION_PAR_LIEN).update(actif=False, sujet="Annulation notée")
        inscription = inscrire_direct(self.marie, self.seance)
        ouvrir_lien(self.client, self.marie, self.seance.date)
        self.annuler(inscription)
        self.assertEqual(Inscription.objects.get(pk=inscription.pk).statut, S.RETIRE)
        self.assertEqual(EmailEnFile.objects.get(code=Code.ANNULATION_PAR_LIEN).sujet, "Annulation notée")
        admin = Client()
        connecter(admin, creer_agent("administrateur"))
        self.assertContains(admin.get("/administration/e-mails/"), "Confirmation d’une annulation faite avec le lien")
        page = admin.get("/administration/e-mails/annulation_par_lien/")
        self.assertContains(page, "Toujours envoyé")
        self.assertNotContains(page, 'name="actif"')

    def test_pas_d_e_mail_quand_un_agent_retire(self):
        inscription = inscrire_direct(self.marie, self.seance)
        regles.retirer(creer_agent("agent"), inscription, justifie=True)
        self.assertFalse(EmailEnFile.objects.filter(code=Code.ANNULATION_PAR_LIEN).exists())
