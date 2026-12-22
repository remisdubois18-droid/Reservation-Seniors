"""Restauration d'une copie de sécurité (audit du 21 décembre 2026, constat EXP-04, et contrôles de Rendevo du
chantier des sauvegardes) : scripts/restore.sh.

- la base en service n'est remplacée que si tout a réussi : copie de précaution faite (sauf option explicite),
  empreinte SHA-256 conforme, restauration complète dans une base temporaire ; l'ancienne base est gardée ;
- restauration avec le compte de l'application, en une seule transaction, arrêt à la première erreur ;
- bases créées fermées aux autres rôles ; clé du serveur vérifiée sur les secrets restaurés ;
- un échec des étapes qui suivent (migrations, effacements) remet l'ancienne base en service.

Les essais remplacent PostgreSQL, systemd et l'application par des fonctions qui notent leurs appels.
"""

import hashlib
import shutil
import subprocess
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase

from core.models import Agent
from core.tests.test_relais import BASH, RACINE, bash

RESTORE = (RACINE / "scripts" / "restore.sh").read_text(encoding="utf-8")

FAUX_COMMUN = """
. "{racine}/scripts/lib/commun.sh"
JOURNAL="{dossier}/journal.txt"
SENIORS_COURANTE="{dossier}/version"
exiger_root() {{ :; }}
sleep() {{ :; }}
controle_sante() {{ return 0; }}
pg_restore() {{ return 0; }}
systemctl() {{
    echo "systemctl $*" >> "$JOURNAL"
    if [[ "$1" == is-active ]]; then [[ " ${{FAUX_ACTIFS:-seniors-sauvegarde.timer}} " == *" ${{@: -1}} "* ]]; fi
}}
pg_admin() {{
    echo "pg_admin $*" >> "$JOURNAL"
    if [[ -n "${{FAUX_PG_ECHEC:-}}" && "$*" == *"$FAUX_PG_ECHEC"* ]]; then return 1; fi
    if [[ "$*" == *"SELECT 1 FROM pg_database"* ]]; then echo 1; fi
    return 0
}}
runuser() {{ echo "runuser $*" >> "$JOURNAL"; cat > /dev/null; return "${{FAUX_RESTAURATION:-0}}"; }}
completer_liste_effacements() {{ echo "completer_liste_effacements" >> "$JOURNAL"; }}
gerer() {{
    echo "gerer $*" >> "$JOURNAL"
    # Terminal fermé pendant cette étape : plus aucun message ne peut s'écrire.
    if [[ -n "${{FAUX_FERMER:-}}" && "$*" == "$FAUX_FERMER"* ]]; then exec 2>&-; return 1; fi
    if [[ -n "${{FAUX_GERER_ECHEC:-}}" && "$*" == "$FAUX_GERER_ECHEC"* ]]; then return 1; fi
    return 0
}}
"""


class _Restauration(SimpleTestCase):
    """restore.sh lancé dans un dossier de travail, avec les fausses fonctions ci-dessus."""

    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dossier, ignore_errors=True)
        scripts = self.dossier / "scripts"
        (scripts / "lib").mkdir(parents=True)
        shutil.copy(RACINE / "scripts" / "restore.sh", scripts / "restore.sh")
        (scripts / "lib" / "commun.sh").write_text(
            FAUX_COMMUN.format(racine=RACINE, dossier=self.dossier), encoding="utf-8"
        )
        # Copie de précaution : réussit, sauf FAUX_COPIE=1.
        (scripts / "backup.sh").write_text(
            f'#!/usr/bin/env bash\necho "backup.sh $*" >> "{self.dossier}/journal.txt"\nexit "${{FAUX_COPIE:-0}}"\n',
            encoding="utf-8",
        )
        (scripts / "backup.sh").chmod(0o755)
        commandes = self.dossier / "version" / "core" / "management" / "commands"
        commandes.mkdir(parents=True)
        (commandes / "verifier_cle.py").touch()
        self.copie = self.dossier / "seniors-20261220-013000.dump"
        self.copie.write_bytes(b"PGDMP copie de la base")
        empreinte = hashlib.sha256(self.copie.read_bytes()).hexdigest()
        Path(f"{self.copie}.sha256").write_text(f"{empreinte}  {self.copie.name}\n", encoding="utf-8")

    def restaurer(self, *options, **variables):
        env = {"PATH": "/usr/bin:/bin", "OUI": "1", **variables}
        resultat = subprocess.run(  # noqa: S603
            [BASH, str(self.dossier / "scripts" / "restore.sh"), *options],
            capture_output=True, text=True, timeout=60, check=False, env=env,
        )
        journal = self.dossier / "journal.txt"
        lignes = journal.read_text(encoding="utf-8").splitlines() if journal.exists() else []
        return resultat, lignes

    @staticmethod
    def premiere(lignes, morceau):
        return next(i for i, ligne in enumerate(lignes) if morceau in ligne)


