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
15 puis 60 minutes. En plus, limite par adresse IP et frein global aux échecs de tout le site (core/security.py).

Mot de passe d'un compte rattaché à l'annuaire (comme Rendevo) : compteur propre, pour ne jamais faire verrouiller le
compte Windows de l'agent dans l'annuaire de la collectivité. L'échec est compté AVANT l'envoi du mot de passe, sous
un bail de quelques secondes (un seul essai à la fois par compte) ; au N-ième, la suspension est posée d'avance ;
un sort inconnu (coupure, délai après l'envoi) compte comme un échec. N et la durée viennent de la politique de
verrouillage de l'annuaire réglée par l'administrateur (politique_annuaire ; à défaut 3 essais, 30 minutes) : si
elle est abaissée alors que la période compte déjà N essais, la suspension est posée sans rien envoyer. Ce budget
s'applique sur tous les appareils, reconnus compris. Un mot de passe vide, fait seulement d'espaces ou contenant le
caractère nul est refusé d'emblée, avant toute lecture de compte (verifier_mot_de_passe).

Appareil reconnu (AUT-02, accounts/appareils.py) : sur l'appareil où l'agent s'est déjà connecté complètement, ni la
suspension de son compte (codes ou mot de passe local faux), ni la limite par adresse IP, ni le frein global ne
s'appliquent ; l'appareil a son propre plafond d'essais. « Débloquer » (fiche du collègue) lève les suspensions.

La page de connexion ne dit pas si un compte existe (audit du 21 décembre 2026, AUT-05) : adresse inconnue, compte
désactivé, compte suspendu, compte qui se connecte avec Microsoft, compte de l'annuaire (annuaire injoignable
compris) et mauvais mot de passe donnent la même réponse (REFUSE ou ANNUAIRE_INDISPONIBLE, même message), après le
même travail (un mot de passe vérifié contre une empreinte, l'essai compté pour l'adresse IP, sauf sur l'appareil
reconnu du compte où il l'est pour l'appareil). Le mot de passe d'un compte suspendu n'est pas vérifié pour de vrai
(compte de l'annuaire : jamais envoyé à l'annuaire), et sa suspension ne s'allonge pas.
"""

import datetime as dt
from dataclasses import dataclass

from django.contrib.auth import login
from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.utils.http import url_has_allowed_host_and_scheme

from accounts import activation, appareils, codes_secours, directory, totp
from core import journal, timeutils
from core.journal import C
from core.middleware import SESSION_ACTIVITE, SESSION_CONNEXION_LE, SESSION_MFA, SESSION_SANS_CODE
from core.models import Agent, ModeConnexion, Parametres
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
# Mot de passe de l'annuaire (comme Rendevo) : budget propre au compte, tiré de la politique de verrouillage de
# l'annuaire (politique_annuaire). Sans politique renseignée : 3 essais, puis 30 minutes.
ECHECS_ANNUAIRE = 3
SUSPENSION_ANNUAIRE_MINUTES = 30
MARGE_ANNUAIRE_MINUTES = 5
# Bail posé pendant l'échange avec l'annuaire : un seul essai à la fois par compte ; il expire seul si le processus
# meurt pendant l'échange.
# Assez long pour couvrir l'échange le plus lent (délais de chaque serveur, secours compris).
BAIL_ANNUAIRE = dt.timedelta(seconds=60)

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


def annuaire_bloque(agent):
    """Vrai si un mot de passe de l'annuaire est en route pour ce compte (bail), ou après N refus (suspension)."""
    return agent.annuaire_bloque_jusqua is not None and agent.annuaire_bloque_jusqua > timeutils.now()


def fin_suspension(agent):
    """Fin de la suspension en cours (codes ou mots de passe faux, mot de passe de l'annuaire), ou None."""
    fins = [fin for fin in (agent.verrouille_jusqua, agent.annuaire_bloque_jusqua) if fin and fin > timeutils.now()]
    return max(fins) if fins else None


