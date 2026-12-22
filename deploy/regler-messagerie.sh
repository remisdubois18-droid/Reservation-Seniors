#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — envoi des e-mails (relais SMTP de la collectivité).
#
# À lancer en root (sans sudo : « su - » d'abord), depuis le dossier de l'archive décompressée ou depuis
# /opt/seniors/current, sur un serveur où Activités Seniors est déjà installé (./deploy/assistant.sh) :
#     ./deploy/regler-messagerie.sh
#
# Serveur du relais, port, identifiant et mot de passe (saisie masquée ; Entrée garde celui en place), adresse et nom
# de l'expéditeur, adresse prévenue des pannes et des alertes de sécurité, puis e-mail de test
# (scripts/tester-email.sh). Si le test échoue, les réglages d'avant peuvent être remis.
#
# C'est ./deploy/install.sh --messagerie : mêmes questions, mêmes contrôles, mêmes options (--oui, --reponses FICHIER ;
# ./deploy/install.sh --aide). Réponses gardées dans /root/seniors-installation.conf (jamais un mot de passe).
# =============================================================================
set -Eeuo pipefail
case "${1:-}" in
    --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
esac
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/install.sh" --messagerie "$@"
