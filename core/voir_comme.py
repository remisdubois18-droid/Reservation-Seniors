"""« Voir comme » : un administrateur des comptes voit l'outil comme un collègue ou comme un profil préréglé, en
lecture seule, pour régler les droits au mieux (comme la fonction équivalente de GLPI).

Règles (les mêmes que dans l'outil du conservatoire) :

- Seul un agent qui gère les comptes (droit `comptes`) peut lancer un aperçu.
- Cible : un compte actif (autre que soi) ou un profil préréglé. Pour un profil, l'aperçu utilise un agent
  transitoire, JAMAIS enregistré en base, avec les droits du profil, sans exception par secteur ni activité animée.
  Une cible qui gère elle-même les comptes est refusée (elle voit déjà l'administration).
- L'aperçu est gardé dans la session (cible et heure de début). Il se termine par « Revenir à mon compte », à la
  déconnexion, au bout de 30 minutes, ou dès que la cible ou l'agent réel ne remplit plus les conditions.
- Pendant l'aperçu, chaque requête est traitée avec les droits de la cible : `request.user` est la cible (ou
  l'agent transitoire), `request.agent_reel` l'agent connecté, `request.droits` les droits de la cible.
- Lecture seule stricte : toute requête autre que GET, HEAD ou OPTIONS est refusée (sauf la fin de l'aperçu et la
  déconnexion), ainsi que les téléchargements et exports, le mode hors connexion et « Mon compte ». En plus, toute
  écriture en base pendant la requête est refusée (sauf le journal, toujours attribué à l'agent réel).
- Coordonnées des participants : visibles seulement si la cible ET l'agent réel ont le droit de les voir.
- Le début et la fin de chaque aperçu sont notés au journal, au nom de l'agent réel.
"""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, connection
from django.http import HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import redirect, render
from django.template.loader import get_template
from django.urls import Resolver404, resolve

from core import journal, timeutils
from core.models import Agent, ModeleDroits
from core.permissions import Droits

SESSION_VOIR_COMME = "voir_comme"
DUREE_SECONDES = 30 * 60
METHODES_SURES = ("GET", "HEAD", "OPTIONS")

# Adresses de fin d'aperçu et de déconnexion : seules requêtes « POST » acceptées pendant l'aperçu.
URL_FIN = "administration:voir_comme_fin"
URL_DECONNEXION = "accounts:logout"

# Pages refusées pendant l'aperçu, même en lecture : téléchargements et exports, mode hors connexion (données
# gardées sur l'appareil, envois différés), pages « Mon compte » et de connexion (mot de passe, double
# authentification, sessions). Le nom de la page connexion (« login ») renvoie déjà vers l'accueil.
PAGES_REFUSEES = {
    "statistiques:exporter",
    "accueil:hors_connexion",
    "accueil:donnees_hors_connexion",
    "accueil:jeton",
    "accueil:envoyer",
}
ESPACES_REFUSES = {"accounts"}
PAGES_AUTORISEES = {"accounts:login", URL_DECONNEXION}
# Pages refusées seulement avec certains paramètres (export ou anonymisation d'une fiche, même en lecture).
PAGES_AVEC_ACTION = {"administration:rgpd_fiche"}

# Réponses acceptées pendant l'aperçu : des pages, rien qui s'enregistre comme un fichier.
TYPES_AUTORISES = ("text/html", "application/json", "application/javascript", "text/plain",
                   "application/manifest+json")

TITRE_LECTURE_SEULE = "Aperçu en lecture seule"
TEXTE_LECTURE_SEULE = ("Pendant l’aperçu « Voir comme », rien ne peut être modifié, téléchargé ni exporté. "
                       "Pour agir, revenez d’abord à votre compte (bouton en haut de la page).")


class LectureSeule(PermissionDenied):
    """Action refusée parce qu'un aperçu « Voir comme » est en cours."""


