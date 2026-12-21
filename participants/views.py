"""Participants (7.5) : liste et fiche, création, modification, renouvellement, absences répétées, à contacter.

Liste paginée (50 fiches par page) et recherche par nom ou prénom faite par le serveur, à partir de 2 lettres
(MET-04) : seules les fiches montrées sont envoyées. Le texte cherché n'est jamais dans l'adresse (le journal du
serveur web garde les adresses) : il part dans l'en-tête X-Recherche (recherche.js) ou dans un formulaire POST (sans
JavaScript). Une fiche s'ouvre sans recharger la liste. Les fiches désactivées restent consultables, en lecture seule.
"""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from core import consultations, saisie, timeutils
from core.decorators import exige
from core.models import AContacter, Adhesion, Inscription, LignePointage, Parametres, Participant, Seance
from core.recherche import LONGUEUR_MIN, PAR_PAGE, RESULTATS_MAX, chercher, normaliser, texte_cherche  # noqa: F401
from core.services import absences
from core.services import participants as services
from participants.forms import FicheForm, FormulesForm

Statut = Inscription.Statut


def _section(request):
    request.section = "participants"


def _liste(request, vue):
    """Fiches que ce compte peut voir dans la liste (animateur sans accès aux fiches : ses inscrits seulement)."""
    qs = Participant.objects.filter(anonymise_le__isnull=True, actif=(vue != "desactivees"))
    if request.droits.voit_seulement_ses_inscrits():
        qs = qs.filter(id__in=request.droits.participants_animes)  # animateur : ses inscrits, en lecture
    return qs.order_by("nom", "prenom", "pk")


def _avec_adhesions(qs):
    return qs.prefetch_related(
        Prefetch(
            "adhesions",
            queryset=Adhesion.objects.filter(annee=services.annee_courante()).prefetch_related("formules"),
            to_attr="adhesion_annee",
        )
    )


def _fiches_montrees(request, qs, texte):
    """Fiches à montrer : résultats de la recherche (50 au plus), ou une page de la liste."""
    if len(texte) >= LONGUEUR_MIN:
        ids = chercher(qs, texte)
        personnes = list(_avec_adhesions(qs.filter(pk__in=ids[:RESULTATS_MAX])))
        return {"personnes": personnes, "q": texte, "nb_resultats": len(ids), "trop": len(ids) > RESULTATS_MAX,
                "page": None}
    page = Paginator(_avec_adhesions(qs), PAR_PAGE).get_page(request.GET.get("page"))
    return {"personnes": list(page.object_list), "q": texte, "page": page}


def _contexte_liste(request, vue="actives", selection=None):
    return {
        "vue": vue,
        "selection": selection,
        "annee": services.annee_courante(),
        "nb_a_contacter": AContacter.objects.filter(prevenu_le__isnull=True).count()
        if request.droits.peut_voir_a_contacter()
        else 0,
        "peut_modifier": request.droits.peut_modifier_participants(),
        "ses_inscrits": request.droits.voit_seulement_ses_inscrits(),
        "total": _liste(request, vue).count(),
        "longueur_min": LONGUEUR_MIN,
    }


def _vue(request, ses_inscrits):
    demandee = request.POST.get("vue") if request.method == "POST" else request.GET.get("vue")
    return "desactivees" if demandee == "desactivees" and not ses_inscrits else "actives"


def liste(request):
    _section(request)
    ses_inscrits = request.droits.voit_seulement_ses_inscrits()
    if not request.droits.peut_voir_participants() and not ses_inscrits:
        if request.droits.peut_voir_absences():
            return redirect("participants:absences")
        raise PermissionDenied
    vue = _vue(request, ses_inscrits)
    contexte = _contexte_liste(request, vue)
    contexte.update(_fiches_montrees(request, _liste(request, vue), texte_cherche(request)))
    consultations.noter(request, consultations.Type.LISTE, nombre=len(contexte["personnes"]))
    if "X-Recherche" in request.headers or request.POST.get("fragment") == "1":
        return render(request, "participants/_liste_fiches.html", contexte)  # recherche.js : la liste seule
    return render(request, "participants/liste.html", contexte)


