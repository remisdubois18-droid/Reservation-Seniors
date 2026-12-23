"""Administration « Je veux… » (7.7) : des tâches écrites en langage courant, chacune sur un écran simple et guidé.

Chaque tâche n'apparaît que si l'agent en a le droit (core/permissions.py) ; une adresse directe vers une tâche
interdite renvoie un refus propre (403).
"""

import datetime as dt
import uuid as uuid_module

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts import activation
from accounts.services import annuaire_bloque, debloquer, fin_suspension, reinitialiser_double_authentification
from administration.forms import (
    DUREES_CONSERVATION,
    AnnulationParLienForm,
    ConservationForm,
    ConsultationsFiltreForm,
    DroitsForm,
    IdentiteForm,
    JournalFiltreForm,
    LienPersonnelForm,
    ModeleEmailForm,
    NouveauCompteForm,
    ParametresForm,
    ProfilForm,
    TexteInformationForm,
)
from core import consultations, journal, recherche, saisie, timeutils
from core import voir_comme as apercu
from core.decorators import exige
from core.journal import C
from core.models import (
    CHAMPS_DROITS,
    AContacter,
    Agent,
    Consultation,
    EmailAutomatique,
    EmailEnFile,
    EnvoiHorsConnexion,
    Evenement,
    Intervenant,
    ModeleDroits,
    ModeleEmail,
    Niveau,
    Parametres,
    Participant,
)
from core.permissions import (
    acces_pointage_seul,
    comptes_sans_code,
    double_authentification_exigee,
    est_administrateur,
    peut_donner_droits,
    peut_gerer_compte,
    peut_modifier_profil,
    peut_regler_profils,
    refus_gestion,
    reglages_differents,
    resume_reglages,
)
from core.security import plages_collectivite
from core.services import (
    annee,
    comptes,
    conservation,
    copie_donnees,
    demandes_donnees,
    emails_automatiques,
    lien_personnel,
    limitation,
    rgpd,
    sessions,
    textes_emails,
)
from core.services import emails as services_emails


def _section(request):
    request.section = "administration"


@exige(lambda d: d.peut_administrer())
def accueil(request):
    """« Je veux… » rangé par thème : chaque thème n'apparaît que si la personne y a au moins une action."""
    _section(request)
    d = request.droits
    equipe, activites, participants, messages_reglages, suivi = [], [], [], [], []
    if d.peut_gerer_comptes():
        equipe += [
            ("userPlus", "Ajouter un collègue", reverse("administration:ajouter_collegue"),
             "Une personne qui se connecte à l’application (agent, animateur du service)"),
            ("shield", "Changer les droits d’une personne", reverse("administration:comptes"),
             "Rôle, droits, désactiver un compte"),
            ("eye", "Créer, modifier ou supprimer un profil (rôle)" if peut_regler_profils(request.user)
             else "Voir qui peut faire quoi", reverse("administration:modeles"),
             "Qui peut faire quoi : droits de départ de chaque rôle"),
        ]
    if d.peut_gerer_referentiels():
        activites += [
            ("calendar", "Créer ou modifier une activité", reverse("administration:activites"),
             "Nom, site, lieu, places, formules, animateurs"),
            *([("card", "Gérer les formules", reverse("administration:referentiel", args=["formules"]),
                "Ce à quoi une personne a droit")] if d.peut_regler_listes() else []),
            ("pin", "Gérer les sites et les lieux", reverse("administration:sites"),
             "Sites avec adresse, salles rattachées"),
        ]
    # Une seule entrée pour les intervenants (la même page sert aux liens de pointage) : sous « Activités et lieux »,
    # ou sous « Équipe et accès » pour qui gère les comptes sans gérer les activités.
    if d.peut_gerer_referentiels() or d.peut_gerer_comptes():
        (activites if d.peut_gerer_referentiels() else equipe).append((
            "tablet", "Intervenants et liens de pointage", reverse("administration:intervenants"),
            "Qui anime les séances, sans compte. Un extérieur peut recevoir par e-mail un lien pour pointer.",
        ))
    if d.peut_voir_participants():
        participants.append(("users", "Rechercher ou créer une fiche", reverse("participants:liste"),
                             "Fiches des participants et adhésions"))
    if d.peut_voir_absences():
        participants.append(("alert", "Voir les absences répétées", reverse("participants:absences"),
                             "Personnes au-delà du seuil d’absences"))
    if d.peut_voir_a_contacter():
        nb = AContacter.objects.filter(prevenu_le__isnull=True).count()
        participants.append(("phone", "Voir les personnes à contacter",
                             reverse("participants:a_contacter"),
                             f"{nb} à contacter" if nb else "Personne à prévenir pour l’instant"))
    if d.peut_preparer_renouvellement():
        participants.append(("refresh", "Préparer le renouvellement de fin d’année",
                             reverse("participants:renouvellement"), "Adhésions de l’année suivante"))
    if d.peut_gerer_donnees_personnelles():
        nb = demandes_donnees.a_traiter().count()
        participants.append(("shield", "Répondre à une demande sur les données personnelles",
                             reverse("administration:rgpd_recherche"),
                             f"{nb} demande{'s' if nb > 1 else ''} reçue{'s' if nb > 1 else ''} à traiter" if nb
                             else "Demandes reçues, exporter ou anonymiser une fiche"))
        participants.append(("note", "Modifier le texte « Vos données personnelles »",
                             reverse("administration:texte_information"),
                             "Page d’information des participants, en lien en bas des e-mails"))
    if d.peut_voir_a_contacter():
        etat = services_emails.etat_envoi()
        echecs = EmailEnFile.objects.filter(statut=EmailEnFile.Statut.ECHEC).count()
        messages_reglages.append((
            "mail", "Suivre les e-mails envoyés", reverse("administration:suivi_emails"),
            f"{etat['en_reessai']} ne part pas en ce moment" if etat["en_reessai"] == 1 else
            f"{etat['en_reessai']} ne partent pas en ce moment" if etat["en_reessai"] else
            f"Partis, en attente, en échec ({echecs} en échec)" if echecs else "Partis, en attente, en échec",
        ))
    if d.peut_gerer_parametres():
        messages_reglages += [
            ("mail", "Choisir les e-mails envoyés aux participants et leur texte", reverse("administration:emails"),
             "Confirmation, rappel, lien d’annulation, e-mails à créer"),
            ("sliders", "Régler les paramètres", reverse("administration:parametres"),
             "Délais, seuil d’absences, pointage, renouvellement"
             if Parametres.charger().adresses_alertes else
             "À renseigner : l’adresse qui reçoit les alertes de panne"),
        ]
    if d.peut_gerer_donnees_personnelles():
        messages_reglages.append((
            "shield", "Régler la conservation des données", reverse("administration:conservation"),
            "Durées de conservation des données personnelles, des journaux et des comptes",
        ))
    if d.peut_voir_journal():
        suivi.append(("history", "Voir qui a modifié quoi (journal)", reverse("administration:journal"),
                      "Toutes les actions, par date et par personne"))
        conflits = EnvoiHorsConnexion.objects.filter(
            Q(issue=EnvoiHorsConnexion.Issue.CONFLIT)
            | Q(issue=EnvoiHorsConnexion.Issue.REFUSE, resolu_le__isnull=True)  # envois refusés (MET-02)
        ).count()
        if conflits:
            suivi.append(("wifiOff", "Régler les écarts de pointage hors connexion", reverse("accueil:ecarts"),
                          f"{conflits} à régler"))
    elif d.peut_gerer_donnees_personnelles():
        suivi.append(("history", "Voir le journal des données personnelles", reverse("administration:journal"),
                      "Exports, anonymisations, demandes, conservation"))
    if d.peut_gerer_donnees_personnelles():
        suivi.append(("eye", "Voir qui a consulté les fiches", reverse("administration:consultations"),
                      "Journal des consultations, par date, par personne et par agent"))
    themes = [
        ("equipe", "Équipe et accès", "Les collègues qui se connectent à l’application : comptes, rôles et droits.",
         "users", "",
         equipe),
        ("activites", "Activités et lieux", "Ce que le service propose, où et avec qui.", "calendar", "g", activites),
        ("participants", "Participants", "Fiches, absences, personnes à prévenir, données personnelles.", "user",
         "b", participants),
        ("reglages", "E-mails et réglages", "Ce qui est envoyé aux participants, ce qui est parti, et les réglages "
         "de l’application.",
         "sliders", "a", messages_reglages),
        ("suivi", "Suivi", "Qui a fait quoi, écarts à régler.", "history", "r", suivi),
    ]
    themes = [theme for theme in themes if theme[5]]
    reglages = Parametres.charger()
    return render(request, "administration/accueil.html", {
        "themes": themes, "a_renouveler": annee.bandeau(d),
        "contact_technique": reglages.contact_technique, "suppleant_technique": reglages.suppleant_technique,
        "rappel_contacts": d.peut_gerer_parametres() and not reglages.contact_technique,
        "annuaire_en_clair": _rappel_annuaire_en_clair(d),
        # Durées que le délégué à la protection des données n'a pas encore renseignées : rappel à lui seul (et à
        # l'administrateur), jamais aux autres comptes.
        "conservation_a_regler": conservation.reglages_manquants(reglages) if d.peut_gerer_donnees_personnelles()
        else [],
        "rappel_verrouillage_annuaire": _rappel_verrouillage_annuaire(request.user),
        "rappel_reseau": est_administrateur(request.user) and not plages_collectivite() and len(comptes_sans_code()),
    })


