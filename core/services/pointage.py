"""Pointage des présences (section 8.4 : RG-12 à RG-16) et ouvertures simultanées (7.2).

- Statuts : présent / absent uniquement (RG-12) ; tout le monde est présent par défaut (RG-13).
- La liste à pointer : les inscrits de la séance. Les personnes retirées n'y figurent pas (RG-08, RG-09).
- Ouvert dès l'heure de début et pour toute séance passée ; jamais pour une séance future ni annulée.
- Après validation, le pointage reste corrigeable sans limite de durée ; chaque correction est conservée
  (avant / après, qui, quand) et journalisée (RG-16).
- Ajout sur place (RG-14) : une fiche existante, et seulement s'il reste de la place.
- Création rapide d'une fiche (RG-15) : seulement si le paramètre est activé.
"""

import datetime as dt
from dataclasses import dataclass, field

from django.db import transaction

from core import journal, timeutils
from core.journal import C, libelle_seance
from core.models import (
    Adhesion,
    CorrectionPointage,
    FeuillePointage,
    Inscription,
    LignePointage,
    OuverturePointage,
    Parametres,
    Participant,
    Seance,
)
from core.services import inscriptions as regles

Statut = Inscription.Statut
DUREE_OUVERTURE = dt.timedelta(minutes=30)


