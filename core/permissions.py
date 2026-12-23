"""Règles de droits des agents (section 9 des exigences) : la SEULE source de vérité sur « qui voit quoi ».

Toutes les vues passent par l'objet `Droits` (posé sur chaque requête : `request.droits`) ou par le décorateur
`core.decorators.exige`. Le menu est construit à partir des mêmes fonctions : on n'affiche jamais une fonction à
laquelle l'agent n'a pas accès, et une adresse directe vers un écran interdit renvoie un refus propre (403).

Secteurs : un site (modèle Ensemble : Maison des Aînés, Université du Temps de Vivre…) ou une activité.
Niveau d'un agent sur une activité : droit réglé sur l'activité, sinon sur son site, sinon niveau général.

- lecture : voir les séances et leurs inscrits ; modification : inscrire, retirer, créer et modifier les séances.
- Pointage : réglage « faire le pointage » ET au moins la lecture sur l'activité.
- Animateur d'une activité (tout compte) : voit et pointe ses séances, et voit en lecture seule la fiche des
  personnes inscrites à ses activités (année en cours et suivantes), même sans accès aux fiches.
- Un intervenant extérieur n'a pas de compte : il pointe avec un lien personnel (core/services/lien_pointage.py).
- Coordonnées des participants : aucune / celles de ses secteurs (personne inscrite, ou l'ayant été, à une séance
  d'une activité que l'agent peut lire) / toutes.
- Double authentification : obligatoire, sauf pour un compte dont le profil la rend facultative ET dont les droits
  réels restent limités au pointage (`double_authentification_exigee`).
"""

import functools

from django.db.models import Q

from core import timeutils
from core.models import (
    CHAMPS_DROITS,
    ORDRE_NIVEAU,
    AccesCoordonnees,
    Activite,
    Agent,
    DroitSecteur,
    Inscription,
    Niveau,
)


def est_actif(user):
    return bool(user is not None and user.is_authenticated and user.is_active)


