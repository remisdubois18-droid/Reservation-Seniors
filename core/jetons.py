"""Jetons des liens personnels envoyés par e-mail (annulation des participants, pointage des intervenants
extérieurs) : la base ne garde que leur empreinte (audit du 21 décembre 2026, PUB-05).

Même principe que Rendevo :
- jeton = HMAC-SHA256(clé dérivée de SENIORS_TOTP_KEY, sel aléatoire propre au lien), 256 bits en base64url
  (43 caractères) ; la clé est hors de la base (fichier /etc/seniors/seniors.env) ;
- la base garde le sel et l'empreinte SHA-256 du jeton, jamais le jeton : une copie de la base seule ne donne aucun
  lien (il faut aussi la clé du serveur pour les refabriquer) ;
- le jeton est recalculé au moment de l'envoi de chaque e-mail : la file d'envoi ne garde que le repère
  « [lien personnel, masqué] » (core/services/emails.py) ;
- un lien reçu est cherché par l'empreinte du jeton présenté.

Si la clé du serveur change, un sel ne redonne plus le même jeton : jeton_verifie le détecte (empreinte différente)
et un nouveau lien est créé au lieu d'envoyer un lien qui ne fonctionnerait pas.
"""

import base64
import hashlib
import hmac
import re
import secrets

from core import chiffrement

PARTICIPANT = "participant"
POINTAGE = "pointage"
FORMAT_JETON = re.compile(r"[A-Za-z0-9_-]{40,64}")


def empreinte(jeton):
    return hashlib.sha256(jeton.encode("utf-8")).hexdigest()


def nouveau_sel():
    return secrets.token_hex(16)


def jeton(sel, usage):
    """Jeton du lien : propre au sel et à l'usage (un jeton de pointage n'est jamais un jeton de participant)."""
    cle = chiffrement.sous_cle(f"lien-personnel:{usage}")
    return base64.urlsafe_b64encode(hmac.new(cle, sel.encode("ascii"), hashlib.sha256).digest()).rstrip(b"=").decode()


def nouveau(usage):
    """(sel, empreinte) d'un nouveau lien."""
    sel = nouveau_sel()
    return sel, empreinte(jeton(sel, usage))


def jeton_verifie(sel, empreinte_gardee, usage):
    """Jeton refabriqué depuis le sel, s'il correspond bien à l'empreinte gardée ; sinon None."""
    if not sel or not empreinte_gardee:
        return None
    valeur = jeton(sel, usage)
    return valeur if hmac.compare_digest(empreinte(valeur), empreinte_gardee) else None


def bien_forme(valeur):
    return bool(valeur) and bool(FORMAT_JETON.fullmatch(valeur))
