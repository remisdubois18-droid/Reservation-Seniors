"""Adresse IP réelle du client et limitation des essais par adresse (connexion, liens d'annulation)."""

import datetime as dt
import ipaddress

from django.conf import settings

from core import timeutils
from core.models import TentativeConnexion

# Au-delà de ce nombre d'échecs depuis une même adresse en 15 minutes, toute connexion est refusée.
ECHECS_MAX_PAR_IP = 20
FENETRE_IP = dt.timedelta(minutes=15)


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


def ip_bloquee(ip, objet=TentativeConnexion.Objet.CONNEXION):
    if not ip:
        return False
    depuis = timeutils.now() - FENETRE_IP
    return TentativeConnexion.objects.filter(ip=ip, objet=objet, le__gte=depuis).count() >= ECHECS_MAX_PAR_IP


def noter_echec_ip(ip, objet=TentativeConnexion.Objet.CONNEXION):
    if ip:
        TentativeConnexion.objects.create(ip=ip, objet=objet)
        TentativeConnexion.objects.filter(le__lt=timeutils.now() - dt.timedelta(days=1)).delete()
