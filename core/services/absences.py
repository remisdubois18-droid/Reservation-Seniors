"""Absences répétées (RG-21 à RG-23).

Comptent comme absences injustifiées, toutes activités confondues, sur la période de calcul (paramètre, année
civile par défaut) :
- les absences au pointage ;
- les retraits à moins du délai (24 h par défaut) marqués « Non justifié » (RG-09).
Ne comptent jamais : les retraits faits au moins 24 h avant (RG-08) et les retraits tardifs marqués « Justifié ».

Aucune action automatique envers la personne (RG-22) : une fois le seuil atteint, ses nouvelles inscriptions
prennent le statut « à confirmer » (core/services/inscriptions.py).
"""

import datetime as dt
from dataclasses import dataclass, field

from django.db.models import Count, Exists, OuterRef

from core import timeutils
from core.models import Inscription, LignePointage, Parametres, Participant, Seance


def periode(reference=None, parametres=None):
    """(premier jour, dernier jour) de la période de calcul contenant `reference` (aujourd'hui par défaut)."""
    reference = reference or timeutils.today()
    if (parametres or Parametres.charger()).periode_absences == Parametres.Periode.DOUZE_MOIS:
        return reference - dt.timedelta(days=364), reference
    return dt.date(reference.year, 1, 1), dt.date(reference.year, 12, 31)


def _pointages_absents(debut, fin):
    return LignePointage.objects.filter(
        present=False,
        feuille__seance__date__gte=debut,
        feuille__seance__date__lte=fin,
        feuille__seance__statut=Seance.Statut.PREVUE,
    )


def _retraits_non_justifies(debut, fin):
    # Une personne retirée tardivement mais finalement venue (réinscrite ou ajoutée sur place, et pointée
    # présente) n'a pas été absente : le retrait ne compte pas.
    venue = LignePointage.objects.filter(
        participant=OuterRef("participant"), feuille__seance=OuterRef("seance"), present=True
    )
    reinscrite = Inscription.objects.filter(
        participant=OuterRef("participant"), seance=OuterRef("seance"), statut=Inscription.Statut.INSCRIT
    )
    return Inscription.objects.filter(
        statut=Inscription.Statut.RETIRE,
        statut_avant_retrait=Inscription.Statut.INSCRIT,
        retrait_tardif=True,
        retrait_justifie=False,
        seance__date__gte=debut,
        seance__date__lte=fin,
        seance__statut=Seance.Statut.PREVUE,
    ).exclude(Exists(venue)).exclude(Exists(reinscrite))


def retraits_a_qualifier(droits=None):
    """Retraits tardifs sans choix « Justifié / Non justifié » (annulations faites avec le lien de l'e-mail) de la
    période, sur les séances que l'agent voit. Ils ne comptent pas comme absences tant qu'un agent n'a pas choisi."""
    debut, fin = periode()
    seances = Seance.objects.filter(date__gte=debut, date__lte=fin, statut=Seance.Statut.PREVUE)
    if droits is not None:
        seances = droits.filtrer_seances(seances)
    venue = LignePointage.objects.filter(
        participant=OuterRef("participant"), feuille__seance=OuterRef("seance"), present=True
    )
    reinscrite = Inscription.objects.filter(
        participant=OuterRef("participant"), seance=OuterRef("seance"), statut=Inscription.Statut.INSCRIT
    )
    return (
        Inscription.objects.filter(
            statut=Inscription.Statut.RETIRE, retrait_tardif=True, retrait_justifie__isnull=True, seance__in=seances,
            participant__anonymise_le__isnull=True,
        )
        # Personne finalement venue ou réinscrite : l'annulation ne pourra jamais compter, rien à qualifier.
        .exclude(Exists(venue))
        .exclude(Exists(reinscrite))
        .select_related("participant", "seance__activite")
        .order_by("seance__date", "seance__heure_debut")
    )


def nombre_absences(participant, reference=None, parametres=None, activites=None):
    """Absences comptées sur la période ; `activites` (identifiants) limite le compte à ces activités (fiche vue par
    un animateur, RGP-10). Le seuil des absences répétées compte toujours toutes les activités."""
    debut, fin = periode(reference, parametres)
    pointages = _pointages_absents(debut, fin).filter(participant=participant)
    retraits = _retraits_non_justifies(debut, fin).filter(participant=participant)
    if activites is not None:
        pointages = pointages.filter(feuille__seance__activite_id__in=activites)
        retraits = retraits.filter(seance__activite_id__in=activites)
    return pointages.count() + retraits.count()


def seuil_atteint(participant, reference=None, parametres=None):
    parametres = parametres or Parametres.charger()
    return nombre_absences(participant, reference, parametres) >= parametres.seuil_absences


@dataclass
class Absence:
    seance: object
    nature: str  # « Absent au pointage » ou « Retrait tardif non justifié »


@dataclass
class PersonneAuSeuil:
    participant: Participant
    nombre: int
    a_confirmer: list = field(default_factory=list)


