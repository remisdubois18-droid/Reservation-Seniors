"""Connexion Microsoft : un test pour chaque refus de la vérification du jeton et du document de découverte
(audit du 21 décembre 2026, constat COD-04).

Le code cryptographique est écrit à la main (bibliothèque standard seulement) : chaque refus de `verifier_jeton`, de
`_decouverte`, de `_cle_de_signature` et de `echanger` est vérifié ici avec le nom exact de la vérification qui
refuse, et la vérification de signature RS256 est confrontée au jeu de signatures connu de Wycheproof
(`accounts/tests/vecteurs/`). Aucun échange réseau : le fournisseur est simulé, sauf le test des redirections, qui
parle à un petit serveur local (127.0.0.1).
"""

import base64
import http.server
import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase, override_settings

from accounts import oidc
from accounts.tests.test_annuaire_microsoft import ISSUER, OID, OIDC, TENANT, b64, fournisseur, signer

CLIENT_ID = OIDC["SENIORS_OIDC_CLIENT_ID"]
NONCE = "nonce-de-la-tentative"
RETIRER = object()
VECTEURS = Path(__file__).parent / "vecteurs" / "wycheproof_rsa_pkcs1_sha256.json"


def charge(maintenant, **remplacements):
    valeurs = {
        "iss": ISSUER, "aud": CLIENT_ID, "exp": maintenant + 600, "iat": maintenant, "nbf": maintenant,
        "nonce": NONCE, "tid": TENANT, "oid": OID, "ver": "2.0", "acct": 0,
    }
    valeurs.update(remplacements)
    return {cle: valeur for cle, valeur in valeurs.items() if valeur is not RETIRER}


def jeton(maintenant, entete=None, **remplacements):
    return signer(entete or {"alg": "RS256", "kid": "k1", "typ": "JWT"}, charge(maintenant, **remplacements))


def avec_signature(jeton_signe, signature):
    entete, contenu, _ = jeton_signe.split(".")
    return f"{entete}.{contenu}.{b64(signature)}"


def signature_brute(jeton_signe):
    texte = jeton_signe.rsplit(".", 1)[1]
    return base64.urlsafe_b64decode(texte + "=" * (-len(texte) % 4))


class Horloge:
    """Horloge monotone simulée de oidc (cache de la découverte et des clés)."""

    def __init__(self):
        self.valeur = 1000.0

    def __call__(self):
        return self.valeur

    def avancer(self, secondes):
        self.valeur += secondes


@override_settings(**OIDC)
class Base(SimpleTestCase):
    def setUp(self):
        oidc.reset_state()
        self.addCleanup(oidc.reset_state)
        self.horloge = Horloge()
        patch_horloge = mock.patch.object(oidc, "_horloge", side_effect=self.horloge)
        patch_horloge.start()
        self.addCleanup(patch_horloge.stop)
        self.reponses = {}
        patch_get = mock.patch.object(oidc, "http_get_json", side_effect=self._get)
        self.faux_get = patch_get.start()
        self.addCleanup(patch_get.stop)
        self.maintenant = int(time.time())

    def _get(self, url):
        for fin, reponse in self.reponses.items():
            if url.endswith(fin):
                return reponse(url) if callable(reponse) else reponse
        return fournisseur(url)

    def appels(self, fin):
        return sum(1 for appel in self.faux_get.call_args_list if appel.args[0].endswith(fin))

    def refus(self, texte, nom, maintenant=None):
        with self.assertRaises(oidc.JetonInvalide) as contexte:
            oidc.verifier_jeton(texte, NONCE, maintenant=maintenant or self.maintenant)
        self.assertEqual(str(contexte.exception), nom)

    def accepte(self, texte, maintenant=None):
        return oidc.verifier_jeton(texte, NONCE, maintenant=maintenant or self.maintenant)


