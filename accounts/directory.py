"""Annuaire de la collectivité (LDAP / Active Directory) : le SEUL fichier qui parle à l'annuaire.

Conception reprise de Rendevo (accounts/directory.py), en plus court :
- la bibliothèque ldap3 n'est importée qu'ici, au moment d'un échange : fonction désactivée
  (SENIORS_LDAP_URI vide) = ldap3 jamais chargée ;
- aucune lecture ni écriture en base, aucun journal de l'application : on reçoit des chaînes, on renvoie un
  `Resultat`. Compter les échecs, verrouiller et journaliser est le travail de accounts/services.py. Seule la cause
  technique d'une panne (serveur, classe et message de l'exception, sans mot de passe) est écrite dans le journal du
  serveur, « seniors.auth » (constat COD-07) ;
- `rechercher` et `authentifier` ne lèvent JAMAIS d'exception ; tout ce qui n'est pas prévu est un refus ;
- un serveur de secours peut suivre le premier (SENIORS_LDAP_URI : adresses séparées par des espaces) : il sert
  seulement quand le précédent ne répond pas (réseau, certificat), jamais pour refaire un essai refusé ;
- liaison chiffrée obligatoire, certificat vérifié : LDAPS (ldaps://, port 636, par défaut) ou StartTLS
  (SENIORS_LDAP_TLS=starttls, adresses ldap://, port 389 : la liaison passe en chiffré AVANT tout envoi d'un nom ou
  d'un mot de passe ; si l'annuaire refuse StartTLS ou si son certificat n'est pas reconnu, rien n'est envoyé, jamais
  de repli en clair). Seule exception, sur décision de la DSI (version 1.0.0, comme Rendevo 0.7.0-rc9) :
  SENIORS_LDAP_TLS=non, liaison EN CLAIR vers des adresses ldap:// ; les mots de passe circulent alors en clair sur
  le réseau. Depuis l'audit du 21 décembre 2026 (AUT-07), elle exige une date de fin (SENIORS_LDAP_EN_CLAIR_JUSQUAU,
  trois mois au plus) : passé cette date, ou sans elle, la connexion par l'annuaire est fermée. Jamais de liaison
  anonyme (mot de passe vide refusé avant tout échange) ; l'identifiant épinglé au rattachement (objectGUID /
  entryUUID) doit être relu identique : un compte recréé dans l'annuaire avec la même adresse n'hérite pas des droits ;
- le mot de passe est transmis tel que saisi, sans normalisation ;
- contrôles repris de Rendevo (constat COD-02 de l'audit du 21 décembre 2026) : rien n'est envoyé si le
  journal interne de ldap3 (qui écrit les mots de passe) est allumé ; aucune référence vers un autre serveur ni aucun
  alias suivis ; nom du serveur annoncé dans la poignée de main TLS (SNI) ; nom affiché sans caractère de contrôle
  ni de mise en forme invisible ; DN et filtre des réglages vérifiés.

`diagnostic` contrôle les réglages pas à pas (commande tester_annuaire : installation, vérification) ; il ne lève
jamais d'exception non plus.
"""

import datetime as dt
import re
import ssl
import unicodedata
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.views.decorators.debug import sensitive_variables

from core.logs import noter_panne

DELAI = 3  # secondes
DELAI_DIAGNOSTIC = 10  # secondes : le décompte des comptes d'un groupe peut être plus long qu'une connexion
LIMITE_DECOMPTE = 500
FILTRE_DEFAUT = "(&(objectClass=person)(!(objectClass=computer)))"
ATTRIBUT_DEFAUT = "mail"
ATTRIBUTS_CONNEXION = ("mail", "userPrincipalName")
ATTRIBUTS_IDENTIFIANT = ("objectGUID", "entryUUID")

OK = "ok"
TROUVE = "trouve"
MAUVAIS_MOT_DE_PASSE = "mauvais_mot_de_passe"
INTROUVABLE = "introuvable"
AMBIGU = "ambigu"
IDENTITE_DIFFERENTE = "identite_differente"
INDISPONIBLE = "indisponible"
MAL_CONFIGURE = "mal_configure"

# Liaison avec l'annuaire (SENIORS_LDAP_TLS) : vide ou « oui » = LDAPS ; « starttls » = StartTLS ; « non » = en clair.
LDAPS = "ldaps"
STARTTLS = "starttls"
EN_CLAIR = "en_clair"
# Liaison en clair : date de fin obligatoire, au plus tant de jours plus tard (AUT-07).
EN_CLAIR_JOURS_MAX = 92


