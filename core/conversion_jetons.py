"""Conversion des jetons de liens personnels gardés en clair (audit du 21 décembre 2026, PUB-05).

Faite par la migration core 0039, puis de nouveau après chaque `migrate` (core/apps.py) : après un retour arrière du
code seul (`deploy/rollback.sh` sans `--restaurer-base`), l'ancienne version écrit de nouveau des jetons en clair
dans les colonnes jeton_annulation et jeton_pointage, gardées vides en base pour elle. À la mise à jour suivante, ces
jetons sont convertis de la même façon, et un lien rendu inutilisable pendant le retour arrière le reste.

Les colonnes ne sont pas dans les modèles : elles sont lues et vidées en SQL. Les autres champs passent par les
modèles donnés (`apps` : modèles historiques dans la migration, modèles actuels ensuite).

- Participant : un jeton gardé en clair donne un nouveau lien (sel et empreinte) ; le lien en clair reste accepté
  jusqu'à la fin de sa validité (empreinte gardée, date de dernière séance figée), seulement s'il est déjà parti dans
  un e-mail. Le lien d'avant (empreinte) est remplacé : ce que l'ancienne version a révoqué ne revit pas.
- Intervenant : l'empreinte du jeton en clair devient celle du lien (sel vide : il fonctionne jusqu'au prochain
  envoi), et celle des e-mails qui le contiennent. Un lien dont l'adresse a changé depuis son envoi ne fonctionne plus.
- Textes des e-mails gardés : plus aucun lien personnel en clair, sauf un e-mail de lien de pointage pas encore
  parti (masqué après son envoi, vérifié avant : core/services/lien_pointage.encore_utile).
"""

import re

from django.db import connection

from core import jetons

MASQUE = "[lien personnel, masqué]"
LIEN_PERSONNEL = re.compile(r"https?://[^/\s]+/(annuler|pointage|connexion/mot-de-passe)/\S*")
A_PARTIR = ("a_envoyer", "echec")  # e-mails qui peuvent encore partir (un échec peut être renvoyé)


def _colonne_existe(table, colonne):
    with connection.cursor() as curseur:
        curseur.execute(
            "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = %s "
            "AND column_name = %s", [table, colonne])
        return curseur.fetchone() is not None


def _lire_et_vider(table, colonne):
    """[(pk, jeton)] des lignes qui ont un jeton en clair ; la colonne est vidée."""
    if not _colonne_existe(table, colonne):
        return []
    with connection.cursor() as curseur:
        curseur.execute(f'SELECT id, "{colonne}" FROM "{table}" WHERE "{colonne}" IS NOT NULL')  # noqa: S608
        lignes = curseur.fetchall()
        if lignes:
            curseur.execute(f'UPDATE "{table}" SET "{colonne}" = NULL WHERE "{colonne}" IS NOT NULL')  # noqa: S608
    return lignes


def _masquer(message, empreinte):
    message.corps = LIEN_PERSONNEL.sub(MASQUE, message.corps)
    message.lien_empreinte = empreinte
    message.save(update_fields=["corps", "lien_empreinte"])


def convertir(apps):
    """Convertit les jetons gardés en clair ; ne fait rien s'il n'y en a pas. Renvoie le nombre de liens convertis."""
    Participant = apps.get_model("core", "Participant")
    Intervenant = apps.get_model("core", "Intervenant")
    EmailEnFile = apps.get_model("core", "EmailEnFile")
    convertis = 0

    for pk, ancien in _lire_et_vider(Participant._meta.db_table, "jeton_annulation"):
        convertis += 1
        fiche = Participant.objects.filter(pk=pk).values("lien_derniere_seance", "anonymise_le").first()
        sans_lien = {"lien_sel": None, "lien_empreinte": None, "lien_derniere_seance": None,
                     "lien_ancienne_empreinte": None, "lien_ancienne_derniere_seance": None}
        if fiche is None or fiche["anonymise_le"] is not None or fiche["lien_derniere_seance"] is None:
            Participant.objects.filter(pk=pk).update(**sans_lien)
            continue
        sel, nouvelle = jetons.nouveau(jetons.PARTICIPANT)
        ancienne = jetons.empreinte(ancien)
        messages = list(EmailEnFile.objects.filter(participant_id=pk, corps__contains=ancien, est_copie=False))
        parti = any(m.statut == "envoye" for m in messages)
        Participant.objects.filter(pk=pk).update(
            lien_sel=sel, lien_empreinte=nouvelle,
            lien_ancienne_empreinte=ancienne if parti else None,
            lien_ancienne_derniere_seance=fiche["lien_derniere_seance"] if parti else None,
        )
        for message in messages:
            _masquer(message, nouvelle if message.statut in A_PARTIR else ancienne)

    for pk, jeton in _lire_et_vider(Intervenant._meta.db_table, "jeton_pointage"):
        convertis += 1
        empreinte = jetons.empreinte(jeton)
        EmailEnFile.objects.filter(code="lien_pointage", corps__contains=jeton).update(lien_empreinte=empreinte)
        Intervenant.objects.filter(pk=pk).update(pointage_sel=None, pointage_empreinte=empreinte)
    # Lien de pointage dont l'adresse a changé depuis son envoi (aussi pendant un retour arrière, où l'ancienne version
    # ne pouvait pas le rendre inutilisable) : il ne fonctionne plus.
    for pk, email, empreinte in Intervenant.objects.filter(pointage_empreinte__isnull=False).values_list(
            "pk", "email", "pointage_empreinte"):
        adresses = {a.lower() for a in EmailEnFile.objects.filter(code="lien_pointage", lien_empreinte=empreinte)
                    .values_list("destinataire", flat=True)}
        if not email or (adresses and email.lower() not in adresses):
            Intervenant.objects.filter(pk=pk).update(pointage_sel=None, pointage_empreinte=None)

    restants = EmailEnFile.objects.filter(corps__regex=r"/(annuler|pointage|connexion/mot-de-passe)/").exclude(
        code="lien_pointage", statut="a_envoyer")
    for message in restants.iterator():
        if LIEN_PERSONNEL.search(message.corps):
            _masquer(message, message.lien_empreinte)
    return convertis
