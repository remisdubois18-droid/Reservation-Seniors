"""Codes de secours de la double authentification (téléphone perdu ou oublié).

10 codes à usage unique de 10 caractères (alphabet sans ambiguïté), affichés une seule fois. Seule leur empreinte
HMAC (clé du serveur, hors base) est enregistrée. Consommation atomique : si deux requêtes présentent le même code,
une seule réussit.
"""

import re
import secrets

from django.db import transaction

from core import timeutils
from core.chiffrement import empreinte
from core.models import CodeSecours

NOMBRE = 10
LONGUEUR = 10
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_NETTOYER = re.compile(r"[\s\-]")


def formater(brut):
    return f"{brut[:5]}-{brut[5:]}"


def normaliser(texte):
    if not isinstance(texte, str):
        return None
    propre = _NETTOYER.sub("", texte).upper()
    if len(propre) != LONGUEUR or any(c not in ALPHABET for c in propre):
        return None
    return propre


def _empreinte(agent, canonique):
    return empreinte(f"{agent.pk}:{canonique}", "code_secours")


@transaction.atomic
def generer(agent):
    """Remplace tous les codes de l'agent ; renvoie les nouveaux codes (à montrer une seule fois)."""
    CodeSecours.objects.filter(agent=agent).delete()
    codes = ["".join(secrets.choice(ALPHABET) for _ in range(LONGUEUR)) for _ in range(NOMBRE)]
    CodeSecours.objects.bulk_create([CodeSecours(agent=agent, empreinte=_empreinte(agent, c)) for c in codes])
    return [formater(c) for c in codes]


def consommer(agent, texte):
    canonique = normaliser(texte)
    if canonique is None:
        return False
    return (
        CodeSecours.objects.filter(agent=agent, empreinte=_empreinte(agent, canonique), utilise_le__isnull=True)
        .update(utilise_le=timeutils.now())
        == 1
    )


def restants(agent):
    return CodeSecours.objects.filter(agent=agent, utilise_le__isnull=True).count()