@dataclass(frozen=True)
class Resultat:
    statut: str
    identifiant: str = ""
    nom: str = ""
    # authentifier : le mot de passe a pu partir vers l'annuaire et celui-ci n'a pas dit qu'il était bon (refus, ou
    # sort inconnu : coupure, délai). L'essai compte alors dans le budget du compte (accounts/services.py) ; une erreur
    # certainement antérieure à l'envoi ne compte pas.
    compte: bool = False


def adresses():
    """Adresses des serveurs de l'annuaire, dans l'ordre d'essai (SENIORS_LDAP_URI, séparées par des espaces)."""
    return (settings.SENIORS_LDAP_URI or "").replace(",", " ").split()


def _hote(uri):
    return urlsplit(uri).hostname or uri


def _choix_chiffrement():
    """SENIORS_LDAP_TLS : vide ou « oui » = LDAPS ; « starttls » = StartTLS ; « non » = liaison en clair, sur décision
    de la DSI et jusqu'à une date de fin ; toute autre valeur = None (réglage fautif : la fonction reste fermée)."""
    valeur = (settings.SENIORS_LDAP_TLS or "").strip().lower()
    if valeur in ("", "oui"):
        return LDAPS
    if valeur == STARTTLS:
        return STARTTLS
    if valeur == "non":
        return EN_CLAIR
    return None


def est_en_clair():
    """Vrai si la connexion par l'annuaire est réglée SANS chiffrement (SENIORS_LDAP_TLS=non). Ne lève jamais."""
    try:
        return bool(adresses()) and _choix_chiffrement() == EN_CLAIR
    except Exception:  # noqa: BLE001
        return False


def fin_en_clair():
    """Dernier jour où la liaison en clair est permise (SENIORS_LDAP_EN_CLAIR_JUSQUAU, AAAA-MM-JJ), ou None si la date
    manque ou n'est pas lisible. Ne lève jamais."""
    try:
        return dt.date.fromisoformat((settings.SENIORS_LDAP_EN_CLAIR_JUSQUAU or "").strip())
    except (TypeError, ValueError):
        return None


def _jour(date):
    return date.strftime("%d/%m/%Y")


def _probleme_en_clair():
    """Pourquoi la liaison en clair n'est pas (ou plus) permise, ou "" : date de fin manquante, illisible, dépassée,
    ou plus de trois mois après aujourd'hui."""
    from core import timeutils

    brute = (settings.SENIORS_LDAP_EN_CLAIR_JUSQUAU or "").strip()
    if not brute:
        return ("SENIORS_LDAP_EN_CLAIR_JUSQUAU manquant : la liaison sans chiffrement exige une date de fin "
                "(AAAA-MM-JJ, trois mois au plus) ; mieux, passez en StartTLS ou en LDAPS")
    fin = fin_en_clair()
    if fin is None:
        return "SENIORS_LDAP_EN_CLAIR_JUSQUAU doit être une date écrite AAAA-MM-JJ (ex. 2027-03-31)"
    aujourdhui = timeutils.today()
    if fin < aujourdhui:
        return (f"liaison sans chiffrement permise jusqu'au {_jour(fin)} seulement : date dépassée, connexion par "
                "l'annuaire fermée ; passez en StartTLS ou en LDAPS (./deploy/regler-annuaire.sh)")
    limite = aujourdhui + dt.timedelta(days=EN_CLAIR_JOURS_MAX)
    if fin > limite:
        return (f"SENIORS_LDAP_EN_CLAIR_JUSQUAU : trois mois au plus (le {_jour(limite)} au plus tard) ; la liaison "
                "sans chiffrement doit rester limitée dans le temps")
    return ""


def en_clair_ferme():
    """Vrai si la liaison en clair est réglée mais n'est pas (ou plus) permise : date de fin manquante, dépassée…
    Rappel aux administrateurs (page d'accueil de l'administration). Ne lève jamais."""
    try:
        return est_en_clair() and bool(_probleme_en_clair())
    except Exception:  # noqa: BLE001
        return False


