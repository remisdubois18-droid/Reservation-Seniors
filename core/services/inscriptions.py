"""Règles d'inscription, de retrait et de liste d'attente (RG-01 à RG-11, RG-17 à RG-20, RG-22).

Toutes les écritures sur les inscriptions d'une séance verrouillent la ligne de la séance (SELECT … FOR UPDATE) :
deux agents qui inscrivent en même temps sur la dernière place ne peuvent pas dépasser la capacité (RG-03).
Inscrire, confirmer, retirer et faire passer la liste d'attente verrouillent aussi, AVANT la séance, la fiche des
personnes concernées (dans l'ordre de leur identifiant) : la même personne inscrite en même temps sur deux séances
qui se chevauchent ne peut pas être acceptée deux fois (RG-04). Toujours le même ordre (personnes, puis séance),
pour que deux actions simultanées ne s'attendent pas l'une l'autre. Chaque action est journalisée.
"""

import datetime as dt
from dataclasses import dataclass

from django.db import transaction
from django.db.models import Max, Q

from core import journal, timeutils
from core.journal import C, libelle_seance
from core.models import (
    Adhesion,
    EmailEnFile,
    Inscription,
    ModeleEmail,
    Parametres,
    Participant,
    Seance,
    SerieInscriptions,
)
from core.services import absences, emails, emails_automatiques

Statut = Inscription.Statut


class Refus(Exception):
    """Inscription ou retrait impossible ; `message` est affiché tel quel à l'agent."""

    def __init__(self, code, message, activite_id=None, message_ailleurs=None):
        super().__init__(message)
        self.code = code
        self.message = message
        # Conflit d'horaire : l'activité en conflit, et le message qui ne la nomme pas (message_pour).
        self.activite_id = activite_id
        self.message_ailleurs = message_ailleurs


MESSAGES = {
    "seance_annulee": "Cette séance est annulée.",
    "seance_commencee": "Cette séance a déjà commencé : les inscriptions sont closes.",
    "fiche_desactivee": "Cette fiche est désactivée : la personne ne peut plus être inscrite.",
    "fiche_limitee": "L’utilisation des données de cette personne est limitée : elle ne peut pas être inscrite tant "
                     "que la limitation n’est pas levée (délégué à la protection des données ou administrateur).",
    "adhesion": "Pas d’adhésion active pour {annee} : renouvelez d’abord l’adhésion de cette personne.",
    "formule": "La formule de cette personne ({formules}) ne donne pas accès à cette activité.",
    "deja_inscrit": "Cette personne est déjà {statut} pour cette séance.",
    "conflit": "Cette personne est déjà inscrite à « {activite} » sur le même créneau ({horaire}).",
}
CONFLIT_AILLEURS = "Cette personne est déjà inscrite à une autre activité sur le même créneau ({horaire})."


def refus(code, **valeurs):
    return Refus(code, MESSAGES[code].format(**valeurs))


def message_pour(erreur, droits):
    """Message du refus pour cet agent : un conflit d'horaire avec une activité qu'il ne peut pas lire ne la nomme
    pas (audit du 21 décembre 2026, DRO-05)."""
    if erreur.activite_id is not None and erreur.activite_id not in droits.activites_lisibles:
        return erreur.message_ailleurs
    return erreur.message


# --- Comptes de places ------------------------------------------------------------------------------


def filtre_places_occupees(prefixe="", parametres=None):
    """Inscriptions qui occupent une place : les inscrits, et — seulement si le paramètre correspondant est activé — les
    inscriptions « à confirmer » qui ont réservé une place à leur création (RG-22 : non par défaut)."""
    filtre = Q(**{f"{prefixe}statut": Statut.INSCRIT})
    if (parametres or Parametres.charger()).a_confirmer_reserve_place:
        filtre |= Q(**{f"{prefixe}statut": Statut.A_CONFIRMER, f"{prefixe}place_reservee": True})
    return filtre


