"""Adresse IP réelle du client, limitation des essais par adresse (connexion, liens personnels, mot de passe
oublié), frein global aux échecs de connexion et réseau de la collectivité.

Frein global (INT-01) : un même mot de passe courant essayé sur beaucoup de comptes, réparti sur beaucoup d'adresses,
reste sous le verrou de chaque compte et sous la limite de chaque adresse. Le frein compte donc les échecs de
connexion de TOUS les comptes et de TOUTES les adresses (une heure glissante). Au-delà de PALIERS_FREIN, les essais de
mot de passe des appareils non reconnus sont espacés (un essai accepté toutes les 3, 10 puis 30 secondes, pour tout le
site) : la cadence d'une attaque tombe de plusieurs milliers à quelques centaines d'essais par heure. Un appareil
reconnu (accounts/appareils.py) n'est jamais freiné : l'attaquant ne peut pas empêcher les agents de se connecter sur
leur appareil habituel. Au premier franchissement de SEUIL_ALERTE, et au plus une fois par heure, un administrateur
est prévenu par e-mail (adresse réglée dans « Sécurité des connexions », sinon tous les administrateurs) et
l'événement est noté au journal.
"""

import datetime as dt
import ipaddress

from django.conf import settings
from django.db.models import Q

from core import timeutils
from core.models import FreinConnexion, Parametres, TentativeConnexion

# Au-delà de ce nombre d'échecs depuis une même adresse en 15 minutes, toute connexion est refusée.
ECHECS_MAX_PAR_IP = 20
FENETRE_IP = dt.timedelta(minutes=15)
# « Mot de passe oublié » : au-delà de ce nombre de demandes depuis une même adresse en 15 minutes (toutes comptées,
# pour un compte ou non), plus aucun lien ne part ; la page répond pareil.
DEMANDES_MOT_DE_PASSE_PAR_IP = 10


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
    if ip:
        TentativeConnexion.objects.create(ip=ip, objet=objet)
        TentativeConnexion.objects.filter(le__lt=timeutils.now() - dt.timedelta(days=1)).delete()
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


def essai_permis():
    """Un appareil non reconnu peut-il essayer un mot de passe maintenant ? Pendant que le frein agit, un seul essai
    passe par intervalle, pour tout le site ; les autres reçoivent « patientez quelques secondes ». La réservation
    est atomique : des requêtes simultanées ne passent pas à plusieurs dans le même intervalle."""
    intervalle = intervalle_frein()
    if not intervalle:
        return True
    _frein()
    maintenant = timeutils.now()
    return bool(FreinConnexion.objects.filter(pk=1).filter(
        Q(dernier_essai__isnull=True) | Q(dernier_essai__lte=maintenant - dt.timedelta(seconds=intervalle))
    ).update(dernier_essai=maintenant))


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
        "Ce que l'application fait déjà : les essais des appareils inconnus sont ralentis pour tout le site ; les "
        "collègues qui se connectent depuis leur appareil habituel ne sont pas gênés.\n\n"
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


def lire_plages(texte):
    """Plages CIDR (une par ligne, commentaires après « # » permis). Lève ValueError avec un message en français."""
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
        if plage.prefixlen < PREFIXE_MINIMAL[plage.version]:
            raise ValueError(f"Ligne {numero} : la plage « {valeur} » est trop large (au moins /"
                             f"{PREFIXE_MINIMAL[plage.version]}).")
        plages.append(plage)
    return plages


def plages_collectivite():
    try:
        return lire_plages(Parametres.charger().reseau_collectivite)
    except ValueError:
        return []  # réglage abîmé (écrit hors de l'écran) : aucune plage, la tablette reconnue reste possible


def dans_reseau_collectivite(ip):
    if not ip:
        return False
    adresse = ipaddress.ip_address(ip)
    if adresse.version == 6 and adresse.ipv4_mapped is not None:
        adresse = adresse.ipv4_mapped
    return any(adresse in plage for plage in plages_collectivite() if plage.version == adresse.version)
