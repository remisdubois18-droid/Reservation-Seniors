"""Suivi des e-mails (RG-32) : envoyés, en attente, en échec, et qui prévenir par téléphone.

Réservé à qui voit « À contacter » (accès aux fiches). L'adresse n'est affichée que si l'agent voit les coordonnées
de la personne ; le lien personnel (annulation, pointage) n'est jamais affiché. E-mails aux collègues (mot de passe,
invitation) : seulement pour qui règle les comptes ; avis d'une demande sur les données : seulement pour qui a
« Données personnelles ». Leur lien n'est jamais gardé en base, et ils ne se renvoient pas d'ici.
"""

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core import saisie
from core.decorators import exige
from core.models import AContacter, EmailEnFile, Participant
from core.services import emails as services_emails
from core.services import emails_agents, emails_automatiques

S = EmailEnFile.Statut
VUES = (
    ("tous", "Tous", None),
    ("echec", "En échec", S.ECHEC),
    ("attente", "En attente", S.A_ENVOYER),
    ("envoye", "Envoyés", S.ENVOYE),
    ("inutile", "Non envoyés (plus utiles)", S.INUTILE),
)


def _section(request):
    request.section = "administration"


def _preparer(request, message, a_prevenir, libelles):
    """Ce que l'écran affiche pour un e-mail, selon les droits de l'agent."""
    d = request.droits
    p = message.participant
    message.libelle = emails_automatiques.libelle(message.code, libelles)
    if message.est_copie:
        message.qui, message.adresse_visible = "Copie à l’adresse du service", True
    elif p is not None:
        message.qui, message.adresse_visible = p.nom_affiche, d.peut_voir_coordonnees(p)
        message.fiche = d.peut_voir_fiche(p)
    elif message.code == services_emails.CODE_LIEN_POINTAGE:
        message.qui, message.adresse_visible = "Intervenant extérieur", d.peut_gerer_comptes()
    elif message.code == services_emails.CODE_ALERTE_ABSENTS:
        message.qui, message.adresse_visible = "Adresse du service", True
    elif emails_agents.est_pour_agent(message.code):
        # Seulement pour les comptes concernés (_visibles) ; le lien personnel n'est jamais en base.
        if message.agent is not None:
            message.qui = f"Collègue : {message.agent.nom_complet}"
        elif message.code == emails_agents.AVIS_TEXTES:
            message.qui = "Délégué à la protection des données"  # adresse réglée dans l'outil, sans compte
        else:
            message.qui = "Collègue"
        message.adresse_visible = True
    else:
        message.qui, message.adresse_visible = "—", False
    message.cote, message.explication = services_emails.explication_erreur(message.derniere_erreur)
    message.a_prevenir = message.pk in a_prevenir
    return message


def _visibles(request):
    """E-mails que ce compte peut voir : ceux aux collègues seulement s'il règle les comptes (ou, pour l'avis d'une
    demande sur les données, s'il a « Données personnelles »)."""
    return EmailEnFile.objects.exclude(code__in=emails_agents.codes_caches(request.droits))


def _a_prevenir(ids):
    return set(AContacter.objects.filter(email_id__in=ids, prevenu_le__isnull=True).values_list("email_id", flat=True))


@exige(lambda d: d.peut_voir_a_contacter())
def suivi(request):
    _section(request)
    vue = request.GET.get("vue", "tous")
    statuts = {code: statut for code, _, statut in VUES}
    if vue not in statuts:
        vue = "tous"
    q = saisie.texte(request.GET.get("q"), 80)
    personne = None
    if saisie.identifiant(request.GET.get("personne")):
        personne = Participant.objects.filter(uuid=saisie.identifiant(request.GET["personne"])).first()
    base = _visibles(request)
    if personne is not None:
        base = base.filter(participant=personne)
    if q:
        filtre = Q(participant__nom__icontains=q) | Q(participant__prenom__icontains=q) | Q(sujet__icontains=q)
        # DRO-11 : chercher sur l'adresse dirait à qui elle appartient ; seulement pour qui voit toutes les
        # coordonnées.
        if request.droits.voit_toutes_les_coordonnees():
            filtre |= Q(destinataire__iexact=q)
        base = base.filter(filtre)
    comptes = {r["statut"]: r["n"] for r in base.order_by().values("statut").annotate(n=Count("pk"))}
    liste = base.filter(statut=statuts[vue]) if statuts[vue] else base
    page = Paginator(liste.select_related("participant", "seance__activite", "agent").order_by("-cree_le"),
                     50).get_page(request.GET.get("page"))
    a_prevenir = _a_prevenir([m.pk for m in page])
    libelles = emails_automatiques.libelles()
    for message in page:
        _preparer(request, message, a_prevenir, libelles)
    onglets = [(code, libelle, comptes.get(statut, 0) if statut else sum(comptes.values()))
               for code, libelle, statut in VUES]
    return render(request, "administration/suivi_emails.html", {
        "page": page, "vue": vue, "onglets": onglets, "q": q, "personne": personne,
        "etat": services_emails.etat_envoi(),
        "nb_a_renvoyer": len(services_emails.echecs_a_renvoyer()) if request.droits.peut_marquer_prevenu() else 0,
        "peut_agir": request.droits.peut_marquer_prevenu(),
        "nb_a_contacter": AContacter.objects.filter(raison=AContacter.Raison.EMAIL_NON_REMIS,
                                                    prevenu_le__isnull=True).count(),
    })


@exige(lambda d: d.peut_voir_a_contacter())
def detail(request, uuid):
    _section(request)
    message = get_object_or_404(_visibles(request).select_related("participant", "seance__activite", "agent"),
                                uuid=uuid)
    _preparer(request, message, _a_prevenir([message.pk]), emails_automatiques.libelles())
    peut_agir = request.droits.peut_marquer_prevenu()
    return render(request, "administration/suivi_email.html", {
        "m": message,
        "corps": services_emails.masquer_liens(message.corps),
        "peut_renvoyer": peut_agir and services_emails.peut_etre_renvoye(message),
        "peut_signaler": peut_agir and message.statut == S.ENVOYE and message.participant_id is not None
        and not message.est_copie and not message.a_prevenir,
        "historique": AContacter.objects.filter(email=message).select_related("prevenu_par").order_by("cree_le"),
        "delais": services_emails.DELAIS_MINUTES,
    })


@require_POST
@exige(lambda d: d.peut_marquer_prevenu())
def action(request, uuid, action):
    message = get_object_or_404(_visibles(request).select_related("participant", "seance"), uuid=uuid)
    try:
        if action == "renvoyer":
            services_emails.renvoyer(request.user, message)
            messages.success(request, "E-mail remis dans la file : il part dans la minute.")
        elif action == "non-recu":
            if services_emails.signaler_non_recu(request.user, message):
                messages.success(request, f"{message.participant.nom_affiche} ajouté(e) à « À contacter ».")
            else:
                messages.info(request, "Cette personne est déjà dans « À contacter » pour cet e-mail.")
        else:
            return redirect("administration:suivi_email", uuid=uuid)
    except ValueError as erreur:
        messages.error(request, str(erreur))
    return redirect("administration:suivi_email", uuid=uuid)


@require_POST
@exige(lambda d: d.peut_marquer_prevenu())
def renvoyer_echecs(request):
    nombre = services_emails.renvoyer_echecs(request.user)
    if nombre:
        messages.success(request, f"{nombre} e-mail(s) remis dans la file : ils partent dans la minute.")
    else:
        messages.info(request, "Aucun e-mail en échec à renvoyer.")
    return redirect("administration:suivi_emails")
