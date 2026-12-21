"""Adresse IP réelle du client, limitation des essais par adresse (connexion, liens personnels, mot de passe
oublié), frein global aux échecs de connexion et réseau de la collectivité.

Frein global (INT-01) : un même mot de passe courant essayé sur beaucoup de comptes, réparti sur beaucoup d'adresses,
reste sous le verrou de chaque compte et sous la limite de chaque adresse. Le frein compte donc les échecs de
connexion de TOUS les comptes et de TOUTES les adresses (une heure glissante). Au-delà de PALIERS_FREIN, chaque réseau
(/24 en IPv4, /48 en IPv6) n'a plus droit qu'à un essai de mot de passe toutes les 3, 10 puis 30 secondes : les
essais groupés d'une attaque sont fortement ralentis, et comme chaque réseau a sa propre part, un attaquant ne peut
pas prendre celle des autres (il ne peut pas empêcher tout le monde de se connecter). Ne sont jamais freinés : un
appareil reconnu (accounts/appareils.py, pour n'importe quel compte : l'attaquant ne peut pas empêcher les agents de
se connecter sur leurs appareils habituels ni sur les tablettes), et le réseau de la collectivité. Au premier
franchissement de SEUIL_ALERTE, et au plus une fois par heure, un administrateur est prévenu par e-mail (adresse
réglée dans « Sécurité des connexions », sinon tous les administrateurs) et l'événement est noté au journal.

Les échecs sont comptés par adresse IPv4 et par réseau /64 en IPv6 (reseau_de) : un seul abonné dispose d'un /64.
"""

import datetime as dt
import ipaddress

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q

from core import timeutils
from core.models import FreinConnexion, FreinReseau, Parametres, TentativeConnexion

# Au-delà de ce nombre d'échecs depuis une même adresse en 15 minutes, toute connexion est refusée.
ECHECS_MAX_PAR_IP = 20
FENETRE_IP = dt.timedelta(minutes=15)
# « Mot de passe oublié » : au-delà de ce nombre de demandes depuis une même adresse en 15 minutes (toutes comptées,
# pour un compte ou non), plus aucun lien ne part ; la page répond pareil.
DEMANDES_MOT_DE_PASSE_PAR_IP = 10
# Connexion par le compte Microsoft (comme Rendevo) : départs ET retours comptés par adresse (un départ et un retour
# par connexion : 40 connexions par quart d'heure depuis une même adresse, celle de la mairie comprise). Ferme les
# rejeux en série du retour.
ESSAIS_MICROSOFT_PAR_IP = 80
# Taille de la table des essais : lignes gardées au plus par adresse et par objet dans la fenêtre (bien au-dessus des
# limites ci-dessus), et durée au-delà de laquelle une ligne est effacée.
PLAFOND_PAR_IP = 100
CONSERVATION_ESSAIS = dt.timedelta(days=1)
# Essais de liens personnels (annulation, pointage) : comptés par réseau (reseau_de), gardés le temps de la fenêtre
# seulement, et au plus PLAFOND_ESSAIS_LIENS en tout dans la fenêtre (au-delà, nginx limite encore le débit).
OBJETS_LIENS = (TentativeConnexion.Objet.ANNULATION, TentativeConnexion.Objet.POINTAGE)
PLAFOND_ESSAIS_LIENS = 5000


def client_ip(request):
    remote = request.META.get("REMOTE_ADDR", "")
    if remote in settings.SENIORS_TRUSTED_PROXIES:
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            candidate = forwarded.split(",")[-1].strip()
            try:
                ipaddress.ip_address(candidate)
                return candidate
            except ValueError:
                pass
    try:
        ipaddress.ip_address(remote)
        return remote
    except ValueError:
        return None


def reseau_de(ip):
    """Adresse comptée pour « mot de passe oublié » : l'adresse IPv4 elle-même, le réseau /64 pour IPv6 (un seul
    abonné dispose de tout un /64 : compter adresse par adresse ne le limiterait pas)."""
    if not ip:
        return ip
    adresse = ipaddress.ip_address(ip)
    if adresse.version == 6 and adresse.ipv4_mapped is None:
        return str(ipaddress.ip_network(f"{ip}/64", strict=False).network_address)
    return ip


def ip_bloquee(ip, objet=TentativeConnexion.Objet.CONNEXION, maximum=ECHECS_MAX_PAR_IP):
    if not ip:
        return False
    depuis = timeutils.now() - FENETRE_IP
    return TentativeConnexion.objects.filter(ip=ip, objet=objet, le__gte=depuis).count() >= maximum


