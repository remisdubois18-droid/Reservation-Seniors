"""Écran « Activités » : calendrier de la semaine (7.3), gestion d'une séance en onglets (7.4), inscriptions.

C'est l'agent qui inscrit les usagers (il n'y a pas d'espace usager). Parcours : l'agent touche une séance →
« Inscrire une personne » → il tape le nom ou le prénom → la fiche apparaît (formule, adhésion, autres
inscriptions) → confirmation.
"""

import datetime as dt

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from accounts.services import suite_sure
from activites.forms import (
    AnnulerSeanceForm,
    InscriptionForm,
    ModifierSeanceForm,
    RetraitForm,
    SeanceForm,
    SeancesRepeteesForm,
)
from core import recherche, saisie, timeutils
from core.decorators import exige
from core.feries import ferie
from core.models import AContacter, Activite, Adhesion, Inscription, Parametres, Participant, Seance
from core.services import inscriptions as regles
from core.services import pointage
from core.services import seances as services_seances

Statut = Inscription.Statut


def _section(request):
    request.section = "activites"


def _seance_visible(request, uuid):
    seance = get_object_or_404(Seance.objects.select_related("activite", "lieu", "intervenant"), uuid=uuid)
    if not request.droits.peut_voir_seance(seance):
        raise PermissionDenied
    return seance


def _seance_geree(request, uuid):
    seance = _seance_visible(request, uuid)
    if not request.droits.peut_gerer_seance(seance):
        raise PermissionDenied
    return seance


def _lundi(request):
    return timeutils.lundi_de(saisie.date(request.GET.get("semaine")) or timeutils.today())


def _avec_comptes(queryset):
    return queryset.annotate(
        nb_inscrits=Count("inscriptions", filter=Q(inscriptions__statut=Statut.INSCRIT)),
        nb_attente=Count("inscriptions", filter=Q(inscriptions__statut=Statut.EN_ATTENTE)),
        nb_a_confirmer=Count(
            "inscriptions", filter=Q(inscriptions__statut=Statut.A_CONFIRMER, inscriptions__place_reservee=True)
        ),
    )


def places_affichees(seance, a_confirmer_reserve):
    occupees = seance.nb_inscrits + (seance.nb_a_confirmer if a_confirmer_reserve else 0)
    return max(0, seance.capacite - occupees)


# --- Calendrier de la semaine (7.3) ------------------------------------------------------------------


@exige(lambda d: d.peut_voir_activites())
def semaine(request):
    _section(request)
    lundi = _lundi(request)
    dimanche = lundi + dt.timedelta(days=6)
    seances = list(
        _avec_comptes(
            request.droits.filtrer_seances(
                Seance.objects.filter(date__gte=lundi, date__lte=dimanche).select_related("activite", "lieu")
            )
        ).order_by("date", "heure_debut")
    )
    reserve = Parametres.charger().a_confirmer_reserve_place
    maintenant = timeutils.now()
    for seance in seances:
        seance.places = places_affichees(seance, reserve)
        seance.passee = seance.fin <= maintenant
    jours_affiches = 5
    if any(s.date.weekday() == 6 for s in seances):
        jours_affiches = 7
    elif any(s.date.weekday() == 5 for s in seances):
        jours_affiches = 6
    jours = []
    for i in range(jours_affiches):
        jour = lundi + dt.timedelta(days=i)
        jours.append({"date": jour, "ferie": ferie(jour), "seances": [s for s in seances if s.date == jour]})
    return render(
        request,
        "activites/semaine.html",
        {
            "jours": jours,
            "lundi": lundi,
            "vendredi": lundi + dt.timedelta(days=jours_affiches - 1),
            "precedente": lundi - dt.timedelta(weeks=1),
            "suivante": lundi + dt.timedelta(weeks=1),
            "cette_semaine": timeutils.lundi_de(timeutils.today()),
            "aujourd_hui": timeutils.today(),
            "peut_creer": request.droits.peut_creer_seances(),
            "peut_gerer_activites": request.droits.peut_gerer_referentiels(),
            "nb_colonnes": jours_affiches,
        },
    )


# --- Gestion d'une séance (7.4) -----------------------------------------------------------------------


