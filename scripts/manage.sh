#!/usr/bin/env bash
# =============================================================================
# seniors-manage — lance une commande de l'application sous l'utilisateur « seniors », avec sa configuration.
# Installé dans /usr/local/bin/seniors-manage. Exemples :
#     sudo seniors-manage createadmin --email prenom.nom@exemple.fr --nom "Prénom Nom"
#     sudo seniors-manage resetmfa --email prenom.nom@exemple.fr
#     sudo seniors-manage check --deploy
# =============================================================================
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo "À lancer avec sudo." >&2; exit 1; }
# La configuration est lue par systemd exactement comme pour le service (EnvironmentFile), jamais par bash.
exec systemd-run --quiet --wait --pipe --collect --uid=seniors --gid=seniors \
    --working-directory=/opt/seniors/current -p EnvironmentFile=/etc/seniors/seniors.env \
    -E PYTHONDONTWRITEBYTECODE=1 -E PYTHONUNBUFFERED=1 \
    -- /opt/seniors/current/venv/bin/python manage.py "$@"
