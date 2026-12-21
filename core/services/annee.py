"""Fin d'année (RG-25, RG-26).

- RG-26 : au 1er janvier (tâche planifiée), les fiches non renouvelées sont désactivées, leurs inscriptions futures
  sont annulées (places libérées, la liste d'attente avance) ; elles restent consultables en lecture seule. Rapport
  dans le journal. La tâche est rattrapable : si le serveur était arrêté le 1er janvier, elle s'exécute au premier
  passage suivant, une seule fois par année.
- Rappel du renouvellement (UTI-01) : de l'ouverture du renouvellement au 31 décembre, l'Accueil et « Je veux… »
  affichent le nombre de fiches à traiter ; à la date réglée dans les paramètres (20 décembre par défaut), les tâches
  de la nuit mettent en file un e-mail de rappel, une seule fois par an, vers les destinataires choisis.
La conservation des données (RG-27) est dans core/services/conservation.py.
"""

import calendar
import datetime as dt

from django.conf import settings
from django.db import transaction
from django.urls import reverse

from core import journal, timeutils
from core.journal import C
from core.models import Adhesion, Agent, EmailEnFile, Inscription, Parametres, Participant
from core.services import inscriptions as regles

CODE_RAPPEL = "rappel_renouvellement"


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



# --- Rappel du renouvellement (UTI-01) ------------------------------------------------------------------------


def fiches_a_renouveler(annee_suivante):
    """Fiches actives qui seront désactivées au 1er janvier de `annee_suivante` si rien n'est fait (même règle que
    bascule_annuelle)."""
    a_garder = (Adhesion.objects.filter(annee=annee_suivante).exclude(statut=Adhesion.Statut.DESACTIVEE)
                .values("participant"))
    return Participant.objects.filter(actif=True, anonymise_le__isnull=True).exclude(pk__in=a_garder)


def date_rappel(annee, parametres=None):
    p = parametres or Parametres.charger()
    jour = min(p.rappel_renouvellement_jour, calendar.monthrange(annee, p.rappel_renouvellement_mois)[1])
    return dt.date(annee, p.rappel_renouvellement_mois, jour)


def bandeau(droits, jour=None):
    """Nombre de fiches à traiter avant le 1er janvier, pour le bandeau de l'Accueil et de « Je veux… » ; 0 en dehors
    de la période (de l'ouverture du renouvellement au 31 décembre) ou pour qui ne peut pas renouveler."""
    from core.services import participants as services_participants

    if not droits.peut_preparer_renouvellement():
        return 0
    jour = jour or timeutils.today()
    if not services_participants.renouvellement_ouvert(jour):
        return 0
    return fiches_a_renouveler(jour.year + 1).count()


def destinataires_rappel(parametres):
    """Adresses du rappel selon le réglage : les comptes actifs qui peuvent préparer le renouvellement, l'adresse
    générique du service, les deux ou personne."""
    from core.permissions import Droits

    choix = parametres.rappel_renouvellement_destinataires
    Choix = Parametres.DestinatairesRappel
    adresses = []
    if choix in (Choix.COMPTES, Choix.LES_DEUX):
        for agent in Agent.objects.filter(is_active=True).order_by("email"):
            if Droits(agent).peut_preparer_renouvellement():
                adresses.append(agent.email.lower())
    if choix in (Choix.SERVICE, Choix.LES_DEUX) and parametres.adresse_service:
        adresses.append(parametres.adresse_service.lower())
    return list(dict.fromkeys(adresses))


def texte_rappel(nombre, annee_suivante, parametres):
    lien = settings.SENIORS_SITE_URL + reverse("participants:renouvellement")
    pluriel = "s" if nombre > 1 else ""
    sujet = (f"Renouvellement {annee_suivante} : {nombre} fiche{pluriel} à traiter avant le 1er janvier")
    corps = (
        "Bonjour,\n\n"
        f"{nombre} fiche{pluriel} de participant{pluriel} n’{'ont' if nombre > 1 else 'a'} pas encore été "
        f"renouvelée{pluriel} pour {annee_suivante}.\n\n"
        f"Le 1er janvier {annee_suivante}, l’application désactivera les fiches non renouvelées et annulera leurs "
        "inscriptions à venir ; les places libérées iront aux listes d’attente.\n\n"
        f"Pour renouveler, ouvrez « Préparer le renouvellement de fin d’année » :\n{lien}\n\n"
        f"— {parametres.nom_service}\n"
        "(E-mail envoyé une fois par an. La date et les destinataires se règlent dans « Régler les paramètres ».)"
    )
    return sujet, corps


@transaction.atomic
def preparer_rappel_renouvellement(jour=None):
    """Tâches de la nuit : met en file l'e-mail de rappel si sa date est passée, avant le 1er janvier, une seule fois
    par an. Renvoie le nombre d'e-mails mis en file, ou None si rien n'était à faire ce jour-là."""
    jour = jour or timeutils.today()
    parametres = Parametres.objects.select_for_update().get(pk=1)
    annee = jour.year
    if parametres.dernier_rappel_renouvellement is not None and parametres.dernier_rappel_renouvellement >= annee:
        return None
    if jour < date_rappel(annee, parametres):
        return None
    parametres.dernier_rappel_renouvellement = annee
    parametres.save(update_fields=["dernier_rappel_renouvellement"])
    nombre = fiches_a_renouveler(annee + 1).count()
    if parametres.rappel_renouvellement_destinataires == Parametres.DestinatairesRappel.AUCUN:
        return 0
    if nombre == 0:
        journal.noter(None, C.SYSTEME, "rappel_renouvellement",
                      f"Rappel du renouvellement {annee + 1} : aucune fiche à traiter, pas d’e-mail")
        return 0
    adresses = destinataires_rappel(parametres)
    sujet, corps = texte_rappel(nombre, annee + 1, parametres)
    maintenant = timeutils.now()
    for adresse in adresses:
        EmailEnFile.objects.create(code=CODE_RAPPEL, destinataire=adresse, sujet=sujet, corps=corps,
                                   prochaine_tentative=maintenant)
    journal.noter(None, C.SYSTEME, "rappel_renouvellement",
                  f"Rappel du renouvellement {annee + 1} : {nombre} fiche(s) à traiter, e-mail mis en file pour "
                  f"{len(adresses)} destinataire(s)",
                  details={"fiches": nombre, "destinataires": len(adresses)})
    return len(adresses)
