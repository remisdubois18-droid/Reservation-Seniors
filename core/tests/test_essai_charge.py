"""Essai de charge (loadtest/charge.py, constat MET-11) : garde-fous, et passage complet à très petite échelle pour
qu'il ne se périme pas (même code, sur la base de test PostgreSQL, avec de vrais fils d'exécution)."""

import importlib.util
import io
from pathlib import Path
from types import SimpleNamespace

from django.test import SimpleTestCase, TransactionTestCase

CHEMIN = Path(__file__).resolve().parents[2] / "loadtest" / "charge.py"
_spec = importlib.util.spec_from_file_location("essai_charge", CHEMIN)
charge = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(charge)


def reglages(env="dev", hote="localhost", nom="seniors_charge"):
    return SimpleNamespace(SENIORS_ENV=env, DATABASES={"default": {"HOST": hote, "NAME": nom}})


class GardeFous(SimpleTestCase):
    def test_base_locale_dediee_en_developpement_acceptee(self):
        charge.verifier_environnement(reglages())
        charge.verifier_environnement(reglages(hote="127.0.0.1"))
        charge.verifier_environnement(reglages(env="test", nom="test_seniors"))  # base de la suite de tests

    def test_refus(self):
        for nom, valeurs in {
            "production": reglages(env="production"),
            "recette": reglages(env="recette"),
            "base distante": reglages(hote="base.montlucon.fr"),
            "base de développement habituelle": reglages(nom="seniors"),
            "socket du serveur (production)": reglages(hote=""),
            "SENIORS_ENV=test sur la base habituelle": reglages(env="test", nom="seniors"),
            "SENIORS_ENV=test sur une base distante": reglages(env="test", hote="base.montlucon.fr", nom="seniors"),
            "SENIORS_ENV=test sur une base _charge": reglages(env="test"),
        }.items():
            with self.subTest(nom), self.assertRaises(charge.Refus):
                charge.verifier_environnement(valeurs)


class PassageComplet(TransactionTestCase):
    serialized_rollback = True

    def test_met11_essai_complet_a_petite_echelle(self):
        sortie = io.StringIO()
        charge.executer(echelle=0.005, repetitions=1, nb_fils=8, sortie=sortie)
        texte = sortie.getvalue()
        for page in charge.AUDIT_MS:
            self.assertIn(page, texte)
        self.assertIn("8 inscriptions en même temps sur 5 places", texte)
        self.assertIn("5 inscrites, 3 en liste d'attente", texte)
        self.assertIn("1 envoi enregistré, 1 feuille de pointage", texte)
        self.assertIn("Règles tenues sous concurrence.", texte)