class RestaurationEssai(_Restauration):
    def test_exp04_copie_de_precaution_impossible_rien_n_est_change(self):
        resultat, lignes = self.restaurer(str(self.copie), FAUX_COPIE="1")
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("rien n'a été changé", resultat.stderr)
        self.assertFalse([ligne for ligne in lignes if "CREATE DATABASE" in ligne or "RENAME" in ligne
                          or "DROP" in ligne or ligne.startswith("runuser")], lignes)
        # Application relancée sur sa base.
        self.assertTrue([ligne for ligne in lignes if ligne.startswith("systemctl start seniors.service")])

    def test_exp04_option_explicite_pour_continuer_sans_copie(self):
        resultat, lignes = self.restaurer(str(self.copie), "--sans-copie-prealable", FAUX_COPIE="1")
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertIn("--sans-copie-prealable", resultat.stderr)
        self.assertTrue([ligne for ligne in lignes if "RENAME" in ligne])

    def test_exp04_restauration_dans_une_base_temporaire_puis_echange(self):
        resultat, lignes = self.restaurer(str(self.copie))
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        creation = self.premiere(lignes, "CREATE DATABASE \"seniors_restauration_")
        fermeture = self.premiere(lignes, "REVOKE CONNECT ON DATABASE \"seniors_restauration_")
        restauration = self.premiere(lignes, "runuser ")
        echange = self.premiere(lignes, "RENAME TO")
        self.assertLess(self.premiere(lignes, "backup.sh --prefixe avant-restauration"), creation)
        self.assertLess(self.premiere(lignes, "completer_liste_effacements"), creation)
        self.assertLess(creation, fermeture)
        self.assertLess(fermeture, restauration)
        self.assertLess(restauration, echange)
        # Compte de l'application, une seule transaction, arrêt à la première erreur, dans la base temporaire.
        self.assertRegex(
            lignes[restauration],
            r"^runuser -u seniors -- pg_restore --no-owner --no-acl --single-transaction --exit-on-error "
            r"--dbname=seniors_restauration_\d{14}$",
        )
        # Échange en une seule transaction (psql -1) : l'ancienne base est gardée, pas supprimée.
        self.assertIn("pg_admin -1 -c ALTER DATABASE \"seniors\" RENAME TO \"seniors_avant_restauration_",
                      lignes[echange])
        self.assertRegex(lignes[echange], r"-c ALTER DATABASE \"seniors_restauration_\d{14}\" RENAME TO \"seniors\"")
        self.assertFalse([ligne for ligne in lignes if "DROP DATABASE" in ligne and "avant_restauration" in ligne])
        # Puis migrations, effacements, contrôle de la clé, redémarrage.
        suite = [self.premiere(lignes, texte) for texte in (
            "gerer migrate", "gerer reappliquer_effacements", "gerer verifier_cle", "systemctl start")]
        self.assertEqual(suite, sorted(suite))
        self.assertLess(echange, suite[0])
        self.assertIn("--nettoyer", resultat.stderr)

    def test_exp04_echec_de_la_restauration_base_en_service_intacte(self):
        resultat, lignes = self.restaurer(str(self.copie), FAUX_RESTAURATION="1")
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("n'a pas été touchée", resultat.stderr)
        self.assertFalse([ligne for ligne in lignes if "RENAME" in ligne])
        self.assertTrue([ligne for ligne in lignes if "DROP DATABASE IF EXISTS \"seniors_restauration_" in ligne])
        self.assertFalse([ligne for ligne in lignes if ligne.startswith("gerer")])
        self.assertTrue([ligne for ligne in lignes if ligne.startswith("systemctl start seniors.service")])

    def test_exp04_echec_de_l_echange_base_en_service_intacte(self):
        resultat, lignes = self.restaurer(str(self.copie), FAUX_PG_ECHEC="RENAME")
        self.assertNotEqual(resultat.returncode, 0)
        self.assertFalse([ligne for ligne in lignes if ligne.startswith("gerer")])
        self.assertTrue([ligne for ligne in lignes if "DROP DATABASE IF EXISTS \"seniors_restauration_" in ligne])

    def test_exp04_echec_des_effacements_remet_l_ancienne_base(self):
        resultat, lignes = self.restaurer(str(self.copie), FAUX_GERER_ECHEC="reappliquer_effacements")
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("ancienne base est de nouveau en service", resultat.stderr)
        echanges = [ligne for ligne in lignes if "RENAME" in ligne]
        self.assertEqual(len(echanges), 2, lignes)
        self.assertRegex(echanges[1], r"ALTER DATABASE \"seniors\" RENAME TO \"seniors_restauration_\d{14}\"")
        self.assertRegex(echanges[1], r"ALTER DATABASE \"seniors_avant_restauration_\d{14}\" RENAME TO \"seniors\"")
        # Base restaurée supprimée (elle contient des personnes à anonymiser de nouveau), jamais l'ancienne.
        self.assertTrue([ligne for ligne in lignes if "DROP DATABASE IF EXISTS \"seniors_restauration_" in ligne])
        self.assertFalse([ligne for ligne in lignes if "DROP" in ligne and "avant_restauration" in ligne])
        self.assertFalse([ligne for ligne in lignes if "gerer verifier_cle" in ligne])

    def test_exp04_echec_des_migrations_remet_l_ancienne_base(self):
        resultat, lignes = self.restaurer(str(self.copie), FAUX_GERER_ECHEC="migrate")
        self.assertNotEqual(resultat.returncode, 0)
        self.assertEqual(len([ligne for ligne in lignes if "RENAME" in ligne]), 2, lignes)
        self.assertFalse([ligne for ligne in lignes if "reappliquer_effacements" in ligne])

    def test_rendevo_empreinte_differente_refusee_avant_tout_changement(self):
        Path(f"{self.copie}.sha256").write_text("0" * 64 + f"  {self.copie.name}\n", encoding="utf-8")
        resultat, lignes = self.restaurer(str(self.copie))
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("Empreinte SHA-256 différente", resultat.stderr)
        self.assertEqual(lignes, [])

    def test_rendevo_copie_sans_empreinte_refusee_sauf_option(self):
        Path(f"{self.copie}.sha256").unlink()
        resultat, lignes = self.restaurer(str(self.copie))
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("--sans-empreinte", resultat.stderr)
        self.assertEqual(lignes, [])
        resultat, lignes = self.restaurer(str(self.copie), "--sans-empreinte")
        self.assertEqual(resultat.returncode, 0, resultat.stderr)

    def test_rendevo_cle_illisible_signalee_sans_bloquer(self):
        resultat, lignes = self.restaurer(str(self.copie), FAUX_GERER_ECHEC="verifier_cle")
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertIn("Clé du serveur différente", resultat.stderr)
        self.assertEqual(len([ligne for ligne in lignes if "RENAME" in ligne]), 1)

    def test_sans_redemarrage_pour_le_retour_arriere(self):
        resultat, lignes = self.restaurer(str(self.copie), "--sans-redemarrage")
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertTrue([ligne for ligne in lignes if "RENAME" in ligne])
        self.assertFalse([ligne for ligne in lignes if ligne.startswith("gerer") or "start seniors.service" in ligne])
        # Les copies de la base suspendues pendant la restauration repartent.
        self.assertIn("systemctl start seniors-sauvegarde.timer", lignes)

    def test_options_et_arguments_verifies(self):
        resultat, _ = self.restaurer("--inconnue")
        self.assertIn("Option inconnue", resultat.stderr)
        resultat, _ = self.restaurer(str(self.copie), str(self.copie))
        self.assertIn("Une seule copie", resultat.stderr)
        resultat, lignes = self.restaurer()
        self.assertNotEqual(resultat.returncode, 0)
        self.assertEqual(lignes, [])

    def test_nettoyer_ne_propose_jamais_la_base_en_service(self):
        commun = self.dossier / "scripts" / "lib" / "commun.sh"
        commun.write_text(commun.read_text(encoding="utf-8") + (
            'bases_mises_de_cote() { printf "%s\\n" "seniors|base en service|1 MB" '
            '"seniors_avant_restauration_20261201120000|Activités Seniors : ancienne base|2 MB" '
            '"autre_base|ailleurs|3 MB"; }\n'), encoding="utf-8")
        resultat, lignes = self.restaurer("--nettoyer")
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        suppressions = [ligne for ligne in lignes if "DROP DATABASE" in ligne]
        self.assertEqual(suppressions, ['pg_admin -c DROP DATABASE "seniors_avant_restauration_20261201120000"'])