class JetonMalForme(Base):
    def test_jeton_valable_accepte(self):
        self.assertEqual(self.accepte(jeton(self.maintenant))["oid"], OID)

    def test_jeton_qui_n_est_pas_un_texte(self):
        for valeur in (None, b"a.b.c", 12, ["a", "b", "c"]):
            with self.subTest(valeur=valeur):
                self.refus(valeur, "format")

    def test_jeton_trop_long(self):
        valable = jeton(self.maintenant)
        self.refus(valable + "A" * (oidc.TAILLE_MAX_JETON - len(valable) + 1), "format")

    def test_nombre_de_parties(self):
        entete, contenu, signature = jeton(self.maintenant).split(".")
        for nom, texte in {
            "une partie": entete,
            "deux parties": f"{entete}.{contenu}",
            "quatre parties": f"{entete}.{contenu}.{signature}.{signature}",
            "vide": "",
            "deux points seuls": "..",
        }.items():
            with self.subTest(nom):
                self.refus(texte, "format")

    def test_base64_non_strict(self):
        entete, contenu, signature = jeton(self.maintenant).split(".")
        for nom, texte in {
            "remplissage =": f"{entete}.{contenu}.{signature}==",
            "alphabet standard (+ /)": f"{entete}.{contenu}.{signature[:5]}+/{signature[7:]}",
            "longueur impossible": f"{entete}.{contenu}.{signature}A" if len(signature) % 4 == 0
            else f"{entete}.{contenu}.{signature[: len(signature) - len(signature) % 4]}A",
            "espace dans le contenu": f"{entete}.{contenu[:4]} {contenu[4:]}.{signature}",
        }.items():
            with self.subTest(nom):
                self.refus(texte, "format")

    def test_contenu_qui_n_est_pas_un_objet_json(self):
        entete, _, signature = jeton(self.maintenant).split(".")
        for nom, contenu in {
            "pas du JSON": b"pas du json",
            "liste": b"[1, 2]",
            "texte": b'"oid"',
            "octets invalides en UTF-8": b"\xff\xfe{}",
        }.items():
            with self.subTest(nom):
                self.refus(f"{entete}.{b64(contenu)}.{signature}", "format")

    def test_algorithme_autre_que_rs256(self):
        for alg in ("none", "HS256", "RS384", "RS512", "PS256", "ES256", "rs256", None):
            with self.subTest(alg=alg):
                entete = {"kid": "k1"} if alg is None else {"alg": alg, "kid": "k1"}
                self.refus(jeton(self.maintenant, entete=entete), "alg")

    def test_kid_vide_ou_qui_n_est_pas_un_texte(self):
        for kid in ("", 1, ["k1"], None):
            with self.subTest(kid=kid):
                self.refus(jeton(self.maintenant, entete={"alg": "RS256", "kid": kid}), "kid")


class Signature(Base):
    def test_signature_de_mauvaise_longueur(self):
        valable = jeton(self.maintenant)
        brute = signature_brute(valable)
        self.assertEqual(len(brute), 256)
        for nom, signature in {
            "vide": b"",
            "un octet de moins": brute[1:],
            "un octet de plus (zéro en tête)": b"\x00" + brute,
            "un octet de plus (à la fin)": brute + b"\x00",
            "moitié": brute[:128],
        }.items():
            with self.subTest(nom):
                self.refus(avec_signature(valable, signature), "signature")

    def test_signature_superieure_ou_egale_au_module(self):
        from accounts.tests.test_annuaire_microsoft import N

        valable = jeton(self.maintenant)
        for nom, valeur in {"égale au module": N, "module + 1": N + 1, "que des 0xff": 2**2048 - 1}.items():
            with self.subTest(nom):
                self.refus(avec_signature(valable, valeur.to_bytes(256, "big")), "signature")

    def test_un_bit_change(self):
        valable = jeton(self.maintenant)
        brute = bytearray(signature_brute(valable))
        brute[-1] ^= 1
        self.refus(avec_signature(valable, bytes(brute)), "signature")

    def test_signature_d_un_autre_jeton(self):
        autre = jeton(self.maintenant, oid="bbbbbbbb-bbbb-cccc-dddd-eeeeeeeeeeee")
        self.refus(avec_signature(jeton(self.maintenant), signature_brute(autre)), "signature")

    def test_entete_modifie_apres_signature(self):
        valable = jeton(self.maintenant)
        _, contenu, signature = valable.split(".")
        entete = b64(json.dumps({"alg": "RS256", "kid": "k1"}).encode())
        self.refus(f"{entete}.{contenu}.{signature}", "signature")


