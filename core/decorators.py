"""Décorateur de contrôle des droits pour les vues (voir core/permissions.py)."""

import functools

from django.core.exceptions import PermissionDenied


def exige(test):
    """`test` reçoit `request.droits` et renvoie vrai si l'écran est autorisé ; sinon refus propre (403)."""

    def decorateur(vue):
        @functools.wraps(vue)
        def enveloppe(request, *args, **kwargs):
            if not test(request.droits):
                raise PermissionDenied
            return vue(request, *args, **kwargs)

        return enveloppe

    return decorateur