def _rappel_verrouillage_annuaire(agent):
    """Rappel à l'administrateur : connexion par l'annuaire réglée, règle de verrouillage de l'annuaire pas encore
    indiquée (« Sécurité des connexions »)."""
    from accounts import directory
    from core.permissions import est_administrateur

    return (est_administrateur(agent) and directory.est_active()
            and Parametres.charger().annuaire_seuil_verrouillage is None)


def _rappel_annuaire_en_clair(d):
    """Rappel aux administrateurs (comptes ou paramètres) quand la connexion par l'annuaire passe sans chiffrement
    (AUT-07) : (« jusqu'au » ou « coupée », date) ; None sinon."""
    from accounts import directory

    if not (peut_regler_profils(d.user) or d.peut_gerer_parametres()) or not directory.est_en_clair():
        return None
    return {"coupee": not directory.est_active(), "fin": directory.fin_en_clair()}


# --- Comptes et droits ------------------------------------------------------------------------------


@exige(lambda d: d.peut_gerer_comptes())
def comptes_liste(request):
    _section(request)
    agents = list(Agent.objects.select_related("profil").annotate(nb_secteurs=Count("droits_secteurs"))
                  .order_by("-is_active", "nom_complet"))
    for agent in agents:
        # Ce que la personne peut faire, en clair (« oui » et « en partie » seulement), et si c'est son profil.
        agent.resume = [ligne for ligne in resume_reglages(agent, agent.nb_secteurs) if ligne["etat"] != "non"]
        agent.ajuste = reglages_differents(agent)
        agent.gerable = peut_gerer_compte(request.user, agent)
    return render(request, "administration/comptes.html", {"agents": agents})


@exige(lambda d: d.peut_gerer_comptes())
def ajouter_collegue(request):
    _section(request)
    permis = _profils_permis(request.user)
    defaut = next((m for m in permis if m.code == "agent"), None)
    form = NouveauCompteForm(request.POST or None, initial={"profil": defaut},
                             profils=ModeleDroits.objects.filter(pk__in=[m.pk for m in permis]))
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        if request.POST.get("confirme") != "1":
            return render(request, "administration/collegue_recap.html",
                          {"form": form, "d": d, "resume": resume_reglages(d["profil"]),
                           "double_exigee": d["profil"].double_authentification
                           or not acces_pointage_seul(d["profil"])})
        try:
            agent = comptes.creer(request.user, d["email"], d["nom_complet"], d["profil"], d["mode_connexion"],
                                  form.identifiant_externe)
        except comptes.ErreurCompte as erreur:
            form.add_error(None, erreur.message)
        else:
            comptes.envoyer_acces(agent)
            return render(request, "administration/collegue_cree.html",
                          {"agent": agent, "messagerie_en_panne": services_emails.messagerie_en_panne()})
    return render(request, "administration/collegue_form.html", {"form": form})


def _agent(uuid):
    return get_object_or_404(Agent.objects.select_related("profil"), uuid=uuid)


def _profils_permis(acteur):
    """Profils que cette personne peut donner (tous pour l'administrateur ; jamais DPO ni Administrateur sinon)."""
    return [m for m in ModeleDroits.objects.exclude(code="intervenant") if peut_donner_droits(acteur, m)]


def _agent_gerable(request, uuid):
    """Le compte, si la personne connectée peut le régler ; sinon refus propre (403)."""
    agent = _agent(uuid)
    if not peut_gerer_compte(request.user, agent):
        raise PermissionDenied
    return agent


