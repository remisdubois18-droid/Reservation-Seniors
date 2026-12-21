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
from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.services import reinitialiser_double_authentification
from administration.forms import (
    DUREES_CONSERVATION,
    AnnulationParLienForm,
    ConservationForm,
    ConsultationsFiltreForm,
    DroitsForm,
    IdentiteForm,
    JournalFiltreForm,
    ModeleEmailForm,
    NouveauCompteForm,
    ParametresForm,
    ProfilForm,
)
from core import consultations, journal, timeutils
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
from core.models.participants import nouveau_jeton
from core.permissions import (
    acces_pointage_seul,
    double_authentification_exigee,
    peut_donner_droits,
    peut_gerer_compte,
    peut_modifier_profil,
    refus_gestion,
    reglages_differents,
    resume_reglages,
)
from core.services import annee, comptes, conservation, demandes_donnees, emails_automatiques, rgpd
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
            ("eye", "Créer, modifier ou supprimer un profil (rôle)", reverse("administration:modeles"),
             "Qui peut faire quoi : droits de départ de chaque rôle"),
        ]
    if d.peut_gerer_referentiels():
        activites += [
            ("calendar", "Créer ou modifier une activité", reverse("administration:activites"),
             "Nom, site, lieu, places, formules, animateurs"),
            ("card", "Gérer les formules", reverse("administration:referentiel", args=["formules"]),
             "Ce à quoi une personne a droit"),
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
             "Délais, seuil d’absences, pointage, renouvellement"),
        ]
    if d.peut_gerer_donnees_personnelles():
        messages_reglages.append((
            "shield", "Régler la conservation des données", reverse("administration:conservation"),
            "Durées de conservation, page « Vos données personnelles »",
        ))
    if d.peut_voir_journal():
        suivi.append(("history", "Voir qui a modifié quoi (journal)", reverse("administration:journal"),
                      "Toutes les actions, par date et par personne"))
        conflits = EnvoiHorsConnexion.objects.filter(issue=EnvoiHorsConnexion.Issue.CONFLIT).count()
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
    return render(request, "administration/accueil.html", {
        "themes": themes, "a_renouveler": annee.bandeau(d),
        # Durées que le délégué à la protection des données n'a pas encore renseignées : rappel à lui seul (et à
        # l'administrateur), jamais aux autres comptes.
        "conservation_a_regler": conservation.reglages_manquants() if d.peut_gerer_donnees_personnelles() else [],
    })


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
            envoye = comptes.envoyer_acces(agent)
            return render(request, "administration/collegue_cree.html", {"agent": agent, "envoye": envoye})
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
    return render(request, "administration/compte.html", {
        "agent": agent,
        "secteurs": secteurs,
        "resume": resume_reglages(agent, len(secteurs)),
        "ajuste": reglages_differents(agent),
        "est_moi": agent.pk == request.user.pk,
        "double_exigee": double_authentification_exigee(agent),
        "voir_comme_refus": _refus_voir_comme(request.user, agent),
        "refus_gestion": refus_gestion(request.user, agent),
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
        modele = get_object_or_404(ModeleDroits, code=request.POST["modele"])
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
    form = IdentiteForm(request.POST or None, initial=initial, actuel=agent.mode_connexion)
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
                      "À la prochaine connexion, la personne devra réinstaller l’application sur son téléphone. "
                      "À faire si elle a perdu son téléphone et ses codes de secours.", "Oui, réinitialiser",
                      "refresh"),
    "desactiver": ("Désactiver ce compte ?", "La personne ne pourra plus se connecter. Rien n’est effacé.",
                   "Oui, désactiver", "lock"),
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
                if comptes.envoyer_acces(agent):
                    journal.noter(request, C.COMPTE, "acces_renvoye", "Lien d’accès renvoyé", cible_agent=agent)
                    messages.success(request, "E-mail envoyé.")
                else:
                    messages.error(request, "L’e-mail n’a pas pu partir : la messagerie de l’application ne "
                                   "fonctionne pas (voir « Suivre les e-mails envoyés »). Réessayez plus tard.")
            elif action == "reinitialiser":
                reinitialiser_double_authentification(agent, par=request)
                messages.success(request, "Double authentification réinitialisée.")
            else:
                comptes.activer(request.user, agent, action == "reactiver")
                messages.success(request, "Compte réactivé." if action == "reactiver" else "Compte désactivé.")
        except comptes.ErreurCompte as erreur:
            messages.error(request, erreur.message)
        return redirect(retour)
    return render(request, "core/confirmer.html", {
        "question": question, "texte": f"{agent.nom_complet} — {texte}", "bouton": bouton, "icone": icone,
        "retour": retour, "classe_bouton": "btn-red" if action == "desactiver" else "btn-green",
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
    return render(request, "administration/modeles.html", {"modeles": modeles, "lignes": lignes})


@exige(lambda d: d.peut_gerer_comptes())
def modele(request, code):
    _section(request)
    instance = get_object_or_404(ModeleDroits, code=code)
    if not peut_modifier_profil(request.user, instance):
        messages.error(request, comptes.REFUS_PROFIL)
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
    })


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
    depuis = ModeleDroits.objects.filter(code=request.GET.get("depuis", "")).first()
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
        "modeles": ModeleDroits.objects.all(),
    })


