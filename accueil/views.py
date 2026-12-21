"""Accueil « Activités du jour » (7.1) et pointage (7.2)."""

import datetime as dt
import hashlib
import json

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from core import recherche, saisie, timeutils
from core.feries import ferie
from core.models import (
    AContacter,
    Adhesion,
    EnvoiHorsConnexion,
    FeuillePointage,
    Inscription,
    Parametres,
    Participant,
    Seance,
)
from core.services import absences, annee
from core.services import hors_connexion as hors_ligne
from core.services import inscriptions as regles
from core.services import pointage as services

Statut = Inscription.Statut


def _jour(request):
    return saisie.date(request.GET.get("jour")) or timeutils.today()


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
    if request.droits.seulement_administration():
        # Profil sans séance ni fiche (DPO) : il travaille dans l'administration, il y arrive directement.
        return redirect("administration:accueil")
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
        seance.pointable = request.droits.peut_pointer(seance)
        seance.consultable = request.droits.peut_voir_activites() and request.droits.peut_voir_seance(seance)
    # Bandeau : du lundi au vendredi, plus le samedi et le dimanche s'il y a une séance visible (comme le calendrier).
    week_end = set(
        request.droits.filtrer_seances(Seance.objects.filter(date__gte=lundi + dt.timedelta(days=5),
                                                             date__lte=lundi + dt.timedelta(days=6)))
        .values_list("date", flat=True)
    )
    nb_jours = 5
    if lundi + dt.timedelta(days=6) in week_end or choisi.weekday() >= 5:
        nb_jours = 7  # un jour de week-end choisi : les deux jours restent accessibles
    elif lundi + dt.timedelta(days=5) in week_end:
        nb_jours = 6
    jours = [lundi + dt.timedelta(days=i) for i in range(nb_jours)]
    a_contacter = 0
    if request.droits.peut_voir_a_contacter():
        # Une personne peut avoir plusieurs messages en attente : on compte les personnes.
        a_contacter = (AContacter.objects.filter(prevenu_le__isnull=True)
                       .values("participant").distinct().count())
    a_qualifier = absences.retraits_a_qualifier(request.droits).count() if request.droits.peut_voir_absences() else 0
    # Pointage hors connexion : seulement pour un compte qui peut pointer une séance prévue aujourd'hui.
    aujourdhui = request.droits.filtrer_seances(
        Seance.objects.filter(date=timeutils.today(), statut=Seance.Statut.PREVUE).select_related("activite")
    )
    hors_connexion = any(request.droits.peut_pointer(s) for s in aujourdhui)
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
            "a_qualifier": a_qualifier,
            "delai_retrait": Parametres.charger().delai_retrait_heures,
            "maintenant": maintenant,
            "hors_connexion": hors_connexion,
            "a_renouveler": annee.bandeau(request.droits),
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


def _ecart_avec_un_autre_appareil(request, contexte, seance):
    """Pointage validé (ou corrigé) sur un autre appareil depuis l'ouverture de cette liste : rien n'est écrasé sans
    montrer ce qui changerait par rapport au pointage enregistré, relu à l'instant."""
    feuille = services.feuille_de(seance)
    lignes = services.lignes_a_afficher(seance, feuille)
    presences = _presences_du_formulaire(request.POST, lignes)
    absents = [ligne.participant for ligne in lignes if not presences[ligne.participant.pk]]
    enregistre = {ligne.participant_id: ligne.present for ligne in feuille.lignes.all()} if feuille else {}
    changements = []
    for ligne in lignes:
        avant, apres = enregistre.get(ligne.participant.pk), presences[ligne.participant.pk]
        if avant is not None and avant != apres:
            changements.append((ligne.participant, avant, apres))
    return render(request, "accueil/pointage_confirmer.html", {
        **contexte, "lignes": lignes, "presences": presences, "absents": absents,
        "nb_presents": len(lignes) - len(absents), "correction": True, "post": request.POST,
        "ecart_appareil": True, "changements": changements,
        "version_feuille": str(feuille.version) if feuille is not None else "",
        "valide_par": feuille.valide_par_libelle if feuille else None,
    })