class Droits:
    """Droits d'un agent, calculés une fois par requête."""

    def __init__(self, user):
        self.user = user
        self.actif = est_actif(user)

    # --- Secteurs ----------------------------------------------------------------------------

    @functools.cached_property
    def _exceptions(self):
        par_activite, par_ensemble = {}, {}
        if self.actif and self.user.pk is not None:  # agent transitoire (core/voir_comme.py) : aucune exception
            for droit in DroitSecteur.objects.filter(agent=self.user):
                if droit.activite_id:
                    par_activite[droit.activite_id] = droit.niveau
                else:
                    par_ensemble[droit.ensemble_id] = droit.niveau
        return par_activite, par_ensemble

    @functools.cached_property
    def _animees(self):
        """Activités dont la personne est animatrice (tout compte peut l'être)."""
        if not self.actif or self.user.pk is None:  # agent transitoire : n'anime aucune activité
            return set()
        return set(self.user.activites_animees.values_list("id", flat=True))

    def niveau_activite(self, activite):
        if not self.actif:
            return Niveau.AUCUN
        par_activite, par_ensemble = self._exceptions
        if activite.id in par_activite:
            niveau = par_activite[activite.id]
        elif activite.ensemble_id in par_ensemble:
            niveau = par_ensemble[activite.ensemble_id]
        else:
            niveau = self.user.niveau_general
        if niveau == Niveau.AUCUN and activite.id in self._animees:
            return Niveau.LECTURE  # l'animateur voit toujours les séances de son activité
        return niveau

    @functools.cached_property
    def _niveaux(self):
        return {a.id: self.niveau_activite(a) for a in Activite.objects.only("id", "ensemble_id")}

    @property
    def activites_lisibles(self):
        return {aid for aid, niveau in self._niveaux.items() if ORDRE_NIVEAU[niveau] >= 1}

    @property
    def activites_modifiables(self):
        return {aid for aid, niveau in self._niveaux.items() if niveau == Niveau.MODIFICATION}

    def peut_lire_activite(self, activite):
        return ORDRE_NIVEAU[self.niveau_activite(activite)] >= 1

    def peut_modifier_activite(self, activite):
        return self.niveau_activite(activite) == Niveau.MODIFICATION

    # --- Référentiels (activités, sites, lieux, formules) ----------------------------------------
    # Le droit « activités et listes » vaut partout, sauf pour un compte qui a des réglages par site ou par activité :
    # il ne règle alors que ce qu'il peut modifier (ses sites, ses activités). L'administrateur règle tout.

    def _regle_partout(self):
        par_activite, par_ensemble = self._exceptions
        return (not par_activite and not par_ensemble) or est_administrateur(self.user)

    def peut_regler_activite(self, activite):
        return self.peut_gerer_referentiels() and (self._regle_partout() or self.peut_modifier_activite(activite))

    def peut_regler_site(self, site):
        """Le site lui-même (nom, adresse), et ce qui y est créé."""
        niveau = self._exceptions[1].get(site.pk, self.user.niveau_general) if self.actif else Niveau.AUCUN
        return self.peut_gerer_referentiels() and (self._regle_partout() or niveau == Niveau.MODIFICATION)

    def peut_regler_lieu(self, lieu):
        """Un lieu partagé se règle seulement par qui peut régler tous ses sites (sites désactivés à part)."""
        sites = list(lieu.sites.all())
        sites = [site for site in sites if site.actif] or sites
        return all(self.peut_regler_site(site) for site in sites) if sites else self.peut_regler_listes()

    def peut_regler_intervenant(self, intervenant):
        """Nom et statut d'un intervenant : il faut pouvoir régler toutes les activités où il apparaît."""
        if self.peut_regler_listes():
            return True
        activites = Activite.objects.filter(Q(intervenants_pointage=intervenant) | Q(intervenant_defaut=intervenant)
                                            | Q(seances__intervenant=intervenant)).distinct()
        return self.peut_gerer_referentiels() and all(self.peut_regler_activite(a) for a in activites)

    def peut_regler_listes(self):
        """Ce qui sert à tous les sites : formules, création d'un site, lieux sans site."""
        return self.peut_gerer_referentiels() and (
            self._regle_partout() or self.user.niveau_general == Niveau.MODIFICATION)

    # --- Séances, inscriptions, pointage ----------------------------------------------------

    def filtrer_seances(self, queryset):
        if not self.actif:
            return queryset.none()
        return queryset.filter(activite_id__in=self.activites_lisibles)

    def peut_voir_seance(self, seance):
        if not self.actif:
            return False
        return self.peut_lire_activite(seance.activite)

    def peut_gerer_seance(self, seance):
        """Inscrire, retirer, gérer la liste d'attente, modifier ou annuler la séance."""
        return self.actif and self.peut_modifier_activite(seance.activite)

    def peut_pointer(self, seance):
        """Droit « pointage », ou animateur de l'activité (il pointe toujours ses séances)."""
        return self.actif and (self.user.peut_pointer or self.anime_l_activite(seance.activite)) \
            and self.peut_voir_seance(seance)

    @property
    def activites_pointables(self):
        """Identifiants des activités dont l'agent peut pointer les séances (règle de peut_pointer), pour trier en
        base avant de vérifier chaque séance."""
        if not self.actif:
            return set()
        lisibles = self.activites_lisibles
        return lisibles if self.user.peut_pointer else lisibles & self._animees

    def anime_l_activite(self, activite):
        return self.actif and activite.id in self._animees

    def peut_ajouter_sur_place(self, seance):
        """RG-14 : ajouter une personne au pointage. Profils qui voient les fiches, ou animateur désigné pour
        l'activité (sur ses activités seulement). Jamais l'intervenant extérieur (il n'a pas de compte)."""
        return self.peut_pointer(seance) and (self.peut_voir_participants() or self.anime_l_activite(seance.activite))

    def peut_creer_seances(self):
        return self.actif and bool(self.activites_modifiables)

    def peut_voir_activites(self):
        """Écran « Activités » (calendrier de la semaine)."""
        return self.actif and bool(self.activites_lisibles)

    # --- Participants -------------------------------------------------------------------------

    def peut_voir_participants(self):
        return self.actif and self.user.participants != Niveau.AUCUN

    @functools.cached_property
    def participants_animes(self):
        """Personnes inscrites (ou en attente, ou à confirmer) aux séances de l'année en cours et suivantes des
        activités qu'il anime : l'animateur voit leur fiche en lecture seule, même sans accès aux fiches."""
        if not self._animees:
            return set()
        return set(
            Inscription.objects.filter(
                seance__activite_id__in=self._animees, seance__date__gte=timeutils.debut_annee(timeutils.today().year),
                participant__anonymise_le__isnull=True,
            ).exclude(statut=Inscription.Statut.RETIRE).values_list("participant_id", flat=True)
        )

    def voit_seulement_ses_inscrits(self):
        """Pas d'accès aux fiches, mais animateur : seulement les fiches de ses inscrits, en lecture."""
        return not self.peut_voir_participants() and bool(self.participants_animes)

    def activites_de_la_fiche(self):
        """Activités dont la fiche montre l'historique, les séances à venir, les compteurs et les motifs : None pour
        toutes (accès aux fiches) ; pour l'animateur qui voit seulement ses inscrits, les activités qu'il anime
        (RGP-10 : il ne voit pas ce que la personne fait ailleurs)."""
        if self.voit_seulement_ses_inscrits():
            return frozenset(self._animees)
        return None

    def peut_voir_fiche(self, participant):
        return self.peut_voir_participants() or (self.actif and participant.id in self.participants_animes)

    def peut_modifier_participants(self):
        return self.actif and self.user.participants == Niveau.MODIFICATION

    def peut_voir_coordonnees(self, participant):
        if not self.actif:
            return False
        acces = self.user.acces_coordonnees
        if acces == AccesCoordonnees.TOUTES:
            return True
        if acces == AccesCoordonnees.SECTEURS:
            return Inscription.objects.filter(
                participant=participant, seance__activite_id__in=self.activites_lisibles
            ).exists()
        return False

    def voit_toutes_les_coordonnees(self):
        """Accès « Toutes » aux coordonnées : seul cas où une recherche peut porter sur une adresse e-mail sans
        révéler à qui elle appartient (audit, constat DRO-11)."""
        return self.actif and self.user.acces_coordonnees == AccesCoordonnees.TOUTES

    def peut_saisir_coordonnees_nouvelle_fiche(self):
        """Une fiche sans inscription n'appartient à aucun secteur : seuls les comptes « toutes » en verront les
        coordonnées après sa création ; les autres ne les saisissent pas (ils ne pourraient plus les corriger)."""
        return self.actif and self.user.acces_coordonnees == AccesCoordonnees.TOUTES

    def peut_voir_absences(self):
        """RG-23 : liste des absences répétées visible de tous les agents qui voient des séances ou des fiches
        (l'intervenant extérieur n'a pas de compte). Pas d'un profil qui ne travaille que dans l'administration
        (DPO)."""
        return self.actif and self._voit_des_seances_ou_des_fiches()

    def _voit_des_seances_ou_des_fiches(self):
        """Niveau général au moins en lecture, ou des séances lisibles (exception par secteur, activité animée), ou
        les fiches des participants."""
        return (self.user.niveau_general != Niveau.AUCUN or bool(self.activites_lisibles)
                or self.peut_voir_participants())

    def seulement_administration(self):
        """Profil sans séance ni fiche, mais avec une partie de l'administration (DPO, version 1.4.2) : il arrive
        directement sur l'administration, et le menu ne propose qu'elle."""
        return self.actif and not self._voit_des_seances_ou_des_fiches() and self.peut_administrer()

    def peut_confirmer_inscription(self, inscription):
        return self.peut_gerer_seance(inscription.seance)

    def peut_voir_a_contacter(self):
        return self.peut_voir_participants()

    def peut_marquer_prevenu(self):
        return self.peut_modifier_participants()

    # --- Statistiques et administration -----------------------------------------------------

    def _reglage(self, nom):
        return self.actif and bool(getattr(self.user, nom))

    def peut_voir_statistiques(self):
        return self._reglage("statistiques") and bool(self.activites_lisibles)

    def peut_gerer_referentiels(self):
        return self._reglage("referentiels")

    def peut_gerer_parametres(self):
        return self._reglage("parametres")

    def peut_voir_journal(self):
        return self._reglage("journal")

    def peut_gerer_comptes(self):
        return self._reglage("comptes")

    def peut_gerer_donnees_personnelles(self):
        return self._reglage("donnees_personnelles")

    def peut_preparer_renouvellement(self):
        return self.peut_modifier_participants()

    def peut_administrer(self):
        return (
            self.peut_gerer_comptes()
            or self.peut_gerer_referentiels()
            or self.peut_gerer_parametres()
            or self.peut_voir_journal()
            or self.peut_gerer_donnees_personnelles()
            or self.peut_preparer_renouvellement()
            or self.peut_voir_a_contacter()
        )

    # --- Menu ---------------------------------------------------------------------------------

    def menu(self):
        """Entrées du menu principal, selon les droits : (code, libellé, pictogramme, nom d'adresse)."""
        if not self.actif:
            return []
        if self.seulement_administration():
            return [("administration", "Administration", "shield", "administration:accueil")]
        entrees = [("accueil", "Accueil", "home", "accueil:jour")]
        if self.peut_voir_activites():
            entrees.append(("activites", "Activités", "calendar", "activites:semaine"))
        if self.peut_voir_participants() or self.peut_voir_absences():
            entrees.append(("participants", "Participants", "users", "participants:liste"))
        if self.peut_voir_statistiques():
            entrees.append(("statistiques", "Statistiques", "chart", "statistiques:accueil"))
        if self.peut_administrer():
            entrees.append(("administration", "Administration", "shield", "administration:accueil"))
        return entrees


