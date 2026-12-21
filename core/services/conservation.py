"""Durées de conservation (RG-27).

Données des participants : 24 mois par défaut, durée fixée par le délégué à la protection des données (tableau de
gestion des archives, DUA 841/16 « services aux personnes âgées, repas et animations diverses »), réglable dans les
paramètres. La limite est la date du jour moins cette durée. Chaque nuit (commande taches_quotidiennes) :

1. Séances dont la date est avant la limite : la séance garde seulement ses nombres d'inscrits, de présents et
   d'absents (statistiques). Tout ce qui relie une personne à la séance est supprimé : inscriptions, lignes et
   corrections du pointage, pointages envoyés hors connexion, e-mails, « À contacter », e-mails automatiques déjà
   traités. Le motif d'annulation de la séance est effacé. Les lignes du journal sur la séance ne désignent plus
   personne et perdent leurs détails.
2. Séries « chaque semaine » terminées avant la limite ; adhésions des années terminées avant la limite.
3. E-mails, « À contacter » et demandes sur les données créés avant la limite ; lignes du journal sur une
   personne, plus anciennes que la limite : la personne et les détails sont retirés, la ligne reste.
4. Fiches créées et modifiées avant la limite, sans inscription, pointage, série ni adhésion depuis : supprimées.

Durées renseignées par le délégué à la protection des données (écran « Régler la conservation des données »), sans
valeur par défaut : tant que l'une est vide, rien de ce qu'elle concerne n'est supprimé (`reglages_manquants` donne
la liste, affichée aux seuls comptes qui ont le droit « Données personnelles »).
5. Journal des actions (agents et système) et journal des consultations : lignes plus anciennes que leur durée
   supprimées.
6. Comptes des collègues désactivés depuis plus que leur durée : supprimés. Leur nom reste dans le journal (nom de
   l'auteur figé à chaque ligne ; nom du compte visé recopié à la suppression).
7. Intervenants extérieurs désactivés depuis plus que leur durée, sans séance à venir et intervenant par défaut
   d'aucune activité active : supprimés (les séances passées n'affichent plus leur nom).

`bilan()` compte ce qui serait traité, sans rien modifier (page des paramètres, commande purger_donnees --essai).
"""

import calendar
import datetime as dt

from django.db import transaction
from django.db.models import Exists, OuterRef

from core import journal, timeutils
from core.journal import C
from core.models import (
    AContacter,
    Activite,
    Adhesion,
    Agent,
    Consultation,
    CorrectionPointage,
    DemandeDonnees,
    EmailEnFile,
    EnvoiAutomatique,
    EnvoiHorsConnexion,
    Evenement,
    Inscription,
    Intervenant,
    LignePointage,
    Parametres,
    Participant,
    Seance,
    SerieInscriptions,
)


def mois_avant(jour, mois):
    """Même jour, `mois` mois plus tôt (dernier jour du mois s'il est plus court : 31 mars − 1 mois = 28 février)."""
    annee, rang = divmod(jour.year * 12 + (jour.month - 1) - mois, 12)
    return dt.date(annee, rang + 1, min(jour.day, calendar.monthrange(annee, rang + 1)[1]))


def _debut_du_jour(jour):
    return timeutils.aware(dt.datetime.combine(jour, dt.time(0, 0)))


def limite(jour=None, parametres=None):
    """Premier jour gardé : les séances datées d'avant perdent les noms des personnes."""
    parametres = parametres or Parametres.charger()
    return mois_avant(jour or timeutils.today(), parametres.conservation_participants_mois)


def _seances_a_traiter(premier_jour_garde):
    return Seance.objects.filter(date__lt=premier_jour_garde, anonymisee_le__isnull=True)


def _fiches_a_supprimer(premier_jour_garde):
    """Fiches sans rien de gardé : ni inscription, pointage ou série à partir de la limite, ni adhésion d'une année
    qui finit après la limite. Créées et modifiées avant la limite (une fiche toute neuve n'a encore rien)."""
    instant = _debut_du_jour(premier_jour_garde)
    personne = OuterRef("pk")
    return (
        Participant.objects.filter(cree_le__lt=instant, modifie_le__lt=instant)
        .exclude(Exists(Inscription.objects.filter(participant=personne, seance__date__gte=premier_jour_garde)))
        .exclude(Exists(LignePointage.objects.filter(participant=personne,
                                                     feuille__seance__date__gte=premier_jour_garde)))
        .exclude(Exists(SerieInscriptions.objects.filter(participant=personne, date_fin__gte=premier_jour_garde)))
        .exclude(Exists(Adhesion.objects.filter(participant=personne, annee__gte=premier_jour_garde.year)))
        # Demande sur ses données encore en attente : la fiche attend son traitement (export, anonymisation…).
        .exclude(Exists(DemandeDonnees.objects.filter(participant=personne, traitee_le__isnull=True)))
    )


def _avant(jour, mois):
    """Début du jour `mois` mois avant `jour` (None si la durée n'est pas réglée)."""
    return _debut_du_jour(mois_avant(jour, mois)) if mois else None


