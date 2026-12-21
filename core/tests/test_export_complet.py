"""Export complet des données (EXP-11, réversibilité) : commande « seniors-manage exporter_tout ».

Une archive ZIP, un fichier CSV par table métier (UTF-8, « ; », en-têtes en français), sans aucun secret ; les
cellules qui ressembleraient à une formule de tableur sont neutralisées ; l'export est noté au journal.
"""

import csv
import io
import zipfile
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import TestCase

from core.models import Agent, Evenement, FeuillePointage, LignePointage, Participant
from core.services import export_complet
from core.tests.fabriques import creer_agent, creer_participant, creer_seance, inscrire_direct


def lire(archive_octets):
    with zipfile.ZipFile(io.BytesIO(archive_octets)) as archive:
        fichiers = {}
        for nom in archive.namelist():
            texte = archive.read(nom).decode("utf-8-sig")
            fichiers[nom] = list(csv.reader(io.StringIO(texte), delimiter=";")) if nom.endswith(".csv") else texte
        return fichiers


class ExportComplet(TestCase):
    def setUp(self):
        self.agent = creer_agent(email="agent.export@exemple.fr", nom="Agent Export")
        self.agent.set_password("MotDePasseTresSecret-123")
        self.agent.totp_secret = "JBSWY3DPEHPK3PXP"
        self.agent.save()
        self.personne = creer_participant(nom="Durand", prenom="Élise", email="elise@exemple.fr",
                                          telephone="+33 6 12 34 56 78", note="=HYPERLINK(\"http://x\";\"y\")")
        self.seance = creer_seance()
        self.inscription = inscrire_direct(self.personne, self.seance)
        feuille = FeuillePointage.objects.create(seance=self.seance, valide_le=self.seance.debut, valide_par=self.agent)
        LignePointage.objects.create(feuille=feuille, participant=self.personne, inscription=self.inscription,
                                     present=True)

    def _exporter(self):
        flux = io.BytesIO()
        call_command("exporter_tout", stdout=flux, stderr=io.StringIO())
        return lire(flux.getvalue())

    def test_un_fichier_csv_par_table_avec_les_donnees(self):
        fichiers = self._exporter()
        for nom in ("participants.csv", "adhesions.csv", "activites.csv", "seances.csv", "inscriptions.csv",
                    "feuilles_pointage.csv", "presences.csv", "comptes.csv", "parametres.csv", "journal.csv",
                    "LISEZMOI.txt"):
            self.assertIn(nom, fichiers)
        participants = fichiers["participants.csv"]
        self.assertEqual(participants[0][:3], ["N°", "Nom", "Prénom"])
        ligne = dict(zip(participants[0], participants[1], strict=True))
        self.assertEqual(ligne["Prénom"], "Élise")
        self.assertEqual(ligne["Fiche active"], "oui")
        self.assertEqual(ligne["Téléphone"], "+33 6 12 34 56 78")  # un téléphone n'est pas pris pour une formule
        inscriptions = fichiers["inscriptions.csv"]
        ligne = dict(zip(inscriptions[0], inscriptions[1], strict=True))
        self.assertEqual(ligne["Personne (n° dans participants.csv)"], str(self.personne.pk))
        self.assertEqual(ligne["Séance (n° dans seances.csv)"], str(self.seance.pk))
        self.assertEqual(ligne["Statut"], "Inscrit")
        presences = fichiers["presences.csv"]
        self.assertEqual(dict(zip(presences[0], presences[1], strict=True))["Présent"], "oui")

    def test_formule_de_tableur_neutralisee(self):
        participants = self._exporter()["participants.csv"]
        ligne = dict(zip(participants[0], participants[1], strict=True))
        self.assertEqual(ligne["Note interne"], "'=HYPERLINK(\"http://x\";\"y\")")

    def test_aucun_secret_ni_identifiant_technique(self):
        from core.services import emails

        jeton = emails.jeton_annulation(self.personne)  # lien personnel (la base n'en garde que l'empreinte)
        fichiers = self._exporter()
        tout = "\n".join(
            "\n".join(";".join(ligne) for ligne in contenu) if isinstance(contenu, list) else contenu
            for contenu in fichiers.values()
        )
        agent = Agent.objects.get(pk=self.agent.pk)
        personne = Participant.objects.get(pk=self.personne.pk)
        for secret in (agent.password, "JBSWY3DPEHPK3PXP", jeton, str(personne.uuid),
                       str(self.seance.uuid)):
            self.assertNotIn(secret, tout)
        self.assertNotIn("Ip", fichiers["journal.csv"][0])

    def test_en_tetes_en_francais(self):
        for fichier, modele, noms in export_complet.TABLES:
            for champ in export_complet._champs(modele, noms):
                with self.subTest(fichier=fichier, champ=champ.name):
                    self.assertTrue(export_complet.a_libelle_francais(champ), "en-tête tiré du nom technique")
                    self.assertNotIn("_", export_complet.entete(champ).split(" (n° dans ")[0])

    def test_export_note_au_journal(self):
        self._exporter()
        evenement = Evenement.objects.filter(action="export_complet").get()
        self.assertEqual(evenement.categorie, Evenement.Categorie.RGPD)
        self.assertEqual(evenement.agent_libelle, "Commande du serveur (root)")

    def test_refuse_d_ecrire_sur_l_ecran(self):
        ecran = mock.Mock()
        ecran.isatty.return_value = True
        with self.assertRaisesMessage(CommandError, "seniors-manage exporter_tout >"):
            call_command("exporter_tout", stdout=ecran)
        ecran.write.assert_not_called()