def problemes_config():
    """Liste des réglages fautifs (vide si tout va bien)."""
    problemes = []
    uris = adresses()
    if not uris:
        return ["SENIORS_LDAP_URI vide"]
    mode = _choix_chiffrement()
    if mode is None:
        problemes.append("SENIORS_LDAP_TLS doit rester vide (LDAPS), valoir starttls (StartTLS) ou non (liaison en "
                         "clair)")
    elif mode == LDAPS and not all(uri.lower().startswith("ldaps://") for uri in uris):
        problemes.append(
            "SENIORS_LDAP_URI doit commencer par ldaps:// (liaison chiffrée obligatoire ; adresses ldap:// avec "
            "SENIORS_LDAP_TLS=starttls pour StartTLS, ou SENIORS_LDAP_TLS=non pour une liaison en clair décidée par "
            "la DSI)"
        )
    elif mode == STARTTLS and not all(uri.lower().startswith("ldap://") for uri in uris):
        problemes.append(
            "SENIORS_LDAP_TLS=starttls va avec des adresses ldap://nom:389, jamais ldaps:// : pour LDAPS, laissez "
            "SENIORS_LDAP_TLS vide"
        )
    elif mode == EN_CLAIR and not all(uri.lower().startswith("ldap://") for uri in uris):
        problemes.append(
            "SENIORS_LDAP_TLS=non va avec des adresses ldap://nom:389, jamais ldaps:// : pour une liaison chiffrée, "
            "laissez SENIORS_LDAP_TLS vide"
        )
    if mode == EN_CLAIR:
        probleme = _probleme_en_clair()
        if probleme:
            problemes.append(probleme)
    if not settings.SENIORS_LDAP_BASE_DN:
        problemes.append("SENIORS_LDAP_BASE_DN manquant")
    elif _caracteres_de_controle(settings.SENIORS_LDAP_BASE_DN):
        problemes.append("SENIORS_LDAP_BASE_DN contient un caractère de contrôle")
    if not settings.SENIORS_LDAP_BIND_DN or not settings.SENIORS_LDAP_BIND_PASSWORD:
        problemes.append("compte de service (SENIORS_LDAP_BIND_DN et SENIORS_LDAP_BIND_PASSWORD) manquant")
    elif _caracteres_de_controle(settings.SENIORS_LDAP_BIND_DN):
        problemes.append("SENIORS_LDAP_BIND_DN contient un caractère de contrôle")
    if not _filtre_bien_forme(_filtre_utilisateurs()):
        problemes.append(
            "SENIORS_LDAP_USER_FILTER : filtres entre parenthèses, parenthèses équilibrées, rien entre deux filtres "
            "(une parenthèse dans un nom de groupe s'écrit \\28 ou \\29)"
        )
    attribut = settings.SENIORS_LDAP_LOGIN_ATTRIBUTE or ATTRIBUT_DEFAUT
    if attribut not in ATTRIBUTS_CONNEXION:
        problemes.append("SENIORS_LDAP_LOGIN_ATTRIBUTE doit valoir mail ou userPrincipalName")
    ca = settings.SENIORS_LDAP_CA_FILE
    if ca and mode in (LDAPS, STARTTLS) and not Path(ca).is_file():
        problemes.append("SENIORS_LDAP_CA_FILE introuvable")
    return problemes


def _caracteres_de_controle(texte):
    return any(unicodedata.category(c) == "Cc" for c in texte)


def _filtre_utilisateurs():
    return (settings.SENIORS_LDAP_USER_FILTER or "").strip() or FILTRE_DEFAUT


def _filtre_bien_forme(texte):
    """Un ou plusieurs filtres entre parenthèses, à la suite (ils sont réunis par « & » à la recherche), parenthèses
    équilibrées, sans caractère de contrôle. La syntaxe fine est vérifiée par ldap3 à chaque recherche et par la
    commande tester_annuaire (recherche d'essai)."""
    if _caracteres_de_controle(texte) or not (texte.startswith("(") and texte.endswith(")")):
        return False
    profondeur = 0
    for caractere in texte:
        if caractere == "(":
            profondeur += 1
        elif caractere == ")":
            profondeur -= 1
            if profondeur < 0:
                return False
        elif profondeur == 0:
            return False  # texte entre deux filtres
    return profondeur == 0


def est_active():
    return bool(adresses()) and not problemes_config()


def _ldap3():
    """ldap3, chargée au premier échange. Son journal interne écrit les échanges, mots de passe compris : ce module
    ne l'allume jamais ; si quelqu'un d'autre l'a fait, rien n'est envoyé (refus : annuaire indisponible)."""
    import ldap3
    import ldap3.utils.log

    if ldap3.utils.log.get_library_log_detail_level() != ldap3.utils.log.OFF:
        raise RuntimeError("journal interne de ldap3 allumé")
    return ldap3