def politique_annuaire():
    """(N, minutes) : mots de passe de l'annuaire refusés avant suspension, et durée de la suspension. Même règle que
    Rendevo, d'après la politique de verrouillage de l'annuaire réglée par l'administrateur (« Sécurité des
    connexions ») : N = max(1, min(3, S − 2)) et max(30, W + 5) minutes, S étant le seuil de l'annuaire et W la
    durée de son verrouillage. S = 0 (l'annuaire ne verrouille pas), ou politique pas encore renseignée : 3 essais,
    30 minutes."""
    reglages = Parametres.charger()
    seuil, fenetre = reglages.annuaire_seuil_verrouillage, reglages.annuaire_fenetre_verrouillage
    if not seuil:
        return ECHECS_ANNUAIRE, SUSPENSION_ANNUAIRE_MINUTES
    return (max(1, min(ECHECS_ANNUAIRE, seuil - 2)),
            max(SUSPENSION_ANNUAIRE_MINUTES, (fenetre or 0) + MARGE_ANNUAIRE_MINUTES))


@dataclass(frozen=True)
class _BailAnnuaire:
    identifiant: str
    jusqua: dt.datetime
    suspend: bool
    compteur: int


def _prendre_bail_annuaire(agent):
    """Avant l'envoi du mot de passe : l'échec est compté D'AVANCE, et un bail est posé (un seul essai à la fois).
    Le compteur dit combien de mots de passe sont partis depuis la dernière suspension : dès qu'il atteint N, c'est la
    suspension qui est posée d'avance, à la place du bail (un processus arrêté pendant l'échange ne peut plus la faire
    perdre). Si l'administrateur a abaissé N et que la période en compte déjà N ou plus, la suspension est posée sans
    rien envoyer. None si un bail ou une suspension court encore, ou si le compte n'est plus celui qui a été lu
    (désactivé, basculé, relié à une autre entrée) : aucun envoi."""
    nombre, minutes = politique_annuaire()
    with transaction.atomic():
        frais = Agent.objects.select_for_update().get(pk=agent.pk)
        maintenant = timeutils.now()
        inchange = (frais.is_active and frais.mode_connexion == ModeConnexion.LDAP and frais.identifiant_externe
                    and frais.identifiant_externe == agent.identifiant_externe)
        if not inchange or annuaire_bloque(frais):
            return None
        if frais.echecs_annuaire >= nombre:
            # N abaissé entre deux essais : la période a déjà son compte, la suspension commence (nouvelle période).
            frais.echecs_annuaire = 0
            frais.annuaire_bloque_jusqua = maintenant + dt.timedelta(minutes=minutes)
            frais.save(update_fields=["echecs_annuaire", "annuaire_bloque_jusqua"])
            return None
        frais.echecs_annuaire += 1
        suspend = frais.echecs_annuaire >= nombre
        frais.annuaire_bloque_jusqua = maintenant + (dt.timedelta(minutes=minutes) if suspend else BAIL_ANNUAIRE)
        frais.save(update_fields=["echecs_annuaire", "annuaire_bloque_jusqua"])
    return _BailAnnuaire(frais.identifiant_externe, frais.annuaire_bloque_jusqua, suspend, frais.echecs_annuaire)