@exige(lambda d: d.peut_gerer_comptes())
def compte(request, uuid):
    _section(request)
    agent = _agent(uuid)
    secteurs = agent.droits_secteurs.select_related("ensemble", "activite")
    # Pendant un aperçu « Voir comme », l'agent réel doit y avoir droit aussi.
    voit_sessions = all(agent.pk == acteur.pk or peut_gerer_compte(acteur, agent) or peut_regler_profils(acteur)
                        for acteur in (request.user, getattr(request, "agent_reel", request.user)))
    return render(request, "administration/compte.html", {
        "agent": agent,
        "secteurs": secteurs,
        "resume": resume_reglages(agent, len(secteurs)),
        "ajuste": reglages_differents(agent),
        "est_moi": agent.pk == request.user.pk,
        "double_exigee": double_authentification_exigee(agent),
        "voir_comme_refus": _refus_voir_comme(request.user, agent),
        "refus_gestion": refus_gestion(request.user, agent),
        # Appareils et adresses IP : pour qui peut régler ce compte, l'administrateur, un responsable, ou soi-même.
        "voit_sessions": voit_sessions,
        "sessions_ouvertes": sessions.sessions_ouvertes(agent) if voit_sessions else [],
        "suspendu": fin_suspension(agent),
        "suspendu_annuaire": annuaire_bloque(agent),
        "activation_limite": activation.limite(agent) if activation.ouverte(agent) else None,
    })


def _refus_voir_comme(agent_reel, agent):
    """Pourquoi « Voir comme » n'est pas proposé pour ce compte (texte), ou "" s'il l'est."""
    try:
        apercu.verifier_compte(agent_reel, agent)
    except apercu.CibleRefusee as refus:
        return refus.message
    return ""


@exige(lambda d: d.peut_gerer_comptes())
def compte_droits(request, uuid):
    _section(request)
    agent = _agent_gerable(request, uuid)
    if request.method == "POST" and request.POST.get("modele"):
        modele = get_object_or_404(ModeleDroits, code=saisie.code(request.POST["modele"], 50))
        try:
            comptes.appliquer_modele(request.user, agent, modele)
        except comptes.ErreurCompte as erreur:
            messages.error(request, erreur.message)
        else:
            messages.success(request, f"Profil « {modele.nom} » appliqué. Vous pouvez maintenant l’ajuster.")
        return redirect("administration:compte_droits", uuid=agent.uuid)
    initial = {c: getattr(agent, c) for c in CHAMPS_DROITS}
    form = DroitsForm(request.POST or None, initial=initial, avec_secteurs=True, agent=agent)
    if request.method == "POST" and form.is_valid():
        try:
            changements = comptes.regler_droits(request.user, agent, form.champs_droits(), form.secteurs())
        except comptes.ErreurCompte as erreur:
            form.add_error(None, erreur.message)
        else:
            messages.success(request, "Droits enregistrés." if changements else "Rien n’a changé.")
            return redirect("administration:compte", uuid=agent.uuid)
    return render(request, "administration/compte_droits.html", {
        "agent": agent, "form": form,
        "modeles": [m for m in ModeleDroits.objects.all() if peut_donner_droits(request.user, m)],
    })


@exige(lambda d: d.peut_gerer_comptes())
def compte_identite(request, uuid):
    _section(request)
    agent = _agent_gerable(request, uuid)
    initial = {"nom_complet": agent.nom_complet, "email": agent.email, "mode_connexion": agent.mode_connexion}
    form = IdentiteForm(request.POST or None, initial=initial, actuel=agent.mode_connexion,
                        email_modifiable=comptes.peut_changer_email(request.user))
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        meme_mode = d["mode_connexion"] == agent.mode_connexion
        identifiant = form.identifiant_externe or (agent.identifiant_externe if meme_mode else "")
        try:
            changements = comptes.modifier_identite(request.user, agent, d["nom_complet"], d["email"],
                                                    d["mode_connexion"], identifiant)
        except comptes.ErreurCompte as erreur:
            form.add_error(None, erreur.message)
        else:
            if "mode_connexion" in changements:
                comptes.envoyer_acces(agent)
            messages.success(request, "Enregistré.")
            return redirect("administration:compte", uuid=agent.uuid)
    return render(request, "administration/compte_identite.html", {"agent": agent, "form": form})


ACTIONS_COMPTE = {
    "renvoyer": ("Renvoyer le lien d’accès ?", "Un e-mail part vers l’adresse du compte.", "Oui, renvoyer", "mail"),
    "reinitialiser": ("Réinitialiser la double authentification ?",
                      "Ses sessions ouvertes sont fermées. Elle reçoit un e-mail d’avertissement et un lien, valable "
                      "3 jours, pour réinstaller l’application sur son téléphone. À faire si elle a perdu son "
                      "téléphone et ses codes de secours.", "Oui, réinitialiser", "refresh"),
    "desactiver": ("Désactiver ce compte ?", "La personne ne pourra plus se connecter et ses sessions ouvertes sont "
                   "fermées. Rien n’est effacé.", "Oui, désactiver", "lock"),
    "fermer-sessions": ("Fermer toutes ses sessions ?",
                        "Elle est déconnectée sur tous ses appareils (tablettes, ordinateurs, téléphones) et devra se "
                        "connecter de nouveau. Ses appareils ne sont plus reconnus.", "Oui, fermer les sessions",
                        "logout"),
    "debloquer": ("Débloquer ce compte ?", "La suspension est levée : la personne peut se connecter tout de suite. "
                  "Compte de l’annuaire : un seul essai lui est rendu, pour que son compte Windows ne soit pas "
                  "verrouillé.", "Oui, débloquer", "check"),
    "reactiver": ("Réactiver ce compte ?", "La personne pourra de nouveau se connecter.", "Oui, réactiver", "check"),
}