def noter_echec_ip(ip, objet=TentativeConnexion.Objet.CONNEXION):
    """Note un essai. La table reste petite (audit du 21 décembre 2026, PUB-06) : au plus PLAFOND_PAR_IP lignes par
    adresse et par objet dans la fenêtre (au-delà, l'adresse est de toute façon bloquée et le reste tant qu'elle
    insiste), rien de plus d'un jour (CONSERVATION_ESSAIS), et pour les liens personnels, rien de plus que la fenêtre
    et au plus PLAFOND_ESSAIS_LIENS lignes en tout."""
    if ip:
        maintenant = timeutils.now()
        debut = maintenant - FENETRE_IP
        recents = TentativeConnexion.objects.filter(ip=ip, objet=objet, le__gte=debut)
        noter = recents[:PLAFOND_PAR_IP].count() < PLAFOND_PAR_IP
        if noter and objet in OBJETS_LIENS:
            liens = TentativeConnexion.objects.filter(objet__in=OBJETS_LIENS, le__gte=debut)
            noter = liens[:PLAFOND_ESSAIS_LIENS].count() < PLAFOND_ESSAIS_LIENS
        if noter:
            TentativeConnexion.objects.create(ip=ip, objet=objet)
        TentativeConnexion.objects.filter(objet__in=OBJETS_LIENS, le__lt=debut).delete()
        TentativeConnexion.objects.filter(le__lt=maintenant - CONSERVATION_ESSAIS).delete()
    if objet == TentativeConnexion.Objet.CONNEXION:
        alerter_si_besoin()


# --- Frein global aux échecs de connexion (INT-01) -------------------------------------------------------------

FENETRE_FREIN = dt.timedelta(hours=1)
# (échecs de connexion dans l'heure, tous comptes et adresses confondus) -> secondes entre deux essais acceptés
PALIERS_FREIN = ((300, 30), (100, 10), (30, 3))
SEUIL_ALERTE = 30
DELAI_ENTRE_ALERTES = dt.timedelta(hours=1)


def echecs_recents():
    """Échecs de connexion (mot de passe ou code, compte existant ou non) dans l'heure, sur tout le site. Les échecs
    d'un appareil reconnu ne sont pas comptés (accounts/services.py)."""
    return TentativeConnexion.objects.filter(
        objet=TentativeConnexion.Objet.CONNEXION, le__gte=timeutils.now() - FENETRE_FREIN).count()


def intervalle_frein(echecs=None):
    """Secondes à laisser entre deux essais de mot de passe d'appareils non reconnus (0 : pas de frein)."""
    echecs = echecs_recents() if echecs is None else echecs
    return next((secondes for seuil, secondes in PALIERS_FREIN if echecs >= seuil), 0)


def _frein():
    return FreinConnexion.objects.get_or_create(pk=1)[0]


def reseau_du_frein(ip):
    """Réseau qui partage une part du frein : /24 en IPv4, /48 en IPv6."""
    if not ip:
        return ""
    adresse = ipaddress.ip_address(ip)
    if adresse.version == 6 and adresse.ipv4_mapped is not None:
        adresse = adresse.ipv4_mapped
    taille = 24 if adresse.version == 4 else 48
    return str(ipaddress.ip_network(f"{adresse}/{taille}", strict=False))


def essai_permis(ip):
    """Un appareil non reconnu peut-il essayer un mot de passe maintenant depuis cette adresse ? Pendant que le frein
    agit, un seul essai par intervalle et par réseau ; les autres reçoivent « patientez quelques secondes ». La
    réservation est atomique : des requêtes simultanées d'un même réseau ne passent pas à plusieurs."""
    intervalle = intervalle_frein()
    if not intervalle or dans_reseau_collectivite(ip):
        return True
    maintenant = timeutils.now()
    reseau = reseau_du_frein(ip)
    passe = FreinReseau.objects.filter(reseau=reseau, dernier_essai__lte=maintenant - dt.timedelta(seconds=intervalle))
    if passe.update(dernier_essai=maintenant):
        return True
    FreinReseau.objects.filter(dernier_essai__lt=maintenant - FENETRE_FREIN).delete()
    try:
        with transaction.atomic():
            FreinReseau.objects.create(reseau=reseau, dernier_essai=maintenant)
    except IntegrityError:
        return False  # essai récent de ce réseau (ou requête simultanée)
    return True


def destinataires_alerte():
    """Adresse réglée par l'administrateur ; à défaut, les comptes administrateurs actifs."""
    from core.models import Agent
    from core.permissions import est_administrateur

    adresse = Parametres.charger().alerte_securite_email
    if adresse:
        return adresse, []
    return None, [a for a in Agent.objects.filter(is_active=True, comptes=True) if est_administrateur(a)]


