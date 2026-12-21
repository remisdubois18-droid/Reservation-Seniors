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
ACTIVATION = "agent_activation"
ALERTE_SECURITE = "alerte_securite"
# Audit du 21 décembre 2026 (DRO-06) : avis aux administrateurs et au DPO d'un changement de texte (core/services/
# textes_emails.py). Le DPO peut ne pas avoir de compte : l'e-mail part alors à son adresse (mettre_en_file_adresse).
AVIS_TEXTES = "agent_avis_textes"


def _local_actif(agent):
    return agent.is_active and agent.mode_connexion == ModeConnexion.LOCAL


def _externe_actif(agent):
    return agent.is_active and agent.mode_connexion != ModeConnexion.LOCAL


def _adresse_dpo_connue(adresse):
    from core.services.textes_emails import adresse_dpo_connue

    return adresse_dpo_connue(adresse)


def _lien_invitation(agent):
    from accounts.mails import lien_mot_de_passe

    return lien_mot_de_passe(agent)


def _lien_oubli(agent):
    """« Mot de passe oublié » : lien valable 1 heure, à compter de l'envoi (AUT-06)."""
    from accounts.mails import lien_mot_de_passe

    return lien_mot_de_passe(agent, oubli=True)


def _lien_activation(agent):
    from accounts import activation

    return activation.lien(agent)


def _activation_utile(agent):
    from accounts import activation

    return agent.is_active and not agent.a_double_authentification and activation.ouverte(agent)


@dataclass(frozen=True)
class Genre:
    libelle: str
    # Le compte doit-il encore recevoir cet e-mail (vérifié juste avant chaque envoi) ?
    encore_utile: object
    # Fabrique du lien personnel (None : e-mail sans lien).
    lien: object = None
    # L'adresse du compte doit-elle être restée celle de la file ? (Non pour l'avis envoyé à l'ancienne adresse.)
    meme_adresse: bool = True
    # E-mail qui peut partir vers une adresse sans compte (adresse des alertes de sécurité).
    vers_adresse: bool = False
    # Lien facultatif (accès par l'annuaire ou Microsoft : lien d'activation seulement si elle reste à faire).
    lien_facultatif: bool = False
    # E-mail vers une adresse sans compte : fonction(adresse) qui dit, juste avant l'envoi, si cette adresse doit encore
    # le recevoir (None : toujours).
    adresse_encore_valable: object = None


GENRES = {
    MOT_DE_PASSE: Genre("Nouveau mot de passe (collègue)", _local_actif, _lien_oubli),
    INVITATION: Genre("Invitation (collègue)", _local_actif, _lien_invitation),
    BIENVENUE: Genre("Accès par l’annuaire ou Microsoft (collègue)", _externe_actif, _lien_activation,
                     lien_facultatif=True),
    DEMANDE_DONNEES: Genre("Demande sur les données personnelles (collègue habilité)",
                           lambda agent: agent.is_active and agent.donnees_personnelles),
    AVIS_COMPTE: Genre("Avis de sécurité sur un compte (collègue)", lambda agent: True, meme_adresse=False),
    ACTIVATION: Genre("Lien d’activation de la double authentification (collègue)", _activation_utile,
                      _lien_activation),
    ALERTE_SECURITE: Genre("Alerte de sécurité : essais de connexion en série", lambda agent: agent.is_active,
                           vers_adresse=True),
    AVIS_TEXTES: Genre("Avis de changement d’un texte (administrateurs et DPO)", lambda agent: agent.is_active,
                       meme_adresse=False, vers_adresse=True, adresse_encore_valable=_adresse_dpo_connue),
}
LIBELLES = {code: genre.libelle for code, genre in GENRES.items()}


def est_pour_agent(code):
    return code in GENRES


def codes_visibles(droits):
    """Codes des e-mails aux collègues que ce compte voit dans le suivi : invitations, accès et mots de passe pour qui
    règle les comptes ; avis des demandes sur les données pour qui a « Données personnelles »."""
    codes = set()
    if droits.peut_gerer_comptes():
        codes |= {MOT_DE_PASSE, INVITATION, BIENVENUE, AVIS_COMPTE, ACTIVATION, ALERTE_SECURITE}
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
    (l'ancienne adresse, pour l'avis de sécurité), seulement pour un e-mail sans lien. Sans compte :
    mettre_en_file_adresse."""
    genre = GENRES[code]
    avec_lien = corps.count(LIEN) == 1
    if corps.count(LIEN) > 1 or (genre.lien is None and avec_lien) or (
            genre.lien is not None and not avec_lien and not genre.lien_facultatif):
        raise ValueError("Le repère du lien doit figurer une fois, et seulement dans un e-mail avec lien.")
    if agent is None:
        raise ValueError("Cet e-mail part à un compte (sans compte : mettre_en_file_adresse).")
    return EmailEnFile.objects.create(
        code=code, agent=agent, destinataire=destinataire if destinataire and genre.lien is None else agent.email,
        sujet=" ".join(sujet.split())[:250], corps=corps,
        prochaine_tentative=timeutils.now(),
    )


def mettre_en_file_adresse(adresse, code, sujet, corps):
    """Met en file un e-mail sans lien vers une adresse qui n'est pas celle d'un compte (alerte de sécurité vers
    l'adresse réglée par l'administrateur)."""
    genre = GENRES[code]
    if not genre.vers_adresse or LIEN in corps:
        raise ValueError("Cet e-mail ne peut partir que vers un compte.")
    return EmailEnFile.objects.create(
        code=code, destinataire=adresse, sujet=" ".join(sujet.split())[:250], corps=corps,
        prochaine_tentative=timeutils.now(),
    )


def encore_utile(message):
    """Le compte existe, a toujours la même adresse et doit toujours recevoir cet e-mail."""
    agent = message.agent
    genre = GENRES[message.code]
    if agent is None and genre.vers_adresse:
        # Adresse sans compte : encore la bonne ? (Avis des textes : un compte supprimé entre-temps ne reçoit rien.)
        return genre.adresse_encore_valable is None or bool(genre.adresse_encore_valable(message.destinataire))
    if agent is None or (genre.meme_adresse and agent.email.lower() != message.destinataire.lower()):
        return False
    if genre.lien_facultatif and LIEN in message.corps and not _activation_utile(agent):
        return False  # lien d'activation devenu inutile (activée, ou plus de 72 heures)
    return bool(genre.encore_utile(agent))


def corps_a_envoyer(message):
    """Texte envoyé : celui de la file, avec le lien fabriqué à l'instant s'il en a un (jamais enregistré)."""
    genre = GENRES.get(message.code)
    if genre is None or genre.lien is None or LIEN not in message.corps:
        return message.corps
    return message.corps.replace(LIEN, genre.lien(message.agent), 1)