class SignaturesConnues(SimpleTestCase):
    """Jeu de signatures RSA PKCS#1 v1.5 / SHA-256 connu (Wycheproof, 2048 et 3072 bits) : 9 + 8 signatures valables,
    499 falsifications (remplissage, DigestInfo, longueur, Bleichenbacher avec e = 3...). « acceptable » (NULL absent
    du DigestInfo) : refusé ici, l'encodage complet attendu étant comparé à l'identique."""

    def test_vecteurs_wycheproof(self):
        donnees = json.loads(VECTEURS.read_text(encoding="utf-8"))
        compte = {"valid": 0, "invalid": 0, "acceptable": 0}
        for groupe in donnees["groupes"]:
            n, e = int(groupe["n"], 16), int(groupe["e"], 16)
            for cas in groupe["cas"]:
                with self.subTest(fichier=groupe["fichier"], id=cas["id"], commentaire=cas["commentaire"]):
                    resultat = oidc.verifier_signature_rs256(
                        bytes.fromhex(cas["msg"]), bytes.fromhex(cas["sig"]), n, e
                    )
                    self.assertEqual(resultat, cas["resultat"] == "valid")
                compte[cas["resultat"]] += 1
        self.assertEqual(compte, {"valid": 17, "invalid": 499, "acceptable": 2})

    def test_arguments_d_un_autre_type_refuses(self):
        for args in (("m", b"s", 3, 65537), (b"m", "s", 3, 65537), (b"m", b"s", "3", 65537), (b"m", b"s", 3, 1.0)):
            with self.subTest(args=args):
                self.assertFalse(oidc.verifier_signature_rs256(*args))

    def test_module_trop_petit_pour_le_remplissage(self):
        # 512 bits : il reste moins de 8 octets 0xff une fois le DigestInfo SHA-256 posé (RFC 8017 9.2).
        self.assertFalse(oidc.verifier_signature_rs256(b"m", b"\x01" * 32, (1 << 255) + 1, 65537))


class Revendications(Base):
    def test_exp_ou_iat_absent(self):
        self.refus(jeton(self.maintenant, exp=RETIRER), "exp")
        self.refus(jeton(self.maintenant, iat=RETIRER), "iat")

    def test_exp_depasse(self):
        self.refus(jeton(self.maintenant, exp=self.maintenant - oidc.DECALAGE_HORLOGE - 1), "exp")
        # Dans la tolérance de décalage d'horloge : accepté.
        self.accepte(jeton(self.maintenant, exp=self.maintenant - oidc.DECALAGE_HORLOGE + 1))

    def test_nbf_dans_le_futur(self):
        self.refus(jeton(self.maintenant, nbf=self.maintenant + oidc.DECALAGE_HORLOGE + 1), "nbf")
        self.accepte(jeton(self.maintenant, nbf=self.maintenant + oidc.DECALAGE_HORLOGE - 1))
        self.accepte(jeton(self.maintenant, nbf=RETIRER))

    def test_iat_trop_ancien_ou_dans_le_futur(self):
        limite = self.maintenant - oidc.AGE_MAX_JETON - oidc.DECALAGE_HORLOGE
        self.refus(jeton(self.maintenant, iat=limite - 1, exp=self.maintenant + 600), "iat")
        self.accepte(jeton(self.maintenant, iat=limite + 1, exp=self.maintenant + 600))
        self.refus(jeton(self.maintenant, iat=self.maintenant + oidc.DECALAGE_HORLOGE + 1), "iat")

    def test_oid_absent_ou_mal_forme(self):
        for nom, valeur in {"absent": RETIRER, "vide": "", "nombre": 12, "GUID entre accolades": "{" + OID + "}",
                            "GUID tronqué": OID[:-1]}.items():
            with self.subTest(nom):
                self.refus(jeton(self.maintenant, oid=valeur), "oid")

    def test_oid_en_majuscules_accepte(self):
        self.assertEqual(self.accepte(jeton(self.maintenant, oid=OID.upper()))["oid"], OID.upper())

    def test_emetteur_different(self):
        for nom, valeur in {
            "absent": RETIRER,
            "autre locataire": "https://login.microsoftonline.com/99999999-9999-9999-9999-999999999999/v2.0",
            "jeton v1": f"https://sts.windows.net/{TENANT}/",
            "majuscules": ISSUER.upper(),
        }.items():
            with self.subTest(nom):
                self.refus(jeton(self.maintenant, iss=valeur), "iss")

    def test_audience(self):
        self.refus(jeton(self.maintenant, aud=RETIRER), "aud")
        self.refus(jeton(self.maintenant, aud=[]), "aud")
        self.accepte(jeton(self.maintenant, aud=[CLIENT_ID]))

    def test_nonce(self):
        self.refus(jeton(self.maintenant, nonce=RETIRER), "nonce")
        self.refus(jeton(self.maintenant, nonce="autre"), "nonce")
        with self.assertRaises(oidc.JetonInvalide) as contexte:
            oidc.verifier_jeton(jeton(self.maintenant, nonce=""), "", maintenant=self.maintenant)
        self.assertEqual(str(contexte.exception), "nonce")
        with self.assertRaises(oidc.JetonInvalide):
            oidc.verifier_jeton(jeton(self.maintenant), None, maintenant=self.maintenant)

    def test_locataire(self):
        self.refus(jeton(self.maintenant, tid=RETIRER), "tid")
        self.refus(jeton(self.maintenant, tid="99999999-9999-9999-9999-999999999999"), "tid")
        self.accepte(jeton(self.maintenant, tid=TENANT.upper()))


