"""Audit du 21 décembre 2026, chantier 15 : liens personnels (PUB-04 à PUB-07).

- PUB-04 : lien de pointage plafonné (durée maximale réglée par l'administrateur), nouveau jeton à chaque envoi,
  dernière utilisation notée et affichée, service prévenu si plus de la moitié d'absents.
- PUB-05 : jamais de jeton en clair en base (fiche, file d'envoi, export) ; les liens déjà envoyés fonctionnent encore
  après la migration.
- PUB-06 : un jeton valable passe toujours, même depuis une adresse bloquée pour trop de jetons faux ; table des
  essais plafonnée.
- PUB-07 : la version n'est visible que des agents connectés ; le cache hors connexion porte une empreinte.
"""

import datetime as dt
import importlib

from django.conf import settings
from django.core import mail
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import Client, TestCase

from core import jetons, timeutils
from core.models import EmailEnFile, Evenement, Intervenant, Parametres, Participant, TentativeConnexion
from core.security import PLAFOND_PAR_IP, noter_echec_ip
from core.services import emails, lien_personnel, lien_pointage, rgpd
from core.services import inscriptions as regles
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    corps_envoye,
    creer_activite,
    creer_agent,
    creer_intervenant,
    creer_participant,
    creer_seance,
    donner_lien_pointage,
    inscrire_direct,
    jeton_de,
    lien_envoye,
)

MARDI = dt.date(2026, 11, 10)
MIGRATION = "0039_liens_personnels_empreintes"


def textes_de_la_base():
    """Toutes les valeurs texte des tables de l'application (pour y chercher un jeton)."""
    valeurs = []
    with connection.cursor() as curseur:
        curseur.execute(
            "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'public' "
            "AND data_type IN ('character varying', 'text') AND table_name LIKE 'core_%%'"
        )
        for table, colonne in curseur.fetchall():
            curseur.execute(f'SELECT "{colonne}" FROM "{table}" WHERE "{colonne}" IS NOT NULL')  # noqa: S608
            valeurs.extend(ligne[0] for ligne in curseur.fetchall())
    return "\n".join(valeurs)


# --- PUB-04 -------------------------------------------------------------------------------------------------------


