"""Adresses de sites autorisées dans les textes envoyés aux participants (audit du 21 décembre 2026, DRO-03).

Les e-mails aux participants partent de l'adresse officielle du service, et la page « Vos données personnelles » est
publique : un texte modifié ne doit pas pouvoir y glisser un lien vers un site piégé. Seuls les sites des domaines
autorisés sont acceptés :

- cnil.fr (cité par le texte d'information) et l'adresse de l'application elle-même (SENIORS_SITE_URL) ;
- les domaines réglés par l'administrateur dans « Régler les paramètres » (domaine de la mairie…), sous-domaines
  compris.

Une adresse est repérée sous toutes ses formes courantes : avec un protocole (« https://… », « ftp://… »), commençant
par « www. », ou nom de domaine seul suivi d'un chemin (« site.com/page ») ou d'une terminaison courante
(« site.com »). Les adresses e-mail ne sont pas des sites. Une adresse dont l'hôte est ambigu (identifiant avant
« @ », barre oblique inversée, caractères inattendus) est refusée.
"""

import re
from urllib.parse import urlsplit

from django.conf import settings

DOMAINES_TOUJOURS = ("cnil.fr",)

# Terminaisons qu'une messagerie transforme d'elle-même en lien, même sans « www. » ni protocole.
TERMINAISONS = frozenset("""
    fr com net org info biz eu be ch lu de uk us ca io co me ly ru cn tk ml ga cf gq xyz top site online app link
    click shop store club live pro space website tech fun icu vip gl gd to tv cc ws im sh la gs es it nl pt pl re mc
    ma tn dz sn ci cm nc pf gp mq yt pm wf bzh paris alsace corsica page dev cloud help support email news
""".split())

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Protocole explicite : tout ce qui suit jusqu'à un blanc.
_AVEC_PROTOCOLE = re.compile(r"(?<![\w.+-])[a-z][a-z0-9+.-]{1,15}://[^\s<>\"]*", re.IGNORECASE)
# Nom de domaine sans protocole (« www.site.fr », « site.com/page »), avec son éventuelle suite.
_SANS_PROTOCOLE = re.compile(
    r"(?<![\w@./:-])(?P<hote>(?:[\w-]+\.)+(?P<fin>[^\W\d_]{2,63}))(?![\w-])(?P<suite>[/:?#][^\s<>\"]*)?",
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


def _hote_avec_protocole(adresse):
    """Hôte d'une adresse « protocole://… », ou None si l'hôte est ambigu (refusé)."""
    reste = adresse.split("://", 1)[1]
    autorite = re.split(r"[/?#]", reste, maxsplit=1)[0]
    if "@" in autorite or "\\" in autorite or "%" in autorite:
        return None  # « https://site-officiel@site-piege », « \\ » lu comme « / » par les navigateurs
    hote = autorite.rsplit(":", 1)[0] if re.search(r":\d*$", autorite) else autorite
    hote = hote.rstrip(PONCTUATION_FINALE)
    return hote if _HOTE_VALIDE.fullmatch(hote) else None


def adresses(texte):
    """Adresses de sites trouvées dans le texte : liste de (adresse telle qu'écrite, hôte ou None si ambigu)."""
    texte = _EMAIL.sub(lambda m: " " * len(m.group()), texte or "")
    trouvees, masque = [], list(texte)
    for m in _AVEC_PROTOCOLE.finditer(texte):
        adresse = m.group().rstrip(PONCTUATION_FINALE)
        trouvees.append((adresse, _hote_avec_protocole(m.group())))
        masque[m.start():m.end()] = " " * (m.end() - m.start())
    texte = "".join(masque)
    for m in _SANS_PROTOCOLE.finditer(texte):
        hote = m["hote"]
        if not (hote.lower().startswith("www.") or m["suite"] or m["fin"].lower() in TERMINAISONS):
            continue  # « M.Dupont », « séance.Merci » : pas une adresse
        suite = m["suite"] or ""
        if "\\" in suite.split("/", 1)[0] or suite.startswith("@"):
            trouvees.append((m.group(), None))
            continue
        trouvees.append(((hote + suite).rstrip(PONCTUATION_FINALE), hote))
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