@exige(lambda d: d.peut_voir_activites())
def seance(request, uuid):
    _section(request)
    seance = _seance_visible(request, uuid)
    onglet = request.GET.get("onglet", "inscrits")
    if onglet not in ("inscrits", "attente", "seance"):
        onglet = "inscrits"
    if seance.anonymisee_le is not None:
        onglet = "seance"  # durée de conservation passée : plus de liste de personnes, seulement les nombres
    inscrits = list(
        seance.inscriptions.filter(statut=Statut.INSCRIT)
        .select_related("participant", "depassement_autorise_par")
        .order_by("cree_le", "id")
    )
    attente = list(regles.liste_attente(seance).select_related("participant"))
    a_confirmer = list(seance.inscriptions.filter(statut=Statut.A_CONFIRMER).select_related("participant"))
    for inscription in [*inscrits, *attente, *a_confirmer]:
        inscription.fiche_visible = request.droits.peut_voir_fiche(inscription.participant)
    occupees = regles.places_occupees(seance)
    if seance.anonymisee_le is not None:
        occupees = seance.inscrits_anonymes or 0
    libres = max(0, seance.capacite - occupees)
    gere = request.droits.peut_gerer_seance(seance)
    commencee = seance.est_commencee()
    return render(
        request,
        "activites/seance.html",
        {
            "seance": seance,
            "onglet": onglet,
            "inscrits": inscrits,
            "attente": attente,
            "a_confirmer": a_confirmer,
            "occupees": occupees,
            "libres": libres,
            "remplissage": min(100, round(100 * occupees / seance.capacite) // 5 * 5) if seance.capacite else 0,
            "peut_gerer": gere and not seance.annulee,
            "peut_inscrire": gere and not seance.annulee and not commencee,
            "peut_pointer": request.droits.peut_pointer(seance) and pointage.ouvert(seance),
            # Séance commencée : une personne arrivée au dernier moment s'ajoute encore (RG-14, ajout sur place).
            "peut_ajouter_sur_place": pointage.ouvert(seance) and request.droits.peut_ajouter_sur_place(seance),
            "commencee": commencee,
            "peut_modifier_activite": request.droits.peut_regler_activite(seance.activite),
            "animee_par": animee_par(seance),
            "salle_partagee": [] if seance.annulee else services_seances.salle_occupee(
                seance.lieu, seance.date, seance.heure_debut, seance.heure_fin, exclure=seance),
            "ferie": ferie(seance.date),
        },
    )


def animee_par(seance):
    """Animateurs de l'activité (collègues qui ont un compte), puis l'intervenant extérieur de la séance."""
    noms = [a.nom_complet for a in seance.activite.animateurs.filter(is_active=True).order_by("nom_complet")]
    if seance.intervenant:
        noms.append(f"{seance.intervenant.nom} (intervenant extérieur)")
    return noms


# --- Création de séances ------------------------------------------------------------------------------


def _activites_modifiables(request):
    return Activite.objects.filter(actif=True, id__in=request.droits.activites_modifiables).select_related("ensemble")


@exige(lambda d: d.peut_creer_seances())
def choisir_activite(request):
    _section(request)
    repetees = request.GET.get("repetees") == "1"
    return render(
        request,
        "activites/choisir_activite.html",
        {"activites": _activites_modifiables(request), "repetees": repetees, "semaine": request.GET.get("semaine", "")},
    )


def _activite_modifiable(request, uuid):
    activite = get_object_or_404(Activite, uuid=uuid, actif=True)
    if not request.droits.peut_modifier_activite(activite):
        raise PermissionDenied
    return activite


def _valeurs_par_defaut(activite, jour=None):
    return {
        "date": jour or timeutils.today(),
        "premier_jour": jour or timeutils.today(),
        "heure_debut": dt.time(10, 0),
        "heure_fin": dt.time(11, 0),
        "lieu": activite.lieu_defaut,
        "intervenant": activite.intervenant_defaut,
        "capacite": activite.capacite_defaut,
        "sauter_feries": True,
    }


@exige(lambda d: d.peut_creer_seances())
def nouvelle_seance(request, uuid):
    _section(request)
    activite = _activite_modifiable(request, uuid)
    form = SeanceForm(request.POST or None, initial=_valeurs_par_defaut(activite), activite=activite)
    contexte = {"form": form, "activite": activite, "repetees": False}
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        autres = services_seances.salle_occupee(d["lieu"], d["date"], d["heure_debut"], d["heure_fin"])
        cle = services_seances.cle_salle(d["lieu"], d["heure_debut"], d["heure_fin"], d["date"])
        if autres and request.POST.get("salle_confirmee") != cle:
            # Salle déjà prise à ce moment : on montre qui l'occupe et on demande de choisir.
            return render(request, "activites/seance_form.html",
                          {**contexte, "salle_conflits": [(d["date"], autres)], "cle_salle": cle})
        seance = services_seances.creer(
            request.user, activite, d["date"], d["heure_debut"], d["heure_fin"], d["lieu"], d["intervenant"],
            d["capacite"],
        )
        if autres:
            services_seances.noter_salle_partagee(request.user, seance, autres)
        messages.success(request, "Séance créée.")
        return redirect("activites:seance", uuid=seance.uuid)
    return render(request, "activites/seance_form.html", contexte)


@exige(lambda d: d.peut_creer_seances())
def seances_repetees(request, uuid):
    _section(request)
    activite = _activite_modifiable(request, uuid)
    initial = _valeurs_par_defaut(activite)
    initial["dernier_jour"] = dt.date(timeutils.today().year, 12, 31)
    form = SeancesRepeteesForm(request.POST or None, initial=initial, activite=activite)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        dates, sautees = services_seances.dates_repetees(d["premier_jour"], d["dernier_jour"], d["sauter_feries"])
        conflits = services_seances.salle_occupee_dates(d["lieu"], dates, d["heure_debut"], d["heure_fin"])
        cle = services_seances.cle_salle(d["lieu"], d["heure_debut"], d["heure_fin"], *[c[0] for c in conflits])
        salle_ok = not conflits or request.POST.get("salle_confirmee") == cle
        if request.POST.get("confirme") == "1" and salle_ok:
            try:
                creees = services_seances.creer_repetees(
                    request.user, activite, d["premier_jour"], d["dernier_jour"], d["heure_debut"], d["heure_fin"],
                    d["lieu"], d["intervenant"], d["capacite"], d["sauter_feries"],
                )
            except services_seances.ErreurSeance as erreur:
                form.add_error(None, erreur.message)
            else:
                par_date = dict(conflits)
                for seance in creees:
                    if seance.date in par_date:
                        services_seances.noter_salle_partagee(request.user, seance, par_date[seance.date])
                nb = len(creees)
                messages.success(request, f"{nb} séance créée." if nb == 1 else f"{nb} séances créées.")
                return redirect(reverse("activites:semaine") + f"?semaine={creees[0].date.isoformat()}")
        else:
            return render(
                request,
                "activites/repetees_recap.html",
                {"form": form, "activite": activite, "dates": dates, "sautees": sautees, "donnees": d,
                 "salle_conflits": conflits, "cle_salle": cle},
            )
    return render(request, "activites/seance_form.html", {"form": form, "activite": activite, "repetees": True})


# --- Modifier / annuler une séance --------------------------------------------------------------------


def modifier_seance(request, uuid):
    _section(request)
    seance = _seance_geree(request, uuid)
    if seance.annulee or seance.est_commencee():
        messages.info(request, "Cette séance ne peut plus être modifiée.")
        return redirect(reverse("activites:seance", args=[seance.uuid]) + "?onglet=seance")
    minimum = services_seances.capacite_minimale(seance)
    initial = {
        "heure_debut": seance.heure_debut,
        "heure_fin": seance.heure_fin,
        "lieu": seance.lieu,
        "intervenant": seance.intervenant,
        "capacite": seance.capacite,
    }
    form = ModifierSeanceForm(request.POST or None, initial=initial, minimum=minimum, activite=seance.activite,
                              lieu_actuel=seance.lieu)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        lignes = services_seances.changements(
            seance, d["heure_debut"], d["heure_fin"], d["lieu"], d["intervenant"], d["capacite"]
        )
        if not lignes:
            messages.info(request, "Rien n’a changé.")
            return redirect(reverse("activites:seance", args=[seance.uuid]) + "?onglet=seance")
        autres = services_seances.salle_occupee(d["lieu"], seance.date, d["heure_debut"], d["heure_fin"],
                                                exclure=seance)
        # Déjà accepté si la salle et l'horaire ne changent pas (le conflit existait avant la modification).
        inchange = d["lieu"] == seance.lieu and d["heure_debut"] == seance.heure_debut \
            and d["heure_fin"] == seance.heure_fin
        cle = services_seances.cle_salle(d["lieu"], d["heure_debut"], d["heure_fin"], seance.date)
        salle_ok = not autres or inchange or request.POST.get("salle_confirmee") == cle
        if request.POST.get("confirme") == "1" and salle_ok:
            try:
                lignes, prevenus = services_seances.modifier(
                    request.user, seance, d["heure_debut"], d["heure_fin"], d["lieu"], d["intervenant"], d["capacite"]
                )
            except services_seances.ErreurSeance as erreur:
                form.add_error(None, erreur.message)
            else:
                if autres and not inchange:
                    services_seances.noter_salle_partagee(request.user, seance, autres)
                texte = "Séance modifiée."
                if prevenus:
                    texte += f" {prevenus} inscrit(s) prévenu(s)."
                messages.success(request, texte)
                return redirect(reverse("activites:seance", args=[seance.uuid]) + "?onglet=seance")
        else:
            a_prevenir = any(not ligne.startswith("Places") for ligne in lignes)
            return render(
                request,
                "activites/modifier_recap.html",
                {"seance": seance, "form": form, "lignes": lignes, "a_prevenir": a_prevenir,
                 "nb_inscrits": seance.inscriptions.filter(statut=Statut.INSCRIT).count(),
                 "salle_conflits": [] if inchange or not autres else [(seance.date, autres)], "cle_salle": cle},
            )
    return render(request, "activites/modifier_seance.html", {"seance": seance, "form": form, "minimum": minimum})


def annuler_seance(request, uuid):
    _section(request)
    seance = _seance_geree(request, uuid)
    if seance.annulee or seance.est_commencee():
        messages.info(request, "Cette séance ne peut plus être annulée.")
        return redirect(reverse("activites:seance", args=[seance.uuid]) + "?onglet=seance")
    form = AnnulerSeanceForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            prevenus = services_seances.annuler(request.user, seance, form.cleaned_data["motif"])
        except services_seances.ErreurSeance as erreur:
            messages.error(request, erreur.message)
            return redirect(reverse("activites:seance", args=[seance.uuid]) + "?onglet=seance")
        messages.success(request, f"Séance annulée. {prevenus} inscrit(s) prévenu(s).")
        return redirect(reverse("activites:semaine") + f"?semaine={seance.date.isoformat()}")
    return render(
        request,
        "activites/annuler_seance.html",
        {"seance": seance, "form": form, "nb_inscrits": seance.inscriptions.filter(statut=Statut.INSCRIT).count()},
    )


# --- Inscrire une personne (7.3, 8.1, 8.2) --------------------------------------------------------------


def inscrire_recherche(request, uuid):
    """Liste des fiches actives, filtrée en direct par le nom ou le prénom (aucun nom dans l'adresse)."""
    _section(request)
    seance = _seance_geree(request, uuid)
    if seance.annulee or seance.est_commencee():
        raise PermissionDenied
    deja = set(seance.inscriptions.exclude(statut=Statut.RETIRE).values_list("participant_id", flat=True))
    # RG-01 / RG-02 : seules les personnes qui ont, pour l'année de la séance, une adhésion valable avec l'une des
    # formules de l'activité sont proposées (les autres ne pourraient pas être inscrites).
    formules = list(seance.activite.formules.all())
    participants = (
        Participant.objects.filter(
            actif=True,
            limitee_le__isnull=True,  # utilisation des données limitée (RGP-13) : plus d'inscription
            adhesions__annee=seance.date.year,
            adhesions__formules__in=formules,
            adhesions__statut__in=[Adhesion.Statut.ACTIVE, Adhesion.Statut.RENOUVELEE],
        )
        .distinct()
        .order_by("nom", "prenom", "pk")
    )
    liste = recherche.montrer(request, participants)
    return render(
        request,
        "activites/inscrire_recherche.html",
        {"seance": seance, "deja": deja, "formules": formules, **liste},
    )


def _resume_participant(participant, seance, droits):
    adhesion = (
        Adhesion.objects.filter(participant=participant, annee=seance.date.year).prefetch_related("formules").first()
    )
    # DRO-05 : seulement les inscriptions des activités que l'agent peut lire (pas celles des autres sites).
    a_venir = (
        participant.inscriptions.exclude(statut=Statut.RETIRE)
        .filter(seance__date__gte=timeutils.today(), seance__activite_id__in=droits.activites_lisibles)
        .select_related("seance__activite")
        .order_by("seance__date", "seance__heure_debut")[:6]
    )
    return {"adhesion": adhesion, "a_venir": a_venir}


def inscrire_personne(request, uuid, participant_uuid):
    _section(request)
    seance = _seance_geree(request, uuid)
    participant = get_object_or_404(Participant, uuid=participant_uuid)
    contexte = {
        "seance": seance, "participant": participant, **_resume_participant(participant, seance, request.droits)
    }
    try:
        regles.verifier_inscription_possible(participant, seance)
    except regles.Refus as refus:
        contexte["refus"] = regles.message_pour(refus, request.droits)
        return render(request, "activites/inscrire_personne.html", contexte)
    statut = regles.statut_previsible(participant, seance)
    position = regles.liste_attente(seance).count() + 1 if statut == Statut.EN_ATTENTE else None
    form = InscriptionForm(
        request.POST if request.method == "POST" else None,
        initial={"jusqu_au": regles.date_fin_par_defaut(seance)},
    )
    contexte.update({"statut": statut, "position": position, "form": form,
                     "complet": statut == Statut.A_CONFIRMER and regles.places_libres(seance) <= 0,
                     "position_si_confirmee": regles.liste_attente(seance).count() + 1})
    if request.method == "POST" and form.is_valid():
        if form.cleaned_data["chaque_semaine"]:
            date_fin = form.cleaned_data["jusqu_au"] or regles.date_fin_par_defaut(seance)
            if request.POST.get("confirme") == "1":
                _serie, lignes = regles.inscrire_serie(request.user, participant, seance, date_fin)
                nb = sum(1 for ligne in lignes if ligne.possible)
                messages.success(request, f"{participant.nom_affiche} : {nb} séance(s) enregistrée(s).")
                return redirect("activites:seance", uuid=seance.uuid)
            lignes = regles.prevoir_serie(participant, seance, date_fin)
            for ligne in lignes:
                if ligne.refus is not None:
                    ligne.message = regles.message_pour(ligne.refus, request.droits)
            contexte.update({"lignes": lignes, "date_fin": date_fin})
            return render(request, "activites/inscrire_serie_recap.html", contexte)
        try:
            inscription = regles.inscrire(request.user, participant, seance)
        except regles.Refus as refus:
            contexte["refus"] = regles.message_pour(refus, request.droits)
            return render(request, "activites/inscrire_personne.html", contexte)
        texte = {
            Statut.INSCRIT: f"{participant.nom_affiche} est inscrit(e).",
            Statut.EN_ATTENTE: (
                f"{participant.nom_affiche} est sur la liste d’attente (position {inscription.position})."
            ),
            Statut.A_CONFIRMER: f"{participant.nom_affiche} : inscription à confirmer (absences répétées).",
        }[inscription.statut]
        messages.success(request, texte)
        onglet = "attente" if inscription.statut == Statut.EN_ATTENTE else "inscrits"
        return redirect(reverse("activites:seance", args=[seance.uuid]) + f"?onglet={onglet}")
    return render(request, "activites/inscrire_personne.html", contexte)


# --- Retrait, justification, confirmation -----------------------------------------------------------------


def _inscription_geree(request, uuid):
    inscription = get_object_or_404(
        Inscription.objects.select_related("seance__activite", "seance__lieu", "participant", "serie"), uuid=uuid
    )
    if not request.droits.peut_gerer_seance(inscription.seance):
        raise PermissionDenied
    return inscription


def _inscrits_depuis_attente(seance):
    return Inscription.objects.filter(seance=seance, statut=Statut.INSCRIT, depuis_liste_attente=True
                                      ).select_related("participant")


def _message_retrait(inscription, seance, nouveaux):
    """« X est retiré(e). Sa place est donnée à Y (prévenu(e) par e-mail / à appeler). » (UTI-04)"""
    texte = f"{inscription.participant.nom_affiche} est retiré(e)."
    for nouveau in nouveaux:
        a_appeler = AContacter.objects.filter(
            participant=nouveau.participant, seance=seance, prevenu_le__isnull=True,
            raison=AContacter.Raison.INSCRIT_DEPUIS_ATTENTE).exists()
        texte += (f" Sa place est donnée à {nouveau.participant.nom_affiche} "
                  f"({'à appeler' if a_appeler else 'prévenu(e) par e-mail'}).")
    return texte


def retirer(request, uuid):
    _section(request)
    inscription = _inscription_geree(request, uuid)
    seance = inscription.seance
    retour = reverse("activites:seance", args=[seance.uuid]) + (
        "?onglet=attente" if inscription.statut == Statut.EN_ATTENTE else ""
    )
    if inscription.statut == Statut.RETIRE or seance.est_commencee():
        messages.info(request, "Ce retrait n’est plus possible.")
        return redirect(retour)
    requise = regles.justification_requise(inscription)
    serie = regles.inscriptions_restantes_de_la_serie(inscription)
    form = RetraitForm(request.POST if request.method == "POST" else None, justification_requise=requise)
    if request.method == "POST" and form.is_valid():
        try:
            if form.cleaned_data["toute_la_serie"] and len(serie) > 1:
                retirees = regles.retirer_serie(
                    request.user, inscription, justifie=form.justifie, motif=form.cleaned_data["motif"]
                )
                messages.success(request, f"{len(retirees)} séance(s) retirée(s).")
            else:
                deja = set(_inscrits_depuis_attente(seance).values_list("pk", flat=True))
                regles.retirer(request.user, inscription, justifie=form.justifie, motif=form.cleaned_data["motif"])
                nouveaux = list(_inscrits_depuis_attente(seance).exclude(pk__in=deja))
                messages.success(request, _message_retrait(inscription, seance, nouveaux))
        except regles.Refus as refus:
            form.add_error(None, refus.message)
        else:
            return redirect(retour)
    return render(
        request,
        "activites/retirer.html",
        {"inscription": inscription, "seance": seance, "form": form, "requise": requise, "serie": serie,
         "retour": retour, "delai": Parametres.charger().delai_retrait_heures},
    )


def justification(request, uuid):
    """RG-09 : modifier ensuite le choix « Justifié / Non justifié » d'un retrait tardif."""
    inscription = _inscription_geree(request, uuid)
    if not inscription.retrait_tardif:
        raise PermissionDenied
    retour = suite_sure(request, request.POST.get("retour")) or reverse(
        "participants:fiche", args=[inscription.participant.uuid])
    if request.method == "POST":
        nouveau = request.POST.get("justifie") == "oui"
        regles.modifier_justification(request.user, inscription, nouveau)
        messages.success(request, "Retrait désormais " + ("justifié." if nouveau else "non justifié."))
        return redirect(retour)
    return redirect(retour)


def confirmer(request, uuid):
    """RG-22 : confirmer une inscription « à confirmer » (ou la refuser)."""
    inscription = _inscription_geree(request, uuid)
    retour = suite_sure(request, request.POST.get("retour")) or reverse(
        "activites:seance", args=[inscription.seance.uuid])
    if request.method == "POST":
        try:
            if inscription.statut != Statut.A_CONFIRMER:
                raise regles.Refus("pas_a_confirmer", "Cette inscription a déjà été traitée.")
            if request.POST.get("decision") == "refuser":
                regles.retirer(request.user, inscription, motif="Inscription non confirmée")
                messages.success(request, "Inscription non confirmée : la personne n’est pas inscrite.")
            else:
                inscription = regles.confirmer(request.user, inscription)
                messages.success(
                    request,
                    "Inscription confirmée." if inscription.statut == Statut.INSCRIT
                    else f"Séance complète : liste d’attente (position {inscription.position}).",
                )
        except regles.Refus as refus:
            messages.error(request, regles.message_pour(refus, request.droits))
    return redirect(retour)
