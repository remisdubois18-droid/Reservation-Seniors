"""Droits des personnes, part logicielle (audit du 21 décembre 2026, chantier 19 : RGP-10, RGP-11, RGP-13)."""

import datetime as dt

from django.core import mail
from django.test import Client

from core.models import (
    DemandeDonnees,
    EmailEnFile,
    Evenement,
    FeuillePointage,
    Inscription,
    LignePointage,
    ModeleEmail,
    Participant,
)
from core.services import emails, limitation
from core.services import inscriptions as regles
from core.services.copie_donnees import LIEN_RETIRE, sans_lien_personnel, valeur_lisible
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    corps_envoye,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
    inscrire_direct,
    jeton_de,
    ouvrir_lien,
)

T = DemandeDonnees.Type


def pointer(participant, seance, present):
    feuille, _ = FeuillePointage.objects.get_or_create(seance=seance, defaults={"valide_le": seance.fin})
    LignePointage.objects.create(feuille=feuille, participant=participant, present=present)


class Rgp10HistoriqueDeLAnimateur(TestAvecHeure):
    """Un animateur sans accès aux fiches ne voit de ses inscrits que ce qui se passe dans les activités qu'il anime."""

    def setUp(self):
        super().setUp()
        self.gym = creer_activite("Gym douce")
        self.atelier = creer_activite("Atelier confidentiel")
        self.animateur = creer_agent("animateur", acces_coordonnees="toutes")
        self.gym.animateurs.add(self.animateur)
        self.rose = creer_participant(nom="Martin", prenom="Rose")
        # Activité qu'il anime : une séance à venir, une absence passée.
        inscrire_direct(self.rose, creer_seance(self.gym, date=dt.date(2026, 11, 12)))
        pointer(self.rose, creer_seance(self.gym, date=dt.date(2026, 11, 2)), present=False)
        # Ailleurs : séance à venir, deux absences, un retrait avec motif, une ligne « À contacter ».
        inscrire_direct(self.rose, creer_seance(self.atelier, date=dt.date(2026, 11, 13)))
        pointer(self.rose, creer_seance(self.atelier, date=dt.date(2026, 11, 3)), present=False)
        pointer(self.rose, creer_seance(self.atelier, date=dt.date(2026, 11, 4)), present=False)
        retrait = creer_seance(self.atelier, date=dt.date(2026, 11, 5))
        inscrire_direct(self.rose, retrait, statut=Inscription.Statut.RETIRE, motif_retrait="Hospitalisée",
                        statut_avant_retrait=Inscription.Statut.INSCRIT)
        self.rose.a_contacter.create(seance=retrait, raison="seance_annulee", detail="")
        self.adresse = f"/participants/fiche/{self.rose.uuid}/"

    def test_rgp10_animateur_limite_a_ses_activites(self):
        client = Client()
        connecter(client, self.animateur)
        page = client.get(self.adresse)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Gym douce")
        self.assertNotContains(page, "Atelier confidentiel")
        self.assertNotContains(page, "Hospitalisée")
        self.assertEqual((page.context["nb_absences"], len(page.context["historique"])), (1, 1))
        self.assertEqual(len(page.context["a_venir"]), 1)
        self.assertEqual(list(page.context["a_contacter"]), [])
        self.assertContains(page, "Seulement les activités que vous animez.")

    def test_rgp10_acces_aux_fiches_voit_tout(self):
        client = Client()
        connecter(client, creer_agent("administrateur"))
        page = client.get(self.adresse)
        self.assertContains(page, "Atelier confidentiel")
        self.assertContains(page, "Hospitalisée")
        self.assertEqual(page.context["nb_absences"], 3)
        self.assertEqual(len(page.context["a_venir"]), 2)
        self.assertNotContains(page, "Seulement les activités que vous animez.")