def _rendre_bail_annuaire(agent, bail, resultat):
    """Après l'échange : mot de passe accepté = compteur remis à zéro ; parti sans être accepté (refus ou sort
    inconnu, resultat.compte) = échec gardé, et au N-ième la suspension posée d'avance reste (le compteur repart de
    zéro pour la période suivante) ; erreur certainement antérieure à l'envoi = échec rendu, mais seulement si le
    compteur et le bail (ou la suspension) sont restés tels qu'ils ont été posés (après « Débloquer » pendant
    l'échange, qui a déjà rendu un essai, rien de plus n'est rendu). Le bail (ou la suspension d'un N-ième mot de
    passe accepté ou jamais parti) est levé : le nôtre seulement, jamais une suspension plus longue ni le bail d'un
    essai plus récent. Renvoie False si le compte a été désactivé, basculé ou relié à une
    autre entrée pendant l'échange (rien n'est alors touché, et la connexion est refusée)."""
    with transaction.atomic():
        frais = Agent.objects.select_for_update().get(pk=agent.pk)
        if frais.mode_connexion != ModeConnexion.LDAP or frais.identifiant_externe != bail.identifiant:
            return False
        garder = False
        if resultat.statut == directory.OK:
            frais.echecs_annuaire = 0
        elif resultat.compte:
            garder = bail.suspend
            if garder:
                frais.echecs_annuaire = 0
        elif frais.echecs_annuaire == bail.compteur and frais.annuaire_bloque_jusqua == bail.jusqua:
            frais.echecs_annuaire = max(frais.echecs_annuaire - 1, 0)
        if garder:
            # Suspension levée par un administrateur pendant l'échange : reposée, jamais raccourcie.
            if frais.annuaire_bloque_jusqua is None or frais.annuaire_bloque_jusqua < bail.jusqua:
                frais.annuaire_bloque_jusqua = bail.jusqua
        elif frais.annuaire_bloque_jusqua is not None and frais.annuaire_bloque_jusqua <= bail.jusqua:
            frais.annuaire_bloque_jusqua = None
        frais.save(update_fields=["echecs_annuaire", "annuaire_bloque_jusqua"])
    return frais.is_active


def suspendu_pour(request, agent, motif="mot_de_passe"):
    """Suspension du compte (codes ou mots de passe faux) telle qu'elle s'applique à CET appareil : un appareil
    reconnu passe outre. Le mot de passe de l'annuaire a son propre budget, qui s'applique à tous les appareils
    (annuaire_bloque, _prendre_bail_annuaire)."""
    if not est_suspendu(agent):
        return False
    return not appareils.reconnu(request, agent)


