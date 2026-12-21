"""Participants (7.5) : liste et fiche, création, modification, renouvellement, absences répétées, à contacter.

Recherche par nom ou prénom : la liste complète est envoyée et filtrée sur l'appareil (aucun nom dans les adresses).
Les fiches désactivées restent consultables, en lecture seule.
"""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from core import consultations, journal, timeutils
from core.decorators import exige
from core.journal import C
from core.models import AContacter, Adhesion, Inscription, LignePointage, Parametres, Participant, Seance
from core.services import absences
from core.services import participants as services
from participants.forms import FicheForm, FormulesForm

Statut = Inscription.Statut


def _section(request):
    request.section = "participants"


def _liste(request, vue):
    annee = services.annee_courante()
    qs = Participant.objects.filter(anonymise_le__isnull=True, actif=(vue != "desactivees"))
    if request.droits.voit_seulement_ses_inscrits():
        qs = qs.filter(id__in=request.droits.participants_animes)  # animateur : ses inscrits, en lecture
    qs = qs.prefetch_related(
        Prefetch(
            "adhesions",
            queryset=Adhesion.objects.filter(annee=annee).prefetch_related("formules"),
            to_attr="adhesion_annee",
        )
    )
    return qs.order_by("nom", "prenom")


def _contexte_liste(request, vue="actives", selection=None):
    return {
        "personnes": _liste(request, vue),
        "vue": vue,
        "selection": selection,
        "annee": services.annee_courante(),
        "nb_a_contacter": AContacter.objects.filter(prevenu_le__isnull=True).count()
        if request.droits.peut_voir_a_contacter()
        else 0,
        "peut_modifier": request.droits.peut_modifier_participants(),
        "ses_inscrits": request.droits.voit_seulement_ses_inscrits(),
    }


def liste(request):
    _section(request)
    ses_inscrits = request.droits.voit_seulement_ses_inscrits()
    if not request.droits.peut_voir_participants() and not ses_inscrits:
        if request.droits.peut_voir_absences():
            return redirect("participants:absences")
        raise PermissionDenied
    vue = "desactivees" if request.GET.get("vue") == "desactivees" and not ses_inscrits else "actives"
    contexte = _contexte_liste(request, vue)
    consultations.noter(request, consultations.Type.LISTE, nombre=contexte["personnes"].count())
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
        {"participant": participant, "form": form, "annee_suivante": annee + 1, "deja": suivante is not None},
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
    ligne.prevenu_le = timeutils.now()
    ligne.prevenu_par = request.user
    ligne.save()
    journal.noter(request, C.EMAIL, "prevenu", f"Prévenu(e) : {ligne.get_raison_display()}",
                  participant=ligne.participant, seance=ligne.seance)
    messages.success(request, f"{ligne.participant.nom_affiche} : noté(e) comme prévenu(e).")
    return redirect("participants:a_contacter")


# --- Préparer le renouvellement de fin d'année (RG-25) -----------------------------------------------------


@exige(lambda d: d.peut_preparer_renouvellement())
def preparer_renouvellement(request):
    """Liste des fiches actives, une case à cocher par personne : « renouvelée pour l'année suivante »."""
    request.section = "administration"
    annee = services.annee_courante()
    suivante = annee + 1
    personnes = list(
        # Fiches limitées (RGP-13) : en lecture seule, ni renouvelées ni retirées du renouvellement ici.
        Participant.objects.filter(actif=True, anonymise_le__isnull=True, limitee_le__isnull=True)
        .prefetch_related(
            Prefetch("adhesions", queryset=Adhesion.objects.filter(annee__in=[annee, suivante])
                     .prefetch_related("formules"), to_attr="adhesions_utiles")
        )
        .order_by("nom", "prenom")
    )
    for p in personnes:
        p.adh_actuelle = next((a for a in p.adhesions_utiles if a.annee == annee), None)
        p.adh_suivante = next((a for a in p.adhesions_utiles if a.annee == suivante), None)
    ouvert = services.renouvellement_ouvert()
    if request.method == "POST" and ouvert:
        coches = set(request.POST.getlist("renouveler"))
        a_renouveler = [p for p in personnes if str(p.uuid) in coches and p.adh_suivante is None]
        a_annuler = [p for p in personnes if str(p.uuid) not in coches and p.adh_suivante is not None]
        sans_formule = [p for p in a_renouveler if p.adh_actuelle is None or not p.adh_actuelle.formules.all()]
        if request.POST.get("confirme") == "1":
            for p in a_renouveler:
                if p not in sans_formule:
                    services.renouveler(request.user, p, list(p.adh_actuelle.formules.all()), suivante)
            for p in a_annuler:
                services.annuler_renouvellement(request.user, p, suivante)
            messages.success(request, f"{len(a_renouveler) - len(sans_formule)} fiche(s) renouvelée(s), "
                                      f"{len(a_annuler)} renouvellement(s) annulé(s).")
            return redirect("participants:renouvellement")
        return render(request, "participants/renouvellement_recap.html", {
            "a_renouveler": a_renouveler, "a_annuler": a_annuler, "sans_formule": sans_formule,
            "coches": coches, "suivante": suivante,
        })
    consultations.noter(request, consultations.Type.RENOUVELLEMENT, nombre=len(personnes))
    return render(request, "participants/renouvellement.html", {
        "personnes": personnes,
        "annee": annee,
        "suivante": suivante,
        "ouvert": ouvert,
        "ouverture": services.date_ouverture_renouvellement(),
        "nb_renouvelees": sum(1 for p in personnes if p.adh_suivante),
    })
