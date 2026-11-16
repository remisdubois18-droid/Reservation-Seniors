"""Règles de droits des agents (section 9 des exigences) : la SEULE source de vérité sur « qui voit quoi ».

Toutes les vues passent par l'objet `Droits` (posé sur chaque requête : `request.droits`) ou par le décorateur
`core.decorators.exige`. Le menu est construit à partir des mêmes fonctions : on n'affiche jamais une fonction à
laquelle l'agent n'a pas accès, et une adresse directe vers un écran interdit renvoie un refus propre (403).

Secteurs : un ensemble (Maison des Aînés, Université du Temps de Vivre…) ou une activité.
Niveau d'un agent sur une activité : droit réglé sur l'activité, sinon sur son ensemble, sinon niveau général.

- lecture : voir les séances et leurs inscrits ; modification : inscrire, retirer, créer et modifier les séances.
- Pointage : réglage « faire le pointage » ET au moins la lecture sur l'activité.
- « Pointage seul, sur ses propres séances » (intervenant extérieur) : ne voit que les séances qu'il anime
  (compte associé à l'intervenant de la séance) et ne peut que pointer ; aucun accès aux fiches, coordonnées,
  statistiques, absences ni à l'administration, quels que soient ses autres réglages.
- Coordonnées des participants : aucune / celles de ses secteurs (personne inscrite, ou l'ayant été, à une séance
  d'une activité que l'agent peut lire) / toutes.
"""

import functools

from core.models import (
    CHAMPS_DROITS,
    ORDRE_NIVEAU,
    AccesCoordonnees,
    Activite,
    DroitSecteur,
    Inscription,
    Intervenant,
    Niveau,
)


def est_actif(user):
    return bool(user is not None and user.is_authenticated and user.is_active)


class Droits:
    """Droits d'un agent, calculés une fois par requête."""

    def __init__(self, user):
        self.user = user
        self.actif = est_actif(user)

    # --- Profil « intervenant » ------------------------------------------------------------

    @property
    def restreint(self):
        """Accès « pointage seul » sur ses propres séances."""
        return self.actif and self.user.seulement_ses_seances

    @functools.cached_property
    def intervenant_id(self):
        if not self.actif:
            return None
        return Intervenant.objects.filter(compte=self.user).values_list("id", flat=True).first()

    def anime(self, seance):
        return self.intervenant_id is not None and seance.intervenant_id == self.intervenant_id

    # --- Secteurs ----------------------------------------------------------------------------

    @functools.cached_property
    def _exceptions(self):
        par_activite, par_ensemble = {}, {}
        if self.actif:
            for droit in DroitSecteur.objects.filter(agent=self.user):
                if droit.activite_id:
                    par_activite[droit.activite_id] = droit.niveau
                else:
                    par_ensemble[droit.ensemble_id] = droit.niveau
        return par_activite, par_ensemble

    def niveau_activite(self, activite):
        if not self.actif or self.restreint:
            return Niveau.AUCUN
        par_activite, par_ensemble = self._exceptions
        if activite.id in par_activite:
            return par_activite[activite.id]
        if activite.ensemble_id in par_ensemble:
            return par_ensemble[activite.ensemble_id]
        return self.user.niveau_general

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

    # --- Séances, inscriptions, pointage ----------------------------------------------------

    def filtrer_seances(self, queryset):
        if not self.actif:
            return queryset.none()
        if self.restreint:
            if self.intervenant_id is None:
                return queryset.none()
            return queryset.filter(intervenant_id=self.intervenant_id)
        return queryset.filter(activite_id__in=self.activites_lisibles)

    def peut_voir_seance(self, seance):
        if not self.actif:
            return False
        if self.restreint:
            return self.anime(seance)
        return self.peut_lire_activite(seance.activite)

    def peut_gerer_seance(self, seance):
        """Inscrire, retirer, gérer la liste d'attente, modifier ou annuler la séance."""
        return self.actif and not self.restreint and self.peut_modifier_activite(seance.activite)

    def peut_pointer(self, seance):
        return self.actif and self.user.peut_pointer and self.peut_voir_seance(seance)

    def peut_creer_seances(self):
        return self.actif and not self.restreint and bool(self.activites_modifiables)

    def peut_voir_activites(self):
        """Écran « Activités » (calendrier de la semaine)."""
        return self.actif and not self.restreint and bool(self.activites_lisibles)

    # --- Participants -------------------------------------------------------------------------

    def peut_voir_participants(self):
        return self.actif and not self.restreint and self.user.participants != Niveau.AUCUN

    def peut_modifier_participants(self):
        return self.actif and not self.restreint and self.user.participants == Niveau.MODIFICATION

    def peut_voir_coordonnees(self, participant):
        if not self.actif or self.restreint:
            return False
        acces = self.user.acces_coordonnees
        if acces == AccesCoordonnees.TOUTES:
            return True
        if acces == AccesCoordonnees.SECTEURS:
            return Inscription.objects.filter(
                participant=participant, seance__activite_id__in=self.activites_lisibles
            ).exists()
        return False

    def peut_saisir_coordonnees_nouvelle_fiche(self):
        """Une fiche sans inscription n'appartient à aucun secteur : seuls les comptes « toutes » en verront les
        coordonnées après sa création ; les autres ne les saisissent pas (ils ne pourraient plus les corriger)."""
        return self.actif and not self.restreint and self.user.acces_coordonnees == AccesCoordonnees.TOUTES

    def peut_voir_absences(self):
        """RG-23 : liste des absences répétées visible de tous les agents, sauf profil intervenant."""
        return self.actif and not self.restreint

    def peut_confirmer_inscription(self, inscription):
        return self.peut_gerer_seance(inscription.seance)

    def peut_voir_a_contacter(self):
        return self.peut_voir_participants()

    def peut_marquer_prevenu(self):
        return self.peut_modifier_participants()

    # --- Statistiques et administration -----------------------------------------------------

    def _reglage(self, nom):
        return self.actif and not self.restreint and bool(getattr(self.user, nom))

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
# règles que la classe Droits (en particulier : « pointage seul » l'emporte sur tous les autres réglages).
# Les tests vérifient que ce résumé et la classe Droits disent la même chose pour chaque profil.