def pointage(request, uuid):
    request.section = "accueil"
    seance = _seance_pointable(request, uuid)
    retour = reverse("accueil:jour") + f"?jour={seance.date.isoformat()}"
    contexte = {"seance": seance, "retour": retour}
    if seance.annulee:
        return render(request, "accueil/pointage_ferme.html", {**contexte, "raison": "annulee"})
    if seance.anonymisee_le is not None:
        return render(request, "accueil/pointage_ferme.html", {**contexte, "raison": "anonymisee"})
    if not services.ouvert(seance):
        return render(request, "accueil/pointage_ferme.html", {**contexte, "raison": "futur"})
    feuille = services.feuille_de(seance)
    correction = feuille is not None and (request.GET.get("corriger") == "1" or request.method == "POST")
    if feuille is not None and not correction:
        return render(request, "accueil/pointage_fait.html", {**contexte, "feuille": feuille,
                                                               "resume": services.resume(feuille)})
    lignes = services.lignes_a_afficher(seance, feuille)
    version = str(feuille.version) if feuille is not None else ""
    if request.method == "POST":
        presences = _presences_du_formulaire(request.POST, lignes)
        absents = [ligne.participant for ligne in lignes if not presences[ligne.participant.pk]]
        if "version" in request.POST and request.POST["version"] != version and request.POST.get("ecart_vu") != "1":
            return _ecart_avec_un_autre_appareil(request, contexte, seance)
        if request.POST.get("confirme") != "1":
            return render(request, "accueil/pointage_confirmer.html", {
                **contexte, "lignes": lignes, "presences": presences, "absents": absents,
                "nb_presents": len(lignes) - len(absents), "correction": correction, "post": request.POST,
                "version_feuille": request.POST.get("version", version),
            })
        try:
            if feuille is None:
                services.valider(request.user, seance, presences)
                messages.success(request, "Pointage enregistré.")
            else:
                corrections = services.corriger(request.user, seance, presences,
                                                version_attendue=request.POST.get("version"))
                messages.success(request, f"Pointage corrigé ({len(corrections)} changement(s)).")
        except services.ErreurPointage as erreur:
            if erreur.code in ("deja_valide", "ecart_version"):
                # Validé ou corrigé sur un autre appareil au même moment : vérifié sous verrou, rien n'a été écrit.
                return _ecart_avec_un_autre_appareil(request, contexte, seance)
            messages.error(request, erreur.message)
        return redirect("accueil:pointage", uuid=seance.uuid)
    if getattr(request, "voir_comme", None):
        autres = services.ouvertures_ailleurs(seance, appareil(request))  # aperçu en lecture seule : rien noté
    else:
        autres = services.noter_ouverture(seance, request.user, appareil(request))
    return render(request, "accueil/pointage.html", {
        **contexte,
        "lignes": lignes,
        "correction": correction,
        "version_feuille": version,
        "autres_ouvertures": autres,
        "places_libres": regles.places_libres(seance),
        "complet": regles.places_libres(seance) <= 0,
        "ajout_autorise": request.droits.peut_ajouter_sur_place(seance),
    })


