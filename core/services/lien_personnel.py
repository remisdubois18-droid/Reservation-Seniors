"""Lien personnel des participants (pages « Mes prochaines activités » et « Mes données »), reçu dans leurs e-mails.

- Jeton : 256 bits aléatoires, propre à la fiche (Participant.jeton_annulation). Ce module est le seul à le créer, le
  chercher, le remplacer ou l'effacer, toujours par une requête ciblée : un enregistrement ordinaire de la fiche ne
  touche jamais aux champs du lien (Participant.save). Le même jeton est remis dans les e-mails successifs tant qu'il
  est valable : pour ne garder en base qu'une empreinte, il suffit qu'il puisse être recalculé pour chaque e-mail
  (dérivé d'un sel propre à la fiche et d'une clé du serveur), sans changer les pages.
- Validité : le lien fonctionne jusqu'à N jours après la dernière séance citée dans un e-mail qui le contient, et au
  moins N jours après l'envoi (Participant.lien_derniere_seance ; N = Parametres.lien_personnel_jours, 30 par défaut,
  réglé par le DPO ou l'administrateur). Un lien expiré ne fonctionne plus jamais : l'e-mail suivant en porte un
  nouveau, et un changement de N commence par remplacer les liens déjà expirés (changer_duree).
- Ouverture : l'adresse avec le jeton (/annuler/<jeton>/) ouvre une session, puis la personne est redirigée vers une
  adresse sans jeton (/annuler/). L'adresse affichée, l'historique du navigateur et les journaux ne gardent pas le
  jeton. La session ne garde que la fiche et l'empreinte du jeton, jamais le jeton : elle cesse de fonctionner dès que
  le lien est remplacé, expiré, ou la fiche anonymisée, et au plus tard DUREE_SESSION après l'ouverture.
"""

import datetime as dt
import hashlib
import hmac
import re

from django.db import transaction
from django.db.models import Q, Value
from django.db.models.functions import Coalesce, Greatest

from core import timeutils
from core.models import EmailEnFile, Parametres, Participant
from core.models.participants import nouveau_jeton

FORMAT_JETON = re.compile(r"[A-Za-z0-9_-]{40,64}")
SESSION = "lien_personnel"
DUREE_SESSION = dt.timedelta(hours=2)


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


@transaction.atomic
def changer_duree(jours):
    """Nouvelle durée de validité. Les liens expirés avec l'ancienne ou la nouvelle durée sont remplacés : une durée
    plus longue ne remet jamais un lien expiré en service. Elle vaut aussitôt pour les liens encore valables. Seul
    moyen de changer la durée (Parametres.save ne l'écrit pas)."""
    parametres = Parametres.objects.select_for_update().get(pk=Parametres.charger().pk)
    limite = timeutils.today() - dt.timedelta(days=min(parametres.lien_personnel_jours, jours))
    for pk in Participant.objects.filter(lien_derniere_seance__lt=limite).values_list("pk", flat=True).iterator():
        Participant.objects.filter(pk=pk).update(jeton_annulation=nouveau_jeton(), lien_derniere_seance=None)
    Parametres.objects.filter(pk=parametres.pk).update(lien_personnel_jours=jours)
    Parametres.oublier()


# --- Jeton dans les e-mails ----------------------------------------------------------------------------------------


def jeton_actuel(participant):
    """Jeton actuel de la fiche (créé s'il manque), sans rien changer à sa validité."""
    if not participant.jeton_annulation:
        Participant.objects.filter(pk=participant.pk, jeton_annulation__isnull=True, anonymise_le__isnull=True).update(
            jeton_annulation=nouveau_jeton()
        )
        participant.jeton_annulation = Participant.objects.values_list("jeton_annulation", flat=True).get(
            pk=participant.pk
        )
    return participant.jeton_annulation


def remplacer_dans_la_file(participant, ancien, nouveau, renvoyables=True):
    """E-mails pas encore partis (et, avec `renvoyables`, ceux en échec, qui peuvent être renvoyés) : le nouveau lien
    remplace l'ancien."""
    if not ancien:
        return
    statuts = [EmailEnFile.Statut.A_ENVOYER] + ([EmailEnFile.Statut.ECHEC] if renvoyables else [])
    for message in EmailEnFile.objects.select_for_update().filter(
        participant=participant, statut__in=statuts, corps__contains=ancien
    ):
        message.corps = message.corps.replace(ancien, nouveau)
        message.save(update_fields=["corps"])


