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
cd /opt/seniors/current
# shellcheck disable=SC2016  # le « $@ » est développé par le bash lancé sous l'utilisateur seniors
exec runuser -u seniors -- bash -c 'set -a; . /etc/seniors/seniors.env; set +a; exec ./venv/bin/python manage.py "$@"' \
    seniors-manage "$@"