def ajouter(request, uuid):
    """RG-14 / RG-15 : ajouter une personne sur place (fiche existante, s'il reste de la place)."""
    request.section = "accueil"
    seance = _seance_pointable(request, uuid)
    if not request.droits.peut_ajouter_sur_place(seance):
        raise PermissionDenied  # fiches visibles, ou animateur désigné pour l'activité (RG-14)
    url_pointage = reverse("accueil:pointage", args=[seance.uuid])
    if seance.annulee or not services.ouvert(seance):
        return redirect(url_pointage)
    if services.feuille_de(seance) is not None:
        url_pointage += "?corriger=1"
    if request.method == "POST" and "chercher" not in request.POST:
        try:
            # Une seule transaction : si l'ajout est refusé (séance complète…), la fiche rapide n'est pas gardée.
            with transaction.atomic():
                if request.POST.get("rapide") == "1":
                    if not request.droits.peut_modifier_participants():
                        raise PermissionDenied
                    nom = request.POST.get("nom", "").strip()[:100]
                    prenom = request.POST.get("prenom", "").strip()[:100]
                    if not nom or not prenom:
                        raise services.ErreurPointage("vide", "Le nom et le prénom sont obligatoires.")
                    choix = request.POST.get("formule", "")
                    valable = choix.isascii() and choix.isdigit()  # « ² » est un chiffre pour isdigit()
                    formule = seance.activite.formules.filter(pk=choix).first() if valable else None
                    participant = services.creer_fiche_rapide(request.user, nom, prenom, seance, formule)
                else:
                    choisi = saisie.identifiant(request.POST.get("participant"))
                    participant = get_object_or_404(Participant, uuid=choisi)
                services.ajouter_sur_place(request.user, seance, participant,
                                           depasser=request.POST.get("depasser") == "1")
        except services.ErreurPointage as erreur:
            messages.error(request, erreur.message)
        else:
            messages.success(request, f"{participant.nom_affiche} est ajouté(e).")
        return redirect(url_pointage)
    deja = set(seance.inscriptions.filter(statut=Statut.INSCRIT).values_list("participant_id", flat=True))
    # Seulement les personnes qui ont, pour l'année de la séance, une adhésion valide avec une formule de l'activité
    # (RG-01, RG-02) : les autres seraient refusées.
    personnes = (
        Participant.objects.filter(actif=True, limitee_le__isnull=True).exclude(pk__in=deja)
        .filter(adhesions__annee=seance.date.year, adhesions__formules__in=seance.activite.formules.all())
        .exclude(adhesions__annee=seance.date.year, adhesions__statut=Adhesion.Statut.DESACTIVEE)
        .distinct()
    )
    liste = recherche.montrer(request, personnes.order_by("nom", "prenom", "pk"))
    return render(request, "accueil/pointage_ajouter.html", {
        "seance": seance,
        **liste,
        "places_libres": regles.places_libres(seance),
        "rapide": services.creation_rapide_autorisee() and request.droits.peut_modifier_participants(),
        "formules": seance.activite.formules.order_by("nom"),
        "retour": url_pointage,
    })


# --- Hors connexion (section 10) ----------------------------------------------------------------------


def hors_connexion(request):
    """Page de pointage hors connexion : elle s'affiche à partir des données gardées sur l'appareil.

    Le service worker la garde en mémoire ; sans réseau, elle remplace toute page demandée.
    """
    request.section = "accueil"
    return render(request, "accueil/hors_connexion.html")


def donnees_hors_connexion(request):
    """Séances du jour et noms des inscrits (jamais de coordonnées), à garder sur l'appareil, avec la date limite
    signée de leur usage sans réseau (DRO-08)."""
    reponse = JsonResponse(hors_ligne.donnees_pour_l_appareil(request))
    reponse["Cache-Control"] = "no-store"
    return reponse


def jeton(request):
    """Jeton CSRF frais pour l'envoi différé (et vérification que la session est encore ouverte)."""
    return JsonResponse({"jeton": get_token(request), "agent": str(request.user.uuid)})


# Message montré sur la tablette pour chaque cause de refus (MET-02).
MOTIFS_REFUS = {
    "format": "Envoi refusé : le pointage reçu est illisible.",
    "inconnue": "Envoi refusé : cette séance n’existe plus.",
    "droits": "Envoi refusé : vous ne pouvez pas pointer cette séance.",
    "conservation": "Envoi refusé : la durée de conservation de cette séance est dépassée, ses données sont effacées.",
    "jeton": "Envoi refusé : ce pointage doit être envoyé par l’agent qui l’a fait, en se reconnectant sur "
    "cette tablette.",
    "identifiant": "Envoi refusé : identifiant déjà utilisé, la tablette en choisit un autre.",
    hors_ligne.MOTIF_ANNULEE: "Séance annulée : le pointage n’a pas été enregistré.",
    hors_ligne.MOTIF_PAS_COMMENCEE: "La séance n’avait pas encore commencé : le pointage n’a pas été enregistré.",
    hors_ligne.MOTIF_FERME: "Le pointage de cette séance n’est pas ouvert : il n’a pas été enregistré.",
    hors_ligne.APRES_FIN_DE_SESSION: "Ce pointage a été fait sur la tablette après la fin de la période sans réseau "
    "(date limite dépassée) : il n’a pas été enregistré.",
}
# Issues après lesquelles la tablette retire le pointage de sa file : il est enregistré, ou gardé par le serveur
# avec une suite à donner (écart) ou déjà réglée.
_ISSUES_TERMINEES = {"applique", "identique", "conflit", "retenu", "ecarte", "repris"}