def _historique(participant, activites=None):
    """40 dernières lignes (présences, absences, retraits) ; `activites` limite aux activités de l'animateur."""
    pointages = LignePointage.objects.filter(participant=participant)
    inscriptions = participant.inscriptions.all()
    if activites is not None:
        pointages = pointages.filter(feuille__seance__activite_id__in=activites)
        inscriptions = inscriptions.filter(seance__activite_id__in=activites)
    lignes = [
        {
            "date": ligne.feuille.seance.date,
            "heure": ligne.feuille.seance.heure_debut,
            "activite": ligne.feuille.seance.activite,
            "type": "present" if ligne.present else "absent",
            "seance": ligne.feuille.seance,
        }
        for ligne in pointages.select_related("feuille__seance__activite").order_by("-feuille__seance__date")[:40]
    ]
    # Séances où la personne est finalement venue ou réinscrite : un retrait tardif n'y compte jamais (RG-21).
    sans_effet = set(
        inscriptions.filter(statut=Statut.INSCRIT).values_list("seance_id", flat=True)
    ) | set(pointages.filter(present=True).values_list("feuille__seance_id", flat=True))
    for inscription in (
        inscriptions.filter(statut=Statut.RETIRE)
        .exclude(motif_retrait="Séance annulée")
        .select_related("seance__activite")
        .order_by("-seance__date")[:40]
    ):
        lignes.append(
            {
                "date": inscription.seance.date,
                "heure": inscription.seance.heure_debut,
                "activite": inscription.seance.activite,
                "type": "retrait",
                "inscription": inscription,
                "seance": inscription.seance,
                "sans_effet": inscription.retrait_tardif and (
                    inscription.seance_id in sans_effet or inscription.seance.statut != Seance.Statut.PREVUE
                ),
            }
        )
    lignes.sort(key=lambda x: (x["date"], x["heure"]), reverse=True)
    return lignes[:40]


def contexte_fiche(request, participant):
    annee = services.annee_courante()
    debut, fin = absences.periode()
    droits = request.droits
    # Animateur sans accès aux fiches : seulement ce qui se passe dans les activités qu'il anime (RGP-10).
    activites = droits.activites_de_la_fiche()
    inscriptions = participant.inscriptions.all()
    pointages = LignePointage.objects.filter(participant=participant)
    a_contacter = participant.a_contacter.filter(prevenu_le__isnull=True)
    if activites is not None:
        inscriptions = inscriptions.filter(seance__activite_id__in=activites)
        pointages = pointages.filter(feuille__seance__activite_id__in=activites)
        a_contacter = a_contacter.filter(seance__activite_id__in=activites)
    a_venir = list(
        inscriptions.exclude(statut=Statut.RETIRE)
        .filter(seance__date__gte=timeutils.today())
        .select_related("seance__activite")
        .order_by("seance__date", "seance__heure_debut")
    )
    for inscription in a_venir:
        inscription.lien = droits.peut_voir_activites() and droits.peut_voir_seance(inscription.seance)
    # Activités suivies (étiquettes sous le nom, comme le prototype) et les 3 prochaines séances, le reste replié.
    activites_suivies = list(dict.fromkeys(i.seance.activite for i in a_venir))
    historique = _historique(participant, activites)
    for ligne in historique:
        if ligne["type"] == "retrait":
            ligne["peut_justifier"] = droits.peut_gerer_seance(ligne["seance"])
    return {
        "participant": participant,
        "adhesion": services.adhesion(participant, annee),
        "adhesion_suivante": services.adhesion(participant, annee + 1),
        "annee": annee,
        "a_venir": a_venir[:3],
        "a_venir_suite": a_venir[3:],
        "activites_suivies": activites_suivies,
        "nb_presences": pointages.filter(
            present=True, feuille__seance__date__gte=debut, feuille__seance__date__lte=fin
        ).count(),
        "nb_absences": absences.nombre_absences(participant, activites=activites),
        "periode": (debut, fin),
        "limite_a_ses_activites": activites is not None,
        "historique": historique,
        "coordonnees": request.droits.peut_voir_coordonnees(participant),
        # Utilisation des données limitée (RGP-13) : fiche en lecture seule.
        "peut_modifier": request.droits.peut_modifier_participants() and participant.actif
        and participant.limitee_le is None,
        "peut_reactiver": request.droits.peut_modifier_participants()
        and Parametres.charger().reactivation_fiches  # désactivé par défaut
        and not participant.actif
        and not participant.anonymise_le
        and participant.limitee_le is None,
        "renouvellement_ouvert": services.renouvellement_ouvert(),
        "ouverture_renouvellement": services.date_ouverture_renouvellement(),
        "a_contacter": a_contacter.select_related("seance__activite"),
    }


