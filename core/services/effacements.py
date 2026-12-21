"""Liste des effacements gardée hors de la base (copie de sécurité restaurée : RGP-12).

Une fiche anonymisée à la demande de la personne (core/services/rgpd.py) reviendrait avec la restauration d'une copie
de sécurité faite avant l'anonymisation. Son identifiant (uuid, rien d'autre) est donc aussi écrit dans un fichier
sur le serveur (réglage SENIORS_FICHIER_EFFACEMENTS), que la restauration ne touche pas. À la fin de
scripts/restore.sh, la commande `reappliquer_effacements` refait l'anonymisation de chaque fiche de la liste qui est
revenue en clair.

- `noter(uuids)` : ajoute des identifiants (après l'enregistrement en base, jamais avant : une anonymisation
  annulée ne doit pas être refaite plus tard).
- `rattraper()` : chaque nuit, ajoute les fiches anonymisées en base qui manqueraient au fichier (écriture
  impossible au moment de l’anonymisation, fiches anonymisées avant que cette liste existe).
- `rejouer()` : refait les anonymisations de la liste ; sert après une restauration, quelle qu'en soit la manière.

Le fichier ne contient que des identifiants techniques aléatoires : il ne permet pas, seul, de retrouver une
personne. Une ligne par identifiant ; les lignes illisibles sont ignorées.
"""

import logging
import os
import uuid as uuid_module
from pathlib import Path

from django.conf import settings
from django.db import transaction

logger = logging.getLogger(__name__)

MOTIF_REJEU = "Effacement refait après la restauration d’une copie de sécurité"


def fichier():
    return Path(settings.SENIORS_FICHIER_EFFACEMENTS)


def lire(chemin=None):
    """Identifiants de la liste (ensemble de chaînes uuid). Fichier absent : liste vide."""
    chemin = Path(chemin) if chemin else fichier()
    try:
        lignes = chemin.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return set()
    identifiants = set()
    for ligne in lignes:
        try:
            identifiants.add(str(uuid_module.UUID(ligne.strip())))
        except ValueError:
            continue
    return identifiants


def noter(uuids, chemin=None):
    """Ajoute ces identifiants à la liste (ceux qui y sont déjà sont ignorés). Renvoie le nombre ajouté.
    Lève OSError si le fichier ne peut pas être écrit."""
    chemin = Path(chemin) if chemin else fichier()
    nouveaux = sorted({str(u) for u in uuids} - lire(chemin))
    if not nouveaux:
        return 0
    chemin.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descripteur = os.open(chemin, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(descripteur, "a", encoding="utf-8") as sortie:
        sortie.write("".join(f"{u}\n" for u in nouveaux))
        sortie.flush()
        os.fsync(sortie.fileno())
    return len(nouveaux)


def noter_apres_enregistrement(participant_uuid):
    """À l'anonymisation : l'identifiant est écrit une fois la transaction enregistrée. Une erreur d'écriture
    n'annule pas l'anonymisation ; elle est signalée dans les journaux du serveur et rattrapée la nuit suivante."""

    def ecrire():
        try:
            noter([participant_uuid])
        except OSError:
            logger.exception("Liste des effacements : écriture impossible dans %s (rattrapée cette nuit).", fichier())

    transaction.on_commit(ecrire)


def rattraper():
    """Ajoute à la liste les fiches anonymisées en base qui n'y sont pas encore. Renvoie le nombre ajouté."""
    from core.models import Participant

    return noter(Participant.objects.filter(anonymise_le__isnull=False).values_list("uuid", flat=True))


def rejouer(chemin=None):
    """Refait l'anonymisation des fiches de la liste revenues en clair (restauration). Renvoie le nombre de fiches
    anonymisées de nouveau. Les identifiants absents de la base (fiche supprimée depuis) sont ignorés."""
    from core.models import Participant
    from core.services import rgpd

    identifiants = lire(chemin)
    refaites = 0
    for participant in Participant.objects.filter(uuid__in=identifiants, anonymise_le__isnull=True).order_by("pk"):
        rgpd.anonymiser(None, participant, motif=MOTIF_REJEU)
        refaites += 1
    return refaites
