"""Lien personnel des participants (pages « Mes prochaines activités » et « Mes données »), reçu dans leurs e-mails.

- Jeton : 256 bits aléatoires, propre à la fiche (Participant.jeton_annulation). Ce module est le seul à le chercher
  ou à le remplacer.
- Validité : le lien fonctionne jusqu'à N jours après la dernière séance citée dans un e-mail qui le contient
  (Participant.lien_derniere_seance ; N = Parametres.lien_personnel_jours, 30 par défaut, réglé par le DPO ou
  l'administrateur). Un lien expiré ne fonctionne plus jamais : l'e-mail suivant en porte un nouveau.
- Ouverture : l'adresse avec le jeton (/annuler/<jeton>/) ouvre une session, puis la personne est redirigée vers une
  adresse sans jeton (/annuler/). L'adresse affichée, l'historique du navigateur et les journaux ne gardent pas le
  jeton. La session ne garde que la fiche et l'empreinte du jeton, jamais le jeton : elle cesse de fonctionner dès que
  le lien est remplacé, expiré, ou la fiche anonymisée, et au plus tard DUREE_SESSION après l'ouverture. Le jeton
  peut ainsi être gardé en base sous forme d'empreinte sans changer les pages.
"""

import datetime as dt
import hashlib
import hmac
import re

from django.db import transaction

from core import timeutils
from core.models import EmailEnFile, Parametres, Participant
from core.models.participants import nouveau_jeton

FORMAT_JETON = re.compile(r"[A-Za-z0-9_-]{40,64}")
SESSION = "lien_personnel"
DUREE_SESSION = dt.timedelta(hours=2)
JOURS_PAR_DEFAUT = 30


def empreinte(jeton):
    return hashlib.sha256(jeton.encode("utf-8")).hexdigest()


# --- Validité ------------------------------------------------------------------------------------------------


def valable_jusquau(participant, parametres=None):
    """Dernier jour où le lien fonctionne, ou None s'il n'a encore été envoyé dans aucun e-mail."""
    if not participant.jeton_annulation or participant.lien_derniere_seance is None:
        return None
    jours = (parametres or Parametres.charger()).lien_personnel_jours
    return participant.lien_derniere_seance + dt.timedelta(days=jours)


def est_valable(participant, parametres=None):
    fin = valable_jusquau(participant, parametres)
    return fin is not None and timeutils.today() <= fin


def participant_du_jeton(jeton):
    """Fiche non anonymisée dont le lien est valable, ou None (jeton mal formé, inconnu, remplacé ou expiré).
    La fiche peut être désactivée : la page « Mes données » reste ouverte, l'annulation non."""
    if not jeton or not FORMAT_JETON.fullmatch(jeton):
        return None
    participant = Participant.objects.filter(jeton_annulation=jeton, anonymise_le__isnull=True).first()
    if participant is None or not est_valable(participant):
        return None
    return participant


# --- E-mails ---------------------------------------------------------------------------------------------------


def remplacer_dans_la_file(participant, ancien, nouveau):
    """E-mails pas encore partis : le nouveau lien remplace l'ancien."""
    if not ancien:
        return
    for message in EmailEnFile.objects.select_for_update().filter(
        participant=participant, statut=EmailEnFile.Statut.A_ENVOYER, corps__contains=ancien
    ):
        message.corps = message.corps.replace(ancien, nouveau)
        message.save(update_fields=["corps"])


@transaction.atomic
def pour_un_email(participant, derniere_seance):
    """Jeton à mettre dans un e-mail qui cite des séances jusqu'au `derniere_seance` : le lien fonctionnera jusqu'à
    la durée réglée après cette date (jamais moins qu'avant). Un lien expiré, ou jamais envoyé, est d'abord remplacé
    par un nouveau : un ancien e-mail ne se remet jamais à fonctionner."""
    fiche = Participant.objects.select_for_update().get(pk=participant.pk)
    champs = ["lien_derniere_seance"]
    if not fiche.jeton_annulation or not est_valable(fiche):
        ancien = fiche.jeton_annulation
        fiche.jeton_annulation = nouveau_jeton()
        fiche.lien_derniere_seance = None
        champs.append("jeton_annulation")
        remplacer_dans_la_file(fiche, ancien, fiche.jeton_annulation)
    if fiche.lien_derniere_seance is None or derniere_seance > fiche.lien_derniere_seance:
        fiche.lien_derniere_seance = derniere_seance
    Participant.objects.filter(pk=fiche.pk).update(**{champ: getattr(fiche, champ) for champ in champs})
    participant.jeton_annulation = fiche.jeton_annulation
    participant.lien_derniere_seance = fiche.lien_derniere_seance
    return fiche.jeton_annulation


@transaction.atomic
def rendre_inutilisable(participant):
    """Lien transféré ou perdu : un nouveau jeton remplace l'ancien (aussi dans les e-mails encore en file) ; les
    sessions ouvertes avec l'ancien ne fonctionnent plus. Renvoie le nouveau jeton."""
    fiche = Participant.objects.select_for_update().get(pk=participant.pk)
    ancien, nouveau = fiche.jeton_annulation, nouveau_jeton()
    Participant.objects.filter(pk=fiche.pk).update(jeton_annulation=nouveau)
    remplacer_dans_la_file(fiche, ancien, nouveau)
    participant.jeton_annulation = nouveau
    return nouveau


# --- Session ---------------------------------------------------------------------------------------------------


def ouvrir_session(request, participant):
    """Échange le jeton contre une session (un second lien ouvert dans le même navigateur remplace le premier)."""
    request.session[SESSION] = {
        "fiche": participant.pk,
        "empreinte": empreinte(participant.jeton_annulation),
        "ouverte": int(timeutils.now().timestamp()),
    }
    # Nouvel identifiant de session : une valeur du cookie connue avant l'ouverture ne donne accès à rien.
    request.session.cycle_key()


def fermer_session(request):
    request.session.pop(SESSION, None)


def participant_de_la_session(request):
    """(fiche, None) si la session a été ouverte par un lien encore valable, sinon (None, raison) : « absente » (pas
    de lien ouvert dans ce navigateur) ou « perimee » (session trop ancienne, lien remplacé ou expiré, fiche
    anonymisée). La fiche est relue à chaque requête."""
    etat = request.session.get(SESSION)
    if not isinstance(etat, dict):
        return None, "absente"
    maintenant = int(timeutils.now().timestamp())
    ouverte = etat.get("ouverte")
    if not isinstance(ouverte, int) or not -300 <= maintenant - ouverte <= DUREE_SESSION.total_seconds():
        fermer_session(request)
        return None, "perimee"
    participant = Participant.objects.filter(pk=etat.get("fiche"), anonymise_le__isnull=True).first()
    if (
        participant is None
        or not participant.jeton_annulation
        or not hmac.compare_digest(empreinte(participant.jeton_annulation), str(etat.get("empreinte", "")))
        or not est_valable(participant)
    ):
        fermer_session(request)
        return None, "perimee"
    return participant, None
