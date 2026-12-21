"""Création, modification et annulation des séances (sections 7.3 et 7.4).

- Capacité fixe, jamais en dessous du nombre d'inscrits (RG-03).
- Une capacité augmentée libère des places : la liste d'attente avance (RG-11).
- Toute modification (horaire, lieu, intervenant) ou annulation prévient les inscrits (section 11).
"""

import datetime as dt

from django.db import transaction

from core import journal, timeutils
from core.feries import ferie
from core.journal import C, libelle_seance
from core.models import Inscription, ModeleEmail, Seance
from core.services import emails
from core.services import inscriptions as regles


class ErreurSeance(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


def _verifier_horaire(debut, fin):
    if fin <= debut:
        raise ErreurSeance("L’heure de fin doit être après l’heure de début.")


@transaction.atomic
def creer(agent, activite, date, debut, fin, lieu, intervenant, capacite):
    _verifier_horaire(debut, fin)
    seance = Seance.objects.create(
        activite=activite, date=date, heure_debut=debut, heure_fin=fin, lieu=lieu, intervenant=intervenant,
        capacite=capacite, cree_par=agent,
    )
    journal.noter(agent, C.SEANCE, "seance_creee", f"Séance créée — {libelle_seance(seance)}", seance=seance)
    return seance


def dates_repetees(premier_jour, dernier_jour, sauter_feries=True):
    """Même jour de la semaine, chaque semaine : (dates retenues, [(date, nom du jour férié)] sautées)."""
    dates, sautees = [], []
    jour = premier_jour
    while jour <= dernier_jour:
        nom = ferie(jour)
        if nom and sauter_feries:
            sautees.append((jour, nom))
        else:
            dates.append(jour)
        jour += dt.timedelta(weeks=1)
    return dates, sautees


@transaction.atomic
def creer_repetees(agent, activite, premier_jour, dernier_jour, debut, fin, lieu, intervenant, capacite,
                   sauter_feries=True):
    _verifier_horaire(debut, fin)
    dates, _ = dates_repetees(premier_jour, dernier_jour, sauter_feries)
    if not dates:
        raise ErreurSeance("Aucune date entre ces deux jours.")
    if len(dates) > 60:
        raise ErreurSeance("Plus de 60 séances d’un coup : choisissez une date de fin plus proche.")
    seances = [
        Seance.objects.create(
            activite=activite, date=d, heure_debut=debut, heure_fin=fin, lieu=lieu, intervenant=intervenant,
            capacite=capacite, cree_par=agent,
        )
        for d in dates
    ]
    journal.noter(agent, C.SEANCE, "seances_repetees_creees",
                  f"{len(seances)} séances créées — {activite.nom}, chaque {timeutils.JOURS[premier_jour.weekday()]} "
                  f"du {dates[0]:%d/%m/%Y} au {dates[-1]:%d/%m/%Y}")
    return seances


def capacite_minimale(seance):
    return regles.places_occupees(seance)


def changements(seance, debut, fin, lieu, intervenant, capacite):
    """Liste lisible des changements (vide si rien ne change)."""
    lignes = []
    if (debut, fin) != (seance.heure_debut, seance.heure_fin):
        lignes.append(
            f"Horaire : {timeutils.heure_courte(seance.heure_debut)} – {timeutils.heure_courte(seance.heure_fin)} "
            f"→ {timeutils.heure_courte(debut)} – {timeutils.heure_courte(fin)}"
        )
    if lieu != seance.lieu:
        lignes.append(f"Lieu : {seance.lieu or '—'} → {lieu or '—'}")
    if intervenant != seance.intervenant:
        lignes.append(f"Intervenant : {seance.intervenant or '—'} → {intervenant or '—'}")
    if capacite != seance.capacite:
        lignes.append(f"Places : {seance.capacite} → {capacite}")
    return lignes


@transaction.atomic
def modifier(agent, seance, debut, fin, lieu, intervenant, capacite):
    """Modifie la séance ; renvoie (changements, nombre de personnes prévenues)."""
    # La liste d'attente peut avancer, et celles des inscrits ailleurs si l'horaire change : les fiches d'abord, puis
    # la séance (ordre de core/services/inscriptions.py).
    regles.verrouiller_personnes(
        seance.inscriptions.filter(statut=Inscription.Statut.INSCRIT).values_list("participant", flat=True),
        [seance], attentes=True,
    )
    seance = (
        Seance.objects.select_for_update(of=("self",))
        .select_related("activite", "lieu", "intervenant")
        .get(pk=seance.pk)
    )
    _verifier_horaire(debut, fin)
    if seance.annulee:
        raise ErreurSeance("Cette séance est annulée.")
    if seance.est_commencee():
        raise ErreurSeance("La séance a commencé : elle ne peut plus être modifiée.")
    minimum = capacite_minimale(seance)
    if capacite < minimum:
        raise ErreurSeance(
            f"Il y a déjà {minimum} personnes inscrites : le nombre de places ne peut pas être plus petit."
        )
    lignes = changements(seance, debut, fin, lieu, intervenant, capacite)
    if not lignes:
        return [], 0
    # Le seul changement du nombre de places ne change rien pour les inscrits : pas de message.
    pour_les_participants = [ligne for ligne in lignes if not ligne.startswith("Places")]
    horaire_change = (seance.heure_debut, seance.heure_fin) != (debut, fin)
    seance.heure_debut, seance.heure_fin, seance.lieu, seance.intervenant, seance.capacite = (
        debut, fin, lieu, intervenant, capacite,
    )
    seance.save()
    # Le journal ne nomme pas l'intervenant (il peut être un extérieur, supprimé après sa durée de conservation).
    journal.noter(agent, C.SEANCE, "seance_modifiee", f"Séance modifiée — {libelle_seance(seance)}", seance=seance,
                  details={"changements": [ligne if not ligne.startswith("Intervenant :") else "Intervenant changé"
                                           for ligne in lignes]})
    prevenus = 0
    if pour_les_participants:
        for inscription in seance.inscriptions.filter(statut=Inscription.Statut.INSCRIT).select_related("participant"):
            emails.prevenir(inscription.participant, seance, ModeleEmail.Code.SEANCE_MODIFIEE,
                            detail="; ".join(pour_les_participants), changements="\n".join(pour_les_participants))
            prevenus += 1
    if pour_les_participants:
        # Un rappel encore en file porterait l'ancien horaire ou l'ancien lieu : il est refait.
        emails.oublier_rappels(seance, horaire_change=horaire_change)
    regles.promouvoir(seance, agent)  # places en plus : la liste d'attente avance
    if horaire_change:
        # Le créneau a bougé : un conflit d'horaire qui bloquait un inscrit ailleurs a pu disparaître (RG-18).
        for inscription in seance.inscriptions.filter(statut=Inscription.Statut.INSCRIT).select_related("participant"):
            regles.relancer_attentes(inscription.participant, agent, date=seance.date)
    return lignes, prevenus


@transaction.atomic
def annuler(agent, seance, motif=""):
    """Annule la séance, retire toutes les inscriptions (sans absence) et prévient les inscrits."""
    # Les fiches des personnes de la séance d'abord, puis la séance (ordre de core/services/inscriptions.py).
    regles.verrouiller_personnes(
        seance.inscriptions.exclude(statut=Inscription.Statut.RETIRE).values_list("participant", flat=True),
        attentes=True,
    )
    seance = Seance.objects.select_for_update(of=("self",)).select_related("activite", "lieu").get(pk=seance.pk)
    if seance.annulee:
        raise ErreurSeance("Cette séance est déjà annulée.")
    if seance.est_commencee():
        raise ErreurSeance("La séance a commencé : elle ne peut plus être annulée. Notez les absences au pointage.")
    seance.statut = Seance.Statut.ANNULEE
    seance.motif_annulation = (motif or "")[:250]
    seance.save()
    prevenus = 0
    liberes = []
    for inscription in seance.inscriptions.exclude(statut=Inscription.Statut.RETIRE).select_related("participant"):
        avant = inscription.statut
        inscription.statut_avant_retrait = avant
        inscription.statut = Inscription.Statut.RETIRE
        inscription.position = None
        inscription.retire_le = timeutils.now()
        inscription.retire_par = agent
        inscription.motif_retrait = "Séance annulée"
        inscription.retrait_tardif = False
        inscription.retrait_justifie = True
        inscription.save()
        if avant == Inscription.Statut.INSCRIT:
            emails.prevenir(inscription.participant, seance, ModeleEmail.Code.SEANCE_ANNULEE,
                            detail=f"Séance annulée : {libelle_seance(seance)}",
                            motif=f"Motif : {motif}" if motif else "")
            prevenus += 1
            liberes.append(inscription.participant)
    journal.noter(agent, C.SEANCE, "seance_annulee", f"Séance annulée — {libelle_seance(seance)}", seance=seance,
                  details={"motif": seance.motif_annulation, "prevenus": prevenus})
    # Le créneau des inscrits est libéré : leurs attentes bloquées par ce conflit d'horaire sont relancées (RG-18).
    for participant in liberes:
        regles.relancer_attentes(participant, agent, date=seance.date)
    return prevenus


def seances_a_venir(activite):
    """Séances prévues (non annulées) d'une activité qui n'ont pas encore commencé."""
    seances = activite.seances.filter(statut=Seance.Statut.PREVUE, date__gte=timeutils.today())
    return [s for s in seances.order_by("date", "heure_debut") if not s.est_commencee()]


# --- Salle déjà occupée ---------------------------------------------------------------------------------


def salle_occupee(lieu, date, debut, fin, exclure=None):
    """Autres séances non annulées dans la même salle, le même jour, dont l'horaire chevauche."""
    if lieu is None or date is None or debut is None or fin is None:
        return []
    seances = Seance.objects.filter(
        lieu=lieu, date=date, statut=Seance.Statut.PREVUE, heure_debut__lt=fin, heure_fin__gt=debut
    ).select_related("activite").order_by("heure_debut")
    if exclure is not None:
        seances = seances.exclude(pk=exclure.pk)
    return list(seances)


def salle_occupee_dates(lieu, dates, debut, fin):
    """Pour des séances répétées : [(date, [séances déjà dans la salle])], seulement les dates concernées."""
    resultat = []
    for date in dates:
        autres = salle_occupee(lieu, date, debut, fin)
        if autres:
            resultat.append((date, autres))
    return resultat


def cle_salle(lieu, debut, fin, *dates):
    """Ce que la personne a accepté : si la salle, l'horaire ou les dates changent, il faut confirmer à nouveau."""
    if lieu is None:
        return ""
    return "|".join([str(lieu.pk), str(debut), str(fin), *(str(d) for d in dates)])


def decrire(seances):
    return ", ".join(
        f"{s.activite.nom} {timeutils.heure_courte(s.heure_debut)}–{timeutils.heure_courte(s.heure_fin)}"
        for s in seances
    )


def noter_salle_partagee(agent, seance, autres):
    """Trace l'accord : qui a gardé la salle malgré une autre séance au même moment."""
    journal.noter(
        agent, C.SEANCE, "salle_partagee",
        f"Salle « {seance.lieu} » gardée alors qu’elle est déjà prise ({decrire(autres)}) — {libelle_seance(seance)}",
        seance=seance, details={"autres": [str(s.uuid) for s in autres]},
    )