@require_POST
def envoyer(request):
    """Réception d'un pointage fait hors connexion. Réponse : issue, motif, message, et `garder` (vrai : la tablette
    garde le pointage avec « Réessayer » et « Abandonner », MET-02)."""
    try:
        corps = json.loads(request.body.decode("utf-8"))
        if not isinstance(corps, dict):
            raise hors_ligne.EnvoiInvalide("format")
        envoi = hors_ligne.recevoir(request.user, request.droits, corps, requete=request)
    except ValueError:
        return JsonResponse({"issue": "refuse", "motif": "format", "message": MOTIFS_REFUS["format"],
                             "garder": True}, status=400)
    except hors_ligne.EnvoiInvalide as erreur:
        # La tablette garde le pointage refusé (celui d'un collègue refusé pour « droits » ou « jeton » reste pour
        # lui : il pourra l'envoyer en se reconnectant, hors-connexion.js).
        return JsonResponse({"issue": "refuse", "motif": erreur.motif, "garder": True,
                             "message": MOTIFS_REFUS.get(erreur.motif, "Envoi refusé.")}, status=400)
    Issue = EnvoiHorsConnexion.Issue
    messages_issue = {
        Issue.APPLIQUE: "Pointage enregistré.",
        Issue.IDENTIQUE: "Ce pointage était déjà enregistré, à l’identique.",
        Issue.CONFLIT: "Ce pointage avait déjà été validé sur un autre appareil, avec des "
        "différences : choisissez la version à garder.",
        Issue.REPRIS: "Ce pointage a été appliqué au pointage depuis « Écarts hors connexion ».",
        Issue.RETENU: "Écart déjà réglé : la version de cette tablette a été retenue.",
        Issue.ECARTE: "Écart déjà réglé : le pointage validé sur un autre appareil a été conservé.",
    }
    motif = envoi.donnees.get("motif", "")
    garder = False
    if envoi.issue == Issue.REFUSE and envoi.resolu_le is not None:
        motif = "laisse"
        message = "Ce pointage refusé a été laissé de côté depuis « Écarts hors connexion »."
    elif envoi.issue == Issue.REFUSE:
        garder = True
        message = (MOTIFS_REFUS.get(motif, "Ce pointage n’a pas pu être enregistré.")
                   + " Il est aussi gardé dans « Écarts hors connexion », où il peut être appliqué au pointage.")
    else:
        message = messages_issue.get(envoi.issue, "Déjà traité.")
    a_verifier = envoi.donnees.get("a_verifier") or {}
    if envoi.issue == Issue.APPLIQUE and a_verifier:
        message += " " + _texte_a_verifier(a_verifier)
    return JsonResponse({
        "issue": envoi.issue,
        "motif": motif,
        "message": message,
        "garder": garder,
        "ecart": reverse("accueil:ecart", args=[envoi.uuid]) if envoi.issue in (Issue.CONFLIT, Issue.REFUSE)
        and not envoi.resolu_le else "",
    })


def _texte_a_verifier(a_verifier):
    nb = len(a_verifier.get("presentes_par_defaut", []))
    parties = []
    if nb:
        parties.append(f"{nb} personne{'s' if nb > 1 else ''} inscrite{'s' if nb > 1 else ''} après le "
                       f"chargement de la tablette, notée{'s' if nb > 1 else ''} présente{'s' if nb > 1 else ''} "
                       "par défaut")
    nb = len(a_verifier.get("retirees_vues_presentes", []))
    if nb:
        parties.append(f"{nb} personne{'s' if nb > 1 else ''} retirée{'s' if nb > 1 else ''} entre-temps mais "
                       "cochée" + ("s" if nb > 1 else "") + " présente" + ("s" if nb > 1 else "")
                       + " sur la tablette (à ajouter sur place si elle est venue)")
    return "À vérifier dans le pointage de la séance : " + " ; ".join(parties) + "."


def _ecarts_visibles(request, issues):
    """Envois hors connexion de ces issues, sur les activités que l'agent peut pointer : tri fait en base (le droit
    est ensuite vérifié sur chaque séance). Les données envoyées par l'appareil (colonne la plus lourde) ne sont pas
    chargées : la liste ne les montre pas."""
    return (
        EnvoiHorsConnexion.objects.filter(issue__in=issues, seance__activite_id__in=request.droits.activites_pointables)
        .select_related("seance__activite", "agent", "resolu_par")
        .defer("donnees")
        .order_by("-recu_le")
    )


