"""Copie des données remise à une personne (droit d'accès, RGP-11) : une page à imprimer, en français simple.

La copie reprend tout ce que l'export du service (core/services/rgpd.py, `exporter`) rassemble sur la fiche, mis en
forme pour être lu par la personne : des rubriques avec un titre, des dates écrites « 10/11/2026 à 9h40 », « Oui »
ou « Non » plutôt que des valeurs techniques. Une rubrique ou une information ajoutée plus tard à l'export apparaît
d'elle-même, avec un titre tiré de son nom.

Aucun lien personnel n'est reproduit : le jeton de la personne et toute adresse qui en contient un (lien d'annulation
des e-mails, page « Mes données ») sont remplacés par une phrase. La copie remise ne permet donc pas d'agir au nom
de la personne si elle est perdue ou transmise.
"""

import datetime as dt
import json
import re

from core import timeutils
from core.models import Parametres
from core.services import lien_personnel, rgpd

LIEN_RETIRE = "[lien personnel retiré de cette copie]"
LIEN_GARDE = "[lien personnel, masqué]"  # core/services/emails.py, LIEN

# Jeton d'un lien personnel (core/services/annulation.py : 40 à 64 caractères) et adresse qui en contient un.
_JETON = r"[A-Za-z0-9_-]{40,64}"
_ADRESSE_AVEC_JETON = re.compile(rf"https?://[^\s<>\"']*?{_JETON}[^\s<>\"']*")
_JETON_SEUL = re.compile(rf"(?<![A-Za-z0-9_-]){_JETON}(?![A-Za-z0-9_-])")
_DATE_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_HORODATAGE_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")

RUBRIQUES = {
    "fiche": "Votre fiche",
    "adhesions": "Vos adhésions",
    "inscriptions": "Vos inscriptions aux séances",
    "presences": "Vos présences et absences relevées au pointage",
    "emails": "Les e-mails qui vous ont été envoyés",
    "a_contacter": "Les fois où le service devait vous prévenir par téléphone",
    "demandes_sur_les_donnees": "Vos demandes sur vos données",
    "journal": "Ce que le service a fait sur votre fiche",
}

LIBELLES = {
    "nom": "Nom",
    "prenom": "Prénom",
    "email": "Adresse e-mail",
    "telephone": "Téléphone",
    "note_interne": "Note du service",
    "fiche_active": "Fiche active",
    "creee_le": "Fiche créée le",
    "desactivee_le": "Fiche désactivée le",
    "lien_personnel_d_annulation": "Lien personnel pour annuler sa venue",
    "lien_personnel_valable_jusqu_au": "Lien personnel valable jusqu’au",
    "utilisation_limitee_depuis_le": "Utilisation de vos données limitée depuis le",
    "annee": "Année",
    "statut": "État",
    "formules": "Formules",
    "activite": "Activité",
    "seance": "Séance",
    "inscrite_le": "Inscription faite le",
    "retiree_le": "Retrait le",
    "motif_retrait": "Motif du retrait",
    "retrait_justifie": "Retrait tardif justifié",
    "annulee_par_la_personne": "Annulée par vous-même",
    "present": "Présent(e)",
    "cree_le": "Préparé le",
    "envoye_le": "Envoyé le",
    "adresse": "Adresse",
    "objet": "Objet",
    "texte": "Texte",
    "raison": "Raison",
    "detail": "Détail",
    "prevenu_le": "Prévenu(e) le",
    "prevenu_par": "Prévenu(e) par",
    "demande": "Demande",
    "recue_le": "Reçue le",
    "precisions": "Vos précisions",
    "traitee_le": "Traitée le",
    "le": "Date",
    "par": "Par",
    "action": "Ce qui a été fait",
}


def sans_lien_personnel(texte, jeton=None):
    """Le texte sans jeton ni adresse de lien personnel."""
    if jeton:
        # Adresse entière d'abord (le jeton remplacé seul laisserait le début de l'adresse), puis le jeton seul.
        texte = re.sub(rf"https?://[^\s<>\"']*?{re.escape(jeton)}[^\s<>\"']*", LIEN_RETIRE, texte)
        texte = texte.replace(jeton, LIEN_RETIRE)
    texte = _ADRESSE_AVEC_JETON.sub(LIEN_RETIRE, texte)
    # Repère gardé à la place du lien dans le texte des e-mails (le lien n'est mis qu'à l'envoi : PUB-05).
    texte = texte.replace(LIEN_GARDE, LIEN_RETIRE)
    return _JETON_SEUL.sub(LIEN_RETIRE, texte)