def _participant(request, uuid, modification=False):
    participant = get_object_or_404(Participant, uuid=uuid, anonymise_le__isnull=True)
    if not request.droits.peut_voir_fiche(participant):
        raise PermissionDenied
    if modification and participant.limitee_le is not None:
        raise PermissionDenied  # utilisation des données limitée (RGP-13) : fiche en lecture seule
    return participant


def fiche(request, uuid):
    _section(request)
    participant = _participant(request, uuid)
    vue = "actives" if participant.actif else "desactivees"
    contexte = _contexte_liste(request, vue, selection=participant)
    contexte["personnes"] = None  # la liste n'est pas renvoyée avec la fiche (MET-04) : recherche seulement
    contexte.update(contexte_fiche(request, participant))
    consultations.noter(request, consultations.Type.FICHE, participant)
    return render(request, "participants/liste.html", contexte)


@exige(lambda d: d.peut_modifier_participants())
def creer(request):
    _section(request)
    annee = services.annee_courante()
    form = FicheForm(request.POST or None, annee=annee, homonymes=services.homonymes,
                     peut_voir_fiche=request.droits.peut_voir_fiche,
                     avec_coordonnees=request.droits.peut_saisir_coordonnees_nouvelle_fiche())
    if request.method == "POST" and form.is_valid():
        participant = services.creer(request.user, form.cleaned_data, form.cleaned_data["formules"])
        messages.success(request, "Fiche créée.")
        suite = request.POST.get("suite", "")
        if suite.startswith("/activites/seance/") and suite.endswith("/inscrire/"):
            return redirect(f"{suite}{participant.uuid}/")
        return redirect("participants:fiche", uuid=participant.uuid)
    return render(
        request, "participants/fiche_form.html", {"form": form, "annee": annee, "suite": request.GET.get("suite", "")}
    )


@exige(lambda d: d.peut_modifier_participants())
def modifier(request, uuid):
    _section(request)
    participant = _participant(request, uuid, modification=True)
    if not participant.actif:
        raise PermissionDenied
    annee = services.annee_courante()
    adh = services.adhesion(participant, annee)
    coordonnees = request.droits.peut_voir_coordonnees(participant)
    form = FicheForm(
        request.POST or None,
        instance=participant,
        annee=annee,
        homonymes=lambda nom, prenom: services.homonymes(nom, prenom, sauf=participant),
        initial={"formules": list(adh.formules.all()) if adh else []},
        avec_coordonnees=coordonnees,
        peut_voir_fiche=request.droits.peut_voir_fiche,
    )
    if request.method == "POST" and form.is_valid():
        donnees = {c: form.cleaned_data[c] for c in services.CHAMPS_FICHE if c in form.cleaned_data}
        participant.refresh_from_db()
        services.modifier(request.user, participant, donnees, form.cleaned_data["formules"])
        messages.success(request, "Fiche enregistrée.")
        return redirect("participants:fiche", uuid=participant.uuid)
    consultations.noter(request, consultations.Type.MODIFICATION, participant)  # formulaire prérempli
    return render(request, "participants/fiche_form.html", {
        "form": form, "annee": annee, "participant": participant, "coordonnees": coordonnees,
    })