class Rgp11CopieEtIdentite(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.dpo = creer_agent("dpo")
        self.client = Client()
        connecter(self.client, self.dpo)
        self.rose = creer_participant(nom="Martin", prenom="Rose", email="rose@exemple.fr")
        seance = creer_seance(creer_activite("Gym douce"), date=dt.date(2026, 11, 12))
        inscription = inscrire_direct(self.rose, seance)
        # E-mail de confirmation avec le lien personnel d'annulation dans son texte.
        ModeleEmail.objects.filter(code=ModeleEmail.Code.INSCRIPTION_CONFIRMEE).update(
            actif=True, corps="Bonjour {prenom},\n{annulation}")
        emails.confirmer_inscriptions(self.rose, [inscription])
        # Le texte gardé ne porte que le repère du lien ; le jeton est refabriqué à l'envoi (PUB-05).
        self.jeton = jeton_de(self.rose)
        self.assertIn(self.jeton, corps_envoye(EmailEnFile.objects.get(est_copie=False)))
        self.adresse = f"/administration/donnees-personnelles/{self.rose.uuid}/"

    def test_rgp11_copie_lisible_sans_lien_personnel(self):
        DemandeDonnees.objects.create(participant=self.rose, type=T.COPIE, recue_le=self.maintenant)
        page = self.client.post(self.adresse, {"action": "copie"})
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page["Content-Type"], "text/html; charset=utf-8")
        self.assertFalse(page.has_header("Content-Disposition"))
        contenu = page.content.decode()
        self.assertIn("Vos données personnelles", contenu)
        self.assertIn("Les e-mails qui vous ont été envoyés", contenu)
        self.assertIn("Rose", contenu)
        self.assertIn("12/11/2026", contenu)  # dates écrites en français, pas « 2026-11-12 »
        self.assertNotIn("2026-11-12", contenu)
        self.assertNotIn(self.jeton, contenu)
        self.assertNotIn("/annuler/", contenu)
        self.assertIn(LIEN_RETIRE, contenu)
        self.assertTrue(Evenement.objects.filter(action="copie_donnees_preparee", participant=self.rose).exists())
        # La copie préparée ne vaut pas réponse : la demande reste à traiter.
        self.assertIsNone(DemandeDonnees.objects.get().traitee_le)

    def test_rgp11_fichier_pour_un_autre_logiciel_sans_lien(self):
        fichier = self.client.post(self.adresse, {"action": "fichier"})
        self.assertEqual(fichier["Content-Type"], "application/json; charset=utf-8")
        self.assertIn("attachment", fichier["Content-Disposition"])
        contenu = fichier.content.decode()
        self.assertIn("Rose", contenu)
        self.assertNotIn(self.jeton, contenu)
        self.assertNotIn("/annuler/", contenu)
        self.assertTrue(Evenement.objects.filter(action="fiche_exportee", participant=self.rose).exists())

    def test_rgp11_une_adresse_ouverte_n_exporte_rien(self):
        page = self.client.get(f"{self.adresse}?action=exporter")
        self.assertEqual(page.status_code, 200)
        self.assertFalse(page.has_header("Content-Disposition"))
        self.assertNotContains(page, "Les e-mails qui vous ont été envoyés")
        self.assertFalse(Evenement.objects.filter(participant=self.rose, categorie="rgpd").exists())
        self.client.get(f"{self.adresse}?action=anonymiser")
        self.assertIsNone(Participant.objects.get(pk=self.rose.pk).anonymise_le)

    def test_rgp11_anonymisation_exige_l_identite_verifiee(self):
        confirmation = self.client.post(self.adresse, {"action": "anonymiser"})
        self.assertContains(confirmation, "J’ai vérifié l’identité de la personne")
        refus = self.client.post(self.adresse, {"action": "anonymiser", "confirme": "1"})
        self.assertContains(refus, "Cochez cette case", status_code=400)
        self.assertIsNone(Participant.objects.get(pk=self.rose.pk).anonymise_le)
        self.client.post(self.adresse, {"action": "anonymiser", "confirme": "1", "identite_verifiee": "1"})
        self.assertIsNotNone(Participant.objects.get(pk=self.rose.pk).anonymise_le)
        self.assertTrue(Evenement.objects.filter(action="identite_verifiee", participant=self.rose).exists())

    def test_rgp11_texte_sans_lien_personnel(self):
        jeton = "A" * 43
        texte = f"Annuler : https://seniors.exemple.fr/annuler/{jeton}/ ou {jeton}. Infos : https://cnil.fr/"
        nettoye = sans_lien_personnel(texte)
        self.assertNotIn(jeton, nettoye)
        self.assertEqual(nettoye.count(LIEN_RETIRE), 2)
        self.assertIn("https://cnil.fr/", nettoye)
        self.assertEqual(valeur_lisible("2026-11-10T08:40:00+00:00"), "10/11/2026 à 9h40")
        self.assertEqual((valeur_lisible(True), valeur_lisible(None)), ("Oui", "—"))


