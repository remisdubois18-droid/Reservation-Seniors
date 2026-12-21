"""Textes des e-mails et de la page « Vos données personnelles » : texte d'origine, trace au journal et avis
(audit du 21 décembre 2026, constat DRO-06).

- Le journal garde l'ancien et le nouveau objet et texte, à la modification d'un e-mail du service, à la création et
  à la modification d'un e-mail créé par l'administration, et à chaque changement de la page publique
  (`details_texte`). L'écran du journal les montre (bloc dépliable).
- Les administrateurs (comptes actifs qui ont tous les droits) et le délégué à la protection des données (adresse
  réglée dans « Texte « Vos données personnelles » », vide : seulement les administrateurs) reçoivent un avis par la
  file d'envoi (core/services/emails_agents.py), avec l'ancien et le nouveau texte : le DPO n'a pas le journal.
- « Rétablir le texte d'origine » : les e-mails du service reprennent le texte livré avec l'application
  (TEXTES_D_ORIGINE, le même que celui posé par les migrations ; un test le vérifie).
"""

import datetime as dt

from core import timeutils
from core.models import Agent, Evenement, Parametres
from core.services import emails_agents

# Texte livré de chaque e-mail du service (code de ModeleEmail : (objet, texte)), tel que les migrations le posent.
TEXTES_D_ORIGINE = {
    "inscription_confirmee": (
        "Votre inscription : {activite}",
        "Bonjour {prenom} {nom},\n\n"
        "Votre inscription à l’activité {activite} est bien enregistrée :\n{seances}\n\n"
        "{annulation}\n\n"
        "À bientôt,\n{service}",
    ),
    "rappel_seance": (
        "Rappel : {activite} le {date} à {heure}",
        "Bonjour {prenom} {nom},\n\n"
        "Nous vous rappelons que vous êtes inscrit(e) à l’activité {activite} :\n"
        "le {date} de {heure} à {heure_fin}, {lieu}.\n\n"
        "{annulation}\n\n"
        "À bientôt,\n{service}",
    ),
    "inscrit_depuis_attente": (
        "Une place s’est libérée : vous êtes inscrit(e) à {activite}",
        "Bonjour {prenom} {nom},\n\n"
        "Une place s’est libérée. Vous êtes maintenant inscrit(e) à l’activité {activite} :\n"
        "le {date} de {heure} à {heure_fin}, {lieu}.\n\n"
        "{annulation}\n\n"
        "À bientôt,\n{service}",
    ),
    "seance_modifiee": (
        "Changement pour votre activité {activite} du {date}",
        "Bonjour {prenom} {nom},\n\n"
        "La séance de {activite} à laquelle vous êtes inscrit(e) a changé :\n{changements}\n\n"
        "Rendez-vous le {date} de {heure} à {heure_fin}, {lieu}.\n\n"
        "Pour toute question, contactez le {service}.\n\n{service}",
    ),
    "seance_annulee": (
        "Séance annulée : {activite} du {date}",
        "Bonjour {prenom} {nom},\n\n"
        "La séance de {activite} prévue le {date} à {heure} est annulée.\n{motif}\n\n"
        "Nous vous prions de nous en excuser. Pour toute question, contactez le {service}.\n\n{service}",
    ),
    "annulation_par_lien": (
        "Annulation enregistrée : {activite} du {date}",
        "Bonjour {prenom},\n\n"
        "Votre annulation est bien enregistrée pour la séance suivante :\n{seances}\n\n"
        "Si vous n’êtes pas à l’origine de cette annulation, ou pour vous inscrire à nouveau, contactez le {service}."
        "\n\n{service}",
    ),
}


def texte_d_origine(modele):
    """(objet, texte) livrés pour cet e-mail du service, ou None."""
    return TEXTES_D_ORIGINE.get(modele.code)


def est_d_origine(modele):
    origine = texte_d_origine(modele)
    return origine is None or (modele.sujet, modele.corps) == origine


def details_texte(sujet_avant, texte_avant, sujet_apres, texte_apres):
    """Détails notés au journal pour un changement de texte (création : avant vide)."""
    return {"sujet_avant": sujet_avant, "texte_avant": texte_avant, "sujet_apres": sujet_apres,
            "texte_apres": texte_apres}


