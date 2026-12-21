"""Étapes de la connexion d'un agent : mot de passe, verrouillage, double authentification.

Déroulé :
1. L'agent saisit son e-mail et son mot de passe (local ou annuaire). S'ils sont corrects, la session ne contient
   que l'identifiant du compte et l'heure (5 minutes pour la suite) : il n'est PAS encore connecté.
2. Il saisit le code de son application d'authentification ou un code de secours (ou, la première fois, il
   active la double authentification en scannant un code QR).
3. Seulement alors : `login()` de Django, nouvelle clé de session et drapeau `mfa_verifie` (contrôlé par
   core.middleware.LoginRequiredMiddleware sur toutes les pages).

Exception : un compte dont le profil rend la double authentification facultative et dont les droits restent
limités au pointage (core.permissions.double_authentification_exigee) est connecté dès l'étape 1. Sa session est
marquée « sans code » : si ses droits changent, elle est fermée à la requête suivante (LoginRequiredMiddleware).

Verrouillage progressif du compte : tous les 5 échecs consécutifs (mot de passe ou code), suspension de 1, 5,
15 puis 60 minutes. Compte rattaché à l'annuaire : 3 échecs suffisent pour une suspension de 30 minutes, pour ne
jamais faire verrouiller le compte de l'agent dans l'annuaire de la collectivité. En plus, limite par adresse IP
(core/security.py).

La page de connexion ne dit pas si un compte existe (audit du 21 décembre 2026, AUT-05) : adresse inconnue, compte
désactivé, compte suspendu, compte qui se connecte avec Microsoft et mauvais mot de passe donnent la même réponse
(REFUSE), après le même travail (un mot de passe vérifié contre une empreinte, l'essai compté pour l'adresse IP).
Le mot de passe d'un compte suspendu n'est pas vérifié pour de vrai (compte de l'annuaire : jamais envoyé à
l'annuaire), et sa suspension ne s'allonge pas.
"""

import datetime as dt

from django.contrib.auth import login
from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.utils.http import url_has_allowed_host_and_scheme

from accounts import codes_secours, directory, totp
from accounts.mails import avertir_compte
from core import journal, timeutils
from core.journal import C
from core.middleware import SESSION_ACTIVITE, SESSION_CONNEXION_LE, SESSION_MFA, SESSION_SANS_CODE
from core.models import Agent, ModeConnexion
from core.security import noter_echec_ip

SESSION_AGENT = "pre_mfa_agent"
SESSION_DEBUT = "pre_mfa_debut"
SESSION_SUITE = "pre_mfa_suite"
SESSION_SECRET = "pre_mfa_secret"
SESSION_MFA_EXTERNE = "pre_mfa_externe"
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


def noter_echec(agent, request, motif):
    """Compte un échec (mot de passe ou code) et suspend le compte si besoin."""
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
    noter_echec_ip(request.client_ip)
    journal.noter(None, C.CONNEXION, "connexion_echec", f"Échec de connexion ({motif})", cible_agent=agent,
                  details={"ip": request.client_ip})
    return agent


def _refus_sans_compte(request, mot_de_passe):
    """Refus sans essai réel : même travail qu'un vrai essai (empreinte vérifiée, essai compté pour l'adresse IP)."""
    check_password(mot_de_passe or "", _HASH_FACTICE)
    noter_echec_ip(request.client_ip)
    return REFUSE, None


def verifier_mot_de_passe(request, email, mot_de_passe):
    """(issue, agent). L'agent n'est renvoyé qu'en cas de succès. Issue REFUSE pour tout refus, quel que soit le compte
    (AUT-05) ; ANNUAIRE_INDISPONIBLE seulement quand l'annuaire ne répond pas."""
    agent = Agent.objects.filter(email__iexact=(email or "").strip(), is_active=True).first()
    if agent is None or agent.mode_connexion == ModeConnexion.OIDC or est_suspendu(agent):
        return _refus_sans_compte(request, mot_de_passe)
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
            noter_echec_ip(request.client_ip)
            return ANNUAIRE_INDISPONIBLE, None
        noter_echec(agent, request, "mot_de_passe")
        return REFUSE, None
    if agent.check_password(mot_de_passe or ""):
        return OK, agent
    noter_echec(agent, request, "mot_de_passe")
    return REFUSE, None


def demarrer_etape_code(request, agent, suite=None, mfa_externe=False):
    request.session.cycle_key()
    request.session[SESSION_AGENT] = agent.pk
    request.session[SESSION_DEBUT] = int(timeutils.now().timestamp())
    request.session[SESSION_MFA_EXTERNE] = bool(mfa_externe)
    if suite:
        request.session[SESSION_SUITE] = suite


def agent_en_attente(request):
    """Agent dont le mot de passe vient d'être vérifié (étape « code »), ou None si l'étape a expiré."""
    pk = request.session.get(SESSION_AGENT)
    debut = request.session.get(SESSION_DEBUT, 0)
    if not pk or int(timeutils.now().timestamp()) - debut > DUREE_ETAPE:
        return None
    return Agent.objects.filter(pk=pk, is_active=True).first()


def verifier_code(request, agent, code):
    """Code TOTP ou code de secours. Renvoie True si accepté (et l'enregistre : anti-rejeu)."""
    if est_suspendu(agent):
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
    for cle in (SESSION_AGENT, SESSION_DEBUT, SESSION_SUITE, SESSION_SECRET, SESSION_MFA_EXTERNE):
        request.session.pop(cle, None)
    Agent.objects.filter(pk=agent.pk).update(echecs_connexion=0, verrouille_jusqua=None)
    login(request, agent, backend="django.contrib.auth.backends.ModelBackend")
    maintenant = int(timeutils.now().timestamp())
    request.session[SESSION_MFA] = True
    request.session[SESSION_CONNEXION_LE] = maintenant
    request.session[SESSION_ACTIVITE] = maintenant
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
    agent.totp_secret = ""
    agent.totp_confirme_le = None
    agent.totp_dernier_pas = 0
    agent.save(update_fields=["totp_secret", "totp_confirme_le", "totp_dernier_pas"])
    agent.codes_secours.all().delete()
    journal.noter(par, C.COMPTE, "mfa_reinitialisee", "Double authentification réinitialisée", cible_agent=agent)
    avertir_compte(agent, ["la double authentification a été réinitialisée : à la prochaine connexion, il faudra "
                           "réinstaller l'application d'authentification sur le téléphone."], par=par)