def occupe_une_place(inscription, parametres=None):
    if inscription.statut == Statut.INSCRIT:
        return True
    return (
        inscription.statut == Statut.A_CONFIRMER
        and inscription.place_reservee
        and (parametres or Parametres.charger()).a_confirmer_reserve_place
    )


def places_occupees(seance, parametres=None):
    return seance.inscriptions.filter(filtre_places_occupees(parametres=parametres)).count()


def places_libres(seance, parametres=None):
    return max(0, seance.capacite - places_occupees(seance, parametres))


def liste_attente(seance):
    return seance.inscriptions.filter(statut=Statut.EN_ATTENTE).order_by("position", "attente_depuis", "id")


def renumeroter(seance):
    for rang, inscription in enumerate(liste_attente(seance), start=1):
        if inscription.position != rang:
            Inscription.objects.filter(pk=inscription.pk).update(position=rang)


def _verrouiller(seance):
    return Seance.objects.select_for_update(of=("self",)).select_related("activite").get(pk=seance.pk)


def verrouiller_personnes(ids, seances=(), attentes=False):
    """Verrouille, en une seule requête et dans l'ordre des identifiants, les fiches `ids` et celles des personnes en
    liste d'attente de `seances` (que le passage automatique peut inscrire). Avec `attentes` : aussi les listes
    d'attente des séances à venir où les personnes `ids` attendent (relancer_attentes peut les faire avancer).

    À appeler une fois, AU DÉBUT de l'action, avant toute séance : tout ce que l'action pourra verrouiller ensuite
    est déjà à elle, et deux actions simultanées prennent les fiches dans le même ordre (pas d'attente croisée).
    Renvoie {id: fiche relue après le verrou}."""
    ids = list(ids)
    seance_ids = {getattr(s, "pk", s) for s in seances}
    if attentes and ids:
        seance_ids |= set(Inscription.objects.filter(
            participant__in=ids, statut=Statut.EN_ATTENTE, seance__date__gte=timeutils.today()
        ).values_list("seance", flat=True))
    filtre = Q(pk__in=ids)
    if seance_ids:
        filtre |= Q(pk__in=Inscription.objects.filter(
            seance__in=seance_ids, statut=Statut.EN_ATTENTE
        ).values("participant"))
    return {p.pk: p for p in Participant.objects.select_for_update().filter(filtre).order_by("pk")}


def _verrouiller_personne(participant_id, seances=()):
    """La fiche verrouillée et relue (actif, etc. à jour) ; voir verrouiller_personnes."""
    fiche = verrouiller_personnes([participant_id], seances).get(participant_id)
    if fiche is None:
        raise Participant.DoesNotExist
    return fiche


# --- Conditions (RG-01, RG-02, RG-04) ---------------------------------------------------------------


def adhesion_valide(participant, annee):
    if not participant.actif:
        return None
    return (
        Adhesion.objects.filter(participant=participant, annee=annee)
        .exclude(statut=Adhesion.Statut.DESACTIVEE)
        .prefetch_related("formules")
        .first()
    )


def conflit_horaire(participant, seance):
    """Autre séance (le même jour, qui chevauche) où la personne est inscrite, ou None (RG-04)."""
    candidates = (
        Inscription.objects.filter(
            participant=participant,
            statut=Statut.INSCRIT,
            seance__date=seance.date,
            seance__statut=Seance.Statut.PREVUE,
            seance__heure_debut__lt=seance.heure_fin,
            seance__heure_fin__gt=seance.heure_debut,
        )
        .exclude(seance=seance)
        .select_related("seance__activite")
    )
    premiere = candidates.first()
    return premiere.seance if premiere else None