class LienDePointagePlafonne(TestAvecHeure):
    """Heure figée : mardi 10 novembre 2026, 9 h 40."""

    def setUp(self):
        super().setUp()
        self.admin = Client()
        connecter(self.admin, creer_agent("administrateur"))
        self.gym = creer_activite("Gym douce")
        self.intervenant = creer_intervenant("Sophie Lambert")
        self.adresse = f"/administration/intervenants/{self.intervenant.uuid}/"

    def enregistrer(self, fin):
        return self.admin.post(self.adresse, {"nom": "Sophie Lambert", "exterieur": "on", "actif": "on",
                                              "email": "sophie@exemple.fr", "activites_pointees": [self.gym.pk],
                                              "lien_valable_jusqu_au": fin})

    def envoyer(self):
        return self.admin.post(self.adresse, {"action": "envoyer_lien"}, follow=True)

    def test_date_de_fin_plafonnee_et_duree_proposee_plus_courte(self):
        page = self.admin.get(self.adresse)
        self.assertContains(page, 'value="2027-01-10"')  # proposé : deux mois
        self.assertContains(page, "Au plus 4 mois après l’envoi du lien")
        reponse = self.enregistrer("2027-12-31")
        self.assertContains(reponse, "Au plus 4 mois : choisissez le 10/03/2027 au plus tard.")
        self.assertIsNone(Intervenant.objects.get(pk=self.intervenant.pk).lien_valable_jusqu_au)
        self.enregistrer("2027-03-10")
        self.assertEqual(Intervenant.objects.get(pk=self.intervenant.pk).lien_valable_jusqu_au, dt.date(2027, 3, 10))

    def test_une_date_trop_lointaine_n_est_jamais_envoyee(self):
        Intervenant.objects.filter(pk=self.intervenant.pk).update(
            email="sophie@exemple.fr", lien_valable_jusqu_au=dt.date(2027, 12, 31))
        self.intervenant.activites_pointees.set([self.gym])
        self.assertContains(self.envoyer(), "La date de fin dépasse la durée maximale du lien (4 mois)")
        self.assertFalse(EmailEnFile.objects.filter(code="lien_pointage").exists())

    def test_plafond_aussi_pour_les_liens_deja_envoyes(self):
        # Lien envoyé il y a cinq mois avec une date de fin lointaine (avant la correction) : il ne fonctionne plus.
        intervenant = creer_intervenant("Paul", email="paul@exemple.fr", lien_valable_jusqu_au=dt.date(2027, 6, 30),
                                        lien_envoye_le=timeutils.now() - dt.timedelta(days=150))
        intervenant.activites_pointees.set([self.gym])
        jeton = donner_lien_pointage(intervenant)
        self.assertEqual(Client().get(f"/pointage/{jeton}/").status_code, 404)
        # Envoyé il y a un mois : il fonctionne, jusqu'à quatre mois après l'envoi au plus.
        Intervenant.objects.filter(pk=intervenant.pk).update(lien_envoye_le=timeutils.now() - dt.timedelta(days=31))
        self.assertEqual(Client().get(f"/pointage/{jeton}/").status_code, 200)
        self.assertEqual(lien_pointage.valable_jusquau(Intervenant.objects.get(pk=intervenant.pk)),
                         dt.date(2027, 2, 10))

    def test_duree_maximale_reglee_par_l_administrateur_seulement(self):
        self.assertContains(self.admin.get("/administration/parametres/"), 'name="lien_pointage_mois_max"')
        service = Client()
        connecter(service, creer_agent("gestionnaire", parametres=True))
        page = service.get("/administration/parametres/")
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, "lien_pointage_mois_max")
        service.post("/administration/parametres/", {"lien_pointage_mois_max": "12"})
        self.assertEqual(Parametres.charger().lien_pointage_mois_max, 4)
        formulaire = self.admin.get("/administration/parametres/").context["form"]
        donnees = {nom: valeur for nom, valeur in formulaire.initial.items()
                   if nom in formulaire.fields and valeur not in (None, False)}
        donnees.update(lien_pointage_mois_max="2", accessibilite_etat="non")
        self.admin.post("/administration/parametres/", donnees)
        self.assertEqual(Parametres.charger().lien_pointage_mois_max, 2)
        self.assertEqual(Evenement.objects.filter(action="parametres_modifies").latest("le").details
                         .get("lien_pointage_mois_max"), "2")
        self.assertContains(self.admin.get(self.adresse), 'value="2027-01-10"')  # 2 mois, pas plus

    def test_nouveau_jeton_a_chaque_envoi(self):
        self.enregistrer("2026-12-31")
        self.envoyer()
        premier = jetons.jeton_verifie(*Intervenant.objects.values_list("pointage_sel", "pointage_empreinte")
                                       .get(pk=self.intervenant.pk), jetons.POINTAGE)
        self.assertEqual(Client().get(f"/pointage/{premier}/").status_code, 200)
        self.envoyer()  # « Renvoyer le lien »
        second = jetons.jeton_verifie(*Intervenant.objects.values_list("pointage_sel", "pointage_empreinte")
                                      .get(pk=self.intervenant.pk), jetons.POINTAGE)
        self.assertNotEqual(premier, second)
        self.assertEqual(Client().get(f"/pointage/{premier}/").status_code, 404)
        self.assertEqual(Client().get(f"/pointage/{second}/").status_code, 200)
        # Le premier e-mail, pas encore parti, ne part plus : son lien n'est plus le bon.
        emails.envoyer_file()
        envoyes = [m.body for m in mail.outbox]
        self.assertEqual(len(envoyes), 1)
        self.assertIn(f"/pointage/{second}/", envoyes[0])

    def test_derniere_utilisation_notee_et_affichee(self):
        self.enregistrer("2026-12-31")
        self.envoyer()
        self.assertContains(self.admin.get(self.adresse), "Le lien n’a pas encore été utilisé.")
        jeton = jetons.jeton_verifie(*Intervenant.objects.values_list("pointage_sel", "pointage_empreinte")
                                     .get(pk=self.intervenant.pk), jetons.POINTAGE)
        Client().get(f"/pointage/{jeton}/")  # ouverture de l'adresse (parfois par la messagerie elle-même)
        self.assertIsNone(Intervenant.objects.get(pk=self.intervenant.pk).lien_utilise_le)
        seance = creer_seance(self.gym, date=MARDI, debut=(9, 30), fin=(10, 30))
        Client().get(f"/pointage/{jeton}/{seance.uuid}/")
        self.assertEqual(Intervenant.objects.get(pk=self.intervenant.pk).lien_utilise_le, self.maintenant)
        self.assertContains(self.admin.get(self.adresse), "Dernière utilisation du lien : le 10/11/2026 à 9h40")
        self.assertContains(self.admin.get("/administration/intervenants/"), "utilisé le 10/11/2026 à 9h40")