# --- Lecture des droits par un administrateur -------------------------------------------------------------
# Traduit des réglages (profil préréglé ou compte) en ce que la personne peut réellement faire, avec les mêmes
# règles que la classe Droits.
# Les tests vérifient que ce résumé et la classe Droits disent la même chose pour chaque profil.

OUI, PARTIEL, NON = "oui", "partiel", "non"


def resume_reglages(r, exceptions=0):
    """Liste de dict (cle, question, court, reponse, etat) pour l'objet `r` (Agent ou ModeleDroits).

    `exceptions` : nombre de réglages par secteur (site ou activité) propres au compte. Pour un compte réel,
    l'accès effectif aux activités est calculé par la classe Droits (exceptions comprises).
    """
    niveaux = {Niveau.MODIFICATION: ("Voir et modifier", OUI), Niveau.LECTURE: ("Voir seulement", PARTIEL),
               Niveau.AUCUN: ("Non", NON)}
    coordonnees = {AccesCoordonnees.TOUTES: ("Toutes", OUI),
                   AccesCoordonnees.SECTEURS: ("De ses sites ou activités", PARTIEL),
                   AccesCoordonnees.AUCUNE: ("Non", NON)}

    def oui_non(valeur):
        return ("Oui", OUI) if valeur else ("Non", NON)

    seances = niveaux[r.niveau_general]
    if exceptions:
        seances = (f"{seances[0]}, sauf {exceptions} exception{'s' if exceptions > 1 else ''}", PARTIEL)
    if getattr(r, "is_authenticated", False) and r.pk:  # compte réel : droits effectifs
        effectifs = Droits(r)
        lit_des_seances = bool(effectifs.activites_lisibles)
        modifie_des_seances = bool(effectifs.activites_modifiables)
    else:  # profil préréglé : pas d'exception par secteur
        lit_des_seances = r.niveau_general != Niveau.AUCUN
        modifie_des_seances = r.niveau_general == Niveau.MODIFICATION
    fiches = r.participants
    pointage = ("Oui", OUI) if r.peut_pointer and lit_des_seances else ("Non", NON)
    lignes = [
        ("seances", "Séances et inscrits (inscrire, créer, modifier, annuler)", "Séances", seances),
        ("pointage", "Faire le pointage", "Pointage", pointage),
        ("ajout_sur_place", "Ajouter une personne au pointage", "Ajout sur place",
         ("Non", NON) if pointage[1] == NON else ("Oui", OUI) if fiches != Niveau.AUCUN
         else ("Sur les activités où il est animateur", PARTIEL)),
        ("confirmer", "Confirmer ou non les inscriptions « à confirmer »", "Inscriptions à confirmer",
         oui_non(modifie_des_seances)),
        ("participants", "Fiches des participants", "Fiches", niveaux[fiches]),
        ("coordonnees", "Téléphone et e-mail des participants", "Coordonnées",
         ("Non", NON) if fiches == Niveau.AUCUN else coordonnees[r.acces_coordonnees]),
        ("a_contacter", "Personnes à contacter (sans e-mail)", "À contacter",
         {Niveau.MODIFICATION: ("Voir et noter « prévenu(e) »", OUI), Niveau.LECTURE: ("Voir seulement", PARTIEL),
          Niveau.AUCUN: ("Non", NON)}[fiches]),
        ("renouvellement", "Préparer le renouvellement de fin d’année", "Renouvellement",
         oui_non(fiches == Niveau.MODIFICATION)),
        ("absences", "Absences répétées", "Absences répétées",
         oui_non(r.niveau_general != Niveau.AUCUN or lit_des_seances or fiches != Niveau.AUCUN)),
        ("statistiques", "Statistiques et export Excel", "Statistiques",
         oui_non(r.statistiques and lit_des_seances)),
        ("referentiels", "Activités, formules, sites, lieux et intervenants", "Activités et listes",
         oui_non(r.referentiels)),
        ("parametres", "Paramètres et textes des e-mails", "Paramètres", oui_non(r.parametres)),
        ("journal", "Journal : qui a modifié quoi", "Journal", oui_non(r.journal)),
        ("comptes", "Comptes et droits des collègues, liens de pointage des intervenants extérieurs",
         "Comptes et droits", oui_non(r.comptes)),
        ("donnees_personnelles",
         "Données personnelles : export, anonymisation, conservation et consultations des fiches",
         "Données personnelles", oui_non(r.donnees_personnelles)),
    ]
    return [{"cle": cle, "question": question, "court": court, "reponse": reponse, "etat": etat}
            for cle, question, court, (reponse, etat) in lignes]


