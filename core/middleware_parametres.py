"""Paramètres du service lus en base une seule fois par requête (voir Parametres.charger)."""

from core.models.parametres import parametres_en_memoire


class ParametresEnMemoireMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        with parametres_en_memoire():
            return self.get_response(request)