class AlerteAbsentsParLien(TestAvecHeure):
    def setUp(self):
        super().setUp()
        Parametres.objects.filter(pk=1).update(adresse_service="seniors@exemple.fr")
        self.gym = creer_activite("Gym douce")
        self.seance = creer_seance(self.gym, date=MARDI, debut=(9, 30), fin=(10, 30))
        self.personnes = [creer_participant(prenom=p, nom="Colin") for p in ("Marie", "Jean", "Paul")]
        for personne in self.personnes:
            inscrire_direct(personne, self.seance)
        self.intervenant = creer_intervenant("Sophie Lambert", email="sophie@exemple.fr",
                                             lien_valable_jusqu_au=dt.date(2026, 12, 31),
                                             lien_envoye_le=timeutils.now())
        self.intervenant.activites_pointees.set([self.gym])

    def pointer(self, absents):
        return lien_pointage.pointer(self.intervenant, self.seance,
                                     {p.pk: p not in absents for p in self.personnes})

    def test_plus_de_la_moitie_d_absents_le_service_est_prevenu(self):
        self.pointer(self.personnes[:2])
        alerte = EmailEnFile.objects.get(code=lien_pointage.CODE_ALERTE)
        self.assertEqual((alerte.destinataire, alerte.statut, alerte.seance), ("seniors@exemple.fr", "a_envoyer",
                                                                               self.seance))
        self.assertIn("2 absents sur 3", alerte.corps)
        self.assertIn("Sophie Lambert", alerte.corps)
        self.assertIn(f"/accueil/pointage/{self.seance.uuid}/", alerte.corps)
        for personne in self.personnes:  # aucun nom de participant
            self.assertNotIn(personne.prenom, alerte.corps)
        self.assertFalse(mail.outbox)  # par la file d'envoi, jamais pendant la requête
        self.assertTrue(Evenement.objects.filter(action="pointage_lien_absents").exists())

    def test_la_moitie_ou_moins_rien(self):
        self.pointer(self.personnes[:1])
        self.assertFalse(EmailEnFile.objects.filter(code=lien_pointage.CODE_ALERTE).exists())

    def test_sans_adresse_du_service_trace_au_journal(self):
        Parametres.objects.filter(pk=1).update(adresse_service="")
        self.pointer(self.personnes)
        self.assertFalse(EmailEnFile.objects.filter(code=lien_pointage.CODE_ALERTE).exists())
        self.assertTrue(Evenement.objects.filter(action="pointage_lien_absents").exists())


# --- PUB-05 -------------------------------------------------------------------------------------------------------