@require_POST
@exige(lambda d: d.peut_gerer_comptes())
def modele_supprimer(request, code):
    modele = get_object_or_404(ModeleDroits, code=code)
    if not peut_modifier_profil(request.user, modele):
        messages.error(request, comptes.REFUS_PROFIL)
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
        profil = ModeleDroits.objects.filter(code=request.POST["profil"]).first()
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
    form = ParametresForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        changes = {champ: str(form.cleaned_data[champ]) for champ in form.changed_data}
        form.save()
        if changes:
            journal.noter(request, C.PARAMETRES, "parametres_modifies", "Paramètres modifiés", details=changes)
        messages.success(request, "Paramètres enregistrés.")
        return redirect("administration:parametres")
    return render(request, "administration/parametres.html", {"form": form, "parametres": instance})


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
    """Durées de conservation et texte « Vos données personnelles » : droit « Données personnelles » seulement
    (RGP-07). Une durée qui baisse demande une confirmation chiffrée avant d'être enregistrée (UTI-02)."""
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
            changes = {champ: str(form.cleaned_data[champ]) for champ in form.changed_data
                       if champ != "mention_information"}
            if "mention_information" in form.changed_data:
                changes["mention_information"] = "texte modifié"
            form.save()
            if changes:
                journal.noter(request, C.RGPD, "conservation_modifiee",
                              "Durées de conservation ou page « Vos données personnelles » modifiées", details=changes)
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
                           information=code in services_emails.INFORMATION, adresse_service=parametres.adresse_service)
    if request.method == "POST" and form.is_valid():
        objet = form.save(commit=False)
        reglages = {champ: [avant[champ], getattr(objet, champ)] for champ in REGLAGES_EMAIL
                    if avant[champ] != getattr(objet, champ)}
        texte_change = (avant["sujet"], avant["corps"]) != (objet.sujet, objet.corps)
        if texte_change:
            objet.modifie_par = request.user
        objet.save()
        nom = instance.get_code_display()
        if reglages:
            journal.noter(request, C.PARAMETRES, "reglage_email_modifie", f"Réglages de l’e-mail « {nom} » modifiés",
                          details=reglages)
        if texte_change:
            journal.noter(request, C.PARAMETRES, "texte_email_modifie", f"Texte de l’e-mail « {nom} » modifié")
        messages.success(request, f"E-mail « {nom} » enregistré.")
        return redirect("administration:emails")
    return render(request, "administration/email.html", {
        "modele": instance, "form": form, "quand": services_emails.QUAND.get(code, ""),
        "reperes": [(r, services_emails.AIDE_REPERES[r]) for r in services_emails.REPERES],
        "delai_retrait": parametres.delai_retrait_heures,
    })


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
    personnes = Participant.objects.filter(anonymise_le__isnull=True).order_by("nom", "prenom")
    aujourd_hui = timeutils.today()
    demandes = list(demandes_donnees.a_traiter())
    for demande in demandes:
        demande.repondre_avant = demandes_donnees.repondre_avant(demande.recue_le)
        demande.en_retard = demandes_donnees.en_retard(demande, aujourd_hui)
    consultations.noter(request, consultations.Type.RGPD_RECHERCHE, nombre=personnes.count())
    return render(request, "administration/rgpd_recherche.html", {"personnes": personnes, "demandes": demandes})