@exige(lambda d: d.peut_preparer_renouvellement())
def renouveler(request, uuid):
    """RG-25 : renouveler une fiche pour l'année suivante (à partir de mi-décembre)."""
    _section(request)
    participant = _participant(request, uuid, modification=True)
    if not participant.actif or not services.renouvellement_ouvert():
        raise PermissionDenied
    annee = services.annee_courante()
    suivante = services.adhesion(participant, annee + 1)
    actuelle = services.adhesion(participant, annee)
    initial = list((suivante or actuelle).formules.all()) if (suivante or actuelle) else []
    form = FormulesForm(request.POST or None, initial={"formules": initial})
    if request.method == "POST":
        if request.POST.get("annuler") == "1":
            services.annuler_renouvellement(request.user, participant)
            messages.success(request, "Renouvellement annulé.")
            return redirect("participants:fiche", uuid=participant.uuid)
        if form.is_valid():
            services.renouveler(request.user, participant, form.cleaned_data["formules"])
            messages.success(request, f"Fiche renouvelée pour {annee + 1}.")
            return redirect("participants:fiche", uuid=participant.uuid)
    return render(
        request,
        "participants/renouveler.html",
        {"participant": participant, "form": form, "annee_suivante": annee + 1, "deja": suivante is not None,
         "formules_suivante": [f.nom for f in suivante.formules.all()] if suivante else []},
    )


@exige(lambda d: d.peut_modifier_participants())
def reactiver(request, uuid):
    _section(request)
    participant = _participant(request, uuid, modification=True)
    if participant.actif:
        return redirect("participants:fiche", uuid=participant.uuid)
    if not Parametres.charger().reactivation_fiches:
        raise PermissionDenied  # par défaut, la fiche désactivée reste en lecture seule
    form = FormulesForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        services.reactiver(request.user, participant, form.cleaned_data["formules"])
        messages.success(request, "Fiche réactivée.")
        return redirect("participants:fiche", uuid=participant.uuid)
    return render(
        request,
        "participants/reactiver.html",
        {"participant": participant, "form": form, "annee": services.annee_courante()},
    )


# --- Absences répétées (7.5, RG-21 à RG-23) ---------------------------------------------------------------


@exige(lambda d: d.peut_voir_absences())
def absences_repetees(request):
    _section(request)
    parametres = Parametres.charger()
    debut, fin = absences.periode()
    a_qualifier = list(absences.retraits_a_qualifier(request.droits))
    for inscription in a_qualifier:
        inscription.peut_justifier = request.droits.peut_gerer_seance(inscription.seance)
    # DRO-05 : seulement les personnes et les séances des activités que l'agent peut lire ; le détail d'une personne
    # demande l'accès à sa fiche.
    personnes = absences.personnes_au_seuil(droits=request.droits)
    activites = request.droits.activites_de_la_fiche()
    if activites is not None:
        # Animateur sans accès aux fiches (RGP-10) : ses inscrits seulement, sans le nombre d'absences prises
        # ailleurs ; leurs inscriptions à confirmer dans ses activités.
        animes = request.droits.participants_animes
        personnes = [p for p in personnes if p.participant.pk in animes]
        for personne in personnes:
            personne.a_confirmer = [i for i in personne.a_confirmer if i.seance.activite_id in activites]
    for personne in personnes:
        personne.voir_detail = request.droits.peut_voir_fiche(personne.participant)
    return render(
        request,
        "participants/absences.html",
        {
            "personnes": personnes,
            "limite_a_ses_activites": activites is not None,
            "seuil": parametres.seuil_absences,
            "periode": (debut, fin),
            "voir_fiches": request.droits.peut_voir_participants(),
            "a_qualifier": a_qualifier,
            "delai": parametres.delai_retrait_heures,
        },
    )