def pour_un_email(participant, derniere_seance):
    """Prépare le lien d'un e-mail qui cite des séances jusqu'au `derniere_seance` : il fonctionnera jusqu'à la durée
    réglée après cette date, et au moins cette durée après aujourd'hui (jamais moins qu'avant). Un lien expiré, ou
    jamais envoyé, est d'abord remplacé par un nouveau : un ancien e-mail ne se remet jamais à fonctionner.

    Relit la fiche en base et met à jour `participant` (jeton, adresse e-mail, fiche active) : l'e-mail part avec
    l'adresse et le jeton du même instant, jamais une adresse ancienne avec un jeton récent. Ne verrouille la fiche que
    le temps d'une mise à jour. Renvoie le jeton, ou None pour une fiche anonymisée (son adresse est alors vide)."""
    aujourdhui = timeutils.today()
    jusqu_a = max(derniere_seance, aujourdhui)
    for essai in range(3):
        if essai:
            Parametres.oublier()  # relecture : la durée a peut-être changé entre-temps
        parametres = Parametres.charger()
        fiche = Participant.objects.only(
            "jeton_annulation", "lien_derniere_seance", "email", "actif", "anonymise_le"
        ).get(pk=participant.pk)
        participant.email, participant.actif = fiche.email, fiche.actif
        if fiche.anonymise_le is not None:
            participant.email = ""
            return None
        if fiche.jeton_annulation and est_valable(fiche, parametres):
            # Une seule écriture qui revérifie tout : même jeton, toujours valable. Sinon (lien remplacé, durée
            # raccourcie entre-temps), on relit.
            prolonge = Participant.objects.filter(
                pk=fiche.pk, jeton_annulation=fiche.jeton_annulation, anonymise_le__isnull=True,
                lien_derniere_seance__gte=aujourdhui - dt.timedelta(days=parametres.lien_personnel_jours),
            ).update(lien_derniere_seance=Greatest(Coalesce("lien_derniere_seance", Value(jusqu_a)), Value(jusqu_a)))
            if not prolonge:
                continue
            jeton = fiche.jeton_annulation
        else:
            jeton = nouveau_jeton()
            filtre = Q(jeton_annulation=fiche.jeton_annulation) if fiche.jeton_annulation else Q(
                jeton_annulation__isnull=True
            )
            if not Participant.objects.filter(filtre, pk=fiche.pk, anonymise_le__isnull=True).update(
                jeton_annulation=jeton, lien_derniere_seance=jusqu_a
            ):
                continue  # jeton changé entre-temps (adresse corrigée…) : on relit
        participant.jeton_annulation = jeton
        participant.lien_derniere_seance = max(fiche.lien_derniere_seance or jusqu_a, jusqu_a)
        return jeton
    raise RuntimeError("Lien personnel modifié pendant la préparation de l'e-mail.")


# --- Remplacement et effacement --------------------------------------------------------------------------------


@transaction.atomic
def rendre_inutilisable(participant, renvoyables=True):
    """Lien transféré ou perdu, adresse e-mail corrigée : un nouveau jeton remplace l'ancien (aussi dans les e-mails
    encore en file et, avec `renvoyables`, dans ceux en échec) ; les sessions ouvertes avec l'ancien ne fonctionnent
    plus. La fiche est verrouillée jusqu'à la fin de la transaction de l'appelant. Renvoie (ancien, nouveau)."""
    ancien = Participant.objects.select_for_update().values_list("jeton_annulation", flat=True).get(pk=participant.pk)
    nouveau = nouveau_jeton()
    Participant.objects.filter(pk=participant.pk).update(jeton_annulation=nouveau)
    remplacer_dans_la_file(participant, ancien, nouveau, renvoyables)
    participant.jeton_annulation = nouveau
    return ancien, nouveau


def effacer(participant):
    """Anonymisation : le lien ne fonctionne plus jamais, et la date de la dernière séance citée est effacée."""
    Participant.objects.filter(pk=participant.pk).update(jeton_annulation=None, lien_derniere_seance=None)
    participant.jeton_annulation = None
    participant.lien_derniere_seance = None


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
