"""Point d'entrée WSGI (gunicorn)."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "seniors.settings")
application = get_wsgi_application()
