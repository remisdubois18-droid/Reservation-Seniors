"""Lien de pointage d'un intervenant extérieur (sans compte).

L'administration saisit le nom, l'e-mail et les activités de l'intervenant extérieur, et une date de fin. Il reçoit
un lien personnel qui ouvre seulement :
- la liste des séances du jour de ces activités ;
- pour une séance commencée et pas encore pointée, les prénoms et noms des inscrits, avec « Présent / Absent ».
Rien d'autre : ni fiches, ni coordonnées, ni autres jours, ni correction d'un pointage déjà validé (les agents
corrigent). Le lien ne fonctionne plus après sa date de fin, si l'intervenant est désactivé ou n'est plus marqué
« extérieur », si son adresse change, ou si l'administration le rend inutilisable.

Audit du 21 décembre 2026 :
- PUB-04 : la date de fin est au plus Parametres.lien_pointage_mois_max mois après l'envoi (4 par défaut, réglé par
  l'administrateur) ; DUREE_PROPOSEE_MOIS est proposé. Chaque envoi crée un nouveau jeton : le lien envoyé avant ne
  fonctionne plus. La dernière utilisation (ouverture d'une séance) est notée (Intervenant.lien_utilise_le). Un
  pointage fait avec le lien qui compte plus de la moitié d'absents est signalé au service par e-mail (file
  d'envoi), à l'adresse du service.
- PUB-05 : la base ne garde que le sel et l'empreinte du jeton (core/jetons.py) ; l'e-mail garde le repère du lien,
  remplacé au moment de l'envoi.
"""

from django.conf import settings
from django.db import transaction
from django.urls import reverse

from core import jetons, journal, timeutils
from core.journal import C
from core.models import EmailEnFile, FeuillePointage, Intervenant, Parametres, Seance
from core.services import emails, pointage
from core.services.emails_agents import LIEN

FORMAT_JETON = jetons.FORMAT_JETON
CODE_EMAIL = emails.CODE_LIEN_POINTAGE
CODE_ALERTE = emails.CODE_ALERTE_ABSENTS
# Durée proposée pour un nouveau lien (jamais plus que la durée maximale réglée).
DUREE_PROPOSEE_MOIS = 2
# La dernière utilisation est notée au plus une fois par période (une page ouverte, puis le pointage validé…).
PRECISION_UTILISATION_SECONDES = 300


