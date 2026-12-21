"""Pages de connexion des agents (mot de passe, double authentification, compte Microsoft) et « Mon compte »."""

import uuid

import segno
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout, update_session_auth_hash
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST

from accounts import activation as activation_par_lien
from accounts import appareils, codes_secours, directory, oidc, services, totp
from accounts.forms import (
    ActivationForm,
    ChangerMotDePasseForm,
    CodeForm,
    ConnexionForm,
    EmailForm,
    NouveauMotDePasseForm,
)
from core import journal, timeutils
from core.chiffrement import SecretIllisible, chiffrer, dechiffrer
from core.jetons_mot_de_passe import jeton_valable
from core.journal import C
from core.middleware import SESSION_CODE_DEMANDE, SESSION_EXPIREE, SESSION_SANS_CODE, est_connecte
from core.models import Agent, ModeConnexion, TentativeConnexion
from core.permissions import double_authentification_exigee
from core.security import (
    DEMANDES_MOT_DE_PASSE_PAR_IP,
    ESSAIS_MICROSOFT_PAR_IP,
    dans_reseau_collectivite,
    essai_permis,
    ip_bloquee,
    noter_echec_ip,
    reseau_de,
)
from core.services import sessions
from core.services.emails_agents import avertir_compte, enregistrer_demande

EMETTEUR = "Activités Seniors"
SESSION_OIDC = "oidc_tentative"
CONTEXTE_SECRET = b"session.totp_en_activation"
MOT_DE_PASSE = TentativeConnexion.Objet.MOT_DE_PASSE
MICROSOFT = TentativeConnexion.Objet.MICROSOFT

MESSAGES = {
    # Pages où l'agent est déjà identifié (code, changement de mot de passe) : jamais sur la page de connexion.
    services.SUSPENDU: ("Trop d’essais pour ce compte. Le blocage peut durer jusqu’à une heure ; en cas de doute, "
                        "appelez l’administrateur."),
}
TROP_D_ESSAIS_IP = "Trop d’essais depuis cet appareil. Réessayez dans un quart d’heure."
FREIN = ("Beaucoup d’essais de connexion en ce moment sur l’application : patientez quelques secondes, puis "
         "réessayez.")
CODE_DEMANDE_ICI = ("Depuis cet appareil, le code de double authentification vous est demandé : la connexion sans code "
                    "n’est permise que depuis le réseau de la collectivité ou une tablette reconnue.")


def _apres_mot_de_passe(request, agent, suite=None, mfa_externe=False):
    """Étape suivante une fois le mot de passe (ou le compte Microsoft) vérifié : connexion sans code si elle est
    permise ici (AUT-04), sinon code, sinon activation de la double authentification."""
    services.demarrer_etape_code(request, agent, suite, mfa_externe=mfa_externe)
    if services.connexion_sans_code_permise(request, agent):
        return redirect(services.terminer_connexion(request, agent, sans_code=True) or "accueil:jour")
    if not double_authentification_exigee(agent):
        messages.info(request, CODE_DEMANDE_ICI)
    # Dispense du code : SENIORS_OIDC_TRUST_MFA réglé ET double authentification Microsoft faite pendant cette
    # tentative (accounts/oidc.py, _preuve_mfa).
    if mfa_externe and settings.SENIORS_OIDC_TRUST_MFA:
        return redirect(services.terminer_connexion(request, agent) or "accueil:jour")
    return redirect("accounts:code" if agent.a_double_authentification else "accounts:activation")


def message_refus():
    """Seul message de refus de la page de connexion (AUT-05) : le même pour une adresse inconnue, un compte
    désactivé, suspendu ou qui se connecte avec Microsoft, un mauvais mot de passe et un annuaire qui ne répond pas.
    Il ne dépend que des réglages du site, jamais du compte."""
    texte = ("Connexion refusée : vérifiez l’adresse e-mail et le mot de passe. Après plusieurs essais faux, le "
             "compte peut être bloqué jusqu’à une heure ; en cas de doute, appelez l’administrateur.")
    if directory.est_active():
        texte += (" Pour un compte relié à l’annuaire de la collectivité, si cela continue, l’annuaire ne répond "
                  "peut-être pas : réessayez dans un instant.")
    if oidc.est_active():
        texte += (" Si votre compte utilise le compte Microsoft de la collectivité, passez par le bouton « Se "
                  "connecter avec le compte Microsoft ».")
    return texte