class JetonsJamaisEnClair(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.marie = creer_participant(prenom="Marie", email="marie@exemple.fr")
        self.gym = creer_activite("Gym douce")

    def test_lien_personnel_ni_en_base_ni_dans_la_file_mais_dans_l_e_mail_envoye(self):
        regles.inscrire(creer_agent("agent"), self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 19)))
        jeton = jeton_de(self.marie)
        self.assertNotIn(jeton, textes_de_la_base())
        email = EmailEnFile.objects.get(participant=self.marie)
        self.assertEqual(email.lien_empreinte, lien_personnel.empreinte(jeton))
        self.assertIn(emails.LIEN, email.corps)
        emails.envoyer_file()
        self.assertIn(f"/annuler/{jeton}/", mail.outbox[0].body)
        self.assertNotIn(jeton, textes_de_la_base())  # ni après l'envoi
        self.assertEqual(Client().get(f"/annuler/{jeton}/").status_code, 302)

    def test_jeton_de_pointage_ni_en_base_ni_dans_la_file(self):
        intervenant = creer_intervenant("Sophie", email="sophie@exemple.fr",
                                        lien_valable_jusqu_au=dt.date(2026, 12, 31))
        intervenant.activites_pointees.set([self.gym])
        lien_pointage.envoyer(None, intervenant)
        intervenant.refresh_from_db()
        jeton = jetons.jeton_verifie(intervenant.pointage_sel, intervenant.pointage_empreinte, jetons.POINTAGE)
        self.assertNotIn(jeton, textes_de_la_base())
        emails.envoyer_file()
        self.assertIn(f"/pointage/{jeton}/", mail.outbox[0].body)
        self.assertNotIn(jeton, textes_de_la_base())

    def test_lien_en_clair_d_un_ancien_e_mail_masque_apres_envoi_et_dans_l_export(self):
        ancien = "http://localhost:8000/annuler/" + "a" * 43 + "/"
        message = EmailEnFile.objects.create(participant=self.marie, destinataire="marie@exemple.fr", sujet="Rappel",
                                             corps=f"Votre lien :\n{ancien}\nÀ bientôt",
                                             prochaine_tentative=self.maintenant)
        export = rgpd.exporter(self.marie)
        self.assertNotIn(ancien, str(export))
        self.assertIn("[lien personnel, masqué]", export["emails"][0]["texte"])
        emails.envoyer_file()
        self.assertIn(ancien, mail.outbox[0].body)
        message.refresh_from_db()
        self.assertNotIn(ancien, message.corps)

    def test_suivi_des_e_mails_sans_le_lien(self):
        regles.inscrire(creer_agent("agent"), self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 19)))
        admin = Client()
        connecter(admin, creer_agent("administrateur"))
        email = EmailEnFile.objects.get(participant=self.marie)
        page = admin.get(f"/administration/e-mails-envoyes/{email.uuid}/")
        self.assertContains(page, "[lien personnel, masqué]")
        self.assertNotContains(page, jeton_de(self.marie))

    def test_cle_du_serveur_changee_le_lien_n_est_jamais_faux(self):
        lien_envoye(self.marie)
        with self.settings(SENIORS_TOTP_KEY="une-autre-cle-du-serveur-de-32-caracteres-au-moins"):
            self.assertIsNone(jeton_de(self.marie))  # le sel ne redonne plus le même jeton
            regles.inscrire(creer_agent("agent"), self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 19)))
            email = EmailEnFile.objects.get(participant=self.marie)
            jeton = jeton_de(self.marie)  # un nouveau lien, refabriqué avec la nouvelle clé
            self.assertIn(f"/annuler/{jeton}/", corps_envoye(email))
            self.assertEqual(Client().get(f"/annuler/{jeton}/").status_code, 302)