class LienImpossible(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


# --- Durée du lien -----------------------------------------------------------------------------------------------


def date_fin_maximale(depuis=None, parametres=None):
    """Dernière date de fin possible pour un lien envoyé le jour `depuis` (aujourd'hui par défaut)."""
    mois = (parametres or Parametres.charger()).lien_pointage_mois_max
    return timeutils.ajouter_mois(depuis or timeutils.today(), mois)


def date_fin_proposee(parametres=None):
    parametres = parametres or Parametres.charger()
    return min(timeutils.ajouter_mois(timeutils.today(), DUREE_PROPOSEE_MOIS), date_fin_maximale(parametres=parametres))


def valable_jusquau(intervenant, parametres=None):
    """Dernier jour où le lien envoyé fonctionne : la date de fin choisie, jamais plus de la durée maximale après
    l'envoi (une durée maximale réduite vaut aussi pour les liens déjà envoyés). None : aucun lien envoyé."""
    if not intervenant.pointage_empreinte or not intervenant.lien_valable_jusqu_au or not intervenant.lien_envoye_le:
        return None
    envoye = intervenant.lien_envoye_le.astimezone(timeutils.PARIS).date()
    return min(intervenant.lien_valable_jusqu_au, date_fin_maximale(envoye, parametres))


def lien_utilisable(intervenant, parametres=None):
    fin = valable_jusquau(intervenant, parametres)
    return bool(intervenant.actif and intervenant.exterieur and fin and fin >= timeutils.today())


# --- Ouverture du lien -------------------------------------------------------------------------------------------


def adresse(jeton):
    return settings.SENIORS_SITE_URL + reverse("lien_pointage:accueil", args=[jeton])


def intervenant_du_jeton(jeton, noter_utilisation=False):
    """Intervenant extérieur actif dont le lien est encore valable, ou None. Avec `noter_utilisation` (ouverture d'une
    séance, pointage), note la date d'utilisation : la simple ouverture de l'adresse de l'e-mail ne compte pas, les
    logiciels de messagerie l'ouvrent parfois d'eux-mêmes."""
    if not jetons.bien_forme(jeton):
        return None
    intervenant = Intervenant.objects.filter(
        pointage_empreinte=jetons.empreinte(jeton), actif=True, exterieur=True
    ).first()
    if intervenant is None or not lien_utilisable(intervenant):
        return None
    maintenant = timeutils.now()
    if noter_utilisation and (intervenant.lien_utilise_le is None
            or (maintenant - intervenant.lien_utilise_le).total_seconds() >= PRECISION_UTILISATION_SECONDES):
        Intervenant.objects.filter(pk=intervenant.pk).update(lien_utilise_le=maintenant)
        intervenant.lien_utilise_le = maintenant
    return intervenant


def seances_du_jour(intervenant):
    return (
        Seance.objects.filter(
            date=timeutils.today(), statut=Seance.Statut.PREVUE,
            activite__in=intervenant.activites_pointees.filter(actif=True),
        )
        .select_related("activite__ensemble", "lieu")
        .order_by("heure_debut", "activite__nom")
    )


# --- Envoi ---------------------------------------------------------------------------------------------------------


@transaction.atomic
def envoyer(par, intervenant):
    """Crée un nouveau lien (celui envoyé avant ne fonctionne plus) et le met en file d'envoi à l'intervenant."""
    intervenant = Intervenant.objects.select_for_update().get(pk=intervenant.pk)
    activites = list(intervenant.activites_pointees.filter(actif=True).order_by("nom"))
    parametres = Parametres.charger()
    if not intervenant.exterieur or not intervenant.actif:
        raise LienImpossible("Le lien de pointage est réservé à un intervenant extérieur actif.")
    if not intervenant.email:
        raise LienImpossible("Indiquez d’abord son adresse e-mail.")
    if not activites:
        raise LienImpossible("Cochez d’abord au moins une activité qu’il pointe.")
    if not intervenant.lien_valable_jusqu_au or intervenant.lien_valable_jusqu_au < timeutils.today():
        raise LienImpossible("Indiquez d’abord une date de fin à venir.")
    maximum = date_fin_maximale(parametres=parametres)
    if intervenant.lien_valable_jusqu_au > maximum:
        raise LienImpossible(
            f"La date de fin dépasse la durée maximale du lien ({parametres.lien_pointage_mois_max} mois) : "
            f"choisissez le {maximum:%d/%m/%Y} au plus tard, enregistrez, puis envoyez le lien."
        )
    sel, empreinte = jetons.nouveau(jetons.POINTAGE)
    intervenant.pointage_sel, intervenant.pointage_empreinte = sel, empreinte
    intervenant.lien_envoye_le = timeutils.now()
    intervenant.lien_utilise_le = None
    intervenant.save(update_fields=["pointage_sel", "pointage_empreinte", "lien_envoye_le", "lien_utilise_le"])
    service = parametres.nom_service
    noms = ", ".join(a.nom for a in activites)
    jusqu_au = timeutils.date_longue(valable_jusquau(intervenant, parametres), annee=True)
    EmailEnFile.objects.create(
        code=CODE_EMAIL,
        destinataire=intervenant.email,
        sujet=emails.objet("Votre lien pour faire le pointage — {service}", {"service": service}),
        corps=(
            f"Bonjour {intervenant.nom},\n\n"
            f"Voici votre lien personnel pour faire le pointage de vos séances ({noms}) :\n{LIEN}\n\n"
            "Le jour de la séance, ouvrez ce lien : la liste des personnes inscrites s’affiche dès l’heure de début. "
            "Touchez « Présent » ou « Absent » pour chacune, puis « Valider ».\n"
            f"Ce lien est valable jusqu’au {jusqu_au}. Il est personnel : ne le transférez pas. Un lien reçu "
            "auparavant ne fonctionne plus.\n\n"
            f"{service}"
        ),
        lien_empreinte=empreinte,
        prochaine_tentative=timeutils.now(),
    )
    # Ni nom ni adresse dans le journal : l'intervenant est désigné par son identifiant, son nom est affiché à la
    # lecture tant que sa fiche existe (administration/views.py, journal_liste).
    journal.noter(par, C.COMPTE, "lien_pointage_envoye",
                  "Lien de pointage envoyé à un intervenant extérieur (nouveau lien)",
                  details={"intervenant": str(intervenant.uuid), "activites": [a.nom for a in activites],
                           "jusqu_au": intervenant.lien_valable_jusqu_au.isoformat()})
    return intervenant


def _intervenant_du_message(message):
    if not message.lien_empreinte:
        return None
    return Intervenant.objects.filter(pointage_empreinte=message.lien_empreinte).first()


def encore_utile(message):
    """L'e-mail du lien part seulement si ce lien est toujours celui de l'intervenant, utilisable, et à la même
    adresse. (Un e-mail sans empreinte date d'avant le passage aux empreintes : son lien est dans le texte.)"""
    if not message.lien_empreinte:
        return True
    intervenant = _intervenant_du_message(message)
    return bool(intervenant is not None and lien_utilisable(intervenant)
                and intervenant.email.lower() == message.destinataire.lower())


def adresse_pour_envoi(message):
    """Adresse du lien, refabriquée au moment de l'envoi (jamais enregistrée), ou None."""
    intervenant = _intervenant_du_message(message)
    if intervenant is None:
        return None
    jeton = jetons.jeton_verifie(intervenant.pointage_sel, intervenant.pointage_empreinte, jetons.POINTAGE)
    return adresse(jeton) if jeton else None


def rendre_inutilisable(par, intervenant, raison="à la demande de l’administration"):
    """Le lien envoyé ne fonctionne plus ; un nouveau sera créé au prochain envoi."""
    if not intervenant.pointage_empreinte:
        return
    Intervenant.objects.filter(pk=intervenant.pk).update(pointage_sel=None, pointage_empreinte=None)
    intervenant.pointage_sel = intervenant.pointage_empreinte = None
    journal.noter(par, C.COMPTE, "lien_pointage_revoque",
                  f"Lien de pointage d’un intervenant extérieur rendu inutilisable ({raison})",
                  details={"intervenant": str(intervenant.uuid)})


# --- Pointage ------------------------------------------------------------------------------------------------------


def pointer(intervenant, seance, presences):
    """Valide le pointage au nom de l'intervenant (lève pointage.ErreurPointage si c'est impossible)."""
    if seance not in seances_du_jour(intervenant):
        raise pointage.ErreurPointage("hors_lien", "Cette séance ne fait pas partie de vos séances du jour.")
    feuille = pointage.valider(None, seance, presences, source=FeuillePointage.Source.LIEN, intervenant=intervenant)
    alerter_si_absents(intervenant, seance, feuille)
    return feuille


def alerter_si_absents(intervenant, seance, feuille):
    """Plus de la moitié d'absents dans un pointage fait avec le lien : le service est prévenu par e-mail (file
    d'envoi), à l'adresse du service, pour vérifier ce pointage. Sans adresse du service, la trace reste au journal.
    Aucun nom de participant dans l'e-mail. Renvoie l'EmailEnFile, ou None."""
    total = feuille.lignes.count()
    absents = feuille.lignes.filter(present=False).count()
    if not total or absents * 2 <= total:
        return None
    parametres = Parametres.charger()
    quand = f"{timeutils.date_longue(seance.date)} à {timeutils.heure_courte(seance.heure_debut)}"
    resume = f"{absents} absent{'s' if absents > 1 else ''} sur {total}"
    journal.noter(None, C.POINTAGE, "pointage_lien_absents",
                  f"Pointage par lien avec plus de la moitié d’absents ({resume})", seance=seance,
                  details={"intervenant": str(intervenant.uuid), "absents": absents, "pointes": total})
    if not parametres.adresse_service:
        return None
    lien = settings.SENIORS_SITE_URL + reverse("accueil:pointage", args=[seance.uuid])
    return EmailEnFile.objects.create(
        code=CODE_ALERTE,
        destinataire=parametres.adresse_service,
        seance=seance,
        sujet=" ".join(f"Pointage à vérifier : {seance.activite.nom}, {quand}".split())[:250],
        corps=(
            "Bonjour,\n\n"
            f"Le pointage de la séance « {seance.activite.nom} » du {quand} a été validé avec le lien de pointage "
            f"de l’intervenant extérieur {intervenant.nom} : {resume}.\n"
            "C’est plus de la moitié : vérifiez ce pointage avec l’intervenant et corrigez-le si besoin :\n"
            f"{lien}\n\n"
            f"— {parametres.nom_service}\n"
            "(E-mail envoyé à l’adresse du service, réglée dans « Régler les paramètres ».)"
        ),
        prochaine_tentative=timeutils.now(),
    )
