"""Écriture dans le journal (qui a fait quoi et quand). Toute action sensible appelle `noter`.

Le résumé ne contient JAMAIS le nom d'un participant : la personne est reliée par `participant` et son nom est
affiché à la lecture, ce qui permet l'anonymisation (droit à l'effacement) sans réécrire le journal.
"""

import contextvars

from core.models import Evenement

C = Evenement.Categorie

# Aperçu « Voir comme » en cours dans la requête (posé par core/voir_comme.py) : {"agent_reel", "libelle"} ou None.
VOIR_COMME = contextvars.ContextVar("voir_comme_en_cours", default=None)


def _agent_et_ip(acteur):
    """`acteur` : une requête (agent connecté et adresse IP), un agent, ou None (tâche automatique)."""
    if acteur is None:
        return None, None
    user = getattr(acteur, "user", None)
    if user is not None:  # requête
        agent = user if getattr(user, "is_authenticated", False) else None
        return agent, getattr(acteur, "client_ip", None)
    return acteur, None


def noter(acteur, categorie, action, resume, *, participant=None, seance=None, cible_agent=None, details=None,
          libelle=None):
    """`libelle` remplace « Tâche automatique » quand l'action ne vient pas d'un agent (par exemple la personne
    qui annule avec le lien de son e-mail)."""
    agent, ip = _agent_et_ip(acteur)
    apercu = VOIR_COMME.get()
    if apercu is not None:
        # Pendant un aperçu « Voir comme », tout ce qui est noté l'est au nom de l'agent réel, jamais de la cible.
        agent = apercu["agent_reel"]
        resume = f"{resume} (pendant l’aperçu « Voir comme » {apercu['libelle']})"
        details = {**(details or {}), "voir_comme": apercu["libelle"]}
    return Evenement.objects.create(
        agent=agent,
        agent_libelle=(agent.nom_complet if agent else (libelle or "Tâche automatique")),
        categorie=categorie,
        action=action,
        resume=resume[:400],
        participant=participant,
        seance=seance,
        cible_agent=cible_agent,
        details=details or {},
        ip=ip,
    )


def libelle_seance(seance):
    """« Gym douce du 10/11/2026 à 9h30 » (sans donnée personnelle)."""
    debut = seance.heure_debut
    return f"{seance.activite.nom} du {seance.date:%d/%m/%Y} à {debut.hour}h{debut.minute:02d}"