def alerter_si_besoin():
    """Au premier franchissement du seuil, puis au plus une fois par heure : journal et e-mail (file d'envoi)."""
    echecs = echecs_recents()
    if echecs < SEUIL_ALERTE:
        return False
    _frein()
    maintenant = timeutils.now()
    if not FreinConnexion.objects.filter(pk=1).filter(
            Q(derniere_alerte__isnull=True) | Q(derniere_alerte__lt=maintenant - DELAI_ENTRE_ALERTES)
    ).update(derniere_alerte=maintenant):
        return False
    from core import journal
    from core.journal import C
    from core.services import emails_agents

    adresses = TentativeConnexion.objects.filter(
        objet=TentativeConnexion.Objet.CONNEXION, le__gte=maintenant - FENETRE_FREIN).values("ip").distinct().count()
    journal.noter(None, C.CONNEXION, "essais_en_serie",
                  f"Essais de connexion en série : {echecs} échecs en une heure depuis {adresses} adresse(s) ; "
                  "les essais des appareils non reconnus sont ralentis",
                  details={"echecs": echecs, "adresses": adresses, "intervalle_secondes": intervalle_frein(echecs)})
    service = Parametres.charger().nom_service
    sujet = "Alerte de sécurité — essais de connexion en série — Activités Seniors"
    corps = (
        "Bonjour,\n\n"
        f"L'application Activités Seniors ({service}) a refusé {echecs} essais de connexion au cours de la dernière "
        f"heure, depuis {adresses} adresse(s) IP différente(s). Cela ressemble à des essais de mots de passe en "
        "série.\n\n"
        "Ce que l'application fait déjà : les essais des appareils inconnus sont ralentis, réseau par réseau ; les "
        "collègues qui se connectent depuis leur appareil habituel, une tablette reconnue ou le réseau de la "
        "collectivité ne sont pas gênés.\n\n"
        "Ce qu'il faut faire : consulter le journal (catégorie « Connexions ») pour voir les comptes visés, prévenir "
        "la DSI, et demander aux collègues concernés de changer leur mot de passe s'il est simple.\n"
    )
    adresse, administrateurs = destinataires_alerte()
    if adresse:
        emails_agents.mettre_en_file_adresse(adresse, emails_agents.ALERTE_SECURITE, sujet, corps)
    for agent in administrateurs:
        emails_agents.mettre_en_file(agent, emails_agents.ALERTE_SECURITE, sujet, corps)
    return True


# --- Réseau de la collectivité (AUT-04) -----------------------------------------------------------------------

# Plages trop larges refusées : elles reviendraient à ouvrir la connexion sans code à tout Internet.
PREFIXE_MINIMAL = {4: 8, 6: 32}


def lire_plages(texte, mandataires=None, controler=True):
    """Plages CIDR (une par ligne, commentaires après « # » permis). Lève ValueError avec un message en français.
    Refuse les plages trop larges, locales, ou qui contiennent un frontal (`mandataires`, par défaut
    SENIORS_TRUSTED_PROXIES) : derrière un frontal mal déclaré, toutes les connexions auraient son adresse.
    `controler=False` : syntaxe seulement (lecture d'un réglage déjà contrôlé à l'enregistrement)."""
    mandataires = settings.SENIORS_TRUSTED_PROXIES if mandataires is None else mandataires
    plages = []
    for numero, ligne in enumerate((texte or "").splitlines(), start=1):
        valeur = ligne.split("#", 1)[0].strip()
        if not valeur:
            continue
        try:
            plage = ipaddress.ip_network(valeur, strict=False)
        except ValueError:
            raise ValueError(f"Ligne {numero} : « {valeur} » n’est pas une plage d’adresses (exemple : "
                             "192.0.2.0/24).") from None
        if not controler:
            plages.append(plage)
            continue
        if plage.prefixlen < PREFIXE_MINIMAL[plage.version]:
            raise ValueError(f"Ligne {numero} : la plage « {valeur} » est trop large (au moins /"
                             f"{PREFIXE_MINIMAL[plage.version]}).")
        if plage.version == 6 and plage.subnet_of(ipaddress.ip_network("::ffff:0:0/96")):
            raise ValueError(f"Ligne {numero} : écrivez la plage en IPv4 (par exemple 192.0.2.0/24).")
        if plage.is_loopback or plage.is_unspecified or plage.is_link_local or plage.is_multicast:
            raise ValueError(f"Ligne {numero} : la plage « {valeur} » n’est pas celle d’un réseau de postes.")
        mandataire = next((m for m in mandataires if _adresse_dans(m, plage)), None)
        if mandataire:
            raise ValueError(f"Ligne {numero} : la plage « {valeur} » contient l’adresse du frontal {mandataire} : "
                             "toutes les connexions venues d’Internet passeraient pour venir du réseau de la "
                             "collectivité.")
        plages.append(plage)
    return plages


def _adresse_dans(adresse, plage):
    try:
        ip = ipaddress.ip_address(adresse)
    except ValueError:
        return False
    return ip.version == plage.version and ip in plage


def plages_collectivite():
    try:
        return lire_plages(Parametres.charger().reseau_collectivite, controler=False)
    except ValueError:
        return []  # réglage abîmé (écrit hors de l'écran) : aucune plage, la tablette reconnue reste possible


def dans_reseau_collectivite(ip):
    if not ip:
        return False
    adresse = ipaddress.ip_address(ip)
    if adresse.version == 6 and adresse.ipv4_mapped is not None:
        adresse = adresse.ipv4_mapped
    return any(adresse in plage for plage in plages_collectivite() if plage.version == adresse.version)