def noter_echec(agent, request, motif):
    """Compte un échec (mot de passe local ou code) et suspend le compte si besoin. Sur un appareil reconnu, l'essai
    est déjà compté pour l'appareil : ni le compte, ni l'adresse IP, ni le frein global. Les mots de passe de
    l'annuaire ont leur propre compteur (_prendre_bail_annuaire)."""
    if appareils.reconnu(request, agent):
        appareils.noter_echec(request, agent)
        journal.noter(None, C.CONNEXION, "connexion_echec", f"Échec de connexion ({motif}, appareil reconnu)",
                      cible_agent=agent, details={"ip": request.client_ip})
        return agent
    with transaction.atomic():
        agent = Agent.objects.select_for_update().get(pk=agent.pk)
        agent.echecs_connexion += 1
        if agent.echecs_connexion % ECHECS_PAR_PALIER == 0:
            palier = min(agent.echecs_connexion // ECHECS_PAR_PALIER, len(PALIERS_MINUTES)) - 1
            agent.verrouille_jusqua = timeutils.now() + dt.timedelta(minutes=PALIERS_MINUTES[palier])
        agent.save(update_fields=["echecs_connexion", "verrouille_jusqua"])
    noter_echec_ip(reseau_de(request.client_ip))
    journal.noter(None, C.CONNEXION, "connexion_echec", f"Échec de connexion ({motif})", cible_agent=agent,
                  details={"ip": request.client_ip})
    return agent


def _refus_sans_compte(request, mot_de_passe, agent=None):
    """Refus sans essai réel : même travail qu'un vrai essai (empreinte vérifiée, essai compté pour l'adresse IP, ou
    pour l'appareil reconnu du compte)."""
    check_password(mot_de_passe or "", _HASH_FACTICE)
    _compter_refus(request, agent)
    return REFUSE, None


def _compter_refus(request, agent):
    """Refus compté pour l'appareil reconnu de ce compte (s'il l'est), sinon pour l'adresse IP (AUT-02, AUT-05)."""
    if agent is not None and appareils.reconnu(request, agent):
        appareils.noter_echec(request, agent)
    else:
        noter_echec_ip(reseau_de(request.client_ip))


def verifier_mot_de_passe(request, email, mot_de_passe):
    """(issue, agent). L'agent n'est renvoyé qu'en cas de succès. Issue REFUSE pour tout refus, quel que soit le compte
    (AUT-05) ; ANNUAIRE_INDISPONIBLE seulement quand l'annuaire ne répond pas. Mot de passe vide, fait seulement
    d'espaces ou contenant le caractère nul : refusé d'emblée, avant toute lecture de compte et tout bail."""
    if directory.mot_de_passe_impossible(mot_de_passe):
        return _refus_sans_compte(request, mot_de_passe)
    agent = Agent.objects.filter(email__iexact=(email or "").strip(), is_active=True).first()
    if agent is None or agent.mode_connexion == ModeConnexion.OIDC:
        return _refus_sans_compte(request, mot_de_passe)
    if suspendu_pour(request, agent):
        return _refus_sans_compte(request, mot_de_passe, agent)
    if agent.mode_connexion == ModeConnexion.LDAP:
        return _verifier_par_l_annuaire(request, agent, mot_de_passe)
    if agent.check_password(mot_de_passe or ""):
        return OK, agent
    noter_echec(agent, request, "mot_de_passe")
    return REFUSE, None


def _verifier_par_l_annuaire(request, agent, mot_de_passe):
    """Mot de passe d'un compte de l'annuaire, dans la limite de son budget (comme Rendevo). Tout refus fait le même
    travail que les autres (empreinte vérifiée, essai compté pour l'adresse IP ou l'appareil reconnu) : AUT-05."""
    bail = _prendre_bail_annuaire(agent)
    if bail is None:
        # Autre essai en cours, suspension après N refus, ou compte changé : rien n'est envoyé à l'annuaire.
        return _refus_sans_compte(request, mot_de_passe, agent)
    resultat = directory.authentifier(agent.email, mot_de_passe, agent.identifiant_externe)
    inchange = _rendre_bail_annuaire(agent, bail, resultat)
    if resultat.statut == directory.OK and inchange:
        return OK, agent
    check_password(mot_de_passe or "", _HASH_FACTICE)
    _compter_refus(request, agent)
    if resultat.statut in (directory.INDISPONIBLE, directory.MAL_CONFIGURE):
        journal.noter(None, C.CONNEXION, "annuaire_indisponible", f"Annuaire : {resultat.statut}",
                      cible_agent=agent)
        return ANNUAIRE_INDISPONIBLE, None
    journal.noter(None, C.CONNEXION, "connexion_echec", "Échec de connexion (mot de passe de l'annuaire)",
                  cible_agent=agent, details={"ip": request.client_ip})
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
    """Lève la suspension du compte (essais faux tapés, peut-être, par quelqu'un d'autre). Mot de passe de l'annuaire
    (comme Rendevo) : la suspension est levée mais UN seul essai est rendu, pour que l'annuaire ne voie jamais plus de
    N mots de passe faux dans sa fenêtre ; un échange en cours (bail) n'est pas touché. Il en va de même quand la
    période compte déjà N essais sans suspension encore posée (N abaissé par l'administrateur) : un essai est rendu."""
    nombre, _minutes = politique_annuaire()
    annuaire = False
    with transaction.atomic():
        frais = Agent.objects.select_for_update().get(pk=agent.pk)
        frais.echecs_connexion, frais.verrouille_jusqua = 0, None
        maintenant = timeutils.now()
        fin = frais.annuaire_bloque_jusqua
        if fin is not None and fin > maintenant + BAIL_ANNUAIRE:
            frais.annuaire_bloque_jusqua = None
            frais.echecs_annuaire = nombre - 1
            annuaire = True
        elif (fin is None or fin <= maintenant) and frais.echecs_annuaire >= nombre:
            frais.echecs_annuaire = nombre - 1
            annuaire = True
        frais.save(update_fields=["echecs_connexion", "verrouille_jusqua", "echecs_annuaire", "annuaire_bloque_jusqua"])
    resume = ("Compte débloqué (suspension levée ; annuaire : un seul essai rendu)" if annuaire
              else "Compte débloqué (suspension levée, essais faux remis à zéro)")
    journal.noter(par, C.COMPTE, "compte_debloque", resume, cible_agent=agent)
