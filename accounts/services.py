"""Étapes de la connexion d'un agent : mot de passe, verrouillage, double authentification.

Déroulé :
1. L'agent saisit son e-mail et son mot de passe (local ou annuaire). S'ils sont corrects, la session ne contient
   que l'identifiant du compte et l'heure (5 minutes pour la suite) : il n'est PAS encore connecté.
2. Il saisit le code de son application d'authentification ou un code de secours (ou, la première fois, il
   active la double authentification en scannant un code QR).
3. Seulement alors : `login()` de Django, nouvelle clé de session et drapeau `mfa_verifie` (contrôlé par
   core.middleware.LoginRequiredMiddleware sur toutes les pages).

Exception : un compte dont le profil rend la double authentification facultative et dont les droits restent
limités au pointage (core.permissions.double_authentification_exigee) est connecté dès l'étape 1, mais seulement
depuis le réseau de la collectivité (plages réglées par l'administrateur) ou depuis une tablette reconnue
(accounts/appareils.py) : connexion_sans_code_permise. Ailleurs, le code lui est demandé comme à tous. Sa session est
marquée « sans code » : si ses droits changent, elle est fermée à la requête suivante (LoginRequiredMiddleware).

Verrouillage progressif du compte : tous les 5 échecs consécutifs (mot de passe ou code), suspension de 1, 5,
15 puis 60 minutes. Compte rattaché à l'annuaire : 3 échecs suffisent pour une suspension de 30 minutes, pour ne
jamais faire verrouiller le compte de l'agent dans l'annuaire de la collectivité. En plus, limite par adresse IP et
frein global aux échecs de tout le site (core/security.py).

Appareil reconnu (AUT-02, accounts/appareils.py) : sur l'appareil où l'agent s'est déjà connecté complètement, ni la
suspension de son compte, ni la limite par adresse IP, ni le frein global ne s'appliquent ; l'appareil a son propre
plafond d'essais. Exception : un compte de l'annuaire reste suspendu après 3 échecs, même sur un appareil reconnu,
pour ne jamais faire verrouiller son compte dans l'annuaire. « Débloquer » (fiche du collègue) lève la suspension.

La page de connexion ne dit pas si un compte existe (audit du 21 décembre 2026, AUT-05) : adresse inconnue, compte
désactivé, compte suspendu, compte qui se connecte avec Microsoft, compte de l'annuaire (annuaire injoignable
compris) et mauvais mot de passe donnent la même réponse (REFUSE ou ANNUAIRE_INDISPONIBLE, même message), après le
même travail (un mot de passe vérifié contre une empreinte, l'essai compté pour l'adresse IP, sauf sur l'appareil
reconnu du compte où il l'est pour l'appareil). Le mot de passe d'un compte suspendu n'est pas vérifié pour de vrai
(compte de l'annuaire : jamais envoyé à l'annuaire), et sa suspension ne s'allonge pas.
"""

import datetime as dt

from django.contrib.auth import login
from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.utils.http import url_has_allowed_host_and_scheme

from accounts import activation, appareils, codes_secours, directory, totp
from core import journal, timeutils
from core.journal import C
from core.middleware import SESSION_ACTIVITE, SESSION_CONNEXION_LE, SESSION_MFA, SESSION_SANS_CODE
from core.models import Agent, ModeConnexion
from core.permissions import double_authentification_exigee
from core.security import dans_reseau_collectivite, noter_echec_ip, reseau_de
from core.services import sessions
from core.services.emails_agents import avertir_compte

SESSION_AGENT = "pre_mfa_agent"
SESSION_DEBUT = "pre_mfa_debut"
SESSION_SUITE = "pre_mfa_suite"
SESSION_SECRET = "pre_mfa_secret"
SESSION_MFA_EXTERNE = "pre_mfa_externe"
SESSION_VERSION_ATTENTE = "pre_mfa_version"
DUREE_ETAPE = 5 * 60

ECHECS_PAR_PALIER = 5
PALIERS_MINUTES = (1, 5, 15, 60)
ECHECS_ANNUAIRE = 3
SUSPENSION_ANNUAIRE_MINUTES = 30

_HASH_FACTICE = make_password("mot-de-passe-factice-pour-egaliser-les-durees")

# Issues d'une tentative avec mot de passe. SUSPENDU ne sort plus de verifier_mot_de_passe (AUT-05) : il sert aux
# pages où l'agent est déjà identifié (code, changement de mot de passe).
OK = "ok"
REFUSE = "refuse"
SUSPENDU = "suspendu"
ANNUAIRE_INDISPONIBLE = "annuaire_indisponible"


def suite_sure(request, valeur):
    if valeur and url_has_allowed_host_and_scheme(valeur, allowed_hosts={request.get_host()}, require_https=False):
        if valeur.startswith("/") and not valeur.startswith(("//", "/connexion/", "/annuler/", "/pointage/")):
            return valeur
    return None


def est_suspendu(agent):
    return agent.verrouille_jusqua is not None and agent.verrouille_jusqua > timeutils.now()