class Rgp13LimitationEtOpposition(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.dpo = creer_agent("dpo")
        self.admin = creer_agent("administrateur")
        self.rose = creer_participant(nom="Martin", prenom="Rose", email="rose@exemple.fr")
        self.gym = creer_activite("Gym douce")
        self.adresse = f"/administration/donnees-personnelles/{self.rose.uuid}/"

    def test_rgp13_demandes_par_le_lien_personnel(self):
        ouvrir_lien(self.client, self.rose)
        adresse = "/annuler/mes-donnees/"
        page = self.client.get(adresse)
        self.assertContains(page, "Limiter l’utilisation de mes données")
        self.assertContains(page, "M’opposer à l’utilisation de mes données")
        for type_demande in (T.LIMITATION, T.OPPOSITION):
            with self.captureOnCommitCallbacks(execute=True):
                reponse = self.client.post(adresse, {"type": type_demande, "personne": str(self.rose.uuid)})
                self.assertEqual(reponse.status_code, 302)
        self.assertEqual(set(DemandeDonnees.objects.values_list("type", flat=True)), {T.LIMITATION, T.OPPOSITION})

    def test_rgp13_limiter_puis_lever(self):
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 12))
        en_file = emails.prevenir(self.rose, seance, ModeleEmail.Code.SEANCE_ANNULEE)
        self.assertIsInstance(en_file, EmailEnFile)
        client = Client()
        connecter(client, self.dpo)
        client.post(self.adresse, {"action": "limiter"})
        self.rose.refresh_from_db()
        self.assertIsNotNone(self.rose.limitee_le)
        self.assertEqual(EmailEnFile.objects.get(pk=en_file.pk).statut, EmailEnFile.Statut.INUTILE)
        self.assertTrue(Evenement.objects.filter(action="utilisation_limitee", participant=self.rose).exists())
        # Plus d'e-mail : un message d'information passe par « À contacter ».
        self.assertNotIsInstance(emails.prevenir(self.rose, seance, ModeleEmail.Code.SEANCE_ANNULEE), EmailEnFile)
        # Plus d'inscription.
        with self.assertRaises(regles.Refus) as refus:
            regles.inscrire(self.admin, self.rose, seance)
        self.assertEqual(refus.exception.code, "fiche_limitee")
        # Fiche en lecture seule, même pour l'administrateur.
        gestion = Client()
        connecter(gestion, self.admin)
        fiche = gestion.get(f"/participants/fiche/{self.rose.uuid}/")
        self.assertContains(fiche, "Utilisation limitée")
        self.assertNotContains(fiche, f"/participants/fiche/{self.rose.uuid}/modifier/")
        self.assertEqual(gestion.get(f"/participants/fiche/{self.rose.uuid}/modifier/").status_code, 403)
        # Levée par le DPO (ou un administrateur), notée au journal.
        client.post(self.adresse, {"action": "lever_limitation"})
        self.rose.refresh_from_db()
        self.assertIsNone(self.rose.limitee_le)
        self.assertTrue(Evenement.objects.filter(action="limitation_levee", participant=self.rose).exists())
        regles.inscrire(self.admin, self.rose, seance)

    def test_rgp13_e_mail_deja_en_file_ne_part_pas(self):
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 12))
        en_file = emails.prevenir(self.rose, seance, ModeleEmail.Code.SEANCE_ANNULEE)
        Participant.objects.filter(pk=self.rose.pk).update(limitee_le=self.maintenant)
        emails.envoyer_file()
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(EmailEnFile.objects.get(pk=en_file.pk).statut, EmailEnFile.Statut.INUTILE)

    def test_rgp13_seuls_le_dpo_et_l_administrateur(self):
        client = Client()
        connecter(client, creer_agent("gestionnaire"))
        self.assertEqual(client.post(self.adresse, {"action": "limiter"}).status_code, 403)
        self.assertIsNone(Participant.objects.get(pk=self.rose.pk).limitee_le)
        connecter(client, self.admin)
        client.post(self.adresse, {"action": "limiter"})
        self.assertIsNotNone(Participant.objects.get(pk=self.rose.pk).limitee_le)
        self.assertFalse(limitation.limiter(self.admin, self.rose))  # déjà limitée : rien de plus


