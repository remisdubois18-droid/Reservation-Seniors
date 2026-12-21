"""Adresses de sites autorisées dans les textes envoyés aux participants (audit du 21 décembre 2026, DRO-03).

Les e-mails aux participants partent de l'adresse officielle du service, et la page « Vos données personnelles » est
publique : un texte modifié ne doit pas pouvoir y glisser un lien vers un site piégé. Seuls les sites des domaines
autorisés sont acceptés :

- cnil.fr (cité par le texte d'information) et l'adresse de l'application elle-même (SENIORS_SITE_URL) ;
- les domaines réglés par l'administrateur dans « Régler les paramètres » (domaine de la mairie…), sous-domaines
  compris.

Une adresse est repérée sous toutes ses formes courantes, même collée à un autre signe : avec un protocole
(« https://… », « ftp://… »), commençant par « www. », ou nom de domaine seul suivi d'un chemin (« site.com/page »)
ou d'une terminaison courante (« site.com »). Les adresses e-mail ne sont pas des sites. Une adresse dont l'hôte est
ambigu (identifiant avant « @ », barre oblique inversée, caractères codés ou inattendus) est refusée.
"""

import re
from urllib.parse import urlsplit

from django.conf import settings

DOMAINES_TOUJOURS = ("cnil.fr",)