@exige(lambda d: d.peut_gerer_comptes())
def compte_action(request, uuid, action):
    _section(request)
    agent = _agent_gerable(request, uuid)
    if action not in ACTIONS_COMPTE:
        raise PermissionDenied
    question, texte, bouton, icone = ACTIONS_COMPTE[action]
    retour = reverse("administration:compte", args=[agent.uuid])
    if request.method == "POST":
        try:
            if action == "renvoyer":
                comptes.renvoyer_acces(request, agent)
                if services_emails.messagerie_en_panne():
                    messages.warning(request, "E-mail mis en file, mais la messagerie de l’application ne répond pas "
                                     "en ce moment : il partira dès qu’elle sera réparée.")
                else:
                    messages.success(request, "E-mail mis en file : il part dans la minute.")
            elif action == "reinitialiser":
                reinitialiser_double_authentification(agent, par=request)
                messages.success(request, "Double authentification réinitialisée, sessions fermées. La personne "
                                          "reçoit dans la minute le lien pour l’activer de nouveau (3 jours).")
            elif action == "fermer-sessions":
                nombre = sessions.fermer_toutes_les_sessions(agent, request, "« Fermer toutes les sessions »")
                messages.success(request, f"Sessions fermées ({nombre} ouverte{'s' if nombre > 1 else ''}).")
            elif action == "debloquer":
                debloquer(agent, par=request)
                messages.success(request, "Compte débloqué.")
            else:
                comptes.activer(request.user, agent, action == "reactiver")
                messages.success(request, "Compte réactivé." if action == "reactiver" else "Compte désactivé.")
        except comptes.ErreurCompte as erreur:
            messages.error(request, erreur.message)
        return redirect(retour)
    return render(request, "core/confirmer.html", {
        "question": question, "texte": f"{agent.nom_complet} — {texte}", "bouton": bouton, "icone": icone,
        "retour": retour,
        "classe_bouton": "btn-red" if action in ("desactiver", "fermer-sessions") else "btn-primary",
    })


@exige(lambda d: d.peut_gerer_comptes())
def modeles(request):
    _section(request)
    modeles = list(ModeleDroits.objects.all())
    colonnes = [resume_reglages(m) for m in modeles]
    # Tableau « Qui peut faire quoi ? » : une ligne par droit, une colonne par profil préréglé.
    lignes = [{"question": colonnes[0][i]["question"],
               "cases": [{**c[i], "profil": m.nom} for c, m in zip(colonnes, modeles, strict=True)]}
              for i in range(len(colonnes[0]))] if modeles else []
    if modeles:
        lignes.append({"question": "Double authentification à la connexion", "cases": [
            {"court": "Double authentification", "profil": m.nom, "reponse": "Obligatoire", "etat": "oui"}
            if m.double_authentification else
            {"court": "Double authentification", "profil": m.nom, "reponse": "Pas demandée", "etat": "non"}
            for m in modeles]})
    return render(request, "administration/modeles.html", {
        "modeles": modeles, "lignes": lignes, "peut_regler_profils": peut_regler_profils(request.user),
        "apercus": [m for m in modeles if not apercu.voit_toute_l_administration(m)],
    })


@exige(lambda d: d.peut_gerer_comptes())
def modele(request, code):
    _section(request)
    instance = get_object_or_404(ModeleDroits, code=code)
    if not peut_modifier_profil(request.user, instance):
        messages.error(request, _refus_profil(request.user))
        return redirect("administration:modeles")
    identite = ProfilForm(request.POST or None, instance=instance,
                          initial={"nom": instance.nom, "description": instance.description,
                                   "double_authentification": instance.double_authentification})
    form = DroitsForm(request.POST or None, initial=instance.droits_dict())
    if (request.method == "POST" and identite.is_valid() and form.is_valid()
            and identite.verifier_double_authentification(form.champs_droits())
            and _droits_permis(request.user, form)):
        changements = comptes.modifier_modele(request.user, instance, form.champs_droits(),
                                              identite.cleaned_data["nom"], identite.cleaned_data["description"],
                                              identite.cleaned_data["double_authentification"])
        texte = "Profil enregistré. Il s’appliquera aux prochains comptes." if changements else "Rien n’a changé."
        if "double_authentification" in changements:
            nb = Agent.objects.filter(profil=instance).count()
            texte += (" La double authentification, elle, vaut dès maintenant pour les comptes qui ont ce profil "
                      f"({nb})." if nb else "")
        messages.success(request, texte)
        return redirect("administration:modeles")
    return render(request, "administration/modele.html", {
        "modele": instance, "form": form, "identite": identite,
        "supprimable": comptes.peut_supprimer_modele(instance),
        "nb_comptes": Agent.objects.filter(profil=instance).count(),
        "plages_collectivite": plages_collectivite(),
    })


def _refus_profil(acteur):
    return comptes.REFUS_PROFIL if peut_regler_profils(acteur) else comptes.REFUS_REGLER_PROFILS


def _droits_permis(acteur, form):
    """Vrai si la personne peut donner ces droits ; sinon une erreur s'affiche dans le formulaire."""
    if peut_donner_droits(acteur, form.champs_droits()):
        return True
    form.add_error(None, comptes.REFUS_DROITS)
    return False


@exige(lambda d: d.peut_gerer_comptes())
def modele_creer(request):
    """Nouveau profil préréglé, à partir des droits d'un profil existant (« ?depuis=code ») ou de rien."""
    _section(request)
    if not peut_regler_profils(request.user):
        messages.error(request, comptes.REFUS_REGLER_PROFILS)
        return redirect("administration:modeles")
    depuis = ModeleDroits.objects.filter(code=saisie.code(request.GET.get("depuis"), 50)).first()
    initial = depuis.droits_dict() if depuis else {
        "niveau_general": Niveau.LECTURE, "acces_coordonnees": "aucune", "participants": Niveau.AUCUN,
    }
    identite = ProfilForm(request.POST or None,
                          initial={"double_authentification": depuis.double_authentification if depuis else True})
    form = DroitsForm(request.POST or None, initial=initial)
    if (request.method == "POST" and identite.is_valid() and form.is_valid()
            and identite.verifier_double_authentification(form.champs_droits())
            and _droits_permis(request.user, form)):
        nouveau = comptes.creer_modele(request.user, identite.cleaned_data["nom"],
                                       identite.cleaned_data["description"], form.champs_droits(),
                                       identite.cleaned_data["double_authentification"])
        messages.success(request, f"Profil « {nouveau.nom} » créé : il est proposé à « Ajouter un collègue ».")
        return redirect("administration:modeles")
    return render(request, "administration/modele.html", {
        "modele": None, "form": form, "identite": identite, "depuis": depuis,
        "modeles": ModeleDroits.objects.all(), "plages_collectivite": plages_collectivite(),
    })


@require_POST
@exige(lambda d: d.peut_gerer_comptes())
def modele_supprimer(request, code):
    modele = get_object_or_404(ModeleDroits, code=code)
    if not peut_modifier_profil(request.user, modele):
        messages.error(request, _refus_profil(request.user))
        return redirect("administration:modeles")
    if not comptes.peut_supprimer_modele(modele):
        messages.error(request, "Ce profil ne peut pas être supprimé : le premier compte de l’application l’utilise.")
        return redirect("administration:modele", code=modele.code)
    nom = modele.nom
    nb = comptes.supprimer_modele(request.user, modele)
    texte = f"Profil « {nom} » supprimé."
    if nb:
        texte += f" {nb} compte(s) gardent exactement leurs droits (affichés « Droits personnalisés »)."
    messages.success(request, texte)
    return redirect("administration:modeles")


