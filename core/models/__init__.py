"""Modèle de données d'Activités Seniors (section 6 des exigences).

Les objets exposés dans les adresses le sont par un identifiant interne non devinable (champ `uuid`).
Dates et heures stockées en UTC, affichées en heure de Paris (core/timeutils.py).
"""

from core.models.comptes import (
    CHAMPS_DROITS,
    ORDRE_NIVEAU,
    AccesCoordonnees,
    Agent,
    CodeSecours,
    DemandeMotDePasse,
    DroitSecteur,
    EssaiAppareil,
    FreinConnexion,
    FreinReseau,
    ModeConnexion,
    ModeleDroits,
    Niveau,
    SessionAgent,
    TentativeConnexion,
)
from core.models.inscriptions import Inscription, SerieInscriptions
from core.models.journal import Consultation, Evenement
from core.models.parametres import (
    AContacter,
    EmailAutomatique,
    EmailEnFile,
    EnvoiAutomatique,
    ModeleEmail,
    Parametres,
)
from core.models.participants import Adhesion, DemandeDonnees, Participant
from core.models.pointage import (
    CorrectionPointage,
    EnvoiHorsConnexion,
    FeuillePointage,
    LignePointage,
    OuverturePointage,
)
from core.models.referentiels import Activite, Ensemble, Formule, Intervenant, Lieu
from core.models.seances import Seance

__all__ = [
    "CHAMPS_DROITS",
    "ORDRE_NIVEAU",
    "AContacter",
    "AccesCoordonnees",
    "Activite",
    "Adhesion",
    "Agent",
    "CodeSecours",
    "Consultation",
    "CorrectionPointage",
    "DemandeDonnees",
    "DroitSecteur",
    "EmailAutomatique",
    "EmailEnFile",
    "Ensemble",
    "EnvoiAutomatique",
    "EnvoiHorsConnexion",
    "Evenement",
    "FeuillePointage",
    "Formule",
    "Inscription",
    "Intervenant",
    "LignePointage",
    "Lieu",
    "ModeConnexion",
    "ModeleDroits",
    "ModeleEmail",
    "Niveau",
    "OuverturePointage",
    "Parametres",
    "Participant",
    "Seance",
    "SerieInscriptions",
    "TentativeConnexion",
    "DemandeMotDePasse",
    "EssaiAppareil",
    "FreinConnexion",
    "FreinReseau",
    "SessionAgent",
]