def _serveur(uri):
    ldap3 = _ldap3()
    mode = _choix_chiffrement()
    # Aucune référence vers un autre serveur n'est suivie (allowed_referral_hosts vide).
    if mode == EN_CLAIR:
        # SENIORS_LDAP_TLS=non (décision de la DSI, jusqu'à la date de fin) : ni LDAPS ni StartTLS, aucun certificat.
        return ldap3.Server(
            uri, use_ssl=False, connect_timeout=DELAI, get_info=ldap3.NONE, allowed_referral_hosts=[]
        )
    tls = ldap3.Tls(
        validate=ssl.CERT_REQUIRED,
        version=ssl.PROTOCOL_TLS_CLIENT,
        ca_certs_file=settings.SENIORS_LDAP_CA_FILE or None,
        sni=_hote(uri),
    )
    # LDAPS : chiffré dès l'ouverture. StartTLS : ouvert en clair, chiffré par _lier avant tout envoi.
    return ldap3.Server(
        uri, use_ssl=mode == LDAPS, tls=tls, connect_timeout=DELAI, get_info=ldap3.NONE, allowed_referral_hosts=[]
    )


def _lier(connexion, avant_envoi=None):
    """Liaison (bind) d'une connexion de _connexion. La connexion est d'abord ouverte (poignée de main TLS en LDAPS) ;
    en StartTLS, elle passe ensuite en chiffré (certificat et nom du serveur vérifiés) : si l'annuaire refuse ou si le
    certificat n'est pas reconnu, exception (comme un serveur injoignable) et ni nom ni mot de passe ne sont envoyés.
    Jamais de repli en clair. `avant_envoi()` est appelé juste avant l'envoi du nom et du mot de passe : à partir de
    là, tout échec compte (le mot de passe a pu partir)."""
    try:
        connexion.open(read_server_info=False)
        if _choix_chiffrement() == STARTTLS:
            if not connexion.start_tls(read_server_info=False) or not connexion.tls_started:
                raise ConnectionError("StartTLS refusé par l'annuaire")
        # bind() rouvrirait (en clair en StartTLS) une connexion fermée : jamais.
        if connexion.closed:
            raise ConnectionError("connexion à l'annuaire fermée avant la liaison")
    except Exception:
        try:
            connexion.unbind()
        except Exception:  # noqa: BLE001, S110 — fermeture : rien à faire de plus
            pass
        raise
    if avant_envoi is not None:
        avant_envoi()
    return connexion.bind()


class _Essai:
    """Où en est la vérification d'un mot de passe : `envoye` dès qu'il a pu quitter l'application."""

    envoye = False


@sensitive_variables("secrets")
def _sur_le_premier_qui_repond(operation, essai=None, operation_nom="recherche", secrets=()):
    """operation(serveur) sur le premier serveur qui répond ; le suivant seulement si le réseau ou le certificat fait
    défaut (exception) AVANT l'envoi d'un mot de passe d'agent. Une réponse de l'annuaire, même un refus, est
    définitive ; une coupure après l'envoi aussi (comme Rendevo : le serveur de secours ne recevrait le mot de passe
    qu'une seconde fois, et l'essai compterait double dans l'annuaire). Dernière exception relancée.
    Chaque serveur qui ne répond pas laisse sa cause dans le journal du serveur (mots de passe masqués)."""
    erreur = None
    for uri in adresses():
        try:
            return operation(_serveur(uri))
        except Exception as probleme:  # noqa: BLE001 — réseau, TLS : serveur suivant
            erreur = probleme
            noter_panne(
                "annuaire", f"{operation_nom}, serveur {_hote(uri) or '?'}", probleme,
                secrets=(settings.SENIORS_LDAP_BIND_PASSWORD, *secrets),
            )
            if essai is not None and essai.envoye:
                break
    raise erreur or ConnectionError("aucun serveur d'annuaire")


def _strategie():
    import ldap3

    return ldap3.SYNC


def _echapper(valeur):
    from ldap3.utils.conv import escape_filter_chars

    return escape_filter_chars(valeur)


@sensitive_variables("mot_de_passe")
def _connexion(serveur, utilisateur, mot_de_passe, delai=DELAI):
    ldap3 = _ldap3()
    return ldap3.Connection(
        serveur,
        user=utilisateur,
        password=mot_de_passe,
        client_strategy=_strategie(),
        receive_timeout=delai,
        auto_referrals=False,
        raise_exceptions=False,
        read_only=True,
        check_names=False,
    )


def _identifiant(entree):
    """objectGUID (16 octets, ordre « petit-boutiste » de Microsoft) ou entryUUID (texte) → texte normalisé."""
    for attribut in ATTRIBUTS_IDENTIFIANT:
        if attribut in entree.entry_attributes:
            brutes = entree[attribut].raw_values
            if not brutes or not brutes[0]:
                continue
            brut = brutes[0]
            if isinstance(brut, bytes) and len(brut) == 16:
                return str(uuid.UUID(bytes_le=brut))
            texte = brut.decode("utf-8", "replace") if isinstance(brut, bytes) else str(brut)
            return texte.strip().strip("{}").lower()
    return ""


