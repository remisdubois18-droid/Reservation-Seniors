import functools
import hashlib
import re
import unicodedata
from pathlib import Path

from django.conf import settings
from django.contrib.auth.password_validation import CommonPasswordValidator
from django.core.exceptions import ValidationError

from core import timeutils


class CharacterClassesValidator:
    """Au moins trois types de caractères parmi : minuscules, majuscules, chiffres, autres."""

    def validate(self, password, user=None):
        classes = [
            any(c.islower() for c in password),
            any(c.isupper() for c in password),
            any(c.isdigit() for c in password),
            any(not c.isalnum() for c in password),
        ]
        if sum(classes) < 3:
            raise ValidationError(
                "Le mot de passe doit mélanger au moins trois sortes de caractères : minuscules, majuscules, "
                "chiffres, signes.",
                code="password_classes",
            )

    def get_help_text(self):
        return "Au moins 12 caractères, avec au moins trois sortes : minuscules, majuscules, chiffres, signes."


# --- Mots de passe faciles à deviner (AUT-03) ---------------------------------------------------------------------

DOSSIER = Path(__file__).resolve().parent / "donnees"
# Mots du contexte : un mot de passe qui n'est fait que d'eux (plus l'année, des chiffres, des signes) se devine.
MOTS_DU_CONTEXTE = ("seniors", "senior", "montlucon", "mairie", "azerty", "qwerty", "motdepasse", "password",
                    "activites", "service")
LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "€": "e"})
RESTE_MINIMUM = 8  # caractères qui restent une fois les mots du contexte enlevés
SUITE_MAXIMUM = 5  # « abcdef », « 123456 » : 6 caractères qui se suivent, c'est trop


def _sans_accents(texte):
    return "".join(c for c in unicodedata.normalize("NFKD", texte) if not unicodedata.combining(c))


@functools.cache
def _liste_courants():
    mots = set()
    for ligne in (DOSSIER / "mots_de_passe_courants.txt").read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip()
        if ligne and not ligne.startswith("#"):
            mots.add(ligne)
    return frozenset(mots)


@functools.cache
def _liste_django():
    return frozenset(CommonPasswordValidator().passwords)


@functools.cache
def _empreintes_compromises(chemin):
    try:
        lignes = Path(chemin).read_text(encoding="ascii", errors="ignore").splitlines()
    except OSError:
        return frozenset()
    return frozenset(ligne.split(":", 1)[0].strip().upper() for ligne in lignes if ligne and ligne[0] != "#")


def chemin_empreintes():
    return getattr(settings, "SENIORS_EMPREINTES_COMPROMISES", "") or str(DOSSIER / "empreintes_compromises.txt")


def squelette(mot_de_passe):
    """Le mot de passe en minuscules, sans accents, sans les chiffres et signes du début et de la fin, avec les
    remplacements habituels défaits (0 → o, @ → a…), sans séparateurs : « P@ssw0rd-2026! » donne « password »."""
    base = _sans_accents(mot_de_passe.lower())
    coeur = re.sub(r"^[^a-z]+|[^a-z]+$", "", base)
    return re.sub(r"[^a-z]", "", coeur.translate(LEET))


def _suite(texte):
    """Plus longue suite de caractères qui se suivent (« abcd », « 4321 »)."""
    plus_longue = courante = 1
    sens = 0
    for a, b in zip(texte, texte[1:]):
        ecart = ord(b) - ord(a)
        if ecart in (1, -1) and (sens in (0, ecart)) and (a.isalnum() and b.isalnum()):
            courante, sens = courante + 1, ecart
        else:
            courante, sens = 1, 0
        plus_longue = max(plus_longue, courante)
    return plus_longue


def _repete(texte):
    """Vrai si le texte n'est qu'un même morceau répété (« abcabcabcabc »)."""
    n = len(texte)
    return any(n % taille == 0 and texte[:taille] * (n // taille) == texte for taille in range(1, n // 2 + 1))


class MotDePasseCourantValidator:
    """Refuse les mots de passe faciles à deviner : mots de passe courants (liste française et liste de Django),
    éventuellement déguisés (majuscules, chiffres ou signes ajoutés, 0 pour o…), mots du contexte (Seniors,
    Montluçon, mairie, l'année, azerty, motdepasse…), répétitions et suites, et mots de passe compromis connus
    (fichier d'empreintes livré avec l'application, sans aucun appel extérieur)."""

    def validate(self, password, user=None):
        base = _sans_accents(password.lower())
        squel = squelette(password)
        if squel and (squel in _liste_courants() or squel in _liste_django() or squel in MOTS_DU_CONTEXTE):
            raise ValidationError(
                "Ce mot de passe est trop courant, même avec des chiffres ou des signes en plus : choisissez "
                "plutôt une phrase de plusieurs mots.", code="password_courant")
        annee = timeutils.today().year
        annees = (str(annee - 1), str(annee), str(annee + 1))
        mots = (*MOTS_DU_CONTEXTE, *_mots_du_service(), *annees)

        def reste(texte):
            for mot in mots:
                texte = texte.replace(mot, "")
            return len(re.sub(r"[^a-z0-9]", "", texte))

        sans_annees = base
        for valeur in annees:
            sans_annees = sans_annees.replace(valeur, "")
        variantes = (base, base.translate(LEET), sans_annees.translate(LEET),
                     re.sub(r"[^a-z0-9]", "", sans_annees.translate(LEET)))
        if min(reste(v) for v in variantes) < RESTE_MINIMUM:
            raise ValidationError(
                "Ce mot de passe repose sur des mots faciles à deviner ici (Seniors, Montluçon, mairie, l’année, "
                "azerty…) : ajoutez des mots à vous.", code="password_contexte")
        if (re.search(r"(.)\1{3}", base) or _repete(base) or _repete(squel) or len(set(base)) < 6
                or _suite(base) > SUITE_MAXIMUM):
            raise ValidationError(
                "Ce mot de passe contient des répétitions ou des suites (« aaaa », « abcabc », « 123456 ») : "
                "il se devine trop vite.", code="password_repetitions")
        empreinte = hashlib.sha1(password.encode("utf-8")).hexdigest().upper()  # noqa: S324 — format des listes publiques
        if empreinte in _empreintes_compromises(chemin_empreintes()):
            raise ValidationError(
                "Ce mot de passe figure dans des listes de mots de passe volés : choisissez-en un autre.",
                code="password_compromis")

    def get_help_text(self):
        return "Pas de mot de passe courant, ni de mots faciles à deviner ici (Seniors, Montluçon, mairie, l’année…)."


def _mots_du_service():
    """Mots du nom du service réglé dans l'application (« Service Seniors »…), de 5 lettres ou plus."""
    from core.models import Parametres

    try:
        nom = Parametres.charger().nom_service
    except Exception:  # noqa: BLE001 — base pas encore prête (commande d'installation) : pas de mot en plus
        return ()
    return tuple(m for m in re.findall(r"[a-z]+", _sans_accents(nom.lower())) if len(m) >= 5)