class FonctionsDeRestauration(SimpleTestCase):
    def test_noms_de_base(self):
        for nom in ("seniors", "seniors_avant_restauration_20261221120000", "seniors_restauration_20261221120000"):
            bash('nom_de_base_valide "$1"', nom)
        for nom in ('seniors"; DROP DATABASE x; --', "Seniors", "", "a" * 64, "base-tiret"):
            with self.assertRaises(AssertionError):
                bash('nom_de_base_valide "$1"', nom)
        bash('nom_de_base_mise_de_cote "$1"', "seniors_avant_restauration_20261221120000")
        for nom in ("seniors", "seniors_avant_restauration_2026", "autre_avant_restauration_20261221120000"):
            with self.assertRaises(AssertionError):
                bash('nom_de_base_mise_de_cote "$1"', nom)

    def test_empreinte_de_la_copie(self):
        with tempfile.TemporaryDirectory() as tmp:
            copie = Path(tmp, "seniors-20261220-013000.dump")
            copie.write_bytes(b"contenu")
            Path(f"{copie}.sha256").write_text(hashlib.sha256(b"contenu").hexdigest() + "  autre-nom.dump\n")
            bash('empreinte_copie_conforme "$1"', str(copie))
            copie.write_bytes(b"contenu abime")
            with self.assertRaises(AssertionError):
                bash('empreinte_copie_conforme "$1"', str(copie))
            Path(f"{copie}.sha256").write_text("pas une empreinte\n")
            with self.assertRaises(AssertionError):
                bash('empreinte_copie_conforme "$1"', str(copie))

    def test_base_creee_fermee_aux_autres_roles(self):
        sortie = bash('pg_admin() { echo "$*" >&3; }; creer_base_fermee "$1" "note d\'essai" 3>&1',
                      "seniors_restauration_20261221120000")
        self.assertIn("OWNER \"seniors\" ENCODING 'UTF8' TEMPLATE template0", sortie)
        self.assertIn('REVOKE CONNECT ON DATABASE "seniors_restauration_20261221120000" FROM PUBLIC', sortie)
        self.assertIn("IS 'Activités Seniors : note d''essai'", sortie)
        with self.assertRaises(AssertionError):
            bash('pg_admin() { echo "$*"; }; creer_base_fermee "$1" note', 'x"; DROP DATABASE seniors; --')

    def test_installation_et_mise_a_jour_ferment_la_base(self):
        installation = (RACINE / "deploy" / "install.sh").read_text(encoding="utf-8")
        self.assertIn('fermer_base_aux_autres_roles "$SENIORS_BASE"', installation)
        self.assertIn('fermer_base_aux_autres_roles "$SENIORS_BASE"',
                      (RACINE / "deploy" / "upgrade.sh").read_text(encoding="utf-8"))

    def test_script_prudent(self):
        self.assertIn("set -Eeuo pipefail\numask 077\n", RESTORE)
        self.assertNotIn("dropdb", RESTORE)
        self.assertNotIn("runuser -u postgres -- pg_restore", RESTORE)

    def test_retour_arriere_sur_echec_de_la_restauration(self):
        retour = (RACINE / "deploy" / "rollback.sh").read_text(encoding="utf-8")
        self.assertIn('if ! OUI=1 "$DEPLOY_DIR/../scripts/restore.sh" "$SAUVEGARDE" "${OPTIONS_RESTAURATION[@]}"',
                      retour)
        self.assertIn("gerer verifier_cle", retour)