def destinataires(en_plus=()):
    """(compte ou None, adresse) des personnes à prévenir : chaque administrateur actif, et l'adresse du DPO si elle
    est réglée (avec son compte s'il en a un), plus `en_plus` (l'ancienne adresse du DPO quand elle change). Une
    adresse n'est prévenue qu'une fois."""
    from core.permissions import est_administrateur

    liste, vues = [], set()
    for agent in Agent.objects.filter(is_active=True).order_by("pk"):
        if est_administrateur(agent) and agent.email and agent.email.lower() not in vues:
            vues.add(agent.email.lower())
            liste.append((agent, agent.email))
    for adresse in (Parametres.charger().adresse_dpo, *en_plus):
        adresse = (adresse or "").strip()
        if not adresse or adresse.lower() in vues:
            continue
        vues.add(adresse.lower())
        compte = Agent.objects.filter(email__iexact=adresse, is_active=True).first()
        liste.append((compte, adresse))
    return liste


def adresse_dpo_connue(adresse):
    """Un avis sans compte part-il encore à cette adresse ? Oui si c'est l'adresse du DPO, ou l'ancienne adresse
    dans les deux jours qui suivent son changement (elle est prévenue de ce changement)."""
    adresse = (adresse or "").strip().lower()
    if not adresse:
        return False
    if adresse == Parametres.charger().adresse_dpo.strip().lower():
        return True
    recents = Evenement.objects.filter(action="adresse_dpo_modifiee", le__gte=timeutils.now() - dt.timedelta(days=2))
    for details in recents.values_list("details", flat=True):
        anciennes = (details or {}).get("adresse_dpo") or [""]
        if str(anciennes[0]).strip().lower() == adresse:
            return True
    return False


def _cite(texte):
    """Texte repris dans l'avis, chaque ligne précédée de « > » (on voit où il commence et où il finit)."""
    texte = (texte or "").strip()
    if not texte:
        return "> (vide)"
    return "\n".join(f"> {ligne}" if ligne else ">" for ligne in texte.split("\n"))


def prevenir(acteur, quoi, *, sujet_avant=None, texte_avant=None, sujet_apres=None, texte_apres=None,
             ou="", en_plus=(), lignes=()):
    """Met en file un avis à chaque administrateur et au DPO. `quoi` : « Texte de l’e-mail « Rappel » modifié »… (aussi
    l'objet de l'avis) ; `ou` : l'écran où le vérifier. Renvoie la liste des EmailEnFile créés."""
    auteur = getattr(getattr(acteur, "user", acteur), "nom_complet", "") or ""
    service = Parametres.charger().nom_service
    parties = [
        "Bonjour,\n\n"
        f"Le {timeutils.date_heure(timeutils.now())}, dans l'application Activités Seniors : {quoi}"
        + (f" (par {auteur})" if auteur else "") + "."
    ]
    parties.extend(lignes)
    if sujet_avant is not None:
        parties.append(f"Objet avant : {sujet_avant}")
    if sujet_apres is not None:
        parties.append(f"Objet maintenant : {sujet_apres}")
    if texte_avant is not None:
        parties.append(f"Texte avant :\n{_cite(texte_avant)}")
    if texte_apres is not None:
        parties.append(f"Texte maintenant :\n{_cite(texte_apres)}")
    parties.append(
        "Si ce changement était prévu, vous n'avez rien à faire. Sinon, vérifiez-le"
        + (f" dans « {ou} »" if ou else "")
        + " et prévenez l'administrateur de l'application : le changement est aussi noté au journal."
    )
    corps = "\n\n".join(parties) + "\n\n" + (f"— {service}\n" if service else "") + (
        "(Avis envoyé automatiquement aux administrateurs de l'application et au délégué à la protection des "
        "données, sans lien.)"
    )
    sujet = f"Activités Seniors : {quoi}"
    code = emails_agents.AVIS_TEXTES
    return [
        emails_agents.mettre_en_file(compte, code, sujet, corps, destinataire=adresse) if compte is not None
        else emails_agents.mettre_en_file_adresse(adresse, code, sujet, corps)  # adresse du DPO sans compte
        for compte, adresse in destinataires(en_plus)
    ]