# --- Voir comme un collègue ou un profil (aperçu en lecture seule, core/voir_comme.py) ---------------------


@require_POST
@exige(lambda d: d.peut_gerer_comptes())
def voir_comme(request):
    """Lance l'aperçu : « compte » (uuid d'un collègue) ou « profil » (code d'un profil préréglé)."""
    compte = profil = None
    if request.POST.get("profil"):
        profil = ModeleDroits.objects.filter(code=saisie.code(request.POST["profil"], 50)).first()
        retour = reverse("administration:modeles")
    else:
        compte = Agent.objects.select_related("profil").filter(uuid=_uuid_ou_none(request.POST.get("compte"))).first()
        retour = reverse("administration:compte", args=[compte.uuid]) if compte else reverse("administration:comptes")
    try:
        apercu.demarrer(request, compte=compte, profil=profil, retour=retour)
    except apercu.CibleRefusee as refus:
        messages.error(request, refus.message)
        return redirect(retour)
    return redirect("accueil:jour")


@require_POST
def voir_comme_fin(request):
    """« Revenir à mon compte » : l'intergiciel laisse passer cette adresse en tant qu'agent réel."""
    etat = apercu.terminer(request, "manuelle")
    if etat is None:
        return redirect("accueil:jour")
    messages.success(request, "Aperçu terminé : vous êtes revenu(e) à votre compte.")
    retour = etat.get("retour") if isinstance(etat, dict) else None
    if retour and request.droits.peut_gerer_comptes() and retour.startswith("/administration/"):
        return redirect(retour)
    return redirect("accueil:jour")


def _uuid_ou_none(valeur):
    try:
        return uuid_module.UUID(str(valeur))
    except ValueError:
        return None


# --- Paramètres, e-mails, journal --------------------------------------------------------------------


@exige(lambda d: d.peut_gerer_parametres())
def parametres(request):
    _section(request)
    instance = Parametres.charger()
    form = ParametresForm(request.POST or None, instance=instance, administrateur=est_administrateur(request.user))
    if request.method == "POST" and form.is_valid():
        changes = {champ: str(form.cleaned_data[champ]) for champ in form.changed_data}
        # Seulement les réglages de ce formulaire : le texte « Vos données personnelles », réglé à part par le DPO,
        # n'est jamais réécrit avec une copie lue au début de la requête.
        form.save(commit=False)
        instance.save(update_fields=[*ParametresForm.Meta.fields, "modifie_le"])
        if changes:
            journal.noter(request, C.PARAMETRES, "parametres_modifies", "Paramètres modifiés", details=changes)
        messages.success(request, "Paramètres enregistrés.")
        return redirect("administration:parametres")
    securite = {
        "publie": bool(instance.securite_contact and instance.securite_expiration),
        "expire": bool(instance.securite_expiration and instance.securite_expiration < timeutils.today()),
    }
    return render(request, "administration/parametres.html",
                  {"form": form, "securite": securite, "parametres": instance,
                   "est_administrateur": est_administrateur(request.user)})


@exige(lambda d: d.peut_gerer_donnees_personnelles())
def texte_information(request):
    """Texte de la page publique « Vos données personnelles », corrigé par le délégué à la protection des données
    lui-même (profil DPO, droit « Données personnelles ») ou par l'administrateur."""
    _section(request)
    instance = Parametres.charger()
    avant = instance.mention_information
    adresse_avant = instance.adresse_dpo
    form = TexteInformationForm(request.POST or None, instance=instance,
                                administrateur=est_administrateur(request.user))
    if request.method == "POST" and form.is_valid():
        texte_change = form.cleaned_data["mention_information"] != avant
        adresse_change = form.cleaned_data["adresse_dpo"] != adresse_avant
        if texte_change or adresse_change:
            with transaction.atomic():
                form.save(commit=False)
                # Sans toucher aux autres réglages.
                instance.save(update_fields=["mention_information", "adresse_dpo", "modifie_le"])
                if texte_change:
                    # DRO-06 : ancien et nouveau texte au journal, avis aux administrateurs et au DPO.
                    journal.noter(request, C.RGPD, "texte_information_modifie",
                                  "Texte « Vos données personnelles » modifié",
                                  details={"mention_information": instance.mention_information,
                                           **textes_emails.details_texte(None, avant, None,
                                                                         instance.mention_information)})
                    textes_emails.prevenir(request, "Texte de la page « Vos données personnelles » modifié",
                                           texte_avant=avant, texte_apres=instance.mention_information,
                                           ou="Administration, Texte « Vos données personnelles »")
                if adresse_change:
                    journal.noter(request, C.RGPD, "adresse_dpo_modifiee",
                                  "Adresse e-mail du délégué à la protection des données modifiée",
                                  details={"adresse_dpo": [adresse_avant, instance.adresse_dpo]})
                    # L'ancienne adresse est prévenue aussi : un changement qu'elle n'attendait pas se voit.
                    textes_emails.prevenir(
                        request, "Adresse e-mail du délégué à la protection des données modifiée",
                        lignes=[f"Adresse avant : {adresse_avant or '(aucune)'}",
                                f"Adresse maintenant : {instance.adresse_dpo or '(aucune)'}"],
                        ou="Administration, Texte « Vos données personnelles »", en_plus=[adresse_avant],
                    )
        messages.success(request, "Texte enregistré.")
        return redirect("administration:texte_information")
    return render(request, "administration/texte_information.html", {
        "form": form, "conservation_mois": instance.conservation_participants_mois,
        "service": instance.nom_service,
    })