OUI, PARTIEL, NON = "oui", "partiel", "non"


def resume_reglages(r, exceptions=0):
    """Liste de dict (cle, question, court, reponse, etat) pour l'objet `r` (Agent ou ModeleDroits).

    `exceptions` : nombre de réglages par secteur (ensemble ou activité) propres au compte. Pour un compte réel,
    l'accès effectif aux activités est calculé par la classe Droits (exceptions comprises).
    """
    seul = r.seulement_ses_seances
    niveaux = {Niveau.MODIFICATION: ("Voir et modifier", OUI), Niveau.LECTURE: ("Voir seulement", PARTIEL),
               Niveau.AUCUN: ("Non", NON)}
    coordonnees = {AccesCoordonnees.TOUTES: ("Toutes", OUI), AccesCoordonnees.SECTEURS: ("De ses secteurs", PARTIEL),
                   AccesCoordonnees.AUCUNE: ("Non", NON)}

    def oui_non(valeur):
        return ("Oui", OUI) if valeur else ("Non", NON)

    if seul:
        seances = ("Seulement celles qu’il anime", PARTIEL)
    else:
        seances = niveaux[r.niveau_general]
        if exceptions:
            seances = (f"{seances[0]}, sauf {exceptions} exception{'s' if exceptions > 1 else ''}", PARTIEL)
    if getattr(r, "is_authenticated", False) and r.pk:  # compte réel : droits effectifs
        effectifs = Droits(r)
        lit_des_seances = seul or bool(effectifs.activites_lisibles)
        modifie_des_seances = not seul and bool(effectifs.activites_modifiables)
    else:  # profil préréglé : pas d'exception par secteur
        lit_des_seances = seul or r.niveau_general != Niveau.AUCUN
        modifie_des_seances = not seul and r.niveau_general == Niveau.MODIFICATION
    fiches = Niveau.AUCUN if seul else r.participants
    if not r.peut_pointer or not lit_des_seances:
        pointage = ("Non", NON)
    else:
        pointage = ("Sur ses séances", PARTIEL) if seul else ("Oui", OUI)
    lignes = [
        ("seances", "Séances et inscrits (inscrire, créer, modifier, annuler)", "Séances", seances),
        ("pointage", "Faire le pointage", "Pointage", pointage),
        ("ajout_sur_place", "Ajouter une personne au pointage", "Ajout sur place",
         oui_non(pointage[1] != NON and fiches != Niveau.AUCUN)),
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
        ("absences", "Absences répétées", "Absences répétées", oui_non(not seul)),
        ("statistiques", "Statistiques et export Excel", "Statistiques",
         oui_non(not seul and r.statistiques and lit_des_seances)),
        ("referentiels", "Activités, formules, sites, lieux et intervenants", "Activités et listes",
         oui_non(not seul and r.referentiels)),
        ("parametres", "Paramètres et textes des e-mails", "Paramètres", oui_non(not seul and r.parametres)),
        ("journal", "Journal : qui a modifié quoi", "Journal", oui_non(not seul and r.journal)),
        ("comptes", "Comptes et droits des collègues", "Comptes et droits", oui_non(not seul and r.comptes)),
        ("donnees_personnelles", "Données personnelles : export et anonymisation d’une fiche",
         "Données personnelles", oui_non(not seul and r.donnees_personnelles)),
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
