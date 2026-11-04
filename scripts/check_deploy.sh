#!/usr/bin/env bash
# Contrôle de la configuration de production de Django (clés fictives) — sur le poste de développement.
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
cle() { python3 -c 'import secrets; print(secrets.token_urlsafe(64))'; }
SENIORS_ENV=production SENIORS_SECRET_KEY="$(cle)" SENIORS_TOTP_KEY="$(cle)" \
SENIORS_ALLOWED_HOSTS=seniors.exemple.fr SENIORS_SITE_URL=https://seniors.exemple.fr \
    .venv/bin/python manage.py check --deploy --fail-level WARNING