@exige(lambda d: d.peut_gerer_donnees_personnelles())
def rgpd_fiche(request, uuid):
    _section(request)
    participant = get_object_or_404(Participant, uuid=uuid, anonymise_le__isnull=True)
    action = request.POST.get("action") if request.method == "POST" else request.GET.get("action")
    if action == "exporter":
        journal.noter(request, C.RGPD, "fiche_exportee", "Export des données de la fiche (droit d’accès)",
                      participant=participant)
        consultations.noter(request, consultations.Type.EXPORT, participant)
        # Le fichier contient les demandes encore en attente (et leurs précisions) : marquées traitées après.
        contenu = rgpd.exporter_json(participant)
        demandes_donnees.traiter_copie(participant, request.user)
        reponse = HttpResponse(contenu, content_type="application/json; charset=utf-8")
        reponse["Content-Disposition"] = f'attachment; filename="donnees-{participant.uuid}.json"'
        return reponse
    if action == "anonymiser":
        if request.method == "POST" and request.POST.get("confirme") == "1":
            rgpd.anonymiser(request.user, participant)
            messages.success(request, "Fiche anonymisée.")
            if request.droits.peut_voir_participants():
                return redirect("participants:liste")
            return redirect("administration:rgpd_recherche")
        resultat = rgpd.resultat_anonymisation(participant)
        return render(request, "core/confirmer.html", {
            "question": f"Anonymiser la fiche de {participant.nom_affiche} ?",
            "texte": "Cette action est définitive : elle ne peut pas être annulée, même en restaurant une copie de "
                     "sécurité.",
            "titre_liste": "Seront effacés :", "liste": resultat["effaces"],
            "notes": [resultat["gardes"], resultat["boite"]],
            "bouton": "Oui, anonymiser", "icone": "trash", "couleur": "r", "classe_bouton": "btn-red",
            "retour": reverse("administration:rgpd_fiche", args=[participant.uuid]),
            "champs": [("action", "anonymiser")],
        })
    if action == "demandes_traitees" and request.method == "POST":
        choisie = _uuid_ou_none(request.POST.get("demande"))
        demande = participant.demandes_donnees.filter(uuid=choisie).first() if choisie else None
        if demande is not None and demandes_donnees.marquer_traitees(
                participant.demandes_donnees.filter(pk=demande.pk), request.user):
            journal.noter(request, C.RGPD, "demande_donnees_traitee",
                          f"Demande sur les données marquée comme traitée : {demande.get_type_display().lower()}",
                          participant=participant)
            messages.success(request, "Demande marquée comme traitée.")
        return redirect("administration:rgpd_fiche", uuid=participant.uuid)
    if action == "renouveler_lien" and request.method == "POST" and participant.jeton_annulation:
        # Lien transféré ou perdu : l'ancien ne fonctionne plus ; un nouveau part avec le prochain e-mail (et dans
        # les e-mails encore en file, mis à jour).
        ancien, nouveau = participant.jeton_annulation, nouveau_jeton()
        with transaction.atomic():
            Participant.objects.filter(pk=participant.pk).update(jeton_annulation=nouveau)
            for message in EmailEnFile.objects.select_for_update().filter(
                participant=participant, statut=EmailEnFile.Statut.A_ENVOYER, corps__contains=ancien
            ):
                message.corps = message.corps.replace(ancien, nouveau)
                message.save(update_fields=["corps"])
        journal.noter(request, C.RGPD, "lien_annulation_renouvele", "Lien personnel d’annulation rendu inutilisable",
                      participant=participant)
        messages.success(request, "L’ancien lien d’annulation ne fonctionne plus.")
        return redirect("administration:rgpd_fiche", uuid=participant.uuid)
    avec_lien = EmailEnFile.objects.filter(
        participant=participant, est_copie=False, corps__contains=participant.jeton_annulation or "-"
    )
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
    })
