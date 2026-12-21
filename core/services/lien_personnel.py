"""Lien personnel des participants (pages « Mes prochaines activités » et « Mes données »), reçu dans leurs e-mails.

- Jeton : 256 bits, dérivé par HMAC d'une clé du serveur et d'un sel propre à la fiche (core/jetons.py). La base ne
  garde que le sel et l'empreinte du jeton (Participant.lien_sel, lien_empreinte), jamais le jeton : il est
  refabriqué au moment de l'envoi de chaque e-mail (adresse_pour_envoi), la file d'envoi ne garde que le repère du
  lien (audit du 21 décembre 2026, PUB-05). Ce module est le seul à créer, chercher, remplacer ou effacer le lien,
  toujours par une requête ciblée : un enregistrement ordinaire de la fiche ne touche jamais aux champs du lien
  (Participant.save).
- Validité : le lien fonctionne jusqu'à N jours après la dernière séance citée dans un e-mail qui le contient, et au
  moins N jours après l'envoi (Participant.lien_derniere_seance ; N = Parametres.lien_personnel_jours, 30 par défaut,
  réglé par le DPO ou l'administrateur). Un lien expiré ne fonctionne plus jamais : l'e-mail suivant en porte un
  nouveau, et un changement de N commence par retirer les liens déjà expirés (changer_duree).
- Lien envoyé quand le jeton était encore gardé en clair : la mise à jour a donné un nouveau lien à la fiche et gardé
  l'empreinte de l'ancien (lien_ancienne_empreinte), accepté jusqu'à la fin de sa validité, jamais prolongé.
- Ouverture : l'adresse avec le jeton (/annuler/<jeton>/) ouvre une session, puis la personne est redirigée vers une
  adresse sans jeton (/annuler/). L'adresse affichée, l'historique du navigateur et les journaux ne gardent pas le
  jeton. La session ne garde que la fiche et l'empreinte du jeton, jamais le jeton : elle cesse de fonctionner dès que
  le lien est remplacé, expiré, ou la fiche anonymisée, et au plus tard DUREE_SESSION après l'ouverture.
"""

import datetime as dt
import hmac

from django.conf import settings
from django.db import transaction
from django.db.models import Q, Value
from django.db.models.functions import Coalesce, Greatest
from django.urls import reverse

from core import jetons, timeutils
from core.models import EmailEnFile, Parametres, Participant

FORMAT_JETON = jetons.FORMAT_JETON
SESSION = "lien_personnel"
DUREE_SESSION = dt.timedelta(hours=2)
SANS_LIEN = {"lien_sel": None, "lien_empreinte": None, "lien_derniere_seance": None}
SANS_ANCIEN_LIEN = {"lien_ancienne_empreinte": None, "lien_ancienne_derniere_seance": None}

empreinte = jetons.empreinte


def jeton_de(participant):
    """Jeton du lien actuel de la fiche (refabriqué, jamais lu en base), ou None."""
    return jetons.jeton_verifie(participant.lien_sel, participant.lien_empreinte, jetons.PARTICIPANT)


def adresse(jeton):
    """Adresse à mettre dans l'e-mail : elle ouvre la page de la personne puis redirige vers une adresse sans jeton."""
    return settings.SENIORS_SITE_URL + reverse("annulation:ouvrir", args=[jeton])


# --- Validité ------------------------------------------------------------------------------------------------


def _fin(derniere_seance, parametres=None):
    if derniere_seance is None:
        return None
    return derniere_seance + dt.timedelta(days=(parametres or Parametres.charger()).lien_personnel_jours)


def valable_jusquau(participant, parametres=None):
    """Dernier jour où le lien fonctionne, ou None s'il n'a encore été envoyé dans aucun e-mail."""
    if not participant.lien_empreinte:
        return None
    return _fin(participant.lien_derniere_seance, parametres)


def est_valable(participant, parametres=None):
    fin = valable_jusquau(participant, parametres)
    return fin is not None and timeutils.today() <= fin


def ancien_valable(participant, parametres=None):
    """Le lien envoyé quand le jeton était gardé en clair fonctionne-t-il encore ?"""
    fin = _fin(participant.lien_ancienne_derniere_seance, parametres) if participant.lien_ancienne_empreinte else None
    return fin is not None and timeutils.today() <= fin


def _empreinte_valable(participant, valeur, parametres=None):
    """L'empreinte d'un jeton présenté (ou gardée en session) ouvre-t-elle encore la page de cette fiche ?"""
    if participant.lien_empreinte and hmac.compare_digest(participant.lien_empreinte, valeur):
        return est_valable(participant, parametres)
    if participant.lien_ancienne_empreinte and hmac.compare_digest(participant.lien_ancienne_empreinte, valeur):
        return ancien_valable(participant, parametres)
    return False


