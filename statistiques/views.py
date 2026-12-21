"""Statistiques (7.6) : période libre (raccourcis : ce mois, mois dernier, cette année), filtre par site,
chiffres présentés comme des réponses à des questions, une carte par activité, export pour Excel."""

import uuid

from django.http import HttpResponse
from django.shortcuts import render

from core import journal, saisie
from core.decorators import exige
from core.journal import C
from core.models import Ensemble, Parametres
from statistiques import calculs, xlsx
from statistiques.xlsx import DATE, GRAS, POURCENT, TITRE, Cellule


def _parametres(request):
    raccourci = request.GET.get("periode", "")
    debut, fin = calculs.periode_prereglee(raccourci or "mois")
    if request.GET.get("debut") or request.GET.get("fin"):
        lus = (saisie.date(request.GET["debut"]) if request.GET.get("debut") else debut,
               saisie.date(request.GET["fin"]) if request.GET.get("fin") else fin)
        if None in lus:  # date mal formée ou hors de la plage utile : la période par défaut
            debut, fin = calculs.periode_prereglee("mois")
        else:
            debut, fin = lus
            raccourci = ""
    if fin < debut:
        debut, fin = fin, debut
    valeur = request.GET.get("site")
    ensemble = Ensemble.objects.filter(uuid=valeur).first() if _uuid(valeur) else None
    return debut, fin, ensemble, (raccourci or ("" if request.GET.get("debut") else "mois"))


def _uuid(valeur):
    try:
        uuid.UUID(str(valeur))
    except (TypeError, ValueError):
        return False
    return True


def _requete(debut, fin, ensemble):
    parties = [f"debut={debut.isoformat()}", f"fin={fin.isoformat()}"]
    if ensemble:
        parties.append(f"site={ensemble.uuid}")
    return "&".join(parties)


@exige(lambda d: d.peut_voir_statistiques())
def accueil(request):
    request.section = "statistiques"
    debut, fin, ensemble, raccourci = _parametres(request)
    stats = calculs.calculer(debut, fin, request.droits.activites_lisibles, ensemble)
    for a in stats.activites:
        a.remplissage_classe = f"w{min(100, round((a.remplissage or 0) / 5) * 5)}"
    return render(
        request,
        "statistiques/accueil.html",
        {
            "stats": stats,
            "debut": debut,
            "fin": fin,
            "raccourci": raccourci,
            "ensemble": ensemble,
            "ensembles": Ensemble.objects.filter(actif=True),
            "requete": _requete(debut, fin, ensemble),
            "duree_conservation": Parametres.charger().conservation_participants_mois,
        },
    )


def _pct(valeur):
    return None if valeur is None else valeur / 100


@exige(lambda d: d.peut_voir_statistiques())
def exporter(request):
    """Fichier .xlsx : un onglet de synthèse et un onglet de détail par activité."""
    debut, fin, ensemble, _ = _parametres(request)
    stats = calculs.calculer(debut, fin, request.droits.activites_lisibles, ensemble, avec_detail=True)
    perimetre = ensemble.nom if ensemble else "Tous les sites"
    synthese = [
        [Cellule("Statistiques — Activités Seniors", TITRE)],
        ["Période", Cellule(debut, DATE), Cellule(fin, DATE)],
        ["Site", perimetre],
        [],
        [Cellule("Question", GRAS), Cellule("Réponse", GRAS)],
        ["Combien de présences sur la période ?", stats.presents],
        ["Combien d’absences au pointage ?", stats.absents],
        ["Combien de personnes différentes sont venues ?", stats.personnes]
        + ([f"sans les {stats.seances_sans_noms} séance(s) passée(s) la durée de conservation (noms effacés)"]
           if stats.seances_sans_noms else []),
        ["Les personnes inscrites viennent-elles ? (taux de présence)", Cellule(_pct(stats.taux_presence), POURCENT)],
        ["Les activités sont-elles remplies ? (taux de remplissage)", Cellule(_pct(stats.remplissage), POURCENT)],
        ["Combien de séances ?", stats.nb_seances],
        ["Combien de personnes attendent une place (séances à venir) ?", stats.en_attente],
        [],
        [Cellule(t, GRAS) for t in ("Activité", "Site", "Séances", "Places", "Inscrits", "Remplissage",
                                    "Présents", "Absents", "Taux de présence", "Personnes différentes")],
    ]
    for a in stats.activites:
        synthese.append([
            a.activite.nom, a.activite.ensemble.nom, a.nb_seances, a.places, a.occupees,
            Cellule(_pct(a.remplissage), POURCENT), a.presents, a.absents, Cellule(_pct(a.taux_presence), POURCENT),
            a.personnes,
        ])
    feuilles = [("Synthèse", synthese, [58, 26, 12, 10, 10, 14, 10, 10, 16, 20])]
    for a in stats.activites:
        lignes = [
            [Cellule(a.activite.nom, TITRE)],
            [Cellule(t, GRAS) for t in ("Date", "Début", "Fin", "Lieu", "Places", "Inscrits", "Présents", "Absents",
                                        "Remplissage")],
        ]
        for s in a.seances:
            lignes.append([
                Cellule(s.date, DATE), s.heure_debut.strftime("%H:%M"), s.heure_fin.strftime("%H:%M"),
                str(s.lieu or ""), s.capacite, s.occ, s.pres, s.abs,
                Cellule(s.occ / s.capacite if s.capacite else None, POURCENT),
            ])
        feuilles.append((a.activite.nom, lignes, [12, 8, 8, 28, 9, 9, 9, 9, 13]))
    contenu = xlsx.classeur(feuilles, titre=f"Statistiques {debut:%d/%m/%Y} – {fin:%d/%m/%Y}")
    journal.noter(request, C.PARAMETRES, "export_statistiques",
                  f"Export des statistiques du {debut:%d/%m/%Y} au {fin:%d/%m/%Y} ({perimetre})")
    reponse = HttpResponse(
        contenu, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    reponse["Content-Disposition"] = f'attachment; filename="statistiques-{debut:%Y-%m-%d}-{fin:%Y-%m-%d}.xlsx"'
    return reponse
