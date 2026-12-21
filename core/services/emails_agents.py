"""E-mails aux collègues (comptes de l'application) : par la même file d'envoi que les e-mails aux participants.

Aucun e-mail aux collègues ne part pendant une requête. La page répond tout de suite, dans le même temps que l'adresse
existe ou non, et une messagerie lente ou en panne ne bloque pas le site : la minuterie seniors-emails envoie la file
chaque minute (commande envoyer_emails), avec les nouvelles tentatives et le suivi de l'administration (« Suivre les
e-mails envoyés »).

Lien personnel (choisir son mot de passe…) : jamais gardé. La file garde le texte avec le repère LIEN à sa place ; le
lien est fabriqué au moment de l'envoi, pour le compte tel qu'il est alors, et n'existe qu'en mémoire. Ni la base, ni
l'écran de suivi, ni le journal ne le contiennent. L'e-mail ne part pas si le compte a changé entre-temps (désactivé,
autre adresse, autre mode de connexion).

Le suivi ne les montre qu'aux comptes concernés (codes_visibles) et ne permet pas de les renvoyer : pour un nouveau
lien d'accès, « Renvoyer le lien d'accès » depuis la fiche du collègue (droit de régler les comptes).

Pour un nouvel e-mail aux collègues : le déclarer dans GENRES (libellé du suivi, condition d'envoi, fabrique du lien
s'il en a un) et dans codes_visibles, puis appeler mettre_en_file(agent, code, sujet, corps).
"""

from dataclasses import dataclass

from core import timeutils
from core.models import EmailEnFile, ModeConnexion

# Repère du lien dans le texte gardé : c'est aussi ce que montre l'écran de suivi.
LIEN = "[lien personnel, masqué]"

MOT_DE_PASSE = "agent_mot_de_passe"
INVITATION = "agent_invitation"
BIENVENUE = "agent_bienvenue"
DEMANDE_DONNEES = "agent_demande_donnees"
# Audit du 21 décembre 2026 (DRO-02) : avis de sécurité, sans lien, à l'adresse du compte (l'ancienne si elle change).
AVIS_COMPTE = "agent_avis_compte"
# Audit du 21 décembre 2026 (DRO-06) : avis aux administrateurs et au DPO d'un changement de texte (core/services/
# avis_textes.py). Le DPO peut ne pas avoir de compte : l'e-mail part alors à son adresse, sans compte lié.
AVIS_TEXTES = "agent_avis_textes"


def _local_actif(agent):
    return agent.is_active and agent.mode_connexion == ModeConnexion.LOCAL


def _externe_actif(agent):
    return agent.is_active and agent.mode_connexion != ModeConnexion.LOCAL


def _adresse_dpo_connue(adresse):
    from core.services.textes_emails import adresse_dpo_connue

    return adresse_dpo_connue(adresse)


def _lien_mot_de_passe(agent):
    from accounts.mails import lien_mot_de_passe

    return lien_mot_de_passe(agent)


@dataclass(frozen=True)
class Genre:
    libelle: str
    # Le compte doit-il encore recevoir cet e-mail (vérifié juste avant chaque envoi) ?
    encore_utile: object
    # Fabrique du lien personnel (None : e-mail sans lien).
    lien: object = None
    # L'adresse du compte doit-elle être restée celle de la file ? (Non pour l'avis envoyé à l'ancienne adresse.)
    meme_adresse: bool = True
    # Peut partir à une adresse sans compte : fonction(adresse) qui dit, juste avant l'envoi, si cette adresse doit
    # encore le recevoir (None : jamais sans compte).
    sans_compte: object = None


GENRES = {
    MOT_DE_PASSE: Genre("Nouveau mot de passe (collègue)", _local_actif, _lien_mot_de_passe),
    INVITATION: Genre("Invitation (collègue)", _local_actif, _lien_mot_de_passe),
    BIENVENUE: Genre("Accès par l’annuaire ou Microsoft (collègue)", _externe_actif),
    DEMANDE_DONNEES: Genre("Demande sur les données personnelles (collègue habilité)",
                           lambda agent: agent.is_active and agent.donnees_personnelles),
    AVIS_COMPTE: Genre("Avis de sécurité sur un compte (collègue)", lambda agent: True, meme_adresse=False),
    AVIS_TEXTES: Genre("Avis de changement d’un texte (administrateurs et DPO)", lambda agent: agent.is_active,
                       meme_adresse=False, sans_compte=_adresse_dpo_connue),
}
LIBELLES = {code: genre.libelle for code, genre in GENRES.items()}


def est_pour_agent(code):
    return code in GENRES


def codes_visibles(droits):
    """Codes des e-mails aux collègues que ce compte voit dans le suivi : invitations, accès et mots de passe pour qui
    règle les comptes ; avis des demandes sur les données pour qui a « Données personnelles »."""
    codes = set()
    if droits.peut_gerer_comptes():
        codes |= {MOT_DE_PASSE, INVITATION, BIENVENUE, AVIS_COMPTE}
    if droits.peut_gerer_donnees_personnelles():
        codes.add(DEMANDE_DONNEES)
    if droits.peut_gerer_parametres() or droits.peut_gerer_donnees_personnelles():
        codes.add(AVIS_TEXTES)
    return codes


def codes_caches(droits):
    return set(GENRES) - codes_visibles(droits)


def mettre_en_file(agent, code, sujet, corps, destinataire=None):
    """Met l'e-mail en file pour le compte ; renvoie l'EmailEnFile. Un e-mail avec lien doit contenir le repère
    LIEN (une fois) : le lien y sera mis au moment de l'envoi. `destinataire` : une autre adresse que celle du compte
    (l'ancienne adresse, pour l'avis de sécurité), seulement pour un e-mail sans lien. `agent` peut être None pour un
    e-mail qui part à une adresse sans compte (Genre.sans_compte), avec `destinataire`."""
    genre = GENRES[code]
    if (genre.lien is not None) != (corps.count(LIEN) == 1):
        raise ValueError("Le repère du lien doit figurer une fois, et seulement dans un e-mail avec lien.")
    if agent is None and not (genre.sans_compte and destinataire):
        raise ValueError("Cet e-mail part à un compte.")
    return EmailEnFile.objects.create(
        code=code, agent=agent, destinataire=destinataire if destinataire and genre.lien is None else agent.email,
        sujet=" ".join(sujet.split())[:250], corps=corps,
        prochaine_tentative=timeutils.now(),
    )


def encore_utile(message):
    """Le compte existe, a toujours la même adresse et doit toujours recevoir cet e-mail."""
    agent = message.agent
    genre = GENRES[message.code]
    if agent is None and genre.sans_compte is not None:
        # Adresse sans compte (DPO) : encore la bonne ? Un compte supprimé entre-temps ne reçoit rien.
        return bool(genre.sans_compte(message.destinataire))
    if agent is None or (genre.meme_adresse and agent.email.lower() != message.destinataire.lower()):
        return False
    return bool(genre.encore_utile(agent))


def corps_a_envoyer(message):
    """Texte envoyé : celui de la file, avec le lien fabriqué à l'instant s'il en a un (jamais enregistré)."""
    genre = GENRES.get(message.code)
    if genre is None or genre.lien is None:
        return message.corps
    return message.corps.replace(LIEN, genre.lien(message.agent), 1)