def participant_du_jeton(jeton):
    """Fiche non anonymisée dont le lien est valable, ou None (jeton mal formé, inconnu, remplacé ou expiré).
    La fiche peut être désactivée : la page « Mes données » reste ouverte, l'annulation non."""
    if not jetons.bien_forme(jeton):
        return None
    valeur = empreinte(jeton)
    participant = Participant.objects.filter(
        Q(lien_empreinte=valeur) | Q(lien_ancienne_empreinte=valeur), anonymise_le__isnull=True
    ).first()
    if participant is None or not _empreinte_valable(participant, valeur):
        return None
    participant.empreinte_ouverte = valeur
    return participant


@transaction.atomic
def changer_duree(jours):
    """Nouvelle durée de validité. Les liens expirés avec l'ancienne ou la nouvelle durée sont retirés (le prochain
    e-mail en porte un nouveau) : une durée plus longue ne remet jamais un lien expiré en service. Elle vaut aussitôt
    pour les liens encore valables. Seul moyen de changer la durée (Parametres.save ne l'écrit pas)."""
    parametres = Parametres.objects.select_for_update().get(pk=Parametres.charger().pk)
    limite = timeutils.today() - dt.timedelta(days=min(parametres.lien_personnel_jours, jours))
    Participant.objects.filter(lien_derniere_seance__lt=limite).update(**SANS_LIEN)
    Participant.objects.filter(lien_ancienne_derniere_seance__lt=limite).update(**SANS_ANCIEN_LIEN)
    Parametres.objects.filter(pk=parametres.pk).update(lien_personnel_jours=jours)
    Parametres.oublier()


# --- Lien dans les e-mails -----------------------------------------------------------------------------------------


def _creer(participant_pk, filtre, **valeurs):
    """Nouveau lien pour la fiche si `filtre` tient encore (écriture ciblée) ; renvoie (sel, empreinte) ou None."""
    sel, nouvelle = jetons.nouveau(jetons.PARTICIPANT)
    if not Participant.objects.filter(filtre, pk=participant_pk, anonymise_le__isnull=True).update(
        lien_sel=sel, lien_empreinte=nouvelle, **valeurs
    ):
        return None
    return sel, nouvelle


def _meme_lien(fiche):
    return Q(lien_empreinte=fiche.lien_empreinte) if fiche.lien_empreinte else Q(lien_empreinte__isnull=True)


def jeton_actuel(participant):
    """Jeton actuel de la fiche (un lien est créé s'il manque), sans rien changer à sa validité."""
    for _essai in range(3):
        fiche = Participant.objects.only("lien_sel", "lien_empreinte", "anonymise_le").get(pk=participant.pk)
        if fiche.anonymise_le is not None:
            return None
        jeton = jeton_de(fiche)
        if jeton is not None:
            participant.lien_sel, participant.lien_empreinte = fiche.lien_sel, fiche.lien_empreinte
            return jeton
        _creer(fiche.pk, _meme_lien(fiche), lien_derniere_seance=None)  # puis relu
    raise RuntimeError("Lien personnel modifié pendant sa création.")


def remplacer_dans_la_file(participant, ancienne, nouvelle, renvoyables=True):
    """E-mails pas encore partis (et, avec `renvoyables`, ceux en échec, qui peuvent être renvoyés) : ils porteront le
    nouveau lien (fabriqué à l'envoi) au lieu de l'ancien."""
    if not ancienne:
        return
    statuts = [EmailEnFile.Statut.A_ENVOYER] + ([EmailEnFile.Statut.ECHEC] if renvoyables else [])
    EmailEnFile.objects.filter(participant=participant, statut__in=statuts, lien_empreinte=ancienne).update(
        lien_empreinte=nouvelle or ""
    )