class MigrationDesLiensExistants(TestAvecHeure):
    """La migration remplace les jetons gardés en clair sans casser les liens déjà envoyés encore valables."""

    def setUp(self):
        super().setUp()
        executeur = MigrationExecutor(connection)
        etat = executeur.loader.project_state(("core", "0038_lien_personnel_limite"))
        migration = executeur.loader.get_migration("core", MIGRATION)
        for operation in migration.operations[:-2]:  # tout sauf la conversion et le retrait des colonnes
            operation.state_forwards("core", etat)
        self.anciens = etat.apps
        self.module = importlib.import_module(f"core.migrations.{MIGRATION}")

    def test_liens_envoyes_encore_valables_et_file_d_envoi(self):
        AncienParticipant = self.anciens.get_model("core", "Participant")
        AncienIntervenant = self.anciens.get_model("core", "Intervenant")
        marie = creer_participant(prenom="Marie", email="marie@exemple.fr")
        jean = creer_participant(prenom="Jean", email="jean@exemple.fr")  # lien jamais envoyé
        ancien, jamais = "m" * 43, "n" * 43
        AncienParticipant.objects.filter(pk=marie.pk).update(jeton_annulation=ancien,
                                                             lien_derniere_seance=dt.date(2026, 11, 19))
        AncienParticipant.objects.filter(pk=jean.pk).update(jeton_annulation=jamais)
        site = settings.SENIORS_SITE_URL
        parti = EmailEnFile.objects.create(participant=marie, destinataire=marie.email, sujet="Confirmation",
                                           corps=f"Lien :\n{site}/annuler/{ancien}/\nFin", statut="envoye",
                                           prochaine_tentative=self.maintenant)
        en_file = EmailEnFile.objects.create(participant=marie, destinataire=marie.email, sujet="Rappel",
                                             corps=f"Lien :\n{site}/annuler/{ancien}/\nFin",
                                             prochaine_tentative=self.maintenant)
        gym = creer_activite("Gym douce")
        sophie = creer_intervenant("Sophie", email="sophie@exemple.fr", lien_valable_jusqu_au=dt.date(2026, 12, 31),
                                   lien_envoye_le=self.maintenant)
        sophie.activites_pointees.set([gym])
        AncienIntervenant.objects.filter(pk=sophie.pk).update(jeton_pointage="p" * 43)
        lien_sophie = EmailEnFile.objects.create(code="lien_pointage", destinataire=sophie.email, sujet="Lien",
                                                 corps=f"Lien :\n{site}/pointage/{'p' * 43}/\n", statut="envoye",
                                                 prochaine_tentative=self.maintenant)

        self.module.convertir(self.anciens, None)

        self.assertFalse(AncienParticipant.objects.filter(jeton_annulation__isnull=False).exists())
        self.assertFalse(AncienIntervenant.objects.filter(jeton_pointage__isnull=False).exists())
        for valeur in (ancien, jamais, "p" * 43):
            self.assertNotIn(valeur, textes_de_la_base())
        # Le lien déjà envoyé fonctionne encore, jusqu'à la fin de sa validité, sans être prolongé.
        self.assertEqual(Client().get(f"/annuler/{ancien}/").status_code, 302)
        self.assertEqual(Client().get(f"/annuler/{jamais}/").status_code, 404)
        self.assertEqual(Client().get(f"/pointage/{'p' * 43}/").status_code, 200)
        # L'e-mail encore en file porte le nouveau lien, mis à l'envoi ; celui déjà parti ne garde que le repère.
        en_file.refresh_from_db()
        parti.refresh_from_db()
        lien_sophie.refresh_from_db()
        nouveau = jeton_de(marie)
        self.assertIn(f"/annuler/{nouveau}/", corps_envoye(en_file))
        self.assertIn(emails.LIEN, parti.corps)
        self.assertIn(emails.LIEN, lien_sophie.corps)
        self.assertEqual(Client().get(f"/annuler/{nouveau}/").status_code, 302)
        regles.inscrire(creer_agent("agent"), marie, creer_seance(gym, date=dt.date(2026, 12, 17)))
        self.regler_heure(2026, 12, 20, 9, 0)  # 30 jours après le 19 novembre : l'ancien lien a expiré
        self.assertEqual(Client().get(f"/annuler/{ancien}/").status_code, 404)
        self.assertEqual(Client().get(f"/annuler/{nouveau}/").status_code, 302)  # le nouveau a été prolongé

    def test_lien_rendu_inutilisable_aussi_l_ancien(self):
        marie = creer_participant(prenom="Marie", email="marie@exemple.fr")
        self.anciens.get_model("core", "Participant").objects.filter(pk=marie.pk).update(
            jeton_annulation="m" * 43, lien_derniere_seance=dt.date(2026, 11, 19))
        EmailEnFile.objects.create(participant=marie, destinataire=marie.email, sujet="Confirmation", statut="envoye",
                                   corps=f"{settings.SENIORS_SITE_URL}/annuler/{'m' * 43}/",
                                   prochaine_tentative=self.maintenant)
        self.module.convertir(self.anciens, None)
        client = Client()
        self.assertEqual(client.get(f"/annuler/{'m' * 43}/").status_code, 302)
        lien_personnel.rendre_inutilisable(Participant.objects.get(pk=marie.pk))
        self.assertEqual(client.get("/annuler/").status_code, 403)  # session ouverte avec l'ancien : fermée
        self.assertEqual(Client().get(f"/annuler/{'m' * 43}/").status_code, 404)


