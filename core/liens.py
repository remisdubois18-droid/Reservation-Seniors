"""Adresses de sites autorisées dans les textes envoyés aux participants (audit du 21 décembre 2026, DRO-03).

Les e-mails aux participants partent de l'adresse officielle du service, et la page « Vos données personnelles » est
publique : un texte modifié ne doit pas pouvoir y glisser un lien vers un site piégé. Seuls les sites des domaines
autorisés sont acceptés :

- cnil.fr (cité par le texte d'information) et l'adresse de l'application elle-même (SENIORS_SITE_URL) ;
- les domaines réglés par l'administrateur dans « Régler les paramètres » (domaine de la mairie…), sous-domaines
  compris.

Une adresse est repérée sous toutes ses formes courantes, même collée à un autre signe : avec un protocole
(« https://… », « ftp://… »), commençant par « www. », nom de domaine seul suivi d'un chemin (« site.com/page ») ou
d'une terminaison existante (« site.com »), adresse en chiffres (« 192.0.2.1 »). Les adresses e-mail ne sont pas des
sites : les textes peuvent citer celle d'une association. Une adresse dont l'hôte est ambigu (identifiant avant « @ »,
barre oblique inversée, caractères codés ou inattendus) est refusée.
"""

import re
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings

DOMAINES_TOUJOURS = ("cnil.fr",)

# Terminaisons qu'une messagerie transforme d'elle-même en lien, même sans « www. » ni protocole : toujours une adresse.
TERMINAISONS = frozenset("""
    fr com net org info biz eu be ch uk us io co ly ru cn tk ml ga cf gq xyz top site online app link click shop
    store club live space website tech icu vip tv cc bzh paris cloud dev
""".split())

# Toutes les terminaisons existantes. Certaines sont aussi des mots du français : un oubli d'espace après un point ou
# une abréviation (« Av.de la Gare », « terminée.La suite ») n'est pas une adresse.
TERMINAISONS_EXISTANTES = frozenset(
    mot for ligne in (Path(__file__).parent / "terminaisons.txt").read_text(encoding="utf-8").splitlines()
    if not ligne.startswith("#") for mot in ligne.split()
)
_MOTS_DU_FRANCAIS = frozenset("""
    ad ai art as au auto avocat bar bio blog bon ca camp car caravan cat ce ci contact courses cuisinella day de des
    dentiste direct do email en es est et eu express expert fan film final fin finance fit football forum fr gratis
    hockey hotel ici il immo ink international la le les lu ma maison marketing me media mes menu moi mon music na ne
    ni no nos note on orange ou page paris parties photo photos pictures pizza place plus pour prof promo pub radio re
    rencontre restaurant rugby sa salon sas se services ses si ski sm social solutions son sport st studio style sur ta
    taxi te tennis tes theatre tickets total tours train tu un va vacations vi video villas vin vision vote voyage vu
    yoga zone zero
""".split())
_ABREVIATIONS = frozenset("""
    all anc apt arr art asso assoc av ave bat bât bd bld boul cap cf ch chem coll dep dép dept dépt dim doc dr env esp
    etc ets ex fbg fg gal hab hameau imp inf jeu jul juil janv févr fév sept oct nov déc lun mar mer ven sam lot max me
    mgr min mlle mm mme mr nb no num obs parc pl pr prof ps qu qq quai réf ref res rés resp rte ste st sq sect suiv sup
    svp tel tél trav univ vol zac
""".split())

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Protocole explicite (« https:// », « ftp:// »…), où qu'il soit, même collé à un autre signe : tout ce qui suit jusqu'à
# un blanc.
_AVEC_PROTOCOLE = re.compile(r"[\w+.-]*://[^\s<>\"]*", re.IGNORECASE)
# Nom de domaine sans protocole (« www.site.fr », « site.com/page »), avec son éventuelle suite ; pas la partie d'une
# adresse e-mail qui suit « @ ».
_SANS_PROTOCOLE = re.compile(
    r"(?<![\w@-])(?P<hote>(?:[\w-]+\.)+(?P<fin>xn--[\w-]+|[^\W\d_]{2,63}))(?![\w-])(?P<suite>[/:?#@\\][^\s<>\"]*)?",
    re.IGNORECASE,
)
# Adresse en chiffres : quatre nombres, ni plus (« 04.70.02.55.00 » est un téléphone) ni moins (« 12.11.2026 »).
_EN_CHIFFRES = re.compile(r"(?<![\w@-])(?<!\d\.)\d{1,3}(?:\.\d{1,3}){3}(?!\.?\w)(?P<suite>[/:?#@\\][^\s<>\"]*)?")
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


def _terminaison_de_site(hote, fin):
    """Vrai si un nom écrit seul (« site.com », sans « www. » ni chemin) est l'adresse d'un site."""
    if fin.lower().startswith("xn--") or ord(fin[0]) > 0x24F or fin.lower() in TERMINAISONS:
        return True  # terminaison codée ou d'un autre alphabet, terminaison courante
    if fin.lower() not in TERMINAISONS_EXISTANTES:
        return False  # « M.Dupont », « séance.Merci »
    if fin.lower() not in _MOTS_DU_FRANCAIS:
        return True
    if hote.lower() in _SITES_COURTS and hote.islower():
        return True
    avant = hote.lower().split(".")[-2]
    # Espace oublié après le point : « terminée.La suite… », « SÉANCE TERMINÉE.LA SUITE », « terminée.la suite ».
    if fin.istitle() or (hote.isupper() and not re.search(r"[\d-]", hote)) or not avant.isascii():
        return False
    return len(avant) > 1 and avant not in _ABREVIATIONS  # « Av.de la Gare », « M.de Villars »


# Points que les navigateurs lisent comme « . » dans une adresse.
_POINTS = str.maketrans({"．": ".", "。": ".", "｡": "."})
_SITES_COURTS = frozenset(("t.me", "wa.me", "g.co"))


def adresses(texte):
    """Adresses de sites trouvées dans le texte : liste de (adresse telle qu'écrite, hôte ou None si ambigu).

    Le texte est lu tel quel (rien n'est effacé avant) : une adresse e-mail glissée dans une adresse de site
    (« https://cnil.fr:x@site-piege ») ne masque jamais le vrai hôte."""
    texte = (texte or "").translate(_POINTS)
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
        if not (hote.lower().startswith("www.") or suite or _terminaison_de_site(hote, m["fin"])):
            continue
        autorite = hote + re.split(r"[/?#]", suite, maxsplit=1)[0]
        trouvees.append(((hote + suite).rstrip(PONCTUATION_FINALE), _hote(autorite)))
    for m in _EN_CHIFFRES.finditer(reste):
        nombres = [int(n) for n in re.split(r"[/:?#@\\]", m.group(), maxsplit=1)[0].split(".")]
        # « article 3.2.1.4 » : numérotation, sauf suivie d'une page ou d'un port.
        if max(nombres) < 256 and (max(nombres) > 9 or m["suite"]):
            trouvees.append((m.group().rstrip(PONCTUATION_FINALE), None))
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