def pour_un_email(participant, derniere_seance):
    """Prépare le lien d'un e-mail qui cite des séances jusqu'au `derniere_seance` : il fonctionnera jusqu'à la durée
    réglée après cette date, et au moins cette durée après aujourd'hui (jamais moins qu'avant). Un lien expiré, ou
    jamais envoyé, est d'abord remplacé par un nouveau : un ancien e-mail ne se remet jamais à fonctionner.

    Relit la fiche en base et met à jour `participant` (lien, adresse e-mail, fiche active) : l'e-mail part avec
    l'adresse et le lien du même instant, jamais une adresse ancienne avec un lien récent. Ne verrouille la fiche que
    le temps d'une mise à jour. Renvoie l'empreinte du lien (à garder avec l'e-mail), ou None pour une fiche
    anonymisée (son adresse est alors vide)."""
    aujourdhui = timeutils.today()
    jusqu_a = max(derniere_seance, aujourdhui)
    for essai in range(3):
        if essai:
            Parametres.oublier()  # relecture : la durée a peut-être changé entre-temps
        parametres = Parametres.charger()
        fiche = Participant.objects.only(
            "lien_sel", "lien_empreinte", "lien_derniere_seance", "email", "actif", "anonymise_le"
        ).get(pk=participant.pk)
        participant.email, participant.actif = fiche.email, fiche.actif
        if fiche.anonymise_le is not None:
            participant.email = ""
            return None
        if jeton_de(fiche) is not None and est_valable(fiche, parametres):
            # Une seule écriture qui revérifie tout : même lien, toujours valable. Sinon (lien remplacé, durée
            # raccourcie entre-temps), on relit.
            prolonge = Participant.objects.filter(
                pk=fiche.pk, lien_empreinte=fiche.lien_empreinte, anonymise_le__isnull=True,
                lien_derniere_seance__gte=aujourdhui - dt.timedelta(days=parametres.lien_personnel_jours),
            ).update(lien_derniere_seance=Greatest(Coalesce("lien_derniere_seance", Value(jusqu_a)), Value(jusqu_a)))
            if not prolonge:
                continue
            sel, valeur = fiche.lien_sel, fiche.lien_empreinte
        else:
            # Lien expiré, jamais envoyé, ou que la clé du serveur ne refabrique plus : un nouveau.
            cree = _creer(fiche.pk, _meme_lien(fiche), lien_derniere_seance=jusqu_a)
            if cree is None:
                continue  # lien changé entre-temps (adresse corrigée…) : on relit
            sel, valeur = cree
        participant.lien_sel, participant.lien_empreinte = sel, valeur
        participant.lien_derniere_seance = max(fiche.lien_derniere_seance or jusqu_a, jusqu_a)
        return valeur
    raise RuntimeError("Lien personnel modifié pendant la préparation de l'e-mail.")


def adresse_pour_envoi(message):
    """Adresse du lien à mettre dans l'e-mail au moment de l'envoi, s'il est toujours le lien de la fiche (sinon
    None : remplacé, effacé, ou que la clé du serveur ne refabrique plus). Jamais enregistrée."""
    if not message.lien_empreinte or message.participant_id is None or message.est_copie:
        return None
    fiche = Participant.objects.filter(
        pk=message.participant_id, lien_empreinte=message.lien_empreinte, anonymise_le__isnull=True
    ).only("lien_sel", "lien_empreinte").first()
    jeton = jeton_de(fiche) if fiche is not None else None
    return adresse(jeton) if jeton else None


# --- Remplacement et effacement --------------------------------------------------------------------------------


@transaction.atomic
def rendre_inutilisable(participant, renvoyables=True):
    """Lien transféré ou perdu, adresse e-mail corrigée : un nouveau lien remplace l'ancien (aussi dans les e-mails
    encore en file et, avec `renvoyables`, dans ceux en échec) ; le lien d'avant le passage aux empreintes, s'il y en
    a un, ne fonctionne plus non plus ; les sessions ouvertes avec eux non plus. La fiche est verrouillée jusqu'à la
    fin de la transaction de l'appelant. Renvoie (ancienne empreinte, nouvelle empreinte)."""
    ancienne = Participant.objects.select_for_update().values_list("lien_empreinte", flat=True).get(pk=participant.pk)
    sel, nouvelle = jetons.nouveau(jetons.PARTICIPANT)
    Participant.objects.filter(pk=participant.pk).update(lien_sel=sel, lien_empreinte=nouvelle, **SANS_ANCIEN_LIEN)
    remplacer_dans_la_file(participant, ancienne, nouvelle, renvoyables)
    participant.lien_sel, participant.lien_empreinte = sel, nouvelle
    participant.lien_ancienne_empreinte = participant.lien_ancienne_derniere_seance = None
    return ancienne, nouvelle


def effacer(participant):
    """Anonymisation : le lien ne fonctionne plus jamais, et la date de la dernière séance citée est effacée."""
    Participant.objects.filter(pk=participant.pk).update(**SANS_LIEN, **SANS_ANCIEN_LIEN)
    for champ in (*SANS_LIEN, *SANS_ANCIEN_LIEN):
        setattr(participant, champ, None)


# --- Session ---------------------------------------------------------------------------------------------------


def ouvrir_session(request, participant):
    """Échange le jeton contre une session (un second lien ouvert dans le même navigateur remplace le premier).
    `participant` vient de participant_du_jeton : la session garde l'empreinte du jeton ouvert, jamais le jeton."""
    request.session[SESSION] = {
        "fiche": participant.pk,
        "empreinte": participant.empreinte_ouverte,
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
    if participant is None or not _empreinte_valable(participant, str(etat.get("empreinte", ""))):
        fermer_session(request)
        return None, "perimee"
    return participant, None
