"""Alertes de panne (audit du 21 décembre 2026, EXP-01).

Quand une unité systemd de l'application échoue (site, envoi des e-mails, tâches de la nuit, sauvegarde de la nuit),
systemd lance l'unité seniors-alerte@<unité>.service (OnFailure=), qui appelle la commande alerter_panne. Le contrôle
de la nuit (scripts/etat-supervision.sh) la lance aussi, avec « etat », quand il trouve un problème.

L'alerte est TOUJOURS écrite dans le journal du système (journalctl -t seniors-alerte), puis envoyée par e-mail aux
adresses réglées dans « Régler les paramètres », directement (sans passer par la file d'envoi : c'est peut-être elle
qui est en panne). Si la base ne répond pas, les adresses relevées la nuit précédente par le contrôle de la nuit
servent. Si la messagerie ne répond pas, le journal du système le dit. Une même alerte ne part pas plus d'une fois
par heure.

Aucune donnée de participant dans une alerte : nom de l'unité, heure, nombres et dates seulement.
"""

import os
import re
import socket
from pathlib import Path

from django.conf import settings
from django.core.mail import EmailMessage

from core import timeutils
from core.models.parametres import liste_adresses

# Fichiers écrits chaque nuit par scripts/etat-supervision.sh (root), lisibles par l'application.
DOSSIER_ETAT = Path("/var/lib/seniors")
FICHIER_ETAT = "etat-supervision.txt"
FICHIER_ADRESSES = "adresses-alertes"
INTERVALLE_MINUTES = 60
DOC = "docs/exploitation/supervision.md, partie « Alertes de panne »"

_NOM = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")

# Unité → (titre, ce qui se passe, que faire en premier).
UNITES = {
    "seniors": (
        "le site ne fonctionne plus",
        "Le site Activités Seniors s’est arrêté et n’a pas pu redémarrer seul (10 essais de suite) : il reste arrêté.",
        "systemctl reset-failed seniors && systemctl restart seniors, puis journalctl -u seniors -n 100 --no-pager",
    ),
    "seniors-emails": (
        "des e-mails ne partent pas",
        "L’envoi des e-mails a échoué : un e-mail a été abandonné après toutes ses tentatives (la personne est dans "
        "« Voir les personnes à contacter »), ou les rappels n’ont pas pu être préparés, ou la base de données ne "
        "répond pas (alors le site ne marche pas non plus).",
        "journalctl -u seniors-emails -n 50 --no-pager, puis le diagnostic de la messagerie : "
        "bash scripts/tester-email.sh <une adresse de test>",
    ),
    "seniors-quotidien": (
        "les tâches de la nuit ont échoué",
        "Les tâches de la nuit (listes d’attente des séances passées, rappel et bascule du 1er janvier, durées de "
        "conservation) se sont arrêtées en erreur.",
        "journalctl -u seniors-quotidien -n 50 --no-pager, puis systemctl start seniors-quotidien",
    ),
    "seniors-sauvegarde": (
        "la sauvegarde de la nuit a échoué",
        "La copie de sécurité de la base (pg_dump) n’a pas été faite cette nuit.",
        "journalctl -u seniors-sauvegarde -n 50 --no-pager, puis systemctl start seniors-sauvegarde",
    ),
    "seniors-sauvegarde-horaire": (
        "la copie de la journée a échoué",
        "La copie de sécurité de la base faite toutes les heures pendant la journée (réglée par "
        "deploy/regler-sauvegarde.sh) n’a pas été faite ; la copie de la nuit n’est pas touchée.",
        "journalctl -u seniors-sauvegarde-horaire -n 50 --no-pager (« Place insuffisante » : libérer de la place), "
        "puis systemctl start seniors-sauvegarde-horaire",
    ),
    "etat": (
        "le contrôle de la nuit a trouvé un problème",
        "Le contrôle fait chaque nuit sur le serveur a trouvé :",
        "seniors-controle-supervision (état détaillé : /var/lib/seniors/etat-supervision.txt)",
    ),
}


def lire_etat(chemin):
    """État écrit par scripts/etat-supervision.sh : (dictionnaire clé → valeur, liste des anomalies)."""
    valeurs, anomalies = {}, []
    try:
        texte = Path(chemin).read_text(encoding="utf-8")
    except OSError:
        return valeurs, anomalies
    for ligne in texte.splitlines():
        if ligne.startswith("#") or "=" not in ligne:
            continue
        cle, valeur = ligne.split("=", 1)
        if cle == "anomalie":
            anomalies.append(valeur.strip())
        else:
            valeurs[cle.strip()] = valeur.strip()
    return valeurs, anomalies


