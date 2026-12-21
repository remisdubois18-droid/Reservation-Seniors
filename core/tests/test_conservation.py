"""Durée de conservation des données des participants (RG-27 : 24 mois, DUA 841/16) et page « Vos données
personnelles ».

L'heure des tests est figée au 10 novembre 2026 : avec 24 mois, les séances d'avant le 10 novembre 2024 perdent les
noms des personnes.
"""

import datetime as dt
from io import StringIO

from django.conf import settings
from django.core.management import call_command
from django.test import Client

from core import timeutils
from core.models import (
    AContacter,
    Adhesion,
    CorrectionPointage,
    EmailAutomatique,
    EmailEnFile,
    EnvoiAutomatique,
    EnvoiHorsConnexion,
    Evenement,
    FeuillePointage,
    Inscription,
    LignePointage,
    ModeleEmail,
    Parametres,
    Participant,
    SerieInscriptions,
)
from core.services import conservation, emails, hors_connexion, pointage
from core.tests.fabriques import (
    TestAvecHeure,
    connecter,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
    inscrire_direct,
)
from statistiques import calculs

S = Inscription.Statut
VEILLE_DE_LA_LIMITE = dt.date(2024, 11, 9)
LIMITE = dt.date(2024, 11, 10)


def vieillir(participant, jour=dt.date(2024, 1, 15)):
    """Fiche créée et modifiée pour la dernière fois ce jour-là."""
    instant = timeutils.aware(dt.datetime.combine(jour, dt.time(10, 0)))
    Participant.objects.filter(pk=participant.pk).update(cree_le=instant, modifie_le=instant)


def pointer(seance, presences):
    feuille = FeuillePointage.objects.create(seance=seance, valide_le=seance.fin)
    for participant, present in presences:
        LignePointage.objects.create(feuille=feuille, participant=participant, present=present)
    return feuille