class ClesDeSignature(Base):
    def test_cle_inconnue_puis_rechargement_apres_une_minute(self):
        # Rotation des clés chez Microsoft : la nouvelle clé « k2 » n'est publiée qu'après le premier chargement.
        cle = fournisseur("cles")["keys"][0]
        self.accepte(jeton(self.maintenant))
        self.assertEqual(self.appels("/cles"), 1)
        self.reponses["/cles"] = {"keys": [cle, {**cle, "kid": "k2"}]}
        entete = {"alg": "RS256", "kid": "k2"}
        self.refus(jeton(self.maintenant, entete=entete), "kid")
        self.assertEqual(self.appels("/cles"), 1, "rechargé moins d'une minute après le précédent")
        self.horloge.avancer(oidc.RECHARGEMENT_CLES_SECONDES)
        self.accepte(jeton(self.maintenant, entete=entete))
        self.assertEqual(self.appels("/cles"), 2)

    def test_cle_toujours_inconnue_apres_rechargement(self):
        self.accepte(jeton(self.maintenant))
        self.horloge.avancer(oidc.RECHARGEMENT_CLES_SECONDES)
        self.refus(jeton(self.maintenant, entete={"alg": "RS256", "kid": "inconnue"}), "kid")
        self.assertEqual(self.appels("/cles"), 2)
        self.refus(jeton(self.maintenant, entete={"alg": "RS256", "kid": "inconnue"}), "kid")
        self.assertEqual(self.appels("/cles"), 2)

    def test_cles_rechargees_au_bout_d_une_heure(self):
        self.accepte(jeton(self.maintenant))
        self.horloge.avancer(oidc.CACHE_SECONDES)
        self.accepte(jeton(self.maintenant))
        self.assertEqual(self.appels("/cles"), 2)

    def test_reponse_des_cles_incoherente(self):
        for nom, reponse in {"liste": [], "sans keys": {}, "keys n'est pas une liste": {"keys": {"k1": {}}}}.items():
            with self.subTest(nom):
                oidc.reset_state()
                self.reponses["/cles"] = reponse
                with self.assertRaises(oidc.FournisseurIncoherent) as contexte:
                    self.accepte(jeton(self.maintenant))
                self.assertEqual(str(contexte.exception), "cles")

    def test_cles_ignorees(self):
        from accounts.tests.test_annuaire_microsoft import E, N

        cle = fournisseur("cles")["keys"][0]
        petit = (1 << 1023) | 1
        for nom, publiee in {
            "sans kid": {k: v for k, v in cle.items() if k != "kid"},
            "kid vide": {**cle, "kid": ""},
            "type EC": {**cle, "kty": "EC"},
            "exposant 3": {**cle, "e": b64((3).to_bytes(1, "big"))},
            "module de 1024 bits": {**cle, "n": b64(petit.to_bytes(128, "big"))},
            "module pair": {**cle, "n": b64((N + 1).to_bytes(256, "big"))},
            "module illisible": {**cle, "n": "***"},
            "key_ops qui n'est pas une liste": {**cle, "key_ops": "verify"},
        }.items():
            with self.subTest(nom):
                oidc.reset_state()
                self.reponses["/cles"] = {"keys": [publiee]}
                self.refus(jeton(self.maintenant), "kid")
        self.assertEqual(E, 65537)

    def test_au_plus_cent_cles_lues(self):
        cle = fournisseur("cles")["keys"][0]
        leurres = [{**cle, "kid": f"leurre-{i}"} for i in range(oidc.CLES_MAX)]
        self.reponses["/cles"] = {"keys": [*leurres, cle]}
        self.refus(jeton(self.maintenant), "kid")