@exige(lambda d: d.peut_voir_absences())
def absence_detail(request, uuid):
    _section(request)
    participant = get_object_or_404(Participant, uuid=uuid, anonymise_le__isnull=True)
    # DRO-05 : le détail d'une personne précise demande l'accès à sa fiche, et ne montre que les séances des
    # activités que l'agent peut lire ; pour l'animateur sans accès aux fiches, ses activités seulement (RGP-10).
    if not request.droits.peut_voir_fiche(participant):
        raise PermissionDenied
    activites = request.droits.activites_de_la_fiche()
    a_confirmer = (
        participant.inscriptions.filter(
            statut=Statut.A_CONFIRMER, seance__activite_id__in=request.droits.activites_lisibles
        )
        .select_related("seance__activite")
        .order_by("seance__date")
    )
    if activites is not None:
        # Animateur sans accès aux fiches (RGP-10) : leurs absences et inscriptions dans ses activités.
        a_confirmer = a_confirmer.filter(seance__activite_id__in=activites)
    for inscription in a_confirmer:
        inscription.peut_confirmer = request.droits.peut_confirmer_inscription(inscription)
    visibles = absences.detail(participant, droits=request.droits, activites=activites)
    consultations.noter(request, consultations.Type.ABSENCES, participant)
    return render(
        request,
        "participants/absence_detail.html",
        {
            "participant": participant,
            "absences": visibles,
            # Nombre d'absences comptées ailleurs : pas pour l'animateur sans accès aux fiches (RGP-10).
            "autres": 0 if activites is not None else max(absences.nombre_absences(participant) - len(visibles), 0),
            "limite_a_ses_activites": activites is not None,
            "a_confirmer": a_confirmer,
            "periode": absences.periode(),
            "voir_fiche": request.droits.peut_voir_fiche(participant),
            "retour": reverse("participants:absence_detail", args=[participant.uuid]),
        },
    )


# --- À contacter (RG-20) ----------------------------------------------------------------------------------


@exige(lambda d: d.peut_voir_a_contacter())
def a_contacter(request):
    _section(request)
    lignes = list(
        AContacter.objects.filter(prevenu_le__isnull=True).select_related("participant", "seance__activite", "email")
    )
    for ligne in lignes:
        ligne.coordonnees = request.droits.peut_voir_coordonnees(ligne.participant)
    for participant in {ligne.participant for ligne in lignes if ligne.coordonnees}:
        consultations.noter(request, consultations.Type.A_CONTACTER, participant)  # coordonnées affichées
    recents = AContacter.objects.filter(prevenu_le__isnull=False).select_related(
        "participant", "seance__activite", "prevenu_par"
    ).order_by("-prevenu_le")[:20]
    return render(
        request,
        "participants/a_contacter.html",
        {"lignes": lignes, "recents": recents, "peut_marquer": request.droits.peut_marquer_prevenu()},
    )


@exige(lambda d: d.peut_marquer_prevenu())
def marquer_prevenu(request, uuid):
    if request.method != "POST":
        return redirect("participants:a_contacter")
    ligne = get_object_or_404(AContacter, uuid=uuid, prevenu_le__isnull=True)
    if services.marquer_prevenu(request, ligne):
        messages.success(request, f"{ligne.participant.nom_affiche} : noté(e) comme prévenu(e).")
    return redirect("participants:a_contacter")


# --- Préparer le renouvellement de fin d'année (RG-25) -----------------------------------------------------


def _fiches_renouvellement():
    # Fiches limitées (RGP-13) : en lecture seule, ni renouvelées ni retirées du renouvellement ici.
    return Participant.objects.filter(actif=True, anonymise_le__isnull=True, limitee_le__isnull=True).order_by(
        "nom", "prenom", "pk")


def _avec_adhesions_utiles(qs, annee, suivante):
    personnes = list(qs.prefetch_related(
        Prefetch("adhesions", queryset=Adhesion.objects.filter(annee__in=[annee, suivante])
                 .prefetch_related("formules"), to_attr="adhesions_utiles")
    ))
    for p in personnes:
        p.adh_actuelle = next((a for a in p.adhesions_utiles if a.annee == annee), None)
        p.adh_suivante = next((a for a in p.adhesions_utiles if a.annee == suivante), None)
    return personnes