def motif_inegibilite(participant, seance):
    """Refus (sans le lever) si la personne ne peut pas occuper une place de cette séance, sinon None."""
    if not participant.actif:
        return refus("fiche_desactivee")
    if participant.limitee_le is not None:
        return refus("fiche_limitee")
    adhesion = adhesion_valide(participant, seance.date.year)
    if adhesion is None:
        return refus("adhesion", annee=seance.date.year)
    autorisees = set(seance.activite.formules.values_list("id", flat=True))
    siennes = list(adhesion.formules.all())
    if not autorisees.intersection(f.id for f in siennes):
        return refus("formule", formules=", ".join(f.nom for f in siennes) or "aucune formule")
    autre = conflit_horaire(participant, seance)
    if autre is not None:
        horaire = f"{autre.date:%d/%m} {timeutils.heure_courte(autre.heure_debut)}"
        return Refus("conflit", MESSAGES["conflit"].format(activite=autre.activite.nom, horaire=horaire),
                     activite_id=autre.activite_id, message_ailleurs=CONFLIT_AILLEURS.format(horaire=horaire))
    return None


def verifier_inscription_possible(participant, seance):
    if seance.annulee:
        raise refus("seance_annulee")
    if seance.est_commencee():
        raise refus("seance_commencee")
    existante = seance.inscriptions.exclude(statut=Statut.RETIRE).filter(participant=participant).first()
    if existante is not None:
        raise refus("deja_inscrit", statut=existante.get_statut_display().lower())
    probleme = motif_inegibilite(participant, seance)
    if probleme is not None:
        raise probleme


# --- Inscription (RG-01 à RG-05, RG-22) --------------------------------------------------------------


def statut_previsible(participant, seance):
    """Statut que prendrait une inscription maintenant (pour l'écran de confirmation)."""
    if absences.seuil_atteint(participant):
        return Statut.A_CONFIRMER
    return Statut.INSCRIT if places_libres(seance) > 0 else Statut.EN_ATTENTE


def _creer(agent, participant, seance, *, serie=None, ajoute_sur_place=False, forcer_statut=None):
    statut = forcer_statut or statut_previsible(participant, seance)
    inscription = Inscription(
        participant=participant, seance=seance, statut=statut, cree_par=agent, serie=serie,
        ajoute_sur_place=ajoute_sur_place,
    )
    if statut == Statut.EN_ATTENTE:
        dernier = liste_attente(seance).aggregate(m=Max("position"))["m"] or 0
        inscription.position = dernier + 1
        inscription.attente_depuis = timeutils.now()
    elif statut == Statut.A_CONFIRMER:
        inscription.place_reservee = Parametres.charger().a_confirmer_reserve_place and places_libres(seance) > 0
    inscription.save()
    actions = {
        Statut.INSCRIT: ("inscription", "Inscription"),
        Statut.EN_ATTENTE: ("liste_attente", f"Liste d’attente (position {inscription.position})"),
        Statut.A_CONFIRMER: ("inscription_a_confirmer", "Inscription à confirmer (absences répétées)"),
    }
    action, texte = actions[statut]
    if ajoute_sur_place:
        action, texte = "ajout_sur_place", "Ajout sur place au pointage"
    journal.noter(agent, C.INSCRIPTION, action, f"{texte} — {libelle_seance(seance)}", participant=participant,
                  seance=seance, details={"serie": str(serie.uuid) if serie else None})
    return inscription


@transaction.atomic
def inscrire(agent, participant, seance, *, serie=None, confirmation=True):
    """Inscrit (ou met en liste d'attente, ou « à confirmer ») ; lève Refus si c'est impossible.

    Une place restée libre revient d'abord aux personnes de la liste d'attente qui peuvent désormais l'occuper
    (RG-03 : ordre d'arrivée) : le passage automatique est tenté avant d'inscrire un nouveau venu. Une personne
    inscrite reçoit l'e-mail de confirmation (s'il est activé) ; `confirmation=False` pour une série, qui envoie
    un seul e-mail récapitulatif.
    """
    participant = _verrouiller_personne(participant.pk, [seance])
    seance = _verrouiller(seance)
    verifier_inscription_possible(participant, seance)
    if places_libres(seance) > 0 and liste_attente(seance).exists():
        promouvoir(seance, agent)
    inscription = _creer(agent, participant, seance, serie=serie)
    if confirmation:
        emails.confirmer_inscriptions(participant, [inscription])
    return inscription


# --- Inscription répétée (RG-06, RG-07) -------------------------------------------------------------


