"""Adresse IP réelle du client et limitation des essais par adresse (connexion, liens personnels, mot de passe
oublié)."""

import datetime as dt
import ipaddress

from django.conf import settings

from core import timeutils
from core.models import TentativeConnexion

# Au-delà de ce nombre d'échecs depuis une même adresse en 15 minutes, toute connexion est refusée.
ECHECS_MAX_PAR_IP = 20
FENETRE_IP = dt.timedelta(minutes=15)
# « Mot de passe oublié » : au-delà de ce nombre de demandes depuis une même adresse en 15 minutes (toutes comptées,
# pour un compte ou non), plus aucun lien ne part ; la page répond pareil.
DEMANDES_MOT_DE_PASSE_PAR_IP = 10
# Taille de la table des essais : lignes gardées au plus par adresse et par objet dans la fenêtre (bien au-dessus des
# limites ci-dessus), et durée au-delà de laquelle une ligne est effacée.
PLAFOND_PAR_IP = 100
CONSERVATION_ESSAIS = dt.timedelta(days=1)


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
    insiste), et rien de plus d'un jour (CONSERVATION_ESSAIS)."""
    if not ip:
        return
    maintenant = timeutils.now()
    recents = TentativeConnexion.objects.filter(ip=ip, objet=objet, le__gte=maintenant - FENETRE_IP)
    if recents[:PLAFOND_PAR_IP].count() < PLAFOND_PAR_IP:
        TentativeConnexion.objects.create(ip=ip, objet=objet)
    TentativeConnexion.objects.filter(le__lt=maintenant - CONSERVATION_ESSAIS).delete()