def reglages_differents(agent):
    """Vrai si les droits du compte ne sont plus ceux de son profil (ajustés à la main ou exceptions par secteur)."""
    if agent.profil is None:
        return True
    if any(getattr(agent, champ) != getattr(agent.profil, champ) for champ in CHAMPS_DROITS):
        return True
    return DroitSecteur.objects.filter(agent=agent).exists()


# --- Double authentification ---------------------------------------------------------------------------------

DROITS_D_ADMINISTRATION = ("statistiques", "referentiels", "parametres", "journal", "comptes", "donnees_personnelles")


def acces_pointage_seul(r):
    """Vrai si les réglages `r` (compte, profil ou dict de droits) se limitent au pointage : ni fiches, ni
    coordonnées, ni modification des séances, ni statistiques, ni administration. La personne ne voit que le nom
    et le prénom des inscrits des séances qu'elle peut lire (et peut ajouter sur place les personnes éligibles des
    activités qu'elle anime)."""
    def valeur(champ):
        return r[champ] if isinstance(r, dict) else getattr(r, champ)

    return (
        valeur("participants") == Niveau.AUCUN
        and valeur("acces_coordonnees") == AccesCoordonnees.AUCUNE
        and valeur("niveau_general") != Niveau.MODIFICATION
        and not any(valeur(champ) for champ in DROITS_D_ADMINISTRATION)
    )