@dataclass
class LignePrevision:
    seance: Seance
    issue: str  # inscrit, en_attente, a_confirmer, conflit, impossible, deja
    message: str = ""
    refus: object = None  # le Refus, pour message_pour

    @property
    def possible(self):
        return self.issue in (Statut.INSCRIT, Statut.EN_ATTENTE, Statut.A_CONFIRMER)


def seances_de_la_serie(seance, date_fin):
    """Séances futures de la même activité, même jour de la semaine et même heure, jusqu'à `date_fin`."""
    return [
        s
        for s in Seance.objects.filter(
            activite=seance.activite,
            statut=Seance.Statut.PREVUE,
            heure_debut=seance.heure_debut,
            date__gte=seance.date,
            date__lte=date_fin,
        ).select_related("activite", "lieu")
        if s.date.weekday() == seance.date.weekday() and not s.est_commencee()
    ]


def date_fin_par_defaut(seance):
    return dt.date(seance.date.year, 12, 31)


def prevoir_serie(participant, seance, date_fin):
    """Récapitulatif avant confirmation : inscrit / en attente / à confirmer / conflit d'horaire."""
    parametres = Parametres.charger()
    a_confirmer = absences.seuil_atteint(participant, parametres=parametres)
    lignes = []
    for s in seances_de_la_serie(seance, date_fin):
        try:
            verifier_inscription_possible(participant, s)
        except Refus as erreur:
            issue = {"conflit": "conflit", "deja_inscrit": "deja"}.get(erreur.code, "impossible")
            lignes.append(LignePrevision(s, issue, erreur.message, erreur))
            continue
        if a_confirmer:
            lignes.append(LignePrevision(s, Statut.A_CONFIRMER))
        else:
            lignes.append(LignePrevision(s, Statut.INSCRIT if places_libres(s, parametres) > 0 else Statut.EN_ATTENTE))
    return lignes


@transaction.atomic
def inscrire_serie(agent, participant, seance, date_fin):
    """Crée la série et une inscription par séance possible ; renvoie (série, lignes du récapitulatif)."""
    seances = seances_de_la_serie(seance, date_fin)
    # Toutes les fiches en une fois, avant la première séance (voir l'en-tête du module).
    participant = _verrouiller_personne(participant.pk, seances)
    serie = SerieInscriptions.objects.create(
        participant=participant, activite=seance.activite, date_fin=date_fin, cree_par=agent
    )
    lignes = []
    creees = []
    for s in seances:
        try:
            inscription = inscrire(agent, participant, s, serie=serie, confirmation=False)
        except Refus as erreur:
            issue = {"conflit": "conflit", "deja_inscrit": "deja"}.get(erreur.code, "impossible")
            lignes.append(LignePrevision(s, issue, erreur.message, erreur))
        else:
            creees.append(inscription)
            lignes.append(LignePrevision(s, inscription.statut))
    emails.confirmer_inscriptions(participant, creees)
    journal.noter(agent, C.INSCRIPTION, "serie_creee",
                  f"Inscription chaque semaine — {seance.activite.nom} jusqu’au {date_fin:%d/%m/%Y}",
                  participant=participant, seance=seance, details={"serie": str(serie.uuid)})
    return serie, lignes


# --- Retrait (RG-07 à RG-11) ---------------------------------------------------------------------------


def est_tardif(seance, maintenant=None, parametres=None):
    """RG-08 / RG-09 : retrait à moins du délai (24 h par défaut) avant le début de la séance."""
    delai = dt.timedelta(hours=(parametres or Parametres.charger()).delai_retrait_heures)
    return seance.debut - (maintenant or timeutils.now()) < delai


def justification_requise(inscription):
    return inscription.statut == Statut.INSCRIT and est_tardif(inscription.seance)


