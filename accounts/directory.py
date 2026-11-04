"""Annuaire de la collectivité (LDAP / Active Directory) : le SEUL fichier qui parle à l'annuaire.

Conception reprise de Rendevo (accounts/directory.py), en plus court :
- la bibliothèque ldap3 n'est importée qu'ici, au moment d'un échange : fonction désactivée
  (SENIORS_LDAP_URI vide) = ldap3 jamais chargée ;
- aucune lecture ni écriture en base, aucun journal : on reçoit des chaînes, on renvoie un `Resultat`.
  Compter les échecs, verrouiller et journaliser est le travail de accounts/services.py ;
- `rechercher` et `authentifier` ne lèvent JAMAIS d'exception ; tout ce qui n'est pas prévu est un refus ;
- liaison chiffrée obligatoire (ldaps://), certificat vérifié ; jamais de liaison anonyme (mot de passe vide
  refusé avant tout échange) ; l'identifiant épinglé au rattachement (objectGUID / entryUUID) doit être relu
  identique : un compte recréé dans l'annuaire avec la même adresse n'hérite pas des droits ;
- le mot de passe est transmis tel que saisi, sans normalisation.
"""

import ssl
import uuid
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from django.views.decorators.debug import sensitive_variables

DELAI = 3  # secondes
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


@dataclass(frozen=True)
class Resultat:
    statut: str
    identifiant: str = ""
    nom: str = ""


def problemes_config():
    """Liste des réglages fautifs (vide si tout va bien)."""
    problemes = []
    uri = settings.SENIORS_LDAP_URI
    if not uri:
        return ["SENIORS_LDAP_URI vide"]
    if not uri.lower().startswith("ldaps://"):
        problemes.append("SENIORS_LDAP_URI doit commencer par ldaps:// (liaison chiffrée obligatoire)")
    if not settings.SENIORS_LDAP_BASE_DN:
        problemes.append("SENIORS_LDAP_BASE_DN manquant")
    if not settings.SENIORS_LDAP_BIND_DN or not settings.SENIORS_LDAP_BIND_PASSWORD:
        problemes.append("compte de service (SENIORS_LDAP_BIND_DN et SENIORS_LDAP_BIND_PASSWORD) manquant")
    attribut = settings.SENIORS_LDAP_LOGIN_ATTRIBUTE or ATTRIBUT_DEFAUT
    if attribut not in ATTRIBUTS_CONNEXION:
        problemes.append("SENIORS_LDAP_LOGIN_ATTRIBUTE doit valoir mail ou userPrincipalName")
    ca = settings.SENIORS_LDAP_CA_FILE
    if ca and not Path(ca).is_file():
        problemes.append("SENIORS_LDAP_CA_FILE introuvable")
    return problemes


def est_active():
    return bool(settings.SENIORS_LDAP_URI) and not problemes_config()


def _serveur():
    import ldap3

    tls = ldap3.Tls(
        validate=ssl.CERT_REQUIRED,
        version=ssl.PROTOCOL_TLS_CLIENT,
        ca_certs_file=settings.SENIORS_LDAP_CA_FILE or None,
    )
    return ldap3.Server(settings.SENIORS_LDAP_URI, use_ssl=True, tls=tls, connect_timeout=DELAI, get_info=ldap3.NONE)


def _strategie():
    import ldap3

    return ldap3.SYNC


def _echapper(valeur):
    from ldap3.utils.conv import escape_filter_chars

    return escape_filter_chars(valeur)


@sensitive_variables("mot_de_passe")
def _connexion(serveur, utilisateur, mot_de_passe):
    import ldap3

    return ldap3.Connection(
        serveur,
        user=utilisateur,
        password=mot_de_passe,
        client_strategy=_strategie(),
        receive_timeout=DELAI,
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


def _chercher(serveur, login):
    """(Resultat, dn) — recherche par le compte de service."""
    service = _connexion(serveur, settings.SENIORS_LDAP_BIND_DN, settings.SENIORS_LDAP_BIND_PASSWORD)
    if not service.bind():
        return Resultat(MAL_CONFIGURE), None
    try:
        attribut = settings.SENIORS_LDAP_LOGIN_ATTRIBUTE or ATTRIBUT_DEFAUT
        filtre_base = settings.SENIORS_LDAP_USER_FILTER or FILTRE_DEFAUT
        filtre = f"(&{filtre_base}({attribut}={_echapper(login)}))"
        service.search(
            settings.SENIORS_LDAP_BASE_DN,
            filtre,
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
        return Resultat(MAL_CONFIGURE), None
    nom = ""
    for attribut in ("displayName", "cn"):
        if attribut in entree.entry_attributes and entree[attribut].value:
            nom = str(entree[attribut].value)[:100]
            break
    return Resultat(TROUVE, identifiant, nom), entree.entry_dn


def rechercher(login):
    """Rattachement d'un compte par l'administrateur : l'entrée existe-t-elle, et quel est son identifiant ?"""
    if not est_active():
        return Resultat(MAL_CONFIGURE)
    try:
        resultat, _dn = _chercher(_serveur(), login)
        return resultat
    except Exception:  # noqa: BLE001 — réseau, TLS, réponse inattendue : refus, jamais d'exception
        return Resultat(INDISPONIBLE)


@sensitive_variables("mot_de_passe")
def authentifier(login, mot_de_passe, identifiant_attendu):
    """Vérifie le mot de passe d'annuaire d'un agent rattaché (identifiant épinglé `identifiant_attendu`)."""
    if not mot_de_passe:
        return Resultat(MAUVAIS_MOT_DE_PASSE)  # jamais de liaison anonyme
    if not est_active():
        return Resultat(MAL_CONFIGURE)
    try:
        serveur = _serveur()
        trouve, dn = _chercher(serveur, login)
        if trouve.statut != TROUVE:
            return trouve
        if not identifiant_attendu or trouve.identifiant != identifiant_attendu.strip("{}").lower():
            return Resultat(IDENTITE_DIFFERENTE)
        agent = _connexion(serveur, dn, mot_de_passe)
        if agent.bind():
            agent.unbind()
            return Resultat(OK, trouve.identifiant, trouve.nom)
        if (agent.result or {}).get("result") == 49:
            return Resultat(MAUVAIS_MOT_DE_PASSE)
        return Resultat(INDISPONIBLE)
    except Exception:  # noqa: BLE001
        return Resultat(INDISPONIBLE)