class SeancesAnciennes(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.activite = creer_activite("Gym douce")
        self.ancienne = creer_seance(self.activite, date=VEILLE_DE_LA_LIMITE)
        self.gardee = creer_seance(self.activite, date=LIMITE)
        self.anne = creer_participant(nom="Martin", prenom="Anne")
        self.paul = creer_participant(nom="Durand", prenom="Paul")
        for personne in (self.anne, self.paul):
            inscrire_direct(personne, self.ancienne)
        inscrire_direct(creer_participant(), self.ancienne, statut=S.RETIRE, motif_retrait="hospitalisée")
        inscrire_direct(self.anne, self.gardee)
        feuille = pointer(self.ancienne, [(self.anne, True), (self.paul, False)])
        pointer(self.gardee, [(self.anne, True)])
        CorrectionPointage.objects.create(feuille=feuille, participant=self.paul, avant=True, apres=False)
        AContacter.objects.create(participant=self.paul, seance=self.ancienne, raison=AContacter.Raison.SEANCE_MODIFIEE)
        EmailEnFile.objects.create(destinataire="anne@exemple.fr", sujet="Rappel", corps="Bonjour Anne",
                                   participant=self.anne, seance=self.ancienne, prochaine_tentative=self.maintenant)
        EnvoiHorsConnexion.objects.create(identifiant_client="appareil-0001", seance=self.ancienne,
                                          valide_sur_appareil_le=self.maintenant, donnees={"presences": ["x"]},
                                          issue=EnvoiHorsConnexion.Issue.APPLIQUE)
        email = EmailAutomatique.objects.create(nom="Après", moment=EmailAutomatique.Moment.APRES, delai=1,
                                                unite="jours", sujet="Merci", corps="Merci {prenom}",
                                                actif_depuis=self.maintenant)
        EnvoiAutomatique.objects.create(email=email, participant=self.anne, seance=self.ancienne, le=self.maintenant)
        Evenement.objects.create(categorie="inscriptions", action="inscription", resume="Inscription",
                                 participant=self.anne, seance=self.ancienne, details={"participant": self.anne.pk})

    def test_rg27_la_seance_ne_garde_que_ses_nombres(self):
        rapport = conservation.appliquer()
        self.ancienne.refresh_from_db()
        self.assertIsNotNone(self.ancienne.anonymisee_le)
        self.assertEqual(
            (self.ancienne.inscrits_anonymes, self.ancienne.presents_anonymes, self.ancienne.absents_anonymes),
            (2, 1, 1),
        )
        self.assertFalse(Inscription.objects.filter(seance=self.ancienne).exists())
        self.assertFalse(LignePointage.objects.filter(feuille__seance=self.ancienne).exists())
        self.assertFalse(CorrectionPointage.objects.exists())
        self.assertFalse(AContacter.objects.exists())
        self.assertFalse(EmailEnFile.objects.filter(seance=self.ancienne).exists())
        self.assertFalse(EnvoiHorsConnexion.objects.exists())
        self.assertFalse(EnvoiAutomatique.objects.exists())
        ligne = Evenement.objects.get(action="inscription")
        self.assertEqual((ligne.participant, ligne.details), (None, {}))
        self.assertEqual((rapport["seances"], rapport["inscriptions"], rapport["pointages"]), (1, 3, 2))
        # La séance du jour limite est gardée telle quelle, et Anne (inscrite à celle-ci) aussi.
        self.gardee.refresh_from_db()
        self.assertIsNone(self.gardee.anonymisee_le)
        self.assertTrue(Inscription.objects.filter(seance=self.gardee, participant=self.anne).exists())
        self.assertTrue(Participant.objects.filter(pk=self.anne.pk).exists())
        self.assertTrue(Evenement.objects.filter(action="conservation", categorie="rgpd").exists())

    def test_rg27_deuxieme_passage_sans_effet(self):
        conservation.appliquer()
        self.assertEqual(conservation.appliquer()["seances"], 0)
        self.assertEqual(conservation.bilan()["seances"], 0)

    def test_rg27_duree_reglable(self):
        Parametres.objects.filter(pk=1).update(conservation_participants_mois=36)
        self.assertEqual(conservation.appliquer()["seances"], 0)
        self.ancienne.refresh_from_db()
        self.assertIsNone(self.ancienne.anonymisee_le)

    def test_rg27_essai_puis_passage(self):
        sortie = StringIO()
        call_command("purger_donnees", "--essai", stdout=sortie)
        self.assertIn("Données d’avant le 10/11/2024 : 1 séance(s) perdraient les noms", sortie.getvalue())
        self.assertIn("Rien n’a été modifié.", sortie.getvalue())
        self.assertTrue(Inscription.objects.filter(seance=self.ancienne).exists())
        sortie = StringIO()
        call_command("taches_quotidiennes", stdout=sortie)
        self.assertIn("Conservation (24 mois, données d’avant le 10/11/2024) : 1 séance(s) sans les noms",
                      sortie.getvalue())
        self.assertFalse(Inscription.objects.filter(seance=self.ancienne).exists())

    def test_rg27_statistiques_avec_les_nombres_gardes(self):
        avant = calculs.calculer(dt.date(2024, 11, 1), dt.date(2024, 11, 30), [self.activite.pk])
        conservation.appliquer()
        apres = calculs.calculer(dt.date(2024, 11, 1), dt.date(2024, 11, 30), [self.activite.pk])
        self.assertEqual((apres.presents, apres.absents, apres.remplissage), (avant.presents, avant.absents,
                                                                              avant.remplissage))
        self.assertEqual(apres.seances_sans_noms, 1)
        self.assertEqual((avant.personnes, apres.personnes), (1, 1))  # Anne, présente à la séance gardée
        client = Client()
        connecter(client, creer_agent("administrateur"))
        page = client.get("/statistiques/?debut=2024-11-01&fin=2024-11-30")
        self.assertContains(page, "sans les 1 séance de plus de 24 mois (noms effacés)")

    def test_rg27_plus_de_pointage_sur_une_seance_sans_noms(self):
        conservation.appliquer()
        self.ancienne.refresh_from_db()
        self.assertFalse(pointage.ouvert(self.ancienne))
        agent = creer_agent("administrateur")
        client = Client()
        connecter(client, agent)
        page = client.get(f"/accueil/pointage/{self.ancienne.uuid}/?corriger=1")
        self.assertContains(page, "Pointage effacé")
        self.assertContains(page, "1 présent(s), 1 absent(s)")
        page = client.get(f"/activites/seance/{self.ancienne.uuid}/")
        self.assertContains(page, "Durée de conservation passée")
        self.assertNotContains(page, "Le pointage de cette séance est ouvert")
        self.assertNotContains(page, "Onglets de la séance")
        self.assertNotContains(page, "Notez les absences au pointage")
        self.assertContains(page, "<b>2 / ")
        self.assertRedirects(client.get(f"/accueil/pointage/{self.ancienne.uuid}/ajouter/"),
                             f"/accueil/pointage/{self.ancienne.uuid}/")
        envoi = {"id_client": "appareil-0002", "seance": str(self.ancienne.uuid), "presences": {},
                 "valide_le": self.maintenant.isoformat()}
        with self.assertRaises(hors_connexion.EnvoiInvalide):
            hors_connexion.recevoir(agent, client.get("/accueil/").wsgi_request.droits, envoi)


class FichesEtAdhesions(TestAvecHeure):
    def test_rg27_fiche_sans_rien_depuis_la_limite_supprimee(self):
        partie = creer_participant(nom="Partie", annee=2023)
        vieillir(partie)
        inscrire_direct(partie, creer_seance(date=dt.date(2024, 3, 1)))
        Evenement.objects.create(categorie="participants", action="fiche_modifiee", resume="Fiche modifiée",
                                 participant=partie, details={"champs": ["telephone"]})
        EmailEnFile.objects.create(destinataire="partie@exemple.fr", sujet="Bonjour", corps="Bonjour",
                                   participant=partie, prochaine_tentative=self.maintenant)
        adherente = creer_participant(nom="Adhérente", annee=2025)
        vieillir(adherente)
        a_venir = creer_participant(nom="Inscrite", annee=None)
        vieillir(a_venir)
        inscrire_direct(a_venir, creer_seance(date=dt.date(2026, 11, 20)))
        serie = creer_participant(nom="Série", annee=None)
        vieillir(serie)
        SerieInscriptions.objects.create(participant=serie, activite=creer_activite(), date_fin=dt.date(2026, 12, 31))
        nouvelle = creer_participant(nom="Nouvelle", annee=None)

        self.assertEqual(conservation.bilan()["fiches"], 1)
        rapport = conservation.appliquer()
        self.assertEqual(rapport["fiches"], 1)
        restantes = set(Participant.objects.values_list("nom", flat=True))
        self.assertEqual(restantes, {"Adhérente", "Inscrite", "Série", "Nouvelle"})
        ligne = Evenement.objects.get(action="fiche_modifiee")
        self.assertEqual((ligne.participant, ligne.details), (None, {}))
        self.assertFalse(EmailEnFile.objects.filter(destinataire="partie@exemple.fr").exists())
        self.assertTrue(Participant.objects.filter(pk=nouvelle.pk).exists())

    def test_rg27_adhesions_e_mails_et_journal_anciens(self):
        personne = creer_participant(annee=2023)
        Adhesion.objects.create(participant=personne, annee=2024)
        Adhesion.objects.create(participant=personne, annee=2026)
        ancien = timeutils.aware(dt.datetime(2024, 11, 9, 12, 0))
        email = EmailEnFile.objects.create(destinataire="x@exemple.fr", sujet="s", corps="c",
                                           prochaine_tentative=ancien)
        EmailEnFile.objects.filter(pk=email.pk).update(cree_le=ancien)
        a_contacter = AContacter.objects.create(participant=personne, raison=AContacter.Raison.SEANCE_ANNULEE)
        AContacter.objects.filter(pk=a_contacter.pk).update(cree_le=ancien)
        ligne = Evenement.objects.create(categorie="participants", action="x", resume="x", participant=personne,
                                         details={"a": 1})
        Evenement.objects.filter(pk=ligne.pk).update(le=ancien)
        tres_vieux = Evenement.objects.create(categorie="systeme", action="y", resume="y")
        Evenement.objects.filter(pk=tres_vieux.pk).update(le=self.maintenant - dt.timedelta(days=4000))
        Parametres.objects.filter(pk=1).update(conservation_journal_mois=60)

        rapport = conservation.appliquer()
        self.assertEqual(sorted(personne.adhesions.values_list("annee", flat=True)), [2024, 2026])
        self.assertEqual((rapport["adhesions"], rapport["emails"], rapport["a_contacter"]), (1, 1, 1))
        ligne.refresh_from_db()
        self.assertEqual((ligne.participant, ligne.details), (None, {}))
        self.assertFalse(Evenement.objects.filter(pk=tres_vieux.pk).exists())
        self.assertEqual(rapport["journal_supprime"], 1)

    def test_rg27_rien_a_faire_rien_dans_le_journal(self):
        creer_participant()
        rapport = conservation.appliquer()
        self.assertFalse(Evenement.objects.filter(action="conservation").exists())
        self.assertEqual(rapport["seances"] + rapport["fiches"], 0)

    def test_mois_avant(self):
        self.assertEqual(conservation.mois_avant(dt.date(2026, 11, 10), 24), dt.date(2024, 11, 10))
        self.assertEqual(conservation.mois_avant(dt.date(2026, 3, 31), 1), dt.date(2026, 2, 28))
        self.assertEqual(conservation.mois_avant(dt.date(2028, 2, 29), 12), dt.date(2027, 2, 28))
        self.assertEqual(conservation.mois_avant(dt.date(2026, 1, 15), 1), dt.date(2025, 12, 15))


class ReglageDansLesParametres(TestAvecHeure):
    def test_avertissement_quand_la_duree_baisse(self):
        seance = creer_seance(date=dt.date(2025, 6, 1))
        inscrire_direct(creer_participant(), seance)
        client = Client()
        connecter(client, creer_agent("administrateur"))
        page = client.get("/administration/parametres/")
        self.assertContains(page, "rien ne sera effacé cette nuit")
        donnees = {
            "nom_service": "Service Seniors", "delai_retrait_heures": "24", "seuil_absences": "3",
            "periode_absences": "annee_civile", "inactivite_minutes": "60", "marge_hors_reseau_heures": "2", "attente_valable_apres_seuil": "on",
            "renouvellement_jour": "15", "renouvellement_mois": "12", "rappel_renouvellement_jour": "20",
            "rappel_renouvellement_mois": "12", "rappel_renouvellement_destinataires": "comptes", "conservation_participants_mois": "12",
            "mention_information": Parametres.charger().mention_information,
        }
        page = client.post("/administration/parametres/", donnees, follow=True)
        self.assertContains(page, "Nouvelle durée de conservation : cette nuit, 1 séance(s) perdront les noms")
        self.assertContains(page, "1 séance sans les noms des personnes")
        self.assertEqual(Parametres.charger().conservation_participants_mois, 12)


class VosDonneesPersonnelles(TestAvecHeure):
    def test_page_publique_avec_le_texte_du_delegue(self):
        page = Client().get("/vos-donnees/")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, '<h2 class="h2 mt20">Qui est responsable de vos données ?</h2>', html=False)
        self.assertContains(page, "conservées 24 mois après la date")
        self.assertContains(page, '<a href="mailto:dpo@mairie-montlucon.fr">dpo@mairie-montlucon.fr</a>')
        self.assertContains(page, '(<a href="https://www.cnil.fr" rel="noopener">www.cnil.fr</a>). Aucune')
        self.assertContains(page, "data-imprimer")
        self.assertNotContains(page, "conservatoire")
        self.assertNotContains(page, "app-header")

    def test_texte_modifiable(self):
        Parametres.objects.filter(pk=1).update(mention_information="Qui ?\nLe service.\n\n<b>gras</b>")
        page = Client().get("/vos-donnees/")
        self.assertContains(page, '<h2 class="h2 mt20">Qui ?</h2>')
        self.assertContains(page, '<p class="mt8">Le service.</p>')
        self.assertContains(page, "&lt;b&gt;gras&lt;/b&gt;")

    def test_lien_en_bas_des_e_mails_et_de_la_page_d_annulation(self):
        ModeleEmail.objects.filter(code=ModeleEmail.Code.SEANCE_ANNULEE).update(copie_service=True, actif=True)
        Parametres.objects.filter(pk=1).update(adresse_service="service@exemple.fr")
        personne = creer_participant(email="anne@exemple.fr")
        email = emails.mettre_en_file(personne, creer_seance(), ModeleEmail.Code.SEANCE_ANNULEE)
        pied = f"\n\n—\nVos données personnelles : {settings.SENIORS_SITE_URL}/vos-donnees/"
        self.assertTrue(email.corps.endswith(pied))
        page = Client().get("/annuler/jeton-qui-n-existe-pas/")
        self.assertContains(page, 'href="/vos-donnees/"', status_code=page.status_code)
