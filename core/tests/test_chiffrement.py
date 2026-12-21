"""Chiffrement du secret de double authentification (core/chiffrement.py) : valeurs connues et refus (audit du
21 décembre 2026, constat COD-04).

Le chiffrement est écrit à la main avec la bibliothèque standard (HMAC-SHA256). Les valeurs connues ci-dessous figent
la construction : si elle changeait, même par erreur, les secrets déjà en base deviendraient illisibles et tous les
agents devraient réinstaller leur téléphone. La construction est aussi refaite ici, pas à pas, pour la documenter.
"""

import base64
import hashlib
import hmac
from unittest import mock

from django.test import SimpleTestCase, override_settings

from core import chiffrement

CLE = "cle-de-test-pour-le-vecteur-connu-0123456789"
NONCE = bytes(range(16))
CONNU_COURT = "t1:AAECAwQFBgcICQoLDA0OD-M_UgGMf2QTLa6U_owqx2XKUt-WCcOYh7Z5yWeFK14Bk8R69WD1i3FetlAoazO28g=="
TEXTE_LONG = "Éléonore — secret de plus de trente-deux octets, pour deux blocs de flux"
CONNU_LONG = (
    "t1:AAECAwQFBgcICQoLDA0OD2r0bZV8I04sGoPkVz_uv0Z4QgCM3PiUWrnFzz8B0uk7oL5G_Imm0jU5LP62FqLMEg9RY4Gi88Fm2cb89Woqp3h8ZY"
    "pGklV9iUOq0Jajrtx9f9kar7X32AxQs-6gtv4xgZc7TTurROX_jxl8Zw=="
)


def construction_de_reference(texte, contexte=chiffrement.CONTEXTE_TOTP):
    """Construction documentée dans core/chiffrement.py, refaite indépendamment."""
    cle = CLE.encode()
    kc = hmac.new(cle, b"chiffrement", hashlib.sha256).digest()
    km = hmac.new(cle, b"integrite", hashlib.sha256).digest()
    donnees = texte.encode()
    flux = b"".join(hmac.new(kc, NONCE + i.to_bytes(4, "big"), hashlib.sha256).digest() for i in range(4))
    chiffre = bytes(a ^ b for a, b in zip(donnees, flux, strict=False))
    etiquette = hmac.new(km, contexte + NONCE + chiffre, hashlib.sha256).digest()
    return "t1:" + base64.urlsafe_b64encode(NONCE + chiffre + etiquette).decode()


@override_settings(SENIORS_TOTP_KEY=CLE)
class ValeursConnues(SimpleTestCase):
    def chiffrer(self, texte):
        with mock.patch.object(chiffrement.secrets, "token_bytes", return_value=NONCE) as tirage:
            valeur = chiffrement.chiffrer(texte)
        tirage.assert_called_once_with(chiffrement.NONCE_BYTES)
        return valeur

    def test_secret_totp(self):
        self.assertEqual(self.chiffrer("JBSWY3DPEHPK3PXP"), CONNU_COURT)
        self.assertEqual(construction_de_reference("JBSWY3DPEHPK3PXP"), CONNU_COURT)
        self.assertEqual(chiffrement.dechiffrer(CONNU_COURT), "JBSWY3DPEHPK3PXP")

    def test_texte_de_plus_d_un_bloc(self):
        self.assertGreater(len(TEXTE_LONG.encode()), 64)
        self.assertEqual(self.chiffrer(TEXTE_LONG), CONNU_LONG)
        self.assertEqual(construction_de_reference(TEXTE_LONG), CONNU_LONG)
        self.assertEqual(chiffrement.dechiffrer(CONNU_LONG), TEXTE_LONG)

    def test_empreinte(self):
        self.assertEqual(
            chiffrement.empreinte("123456", "codes_secours"),
            "762070519da3e3aa74a086ea2e779a4f414078628069f5436b7dd9c48087d8ee",
        )
        self.assertNotEqual(chiffrement.empreinte("123456", "codes_secours"), chiffrement.empreinte("123456", "autre"))

    def test_texte_vide_et_longueurs_limites(self):
        for texte in ("", "a", "a" * 31, "a" * 32, "a" * 33, "a" * 64, "a" * 65):
            with self.subTest(longueur=len(texte)):
                self.assertEqual(chiffrement.dechiffrer(chiffrement.chiffrer(texte)), texte)

    def test_sous_cles_distinctes(self):
        self.assertNotEqual(chiffrement.sous_cle("chiffrement"), chiffrement.sous_cle("integrite"))

    @override_settings(SENIORS_TOTP_KEY="", SECRET_KEY="secret-django-de-test")
    def test_sans_cle_dediee_derivee_de_la_cle_django(self):
        self.assertEqual(chiffrement.cle_serveur(), b"derivee:secret-django-de-test")