def _effets_des_baisses(avant, propose):
    """Ce que les nouvelles durées supprimeraient cette nuit, en phrases ; vide si aucune durée ne baisse (une durée
    qui passe de vide à une valeur compte comme une baisse)."""
    baisses = {champ for champ in DUREES_CONSERVATION
               if getattr(propose, champ) and (avant[champ] is None or getattr(propose, champ) < avant[champ])}
    if not baisses:
        return []
    bilan = conservation.bilan(parametres=propose)
    phrases = []
    if "conservation_participants_mois" in baisses:
        phrases.append(
            f"{bilan['seances']} séance(s) perdront les noms des personnes (données d’avant le "
            f"{bilan['limite']:%d/%m/%Y}) ; {bilan['fiches']} fiche(s) et {bilan['adhesions']} adhésion(s) seront "
            "supprimées, ainsi que les e-mails, personnes à contacter et demandes traitées plus anciens ; le "
            "journal ne désignera plus ces personnes"
        )
    for champ, cle, texte in (
        ("conservation_journal_mois", "journal", "ligne(s) du journal des actions seront supprimées"),
        ("conservation_consultations_mois", "consultations", "ligne(s) du journal des consultations seront supprimées"),
        ("conservation_comptes_desactives_mois", "comptes", "compte(s) désactivé(s) seront supprimés"),
        ("conservation_intervenants_inactifs_mois", "intervenants", "intervenant(s) désactivé(s) seront supprimés"),
    ):
        if champ in baisses and bilan[cle]:
            phrases.append(f"{bilan[cle]} {texte}")
    return phrases


@exige(lambda d: d.peut_gerer_donnees_personnelles())
def reglage_conservation(request):
    """Durées de conservation : droit « Données personnelles » seulement (RGP-07), comme le texte « Vos données
    personnelles » (texte_information). Une durée qui baisse demande une confirmation chiffrée avant d'être
    enregistrée (UTI-02)."""
    _section(request)
    instance = Parametres.charger()
    avant = {champ: getattr(instance, champ) for champ in DUREES_CONSERVATION}
    form = ConservationForm(request.POST or None, instance=instance)
    confirmation, cle = [], ""
    if request.method == "POST" and form.is_valid():
        confirmation = _effets_des_baisses(avant, form.instance)
        # La confirmation vaut pour les durées qu'elle a chiffrées : si elles ont changé entre-temps, elle est
        # redemandée avec les nouveaux chiffres.
        cle = ",".join(str(getattr(form.instance, champ) or "") for champ in DUREES_CONSERVATION)
        if not confirmation or request.POST.get("confirme") == cle:
            changes = {champ: str(form.cleaned_data[champ]) for champ in form.changed_data}
            # Seulement les durées : les autres réglages ne sont jamais réécrits avec une copie lue au début de la
            # requête.
            form.save(commit=False)
            instance.save(update_fields=[*ConservationForm.Meta.fields, "modifie_le"])
            if changes:
                journal.noter(request, C.RGPD, "conservation_modifiee", "Durées de conservation modifiées",
                              details=changes)
            messages.success(request, "Réglages enregistrés.")
            return redirect("administration:conservation")
    return render(request, "administration/conservation.html", {
        "form": form, "bilan": conservation.bilan(), "confirmation": confirmation, "cle_confirmation": cle,
        "a_regler": conservation.reglages_manquants(instance if not form.is_bound else Parametres.charger()),
    })


@exige(lambda d: d.peut_gerer_parametres())
def emails(request):
    """Régler les e-mails : lesquels sont envoyés, quand, avec ou sans copie au service ; lien d'annulation ; e-mails
    créés par l'administration."""
    _section(request)
    modeles = {m.code: m for m in ModeleEmail.objects.all()}
    depuis = timeutils.now() - dt.timedelta(days=30)
    envoyes = dict(
        EmailEnFile.objects.filter(statut=EmailEnFile.Statut.ENVOYE, envoye_le__gte=depuis, est_copie=False)
        .values_list("code").annotate(n=Count("id")).values_list("code", "n")
    )
    lignes = [
        {"modele": modeles[code], "quand": services_emails.QUAND[code], "envoyes": envoyes.get(code, 0),
         "information": code in services_emails.INFORMATION}
        for code in services_emails.ORDRE if code in modeles
    ]
    crees = [
        {"email": e, "quand": emails_automatiques.quand(e), "activites": emails_automatiques.activites_concernees(e),
         "envoyes": envoyes.get(e.code, 0)}
        for e in EmailAutomatique.objects.prefetch_related("sites", "activites")
    ]
    file = {
        "a_envoyer": EmailEnFile.objects.filter(statut=EmailEnFile.Statut.A_ENVOYER).count(),
        "echecs": EmailEnFile.objects.filter(statut=EmailEnFile.Statut.ECHEC, cree_le__gte=depuis).count(),
    }
    return render(request, "administration/emails.html",
                  {"lignes": lignes, "crees": crees, "parametres": Parametres.charger(), "file": file})


REGLAGES_EMAIL = ("actif", "copie_service", "delai_heures")


@exige(lambda d: d.peut_gerer_parametres())
def email(request, code):
    _section(request)
    instance = get_object_or_404(ModeleEmail, code=code)
    parametres = Parametres.charger()
    avant = {champ: getattr(instance, champ) for champ in (*REGLAGES_EMAIL, "sujet", "corps")}
    form = ModeleEmailForm(request.POST or None, instance=instance,
                           information=code in services_emails.INFORMATION, adresse_service=parametres.adresse_service,
                           administrateur=est_administrateur(request.user))
    if request.method == "POST" and form.is_valid():
        objet = form.save(commit=False)
        reglages = {champ: [avant[champ], getattr(objet, champ)] for champ in REGLAGES_EMAIL
                    if avant[champ] != getattr(objet, champ)}
        texte_change = (avant["sujet"], avant["corps"]) != (objet.sujet, objet.corps)
        if texte_change:
            objet.modifie_par = request.user
        nom = instance.get_code_display()
        with transaction.atomic():
            objet.save()
            if reglages:
                journal.noter(request, C.PARAMETRES, "reglage_email_modifie",
                              f"Réglages de l’e-mail « {nom} » modifiés", details=reglages)
            if texte_change:
                _noter_texte_email(request, nom, avant["sujet"], avant["corps"], objet.sujet, objet.corps)
        messages.success(request, f"E-mail « {nom} » enregistré.")
        return redirect("administration:emails")
    return render(request, "administration/email.html", {
        "modele": instance, "form": form, "quand": services_emails.QUAND.get(code, ""),
        "reperes": [(r, services_emails.AIDE_REPERES[r]) for r in services_emails.REPERES],
        "delai_retrait": parametres.delai_retrait_heures,
        "peut_retablir": not textes_emails.est_d_origine(instance),
    })


def _noter_texte_email(request, nom, sujet_avant, corps_avant, sujet_apres, corps_apres, resume=None):
    """DRO-06 : ancien et nouveau texte au journal, avis aux administrateurs et au DPO."""
    resume = resume or f"Texte de l’e-mail « {nom} » modifié"
    journal.noter(request, C.PARAMETRES, "texte_email_modifie", resume,
                  details=textes_emails.details_texte(sujet_avant, corps_avant, sujet_apres, corps_apres))
    textes_emails.prevenir(request, resume, sujet_avant=sujet_avant, texte_avant=corps_avant,
                           sujet_apres=sujet_apres, texte_apres=corps_apres,
                           ou="Administration, Régler les e-mails")