def _comptes_a_supprimer(jour, parametres):
    instant = _avant(jour, parametres.conservation_comptes_desactives_mois)
    if instant is None:
        return Agent.objects.none()
    # Une désactivation ou une réactivation notée au journal depuis la limite (une version antérieure remise en
    # service ne date pas la désactivation) : le compte est gardé.
    recente = Evenement.objects.filter(cible_agent=OuterRef("pk"), action__in=("compte_active", "compte_desactive"),
                                       le__gte=instant)
    return Agent.objects.filter(is_active=False, desactive_le__lt=instant).exclude(Exists(recente))


def _intervenants_a_supprimer(jour, parametres):
    instant = _avant(jour, parametres.conservation_intervenants_inactifs_mois)
    if instant is None:
        return Intervenant.objects.none()
    return Intervenant.objects.filter(actif=False, desactive_le__lt=instant).exclude(
        Exists(Seance.objects.filter(intervenant=OuterRef("pk"), date__gte=jour))
    ).exclude(Exists(Activite.objects.filter(intervenant_defaut=OuterRef("pk"), actif=True)))


def _plus_ancien(modele, jour, mois):
    instant = _avant(jour, mois)
    return modele.objects.none() if instant is None else modele.objects.filter(le__lt=instant)


# Durées sans valeur par défaut, à renseigner par le délégué à la protection des données.
REGLAGES_DU_DPO = (
    ("conservation_participants_minimum_mois", "le minimum de la durée de conservation des participants"),
    ("conservation_journal_mois", "le journal des actions"),
    ("conservation_consultations_mois", "le journal des consultations"),
    ("conservation_comptes_desactives_mois", "les comptes désactivés"),
    ("conservation_intervenants_inactifs_mois", "les intervenants désactivés"),
)


def reglages_manquants(parametres=None):
    """Libellés des durées pas encore renseignées par le délégué à la protection des données."""
    parametres = parametres or Parametres.charger()
    return [libelle for champ, libelle in REGLAGES_DU_DPO if not getattr(parametres, champ)]


def bilan(jour=None, parametres=None):
    """Ce que le prochain passage traiterait, sans rien modifier. `parametres` : réglages proposés (non
    enregistrés), pour la confirmation avant d'enregistrer une durée plus courte."""
    jour = jour or timeutils.today()
    parametres = parametres or Parametres.charger()
    premier_jour_garde = limite(jour, parametres)
    return {
        "limite": premier_jour_garde,
        "seances": _seances_a_traiter(premier_jour_garde).count(),
        "adhesions": Adhesion.objects.filter(annee__lt=premier_jour_garde.year).count(),
        "fiches": _fiches_a_supprimer(premier_jour_garde).count(),
        "journal": _plus_ancien(Evenement, jour, parametres.conservation_journal_mois).count(),
        "consultations": _plus_ancien(Consultation, jour, parametres.conservation_consultations_mois).count(),
        "comptes": _comptes_a_supprimer(jour, parametres).count(),
        "intervenants": _intervenants_a_supprimer(jour, parametres).count(),
    }


@transaction.atomic
def anonymiser_seance(seance, maintenant=None):
    """Garde les nombres de la séance et supprime tout ce qui y relie une personne. Irréversible."""
    seance = Seance.objects.select_for_update().get(pk=seance.pk)
    if seance.anonymisee_le is not None:
        return None
    lignes = LignePointage.objects.filter(feuille__seance=seance)
    seance.inscrits_anonymes = seance.inscriptions.filter(statut=Inscription.Statut.INSCRIT).count()
    seance.presents_anonymes = lignes.filter(present=True).count()
    seance.absents_anonymes = lignes.filter(present=False).count()
    compte = {"inscriptions": seance.inscriptions.count(), "pointages": lignes.count()}
    CorrectionPointage.objects.filter(feuille__seance=seance).delete()
    lignes.delete()
    EnvoiHorsConnexion.objects.filter(seance=seance).delete()
    EnvoiAutomatique.objects.filter(seance=seance).delete()
    AContacter.objects.filter(seance=seance).delete()
    EmailEnFile.objects.filter(seance=seance).delete()
    seance.inscriptions.all().delete()
    Evenement.objects.filter(seance=seance).update(participant=None, details={})
    # Motif d'annulation : texte libre (souvent la maladie de l'intervenant), effacé lui aussi (RGP-01).
    seance.motif_annulation = ""
    seance.anonymisee_le = maintenant or timeutils.now()
    seance.save(update_fields=["anonymisee_le", "inscrits_anonymes", "presents_anonymes", "absents_anonymes",
                               "motif_annulation"])
    return compte