def _libelle(cle, connus):
    return connus.get(cle) or cle.replace("_", " ").strip().capitalize()


def _date_lisible(texte):
    """« 2026-11-10T08:40:00+00:00 » → « 10/11/2026 à 9h40 » (heure de Paris) ; dates seules → « 10/11/2026 »."""
    if _HORODATAGE_ISO.match(texte):
        try:
            instant = dt.datetime.fromisoformat(texte)
        except ValueError:
            pass
        else:
            if instant.tzinfo is not None:
                instant = instant.astimezone(timeutils.PARIS)
            return f"{instant:%d/%m/%Y} à {timeutils.heure_courte(instant.time())}"
    texte = re.sub(r"\b(\d{4}-\d{2}-\d{2}) (\d{2}):(\d{2})\b",
                   lambda m: f"{m.group(1)} à {timeutils.heure_courte(dt.time(int(m.group(2)), int(m.group(3))))}",
                   texte)
    return _DATE_ISO.sub(lambda m: f"{m.group(3)}/{m.group(2)}/{m.group(1)}", texte)


def valeur_lisible(valeur, jeton=None):
    if valeur is None or valeur == "" or valeur == []:
        return "—"
    if isinstance(valeur, bool):
        return "Oui" if valeur else "Non"
    if isinstance(valeur, list | tuple):
        return ", ".join(valeur_lisible(v, jeton) for v in valeur)
    if isinstance(valeur, dict):
        return " ; ".join(f"{_libelle(k, LIBELLES)} : {valeur_lisible(v, jeton)}" for k, v in valeur.items())
    return _date_lisible(sans_lien_personnel(str(valeur), jeton))


def donnees(participant):
    """L'export du service (core/services/rgpd.py), complété de l'état « utilisation limitée » (RGP-13)."""
    contenu = rgpd.exporter(participant)
    if isinstance(contenu.get("fiche"), dict):
        limitee = participant.limitee_le
        contenu["fiche"]["utilisation_limitee_depuis_le"] = limitee.isoformat() if limitee else None
    return contenu


def rubriques(participant):
    """Rubriques de la copie : [{"titre", "lignes": [[(libellé, valeur lisible), …], …]}], dans l'ordre de l'export.
    Une rubrique vide est gardée (« Aucune ») : la personne voit qu'elle a été regardée."""
    jeton = lien_personnel.jeton_de(participant)
    resultat = []
    for cle, contenu in donnees(participant).items():
        elements = contenu if isinstance(contenu, list) else [contenu]
        lignes = [
            [(_libelle(k, LIBELLES), valeur_lisible(v, jeton)) for k, v in element.items()]
            if isinstance(element, dict) else [("", valeur_lisible(element, jeton))]
            for element in elements
        ]
        resultat.append({"titre": _libelle(cle, RUBRIQUES), "lignes": lignes})
    return resultat


def copie(participant):
    """Contexte de la page imprimable."""
    parametres = Parametres.charger()
    return {
        "participant": participant,
        "service": parametres.nom_service,
        "preparee_le": timeutils.now(),
        "rubriques": rubriques(participant),
    }


def _nettoyer(valeur, jeton):
    if isinstance(valeur, str):
        return sans_lien_personnel(valeur, jeton)
    if isinstance(valeur, list):
        return [_nettoyer(v, jeton) for v in valeur]
    if isinstance(valeur, dict):
        return {k: _nettoyer(v, jeton) for k, v in valeur.items()}
    return valeur


def fichier_json(participant):
    """Fichier des données de la fiche pour un autre logiciel (réversibilité : convention de mise à disposition,
    6.2). Même contenu que la copie, sans lien personnel ; ce n'est pas la copie remise à la personne."""
    contenu = _nettoyer(donnees(participant), lien_personnel.jeton_de(participant))
    return json.dumps(contenu, ensure_ascii=False, indent=2)