@exige(lambda d: d.peut_preparer_renouvellement())
def preparer_renouvellement(request):
    """Fiches actives, une case à cocher par personne : « renouvelée pour l'année suivante ». Liste paginée (50 par
    page) ou résultats d'une recherche (MET-04) : l'enregistrement ne concerne que les fiches affichées (champ
    « affiches »), jamais celles des autres pages."""
    request.section = "administration"
    annee = services.annee_courante()
    suivante = annee + 1
    base = _fiches_renouvellement()
    ouvert = services.renouvellement_ouvert()
    # DES-05 : filtre « pas encore renouvelées » (GET ou champ caché du formulaire).
    vue = "a_faire" if (request.POST.get("vue") or request.GET.get("vue")) == "a_faire" else ""
    toutes = base
    if vue:
        base = base.exclude(adhesions__annee=suivante)
    tout_filtre = request.method == "POST" and ouvert and request.POST.get("tout_filtre") == "1"
    if request.method == "POST" and ouvert and "chercher" not in request.POST:
        if tout_filtre:
            # « Cocher tout le monde » sur tout le filtre : le serveur reprend la liste, la confirmation est chiffrée.
            personnes = _avec_adhesions_utiles(base, annee, suivante)
            coches = {str(p.uuid) for p in personnes}
            affiches = []
        else:
            affiches = [u for u in (saisie.identifiant(v)
                                    for v in request.POST.getlist("affiches")[:RESULTATS_MAX * 2]) if u is not None]
            personnes = _avec_adhesions_utiles(toutes.filter(uuid__in=affiches), annee, suivante)
            coches = set(request.POST.getlist("renouveler"))
        a_renouveler = [p for p in personnes if str(p.uuid) in coches and p.adh_suivante is None]
        a_annuler = [p for p in personnes if str(p.uuid) not in coches and p.adh_suivante is not None]
        sans_formule = [p for p in a_renouveler if p.adh_actuelle is None or not p.adh_actuelle.formules.all()]
        attendu = request.POST.get("nombre_attendu", "")
        if request.POST.get("confirme") == "1" and tout_filtre and attendu != str(len(a_renouveler)):
            # La liste a changé depuis le récapitulatif : on le montre de nouveau avec le nouveau chiffre.
            request.POST = request.POST.copy()
            request.POST["confirme"] = ""
        if request.POST.get("confirme") == "1":
            for p in a_renouveler:
                if p not in sans_formule:
                    services.renouveler(request.user, p, list(p.adh_actuelle.formules.all()), suivante)
            for p in a_annuler:
                services.annuler_renouvellement(request.user, p, suivante)
            messages.success(request, f"{len(a_renouveler) - len(sans_formule)} fiche(s) renouvelée(s), "
                                      f"{len(a_annuler)} renouvellement(s) annulé(s).")
            retour = []
            if vue:
                retour.append("vue=a_faire")
            if not tout_filtre and request.POST.get("page", "").isdigit():
                retour.append(f"page={request.POST['page']}")
            return redirect(reverse("participants:renouvellement") + ("?" + "&".join(retour) if retour else ""))
        return render(request, "participants/renouvellement_recap.html", {
            "a_renouveler": a_renouveler, "a_annuler": a_annuler, "sans_formule": sans_formule,
            "coches": coches, "suivante": suivante, "affiches": [str(p.uuid) for p in personnes],
            "page_retour": request.POST.get("page", "") if request.POST.get("page", "").isdigit() else "",
            "tout_filtre": tout_filtre, "vue": vue, "annee_actuelle": annee,
            "nb_a_faire": len(a_renouveler) - len(sans_formule),
        })
    texte = texte_cherche(request) if "chercher" in request.POST else ""
    if len(texte) >= LONGUEUR_MIN:
        ids = chercher(base, texte)
        personnes = _avec_adhesions_utiles(base.filter(pk__in=ids[:RESULTATS_MAX]), annee, suivante)
        page, recherche = None, {"q": texte, "nb_resultats": len(ids), "trop": len(ids) > RESULTATS_MAX}
    else:
        page = Paginator(base, PAR_PAGE).get_page(request.GET.get("page"))
        personnes = _avec_adhesions_utiles(base.filter(pk__in=[p.pk for p in page.object_list]), annee, suivante)
        recherche = {"q": texte}
    consultations.noter(request, consultations.Type.RENOUVELLEMENT, nombre=len(personnes))
    return render(request, "participants/renouvellement.html", {
        "personnes": personnes,
        "page": page,
        **recherche,
        "longueur_min": LONGUEUR_MIN,
        "annee": annee,
        "suivante": suivante,
        "ouvert": ouvert,
        "ouverture": services.date_ouverture_renouvellement(),
        "total": toutes.count(),
        "nb_renouvelees": toutes.filter(adhesions__annee=suivante).distinct().count(),
        "vue": vue,
        "nb_filtre": base.count(),
    })
