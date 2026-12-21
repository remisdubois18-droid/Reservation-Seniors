"""Organisation du code (audit du 21 décembre 2026, constat COD-06) : core ne dépend d'aucune application web.

Les règles de gestion et les e-mails aux agents sont dans core (services, modèles) ; accounts, accueil, activites,
administration, participants et statistiques s'en servent. L'inverse recréerait le cycle core → accounts → core.
Seules exceptions : les tests, et la commande seed_demo (point d'entrée, comme une page).
"""

import ast
from pathlib import Path

from django.test import SimpleTestCase

RACINE = Path(__file__).resolve().parents[2]
APPLICATIONS_WEB = {"accounts", "accueil", "activites", "administration", "participants", "statistiques"}
EXCEPTIONS = {Path("core/management/commands/seed_demo.py")}


def modules_importes(fichier):
    arbre = ast.parse(fichier.read_text(encoding="utf-8"))
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Import):
            yield from (alias.name for alias in noeud.names)
        elif isinstance(noeud, ast.ImportFrom) and noeud.level == 0 and noeud.module:
            yield noeud.module


class CoreSansApplicationWeb(SimpleTestCase):
    def test_cod06_core_n_importe_aucune_application_web(self):
        fautifs = []
        for fichier in sorted((RACINE / "core").rglob("*.py")):
            relatif = fichier.relative_to(RACINE)
            if "tests" in relatif.parts or "migrations" in relatif.parts or relatif in EXCEPTIONS:
                continue
            for module in modules_importes(fichier):
                if module.split(".")[0] in APPLICATIONS_WEB:
                    fautifs.append(f"{relatif} : {module}")
        self.assertEqual(fautifs, [])

    def test_cod06_liens_deja_envoyes_toujours_valables(self):
        # Les modules des jetons ont changé de place : leurs sels, eux, ne doivent jamais changer.
        from core.jetons_mot_de_passe import jeton_invitation, jeton_oubli
        from core.services.activation import jeton_activation

        self.assertEqual(jeton_invitation.key_salt, "django.contrib.auth.tokens.PasswordResetTokenGenerator")
        self.assertEqual(jeton_oubli.key_salt, "seniors.accounts.jetons.JetonOubli")
        self.assertEqual(jeton_activation.key_salt, "seniors.accounts.activation.JetonActivation")

    def test_cod06_modules_de_reprise_dans_accounts(self):
        from accounts import activation, jetons, mails
        from core import jetons_mot_de_passe as jetons_core
        from core.services import activation as activation_core
        from core.services import emails_agents

        self.assertIs(mails.envoyer_lien_mot_de_passe, emails_agents.envoyer_lien_mot_de_passe)
        self.assertIs(mails.traiter_demandes, emails_agents.traiter_demandes)
        self.assertIs(jetons.jeton_valable, jetons_core.jeton_valable)
        self.assertIs(activation.lien, activation_core.lien)