class Decouverte(Base):
    def config(self):
        return oidc._config_utilisable()

    def document(self, **modifications):
        doc = fournisseur(ISSUER + "/.well-known/openid-configuration")
        doc.update(modifications)
        return {cle: valeur for cle, valeur in doc.items() if valeur is not RETIRER}

    def refus_decouverte(self, doc, nom):
        oidc.reset_state()
        self.reponses["/.well-known/openid-configuration"] = doc
        with self.assertRaises(oidc.FournisseurIncoherent) as contexte:
            oidc._decouverte(self.config())
        self.assertEqual(str(contexte.exception), nom)

    def test_document_valable(self):
        self.assertEqual(oidc._decouverte(self.config())["issuer"], ISSUER)

    def test_document_qui_n_est_pas_un_objet(self):
        for doc in ([], "texte", None, 1):
            with self.subTest(doc=doc):
                self.refus_decouverte(doc, "emetteur")

    def test_emetteur_different(self):
        for nom, valeur in {
            "absent": RETIRER,
            "autre locataire": "https://login.microsoftonline.com/99999999-9999-9999-9999-999999999999/v2.0",
            "barre finale": ISSUER + "/",
            "http": ISSUER.replace("https://", "http://"),
            "commun": "https://login.microsoftonline.com/{tenantid}/v2.0",
        }.items():
            with self.subTest(nom):
                self.refus_decouverte(self.document(issuer=valeur), "emetteur")

    def test_point_d_acces_qui_n_est_pas_https_sur_l_hote_de_l_emetteur(self):
        mauvais = {
            "http": "http://login.microsoftonline.com/jeton",
            "autre hôte": "https://pirate.example/jeton",
            "sous-domaine": "https://login.microsoftonline.com.pirate.example/jeton",
            "autre port": "https://login.microsoftonline.com:8443/jeton",
            "identifiants dans l'adresse": "https://pirate@login.microsoftonline.com/jeton",
            "fragment": "https://login.microsoftonline.com/jeton#x",
            "absent": RETIRER,
            "pas un texte": ["https://login.microsoftonline.com/jeton"],
            "caractère de contrôle": "https://login.microsoftonline.com/je\nton",
            "adresse illisible": "https://[login.microsoftonline.com/jeton",
        }
        for point in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            for nom, valeur in mauvais.items():
                with self.subTest(point=point, cas=nom):
                    self.refus_decouverte(self.document(**{point: valeur}), "point_acces")

    def test_pkce(self):
        self.refus_decouverte(self.document(code_challenge_methods_supported=["plain"]), "pkce")
        self.refus_decouverte(self.document(code_challenge_methods_supported=[]), "pkce")
        oidc.reset_state()
        self.reponses["/.well-known/openid-configuration"] = self.document(code_challenge_methods_supported=["S256"])
        oidc._decouverte(self.config())

    def test_document_garde_une_heure(self):
        oidc._decouverte(self.config())
        self.horloge.avancer(oidc.CACHE_SECONDES - 1)
        oidc._decouverte(self.config())
        self.assertEqual(self.appels("/.well-known/openid-configuration"), 1)
        self.horloge.avancer(1)
        oidc._decouverte(self.config())
        self.assertEqual(self.appels("/.well-known/openid-configuration"), 2)

    def test_document_relu_si_l_emetteur_change(self):
        oidc._decouverte(self.config())
        autre = "https://login.microsoftonline.com/99999999-9999-9999-9999-999999999999/v2.0"
        with override_settings(SENIORS_OIDC_ISSUER=autre, SENIORS_OIDC_TENANT_ID=autre.split("/")[3]):
            self.reponses["/.well-known/openid-configuration"] = self.document(issuer=autre)
            self.assertEqual(oidc._decouverte(oidc._config_utilisable())["issuer"], autre)
        self.assertEqual(self.appels("/.well-known/openid-configuration"), 2)

    def test_document_refuse_jamais_garde(self):
        self.refus_decouverte(self.document(issuer=RETIRER), "emetteur")
        del self.reponses["/.well-known/openid-configuration"]
        self.assertEqual(oidc._decouverte(self.config())["issuer"], ISSUER)