def appliquer(jour=None):
    """Passage de la nuit : applique les durées de conservation ; renvoie un rapport (dict)."""
    jour = jour or timeutils.today()
    parametres = Parametres.charger()
    premier_jour_garde = limite(jour, parametres)
    instant = _debut_du_jour(premier_jour_garde)
    maintenant = timeutils.now()
    rapport = {
        "duree_mois": parametres.conservation_participants_mois, "limite": premier_jour_garde.isoformat(),
        "seances": 0, "inscriptions": 0, "pointages": 0, "adhesions": 0, "emails": 0, "a_contacter": 0,
        "fiches": 0, "demandes": 0, "journal_sans_personne": 0, "journal_supprime": 0,
        "consultations_supprimees": 0, "comptes": 0, "intervenants": 0,
    }
    for seance in _seances_a_traiter(premier_jour_garde).order_by("date", "id").iterator():
        compte = anonymiser_seance(seance, maintenant)
        if compte is not None:
            rapport["seances"] += 1
            rapport["inscriptions"] += compte["inscriptions"]
            rapport["pointages"] += compte["pointages"]
    with transaction.atomic():
        SerieInscriptions.objects.filter(date_fin__lt=premier_jour_garde).delete()
        rapport["adhesions"] = _supprimer(Adhesion.objects.filter(annee__lt=premier_jour_garde.year))
        rapport["emails"] = _supprimer(EmailEnFile.objects.filter(cree_le__lt=instant))
        rapport["a_contacter"] = _supprimer(AContacter.objects.filter(cree_le__lt=instant))
        # Une demande encore en attente est gardée jusqu'à son traitement, quelle que soit la durée réglée.
        rapport["demandes"] = _supprimer(DemandeDonnees.objects.filter(recue_le__lt=instant,
                                                                       traitee_le__isnull=False))
        rapport["journal_sans_personne"] = Evenement.objects.filter(
            participant__isnull=False, le__lt=instant
        ).update(participant=None, details={})
        fiches = list(_fiches_a_supprimer(premier_jour_garde).values_list("pk", flat=True))
        if fiches:
            rapport["journal_sans_personne"] += Evenement.objects.filter(participant__in=fiches).update(
                participant=None, details={}
            )
            EmailEnFile.objects.filter(participant__in=fiches).delete()
            Participant.objects.filter(pk__in=fiches).delete()
        rapport["fiches"] = len(fiches)
    rapport["journal_supprime"] = _supprimer(_plus_ancien(Evenement, jour, parametres.conservation_journal_mois))
    rapport["consultations_supprimees"] = _supprimer(
        _plus_ancien(Consultation, jour, parametres.conservation_consultations_mois)
    )
    rapport["comptes"] = supprimer_comptes(_comptes_a_supprimer(jour, parametres))
    rapport["intervenants"] = _supprimer(_intervenants_a_supprimer(jour, parametres))
    if any(rapport[cle] for cle in ("seances", "adhesions", "emails", "a_contacter", "fiches", "demandes",
                                    "journal_sans_personne", "journal_supprime", "consultations_supprimees",
                                    "comptes", "intervenants")):
        journal.noter(None, C.RGPD, "conservation", resume(rapport), details=rapport)
    return rapport


@transaction.atomic
def supprimer_comptes(comptes):
    """Supprime ces comptes ; le journal garde leur nom (auteur : agent_libelle, déjà figé ; compte visé : recopié
    ici dans cible_libelle). Renvoie le nombre de comptes supprimés."""
    nombre = 0
    for agent in comptes.select_for_update():
        Evenement.objects.filter(cible_agent=agent).update(cible_libelle=agent.nom_complet)
        agent.delete()
        nombre += 1
    return nombre


def _supprimer(lignes):
    """Supprime et renvoie le nombre de lignes du modèle lui-même (sans les liens supprimés avec, comme les
    formules d'une adhésion)."""
    _, par_modele = lignes.delete()
    return par_modele.get(lignes.model._meta.label, 0)


def resume(rapport):
    """Une phrase pour le journal et la sortie de la commande."""
    morceaux = [
        f"{rapport['seances']} séance(s) sans les noms (gardées : nombres d’inscrits, de présents et d’absents)",
        f"{rapport['fiches']} fiche(s) supprimée(s)",
        f"{rapport['adhesions']} adhésion(s) supprimée(s)",
        f"{rapport['emails']} e-mail(s) supprimé(s)",
    ]
    if rapport["journal_supprime"]:
        morceaux.append(f"{rapport['journal_supprime']} ligne(s) de journal supprimée(s)")
    if rapport.get("consultations_supprimees"):
        morceaux.append(f"{rapport['consultations_supprimees']} consultation(s) supprimée(s) du journal")
    if rapport.get("comptes"):
        morceaux.append(f"{rapport['comptes']} compte(s) désactivé(s) supprimé(s)")
    if rapport.get("intervenants"):
        morceaux.append(f"{rapport['intervenants']} intervenant(s) désactivé(s) supprimé(s)")
    return (f"Conservation ({rapport['duree_mois']} mois, données d’avant le "
            f"{dt.date.fromisoformat(rapport['limite']):%d/%m/%Y}) : " + ", ".join(morceaux))