def _contexte_connexion(**extra):
    return {"ldap": directory.est_active(), "microsoft": oidc.est_active(), **extra}


@never_cache
@sensitive_post_parameters("mot_de_passe")
def connexion(request):
    if est_connecte(request):
        return redirect("accueil:jour")
    suite = services.suite_sure(request, request.GET.get("suite") or request.POST.get("suite"))
    expiree = request.session.pop(SESSION_EXPIREE, False)
    code_demande = request.session.pop(SESSION_CODE_DEMANDE, False)
    form = ConnexionForm(request.POST or None)
    erreur = None
    if request.method == "POST" and form.is_valid():
        request.session.pop(appareils.SESSION_ETAPE, None)
        # Appareil reconnu pour ce compte (AUT-02) : ni la limite par adresse IP, ni le frein global (INT-01). Le frein
        # épargne aussi tout appareil reconnu (tablette) et le réseau de la collectivité, qui échappe aussi à la
        # limite par adresse (toute la mairie sort souvent par une seule adresse).
        reconnu = appareils.agent_reconnu(request, form.cleaned_data["email"]) is not None
        collectivite = dans_reseau_collectivite(request.client_ip)
        if not (reconnu or collectivite) and ip_bloquee(reseau_de(request.client_ip)):
            erreur = TROP_D_ESSAIS_IP
        elif not (reconnu or appareils.tablette_reconnue(request)) and not essai_permis(request.client_ip):
            erreur = FREIN
        else:
            issue, agent = services.verifier_mot_de_passe(
                request, form.cleaned_data["email"], form.cleaned_data["mot_de_passe"]
            )
            if issue == services.OK:
                return _apres_mot_de_passe(request, agent, suite)
            erreur = message_refus()
    return render(
        request,
        "accounts/connexion.html",
        _contexte_connexion(form=form, erreur=erreur, suite=suite or "", expiree=expiree, code_demande=code_demande),
    )


@never_cache
def code(request):
    agent = services.agent_en_attente(request)
    if agent is None:
        messages.info(request, "Le délai est dépassé : recommencez la connexion.")
        return redirect("accounts:login")
    if not agent.a_double_authentification:
        return redirect("accounts:activation")
    form = CodeForm(request.POST or None)
    erreur = None
    if request.method == "POST" and form.is_valid():
        if services.suspendu_pour(request, agent, "code") or (
                not appareils.reconnu(request, agent) and not dans_reseau_collectivite(request.client_ip)
                and ip_bloquee(reseau_de(request.client_ip))):
            erreur = MESSAGES[services.SUSPENDU]
        elif services.verifier_code(request, agent, form.cleaned_data["code"]):
            suite = services.terminer_connexion(request, agent)
            restants = codes_secours.restants(agent)
            if restants <= 3:
                messages.warning(request, f"Il vous reste {restants} code(s) de secours : pensez à en créer d’autres.")
            return redirect(suite or "accueil:jour")
        else:
            erreur = "Ce code n’est pas bon. Vérifiez l’heure de votre téléphone et réessayez."
    return render(request, "accounts/code.html", {"form": form, "erreur": erreur, "agent": agent})


@never_cache
def activer(request, uid, jeton):
    """Lien d'activation reçu par e-mail (AUT-01) : prouve l'accès à la boîte de l'agent dans ce navigateur, puis
    l'agent se connecte et installe son téléphone. Le lien ne sert qu'une fois (il meurt à l'activation)."""
    agent = activation_par_lien.agent_du_lien(uid, jeton)
    if agent is None:
        return render(request, "accounts/lien_activation_invalide.html", status=400)
    request.session.cycle_key()  # la preuve ne va jamais dans une session qu'un autre aurait posée à l'avance
    activation_par_lien.noter_preuve(request, agent)
    journal.noter(None, C.CONNEXION, "lien_activation_ouvert", "Lien d’activation ouvert", cible_agent=agent,
                  details={"ip": request.client_ip})
    messages.success(request, "Lien vérifié. Connectez-vous maintenant pour installer l’application "
                              "d’authentification sur votre téléphone.")
    return redirect("accounts:login")