# --- PUB-06 -------------------------------------------------------------------------------------------------------


class LienValableJamaisBloque(TestCase):
    """Sans heure figée : la limitation compte les essais des 15 dernières minutes."""

    def test_annulation_un_vrai_lien_passe_meme_apres_trop_de_jetons_faux(self):
        marie = creer_participant(prenom="Marie", email="marie@exemple.fr")
        adresse = lien_envoye(marie)
        client = Client()
        for _ in range(25):
            client.get("/annuler/" + "b" * 43 + "/")
        self.assertContains(client.get("/annuler/" + "c" * 43 + "/"), "Trop d’essais", status_code=429)
        self.assertEqual(client.get(adresse).status_code, 302)
        self.assertEqual(client.get(adresse.replace("/annuler/", "/annuler/") + "mes-donnees/").status_code, 302)

    def test_pointage_un_vrai_lien_passe_meme_apres_trop_de_jetons_faux(self):
        intervenant = creer_intervenant("Sophie", email="sophie@exemple.fr",
                                        lien_valable_jusqu_au=timeutils.today() + dt.timedelta(days=30),
                                        lien_envoye_le=timeutils.now())
        jeton = donner_lien_pointage(intervenant)
        client = Client()
        for _ in range(25):
            client.get("/pointage/" + "b" * 43 + "/")
        self.assertContains(client.get("/pointage/" + "c" * 43 + "/"), "Trop d’essais", status_code=429)
        self.assertEqual(client.get(f"/pointage/{jeton}/").status_code, 200)

    def test_table_des_essais_plafonnee(self):
        for _ in range(PLAFOND_PAR_IP + 50):
            noter_echec_ip("192.0.2.7", TentativeConnexion.Objet.ANNULATION)
        self.assertEqual(TentativeConnexion.objects.filter(ip="192.0.2.7").count(), PLAFOND_PAR_IP)
        noter_echec_ip("192.0.2.7", TentativeConnexion.Objet.POINTAGE)  # compté à part
        self.assertEqual(TentativeConnexion.objects.filter(ip="192.0.2.7", objet="pointage").count(), 1)
        TentativeConnexion.objects.update(le=timeutils.now() - dt.timedelta(days=2))
        noter_echec_ip("192.0.2.8", TentativeConnexion.Objet.ANNULATION)
        self.assertEqual(TentativeConnexion.objects.count(), 1)  # les anciens essais sont effacés
        index = [tuple(i.fields) for i in TentativeConnexion._meta.indexes]
        self.assertIn(("ip", "objet", "le"), index)


# --- PUB-07 -------------------------------------------------------------------------------------------------------


class VersionCacheeSansCompte(TestCase):
    def test_pages_sans_compte_sans_la_version(self):
        for adresse in ("/connexion/", "/vos-donnees/", "/accessibilite/", "/page-qui-n-existe-pas/",
                        "/annuler/" + "a" * 43 + "/", "/sw.js"):
            self.assertNotIn(settings.SENIORS_VERSION, Client().get(adresse).content.decode(), adresse)

    def test_agent_connecte_voit_la_version(self):
        client = Client()
        connecter(client, creer_agent("agent"))
        self.assertContains(client.get("/accueil/"), f"Activités Seniors {settings.SENIORS_VERSION}")

    def test_sans_double_authentification_pas_de_version(self):
        client = Client()
        client.force_login(creer_agent("agent"))  # mot de passe donné, code pas encore saisi
        self.assertNotIn(settings.SENIORS_VERSION, client.get("/connexion/", follow=True).content.decode())

    def test_cache_hors_connexion_nomme_par_une_empreinte(self):
        contenu = Client().get("/sw.js").content.decode()
        self.assertRegex(contenu, r'"cache": "[0-9a-f]{16}"')
        with self.settings(SENIORS_VERSION="9.9.9"):
            autre = Client().get("/sw.js").content.decode()
        self.assertNotEqual(contenu, autre)  # une nouvelle version vide l'ancien cache
        self.assertNotIn("9.9.9", autre)