class Echange(Base):
    def echanger(self, reponse=None, tentative=None, code="code", **options):
        tentative = tentative if tentative is not None else oidc.nouvelle_tentative()
        if reponse is None:
            reponse = {"id_token": jeton(int(time.time()), nonce=tentative["nonce"])}
        effet = {"side_effect": reponse} if isinstance(reponse, Exception) else {"return_value": reponse}
        with mock.patch.object(oidc, "http_post_form", **effet) as poste:
            resultat = oidc.echanger(code, options.get("state", tentative.get("state")), tentative)
        return resultat, poste

    def test_echange_valable(self):
        resultat, _ = self.echanger()
        self.assertEqual((resultat.statut, resultat.identifiant), (oidc.OK, OID))

    def test_tentative_expiree(self):
        for nom, debut in {
            "trop ancienne": int(time.time()) - oidc.DUREE_TENTATIVE - 5,
            "dans le futur": int(time.time()) + 60,
            "absente": RETIRER,
            "texte": "0",
            "booléen": True,
        }.items():
            with self.subTest(nom):
                tentative = oidc.nouvelle_tentative()
                if debut is RETIRER:
                    del tentative["debut"]
                else:
                    tentative["debut"] = debut
                resultat, poste = self.echanger(tentative=tentative)
                self.assertEqual((resultat.statut, resultat.detail), (oidc.REFUSE, "expiree"))
                poste.assert_not_called()

    def test_state(self):
        for nom, (tentative, state) in {
            "différent": ({"state": "a", "debut": time.time()}, "b"),
            "vide": ({"state": "", "debut": time.time()}, ""),
            "tentative absente": (None, "a"),
            "tentative qui n'est pas un dictionnaire": (["a"], "a"),
            "state qui n'est pas un texte": ({"state": "a"}, ["a"]),
        }.items():
            with self.subTest(nom), mock.patch.object(oidc, "http_post_form") as poste:
                resultat = oidc.echanger("code", state, tentative)
                self.assertEqual((resultat.statut, resultat.detail), (oidc.JETON_INVALIDE, "state"))
                poste.assert_not_called()

    def test_code(self):
        for code in ("", None, "x" * (oidc.TAILLE_MAX_CODE + 1), "a\x00b"):
            with self.subTest(code=code):
                resultat, poste = self.echanger(code=code)
                self.assertEqual((resultat.statut, resultat.detail), (oidc.REFUSE, "code"))
                poste.assert_not_called()

    def test_decouverte_incoherente_ou_injoignable(self):
        self.reponses["/.well-known/openid-configuration"] = {"issuer": "https://pirate.example/v2.0"}
        resultat, poste = self.echanger()
        self.assertEqual((resultat.statut, resultat.detail), (oidc.MAL_CONFIGURE, "emetteur"))
        poste.assert_not_called()
        oidc.reset_state()
        self.reponses["/.well-known/openid-configuration"] = mock.Mock(side_effect=OSError("injoignable"))
        resultat, poste = self.echanger()
        self.assertEqual((resultat.statut, resultat.detail), (oidc.INDISPONIBLE, "reseau"))
        poste.assert_not_called()

    def test_reponses_du_point_de_jeton(self):
        for nom, (reponse, attendu) in {
            "injoignable": (OSError("coupure"), (oidc.INDISPONIBLE, "reseau")),
            "pas un objet": (["x"], (oidc.INDISPONIBLE, "reponse")),
            "client refusé": ({"error": "invalid_client"}, (oidc.MAL_CONFIGURE, "invalid_client")),
            "client non autorisé": ({"error": "unauthorized_client"}, (oidc.MAL_CONFIGURE, "unauthorized_client")),
            "code refusé": ({"error": "invalid_grant"}, (oidc.REFUSE, "fournisseur")),
            "sans jeton": ({"access_token": "x"}, (oidc.JETON_INVALIDE, "format")),
        }.items():
            with self.subTest(nom):
                resultat, _ = self.echanger(reponse=reponse)
                self.assertEqual((resultat.statut, resultat.detail), attendu)

    def test_cles_injoignables(self):
        self.reponses["/cles"] = mock.Mock(side_effect=OSError("injoignable"))
        resultat, _ = self.echanger()
        self.assertEqual((resultat.statut, resultat.detail), (oidc.INDISPONIBLE, "cles"))

    def test_reponse_des_cles_incoherente(self):
        self.reponses["/cles"] = {"keys": "aucune"}
        resultat, _ = self.echanger()
        self.assertEqual((resultat.statut, resultat.detail), (oidc.MAL_CONFIGURE, "cles"))

    def test_jeton_verifie_avec_des_reglages_incomplets(self):
        with override_settings(SENIORS_OIDC_TENANT_ID=""), self.assertRaises(oidc.FournisseurIncoherent) as contexte:
            oidc.verifier_jeton(jeton(self.maintenant), NONCE, maintenant=self.maintenant)
        self.assertEqual(str(contexte.exception), "config")

    def test_reglages_incomplets(self):
        with override_settings(SENIORS_OIDC_CLIENT_SECRET=""):
            resultat, poste = self.echanger()
        self.assertEqual((resultat.statut, resultat.detail), (oidc.MAL_CONFIGURE, "config"))
        poste.assert_not_called()