def ecarts(request):
    request.section = "accueil"
    Issue = EnvoiHorsConnexion.Issue
    a_regler = _ecarts_visibles(request, [Issue.CONFLIT])
    refuses = _ecarts_visibles(request, [Issue.REFUSE]).filter(resolu_le__isnull=True)
    regles = (_ecarts_visibles(request, [Issue.RETENU, Issue.ECARTE, Issue.REPRIS, Issue.REFUSE])
              .filter(resolu_le__isnull=False).order_by("-resolu_le")[:20])
    return render(request, "accueil/ecarts.html", {
        "a_regler": [e for e in a_regler if request.droits.peut_pointer(e.seance)],
        "refuses": [e for e in refuses if request.droits.peut_pointer(e.seance)],
        "regles": [e for e in regles if request.droits.peut_pointer(e.seance)],
    })


def ecart(request, uuid):
    request.section = "accueil"
    Issue = EnvoiHorsConnexion.Issue
    envoi = get_object_or_404(EnvoiHorsConnexion.objects.select_related("seance__activite", "agent"), uuid=uuid)
    if not request.droits.peut_pointer(envoi.seance):
        raise PermissionDenied
    if request.method == "POST" and envoi.issue == Issue.CONFLIT:
        retenir = request.POST.get("choix") == "appareil"
        hors_ligne.resoudre(request.user, envoi, retenir)
        messages.success(request, "Version de cet appareil retenue." if retenir else "Pointage déjà validé conservé.")
        return redirect("accueil:ecarts")
    if request.method == "POST" and envoi.issue == Issue.REFUSE and envoi.resolu_le is None:
        # MET-02 : envoi refusé, appliqué au pointage ou laissé de côté par un agent qui peut pointer la séance.
        try:
            if request.POST.get("choix") == "appliquer":
                envoi = hors_ligne.appliquer_refuse(request.user, envoi)
                message = "Pointage appliqué."
                if envoi.donnees.get("a_verifier"):
                    message += " " + _texte_a_verifier(envoi.donnees["a_verifier"])
                messages.success(request, message)
            else:
                hors_ligne.laisser_refuse(request.user, envoi)
                messages.success(request, "Envoi refusé laissé de côté : le pointage n’a pas changé.")
        except services.ErreurPointage as erreur:
            messages.error(request, str(erreur))
            return redirect("accueil:ecart", uuid=envoi.uuid)
        return redirect("accueil:ecarts")
    if envoi.issue in (Issue.REFUSE, Issue.REPRIS):
        return _envoi_refuse(request, envoi)
    ids = [e[0] for e in envoi.donnees.get("ecart", [])]
    participants = {p.pk: p for p in Participant.objects.filter(pk__in=ids)}
    lignes = [(participants.get(pid), avant, appareil) for pid, avant, appareil in envoi.donnees.get("ecart", [])]
    feuille = services.feuille_de(envoi.seance)
    return render(request, "accueil/ecart.html", {"envoi": envoi, "lignes": lignes, "feuille": feuille})


def _envoi_refuse(request, envoi):
    """Envoi refusé : présences reçues de la tablette, cause du refus, pointage déjà validé s'il y en a un."""
    recues = envoi.donnees.get("presences") or {}
    uuids = []
    for texte in recues:
        valeur = saisie.identifiant(texte)
        if valeur is not None:
            uuids.append(valeur)
    # Seules les personnes liées à la séance (inscription ou ligne du pointage) sont nommées : un envoi fabriqué ne fait
    # pas apparaître d'autres noms.
    liees = Participant.objects.filter(Q(inscriptions__seance=envoi.seance)
                                       | Q(pointages__feuille__seance=envoi.seance))
    personnes = {str(p.uuid): p for p in liees.filter(uuid__in=uuids).distinct()}
    lignes = sorted(((personnes.get(texte), bool(present)) for texte, present in recues.items()),
                    key=lambda ligne: (ligne[0] is None, ligne[0].nom_affiche.lower() if ligne[0] else ""))
    feuille = services.feuille_de(envoi.seance)
    return render(request, "accueil/envoi_refuse.html", {
        "envoi": envoi, "lignes": lignes, "feuille": feuille,
        "nb_presents": sum(1 for _, present in lignes if present),
        "motif": MOTIFS_REFUS.get(envoi.donnees.get("motif", ""), "Ce pointage n’a pas pu être enregistré."),
        "applicable": services.ouvert(envoi.seance),
    })