def personnes_au_seuil(reference=None, droits=None):
    """Liste simple (7.5) : personnes ayant atteint le seuil, avec leur nombre d'absences, décroissant.

    Le nombre compte toutes les activités (RG-21 : c'est lui qui rend les inscriptions « à confirmer »). Avec
    `droits` (l'agent qui regarde), la liste ne montre que les personnes qui ont une absence comptée ou une
    inscription « à confirmer » sur une activité qu'il peut lire, et seulement ces inscriptions-là : un agent limité
    à un site ne découvre pas les personnes ni les séances des autres sites (audit, constat DRO-05)."""
    parametres = Parametres.charger()
    debut, fin = periode(reference, parametres)
    seuil = parametres.seuil_absences
    compte = {}
    for ligne in _pointages_absents(debut, fin).values("participant").annotate(n=Count("id")):
        compte[ligne["participant"]] = compte.get(ligne["participant"], 0) + ligne["n"]
    for ligne in _retraits_non_justifies(debut, fin).values("participant").annotate(n=Count("id")):
        compte[ligne["participant"]] = compte.get(ligne["participant"], 0) + ligne["n"]
    anonymes = set(Participant.objects.filter(anonymise_le__isnull=False).values_list("pk", flat=True))
    ids = [pk for pk, n in compte.items() if n >= seuil and pk not in anonymes]
    a_confirmer_qs = Inscription.objects.filter(
        statut=Inscription.Statut.A_CONFIRMER, participant__anonymise_le__isnull=True
    )
    if droits is not None:
        lisibles = _activites_lisibles(droits)
        a_confirmer_qs = a_confirmer_qs.filter(seance__activite_id__in=lisibles)
        dans_ses_secteurs = set(
            _pointages_absents(debut, fin).filter(feuille__seance__activite_id__in=lisibles, participant_id__in=ids)
            .values_list("participant_id", flat=True)
        ) | set(
            _retraits_non_justifies(debut, fin).filter(seance__activite_id__in=lisibles, participant_id__in=ids)
            .values_list("participant_id", flat=True)
        )
        ids = [pk for pk in ids if pk in dans_ses_secteurs]
    participants = {p.pk: p for p in Participant.objects.filter(pk__in=ids)}
    a_confirmer = {}
    for inscription in a_confirmer_qs.select_related("seance__activite", "participant").order_by(
        "seance__date", "seance__heure_debut"
    ):
        a_confirmer.setdefault(inscription.participant_id, []).append(inscription)
    resultat = [PersonneAuSeuil(participants[pk], compte[pk], a_confirmer.get(pk, [])) for pk in ids]
    # Personnes avec des inscriptions « à confirmer » mais repassées sous le seuil (paramètre modifié…), ou dont les
    # absences sont toutes sur des activités que l'agent ne voit pas.
    for pk, liste in a_confirmer.items():
        if pk not in participants:
            resultat.append(PersonneAuSeuil(liste[0].participant, compte.get(pk, 0), liste))
    resultat.sort(key=lambda p: (-p.nombre, p.participant.nom, p.participant.prenom))
    return resultat


def _activites_lisibles(droits):
    return droits.activites_lisibles if droits.actif else set()


def dans_ses_secteurs(participant, droits, reference=None):
    """La personne a, sur la période, une absence comptée ou une inscription « à confirmer » sur une activité que
    l'agent peut lire (c'est-à-dire qu'elle figure dans sa liste des absences répétées)."""
    debut, fin = periode(reference)
    lisibles = _activites_lisibles(droits)
    return (
        _pointages_absents(debut, fin).filter(participant=participant, feuille__seance__activite_id__in=lisibles)
        .exists()
        or _retraits_non_justifies(debut, fin).filter(participant=participant, seance__activite_id__in=lisibles)
        .exists()
        or Inscription.objects.filter(
            participant=participant, statut=Inscription.Statut.A_CONFIRMER, seance__activite_id__in=lisibles
        ).exists()
    )


def detail(participant, reference=None, droits=None, activites=None):
    """Dates et activités des absences comptées (bouton « Voir le détail »). Avec `droits`, seulement celles des
    activités que l'agent peut lire (DRO-05) ; `activites` limite aussi aux activités de l'animateur (RGP-10)."""
    debut, fin = periode(reference)
    pointages = _pointages_absents(debut, fin).filter(participant=participant)
    retraits = _retraits_non_justifies(debut, fin).filter(participant=participant)
    if droits is not None:
        lisibles = _activites_lisibles(droits)
        pointages = pointages.filter(feuille__seance__activite_id__in=lisibles)
        retraits = retraits.filter(seance__activite_id__in=lisibles)
    if activites is not None:
        pointages = pointages.filter(feuille__seance__activite_id__in=activites)
        retraits = retraits.filter(seance__activite_id__in=activites)
    absences = [
        Absence(ligne.feuille.seance, "Absent(e) au pointage")
        for ligne in pointages.select_related("feuille__seance__activite")
    ]
    absences += [
        Absence(inscription.seance, "Retrait tardif non justifié")
        for inscription in retraits.select_related("seance__activite")
    ]
    absences.sort(key=lambda a: (a.seance.date, a.seance.heure_debut), reverse=True)
    return absences
