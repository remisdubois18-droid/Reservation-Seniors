"""Annulation de sa venue par la personne elle-même, avec le lien personnel de ses e-mails (sans compte).

Le lien contient un jeton aléatoire de 256 bits propre à la fiche (`Participant.jeton_annulation`). Il ne montre que
le prénom de la personne et ses séances à venir (activité, date, heure, lieu) et ne permet que d'annuler sa venue
ou de quitter une liste d'attente. Il ne fonctionne plus si la fiche est désactivée ou anonymisée, ni si
l'annulation par lien est désactivée dans l'administration.

Une annulation faite après le délai de retrait (24 h par défaut) est un retrait tardif : par défaut « à qualifier »
par un agent, qui choisit ensuite « Justifié » ou « Non justifié » (RG-09) ; le réglage peut la rendre justifiée
ou non justifiée d'office (point ouvert PO-22).
"""

import re

from core import timeutils
from core.models import Inscription, Parametres, Participant, Seance
from core.services import inscriptions as regles

Statut = Inscription.Statut
Tardive = Parametres.AnnulationTardive

FORMAT_JETON = re.compile(r"[A-Za-z0-9_-]{40,64}")
MOTIF = "Annulé par la personne (lien de l’e-mail)"
STATUTS_ANNULABLES = (Statut.INSCRIT, Statut.EN_ATTENTE, Statut.A_CONFIRMER)


class AnnulationImpossible(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


def participant_du_jeton(jeton):
    """Fiche active et non anonymisée du jeton, ou None (jeton mal formé, inconnu ou plus valable)."""
    if not jeton or not FORMAT_JETON.fullmatch(jeton):
        return None
    return Participant.objects.filter(jeton_annulation=jeton, actif=True, anonymise_le__isnull=True).first()


def inscriptions_annulables(participant):
    """Séances à venir (pas encore commencées) où la personne est inscrite, en attente ou à confirmer."""
    inscriptions = (
        participant.inscriptions.filter(
            statut__in=STATUTS_ANNULABLES, seance__statut=Seance.Statut.PREVUE, seance__date__gte=timeutils.today()
        )
        .select_related("seance__activite__ensemble", "seance__lieu")
        .order_by("seance__date", "seance__heure_debut", "id")
    )
    return [i for i in inscriptions if not i.seance.est_commencee()]


def consequence(inscription):
    """Ce que l'annulation implique, dit à la personne avant qu'elle confirme."""
    if inscription.statut != Statut.INSCRIT:
        return "sans_effet"
    if not regles.est_tardif(inscription.seance):
        return "place_liberee"
    return Parametres.charger().annulation_tardive_lien


def annuler(participant, inscription):
    """Retire l'inscription au nom de la personne (journalisé « La personne (lien de l'e-mail) »)."""
    if inscription.participant_id != participant.pk or inscription.statut not in STATUTS_ANNULABLES:
        raise AnnulationImpossible("Cette venue est déjà annulée.")
    justifie = {Tardive.JUSTIFIEE: True, Tardive.NON_JUSTIFIEE: False}.get(Parametres.charger().annulation_tardive_lien)
    try:
        return regles.retirer(None, inscription, justifie=justifie, motif=MOTIF, par_la_personne=True)
    except regles.Refus as refus:
        messages = {
            "deja_retire": "Cette venue est déjà annulée.",
            "seance_commencee": "La séance a déjà commencé : il n’est plus possible d’annuler en ligne.",
        }
        raise AnnulationImpossible(messages.get(refus.code, refus.message)) from refus