@transaction.atomic
def retirer(agent, inscription, *, justifie=None, motif="", promouvoir_apres=True, par_la_personne=False):
    """Retire une inscription. Retrait tardif d'un inscrit : `justifie` (True/False) est obligatoire (RG-09),
    sauf pour une annulation faite par la personne avec son lien (`par_la_personne`) : sans réglage contraire,
    elle reste « à qualifier » (justifie=None) jusqu'au choix d'un agent."""
    verrouiller_personnes([inscription.participant_id], [inscription.seance], attentes=True)
    seance = _verrouiller(inscription.seance)
    inscription = Inscription.objects.select_for_update().get(pk=inscription.pk)
    if inscription.statut == Statut.RETIRE:
        raise Refus("deja_retire", "Cette inscription est déjà retirée.")
    if seance.est_commencee():
        raise Refus("seance_commencee", "La séance a commencé : notez plutôt l’absence au pointage.")
    parametres = Parametres.charger()
    tardif = inscription.statut == Statut.INSCRIT and est_tardif(seance, parametres=parametres)
    if tardif and justifie is None and not par_la_personne:
        raise Refus("justification_requise", "Choisissez « Justifié » ou « Non justifié ».")
    avant = inscription.statut
    occupait = occupe_une_place(inscription, parametres)
    inscription.statut_avant_retrait = avant
    inscription.statut = Statut.RETIRE
    inscription.position = None
    inscription.retire_le = timeutils.now()
    inscription.retire_par = agent
    inscription.motif_retrait = (motif or "")[:250]
    inscription.retrait_tardif = tardif
    if not tardif:
        inscription.retrait_justifie = True
    else:
        inscription.retrait_justifie = None if justifie is None else bool(justifie)
    inscription.retire_par_la_personne = par_la_personne
    inscription.place_reservee = False
    inscription.save()
    if tardif and inscription.retrait_justifie is None:
        texte = "Retrait tardif à qualifier (justifié ou non)"
    elif tardif:
        texte = "Retrait tardif " + ("justifié" if justifie else "NON justifié (compte comme absence)")
    elif avant == Statut.EN_ATTENTE:
        texte = "Retrait de la liste d’attente"
    else:
        texte = "Retrait"
    if par_la_personne:
        texte = f"Annulation par la personne (lien de l’e-mail) : {texte[0].lower()}{texte[1:]}"
    journal.noter(agent, C.INSCRIPTION, "retrait", f"{texte} — {libelle_seance(seance)}",
                  participant=inscription.participant, seance=seance,
                  details={"avant": avant, "tardif": tardif, "justifie": inscription.retrait_justifie,
                           "motif": inscription.motif_retrait, "par_la_personne": par_la_personne},
                  libelle="La personne (lien de l’e-mail)" if par_la_personne else None)
    if avant == Statut.EN_ATTENTE:
        renumeroter(seance)
    elif occupait and promouvoir_apres:
        promouvoir(seance, agent)  # RG-11 : la place libérée est proposée à la liste d'attente
    if avant == Statut.INSCRIT and promouvoir_apres:
        # Le créneau de la personne se libère : une attente qu'un conflit d'horaire bloquait peut aboutir (RG-18).
        relancer_attentes(inscription.participant, agent, date=seance.date)
    return inscription


@transaction.atomic
def modifier_justification(agent, inscription, justifie):
    """RG-09 : le choix « Justifié / Non justifié » d'un retrait tardif reste modifiable, et est journalisé."""
    inscription = Inscription.objects.select_for_update().get(pk=inscription.pk)
    if not inscription.retrait_tardif or inscription.statut != Statut.RETIRE:
        raise Refus("pas_tardif", "Seul un retrait tardif se justifie.")
    avant = inscription.retrait_justifie
    inscription.retrait_justifie = bool(justifie)
    inscription.save(update_fields=["retrait_justifie"])
    journal.noter(agent, C.INSCRIPTION, "justification_modifiee",
                  f"Retrait tardif désormais {'justifié' if justifie else 'non justifié'} — "
                  f"{libelle_seance(inscription.seance)}",
                  participant=inscription.participant, seance=inscription.seance,
                  details={"avant": avant, "apres": inscription.retrait_justifie})
    return inscription