def _nom_affiche(texte):
    """Nom montré à l'administrateur au rattachement : sans caractère de contrôle ni de mise en forme invisible
    (inversion du sens d'écriture, espace sans largeur), espaces regroupés, 100 caractères au plus."""
    propre = "".join(c for c in texte if not unicodedata.category(c).startswith("C"))
    return " ".join(propre.split())[:100]


def _nom_serveur(serveur):
    return str(getattr(serveur, "host", "") or "?")[:100]


def _noter_refus(serveur, operation, connexion):
    """Liaison refusée par l'annuaire : code et description de sa réponse dans le journal du serveur (jamais de mot
    de passe : la réponse de l'annuaire n'en contient pas)."""
    reponse = connexion.result if isinstance(connexion.result, dict) else {}
    noter_panne(
        "annuaire", f"{operation}, serveur {_nom_serveur(serveur)}",
        detail=f"liaison refusée, code {reponse.get('result')!r} ({str(reponse.get('description', ''))[:60]})",
    )


def _chercher(serveur, login):
    """(Resultat, dn) — recherche par le compte de service. Les alias ne sont jamais suivis."""
    import ldap3

    service = _connexion(serveur, settings.SENIORS_LDAP_BIND_DN, settings.SENIORS_LDAP_BIND_PASSWORD)
    if not _lier(service):
        # Mot de passe du compte de service expiré ou changé (code 49), compte désactivé… : la page dit seulement
        # que l'annuaire ne répond pas.
        _noter_refus(serveur, "compte de service", service)
        return Resultat(MAL_CONFIGURE), None
    try:
        attribut = settings.SENIORS_LDAP_LOGIN_ATTRIBUTE or ATTRIBUT_DEFAUT
        filtre_base = _filtre_utilisateurs()
        filtre = f"(&{filtre_base}({attribut}={_echapper(login)}))"
        service.search(
            settings.SENIORS_LDAP_BASE_DN,
            filtre,
            dereference_aliases=ldap3.DEREF_NEVER,
            attributes=[*ATTRIBUTS_IDENTIFIANT, "displayName", "cn"],
            size_limit=2,
            time_limit=DELAI,
        )
        entrees = list(service.entries)
    finally:
        service.unbind()
    if not entrees:
        return Resultat(INTROUVABLE), None
    if len(entrees) > 1:
        return Resultat(AMBIGU), None
    entree = entrees[0]
    identifiant = _identifiant(entree)
    if not identifiant:
        noter_panne("annuaire", f"recherche, serveur {_nom_serveur(serveur)}", etat="mal configuré",
                    detail="entrée sans identifiant objectGUID ni entryUUID")
        return Resultat(MAL_CONFIGURE), None
    nom = ""
    for attribut in ("displayName", "cn"):
        brutes = entree[attribut].raw_values if attribut in entree.entry_attributes else []
        if brutes and brutes[0]:
            # Valeur telle que reçue (octets UTF-8) : indépendante de la description des attributs par l'annuaire.
            brut = brutes[0]
            nom = _nom_affiche(brut.decode("utf-8", "replace") if isinstance(brut, bytes) else str(brut))
            if nom:
                break
    return Resultat(TROUVE, identifiant, nom), entree.entry_dn


def rechercher(login):
    """Rattachement d'un compte par l'administrateur : l'entrée existe-t-elle, et quel est son identifiant ?"""
    if not est_active():
        return Resultat(MAL_CONFIGURE)
    try:
        resultat, _dn = _sur_le_premier_qui_repond(lambda serveur: _chercher(serveur, login))
        return resultat
    except Exception:  # noqa: BLE001 — réseau, TLS, réponse inattendue : refus, jamais d'exception
        return Resultat(INDISPONIBLE)


@sensitive_variables("mot_de_passe")
def mot_de_passe_impossible(mot_de_passe):
    """Vrai pour un mot de passe vide (jamais de liaison anonyme), fait seulement d'espaces ou contenant le caractère
    nul : il n'est jamais envoyé à l'annuaire. La page de connexion le refuse dès le début
    (accounts.services.verifier_mot_de_passe) ; authentifier le refuse encore, par précaution."""
    return not isinstance(mot_de_passe, str) or not mot_de_passe.strip() or "\x00" in mot_de_passe