# --- Relecture séparée ---------------------------------------------------------------------------------------------


class RetourArriereDuCodeSeul(TestAvecHeure):
    """Après un retour arrière du code seul, l'ancienne version écrit de nouveau des jetons en clair (colonnes gardées
    vides pour elle) : la mise à jour suivante les convertit (conversion refaite après chaque « migrate »)."""

    def ecrire(self, table, colonne, pk, valeur):
        with connection.cursor() as curseur:
            curseur.execute(f'UPDATE "{table}" SET "{colonne}" = %s WHERE id = %s', [valeur, pk])  # noqa: S608

    def remettre_a_jour(self):
        from django.apps import apps

        from core.apps import convertir_jetons_en_clair

        convertir_jetons_en_clair(sender=apps.get_app_config("core"), apps=apps)

    def test_lien_rendu_inutilisable_pendant_le_retour_arriere_ne_revit_pas(self):
        marie = creer_participant(prenom="Marie", email="marie@exemple.fr")
        avant = lien_envoye(marie, dt.date(2026, 11, 19))
        self.assertEqual(Client().get(avant).status_code, 302)
        # Pendant le retour arrière : « Rendre inutilisable » écrit un nouveau jeton en clair, envoyé ensuite.
        site = settings.SENIORS_SITE_URL
        self.ecrire("core_participant", "jeton_annulation", marie.pk, "r" * 43)
        EmailEnFile.objects.create(participant=marie, destinataire=marie.email, sujet="Rappel", statut="envoye",
                                   corps=f"{site}/annuler/{'r' * 43}/", prochaine_tentative=self.maintenant)
        en_file = EmailEnFile.objects.create(participant=marie, destinataire=marie.email, sujet="Rappel",
                                             corps=f"{site}/annuler/{'r' * 43}/", prochaine_tentative=self.maintenant)
        # Fiche dont le jeton n'est jamais parti : il n'est pas gardé.
        jean = creer_participant(prenom="Jean", email="jean@exemple.fr")
        self.ecrire("core_participant", "jeton_annulation", jean.pk, "s" * 43)
        Participant.objects.filter(pk=jean.pk).update(lien_derniere_seance=dt.date(2026, 11, 19))
        self.remettre_a_jour()
        self.assertEqual(Client().get(avant).status_code, 404)  # révoqué pendant le retour arrière : le reste
        self.assertEqual(Client().get(f"/annuler/{'r' * 43}/").status_code, 302)  # parti : fonctionne
        self.assertEqual(Client().get(f"/annuler/{'s' * 43}/").status_code, 404)  # jamais parti
        self.assertNotIn("r" * 43, textes_de_la_base())
        en_file.refresh_from_db()
        self.assertIn(f"/annuler/{jeton_de(marie)}/", corps_envoye(en_file))
        self.remettre_a_jour()  # sans effet la fois suivante
        self.assertEqual(Client().get(f"/annuler/{'r' * 43}/").status_code, 302)

    def test_adresse_de_l_intervenant_changee_pendant_le_retour_arriere(self):
        gym = creer_activite("Gym douce")
        sophie = creer_intervenant("Sophie", email="sophie@exemple.fr", lien_valable_jusqu_au=dt.date(2026, 12, 31))
        sophie.activites_pointees.set([gym])
        lien_pointage.envoyer(None, sophie)
        emails.envoyer_file()
        jeton = mail.outbox[0].body.split("/pointage/")[1].split("/")[0]
        self.assertEqual(Client().get(f"/pointage/{jeton}/").status_code, 200)
        Intervenant.objects.filter(pk=sophie.pk).update(email="autre@exemple.fr")  # l'ancienne version n'y peut rien
        self.remettre_a_jour()
        self.assertEqual(Client().get(f"/pointage/{jeton}/").status_code, 404)


