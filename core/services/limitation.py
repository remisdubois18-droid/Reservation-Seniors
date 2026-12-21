"""Limitation de l'utilisation des données d'une personne (droit à la limitation, RGP-13).

La personne la demande depuis son lien personnel (« Limiter l'utilisation de mes données »), ou le DPO la décide
en traitant une demande d'opposition ou de correction le temps de vérifier. Seuls les comptes qui ont « Données
personnelles » (DPO, administrateur) limitent et lèvent la limitation, depuis la page « Données personnelles » de la
fiche. Chaque geste est noté au journal.

Tant que la fiche est limitée :
- aucun e-mail ne lui est envoyé : rien n'est mis en file (core/services/emails.py, `mettre_en_file`), et ce qui
  était déjà en file ne part plus (`envoyer_file`) ; un message d'information (séance annulée…) passe par la liste
  « À contacter » ;
- la fiche est en lecture seule : ni modification, ni renouvellement, ni réactivation ;
- la personne n'est plus inscrite à aucune séance, ni depuis la liste d'attente, ni sur place
  (core/services/inscriptions.py, `motif_inegibilite`). Ses inscriptions déjà faites restent : elle peut les annuler
  avec son lien, ou le service à sa demande.
Les données sont gardées telles quelles ; la durée de conservation continue de courir.
"""

from django.db import transaction

from core import journal, timeutils
from core.journal import C
from core.models import EmailEnFile, Participant


def est_limitee(participant):
    return participant.limitee_le is not None


@transaction.atomic
def limiter(acteur, participant):
    """Limite l'utilisation des données de la fiche ; renvoie False si elle l'était déjà."""
    fiche = Participant.objects.select_for_update().get(pk=participant.pk)
    if fiche.limitee_le is not None or fiche.anonymise_le is not None:
        return False
    fiche.limitee_le = timeutils.now()
    Participant.objects.filter(pk=fiche.pk).update(limitee_le=fiche.limitee_le)
    participant.limitee_le = fiche.limitee_le
    retires = EmailEnFile.objects.filter(participant=fiche, statut=EmailEnFile.Statut.A_ENVOYER).update(
        statut=EmailEnFile.Statut.INUTILE
    )
    journal.noter(acteur, C.RGPD, "utilisation_limitee",
                  "Utilisation des données limitée : plus d’e-mail, fiche en lecture seule, plus d’inscription"
                  + (f" ({retires} e-mail(s) en attente annulé(s))" if retires else ""),
                  participant=fiche)
    return True


@transaction.atomic
def lever(acteur, participant):
    """Lève la limitation ; renvoie False si la fiche n'était pas limitée."""
    fiche = Participant.objects.select_for_update().get(pk=participant.pk)
    if fiche.limitee_le is None:
        return False
    Participant.objects.filter(pk=fiche.pk).update(limitee_le=None)
    participant.limitee_le = None
    journal.noter(acteur, C.RGPD, "limitation_levee", "Limitation de l’utilisation des données levée",
                  participant=fiche)
    return True