@sensitive_variables("mot_de_passe")
def authentifier(login, mot_de_passe, identifiant_attendu):
    """Vérifie le mot de passe d'annuaire d'un agent rattaché (identifiant épinglé `identifiant_attendu`).
    `compte` du résultat : le mot de passe a pu partir sans être accepté (voir Resultat)."""
    if mot_de_passe_impossible(mot_de_passe):
        return Resultat(MAUVAIS_MOT_DE_PASSE)
    if not est_active():
        return Resultat(MAL_CONFIGURE)
    essai = _Essai()

    def envoi():
        essai.envoye = True

    @sensitive_variables("mot_de_passe")
    def sur(serveur):
        # Recherche et vérification du mot de passe sur le MÊME serveur.
        trouve, dn = _chercher(serveur, login)
        if trouve.statut != TROUVE:
            return trouve
        if not identifiant_attendu or trouve.identifiant != identifiant_attendu.strip("{}").lower():
            return Resultat(IDENTITE_DIFFERENTE)
        agent = _connexion(serveur, dn, mot_de_passe)
        if _lier(agent, avant_envoi=envoi):
            agent.unbind()
            return Resultat(OK, trouve.identifiant, trouve.nom)
        if (agent.result or {}).get("result") == 49:
            return Resultat(MAUVAIS_MOT_DE_PASSE, compte=True)
        _noter_refus(serveur, "vérification du mot de passe", agent)
        return Resultat(INDISPONIBLE, compte=True)

    try:
        return _sur_le_premier_qui_repond(sur, essai, "vérification du mot de passe", secrets=(mot_de_passe,))
    except Exception:  # noqa: BLE001
        return Resultat(INDISPONIBLE, compte=essai.envoye)


# --- Diagnostic -----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Etape:
    reussi: bool
    libelle: str
    conseil: str = ""
    # Étape réussie mais à signaler (liaison en clair) : affichée « [ATTENTION] », sans faire échouer le contrôle.
    avertissement: bool = False


AVERTISSEMENT_EN_CLAIR = (
    "Le mot de passe du compte de service, et celui de chaque agent qui se connecte (son mot de passe Windows), "
    "circulent EN CLAIR entre ce serveur et l'annuaire. Passez dès que possible en StartTLS (port 389, certificat "
    "vérifié) ou en LDAPS (port 636) : ./deploy/regler-annuaire.sh."
)


def avertissement_en_clair():
    """Texte de l'avertissement affiché à chaque contrôle d'une liaison en clair, avec sa date de fin."""
    fin = fin_en_clair()
    if fin is None:
        return AVERTISSEMENT_EN_CLAIR
    return (f"{AVERTISSEMENT_EN_CLAIR} Le {_jour(fin)} au soir, la connexion par l'annuaire sera coupée si rien n'a "
            "changé.")


def groupe_du_filtre(filtre):
    """Nom complet (DN) du groupe exigé par le filtre (« memberOf=… », sous-groupes compris ou non), ou ""."""
    trouve = re.search(r"\(memberOf(?::[0-9.]+:)?=((?:[^()\\]|\\[0-9A-Fa-f]{2})+)\)", filtre or "")
    if not trouve:
        return ""
    morceaux = re.split(r"(\\[0-9A-Fa-f]{2})", trouve.group(1))
    brut = b"".join(
        bytes([int(m[1:], 16)]) if re.fullmatch(r"\\[0-9A-Fa-f]{2}", m) else m.encode("utf-8") for m in morceaux
    )
    return brut.decode("utf-8", "replace")