@never_cache
def activation(request):
    """Première connexion : activer la double authentification (code QR), puis montrer les codes de secours.
    Seulement au bout d'un lien reçu par e-mail, ouvert dans ce navigateur, pendant les 72 heures où l'activation est
    ouverte (accounts/activation.py) : le mot de passe seul ne suffit pas."""
    agent = services.agent_en_attente(request)
    if agent is None:
        return redirect("accounts:login")
    if agent.a_double_authentification:
        return redirect("accounts:code")
    if not activation_par_lien.preuve_valable(request, agent):
        request.session.pop(services.SESSION_SECRET, None)
        return render(request, "accounts/activation_lien_requis.html", {
            "agent": agent, "ouverte": activation_par_lien.ouverte(agent),
            "limite": activation_par_lien.limite(agent),
        })
    secret = None
    chiffre = request.session.get(services.SESSION_SECRET)
    if chiffre:
        try:
            secret = dechiffrer(chiffre, CONTEXTE_SECRET)
        except SecretIllisible:
            secret = None
    if secret is None:
        secret = totp.generate_secret()
        request.session[services.SESSION_SECRET] = chiffrer(secret, CONTEXTE_SECRET)
    form = ActivationForm(request.POST or None)
    erreur = None
    if request.method == "POST" and form.is_valid():
        if totp.verify(secret, form.cleaned_data["code"]) is not None:
            codes = services.activer_double_authentification(agent, secret)
            journal.noter(None, C.COMPTE, "mfa_activee", "Double authentification activée", cible_agent=agent,
                          details={"ip": request.client_ip})
            adresse_ip = request.client_ip or "inconnue"
            avertir_compte(agent, [f"la double authentification a été activée (application d'authentification "
                                   f"installée sur un téléphone), depuis l'adresse IP {adresse_ip}."])
            suite = services.terminer_connexion(request, agent)
            return render(request, "accounts/codes_secours.html", {"codes": codes, "suite": suite or "/"})
        erreur = "Ce code n’est pas bon. Vérifiez que l’heure de la tablette ou du téléphone est juste."
    uri = totp.provisioning_uri(secret, agent.email, EMETTEUR)
    qr = segno.make(uri, error="m").svg_data_uri(scale=6, border=2)
    return render(
        request,
        "accounts/activation.html",
        {"form": form, "erreur": erreur, "qr": qr, "secret": totp.format_secret(secret), "agent": agent},
    )


@require_POST
def deconnexion(request):
    if request.user.is_authenticated:
        journal.noter(request, C.CONNEXION, "deconnexion", "Déconnexion", cible_agent=request.user)
    sessions.retirer(request)
    logout(request)
    # « Quitter » envoie d'abord cette demande par fetch (accueil/static/accueil/hors-connexion.js, DRO-07) : la
    # tablette n'efface les séances du jour et les noms des inscrits qu'après cette réponse ; sans réseau, la demande
    # est gardée et renvoyée d'office au retour du réseau. Les pointages en attente d'envoi restent sur la tablette
    # (ceux d'un collègue comme les siens : MET-01) ; les préférences d'affichage du pointage (7.2) aussi.
    if request.headers.get("Accept", "").startswith("application/json"):
        response = JsonResponse({"deconnecte": True})
    else:
        response = redirect("accounts:login")
    response["Clear-Site-Data"] = '"cache"'
    messages.success(request, "Vous êtes déconnecté(e).")
    return response


