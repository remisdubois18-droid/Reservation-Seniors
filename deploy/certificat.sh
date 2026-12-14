#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — installer ou remplacer le certificat HTTPS.
#
# À lancer en root (sans sudo : « su - » d'abord), depuis le dossier de l'archive décompressée ou depuis
# /opt/seniors/current, sur un serveur où Activités Seniors est déjà installé (./deploy/install.sh) :
#     ./deploy/certificat.sh
#
# Fichiers donnés par la DSI (.pfx avec son mot de passe, ou .crt/.pem/.cer + .key, et la chaîne), déposés par
# exemple dans /root/ ; ou certificat de test. Contrôles : lisible, même paire que la clé, non expiré, fait pour le
# nom du site. L'ancien est gardé à côté (*.ancien-<date>), nginx est rechargé. Derrière le relais de la DSI, le
# certificat est dans le relais : le script le rappelle et s'arrête.
#
# C'est ./deploy/install.sh --changer-certificat : mêmes questions, mêmes contrôles, mêmes options (--oui, --reponses FICHIER ;
# ./deploy/install.sh --aide). Réponses gardées dans /root/seniors-installation.conf (jamais un mot de passe).
# =============================================================================
set -Eeuo pipefail
case "${1:-}" in
    --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
esac
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/install.sh" --changer-certificat "$@"
