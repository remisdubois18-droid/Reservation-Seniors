#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — ouverture du site sur l'extérieur (Internet).
#
# À lancer en root (sans sudo : « su - » d'abord), depuis le dossier de l'archive décompressée ou depuis
# /opt/seniors/current, sur un serveur où Activités Seniors est déjà installé (./deploy/assistant.sh) :
#     ./deploy/regler-ouverture.sh
#
# Pour publier le site sur Internet, ou changer cette publication : nom public du site (ex. seniors.ville.fr),
# relais de la DSI (Nginx Proxy Manager) éventuel, certificat HTTPS (sans relais). Le script met à jour l'adresse des
# liens envoyés par e-mail (SENIORS_SITE_URL), le nom accepté (SENIORS_ALLOWED_HOSTS) et le site nginx (l'ancien
# est gardé à côté), puis contrôle la page de connexion. Il affiche à la fin ce qui reste à faire par la DSI (DNS
# public, pare-feu, relais) et les informations à donner à la personne qui gère le relais.
# Options utiles : --server-name NOM, --frontal IP[,IP…] (adresse du relais).
# Remplacer seulement le certificat HTTPS (fin de validité) : ./deploy/install.sh --changer-certificat.
#
# C'est ./deploy/install.sh --ouverture : mêmes questions, mêmes contrôles, mêmes options (--oui, --reponses FICHIER ;
# ./deploy/install.sh --aide). Réponses gardées dans /root/seniors-installation.conf (jamais un mot de passe).
# =============================================================================
set -Eeuo pipefail
case "${1:-}" in
    --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
esac
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/install.sh" --ouverture "$@"