class CorrectionsDeLaRelecture(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.marie = creer_participant(prenom="Marie", email="marie@exemple.fr")
        self.gym = creer_activite("Gym douce")

    def test_e_mail_masque_sans_lien_connu_renvoye_avec_une_phrase(self):
        message = EmailEnFile.objects.create(participant=self.marie, destinataire="marie@exemple.fr", sujet="Rappel",
                                             corps=f"Votre lien :\n{emails.LIEN}\n", statut="echec",
                                             prochaine_tentative=self.maintenant)
        self.assertNotIn(emails.LIEN, corps_envoye(message))
        self.assertIn(emails.LIEN_REMPLACE, corps_envoye(message))

    def test_le_lien_d_un_agent_vers_la_seance_n_est_pas_masque(self):
        texte = "Vérifiez : http://localhost:8000/accueil/pointage/0b2c/ et http://localhost:8000/pointage/abc/"
        self.assertEqual(emails.masquer_liens(texte),
                         "Vérifiez : http://localhost:8000/accueil/pointage/0b2c/ et [lien personnel, masqué]")

    def test_pas_de_lien_dans_l_objet(self):
        from administration.forms import SUJET_SANS_LIEN, ModeleEmailForm
        from core.models import ModeleEmail

        modele = ModeleEmail.objects.get(code=ModeleEmail.Code.RAPPEL_SEANCE)
        form = ModeleEmailForm({"actif": "on", "delai_heures": "48", "sujet": "Rappel {annulation}",
                                "corps": modele.corps}, instance=modele)
        self.assertFalse(form.is_valid())
        self.assertIn(SUJET_SANS_LIEN, form.errors["sujet"])
        ModeleEmail.objects.filter(pk=modele.pk).update(sujet="Rappel {activite} {annulation}")
        email = emails.mettre_en_file(self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 12)),
                                      ModeleEmail.Code.RAPPEL_SEANCE)
        self.assertEqual(email.sujet, "Rappel Gym douce")

    def test_fiche_d_intervenant_lue_avant_un_envoi_ne_defait_pas_le_lien(self):
        sophie = creer_intervenant("Sophie", email="sophie@exemple.fr", lien_valable_jusqu_au=dt.date(2026, 12, 31))
        sophie.activites_pointees.set([self.gym])
        lue = Intervenant.objects.get(pk=sophie.pk)
        lien_pointage.envoyer(None, sophie)
        lue.nom = "Sophie Lambert"
        lue.save()
        fiche = Intervenant.objects.get(pk=sophie.pk)
        self.assertEqual(fiche.nom, "Sophie Lambert")
        self.assertIsNotNone(fiche.pointage_empreinte)
        self.assertIsNotNone(fiche.lien_envoye_le)

    def test_essais_comptes_par_reseau_ipv6(self):
        client = Client()
        for n in range(20):
            client.get("/annuler/" + "b" * 43 + "/", REMOTE_ADDR=f"2001:db8:1:2::{n + 1:x}")
        reponse = client.get("/annuler/" + "c" * 43 + "/", REMOTE_ADDR="2001:db8:1:2::ffff")
        self.assertEqual(reponse.status_code, 429)  # même /64 : même compteur
        self.assertEqual(client.get("/annuler/" + "c" * 43 + "/", REMOTE_ADDR="2001:db8:9::1").status_code, 404)

    def test_essais_de_liens_gardes_le_temps_de_la_fenetre(self):
        noter_echec_ip("192.0.2.9", TentativeConnexion.Objet.ANNULATION)
        noter_echec_ip("192.0.2.9", TentativeConnexion.Objet.CONNEXION)
        TentativeConnexion.objects.update(le=self.maintenant - dt.timedelta(minutes=20))
        noter_echec_ip("192.0.2.10", TentativeConnexion.Objet.POINTAGE)
        self.assertEqual(sorted(TentativeConnexion.objects.values_list("objet", flat=True)),
                         ["connexion", "pointage"])