@never_cache
def mot_de_passe_oublie(request):
    """Même réponse, avec le même travail donc dans le même temps, que l'adresse soit celle d'un compte ou non : la
    page ne cherche pas le compte et rien ne part pendant la requête. Elle enregistre l'empreinte de l'adresse ; la
    minuterie d'envoi fait le reste (core/services/emails_agents.py). Toutes les demandes comptent dans la limite par
    adresse IP."""
    form = EmailForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ip = reseau_de(request.client_ip)
        bloquee = ip_bloquee(request.client_ip) or ip_bloquee(ip, MOT_DE_PASSE, DEMANDES_MOT_DE_PASSE_PAR_IP)
        noter_echec_ip(ip, MOT_DE_PASSE)
        if not bloquee:
            enregistrer_demande(form.cleaned_data["email"])
        return render(request, "accounts/lien_envoye.html")
    return render(request, "accounts/mot_de_passe_oublie.html", {"form": form})


def _agent_du_lien(uid, jeton):
    agent = None
    if _uuid_ok(uid):
        agent = Agent.objects.filter(uuid=uid, is_active=True, mode_connexion=ModeConnexion.LOCAL).first()
    if agent is None or not jeton_valable(agent, jeton):
        return None
    return agent


def _uuid_ok(valeur):
    try:
        uuid.UUID(valeur)
    except ValueError:
        return False
    return True


@never_cache
@sensitive_post_parameters("mot_de_passe", "confirmation")
def choisir_mot_de_passe(request, uid, jeton):
    """Lien reçu par e-mail : invitation d'un nouveau collègue ou mot de passe oublié."""
    agent = _agent_du_lien(uid, jeton)
    if agent is None:
        return render(request, "accounts/lien_invalide.html", status=400)
    form = NouveauMotDePasseForm(request.POST or None, agent=agent)
    if request.method == "POST" and form.is_valid():
        agent.set_password(form.cleaned_data["mot_de_passe"])
        agent.mot_de_passe_change_le = timeutils.now()
        agent.echecs_connexion = 0
        agent.verrouille_jusqua = None
        agent.save()
        journal.noter(None, C.COMPTE, "mot_de_passe_choisi", "Mot de passe choisi par lien", cible_agent=agent)
        # Nouveau mot de passe : les sessions ouvertes avec l'ancien sont fermées partout (DRO-04).
        sessions.fermer_toutes_les_sessions(agent, None, "mot de passe choisi par lien")
        # Le lien reçu par e-mail prouve l'accès à la boîte : la double authentification pourra être activée dans ce
        # navigateur, si l'activation est ouverte (accounts/activation.py).
        request.session.cycle_key()
        activation_par_lien.noter_preuve(request, agent)
        messages.success(request, "Votre mot de passe est enregistré. Connectez-vous.")
        return redirect("accounts:login")
    return render(request, "accounts/choisir_mot_de_passe.html", {"form": form, "agent": agent})


# --- Compte Microsoft (OpenID Connect) ----------------------------------------------------------


def _microsoft_trop_d_essais(request):
    """Départ ou retour Microsoft : compté pour l'adresse (réseau /64 en IPv6) ; refus au-delà de
    ESSAIS_MICROSOFT_PAR_IP en un quart d'heure (comme Rendevo)."""
    if dans_reseau_collectivite(request.client_ip):
        return None  # toute la mairie sort par une même adresse : jamais bloquée (comme le frein global)
    reseau = reseau_de(request.client_ip)
    if ip_bloquee(reseau, MICROSOFT, ESSAIS_MICROSOFT_PAR_IP):
        return render(request, "accounts/connexion.html",
                      _contexte_connexion(form=ConnexionForm(), erreur=TROP_D_ESSAIS_IP), status=429)
    noter_echec_ip(reseau, MICROSOFT)
    return None


def oidc_depart(request):
    if not oidc.est_active():
        raise Http404
    if (refus := _microsoft_trop_d_essais(request)) is not None:
        return refus
    tentative = oidc.nouvelle_tentative()
    adresse = oidc.adresse_autorisation(tentative)
    if adresse is None:
        return render(
            request, "accounts/connexion.html",
            _contexte_connexion(form=ConnexionForm(), erreur="Le service de connexion Microsoft ne répond pas. "
                                "Réessayez dans un instant."),
        )
    request.session[SESSION_OIDC] = tentative
    return redirect(adresse)