class _Redirige(http.server.BaseHTTPRequestHandler):
    visites = []

    def do_GET(self):  # noqa: N802 — nom imposé par http.server
        _Redirige.visites.append(self.path)
        if self.path == "/depart":
            self.send_response(302)
            self.send_header("Location", "/arrivee")
            self.end_headers()
        else:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b"{}")

    def log_message(self, *args):
        pass


@override_settings(**OIDC)
class Transport(SimpleTestCase):
    def test_aucune_redirection_suivie(self):
        serveur = http.server.HTTPServer(("127.0.0.1", 0), _Redirige)
        fil = threading.Thread(target=serveur.serve_forever, daemon=True)
        fil.start()
        self.addCleanup(serveur.server_close)
        self.addCleanup(serveur.shutdown)
        _Redirige.visites.clear()
        ouvreur = urllib.request.build_opener(oidc._SansRedirection())
        with self.assertRaises(urllib.error.HTTPError) as contexte:
            ouvreur.open(f"http://127.0.0.1:{serveur.server_port}/depart", timeout=5)
        contexte.exception.close()
        self.assertEqual(contexte.exception.code, 302)
        self.assertEqual(_Redirige.visites, ["/depart"])

    def test_ouvreur_sans_redirection(self):
        self.assertTrue(any(isinstance(h, oidc._SansRedirection) for h in oidc._ouvreur().handlers))

    def test_adresses_refusees_avant_tout_echange(self):
        with mock.patch.object(oidc, "_ouvreur") as ouvreur:
            for url in (
                ISSUER.replace("https://", "http://") + "/.well-known/openid-configuration",
                "https://login.microsoftonline.com:444/cles",
                "https://pirate.example/cles",
                "https://user@login.microsoftonline.com/cles",
            ):
                with self.subTest(url=url), self.assertRaises(ValueError):
                    oidc.http_get_json(url)
            ouvreur.assert_not_called()

    def test_reponse_lue(self):
        reponse = mock.MagicMock()
        reponse.__enter__.return_value.read.return_value = b'{"issuer": "x"}'
        with mock.patch.object(oidc, "_ouvreur") as ouvreur:
            ouvreur.return_value.open.return_value = reponse
            self.assertEqual(oidc.http_get_json(ISSUER + "/.well-known/openid-configuration"), {"issuer": "x"})
        reponse.__enter__.return_value.read.assert_called_once_with(oidc.TAILLE_MAX + 1)

    def test_reponse_trop_grande(self):
        reponse = mock.MagicMock()
        reponse.__enter__.return_value.read.return_value = b" " * (oidc.TAILLE_MAX + 1)
        with mock.patch.object(oidc, "_ouvreur") as ouvreur:
            ouvreur.return_value.open.return_value = reponse
            with self.assertRaisesMessage(ValueError, "réponse trop grande"):
                oidc.http_get_json(ISSUER + "/.well-known/openid-configuration")

    def test_erreurs_du_point_de_jeton(self):
        def erreur(code, corps):
            import io

            return urllib.error.HTTPError("https://login.microsoftonline.com/jeton", code, "x", {}, io.BytesIO(corps))

        url = "https://login.microsoftonline.com/jeton"
        for code, corps, attendu in (
            (400, b'{"error": "invalid_grant"}', {"error": "invalid_grant"}),
            (401, b"pas du json", {"error": "invalid_response"}),
        ):
            with self.subTest(code=code), mock.patch.object(oidc, "_ouvreur") as ouvreur:
                ouvreur.return_value.open.side_effect = erreur(code, corps)
                self.assertEqual(oidc.http_post_form(url, {"code": "x"}), attendu)
        with mock.patch.object(oidc, "_ouvreur") as ouvreur:
            ouvreur.return_value.open.side_effect = erreur(500, b"")
            with self.assertRaises(urllib.error.HTTPError):
                oidc.http_post_form(url, {"code": "x"})