def inscriptions_restantes_de_la_serie(inscription):
    """Inscriptions de la même série, à partir de cette séance, pas encore retirées ni commencées (RG-07)."""
    if inscription.serie_id is None:
        return []
    return [
        i
        for i in inscription.serie.inscriptions.exclude(statut=Statut.RETIRE)
        .filter(seance__date__gte=inscription.seance.date)
        .select_related("seance__activite")
        .order_by("seance__date")
        if not i.seance.est_commencee()
    ]


def retirer_serie(agent, inscription, *, justifie=None, motif=""):
    """Retire cette séance et toutes les suivantes de la série. `justifie` vaut pour les retraits tardifs."""
    retirees = []
    for i in inscriptions_restantes_de_la_serie(inscription):
        retirees.append(retirer(agent, i, justifie=justifie if justification_requise(i) else None, motif=motif))
    return retirees


# --- Passage automatique depuis la liste d'attente (RG-11, RG-17 à RG-20) ----------------------------


def relancer_attentes(participant, acteur=None, date=None):
    """Retente le passage automatique sur les séances à venir où la personne attend et où une place est libre.

    Appelé quand un obstacle de RG-18 disparaît : créneau libéré (retrait), adhésion renouvelée ou réactivée,
    formules modifiées. L'ordre de la liste d'attente est respecté (les personnes devant passent d'abord).
    """
    verrouiller_personnes([participant.pk], attentes=True)  # déjà fait par l'appelant le plus souvent
    attentes = Inscription.objects.filter(
        participant=participant, statut=Statut.EN_ATTENTE, seance__date__gte=timeutils.today()
    ).select_related("seance")
    if date is not None:
        attentes = attentes.filter(seance__date=date)
    promues = []
    for attente in attentes:
        if places_libres(attente.seance) > 0:
            promues += promouvoir(attente.seance, acteur)
    return promues


def promouvoir(seance, acteur=None):
    """Tant qu'il reste des places, inscrit la première personne en attente qui peut l'être (RG-18).

    Une personne qui a entre-temps un conflit d'horaire, une adhésion inactive ou une formule non autorisée est
    passée (elle reste sur la liste) et la suivante est prise. La personne inscrite est prévenue par e-mail
    (adresse du service en copie) ou ajoutée à la liste « À contacter » si elle n'a pas d'e-mail (RG-19, RG-20).
    """
    verrouiller_personnes([], [seance])
    seance = _verrouiller(seance)
    if seance.annulee or seance.est_commencee():
        return []
    parametres = Parametres.charger()
    promues = []
    passees = set()
    while places_libres(seance, parametres) > 0:
        candidate = None
        for inscription in liste_attente(seance):
            if inscription.pk in passees:
                continue
            # Fiche verrouillée et relue avant de vérifier un conflit d'horaire (RG-04) : déjà verrouillée plus haut,
            # sauf pour une personne arrivée sur la liste entre-temps.
            inscription.participant = _verrouiller_personne(inscription.participant_id)
            probleme = motif_inegibilite(inscription.participant, seance)
            if probleme is None:
                candidate = inscription
                break
            passees.add(inscription.pk)
            journal.noter(acteur, C.INSCRIPTION, "attente_passee",
                          f"Passée sur la liste d’attente ({probleme.code}) — {libelle_seance(seance)}",
                          participant=inscription.participant, seance=seance)
        if candidate is None:
            break
        if not parametres.attente_valable_apres_seuil and absences.seuil_atteint(candidate.participant,
                                                                                  parametres=parametres):
            # Réglage « place en liste d'attente gardée après le seuil » à non : la personne a atteint le seuil
            # depuis son arrivée sur la liste ; sa place devient une inscription « à confirmer » (RG-22 : sans
            # e-mail), la suivante peut être prise.
            candidate.statut = Statut.A_CONFIRMER
            candidate.position = None
            candidate.place_reservee = parametres.a_confirmer_reserve_place
            candidate.save(update_fields=["statut", "position", "place_reservee"])
            passees.add(candidate.pk)
            journal.noter(acteur, C.INSCRIPTION, "attente_a_confirmer",
                          f"Liste d’attente : inscription « à confirmer » (seuil) — {libelle_seance(seance)}",
                          participant=candidate.participant, seance=seance)
            continue
        candidate.statut = Statut.INSCRIT
        candidate.position = None
        candidate.depuis_liste_attente = True
        candidate.save(update_fields=["statut", "position", "depuis_liste_attente"])
        journal.noter(acteur, C.INSCRIPTION, "inscription_depuis_attente",
                      f"Inscription automatique depuis la liste d’attente — {libelle_seance(seance)}",
                      participant=candidate.participant, seance=seance)
        message = emails.prevenir(candidate.participant, seance, ModeleEmail.Code.INSCRIT_DEPUIS_ATTENTE,
                                  detail=f"Inscrit(e) depuis la liste d’attente : {libelle_seance(seance)}")
        if isinstance(message, EmailEnFile):
            emails.rappel_deja_du([candidate])
        emails_automatiques.a_l_inscription(candidate.participant, [candidate])
        promues.append(candidate)
    renumeroter(seance)
    return promues


