"""Fin d'année et conservation des données (RG-25 à RG-27).

- RG-26 : au 1er janvier (tâche planifiée), les fiches non renouvelées sont désactivées, leurs inscriptions futures
  sont annulées (places libérées, la liste d'attente avance) ; elles restent consultables en lecture seule. Rapport
  dans le journal. La tâche est rattrapable : si le serveur était arrêté le 1er janvier, elle s'exécute au premier
  passage suivant, une seule fois par année.
- RG-27 : suppression / anonymisation après les durées de conservation, INACTIVE tant que les durées ne sont pas
  renseignées dans les paramètres (à fixer avec le délégué à la protection des données).
"""

import datetime as dt

from django.db import transaction

from core import journal, timeutils
from core.journal import C
from core.models import Adhesion, Evenement, Inscription, Parametres, Participant
from core.services import inscriptions as regles
from core.services import rgpd


def bascule_due(jour=None):
    jour = jour or timeutils.today()
    derniere = Parametres.charger().derniere_bascule_annuelle
    return derniere is None or derniere < jour.year


def premiere_execution_marquee():
    """À l'installation : l'année en cours est considérée comme déjà basculée (rien à désactiver)."""
    parametres = Parametres.charger()
    if parametres.derniere_bascule_annuelle is None:
        parametres.derniere_bascule_annuelle = timeutils.today().year
        parametres.save(update_fields=["derniere_bascule_annuelle"])
        return True
    return False


@transaction.atomic
def bascule_annuelle(jour=None, forcer=False):
    """Désactive les fiches sans adhésion pour l'année ; renvoie un rapport (dict) ou None si rien à faire."""
    jour = jour or timeutils.today()
    annee = jour.year
    parametres = Parametres.objects.select_for_update().get(pk=1)
    derniere = parametres.derniere_bascule_annuelle
    if not forcer and derniere is not None and derniere >= annee:
        return None
    a_garder = Adhesion.objects.filter(annee=annee).exclude(statut=Adhesion.Statut.DESACTIVEE).values("participant")
    a_desactiver = Participant.objects.filter(actif=True, anonymise_le__isnull=True).exclude(pk__in=a_garder)
    maintenant = timeutils.now()
    fiches = inscriptions_annulees = 0
    for participant in a_desactiver:
        futures = participant.inscriptions.exclude(statut=Inscription.Statut.RETIRE).filter(seance__date__gte=jour)
        for inscription in futures.select_related("seance"):
            if inscription.seance.est_commencee(maintenant):
                continue
            regles.retirer(None, inscription, justifie=True, motif="Adhésion non renouvelée")
            inscriptions_annulees += 1
        participant.actif = False
        participant.desactive_le = maintenant
        participant.save(update_fields=["actif", "desactive_le"])
        Adhesion.objects.filter(participant=participant, annee__lt=annee, statut=Adhesion.Statut.ACTIVE).update(
            statut=Adhesion.Statut.DESACTIVEE
        )
        journal.noter(None, C.SYSTEME, "fiche_desactivee", f"Fiche désactivée au 1er janvier {annee} (non renouvelée)",
                      participant=participant)
        fiches += 1
    parametres.derniere_bascule_annuelle = annee
    parametres.save(update_fields=["derniere_bascule_annuelle"])
    rapport = {"annee": annee, "fiches_desactivees": fiches, "inscriptions_annulees": inscriptions_annulees}
    journal.noter(None, C.SYSTEME, "bascule_annuelle",
                  f"Bascule annuelle {annee} : {fiches} fiche(s) désactivée(s), {inscriptions_annulees} inscription(s) "
                  f"future(s) annulée(s)", details=rapport)
    return rapport


def _mois_avant(jour, mois):
    annee, rang = divmod(jour.year * 12 + (jour.month - 1) - mois, 12)
    return dt.date(annee, rang + 1, min(jour.day, 28))


def purger(jour=None):
    """RG-27 : anonymise les fiches désactivées et supprime le journal au-delà des durées. Rien si non réglé."""
    jour = jour or timeutils.today()
    parametres = Parametres.charger()
    rapport = {"actif": False, "fiches_anonymisees": 0, "evenements_supprimes": 0}
    if parametres.conservation_fiches_mois:
        rapport["actif"] = True
        limite = timeutils.aware(dt.datetime.combine(_mois_avant(jour, parametres.conservation_fiches_mois),
                                                     dt.time(0, 0)))
        for participant in Participant.objects.filter(actif=False, anonymise_le__isnull=True, desactive_le__lt=limite):
            rgpd.anonymiser(None, participant, motif="Durée de conservation dépassée")
            rapport["fiches_anonymisees"] += 1
    if parametres.conservation_journal_mois:
        rapport["actif"] = True
        limite = timeutils.aware(dt.datetime.combine(_mois_avant(jour, parametres.conservation_journal_mois),
                                                     dt.time(0, 0)))
        rapport["evenements_supprimes"], _ = Evenement.objects.filter(le__lt=limite).delete()
    if rapport["actif"]:
        journal.noter(None, C.RGPD, "purge",
                      f"Purge : {rapport['fiches_anonymisees']} fiche(s) anonymisée(s), "
                      f"{rapport['evenements_supprimes']} ligne(s) de journal supprimée(s)", details=rapport)
    return rapport
