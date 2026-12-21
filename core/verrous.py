"""Verrou « une seule à la fois » pour les tâches planifiées (tâches de la nuit, envoi des e-mails).

Si une tâche est relancée alors que la précédente tourne encore (passage lent, relance à la main pendant le passage
du minuteur), la seconde ne fait rien : sans cela, les deux traiteraient les mêmes lignes et le journal compterait
en double.

Verrou consultatif de PostgreSQL (pg_try_advisory_lock), tenu par la connexion à la base pendant toute la tâche :
il ne bloque aucune table, ne dépend d'aucune transaction (chaque étape garde les siennes) et disparaît de lui-même
si le processus s'arrête brutalement.
"""

import contextlib
import zlib

from django.db import DatabaseError, connection


def _cle(nom):
    # Nombre fixe tiré du nom (le même d'une version à l'autre), dans l'espace des verrous propres à l'application.
    return zlib.crc32(f"activites-seniors:{nom}".encode()) & 0x7FFFFFFF


@contextlib.contextmanager
def tache_exclusive(nom):
    """`with tache_exclusive("taches_quotidiennes") as obtenu:` ; `obtenu` vaut False si la même tâche tourne déjà
    ailleurs (rien ne doit alors être fait)."""
    if connection.vendor != "postgresql":  # pragma: no cover - l'application ne tourne qu'avec PostgreSQL
        yield True
        return
    cle = _cle(nom)
    with connection.cursor() as curseur:
        curseur.execute("SELECT pg_try_advisory_lock(%s)", [cle])
        obtenu = curseur.fetchone()[0]
    try:
        yield obtenu
    finally:
        if obtenu:
            try:
                with connection.cursor() as curseur:
                    curseur.execute("SELECT pg_advisory_unlock(%s)", [cle])
            except DatabaseError:
                pass  # connexion perdue : PostgreSQL a déjà libéré le verrou avec elle