def oidc_retour(request):
    if not oidc.est_active():
        raise Http404
    # La tentative ne sert qu'une fois : retirée de la session avant toute vérification.
    tentative = request.session.pop(SESSION_OIDC, None)
    if (refus := _microsoft_trop_d_essais(request)) is not None:
        return refus
    erreur = "La connexion avec le compte Microsoft n’a pas abouti. Réessayez."
    if "iss" in request.GET and request.GET["iss"] != oidc.emetteur_configure():
        # RFC 9207 : si le fournisseur indique son identité dans le retour, ce doit être la sienne.
        resultat = oidc.Resultat(oidc.JETON_INVALIDE, detail="iss_retour")
    elif "error" in request.GET:
        resultat = oidc.Resultat(oidc.REFUSE, detail=oidc.erreur_fournisseur(request.GET["error"]))
    else:
        resultat = oidc.echanger(request.GET.get("code"), request.GET.get("state"), tentative)
    if resultat.statut == oidc.OK:
        agent = Agent.objects.filter(
            mode_connexion=ModeConnexion.OIDC, identifiant_externe=resultat.identifiant, is_active=True
        ).first()
        if agent is not None and not services.suspendu_pour(request, agent, "code"):
            return _apres_mot_de_passe(request, agent, mfa_externe=resultat.mfa)
        erreur = "Ce compte Microsoft n’a pas accès à l’application. Demandez à l’administrateur."
    journal.noter(None, C.CONNEXION, "connexion_microsoft_refusee", f"Connexion Microsoft refusée ({resultat.statut})",
                  details={"detail": resultat.detail})
    return render(request, "accounts/connexion.html", _contexte_connexion(form=ConnexionForm(), erreur=erreur))


# --- Mon compte -----------------------------------------------------------------------------------


def mon_compte(request):
    return render(
        request,
        "accounts/mon_compte.html",
        {"restants": codes_secours.restants(request.user), "local": request.user.mode_connexion == ModeConnexion.LOCAL,
         "double_exigee": double_authentification_exigee(request.user)},
    )


@sensitive_post_parameters("actuel", "mot_de_passe", "confirmation")
def changer_mot_de_passe(request):
    agent = request.user
    if agent.mode_connexion != ModeConnexion.LOCAL:
        raise PermissionDenied
    if services.est_suspendu(agent):
        messages.error(request, MESSAGES[services.SUSPENDU])
        return redirect("accounts:mon_compte")
    form = ChangerMotDePasseForm(request.POST or None, agent=agent)
    if request.method == "POST" and not form.is_valid() and "actuel" in form.errors:
        services.noter_echec(agent, request, "mot_de_passe")
    if request.method == "POST" and form.is_valid():
        agent.set_password(form.cleaned_data["mot_de_passe"])
        agent.mot_de_passe_change_le = timeutils.now()
        agent.save()
        update_session_auth_hash(request, agent)
        # Les autres sessions du compte sont fermées ; celle-ci reste ouverte.
        sessions.fermer_toutes_les_sessions(agent, request, "mot de passe changé", garder=request)
        if not request.session.get(SESSION_SANS_CODE):
            # Seulement après une connexion complète (avec le code) : jamais depuis une session sans code.
            appareils.reconnaitre(request, agent)
        journal.noter(request, C.COMPTE, "mot_de_passe_change", "Mot de passe changé", cible_agent=agent)
        messages.success(request, "Mot de passe changé.")
        return redirect("accounts:mon_compte")
    return render(request, "accounts/changer_mot_de_passe.html", {"form": form})


def nouveaux_codes(request):
    """Nouveaux codes de secours, après un code de l'application (preuve de possession du téléphone)."""
    form = ActivationForm(request.POST or None)
    erreur = None
    if request.method == "POST" and form.is_valid():
        if services.verifier_code(request, request.user, form.cleaned_data["code"]):
            codes = codes_secours.generer(request.user)
            journal.noter(request, C.COMPTE, "codes_secours_regeneres", "Nouveaux codes de secours",
                          cible_agent=request.user)
            suite = reverse("accounts:mon_compte")
            return render(request, "accounts/codes_secours.html", {"codes": codes, "suite": suite})
        erreur = "Ce code n’est pas bon."
    return render(request, "accounts/nouveaux_codes.html", {"form": form, "erreur": erreur})