def destinataires(dossier_etat=DOSSIER_ETAT):
    """(adresses, d'où elles viennent) : réglage de la base, sinon relevé de la nuit précédente, sinon rien."""
    from core.models import Parametres

    try:
        return liste_adresses(Parametres.charger().adresses_alertes), "réglage"
    except Exception:  # noqa: BLE001, S110 — base indisponible : c'est peut-être la panne signalée
        pass
    try:
        texte = (Path(dossier_etat) / FICHIER_ADRESSES).read_text(encoding="utf-8")
    except OSError:
        return [], "aucune"
    return liste_adresses(texte), "relevé de la nuit (base indisponible)"


def _deja_envoyee(dossier_reperes, nom, maintenant):
    """Vrai si la même alerte est partie il y a moins d'une heure ; sinon note l'heure de cet envoi."""
    if not dossier_reperes:
        return False
    repere = Path(dossier_reperes) / f"derniere-{nom}"
    try:
        derniere = float(repere.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        derniere = None
    if derniere is not None and 0 <= maintenant.timestamp() - derniere < INTERVALLE_MINUTES * 60:
        return True
    try:
        repere.write_text(f"{maintenant.timestamp():.0f}\n", encoding="utf-8")
    except OSError:
        pass
    return False


def message(nom, anomalies=(), serveur=None, maintenant=None):
    """(objet, texte) de l'alerte."""
    maintenant = maintenant or timeutils.now()
    serveur = serveur or socket.gethostname()
    titre, ce_qui_se_passe, que_faire = UNITES.get(
        nom, (f"l’unité {nom} a échoué", f"L’unité systemd {nom}.service s’est arrêtée en erreur.",
              f"journalctl -u {nom} -n 50 --no-pager"),
    )
    lignes = [ce_qui_se_passe]
    if nom == "etat":
        lignes += [f"  - {anomalie}" for anomalie in anomalies] or ["  (détail illisible)"]
    lignes += [
        "",
        f"Serveur : {serveur}",
        f"Heure : {timeutils.date_heure(maintenant)}",
        "",
        "À faire en premier, sur le serveur, en root :",
        f"  {que_faire}",
        f"Procédure : {DOC}.",
        "",
        "La même alerte ne repart pas avant une heure. Cet e-mail est envoyé par le serveur aux adresses réglées "
        "dans Administration → « Régler les paramètres ».",
    ]
    return f"[Activités Seniors] Alerte {serveur} : {titre}", "\n".join(lignes)


def alerter(nom, *, dossier_etat=DOSSIER_ETAT, dossier_reperes=None, ecrire=print):
    """Écrit l'alerte dans le journal (ECRIRE), puis l'envoie par e-mail. Renvoie True si tout s'est bien passé
    (e-mail parti, ou volontairement pas renvoyé), False si l'e-mail n'a pas pu partir."""
    if not _NOM.match(nom):
        nom = "inconnue"
    maintenant = timeutils.now()
    _valeurs, anomalies = lire_etat(Path(dossier_etat) / FICHIER_ETAT) if nom == "etat" else ({}, [])
    objet, texte = message(nom, anomalies, maintenant=maintenant)
    ecrire(f"<2>ALERTE : {objet}")
    for anomalie in anomalies:
        ecrire(f"<2>  - {anomalie}")
    adresses, origine = destinataires(dossier_etat)
    if not adresses:
        ecrire("<4>Aucune adresse ne reçoit les alertes (Administration → « Régler les paramètres ») : alerte écrite "
               "seulement dans ce journal.")
        return True
    if _deja_envoyee(dossier_reperes, nom, maintenant):
        ecrire("<5>La même alerte est déjà partie par e-mail il y a moins d’une heure : pas de nouvel e-mail.")
        return True
    try:
        EmailMessage(subject=objet, body=texte, from_email=settings.DEFAULT_FROM_EMAIL, to=adresses).send(
            fail_silently=False
        )
    except Exception as erreur:  # noqa: BLE001 — messagerie en panne : le journal du système garde l'alerte
        if dossier_reperes:
            (Path(dossier_reperes) / f"derniere-{nom}").unlink(missing_ok=True)
        ecrire(f"<2>ALERTE NON ENVOYÉE PAR E-MAIL (messagerie indisponible : {type(erreur).__name__}) : {objet}")
        return False
    ecrire(f"<5>Alerte envoyée par e-mail à {len(adresses)} adresse(s) ({origine}).")
    return True


def reperes_systemd():
    """Dossier des repères d'envoi donné par systemd (StateDirectory=), ou None hors systemd."""
    return os.environ.get("STATE_DIRECTORY") or None
