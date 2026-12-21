"""Lien de pointage d'un intervenant extérieur (sans compte).

L'administration saisit le nom, l'e-mail et les activités de l'intervenant extérieur, et une date de fin. Il reçoit
un lien personnel (jeton aléatoire de 256 bits) qui ouvre seulement :
- la liste des séances du jour de ces activités ;
- pour une séance commencée et pas encore pointée, les prénoms et noms des inscrits, avec « Présent / Absent ».
Rien d'autre : ni fiches, ni coordonnées, ni autres jours, ni correction d'un pointage déjà validé (les agents
corrigent). Le lien ne fonctionne plus après sa date de fin, si l'intervenant est désactivé ou n'est plus marqué
« extérieur », si son adresse change, ou si l'administration le rend inutilisable.
"""

import re
import secrets

from django.conf import settings
from django.db import transaction
from django.urls import reverse

from core import journal, timeutils
from core.journal import C
from core.models import EmailEnFile, FeuillePointage, Intervenant, Parametres, Seance
from core.services import emails, pointage

FORMAT_JETON = re.compile(r"[A-Za-z0-9_-]{40,64}")


class LienImpossible(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


def intervenant_du_jeton(jeton):
    """Intervenant extérieur actif dont le lien est encore valable, ou None."""
    if not jeton or not FORMAT_JETON.fullmatch(jeton):
        return None
    return Intervenant.objects.filter(
        jeton_pointage=jeton, actif=True, exterieur=True, lien_valable_jusqu_au__gte=timeutils.today()
    ).first()


def seances_du_jour(intervenant):
    return (
        Seance.objects.filter(
            date=timeutils.today(), statut=Seance.Statut.PREVUE,
            activite__in=intervenant.activites_pointees.filter(actif=True),
        )
        .select_related("activite__ensemble", "lieu")
        .order_by("heure_debut", "activite__nom")
    )


def adresse(intervenant):
    return settings.SENIORS_SITE_URL + reverse("lien_pointage:accueil", args=[intervenant.jeton_pointage])


def lien_utilisable(intervenant):
    return bool(
        intervenant.jeton_pointage and intervenant.actif and intervenant.exterieur
        and intervenant.lien_valable_jusqu_au and intervenant.lien_valable_jusqu_au >= timeutils.today()
    )


@transaction.atomic
def envoyer(par, intervenant):
    """Crée le lien s'il n'existe pas (sinon renvoie le même) et le met en file d'envoi à l'intervenant."""
    intervenant = Intervenant.objects.select_for_update().get(pk=intervenant.pk)
    activites = list(intervenant.activites_pointees.filter(actif=True).order_by("nom"))
    if not intervenant.exterieur or not intervenant.actif:
        raise LienImpossible("Le lien de pointage est réservé à un intervenant extérieur actif.")
    if not intervenant.email:
        raise LienImpossible("Indiquez d’abord son adresse e-mail.")
    if not activites:
        raise LienImpossible("Cochez d’abord au moins une activité qu’il pointe.")
    if not intervenant.lien_valable_jusqu_au or intervenant.lien_valable_jusqu_au < timeutils.today():
        raise LienImpossible("Indiquez d’abord une date de fin à venir.")
    if not intervenant.jeton_pointage:
        intervenant.jeton_pointage = secrets.token_urlsafe(32)
    intervenant.lien_envoye_le = timeutils.now()
    intervenant.save(update_fields=["jeton_pointage", "lien_envoye_le"])
    service = Parametres.charger().nom_service
    noms = ", ".join(a.nom for a in activites)
    jusqu_au = timeutils.date_longue(intervenant.lien_valable_jusqu_au, annee=True)
    EmailEnFile.objects.create(
        code="lien_pointage",
        destinataire=intervenant.email,
        sujet=emails.objet("Votre lien pour faire le pointage — {service}", {"service": service}),
        corps=(
            f"Bonjour {intervenant.nom},\n\n"
            f"Voici votre lien personnel pour faire le pointage de vos séances ({noms}) :\n{adresse(intervenant)}\n\n"
            "Le jour de la séance, ouvrez ce lien : la liste des personnes inscrites s’affiche dès l’heure de début. "
            "Touchez « Présent » ou « Absent » pour chacune, puis « Valider ».\n"
            f"Ce lien est valable jusqu’au {jusqu_au}. Il est personnel : ne le transférez pas.\n\n"
            f"{service}"
        ),
        prochaine_tentative=timeutils.now(),
    )
    # Ni nom ni adresse dans le journal : l'intervenant est désigné par son identifiant, son nom est affiché à la
    # lecture tant que sa fiche existe (administration/views.py, journal_liste).
    journal.noter(par, C.COMPTE, "lien_pointage_envoye", "Lien de pointage envoyé à un intervenant extérieur",
                  details={"intervenant": str(intervenant.uuid), "activites": [a.nom for a in activites],
                           "jusqu_au": intervenant.lien_valable_jusqu_au.isoformat()})
    return intervenant


def rendre_inutilisable(par, intervenant, raison="à la demande de l’administration"):
    """Le lien envoyé ne fonctionne plus ; un nouveau sera créé au prochain envoi."""
    if not intervenant.jeton_pointage:
        return
    Intervenant.objects.filter(pk=intervenant.pk).update(jeton_pointage=None)
    intervenant.jeton_pointage = None
    journal.noter(par, C.COMPTE, "lien_pointage_revoque",
                  f"Lien de pointage d’un intervenant extérieur rendu inutilisable ({raison})",
                  details={"intervenant": str(intervenant.uuid)})


def pointer(intervenant, seance, presences):
    """Valide le pointage au nom de l'intervenant (lève pointage.ErreurPointage si c'est impossible)."""
    if seance not in seances_du_jour(intervenant):
        raise pointage.ErreurPointage("hors_lien", "Cette séance ne fait pas partie de vos séances du jour.")
    feuille = pointage.valider(None, seance, presences, source=FeuillePointage.Source.LIEN, intervenant=intervenant)
    return feuille