class CibleRefusee(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


# --- Droits pendant l'aperçu -----------------------------------------------------------------------------------


class DroitsApercu(Droits):
    """Droits de la cible, avec les coordonnées des participants limitées à ce que voit aussi l'agent réel."""

    def __init__(self, cible, agent_reel):
        super().__init__(cible)
        self.reel = Droits(agent_reel)

    def peut_voir_coordonnees(self, participant):
        return super().peut_voir_coordonnees(participant) and self.reel.peut_voir_coordonnees(participant)

    def peut_saisir_coordonnees_nouvelle_fiche(self):
        return super().peut_saisir_coordonnees_nouvelle_fiche() and self.reel.peut_saisir_coordonnees_nouvelle_fiche()


def _jamais_enregistre(*args, **kwargs):
    raise LectureSeule("Agent transitoire de l’aperçu : jamais enregistré.")


def agent_transitoire(modele):
    """Agent fictif portant les droits du profil (sans exception par secteur ni activité animée). Jamais en base :
    il n'a pas d'identifiant et toute tentative d'enregistrement est refusée."""
    agent = Agent(nom_complet="Compte type", email="compte-type@apercu.invalid", is_active=True)
    agent.appliquer_modele(modele)
    agent.transitoire = True
    agent.save = _jamais_enregistre
    agent.delete = _jamais_enregistre
    return agent


# --- Cibles ----------------------------------------------------------------------------------------------------


def peut_lancer(agent):
    """Seul un agent actif qui gère les comptes peut voir l'outil comme un autre."""
    return Droits(agent).peut_gerer_comptes()


def verifier_compte(agent_reel, cible):
    """Lève CibleRefusee si le compte ne peut pas être une cible."""
    if cible is None or not cible.is_active:
        raise CibleRefusee("Ce compte n’existe plus ou est désactivé : l’aperçu n’est pas possible.")
    if cible.pk == agent_reel.pk:
        raise CibleRefusee("Vous ne pouvez pas voir l’outil comme vous-même.")
    if cible.comptes:
        raise CibleRefusee(f"{cible.nom_complet} gère les comptes et voit déjà toute l’administration : "
                           "l’aperçu ne vous apprendrait rien. Il n’est proposé que pour les comptes qui ne gèrent "
                           "pas les comptes.")


def verifier_profil(modele):
    if modele is None:
        raise CibleRefusee("Ce profil n’existe plus : l’aperçu n’est pas possible.")
    if modele.comptes:
        raise CibleRefusee(f"Le profil « {modele.nom} » gère les comptes et voit déjà toute l’administration : "
                           "l’aperçu ne vous apprendrait rien. Il n’est proposé que pour les profils qui ne gèrent "
                           "pas les comptes.")


def _charger_cible(agent_reel, etat):
    """(cible, nom, libellé du profil) d'après l'état gardé en session ; lève CibleRefusee si elle n'est plus
    valable."""
    if not isinstance(etat, dict):
        raise CibleRefusee("Aperçu illisible.")
    if etat.get("type") == "compte":
        cible = Agent.objects.select_related("profil").filter(uuid=etat.get("cible")).first()
        verifier_compte(agent_reel, cible)
        return cible, cible.nom_complet, cible.libelle_profil
    if etat.get("type") == "profil":
        modele = ModeleDroits.objects.filter(code=etat.get("cible")).first()
        verifier_profil(modele)
        return agent_transitoire(modele), "un compte type", modele.nom
    raise CibleRefusee("Aperçu illisible.")


def libelle(nom, profil):
    return f"{nom} ({profil})"


# --- Début et fin ----------------------------------------------------------------------------------------------


def demarrer(request, *, compte=None, profil=None, retour=""):
    """Lance l'aperçu pour un compte (Agent) ou un profil (ModeleDroits) ; lève CibleRefusee si refusé. `retour` :
    page de l'administration où revenir à la fin de l'aperçu."""
    agent_reel = request.user
    if not peut_lancer(agent_reel):
        raise PermissionDenied
    if compte is not None or profil is None:
        verifier_compte(agent_reel, compte)
        etat = {"type": "compte", "cible": str(compte.uuid)}
        nom, nom_profil = compte.nom_complet, compte.libelle_profil
    else:
        verifier_profil(profil)
        etat = {"type": "profil", "cible": profil.code}
        nom, nom_profil = "un compte type", profil.nom
    etat["debut"] = int(timeutils.now().timestamp())
    etat["libelle"] = libelle(nom, nom_profil)
    etat["retour"] = retour
    request.session[SESSION_VOIR_COMME] = etat
    journal.noter(request, journal.C.COMPTE, "voir_comme_debut",
                  f"Début de l’aperçu « Voir comme » : {etat['libelle']}",
                  cible_agent=compte, details={"cible": etat["type"], "profil": profil.code if profil else ""})


RAISONS_FIN = {
    "manuelle": "retour à son compte",
    "deconnexion": "déconnexion",
    "duree": "30 minutes écoulées",
    "cible": "la cible n’est plus valable",
    "droit": "l’agent ne gère plus les comptes",
}


def terminer(request, raison):
    """Met fin à l'aperçu en cours (s'il y en a un) et le note au journal au nom de l'agent réel (`request.user`
    est toujours l'agent réel quand cette fonction est appelée)."""
    etat = request.session.pop(SESSION_VOIR_COMME, None)
    if etat is None:
        return None
    cible = None
    if isinstance(etat, dict) and etat.get("type") == "compte":
        cible = Agent.objects.filter(uuid=etat.get("cible")).first()
    libelle_cible = etat.get("libelle", "") if isinstance(etat, dict) else ""
    journal.noter(request, journal.C.COMPTE, "voir_comme_fin",
                  f"Fin de l’aperçu « Voir comme » : {libelle_cible} ({RAISONS_FIN.get(raison, raison)})",
                  cible_agent=cible, details={"raison": raison})
    return etat


# --- Lecture seule ---------------------------------------------------------------------------------------------

ECRITURES = ("INSERT", "UPDATE", "DELETE", "TRUNCATE", "MERGE", "COPY", "CREATE", "ALTER", "DROP", "GRANT",
             "REVOKE", "LOCK", "VACUUM", "REINDEX", "CLUSTER", "COMMENT", "SECURITY", "REFRESH")
TABLE_JOURNAL = 'INSERT INTO "core_evenement"'


def refuser_ecritures(execute, sql, params, many, context):
    """Garde-fou de la base pendant l'aperçu : toute écriture est refusée, sauf l'écriture du journal (toujours au
    nom de l'agent réel, voir core/journal.py)."""
    debut = sql.lstrip().lstrip("(").lstrip()
    mot = debut.split(None, 1)[0].upper() if debut else ""
    if mot == "WITH" or mot in ECRITURES:
        if not debut.startswith(TABLE_JOURNAL):
            raise LectureSeule("Écriture refusée pendant l’aperçu.")
    return execute(sql, params, many, context)


def page_lecture_seule(request, texte=TEXTE_LECTURE_SEULE):
    if request.headers.get("Accept", "").startswith("application/json"):
        return JsonResponse({"erreur": "apercu_lecture_seule", "message": texte}, status=403)
    contexte = {"titre": TITRE_LECTURE_SEULE, "texte": texte, "icone": "eye"}
    try:
        return render(request, "core/erreur.html", contexte, status=403)
    except DatabaseError:
        # Écriture refusée au milieu d'une transaction que la vue n'a pas refermée : la base ne répond plus pour
        # cette requête. Page simple, sans menu, avec le bandeau et son bouton « Revenir à mon compte ».
        contexte.update({"voir_comme": getattr(request, "voir_comme", None), "csrf_token": get_token(request)})
        return HttpResponse(get_template("core/erreur.html").render(contexte), status=403)


def page_refusee(request):
    """Vrai si la page demandée est refusée pendant l'aperçu, même en lecture."""
    try:
        correspondance = resolve(request.path_info)
    except Resolver404:
        return False
    nom = correspondance.view_name
    if nom in PAGES_AUTORISEES:
        return False
    if nom in PAGES_REFUSEES or correspondance.namespace in ESPACES_REFUSES:
        return True
    return nom in PAGES_AVEC_ACTION and "action" in request.GET


def reponse_refusee(reponse):
    """Vrai si la réponse produirait un fichier (téléchargement, export) : refusée pendant l'aperçu."""
    if reponse.has_header("Content-Disposition"):
        return True
    type_contenu = reponse.get("Content-Type", "text/html").split(";")[0].strip().lower()
    return type_contenu not in TYPES_AUTORISES


# --- Intergiciel -----------------------------------------------------------------------------------------------


class VoirCommeMiddleware:
    """Applique l'aperçu « Voir comme » en cours. Placé après la vérification de connexion : l'agent réel est déjà
    connecté (double authentification comprise). Ne change rien quand aucun aperçu n'est en cours."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        session = getattr(request, "session", None)
        if session is None or SESSION_VOIR_COMME not in session:
            return self.get_response(request)
        agent_reel = request.user
        if not (agent_reel.is_authenticated and agent_reel.is_active):
            session.pop(SESSION_VOIR_COMME, None)
            return self.get_response(request)
        request.agent_reel = agent_reel
        nom = _nom_de_page(request)

        if nom == URL_FIN:
            return self.get_response(request)  # la vue de fin agit en tant qu'agent réel
        if nom == URL_DECONNEXION and request.method == "POST":
            terminer(request, "deconnexion")
            return self.get_response(request)

        etat = session[SESSION_VOIR_COMME]
        raison, cible = None, None
        if not peut_lancer(agent_reel):
            raison = "droit"
        elif not isinstance(etat, dict) or \
                int(timeutils.now().timestamp()) - int(etat.get("debut", 0)) > DUREE_SECONDES:
            raison = "duree"
        else:
            try:
                cible, nom_cible, nom_profil = _charger_cible(agent_reel, etat)
            except CibleRefusee:
                raison = "cible"
        if raison is not None:
            terminer(request, raison)
            texte = {"duree": "L’aperçu « Voir comme » est terminé (30 minutes écoulées) : vous êtes revenu(e) à "
                              "votre compte.",
                     "droit": "L’aperçu « Voir comme » est terminé : vous ne gérez plus les comptes."}.get(
                raison, "L’aperçu « Voir comme » est terminé : ce compte ou ce profil ne peut plus être vu.")
            if request.method not in METHODES_SURES:
                # Formulaire envoyé depuis une page de l'aperçu : il n'est jamais traité au nom de l'agent réel.
                return page_lecture_seule(request, texte)
            messages.info(request, texte)
            if request.headers.get("Accept", "").startswith("application/json"):
                return page_lecture_seule(request, texte)
            return redirect("accueil:jour")

        request.user = cible
        request.droits = DroitsApercu(cible, agent_reel)
        request.voir_comme = {
            "nom": nom_cible, "profil": nom_profil, "libelle": libelle(nom_cible, nom_profil),
            "type": etat["type"], "agent_reel": agent_reel,
        }
        if request.method not in METHODES_SURES or page_refusee(request):
            return page_lecture_seule(request)

        jeton = journal.VOIR_COMME.set({"agent_reel": agent_reel, "libelle": request.voir_comme["libelle"]})
        try:
            with connection.execute_wrapper(refuser_ecritures):
                reponse = self.get_response(request)
        finally:
            journal.VOIR_COMME.reset(jeton)
        if reponse_refusee(reponse):
            return page_lecture_seule(request)
        return reponse


def _nom_de_page(request):
    try:
        return resolve(request.path_info).view_name
    except Resolver404:
        return ""