# --- Inscriptions « à confirmer » (RG-22) ---------------------------------------------------------------


@transaction.atomic
def confirmer(agent, inscription):
    """L'agent confirme : la personne est inscrite (ou mise en liste d'attente si c'est complet)."""
    participant = _verrouiller_personne(inscription.participant_id)
    seance = _verrouiller(inscription.seance)
    inscription = Inscription.objects.select_for_update().get(pk=inscription.pk)
    if inscription.statut != Statut.A_CONFIRMER:
        raise Refus("pas_a_confirmer", "Cette inscription n’est pas à confirmer.")
    if seance.est_commencee() or seance.annulee:
        raise refus("seance_commencee" if not seance.annulee else "seance_annulee")
    inscription.participant = participant
    probleme = motif_inegibilite(participant, seance)
    if probleme is not None:
        raise probleme
    if occupe_une_place(inscription) or places_libres(seance) > 0:
        inscription.statut = Statut.INSCRIT
    else:
        inscription.statut = Statut.EN_ATTENTE
        inscription.position = (liste_attente(seance).aggregate(m=Max("position"))["m"] or 0) + 1
        inscription.attente_depuis = timeutils.now()
    inscription.confirme_le = timeutils.now()
    inscription.confirme_par = agent
    inscription.place_reservee = False
    inscription.save()
    journal.noter(agent, C.INSCRIPTION, "inscription_confirmee",
                  f"Inscription confirmée ({inscription.get_statut_display().lower()}) — {libelle_seance(seance)}",
                  participant=inscription.participant, seance=seance)
    emails.confirmer_inscriptions(inscription.participant, [inscription])
    return inscription


# --- Séances passées (RG-17) ----------------------------------------------------------------------------


@transaction.atomic
def cloturer_seances_passees():
    """Vide les listes d'attente (et les inscriptions jamais confirmées) des séances passées, en journalisant.

    Les lignes déjà prises par un autre passage simultané sont laissées de côté (skip_locked) : chacune n'est
    retirée, et comptée au journal, qu'une fois."""
    maintenant = timeutils.now()
    heure = timeutils.local_now()
    restantes = (
        Inscription.objects.filter(statut__in=[Statut.EN_ATTENTE, Statut.A_CONFIRMER])
        .filter(Q(seance__date__lt=heure.date()) | Q(seance__date=heure.date(), seance__heure_fin__lte=heure.time()))
        .select_related("seance__activite", "participant")
        .select_for_update(skip_locked=True, of=("self",))
    )
    nombre = 0
    for inscription in restantes:
        if inscription.seance.fin > maintenant:
            continue
        journal.noter(None, C.SYSTEME, "attente_videe",
                      f"Séance passée : {inscription.get_statut_display().lower()} retiré(e) — "
                      f"{libelle_seance(inscription.seance)}",
                      participant=inscription.participant, seance=inscription.seance)
        inscription.delete()
        nombre += 1
    return nombre
