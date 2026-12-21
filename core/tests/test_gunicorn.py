"""Serveur d'application gunicorn (CHA-05 : version maintenue) : la ligne de commande du service systemd et
gunicorn.conf.py sont acceptées par la version installée, et la prise de commande est coupée."""

import re
import shlex
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase
from gunicorn.config import Config

RACINE = Path(settings.BASE_DIR)


def options_du_service():
    texte = (RACINE / "deploy" / "systemd" / "seniors.service").read_text(encoding="utf-8")
    ligne = re.search(r"^ExecStart=(.*?)(?<!\\)$", texte.replace("\\\n", " "), re.M | re.S).group(1)
    morceaux = shlex.split(ligne)
    return morceaux[2:]  # sans le programme ni l'application (seniors.wsgi:application)


class LigneDeCommande(SimpleTestCase):
    def test_options_du_service_reconnues(self):
        config = Config()
        analyse = config.parser().parse_args(options_du_service())
        self.assertEqual(analyse.bind, ["127.0.0.1:8000"])
        self.assertEqual(analyse.workers, 3)
        self.assertEqual(analyse.worker_class, "sync")

    def test_fichier_de_reglages_et_prise_de_commande_coupee(self):
        config = Config()
        self.assertEqual(config.config, "./gunicorn.conf.py")  # lu par défaut dans le dossier de travail
        reglages = {}
        exec((RACINE / "gunicorn.conf.py").read_text(encoding="utf-8"), reglages)  # noqa: S102 — fichier du dépôt
        for nom, valeur in reglages.items():
            if nom.startswith("__"):
                continue
            with self.subTest(reglage=nom):
                self.assertIn(nom, config.settings, "réglage inconnu de cette version de gunicorn")
                config.set(nom, valeur)
        self.assertTrue(config.control_socket_disable)

    def test_dossier_de_travail_du_service(self):
        texte = (RACINE / "deploy" / "systemd" / "seniors.service").read_text(encoding="utf-8")
        self.assertIn("WorkingDirectory=/opt/seniors/current", texte)
        self.assertNotIn("--config", texte)
        self.assertNotIn(" -c ", texte)