def double_authentification_exigee(agent):
    """La double authentification est demandée à la connexion, sauf si le profil du compte la rend facultative et
    que les droits du compte (ajustés ou non, exceptions par secteur comprises) restent limités au pointage."""
    profil = agent.profil
    if profil is None or profil.double_authentification:
        return True
    if not acces_pointage_seul(agent):
        return True
    return DroitSecteur.objects.filter(agent=agent, niveau=Niveau.MODIFICATION).exists()


def comptes_sans_code():
    """Comptes actifs à qui le code de double authentification n'est pas demandé."""
    dispensables = Agent.objects.filter(is_active=True, profil__double_authentification=False)
    return [agent for agent in dispensables.select_related("profil") if not double_authentification_exigee(agent)]


# --- Qui règle qui : administrateur, gestion des comptes, profil DPO (version 1.4.2) ------------------------------
# Choix du propriétaire (18/12/2026), comme dans l'outil du conservatoire : seul l'administrateur crée les comptes
# DPO et touche aux comptes administrateurs. Choix du propriétaire (23/12/2026, version 1.27.1) : le profil « Agent »
# gère les comptes de ses collègues, y compris ceux des autres agents, sans passer par la DSI. Une personne qui gère
# les comptes sans être administrateur voit tous les comptes, mais ne règle que ceux qui n'ont aucun droit de plus que
# les siens (activités animées comprises), jamais le sien, ni un compte administrateur, ni un compte réservé à
# l'administrateur (reserve_a_l_administrateur) ; elle ne donne jamais plus de droits qu'elle n'en a, ni un réglage
# réservé à l'administrateur. Les profils préréglés ne sont créés, modifiés ou supprimés que par l'administrateur ou
# un responsable (peut_regler_profils).