@require_POST
@exige(lambda d: d.peut_gerer_parametres())
def email_texte_origine(request, code):
    """« Rétablir le texte d'origine » d'un e-mail du service (DRO-06) : objet et texte livrés avec l'application.
    Les réglages (envoyé ou non, copie, délai) ne changent pas."""
    with transaction.atomic():
        instance = get_object_or_404(ModeleEmail.objects.select_for_update(), code=code)
        origine = textes_emails.texte_d_origine(instance)
        nom = instance.get_code_display()
        if origine is None or (instance.sujet, instance.corps) == origine:
            messages.info(request, f"L’e-mail « {nom} » a déjà son texte d’origine.")
            return redirect("administration:email", code=code)
        avant = (instance.sujet, instance.corps)
        instance.sujet, instance.corps = origine
        instance.modifie_par = request.user
        instance.save(update_fields=["sujet", "corps", "modifie_par", "modifie_le"])
        _noter_texte_email(request, nom, *avant, *origine, resume=f"Texte d’origine de l’e-mail « {nom} » rétabli")
    messages.success(request, f"Texte d’origine de l’e-mail « {nom} » rétabli.")
    return redirect("administration:email", code=code)


@exige(lambda d: d.peut_gerer_parametres())
def email_lien(request):
    """Lien personnel d'annulation : activé ou non, et sort d'une annulation faite après le délai de retrait."""
    _section(request)
    parametres = Parametres.charger()
    avant = {"annulation_par_lien": parametres.annulation_par_lien,
             "annulation_tardive_lien": parametres.annulation_tardive_lien}
    form = AnnulationParLienForm(request.POST or None, instance=parametres)
    if request.method == "POST" and form.is_valid():
        objet = form.save()
        changes = {cle: [valeur, getattr(objet, cle)] for cle, valeur in avant.items() if valeur != getattr(objet, cle)}
        if changes:
            journal.noter(request, C.PARAMETRES, "parametres_modifies", "Lien d’annulation des e-mails réglé",
                          details=changes)
        messages.success(request, "Réglage enregistré.")
        return redirect("administration:emails")
    return render(request, "administration/email_lien.html",
                  {"form": form, "delai_retrait": parametres.delai_retrait_heures})


def _peut_lire_le_journal(d):
    """Tout le journal (droit « Journal »), ou seulement la catégorie « Données personnelles » (droit « Données
    personnelles », profil DPO)."""
    return d.peut_voir_journal() or d.peut_gerer_donnees_personnelles()


def _noms_des_intervenants(evenements):
    """Nom des intervenants désignés par leur identifiant dans les détails (le texte du journal ne les nomme pas)."""
    identifiants = {e.details.get("intervenant") for e in evenements if isinstance(e.details, dict)} - {None}
    noms = {str(i.uuid): i.nom for i in Intervenant.objects.filter(uuid__in=[
        u for u in identifiants if _uuid_ou_none(u)])}
    for e in evenements:
        cle = e.details.get("intervenant") if isinstance(e.details, dict) else None
        e.intervenant_nom = noms.get(cle, "intervenant supprimé") if cle else ""


@exige(_peut_lire_le_journal)
def journal_liste(request):
    _section(request)
    seulement_rgpd = not request.droits.peut_voir_journal()
    form = JournalFiltreForm(request.GET or None, seulement_rgpd=seulement_rgpd)
    evenements = Evenement.objects.select_related("participant", "seance__activite", "cible_agent")
    if seulement_rgpd:
        evenements = evenements.filter(categorie=C.RGPD)
    if form.is_valid():
        d = form.cleaned_data
        if d.get("debut"):
            evenements = evenements.filter(le__gte=timeutils.aware(_debut_du_jour(d["debut"])))
        if d.get("fin"):
            evenements = evenements.filter(le__lt=timeutils.aware(_debut_du_jour(d["fin"], 1)))
        if d.get("categorie"):
            evenements = evenements.filter(categorie=d["categorie"])
        if d.get("agent"):
            evenements = evenements.filter(agent__uuid=d["agent"])
    page = Paginator(evenements, 50).get_page(request.GET.get("page"))
    _noms_des_intervenants(page.object_list)
    parametres_page = request.GET.copy()
    parametres_page.pop("page", None)
    return render(request, "administration/journal.html", {
        "form": form, "page": page, "requete": parametres_page.urlencode(), "seulement_rgpd": seulement_rgpd,
    })


@exige(lambda d: d.peut_gerer_donnees_personnelles())
def consultations_liste(request):
    """Journal des consultations (core/consultations.py) : qui a ouvert les fiches, quand et où. Pour le délégué à
    la protection des données et l'administrateur."""
    _section(request)
    form = ConsultationsFiltreForm(request.GET or None)
    lignes = Consultation.objects.select_related("participant")
    personne = None
    if form.is_valid():
        d = form.cleaned_data
        if d.get("debut"):
            lignes = lignes.filter(le__gte=timeutils.aware(_debut_du_jour(d["debut"])))
        if d.get("fin"):
            lignes = lignes.filter(le__lt=timeutils.aware(_debut_du_jour(d["fin"], 1)))
        if d.get("agent"):
            lignes = lignes.filter(agent__uuid=d["agent"])
        if d.get("personne"):
            personne = Participant.objects.filter(uuid=d["personne"], anonymise_le__isnull=True).first()
            lignes = lignes.filter(participant=personne) if personne else lignes.none()
    page = Paginator(lignes, 50).get_page(request.GET.get("page"))
    parametres_page = request.GET.copy()
    parametres_page.pop("page", None)
    return render(request, "administration/consultations.html", {
        "form": form, "page": page, "requete": parametres_page.urlencode(), "personne": personne,
        "duree": Parametres.charger().conservation_consultations_mois,
    })


def _debut_du_jour(jour, decalage=0):
    return dt.datetime.combine(jour + dt.timedelta(days=decalage), dt.time(0, 0))


# --- Données personnelles (section 12) ----------------------------------------------------------------