def suspendu_pour(request, agent, motif="mot_de_passe"):
    """Suspension du compte telle qu'elle s'applique à CET appareil : un appareil reconnu passe outre, sauf pour le
    mot de passe d'un compte de l'annuaire (protection du compte dans l'annuaire de la collectivité)."""
    if not est_suspendu(agent):
        return False
    if agent.mode_connexion == ModeConnexion.LDAP and motif == "mot_de_passe":
        return True
    return not appareils.reconnu(request, agent)


def noter_echec(agent, request, motif):
    """Compte un échec (mot de passe ou code) et suspend le compte si besoin. Sur un appareil reconnu, l'essai est déjà
    compté pour l'appareil : ni le compte (sauf mot de passe de l'annuaire), ni l'adresse IP, ni le frein global."""
    if appareils.reconnu(request, agent) and not (agent.mode_connexion == ModeConnexion.LDAP
                                                  and motif == "mot_de_passe"):
        appareils.noter_echec(request, agent)
        journal.noter(None, C.CONNEXION, "connexion_echec", f"Échec de connexion ({motif}, appareil reconnu)",
                      cible_agent=agent, details={"ip": request.client_ip})
        return agent
    with transaction.atomic():
        agent = Agent.objects.select_for_update().get(pk=agent.pk)
        agent.echecs_connexion += 1
        if agent.mode_connexion == ModeConnexion.LDAP and motif == "mot_de_passe":
            if agent.echecs_connexion % ECHECS_ANNUAIRE == 0:
                agent.verrouille_jusqua = timeutils.now() + dt.timedelta(minutes=SUSPENSION_ANNUAIRE_MINUTES)
        elif agent.echecs_connexion % ECHECS_PAR_PALIER == 0:
            palier = min(agent.echecs_connexion // ECHECS_PAR_PALIER, len(PALIERS_MINUTES)) - 1
            agent.verrouille_jusqua = timeutils.now() + dt.timedelta(minutes=PALIERS_MINUTES[palier])
        agent.save(update_fields=["echecs_connexion", "verrouille_jusqua"])
    noter_echec_ip(reseau_de(request.client_ip))
    journal.noter(None, C.CONNEXION, "connexion_echec", f"Échec de connexion ({motif})", cible_agent=agent,
                  details={"ip": request.client_ip})
    return agent


def _refus_sans_compte(request, mot_de_passe, compter_ip=True):
    """Refus sans essai réel : même travail qu'un vrai essai (empreinte vérifiée, essai compté pour l'adresse IP)."""
    check_password(mot_de_passe or "", _HASH_FACTICE)
    if compter_ip:
        noter_echec_ip(reseau_de(request.client_ip))
    return REFUSE, None


def verifier_mot_de_passe(request, email, mot_de_passe):
    """(issue, agent). L'agent n'est renvoyé qu'en cas de succès. Issue REFUSE pour tout refus, quel que soit le compte
    (AUT-05) ; ANNUAIRE_INDISPONIBLE seulement quand l'annuaire ne répond pas."""
    agent = Agent.objects.filter(email__iexact=(email or "").strip(), is_active=True).first()
    if agent is None or agent.mode_connexion == ModeConnexion.OIDC:
        return _refus_sans_compte(request, mot_de_passe)
    if suspendu_pour(request, agent):
        # Appareil reconnu pour ce compte : l'essai y est déjà compté pour l'appareil (AUT-02).
        return _refus_sans_compte(request, mot_de_passe, compter_ip=not appareils.reconnu(request, agent))
    if agent.mode_connexion == ModeConnexion.LDAP:
        resultat = directory.authentifier(agent.email, mot_de_passe, agent.identifiant_externe)
        if resultat.statut == directory.OK:
            return OK, agent
        # Refus d'un compte de l'annuaire : même travail que tout autre refus (empreinte vérifiée, essai compté pour
        # l'adresse IP), y compris quand l'annuaire ne répond pas ou que sa connexion est fermée (AUT-05).
        check_password(mot_de_passe or "", _HASH_FACTICE)
        if resultat.statut in (directory.INDISPONIBLE, directory.MAL_CONFIGURE):
            journal.noter(None, C.CONNEXION, "annuaire_indisponible", f"Annuaire : {resultat.statut}",
                          cible_agent=agent)
            if not appareils.reconnu(request, agent):
                noter_echec_ip(reseau_de(request.client_ip))
            return ANNUAIRE_INDISPONIBLE, None
        noter_echec(agent, request, "mot_de_passe")
        return REFUSE, None
    if agent.check_password(mot_de_passe or ""):
        return OK, agent
    noter_echec(agent, request, "mot_de_passe")
    return REFUSE, None


def connexion_sans_code_permise(request, agent):
    """AUT-04 : la double authentification n'est pas demandée à ce compte (profil qui la rend facultative, droits
    limités au pointage) ET la connexion vient du réseau de la collectivité ou d'une tablette reconnue."""
    if double_authentification_exigee(agent):
        return False
    return dans_reseau_collectivite(request.client_ip) or appareils.tablette_reconnue(request)


def demarrer_etape_code(request, agent, suite=None, mfa_externe=False):
    request.session.cycle_key()
    request.session[SESSION_AGENT] = agent.pk
    request.session[SESSION_DEBUT] = int(timeutils.now().timestamp())
    request.session[SESSION_MFA_EXTERNE] = bool(mfa_externe)
    request.session[SESSION_VERSION_ATTENTE] = agent.version_session
    appareils.marquer_etape(request, agent)
    if suite:
        request.session[SESSION_SUITE] = suite


def agent_en_attente(request):
    """Agent dont le mot de passe vient d'être vérifié (étape « code »), ou None si l'étape a expiré ou si les
    sessions du compte ont été fermées entre-temps."""
    pk = request.session.get(SESSION_AGENT)
    debut = request.session.get(SESSION_DEBUT, 0)
    if not pk or int(timeutils.now().timestamp()) - debut > DUREE_ETAPE:
        return None
    agent = Agent.objects.filter(pk=pk, is_active=True).first()
    if agent is None or request.session.get(SESSION_VERSION_ATTENTE) != agent.version_session:
        return None
    return agent


def verifier_code(request, agent, code):
    """Code TOTP ou code de secours. Renvoie True si accepté (et l'enregistre : anti-rejeu)."""
    if suspendu_pour(request, agent, "code"):
        return False
    texte = (code or "").strip()
    if codes_secours.normaliser(texte):
        if codes_secours.consommer(agent, texte):
            journal.noter(None, C.CONNEXION, "code_secours_utilise", "Code de secours utilisé", cible_agent=agent)
            return True
    else:
        pas = totp.verify(agent.totp_secret, texte, last_step=agent.totp_dernier_pas)
        if pas is not None:
            updated = Agent.objects.filter(pk=agent.pk, totp_dernier_pas__lt=pas).update(totp_dernier_pas=pas)
            if updated:
                return True
    noter_echec(agent, request, "code")
    return False


def terminer_connexion(request, agent, sans_code=False):
    """Seul appelant de login() : la double authentification est faite, ou n'est pas demandée à ce compte
    (`sans_code`, voir double_authentification_exigee)."""
    suite = request.session.get(SESSION_SUITE)
    for cle in (SESSION_AGENT, SESSION_DEBUT, SESSION_SUITE, SESSION_SECRET, SESSION_MFA_EXTERNE,
                SESSION_VERSION_ATTENTE, appareils.SESSION_ETAPE):
        request.session.pop(cle, None)
    activation.effacer_preuve(request)
    Agent.objects.filter(pk=agent.pk).update(echecs_connexion=0, verrouille_jusqua=None)
    login(request, agent, backend="django.contrib.auth.backends.ModelBackend")
    maintenant = int(timeutils.now().timestamp())
    request.session[SESSION_MFA] = True
    request.session[SESSION_CONNEXION_LE] = maintenant
    request.session[SESSION_ACTIVITE] = maintenant
    sessions.enregistrer(request, agent, sans_code=sans_code)
    if not sans_code:
        appareils.reconnaitre(request, agent)
    if sans_code:
        request.session[SESSION_SANS_CODE] = True
        journal.noter(request, C.CONNEXION, "connexion",
                      f"Connexion sans double authentification (profil « {agent.profil} »)", cible_agent=agent)
    else:
        journal.noter(request, C.CONNEXION, "connexion", "Connexion", cible_agent=agent)
    return suite


def activer_double_authentification(agent, secret):
    agent.totp_secret = secret
    agent.totp_confirme_le = timeutils.now()
    agent.totp_dernier_pas = totp.time_step()
    agent.save(update_fields=["totp_secret", "totp_confirme_le", "totp_dernier_pas"])
    return codes_secours.generer(agent)


def reinitialiser_double_authentification(agent, par=None):
    """Efface le téléphone et les codes de secours, ferme toutes les sessions du compte, ouvre l'activation pour
    72 heures et envoie à l'agent un avertissement et le lien d'activation (accounts/activation.py)."""
    from core.services.emails_agents import envoyer_lien_activation

    with transaction.atomic():
        agent.totp_secret = ""
        agent.totp_confirme_le = None
        agent.totp_dernier_pas = 0
        agent.save(update_fields=["totp_secret", "totp_confirme_le", "totp_dernier_pas"])
        agent.codes_secours.all().delete()
        journal.noter(par, C.COMPTE, "mfa_reinitialisee", "Double authentification réinitialisée", cible_agent=agent)
        sessions.fermer_toutes_les_sessions(agent, par, "double authentification réinitialisée")
        activation.ouvrir(agent)
        avertir_compte(agent, ["la double authentification a été réinitialisée : vous allez recevoir un lien, "
                               "valable 3 jours, pour installer de nouveau l'application d'authentification sur "
                               "votre téléphone."], par=par)
        envoyer_lien_activation(agent, reinitialisation=True)


def debloquer(agent, par=None):
    """Lève la suspension du compte (essais faux tapés, peut-être, par quelqu'un d'autre)."""
    Agent.objects.filter(pk=agent.pk).update(echecs_connexion=0, verrouille_jusqua=None)
    journal.noter(par, C.COMPTE, "compte_debloque", "Compte débloqué (essais de connexion remis à zéro)",
                  cible_agent=agent)