# Administrateur : tous les droits au plus haut (profil « Administrateur » de départ).
DROITS_ADMINISTRATEUR = {
    "niveau_general": Niveau.MODIFICATION,
    "acces_coordonnees": AccesCoordonnees.TOUTES,
    "participants": Niveau.MODIFICATION,
    **dict.fromkeys(("peut_pointer", *DROITS_D_ADMINISTRATION), True),
}
ORDRE_COORDONNEES = {AccesCoordonnees.AUCUNE: 0, AccesCoordonnees.SECTEURS: 1, AccesCoordonnees.TOUTES: 2}
# Droits que seul l'administrateur donne (audit du 21 décembre 2026, DRO-02 et DRO-03) : les données personnelles
# (profil DPO) et les paramètres et textes des e-mails. S'y ajoute la gestion des comptes AVEC le journal (profil
# « Responsable », choisi nommément par l'administrateur). Une personne qui gère les comptes sans être administrateur
# ne règle donc jamais un compte qui a l'un de ces réglages.
DROITS_RESERVES_A_L_ADMINISTRATEUR = ("donnees_personnelles", "parametres")


def _valeur(r, champ):
    return r[champ] if isinstance(r, dict) else getattr(r, champ)


def est_administrateur(r):
    """Vrai si les réglages `r` (compte, profil ou dict de droits) donnent tous les droits au plus haut."""
    return all(_valeur(r, champ) == valeur for champ, valeur in DROITS_ADMINISTRATEUR.items())


def est_responsable(r):
    """Vrai si les réglages `r` donnent à la fois la gestion des comptes et le journal (profil « Responsable »)."""
    return bool(_valeur(r, "comptes")) and bool(_valeur(r, "journal"))


def reserve_a_l_administrateur(r):
    """Vrai si seul l'administrateur donne les réglages `r`, et règle un compte qui les a."""
    return est_responsable(r) or any(_valeur(r, champ) for champ in DROITS_RESERVES_A_L_ADMINISTRATEUR)


def _rang(champ, valeur):
    if champ in ("niveau_general", "participants"):
        return ORDRE_NIVEAU.get(valeur, 0)
    if champ == "acces_coordonnees":
        return ORDRE_COORDONNEES.get(valeur, 0)
    return 1 if valeur else 0


def _compte_enregistre(r):
    return isinstance(r, Agent) and r.pk is not None and not getattr(r, "transitoire", False)


def activites_animees(r):
    """Activités dont le compte enregistré `r` est animateur (vide pour un profil, un dict ou un agent transitoire)."""
    if not _compte_enregistre(r):
        return set()
    return set(r.activites_animees.values_list("id", flat=True))


def anime_des_activites(r):
    """Vrai si `r` est un compte enregistré animateur d'au moins une activité. L'animation est un accès implicite :
    lecture des séances de l'activité, pointage, et lecture des fiches de ses inscrits (classe Droits)."""
    return bool(activites_animees(r))


def animation_hors_de_portee(r, reference):
    """Vrai si `r` anime une activité que `reference` ne peut pas lire (audit du 21 décembre 2026, DRO-01)."""
    animees = activites_animees(r)
    if not animees:
        return False
    if not _compte_enregistre(reference):
        return _valeur(reference, "niveau_general") == Niveau.AUCUN
    return not animees <= Droits(reference).activites_lisibles


def _niveaux_secteurs(r, secteurs=None):
    """Niveaux sur les secteurs : le niveau général, plus les exceptions d'un compte enregistré (ou `secteurs`, les
    exceptions demandées dans un formulaire : {(genre, id): niveau ou None})."""
    niveaux = [_valeur(r, "niveau_general")]
    if secteurs is not None:
        niveaux += [niveau for niveau in secteurs.values() if niveau]
    elif _compte_enregistre(r):
        niveaux += list(DroitSecteur.objects.filter(agent=r).values_list("niveau", flat=True))
    return [ORDRE_NIVEAU.get(niveau, 0) for niveau in niveaux]


def _a_des_exceptions(r, secteurs=None):
    """Vrai si `r` a des réglages par site ou par activité (`secteurs` : ceux demandés dans un formulaire)."""
    if secteurs is not None:
        return any(secteurs.values())
    return _compte_enregistre(r) and DroitSecteur.objects.filter(agent=r).exists()


def referentiels_plus_larges(r, reference, secteurs=None):
    """Vrai si `r` réglerait les activités, sites et listes de tout le service alors que `reference` est limitée à ses
    sites ou à ses activités (Droits._regle_partout : sans réglage par site, le droit vaut partout)."""
    return (bool(_valeur(r, "referentiels")) and not _a_des_exceptions(r, secteurs)
            and _a_des_exceptions(reference) and not est_administrateur(reference))