def _echec_connexion(erreur):
    """Étape en échec, en clair, pour une connexion impossible (réseau, certificat, StartTLS refusé)."""
    texte = str(erreur).lower()
    mode = _choix_chiffrement()
    if mode == EN_CLAIR:
        if "timed out" in texte or "timeout" in texte:
            return Etape(False, "L'annuaire ne répond pas (délai dépassé)",
                         "Vérifiez le port (389 en général, liaison sans chiffrement) et que le pare-feu laisse ce "
                         "serveur joindre l'annuaire.")
        if "refused" in texte:
            return Etape(False, "Connexion refusée par le serveur de l'annuaire",
                         "Le serveur ne répond pas sur ce port : vérifiez le port (389 en général, liaison sans "
                         "chiffrement).")
    port, liaison = ("389", "StartTLS") if mode == STARTTLS else ("636", "LDAPS")
    if mode == STARTTLS and ("starttls" in texte or "start tls" in texte):
        return Etape(False, "L'annuaire refuse de chiffrer la liaison (StartTLS)",
                     "Le serveur de l'annuaire doit avoir un certificat installé pour accepter StartTLS : voyez avec "
                     "la DSI, ou passez en LDAPS (port 636). Rien n'a été envoyé en clair.")
    if "doesn't match" in texte or "does not match" in texte or "hostname mismatch" in texte:
        return Etape(False, "Le nom du serveur ne correspond pas au certificat de l'annuaire",
                     "Indiquez le nom complet du serveur tel qu'il figure dans son certificat (ex. "
                     "dc01.montlucon.local), et non son adresse IP.")
    if "certificate" in texte or "certificat" in texte or "ssl" in texte or "tls" in texte:
        return Etape(False, "Certificat de l'annuaire non reconnu",
                     "Le fichier du certificat de l'autorité (SENIORS_LDAP_CA_FILE) doit être celui de l'autorité qui "
                     f"a signé le certificat de l'annuaire : demandez-le à la DSI. Vérifiez aussi que {liaison} est "
                     "bien activé sur ce port.")
    if "timed out" in texte or "timeout" in texte:
        return Etape(False, "L'annuaire ne répond pas (délai dépassé)",
                     f"Vérifiez le port ({port} en général) et que le pare-feu laisse ce serveur joindre l'annuaire.")
    inconnu = ("not known", "getaddrinfo", "nodename", "no address", "invalid server address")
    if any(signe in texte for signe in inconnu):
        return Etape(False, "Nom du serveur de l'annuaire inconnu",
                     "Vérifiez l'orthographe, ou demandez à la DSI le nom exact du serveur ; ce serveur-ci doit "
                     "utiliser le DNS de la collectivité pour le trouver.")
    if "refused" in texte:
        return Etape(False, "Connexion refusée par le serveur de l'annuaire",
                     f"Le serveur ne répond pas sur ce port : vérifiez le port ({port} en général) et que {liaison} "
                     "est activé.")
    return Etape(False, f"Annuaire injoignable ({type(erreur).__name__})",
                 "Vérifiez le nom du serveur, le port et le pare-feu. Détail : " + str(erreur)[:200])


def _controles(serveur, service, adresse):
    """Endroit où chercher, groupe, comptes concernés et, si elle est donnée, l'adresse d'un agent."""
    import ldap3

    base = settings.SENIORS_LDAP_BASE_DN
    service.search(base, "(objectClass=*)", search_scope=ldap3.BASE, attributes=[], time_limit=DELAI_DIAGNOSTIC,
                   dereference_aliases=ldap3.DEREF_NEVER)
    if not service.entries:
        yield Etape(False, f"Endroit où chercher introuvable : {base}",
                    "Vérifiez SENIORS_LDAP_BASE_DN (nom complet, ex. OU=Agents,DC=montlucon,DC=local).")
        return
    yield Etape(True, f"Endroit où chercher trouvé : {base}")
    filtre = _filtre_utilisateurs()
    groupe = groupe_du_filtre(filtre)
    if groupe:
        service.search(groupe, "(objectClass=*)", search_scope=ldap3.BASE, attributes=[],
                       time_limit=DELAI_DIAGNOSTIC, dereference_aliases=ldap3.DEREF_NEVER)
        if not service.entries:
            yield Etape(False, f"Groupe introuvable : {groupe}",
                        "Vérifiez le nom complet du groupe (propriétés du groupe dans l'annuaire, onglet « Éditeur "
                        "d'attributs », distinguishedName).")
            return
        yield Etape(True, f"Groupe trouvé : {groupe}")
    service.search(base, filtre, attributes=[], size_limit=LIMITE_DECOMPTE, time_limit=DELAI_DIAGNOSTIC,
                   dereference_aliases=ldap3.DEREF_NEVER)
    nombre = len(service.entries)
    if not nombre:
        yield Etape(False, "Aucun compte ne peut être rattaché avec ces réglages",
                    "Le groupe a-t-il des membres actifs ? Sont-ils bien rangés sous l'endroit où chercher ?")
        return
    environ = "au moins " if nombre >= LIMITE_DECOMPTE else ""
    yield Etape(True, f"{environ}{nombre} compte(s) de l'annuaire peuvent être rattachés par l'administrateur")
    if not adresse:
        return
    attribut = settings.SENIORS_LDAP_LOGIN_ATTRIBUTE or ATTRIBUT_DEFAUT
    resultat, _dn = _chercher(serveur, adresse)
    if resultat.statut == TROUVE:
        yield Etape(True, f"{adresse} trouvée dans l'annuaire : {resultat.nom or '(sans nom affiché)'}")
    elif resultat.statut == INTROUVABLE:
        yield Etape(False, f"{adresse} introuvable avec ces réglages",
                    f"L'adresse doit figurer dans « {attribut} » du compte, et le compte doit être actif, rangé sous "
                    "l'endroit où chercher et membre du groupe.")
    elif resultat.statut == AMBIGU:
        yield Etape(False, f"Plusieurs comptes de l'annuaire ont l'adresse {adresse}",
                    "Voyez avec la DSI : une adresse ne doit désigner qu'un seul compte.")
    else:
        yield Etape(False, f"Le compte de {adresse} n'a pas d'identifiant permanent (objectGUID ou entryUUID)",
                    "Voyez avec la DSI : l'application s'appuie sur cet identifiant pour reconnaître le compte.")


