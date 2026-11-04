"""Codes à usage unique basés sur le temps (TOTP, RFC 6238), avec la seule bibliothèque standard.

Paramètres lus par toutes les applications d'authentification (FreeOTP, Aegis, Microsoft Authenticator…) :
SHA-1, 6 chiffres, un nouveau code toutes les 30 secondes. Même conception que Rendevo.
"""

import base64
import binascii
import hashlib
import hmac
import re
import secrets
import struct
import time
from urllib.parse import quote, urlencode

STEP_SECONDS = 30
DIGITS = 6
WINDOW = 1  # tolérance d'horloge : ±30 s
SECRET_BYTES = 20

_FORMAT = re.compile(r"[0-9]{%d}" % DIGITS)


def generate_secret():
    return base64.b32encode(secrets.token_bytes(SECRET_BYTES)).decode("ascii")


def decode_secret(secret):
    cleaned = re.sub(r"[\s-]", "", secret or "").upper()
    cleaned += "=" * (-len(cleaned) % 8)
    try:
        return base64.b32decode(cleaned)
    except (binascii.Error, ValueError) as error:
        raise ValueError("Secret TOTP invalide") from error


def format_secret(secret):
    return " ".join(secret[i : i + 4] for i in range(0, len(secret), 4))


def hotp(key, counter):
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(number % (10**DIGITS)).zfill(DIGITS)


def time_step(at=None):
    return int((time.time() if at is None else at) // STEP_SECONDS)


def current_code(secret, at=None):
    return hotp(decode_secret(secret), time_step(at))


def verify(secret, code, at=None, last_step=0):
    """Pas accepté (entier) ou None. Un même code ne sert jamais deux fois (pas > last_step)."""
    code = re.sub(r"[\s-]", "", code or "")
    if not _FORMAT.fullmatch(code):
        return None
    try:
        key = decode_secret(secret)
    except ValueError:
        return None
    center = time_step(at)
    accepted = None
    for step in range(center - WINDOW, center + WINDOW + 1):
        same = hmac.compare_digest(hotp(key, step).encode("ascii"), code.encode("ascii"))
        if same and step > last_step:
            accepted = step
    return accepted


def provisioning_uri(secret, account, issuer):
    label = quote(f"{issuer}:{account}", safe="@:")
    query = urlencode(
        {"secret": secret, "issuer": issuer, "algorithm": "SHA1", "digits": DIGITS, "period": STEP_SECONDS},
        quote_via=quote,
    )
    return f"otpauth://totp/{label}?{query}"
