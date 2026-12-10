"""Calcul des statistiques (7.6).

Définitions (docs/exigences.md, section 7.6) :
- séances retenues : séances non annulées dont la date est dans la période ;
- présents / absents : lignes des pointages validés ;
- personnes différentes : participants présents au moins une fois ;
- séances passées la durée de conservation (noms effacés) : comptées avec les nombres gardés sur la séance ; leurs
  présents ne peuvent plus entrer dans les personnes différentes ;
- taux de présence : présents ÷ (présents + absents) ;
- taux de remplissage : places occupées (inscrits) ÷ places proposées (capacités).
"""

import datetime as dt
from dataclasses import dataclass, field

from django.db.models import Count, Q

from core import timeutils
from core.models import Activite, Inscription, LignePointage, Seance


@dataclass
class StatActivite:
    activite: Activite
    nb_seances: int = 0
    places: int = 0
    occupees: int = 0
    presents: int = 0
    absents: int = 0
    personnes: int = 0
    seances: list = field(default_factory=list)

    @property
    def remplissage(self):
        return 100 * self.occupees / self.places if self.places else None

    @property
    def taux_presence(self):
        total = self.presents + self.absents
        return 100 * self.presents / total if total else None


@dataclass
class Statistiques:
    debut: dt.date
    fin: dt.date
    activites: list
    personnes: int
    en_attente: int
    seances_sans_noms: int = 0

    @property
    def presents(self):
        return sum(a.presents for a in self.activites)

    @property
    def absents(self):
        return sum(a.absents for a in self.activites)

    @property
    def nb_seances(self):
        return sum(a.nb_seances for a in self.activites)

    @property
    def remplissage(self):
        places = sum(a.places for a in self.activites)
        return 100 * sum(a.occupees for a in self.activites) / places if places else None

    @property
    def taux_presence(self):
        total = self.presents + self.absents
        return 100 * self.presents / total if total else None

    @property
    def plus_suivie(self):
        candidates = [a for a in self.activites if a.presents]
        return max(candidates, key=lambda a: a.presents) if candidates else None


def periode_prereglee(code, aujourd_hui=None):
    aujourd_hui = aujourd_hui or timeutils.today()
    if code == "mois_dernier":
        fin = aujourd_hui.replace(day=1) - dt.timedelta(days=1)
        return fin.replace(day=1), fin
    if code == "annee":
        return dt.date(aujourd_hui.year, 1, 1), dt.date(aujourd_hui.year, 12, 31)
    debut = aujourd_hui.replace(day=1)
    suivant = (debut + dt.timedelta(days=32)).replace(day=1)
    return debut, suivant - dt.timedelta(days=1)


def calculer(debut, fin, activites_autorisees, ensemble=None, avec_detail=False):
    activites = Activite.objects.filter(id__in=activites_autorisees).select_related("ensemble").order_by("nom")
    if ensemble is not None:
        activites = activites.filter(ensemble=ensemble)
    seances = Seance.objects.filter(
        activite__in=activites, date__gte=debut, date__lte=fin, statut=Seance.Statut.PREVUE
    )
    stats = {a.id: StatActivite(a) for a in activites}
    sans_noms = 0
    lignes = (
        seances.annotate(
            occ=Count("inscriptions", filter=Q(inscriptions__statut=Inscription.Statut.INSCRIT), distinct=True),
            pres=Count("feuille__lignes", filter=Q(feuille__lignes__present=True), distinct=True),
            abs=Count("feuille__lignes", filter=Q(feuille__lignes__present=False), distinct=True),
        )
        .select_related("lieu")
        .order_by("date", "heure_debut")
    )
    for seance in lignes:
        s = stats[seance.activite_id]
        s.nb_seances += 1
        s.places += seance.capacite
        # Séance passée la durée de conservation : plus de lignes, les nombres gardés les remplacent.
        s.occupees += seance.occ + (seance.inscrits_anonymes or 0)
        s.presents += seance.pres + (seance.presents_anonymes or 0)
        s.absents += seance.abs + (seance.absents_anonymes or 0)
        sans_noms += seance.anonymisee_le is not None
        if avec_detail:
            s.seances.append(seance)
    presences = LignePointage.objects.filter(present=True, feuille__seance__in=seances)
    for ligne in presences.values("feuille__seance__activite").annotate(n=Count("participant", distinct=True)):
        stats[ligne["feuille__seance__activite"]].personnes = ligne["n"]
    en_attente = Inscription.objects.filter(
        statut=Inscription.Statut.EN_ATTENTE, seance__activite__in=activites, seance__date__gte=timeutils.today()
    ).count()
    return Statistiques(
        debut=debut,
        fin=fin,
        activites=[s for s in stats.values() if s.nb_seances or s.activite.actif],
        personnes=presences.values("participant").distinct().count(),
        en_attente=en_attente,
        seances_sans_noms=sans_noms,
    )