@override_settings(**OIDC, SENIORS_OIDC_TRUST_MFA=True)
class PreuveDeDoubleAuthentification(SimpleTestCase):
    """_preuve_mfa : la double authentification Microsoft doit dater de cette tentative et de moins de 10 minutes."""

    def test_cas(self):
        maintenant = 1_000_000
        tentative = {"debut": maintenant - 700}
        for nom, (auth_time, amr, attendu) in {
            "récente, pendant la tentative": (maintenant - 30, ["pwd", "mfa"], True),
            "plus de 10 minutes": (maintenant - oidc.AGE_MAX_JETON - 1, ["pwd", "mfa"], False),
            "avant la tentative": (maintenant - 700 - oidc.DECALAGE_HORLOGE - 1, ["mfa"], False),
            "sans mfa": (maintenant - 30, ["pwd"], False),
            "amr qui n'est pas une liste": (maintenant - 30, "mfa", False),
            "amr avec un objet": (maintenant - 30, [{"mfa": 1}], False),
        }.items():
            with self.subTest(nom):
                charge_mfa = {"auth_time": auth_time, "amr": amr}
                self.assertIs(oidc._preuve_mfa(charge_mfa, tentative, maintenant=maintenant), attendu)
        self.assertFalse(oidc._preuve_mfa({"auth_time": maintenant, "amr": ["mfa"]}, {}, maintenant=maintenant))


class ReglagesVides(SimpleTestCase):
    def test_emetteur_vide(self):
        with override_settings(**{**OIDC, "SENIORS_OIDC_ISSUER": ""}):
            self.assertEqual(oidc.problemes_config(), ["SENIORS_OIDC_ISSUER vide"])
            self.assertFalse(oidc.est_active())

    def test_fichier_d_autorites_vide(self):
        import tempfile

        with tempfile.NamedTemporaryFile(suffix=".pem") as fichier, override_settings(
            **{**OIDC, "SENIORS_OIDC_CA_FILE": fichier.name}
        ):
            self.assertIn(
                "SENIORS_OIDC_CA_FILE est illisible ou ne contient pas de certificat d'autorité (PEM)",
                oidc.problemes_config(),
            )
