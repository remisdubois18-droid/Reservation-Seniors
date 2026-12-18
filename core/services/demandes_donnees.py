"""Demandes des personnes sur leurs données personnelles : du lien personnel à l'administration (version 1.4.2).

Même principe que dans l'outil du conservatoire : la personne ouvre le lien personnel reçu dans ses e-mails
(participants/donnees.py) et demande une copie de ses données, la correction d'une information ou leur effacement.
La demande :
- vise la fiche de la personne (celle du lien) ;
- n'est pas enregistrée deux fois : une demande du même type encore en attente suffit ;
- prévient par e-mail les comptes actifs qui ont « Données personnelles » (DPO, administrateur), seuls à pouvoir la
  traiter. Le message ne donne ni nom ni coordonnée : le type de demande, sa date, la date limite de réponse et
  l'adresse de l'administration.

Elle est traitée depuis la page « Données personnelles » de la fiche (« Marquer comme traitée »), ou d'elle-même
quand les données sont exportées (copie) ou la fiche anonymisée (la demande disparaît avec l'identité). Une fois
traitée, elle perd ses précisions (texte libre de la personne).
"""

import calendar
import datetime as dt
import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import F
from django.urls import reverse

from core import journal, timeutils
from core.journal import C
from core.models import Agent, DemandeDonnees, Parametres, Participant

logger = logging.getLogger("seniors.emails")

Type = DemandeDonnees.Type

# Envois par lien et par heure : de quoi se reprendre, pas de quoi inonder le DPO d'e-mails.
LIMITE_PAR_HEURE = 5


def repondre_avant(recue_le):
    """Date limite de réponse : un mois après la demande (RGPD, article 12), le même jour du mois suivant (le dernier
    jour du mois suivant quand ce jour n'existe pas : 31 janvier → 28 ou 29 février)."""
    jour = recue_le.astimezone(timeutils.PARIS).date()
    annee, mois = (jour.year + 1, 1) if jour.month == 12 else (jour.year, jour.month + 1)
    return dt.date(annee, mois, min(jour.day, calendar.monthrange(annee, mois)[1]))


def en_retard(demande, aujourd_hui=None):
    return demande.traitee_le is None and (aujourd_hui or timeutils.today()) > repondre_avant(demande.recue_le)


def de_la_personne(participant):
    """Demandes de la fiche : en attente d'abord, puis traitées ; les plus anciennes en premier."""
    return (DemandeDonnees.objects.filter(participant=participant).select_related("traitee_par")
            .order_by(F("traitee_le").asc(nulls_first=True), "recue_le", "pk"))


def a_traiter():
    """Demandes en attente, les plus anciennes en premier (fiches non anonymisées)."""
    return (DemandeDonnees.objects.filter(traitee_le__isnull=True, participant__anonymise_le__isnull=True)
            .select_related("participant").order_by("recue_le", "pk"))


def trop_de_demandes(participant, maintenant=None):
    depuis = (maintenant or timeutils.now()) - dt.timedelta(hours=1)
    return DemandeDonnees.objects.filter(participant=participant, recue_le__gte=depuis).count() >= LIMITE_PAR_HEURE


def soumettre(participant, type_demande, precisions="", maintenant=None):
    """Enregistre la demande et prévient les comptes habilités : renvoie (demande, créée).

    Une demande du même type encore en attente pour la même fiche est renvoyée telle quelle (créée = False) : un
    double clic n'est enregistré qu'une fois.
    """
    maintenant = maintenant or timeutils.now()
    with transaction.atomic():
        # Verrou sur la fiche : deux envois simultanés de la même demande ne font qu'une ligne.
        Participant.objects.select_for_update().filter(pk=participant.pk).first()
        existante = DemandeDonnees.objects.filter(participant=participant, type=type_demande,
                                                  traitee_le__isnull=True).first()
        if existante is not None:
            return existante, False
        demande = DemandeDonnees.objects.create(participant=participant, type=type_demande,
                                                precisions=precisions, recue_le=maintenant)
        journal.noter(None, C.RGPD, "demande_donnees_recue",
                      f"Demande reçue par le lien personnel : {demande.get_type_display().lower()}",
                      participant=participant, libelle="La personne (lien de ses e-mails)")
        transaction.on_commit(lambda: prevenir(demande))
    return demande, True


def destinataires():
    """Comptes actifs qui ont « Données personnelles » : ceux qui voient les demandes et peuvent les traiter."""
    return Agent.objects.filter(is_active=True, donnees_personnelles=True).order_by("pk")


def prevenir(demande):
    """E-mail à chaque compte habilité, sans nom ni coordonnée de la personne. Renvoie le nombre d'e-mails partis.
    Un échec n'empêche rien : la demande reste dans la liste « à traiter » de l'administration."""
    service = Parametres.charger().nom_service
    adresse = settings.SENIORS_SITE_URL + reverse("administration:rgpd_recherche")
    limite = repondre_avant(demande.recue_le)
    sujet = "Demande sur les données personnelles — Activités Seniors"
    partis = 0
    for agent in destinataires():
        corps = (
            f"Bonjour {agent.nom_complet},\n\n"
            f"Une personne inscrite aux activités du {service} a fait une demande sur ses données personnelles, "
            "avec le lien personnel de ses e-mails.\n\n"
            f"Demande : {demande.get_type_display()}\n"
            f"Reçue le : {timeutils.date_heure(demande.recue_le)}\n"
            f"Réponse à donner au plus tard le : {limite:%d/%m/%Y}\n\n"
            f"Pour la voir et la traiter (connexion nécessaire) :\n{adresse}\n\n"
            "Ce message ne contient volontairement ni le nom ni les coordonnées de la personne.\n"
        )
        try:
            send_mail(sujet, corps, None, [agent.email], fail_silently=False)
        except Exception as erreur:  # noqa: BLE001 — messagerie injoignable, refus…
            logger.warning("E-mail « demande sur les données » non envoyé : %s", type(erreur).__name__)
            journal.noter(None, C.EMAIL, "email_agent_non_envoye",
                          "E-mail « demande sur les données personnelles » non envoyé", cible_agent=agent)
        else:
            partis += 1
    return partis


def marquer_traitees(lignes, agent, maintenant=None):
    """Marque comme traitées les demandes en attente de `lignes` ; leurs précisions sont effacées. Renvoie le
    nombre de demandes marquées."""
    return lignes.filter(traitee_le__isnull=True).update(
        traitee_le=maintenant or timeutils.now(),
        traitee_par=agent,
        traitee_par_nom=(agent.nom_complet or agent.email)[:150] if agent else "",
        precisions="",
    )


def traiter_copie(participant, agent):
    """Après l'export des données de la fiche : les demandes de copie en attente sont traitées."""
    return marquer_traitees(DemandeDonnees.objects.filter(participant=participant, type=Type.COPIE), agent)