class ErreurPointage(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


# Auteur noté au journal pour un pointage fait avec le lien d'un intervenant extérieur (sans son nom).
LIBELLE_LIEN = "Intervenant extérieur (lien de pointage)"

def ouvert(seance, maintenant=None):
    """Pointage possible : séance commencée, ni annulée, ni passée la durée de conservation (noms effacés)."""
    return not seance.annulee and seance.anonymisee_le is None and seance.est_commencee(maintenant)


def feuille_de(seance):
    return FeuillePointage.objects.filter(seance=seance).first()


def inscrits_a_pointer(seance):
    """Inscrits de la séance, dans l'ordre d'inscription (ordre par défaut de l'écran de pointage)."""
    return list(
        seance.inscriptions.filter(statut=Statut.INSCRIT).select_related("participant").order_by("cree_le", "id")
    )


@dataclass
class LigneAffichee:
    participant: Participant
    present: bool
    ajoute_sur_place: bool = False
    ordre: int = 0


@dataclass
class Resume:
    presents: list = field(default_factory=list)
    absents: list = field(default_factory=list)

    @property
    def nb_presents(self):
        return len(self.presents)

    @property
    def nb_absents(self):
        return len(self.absents)


def lignes_a_afficher(seance, feuille=None):
    """Avant validation : les inscrits, tous présents. Après : la feuille (plus les ajouts éventuels)."""
    if feuille is None:
        return [
            LigneAffichee(i.participant, True, i.ajoute_sur_place, n)
            for n, i in enumerate(inscrits_a_pointer(seance))
        ]
    lignes = [
        LigneAffichee(ligne.participant, ligne.present, ligne.ajoute_sur_place, ligne.ordre)
        for ligne in feuille.lignes.select_related("participant")
    ]
    deja = {ligne.participant.pk for ligne in lignes}
    suivant = max((ligne.ordre for ligne in lignes), default=-1) + 1
    for inscription in inscrits_a_pointer(seance):
        if inscription.participant_id not in deja:
            lignes.append(LigneAffichee(inscription.participant, True, inscription.ajoute_sur_place, suivant))
            suivant += 1
    return lignes


def resume(feuille):
    r = Resume()
    for ligne in feuille.lignes.select_related("participant"):
        (r.presents if ligne.present else r.absents).append(ligne.participant)
    return r


def _verrouiller(seance):
    return Seance.objects.select_for_update(of=("self",)).select_related("activite").get(pk=seance.pk)


@transaction.atomic
def valider(agent, seance, presences, source=FeuillePointage.Source.EN_LIGNE, valide_le=None, intervenant=None):
    """Enregistre le pointage. `presences` : {participant_id: bool} ; un inscrit absent du dictionnaire est présent.
    `intervenant` : intervenant extérieur qui pointe avec son lien (sans compte, `agent` vaut alors None)."""
    seance = _verrouiller(seance)
    if not ouvert(seance):
        raise ErreurPointage("ferme", "Le pointage de cette séance n’est pas ouvert.")
    if FeuillePointage.objects.filter(seance=seance).exists():
        raise ErreurPointage("deja_valide", "Ce pointage a déjà été validé : utilisez « Corriger le pointage ».")
    feuille = FeuillePointage.objects.create(
        seance=seance, valide_le=valide_le or timeutils.now(), valide_par=agent, source=source,
        valide_par_intervenant=intervenant,
    )
    lignes = [
        LignePointage(
            feuille=feuille,
            participant=inscription.participant,
            inscription=inscription,
            present=bool(presences.get(inscription.participant_id, True)),
            ajoute_sur_place=inscription.ajoute_sur_place,
            ordre=n,
        )
        for n, inscription in enumerate(inscrits_a_pointer(seance))
    ]
    LignePointage.objects.bulk_create(lignes)
    nb_absents = sum(1 for ligne in lignes if not ligne.present)
    journal.noter(agent, C.POINTAGE, "pointage_valide",
                  f"Pointage validé ({len(lignes) - nb_absents} présents, {nb_absents} absents"
                  f"{', hors connexion' if source == FeuillePointage.Source.HORS_CONNEXION else ''}) — "
                  f"{libelle_seance(seance)}",
                  seance=seance, details={
                      "absents": [ligne.participant_id for ligne in lignes if not ligne.present],
                      # Intervenant extérieur : désigné par son identifiant, jamais par son nom (nom affiché à la
                      # lecture du journal tant qu'il existe).
                      **({"intervenant": str(intervenant.uuid)} if intervenant else {}),
                  },
                  libelle=LIBELLE_LIEN if intervenant else None)
    return feuille


@transaction.atomic
def corriger(agent, seance, presences, version_attendue=None):
    """Corrige un pointage validé ; renvoie la liste des corrections (avant / après, qui, quand).

    `version_attendue` : version de la feuille affichée quand l'agent a commencé sa correction. Comparée une fois la
    feuille verrouillée : si un autre appareil l'a corrigée entre-temps, rien n'est écrit (ErreurPointage
    « ecart_version ») et l'agent voit l'écart avant de décider."""
    seance = _verrouiller(seance)
    feuille = FeuillePointage.objects.select_for_update().get(seance=seance)
    if version_attendue is not None and str(version_attendue) != str(feuille.version):
        raise ErreurPointage("ecart_version", "Ce pointage vient d’être corrigé sur un autre appareil.")
    corrections = []
    existantes = {ligne.participant_id: ligne for ligne in feuille.lignes.all()}
    for participant_id, present in presences.items():
        ligne = existantes.get(participant_id)
        if ligne is not None and ligne.present != bool(present):
            corrections.append(CorrectionPointage(feuille=feuille, participant_id=participant_id, avant=ligne.present,
                                                  apres=bool(present), par=agent))
            ligne.present = bool(present)
            ligne.save(update_fields=["present"])
    # Inscrits arrivés sur la feuille depuis la validation (ajout sur place par exemple).
    suivant = max((ligne.ordre for ligne in existantes.values()), default=-1) + 1
    for inscription in inscrits_a_pointer(seance):
        if inscription.participant_id not in existantes:
            present = bool(presences.get(inscription.participant_id, True))
            LignePointage.objects.create(feuille=feuille, participant=inscription.participant, inscription=inscription,
                                         present=present, ajoute_sur_place=inscription.ajoute_sur_place, ordre=suivant)
            suivant += 1
            corrections.append(CorrectionPointage(feuille=feuille, participant=inscription.participant, avant=None,
                                                  apres=present, par=agent))
    CorrectionPointage.objects.bulk_create(corrections)
    if corrections:
        feuille.version += 1
        feuille.save(update_fields=["version", "modifie_le"])
        for c in corrections:
            avant = {True: "présent", False: "absent", None: "absent de la feuille"}[c.avant]
            apres = "présent" if c.apres else "absent"
            journal.noter(agent, C.POINTAGE, "pointage_corrige",
                          f"Pointage corrigé : {avant} → {apres} — {libelle_seance(seance)}",
                          participant=c.participant, seance=seance, details={"avant": c.avant, "apres": c.apres})
    return corrections


@transaction.atomic
def ajouter_sur_place(agent, seance, participant, depasser=False):
    """RG-14 : une fiche existante ; inscription pour cette séance seulement. Séance complète : refusé, sauf si
    l'agent autorise le dépassement des places (`depasser`) — noté sur l'inscription et au journal, à son nom.

    Comme pour toute inscription (RG-01, RG-02), la personne doit avoir une adhésion de l'année et une formule de
    l'activité. Seul le conflit d'horaire est toléré : la personne est là."""
    seance = _verrouiller(seance)
    if not ouvert(seance):
        raise ErreurPointage("ferme", "Le pointage de cette séance n’est pas ouvert.")
    # Fiche relue : une désactivation ou une limitation (RGP-13) faite pendant que l'écran était ouvert compte.
    participant.refresh_from_db(fields=["actif", "limitee_le"])
    if not participant.actif:
        raise ErreurPointage("fiche_desactivee", "Cette fiche est désactivée.")
    if seance.inscriptions.filter(participant=participant, statut=Statut.INSCRIT).exists():
        raise ErreurPointage("deja", "Cette personne est déjà sur la liste.")
    probleme = regles.motif_inegibilite(participant, seance)
    if probleme is not None and probleme.code != "conflit":
        raise ErreurPointage(probleme.code, probleme.message)
    existante = (
        seance.inscriptions.filter(participant=participant, statut__in=[Statut.EN_ATTENTE, Statut.A_CONFIRMER])
        .select_for_update()
        .first()
    )
    if existante is not None and regles.occupe_une_place(existante):
        # « À confirmer » qui réserve déjà une place (si le réglage le permet) : la personne est là, sa place
        # devient une inscription.
        existante.statut = Statut.INSCRIT
        existante.ajoute_sur_place = True
        existante.place_reservee = False
        existante.confirme_le = timeutils.now()
        existante.confirme_par = agent
        existante.save()
        journal.noter(agent, C.INSCRIPTION, "ajout_sur_place",
                      f"Ajout sur place au pointage (inscription à confirmer confirmée) — {libelle_seance(seance)}",
                      participant=participant, seance=seance)
        inscription = existante
    else:
        complet = regles.places_libres(seance) <= 0
        if complet and not depasser:
            raise ErreurPointage("complet", "La séance est complète : confirmez le dépassement des places pour "
                                            "ajouter quelqu’un.")
        if existante is not None:
            # Sa place en liste d'attente ou « à confirmer » est remplacée par l'inscription sur place.
            existante.statut_avant_retrait = existante.statut
            existante.statut = Statut.RETIRE
            existante.motif_retrait = "Ajouté(e) sur place"
            existante.retire_le = timeutils.now()
            existante.retire_par = agent
            existante.retrait_justifie = True
            existante.position = None
            existante.save()
            regles.renumeroter(seance)
        inscription = regles._creer(agent, participant, seance, ajoute_sur_place=True, forcer_statut=Statut.INSCRIT)
        if complet:
            inscription.depassement_autorise_par = agent
            inscription.save(update_fields=["depassement_autorise_par"])
            occupees = regles.places_occupees(seance)
            journal.noter(agent, C.INSCRIPTION, "depassement_places",
                          f"Dépassement des places autorisé : {occupees} personnes pour {seance.capacite} places — "
                          f"{libelle_seance(seance)}", participant=participant, seance=seance,
                          details={"capacite": seance.capacite, "inscrits": occupees})
    feuille = feuille_de(seance)
    if feuille is not None:
        corriger(agent, seance, {participant.pk: True})
    return inscription


def creation_rapide_autorisee():
    return Parametres.charger().creation_rapide_pointage


@transaction.atomic
def creer_fiche_rapide(agent, nom, prenom, seance, formule):
    """RG-15 : fiche minimale (nom, prénom) créée depuis le pointage, à compléter ensuite, avec une adhésion de
    l'année de la séance pour une formule de l'activité (sans formule, la personne ne pourrait pas être ajoutée)."""
    if not creation_rapide_autorisee():
        raise ErreurPointage("desactive", "La création rapide de fiche est désactivée.")
    if formule is None or not seance.activite.formules.filter(pk=formule.pk).exists():
        raise ErreurPointage("formule", "Choisissez une formule de l’activité.")
    participant = Participant.objects.create(nom=nom.strip(), prenom=prenom.strip(), cree_par=agent)
    adhesion = Adhesion.objects.create(participant=participant, annee=seance.date.year)
    adhesion.formules.set([formule])
    journal.noter(agent, C.FICHE, "fiche_creee_rapide",
                  f"Fiche créée rapidement au pointage (à compléter), formule {formule.nom} {seance.date.year}",
                  participant=participant)
    return participant


def noter_ouverture(seance, agent, appareil):
    """Enregistre l'ouverture du pointage sur cet appareil ; renvoie les ouvertures récentes AILLEURS."""
    OuverturePointage.objects.update_or_create(
        seance=seance, appareil=appareil, defaults={"agent": agent, "le": timeutils.now()}
    )
    return ouvertures_ailleurs(seance, appareil)


def ouvertures_ailleurs(seance, appareil):
    """Ouvertures récentes du pointage de la séance sur d'autres appareils (sans rien enregistrer)."""
    depuis = timeutils.now() - DUREE_OUVERTURE
    return list(
        OuverturePointage.objects.filter(seance=seance, le__gte=depuis)
        .exclude(appareil=appareil)
        .select_related("agent")
    )