@exige(lambda d: d.peut_gerer_donnees_personnelles())
def rgpd_recherche(request):
    """Choisir la personne qui fait une demande (export ou anonymisation), fiches actives ou désactivées."""
    _section(request)
    recherche_en_cours = request.method == "POST" and "chercher" in request.POST
    form_lien = LienPersonnelForm(None if recherche_en_cours else (request.POST or None), instance=Parametres.charger())
    if request.method == "POST" and not recherche_en_cours:
        if form_lien.is_valid():
            if form_lien.has_changed():
                lien_personnel.changer_duree(form_lien.cleaned_data["lien_personnel_jours"])
                journal.noter(request, C.PARAMETRES, "parametres_modifies", "Paramètres modifiés",
                              details={"lien_personnel_jours": str(form_lien.cleaned_data["lien_personnel_jours"])})
            messages.success(request, "Durée de validité du lien enregistrée.")
            return redirect("administration:rgpd_recherche")
    liste = recherche.montrer(request, Participant.objects.filter(anonymise_le__isnull=True).order_by(
        "nom", "prenom", "pk"))
    personnes = liste["personnes"]
    aujourd_hui = timeutils.today()
    demandes = list(demandes_donnees.a_traiter())
    for demande in demandes:
        demande.repondre_avant = demandes_donnees.repondre_avant(demande.recue_le)
        demande.en_retard = demandes_donnees.en_retard(demande, aujourd_hui)
    consultations.noter(request, consultations.Type.RGPD_RECHERCHE, nombre=len(personnes))
    return render(request, "administration/rgpd_recherche.html",
                  {**liste, "demandes": demandes, "form_lien": form_lien},
                  status=400 if form_lien.errors else 200)


@exige(lambda d: d.peut_gerer_donnees_personnelles())
def rgpd_fiche(request, uuid):
    _section(request)
    participant = get_object_or_404(Participant, uuid=uuid, anonymise_le__isnull=True)
    # Toutes les actions sont envoyées par formulaire (POST) : une adresse ouverte ou rechargée n'exporte rien.
    action = request.POST.get("action") if request.method == "POST" else None
    if action == "copie":
        # Copie remise à la personne (RGP-11) : page lisible à imprimer, sans lien personnel. La demande de copie
        # reste « à traiter » jusqu'au bouton « Réponse envoyée ».
        journal.noter(request, C.RGPD, "copie_donnees_preparee", "Copie des données préparée (droit d’accès)",
                      participant=participant)
        consultations.noter(request, consultations.Type.EXPORT, participant)
        return render(request, "administration/rgpd_copie.html", copie_donnees.copie(participant))
    if action == "fichier":
        # Fichier pour un autre logiciel (réversibilité), sans lien personnel ; pas la copie remise à la personne.
        journal.noter(request, C.RGPD, "fiche_exportee",
                      "Fichier des données de la fiche téléchargé (format JSON, pour un autre logiciel)",
                      participant=participant)
        consultations.noter(request, consultations.Type.EXPORT, participant)
        reponse = HttpResponse(copie_donnees.fichier_json(participant), content_type="application/json; charset=utf-8")
        reponse["Content-Disposition"] = f'attachment; filename="donnees-{participant.uuid}.json"'
        return reponse
    if action == "anonymiser":
        identite = request.POST.get("identite_verifiee") == "1"
        if request.POST.get("confirme") == "1" and identite:
            # Vérification de l'identité notée avant l'anonymisation, sur la fiche (RGP-11).
            journal.noter(request, C.RGPD, "identite_verifiee",
                          "Identité de la personne vérifiée avant l’anonymisation", participant=participant)
            rgpd.anonymiser(request.user, participant)
            messages.success(request, "Fiche anonymisée.")
            if request.droits.peut_voir_participants():
                return redirect("participants:liste")
            return redirect("administration:rgpd_recherche")
        return render(request, "administration/rgpd_anonymiser.html", {
            "participant": participant, "resultat": rgpd.resultat_anonymisation(participant),
            "erreur": request.POST.get("confirme") == "1" and not identite,
        }, status=400 if request.POST.get("confirme") == "1" else 200)
    if action == "reponse_envoyee":
        choisie = _uuid_ou_none(request.POST.get("demande"))
        demande = participant.demandes_donnees.filter(uuid=choisie).first() if choisie else None
        if demande is not None and demandes_donnees.marquer_traitees(
                participant.demandes_donnees.filter(pk=demande.pk), request.user):
            journal.noter(request, C.RGPD, "demande_donnees_traitee",
                          f"Réponse envoyée à la personne : {demande.get_type_display().lower()}",
                          participant=participant)
            messages.success(request, "Réponse notée comme envoyée.")
        return redirect("administration:rgpd_fiche", uuid=participant.uuid)
    if action == "limiter":
        if limitation.limiter(request, participant):
            messages.success(request, "Utilisation des données limitée.")
        return redirect("administration:rgpd_fiche", uuid=participant.uuid)
    if action == "lever_limitation":
        if limitation.lever(request, participant):
            messages.success(request, "Limitation levée.")
        return redirect("administration:rgpd_fiche", uuid=participant.uuid)
    if action == "renouveler_lien" and request.method == "POST" and (
            participant.lien_empreinte or participant.lien_ancienne_empreinte):
        if rgpd.renouveler_lien(request, participant):
            messages.success(request, "L’ancien lien d’annulation ne fonctionne plus.")
        return redirect("administration:rgpd_fiche", uuid=participant.uuid)
    # E-mails qui portent le lien actuel (ou celui d'avant le passage aux empreintes, s'il fonctionne encore).
    empreintes = [participant.lien_empreinte] if participant.lien_empreinte else []
    if lien_personnel.ancien_valable(participant):
        empreintes.append(participant.lien_ancienne_empreinte)
    avec_lien = EmailEnFile.objects.filter(participant=participant, est_copie=False, lien_empreinte__in=empreintes)
    aujourd_hui = timeutils.today()
    demandes = list(demandes_donnees.de_la_personne(participant))
    for demande in demandes:
        demande.repondre_avant = demandes_donnees.repondre_avant(demande.recue_le)
        demande.en_retard = demandes_donnees.en_retard(demande, aujourd_hui)
    consultations.noter(request, consultations.Type.RGPD_FICHE, participant)
    return render(request, "administration/rgpd_fiche.html", {
        "participant": participant,
        "demandes": demandes,
        "en_attente": any(d.traitee_le is None for d in demandes),
        "lien_envoye": avec_lien.filter(statut=EmailEnFile.Statut.ENVOYE).exists(),
        "lien_en_file": avec_lien.filter(statut=EmailEnFile.Statut.A_ENVOYER).exists(),
        "lien_valable_jusquau": lien_personnel.valable_jusquau(participant),
        "lien_valable": lien_personnel.est_valable(participant) or lien_personnel.ancien_valable(participant),
    })