class VerifierCle(TestCase):
    def test_cle_qui_lit_les_secrets(self):
        agent = Agent(email="a@exemple.fr", nom_complet="Agent")
        agent.totp_secret = "JBSWY3DPEHPK3PXP"
        agent.save()
        Agent.objects.create(email="b@exemple.fr", nom_complet="Sans double authentification")
        sortie = StringIO()
        call_command("verifier_cle", stdout=sortie)
        self.assertIn("1 secret(s) de double authentification lisible(s)", sortie.getvalue())

    def test_autre_cle_signalee(self):
        # Secret enregistré avec la clé d'un autre serveur (copie restaurée ailleurs).
        with self.settings(SENIORS_TOTP_KEY="une-autre-cle-du-serveur-0123456789abcdef"):
            agent = Agent(email="a@exemple.fr", nom_complet="Agent")
            agent.totp_secret = "JBSWY3DPEHPK3PXP"
            agent.save()
        with self.assertRaisesRegex(CommandError, "1 secret\\(s\\) de double authentification sur 1 illisible"):
            call_command("verifier_cle")


class RestaurationInterrompue(_Restauration):
    """Relecture séparée : la sortie remet l'état d'avant selon l'étape atteinte, même terminal fermé ou Ctrl-C."""

    def test_copies_de_la_base_suspendues_puis_relancees(self):
        resultat, lignes = self.restaurer(str(self.copie), FAUX_ACTIFS="seniors-sauvegarde.timer")
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        arret = lignes.index("systemctl stop seniors-sauvegarde.timer")
        self.assertLess(arret, self.premiere(lignes, "backup.sh"))
        self.assertGreater(lignes.index("systemctl start seniors-sauvegarde.timer"), self.premiere(lignes, "RENAME"))
        # Copie de la journée non active : ni arrêtée, ni lancée.
        self.assertNotIn("systemctl start seniors-sauvegarde-horaire.timer", lignes)

    def test_echec_de_la_copie_de_precaution_relance_aussi_les_copies(self):
        resultat, lignes = self.restaurer(str(self.copie), FAUX_COPIE="1")
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("systemctl start seniors-sauvegarde.timer", lignes)

    def test_terminal_ferme_pendant_la_suite_l_ancienne_base_revient(self):
        # Plus aucun message ne peut s'écrire : la sortie doit quand même remettre l'ancienne base.
        resultat, lignes = self.restaurer(str(self.copie), FAUX_FERMER="reappliquer_effacements")
        self.assertNotEqual(resultat.returncode, 0)
        echanges = [ligne for ligne in lignes if "RENAME" in ligne]
        self.assertEqual(len(echanges), 2, lignes)
        self.assertRegex(echanges[1], r"ALTER DATABASE \"seniors_avant_restauration_\d{14}\" RENAME TO \"seniors\"")
        self.assertTrue([ligne for ligne in lignes if ligne.startswith("systemctl start seniors.service")])

    def test_retour_impossible_service_desactive(self):
        resultat, lignes = self.restaurer(str(self.copie), FAUX_GERER_ECHEC="reappliquer_effacements",
                                          FAUX_PG_ECHEC="RENAME TO \"seniors_restauration_")
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("systemctl disable seniors.service", lignes)
        self.assertFalse([ligne for ligne in lignes if ligne.startswith("systemctl start seniors.service")])
        self.assertIn("ne redémarrera pas seule", resultat.stderr)

    def test_interruption_pendant_la_restauration_base_temporaire_supprimee(self):
        commun = self.dossier / "scripts" / "lib" / "commun.sh"
        # pg_restore « long » : le script reçoit SIGTERM pendant qu'il tourne.
        commun.write_text(commun.read_text(encoding="utf-8").replace(
            'runuser() { echo "runuser $*" >> "$JOURNAL"; cat > /dev/null; return "${FAUX_RESTAURATION:-0}"; }',
            'runuser() { echo "runuser $*" >> "$JOURNAL"; kill -TERM $$; sleep 5; }'), encoding="utf-8")
        resultat, lignes = self.restaurer(str(self.copie))
        self.assertNotEqual(resultat.returncode, 0)
        self.assertFalse([ligne for ligne in lignes if "RENAME" in ligne])
        self.assertTrue([ligne for ligne in lignes
                         if "DROP DATABASE IF EXISTS \"seniors_restauration_" in ligne and "WITH (FORCE)" in ligne])
        self.assertTrue([ligne for ligne in lignes if ligne.startswith("systemctl start seniors.service")])

    def test_copie_purgee_par_la_copie_de_precaution_reste_lisible(self):
        # backup.sh purge les copies anciennes du dossier : celle que l'on restaure est déjà ouverte.
        (self.dossier / "scripts" / "backup.sh").write_text(
            f'#!/usr/bin/env bash\nrm -f "{self.copie}"\nexit 0\n', encoding="utf-8")
        commun = self.dossier / "scripts" / "lib" / "commun.sh"
        commun.write_text(commun.read_text(encoding="utf-8").replace(
            'cat > /dev/null; return "${FAUX_RESTAURATION:-0}"',
            'grep -q "PGDMP copie" || return 1; return 0'), encoding="utf-8")
        resultat, lignes = self.restaurer(str(self.copie))
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertFalse(self.copie.exists())


class DesinstallationEtJournauxAnciens(SimpleTestCase):
    def test_desinstallation_supprime_les_bases_gardees(self):
        texte = (RACINE / "deploy" / "desinstaller.sh").read_text(encoding="utf-8")
        boucle = texte.split("bases_mises_de_cote 2>/dev/null")[0].rsplit("while IFS=", 1)[1]
        self.assertIn('nom_de_base_mise_de_cote "$nom" || continue', boucle)
        self.assertIn('dropdb --if-exists --force "$nom"', boucle)
