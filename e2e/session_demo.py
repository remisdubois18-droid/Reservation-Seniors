"""Crée une session ouverte pour un compte de démonstration et affiche la valeur du cookie « seniors_session ».

Sert aux contrôles de bout en bout (e2e/accessibilite.js) sur une copie locale seulement :
    SENIORS_ENV=dev .venv/bin/python manage.py shell < e2e/session_demo.py
Le compte est celui de SENIORS_COMPTE (administrateur de démonstration si la variable est absente)."""
import os

from django.conf import settings
from django.contrib.auth import BACKEND_SESSION_KEY, HASH_SESSION_KEY, SESSION_KEY
from django.contrib.sessions.backends.db import SessionStore
from django.utils import timezone

from core.middleware import SESSION_ACTIVITE, SESSION_CONNEXION_LE, SESSION_MFA
from core.models import Agent

if settings.SENIORS_ENV not in ("dev", "test"):
    raise SystemExit("Réservé à une copie locale.")
agent = Agent.objects.get(email=os.environ.get("SENIORS_COMPTE", "admin@exemple.fr"))
session = SessionStore()
session[SESSION_KEY] = str(agent.pk)
session[BACKEND_SESSION_KEY] = "django.contrib.auth.backends.ModelBackend"
session[HASH_SESSION_KEY] = agent.get_session_auth_hash()
session[SESSION_MFA] = True
session[SESSION_CONNEXION_LE] = session[SESSION_ACTIVITE] = int(timezone.now().timestamp())
session.save()
print("SESSION=" + session.session_key)  # noqa: T201