def droits_en_plus(r, reference, secteurs=None):
    """Champs de droits où les réglages `r` (compte, profil ou dict) vont plus loin que `reference` (compte). Les
    exceptions par secteur comptent : un niveau quelque part au-dessus du plus bas niveau de `reference` suffit.

    L'animation d'une activité compte aussi (DRO-01) : un animateur lit les séances de ses activités, les pointe et
    voit en lecture la fiche de leurs inscrits. Sinon, une personne limitée à un site réglerait (ou verrait comme) le
    compte d'un animateur d'un autre site, et obtiendrait par lui les noms, les fiches et le pointage de ce site. Une
    activité animée que `reference` peut lire ne compte pas : un responsable de site règle les animateurs de son
    site."""
    en_plus = [champ for champ in CHAMPS_DROITS if champ != "niveau_general"
               and _rang(champ, _valeur(r, champ)) > _rang(champ, _valeur(reference, champ))]
    if max(_niveaux_secteurs(r, secteurs)) > min(_niveaux_secteurs(reference)) \
            or animation_hors_de_portee(r, reference):
        en_plus.insert(0, "niveau_general")
    if referentiels_plus_larges(r, reference, secteurs) and "referentiels" not in en_plus:
        en_plus.append("referentiels")
    if anime_des_activites(r):
        if not _valeur(reference, "peut_pointer") and "peut_pointer" not in en_plus:
            en_plus.append("peut_pointer")
        if _valeur(reference, "participants") == Niveau.AUCUN and "participants" not in en_plus:
            en_plus.append("participants")
    return en_plus


def _gere_les_comptes(acteur):
    return est_actif(acteur) and bool(acteur.comptes)


def peut_donner_droits(acteur, r, secteurs=None):
    """Donner ces réglages (profil, ou droits ajustés d'un compte) : l'administrateur, tous ; une autre personne qui
    gère les comptes, seulement des droits qu'elle a elle-même, jamais un réglage réservé à l'administrateur (DPO,
    paramètres, responsable)."""
    if not _gere_les_comptes(acteur):
        return False
    if est_administrateur(acteur):
        return True
    if reserve_a_l_administrateur(r):
        return False
    return not droits_en_plus(r, acteur, secteurs)


def peut_gerer_compte(acteur, compte):
    """Régler ce compte (droits, identité, accès, double authentification, désactivation). L'administrateur : tous
    (avec les garde-fous des services : soi-même, dernier gestionnaire). Une autre personne qui gère les comptes :
    jamais le sien, ni un compte administrateur ou DPO, ni un compte qui a des droits qu'elle n'a pas."""
    if not _gere_les_comptes(acteur):
        return False
    if est_administrateur(acteur):
        return True
    if compte.pk == acteur.pk or est_administrateur(compte):
        return False
    return peut_donner_droits(acteur, compte)


def peut_regler_profils(acteur):
    """Créer, modifier ou supprimer des profils préréglés, communs à tout le service : l'administrateur ou un
    responsable. Un agent gère les comptes de ses collègues avec les profils existants."""
    return _gere_les_comptes(acteur) and (est_administrateur(acteur) or est_responsable(acteur))


def peut_modifier_profil(acteur, modele):
    """Modifier ou supprimer un profil préréglé : régler les profils, et mêmes règles que pour le donner (un profil
    administrateur, DPO ou responsable reste à l'administrateur)."""
    if not peut_regler_profils(acteur):
        return False
    if est_administrateur(acteur):
        return True
    return not est_administrateur(modele) and peut_donner_droits(acteur, modele)


def refus_gestion(acteur, cible):
    """Phrase qui dit pourquoi ce compte ne peut pas être réglé par `acteur` (affichée sur sa fiche), ou ""."""
    if peut_gerer_compte(acteur, cible):
        return ""
    if cible.pk == acteur.pk:
        return "Votre propre compte est réglé par l’administrateur."
    if est_administrateur(cible):
        return "Seul l’administrateur règle un compte administrateur."
    if cible.donnees_personnelles:
        return "Seul l’administrateur règle un compte qui a les données personnelles (DPO)."
    if est_responsable(cible):
        return "Seul l’administrateur règle un compte qui a les comptes et le journal (Responsable)."
    if cible.parametres:
        return "Seul l’administrateur règle un compte qui a les paramètres et les textes des e-mails."
    return "Ce compte a des droits que vous n’avez pas : seul l’administrateur peut le régler."