# Terminaisons qu'une messagerie transforme d'elle-même en lien, même sans « www. » ni protocole. Les terminaisons qui
# sont aussi des mots courts du français (de, la, me, es…) n'y sont pas : « Av.de la Gare » n'est pas une adresse.
TERMINAISONS = frozenset("""
    fr com net org info biz eu be ch uk us io co ly ru cn tk ml ga cf gq xyz top site online app link click shop
    store club live space website tech icu vip tv cc bzh paris cloud dev
""".split())

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Protocole explicite (« https:// », « ftp:// »…), où qu'il soit, même collé à un autre signe : tout ce qui suit jusqu'à
# un blanc.
_AVEC_PROTOCOLE = re.compile(r"[\w+.-]*://[^\s<>\"]*", re.IGNORECASE)
# Nom de domaine sans protocole (« www.site.fr », « site.com/page »), avec son éventuelle suite ; pas la partie d'une
# adresse e-mail qui suit « @ ».
_SANS_PROTOCOLE = re.compile(
    r"(?<![\w@-])(?P<hote>(?:[\w-]+\.)+(?P<fin>[^\W\d_]{2,63}))(?![\w-])(?P<suite>[/:?#@\\][^\s<>\"]*)?",
    re.IGNORECASE,
)
_HOTE_VALIDE = re.compile(r"[\w-]+(?:\.[\w-]+)+")
PONCTUATION_FINALE = ".,;:!?»)]}'\""


def normaliser_domaine(ligne):
    """« https://www.Mairie.fr/page » → « www.mairie.fr » ; "" si la ligne n'est pas un nom de domaine."""
    ligne = ligne.strip().lower()
    if not ligne:
        return ""
    if "://" not in ligne:
        ligne = "//" + ligne
    try:
        hote = urlsplit(ligne).hostname or ""
    except ValueError:
        return ""
    hote = hote.strip(".")
    return hote if _HOTE_VALIDE.fullmatch(hote) else ""


def domaines_regles(texte):
    """Domaines de la liste réglée (un par ligne), normalisés, sans doublon."""
    domaines = []
    for ligne in (texte or "").replace(",", "\n").replace(";", "\n").splitlines():
        domaine = normaliser_domaine(ligne)
        if domaine and domaine not in domaines:
            domaines.append(domaine)
    return domaines


def domaine_de_l_application():
    return normaliser_domaine(getattr(settings, "SENIORS_SITE_URL", ""))


def domaines_autorises(parametres=None, regles=None):
    """Tous les domaines autorisés : cnil.fr, l'adresse de l'application et la liste réglée (`regles`, texte de la
    liste à utiliser à la place de celle enregistrée, par exemple pendant l'enregistrement du formulaire)."""
    if regles is None:
        if parametres is None:
            from core.models import Parametres

            parametres = Parametres.charger()
        regles = parametres.domaines_autorises
    domaines = list(DOMAINES_TOUJOURS)
    application = domaine_de_l_application()
    if application:
        domaines.append(application)
    domaines += domaines_regles(regles)
    return tuple(dict.fromkeys(domaines))


def hote_autorise(hote, domaines):
    hote = (hote or "").lower().strip(".")
    if not hote or not _HOTE_VALIDE.fullmatch(hote):
        return False
    return any(hote == d or hote.endswith("." + d) for d in domaines)


def _autorite_ambigue(autorite):
    """« site-officiel@site-piege » (identifiant avant « @ »), « \\ » lu comme « / » par les navigateurs, caractères
    codés : l'hôte réellement ouvert n'est pas celui qu'on lit. Refusé."""
    return any(signe in autorite for signe in "@\\%")


def _hote(autorite):
    """Hôte d'une autorité « hôte[:port] », ou None s'il est ambigu ou mal formé."""
    if _autorite_ambigue(autorite):
        return None
    hote = autorite.rsplit(":", 1)[0] if re.search(r":\d*$", autorite) else autorite
    hote = hote.rstrip(PONCTUATION_FINALE)
    return hote if _HOTE_VALIDE.fullmatch(hote) else None


def _hote_avec_protocole(adresse):
    """Hôte d'une adresse « protocole://… », ou None si l'hôte est ambigu (refusé)."""
    reste = adresse.split("://", 1)[1].rstrip(PONCTUATION_FINALE)
    return _hote(re.split(r"[/?#]", reste, maxsplit=1)[0])


def adresses(texte):
    """Adresses de sites trouvées dans le texte : liste de (adresse telle qu'écrite, hôte ou None si ambigu).

    Le texte est lu tel quel (rien n'est effacé avant) : une adresse e-mail glissée dans une adresse de site
    (« https://cnil.fr:x@site-piege ») ne masque jamais le vrai hôte."""
    texte = texte or ""
    trouvees, masque = [], list(texte)
    for m in _AVEC_PROTOCOLE.finditer(texte):
        if "://" == m.group():
            continue
        adresse = m.group().rstrip(PONCTUATION_FINALE)
        trouvees.append((adresse, _hote_avec_protocole(m.group())))
        masque[m.start():m.end()] = " " * (m.end() - m.start())
    reste = "".join(masque)
    # Parties d'adresses e-mail (« jean.dupont@ », « @mairie.fr ») : ce ne sont pas des sites.
    emails = [(m.start(), m.end()) for m in _EMAIL.finditer(reste)]
    for m in _SANS_PROTOCOLE.finditer(reste):
        if any(debut <= m.start() < fin for debut, fin in emails):
            continue
        hote, suite = m["hote"], m["suite"] or ""
        if not (hote.lower().startswith("www.") or suite or m["fin"].lower() in TERMINAISONS):
            continue  # « M.Dupont », « séance.Merci » : pas une adresse
        autorite = hote + re.split(r"[/?#]", suite, maxsplit=1)[0]
        trouvees.append(((hote + suite).rstrip(PONCTUATION_FINALE), _hote(autorite)))
    return trouvees


def adresses_refusees(texte, domaines):
    """Adresses de sites du texte qui ne sont pas dans les domaines autorisés (dans l'ordre, sans doublon)."""
    refusees = [adresse for adresse, hote in adresses(texte) if hote is None or not hote_autorise(hote, domaines)]
    return list(dict.fromkeys(refusees))


def message_refus(refusees, administrateur=False):
    liste = ", ".join(f"« {adresse} »" for adresse in refusees[:3]) + (" …" if len(refusees) > 3 else "")
    pluriel = len(refusees) > 1
    texte = (f"Adresse{'s' if pluriel else ''} de site non autorisée{'s' if pluriel else ''} : {liste}. Seuls les "
             "sites de cnil.fr, de l’application et des « Domaines autorisés dans les liens » sont acceptés, pour "
             "qu’aucun lien piégé ne parte au nom du service.")
    if administrateur:
        return texte + " Ajoutez le domaine à cette liste (Régler les paramètres) s’il est sûr."
    return texte + " Seul l’administrateur peut ajouter un domaine à cette liste."


def verifier_champs(form, champs, domaines=None, administrateur=False):
    """Refuse, sous chaque champ nommé du formulaire (après son nettoyage), les adresses de sites hors des domaines
    autorisés. Sert aux textes envoyés aux participants et aux noms ou adresses qui y sont repris (activité, lieu,
    site, intervenant, nom du service, motif d'annulation)."""
    if domaines is None:
        domaines = domaines_autorises()
    for champ in champs:
        refusees = adresses_refusees(form.cleaned_data.get(champ) or "", domaines)
        if refusees:
            form.add_error(champ, message_refus(refusees, administrateur))