def _refus_du_compte_de_service(service):
    code = (service.result or {}).get("result")
    if code == 49:
        return Etape(False, "Compte de service refusé par l'annuaire",
                     "Vérifiez son nom (SENIORS_LDAP_BIND_DN) et son mot de passe : compte actif, mot de passe ni "
                     "expiré ni à changer.")
    if code == 8 and _choix_chiffrement() == EN_CLAIR:
        return Etape(False, "L'annuaire refuse la liaison sans chiffrement (code 8)",
                     "Le serveur de l'annuaire exige une connexion signée ou chiffrée (stratégie « exigences de "
                     "signature du serveur LDAP » de la DSI). Il faut alors un certificat valable sur l'annuaire, et "
                     "StartTLS (SENIORS_LDAP_TLS=starttls) ou LDAPS (adresses ldaps://, SENIORS_LDAP_TLS vide).")
    return Etape(False, f"Connexion du compte de service impossible (code {code})",
                 "Voyez avec la DSI ; détail : " + str((service.result or {}).get("description", "")))


def diagnostic(adresse=""):
    """Contrôle pas à pas de la connexion à l'annuaire : liste d'`Etape`. Ne lève jamais d'exception.

    Chaque serveur (le premier et ceux de secours) est essayé ; les contrôles suivants se font sur le premier qui
    répond."""
    problemes = problemes_config()
    if problemes:
        return [Etape(False, "Réglages de l'annuaire incomplets", " ; ".join(problemes) + ".")]
    uris = adresses()
    plusieurs = len(uris) > 1
    mode = _choix_chiffrement()
    etapes = [Etape(True, f"Réglages complets ({', '.join(uris)})")]
    if mode == EN_CLAIR:
        etapes.append(Etape(True, f"Liaison SANS chiffrement jusqu'au {_jour(fin_en_clair())} (SENIORS_LDAP_TLS=non, "
                                  "décision de la DSI)", avertissement_en_clair(), avertissement=True))
    etablie = "connexion chiffrée établie, certificat de l'annuaire reconnu"
    if mode == STARTTLS:
        etablie = "connexion chiffrée par StartTLS établie, certificat de l'annuaire reconnu"
    elif mode == EN_CLAIR:
        etablie = "connexion établie SANS chiffrement"
    serveur = service = None
    for uri in uris:
        prefixe = f"{_hote(uri)} : " if plusieurs else ""
        try:
            essai_serveur = _serveur(uri)
            essai = _connexion(essai_serveur, settings.SENIORS_LDAP_BIND_DN, settings.SENIORS_LDAP_BIND_PASSWORD,
                               delai=DELAI_DIAGNOSTIC)
            lie = _lier(essai)
        except Exception as erreur:  # noqa: BLE001 — réseau, certificat : expliqué en clair
            echec = _echec_connexion(erreur)
            etapes.append(Etape(False, prefixe + echec.libelle, echec.conseil))
            continue
        if not lie:
            # Le même compte sert pour tous les serveurs : inutile d'essayer les suivants.
            etapes.append(_refus_du_compte_de_service(essai))
            return etapes
        if plusieurs:
            etapes.append(Etape(True, prefixe + etablie))
        else:
            etapes.append(Etape(True, etablie[0].upper() + etablie[1:]))
        if service is None:
            serveur, service = essai_serveur, essai
        else:
            essai.unbind()
    if service is None:
        return etapes
    etapes.append(Etape(True, f"Compte de service accepté ({settings.SENIORS_LDAP_BIND_DN})"))
    try:
        etapes.extend(_controles(serveur, service, adresse.strip()))
    except Exception:  # noqa: BLE001
        etapes.append(Etape(False, "L'annuaire a cessé de répondre pendant le contrôle", "Réessayez dans un instant."))
    finally:
        try:
            service.unbind()
        except Exception:  # noqa: BLE001, S110 — fermeture : rien à faire de plus
            pass
    return etapes