@override_settings(SENIORS_TOTP_KEY=CLE)
class Refus(SimpleTestCase):
    def refus(self, valeur, message, contexte=chiffrement.CONTEXTE_TOTP):
        with self.assertRaises(chiffrement.SecretIllisible) as erreur:
            chiffrement.dechiffrer(valeur, contexte)
        self.assertEqual(str(erreur.exception), message)

    def brut(self):
        return bytearray(base64.urlsafe_b64decode(CONNU_COURT[3:]))

    def encoder(self, octets):
        return "t1:" + base64.urlsafe_b64encode(bytes(octets)).decode()

    def test_format_inconnu(self):
        for valeur in ("", "t2:" + CONNU_COURT[3:], CONNU_COURT[3:], "T1:" + CONNU_COURT[3:], "JBSWY3DPEHPK3PXP"):
            with self.subTest(valeur=valeur):
                self.refus(valeur, "format inconnu")

    def test_base64_illisible(self):
        self.refus("t1:" + CONNU_COURT[3:-2], "base64")
        self.refus("t1:é", "base64")

    def test_trop_court(self):
        self.refus(self.encoder(self.brut()[: chiffrement.NONCE_BYTES + chiffrement.TAG_BYTES - 1]), "trop court")
        self.refus("t1:", "trop court")

    def test_chaque_partie_alteree(self):
        brut = self.brut()
        longueur_chiffre = len(brut) - chiffrement.NONCE_BYTES - chiffrement.TAG_BYTES
        for nom, position in {
            "nonce": 0,
            "chiffré": chiffrement.NONCE_BYTES,
            "fin du chiffré": chiffrement.NONCE_BYTES + longueur_chiffre - 1,
            "étiquette": len(brut) - 1,
        }.items():
            with self.subTest(nom):
                altere = bytearray(brut)
                altere[position] ^= 0x01
                self.refus(self.encoder(altere), "étiquette")

    def test_chiffre_tronque_ou_allonge(self):
        brut = self.brut()
        nonce, reste = brut[: chiffrement.NONCE_BYTES], brut[chiffrement.NONCE_BYTES :]
        self.refus(self.encoder(nonce + reste[1:]), "étiquette")
        self.refus(self.encoder(nonce + b"\x00" + reste), "étiquette")

    def test_autre_contexte(self):
        self.refus(CONNU_COURT, "étiquette", contexte=b"core.Agent.autre_champ")

    def test_autre_cle(self):
        with override_settings(SENIORS_TOTP_KEY=CLE + "-autre"):
            self.refus(CONNU_COURT, "étiquette")


@override_settings(SENIORS_TOTP_KEY=CLE)
class Champ(SimpleTestCase):
    def test_valeur_illisible_gardee_telle_quelle(self):
        champ = chiffrement.ChampSecretChiffre(max_length=200)
        altere = CONNU_COURT[:-6] + "AAAA=="
        lu = champ.from_db_value(altere, None, None)
        self.assertIsInstance(lu, chiffrement.Illisible)
        self.assertEqual(lu, "!illisible")
        self.assertEqual(champ.get_prep_value(lu), altere)

    def test_valeur_vide(self):
        champ = chiffrement.ChampSecretChiffre(max_length=200)
        self.assertEqual(champ.from_db_value(None, None, None), "")
        self.assertEqual(champ.get_prep_value(""), "")
        self.assertEqual(champ.from_db_value(CONNU_COURT, None, None), "JBSWY3DPEHPK3PXP")
