"""Accueil « Activités du jour » (7.1) et pointage (7.2)."""

import datetime as dt
import hashlib

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from core import timeutils
from core.feries import ferie
from core.models import AContacter, FeuillePointage, Inscription, Participant, Seance
from core.services import inscriptions as regles
from core.services import pointage as services

Statut = Inscription.Statut


def _jour(request):
    try:
        return dt.date.fromisoformat(request.GET.get("jour", ""))
    except ValueError:
        return timeutils.today()


def etat(seance, maintenant):
    """État affiché sur l'accueil : fait, a_faire, en_cours, plus_tard (aujourd'hui), a_venir, annulee."""
    if seance.annulee:
        return "annulee"
    if seance.pointee:
        return "fait"
    if seance.fin <= maintenant:
        return "a_faire"
    if seance.debut <= maintenant:
        return "en_cours"
    if seance.date == maintenant.astimezone(timeutils.PARIS).date():
        return "plus_tard"
    return "a_venir"


def jour(request):
    """Activités du jour, avec un bandeau des jours de la semaine pour regarder avant et après."""
    request.section = "accueil"
    choisi = _jour(request)
    lundi = timeutils.lundi_de(choisi)
    maintenant = timeutils.now()
    seances = list(
        request.droits.filtrer_seances(Seance.objects.filter(date=choisi))
        .select_related("activite", "lieu", "feuille")
        .annotate(
            nb_inscrits=Count("inscriptions", filter=Q(inscriptions__statut=Statut.INSCRIT), distinct=True),
            nb_presents=Count("feuille__lignes", filter=Q(feuille__lignes__present=True), distinct=True),
        )
        .order_by("heure_debut")
    )
    for seance in seances:
        seance.pointee = _a_une_feuille(seance)
        seance.etat = etat(seance, maintenant)
    jours = [lundi + dt.timedelta(days=i) for i in range(5)]
    if choisi.weekday() >= 5:
        jours.append(choisi)
    a_contacter = 0
    if request.droits.peut_voir_a_contacter():
        a_contacter = AContacter.objects.filter(prevenu_le__isnull=True).count()
    return render(
        request,
        "accueil/jour.html",
        {
            "seances": seances,
            "choisi": choisi,
            "jours": jours,
            "aujourd_hui": timeutils.today(),
            "precedente": lundi - dt.timedelta(weeks=1),
            "suivante": lundi + dt.timedelta(weeks=1),
            "ferie": ferie(choisi),
            "a_contacter": a_contacter,
            "maintenant": maintenant,
        },
    )


def _a_une_feuille(seance):
    try:
        return seance.feuille is not None
    except FeuillePointage.DoesNotExist:
        return False


# --- Pointage --------------------------------------------------------------------------------------------


def _seance_pointable(request, uuid):
    seance = get_object_or_404(Seance.objects.select_related("activite", "lieu"), uuid=uuid)
    if not request.droits.peut_pointer(seance):
        raise PermissionDenied
    return seance


def appareil(request):
    """Identifiant de l'appareil (empreinte de la clé de session, jamais la clé elle-même)."""
    cle = request.session.session_key or ""
    return hashlib.sha256(cle.encode("ascii")).hexdigest()[:32]


def _presences_du_formulaire(post, lignes):
    presences = {}
    for ligne in lignes:
        valeur = post.get(f"etat-{ligne.participant.uuid}")
        presences[ligne.participant.pk] = valeur != "absent"
    return presences


def pointage(request, uuid):
    request.section = "accueil"
    seance = _seance_pointable(request, uuid)
    retour = reverse("accueil:jour") + f"?jour={seance.date.isoformat()}"
    contexte = {"seance": seance, "retour": retour}
    if seance.annulee:
        return render(request, "accueil/pointage_ferme.html", {**contexte, "raison": "annulee"})
    if not services.ouvert(seance):
        return render(request, "accueil/pointage_ferme.html", {**contexte, "raison": "futur"})
    feuille = services.feuille_de(seance)
    correction = feuille is not None and (request.GET.get("corriger") == "1" or request.method == "POST")
    if feuille is not None and not correction:
        return render(request, "accueil/pointage_fait.html", {**contexte, "feuille": feuille,
                                                               "resume": services.resume(feuille)})
    lignes = services.lignes_a_afficher(seance, feuille)
    if request.method == "POST":
        presences = _presences_du_formulaire(request.POST, lignes)
        absents = [ligne.participant for ligne in lignes if not presences[ligne.participant.pk]]
        if request.POST.get("confirme") != "1":
            return render(request, "accueil/pointage_confirmer.html", {
                **contexte, "lignes": lignes, "presences": presences, "absents": absents,
                "nb_presents": len(lignes) - len(absents), "correction": correction, "post": request.POST,
            })
        try:
            if feuille is None:
                services.valider(request.user, seance, presences)
                messages.success(request, "Pointage enregistré.")
            else:
                corrections = services.corriger(request.user, seance, presences)
                messages.success(request, f"Pointage corrigé ({len(corrections)} changement(s)).")
        except services.ErreurPointage as erreur:
            messages.error(request, erreur.message)
        return redirect("accueil:pointage", uuid=seance.uuid)
    autres = services.noter_ouverture(seance, request.user, appareil(request))
    return render(request, "accueil/pointage.html", {
        **contexte,
        "lignes": lignes,
        "correction": correction,
        "autres_ouvertures": autres,
        "places_libres": regles.places_libres(seance),
        "peut_ajouter": regles.places_libres(seance) > 0,
    })


def ajouter(request, uuid):
    """RG-14 / RG-15 : ajouter une personne sur place (fiche existante, s'il reste de la place)."""
    request.section = "accueil"
    seance = _seance_pointable(request, uuid)
    url_pointage = reverse("accueil:pointage", args=[seance.uuid])
    if seance.annulee or not services.ouvert(seance):
        return redirect(url_pointage)
    if services.feuille_de(seance) is not None:
        url_pointage += "?corriger=1"
    if request.method == "POST":
        try:
            if request.POST.get("rapide") == "1":
                participant = services.creer_fiche_rapide(
                    request.user, request.POST.get("nom", "")[:100], request.POST.get("prenom", "")[:100]
                )
            else:
                participant = get_object_or_404(Participant, uuid=request.POST.get("participant"))
            if not participant.nom or not participant.prenom:
                raise services.ErreurPointage("vide", "Le nom et le prénom sont obligatoires.")
            services.ajouter_sur_place(request.user, seance, participant)
        except services.ErreurPointage as erreur:
            messages.error(request, erreur.message)
        else:
            messages.success(request, f"{participant.nom_affiche} est ajouté(e).")
        return redirect(url_pointage)
    deja = set(seance.inscriptions.filter(statut=Statut.INSCRIT).values_list("participant_id", flat=True))
    return render(request, "accueil/pointage_ajouter.html", {
        "seance": seance,
        "personnes": Participant.objects.filter(actif=True).exclude(pk__in=deja).order_by("nom", "prenom"),
        "places_libres": regles.places_libres(seance),
        "rapide": services.creation_rapide_autorisee(),
        "retour": url_pointage,
    })


def ecarts(request):
    """Écarts entre un pointage fait hors connexion et un pointage déjà validé (complété au lot 8)."""
    raise PermissionDenied