class Rgp10AbsencesRepeteesDeLAnimateur(Rgp10HistoriqueDeLAnimateur):
    """La page « Absences répétées » ne contourne pas RGP-10 (relecture du chantier 19)."""

    def test_rgp10_detail_limite_et_autres_personnes_refusees(self):
        from core.models import Parametres

        Parametres.objects.filter(pk=1).update(seuil_absences=2)
        autre = creer_participant(nom="Autre", prenom="Paul")
        pointer(autre, creer_seance(self.atelier, date=dt.date(2026, 11, 6)), present=False)
        pointer(autre, creer_seance(self.atelier, date=dt.date(2026, 11, 7)), present=False)
        client = Client()
        connecter(client, self.animateur)
        liste = client.get("/participants/absences-repetees/")
        self.assertContains(liste, "Rose Martin")
        self.assertNotContains(liste, "Paul Autre")
        self.assertContains(liste, "Seuil atteint")
        detail = client.get(f"/participants/absences-repetees/{self.rose.uuid}/")
        self.assertEqual(len(detail.context["absences"]), 1)
        self.assertNotContains(detail, "Atelier confidentiel")
        self.assertEqual(client.get(f"/participants/absences-repetees/{autre.uuid}/").status_code, 403)
        # Un compte qui a accès aux fiches voit tout.
        connecter(client, creer_agent("administrateur"))
        self.assertEqual(len(client.get(f"/participants/absences-repetees/{self.rose.uuid}/").context["absences"]), 3)


class Rgp13LimitationSansEffetDeBord(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.admin = creer_agent("administrateur")
        self.rose = creer_participant(nom="Martin", prenom="Rose", email="rose@exemple.fr")
        limitation.limiter(self.admin, self.rose)

    def test_rgp13_enregistrement_d_une_fiche_chargee_avant_ne_leve_pas_la_limitation(self):
        from core.services import participants as services

        perimee = Participant.objects.get(pk=self.rose.pk)
        perimee.limitee_le = None
        perimee.note = "Ancienne note"
        perimee.save()
        self.assertIsNotNone(Participant.objects.get(pk=self.rose.pk).limitee_le)
        with self.assertRaises(ValueError):
            services.modifier(self.admin, perimee, {"note": "Changée"})

    def test_rgp13_la_bascule_de_l_annee_ne_desactive_pas_une_fiche_limitee(self):
        from core.services import annee

        self.assertNotIn(self.rose, annee.fiches_a_renouveler(2027))
        self.regler_heure(2027, 1, 1, 6, 0)
        annee.bascule_annuelle(forcer=True)
        self.assertTrue(Participant.objects.get(pk=self.rose.pk).actif)

    def test_rgp13_limitation_dans_la_copie_et_le_fichier(self):
        from core.services import copie_donnees

        self.rose.refresh_from_db()
        fiche = copie_donnees.rubriques(self.rose)[0]
        self.assertIn(("Utilisation de vos données limitée depuis le", "10/11/2026 à 9h40"), fiche["lignes"][0])
        self.assertIn("utilisation_limitee_depuis_le", copie_donnees.fichier_json(self.rose))

    def test_rgp13_le_rappel_attend_la_levee(self):
        seance = creer_seance(creer_activite(), date=dt.date(2026, 11, 11), debut=(10, 0), fin=(11, 0))
        inscription = inscrire_direct(self.rose, seance)
        self.assertEqual(emails.preparer_rappels(), 0)
        self.assertIsNone(Inscription.objects.get(pk=inscription.pk).rappel_le)
        limitation.lever(self.admin, self.rose)
        self.assertEqual(emails.preparer_rappels(), 1)
