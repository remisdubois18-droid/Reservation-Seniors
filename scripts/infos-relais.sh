#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — informations à donner à la personne qui gère le relais de la DSI (Nginx Proxy Manager).
#
#     seniors-infos-relais          (en root ; installé dans /usr/local/bin par deploy/install.sh)
#     bash scripts/infos-relais.sh  (depuis le dossier de l'archive)
#
# Affiche le nom du site, l'adresse IPv4 interne du serveur (sans 127.0.0.1 ni les adresses de Docker), le protocole
# et le port à renseigner dans le relais : https / 443 (sans relais, ou liaison chiffrée avec le relais), http / 80
# (liaison en clair), et les lignes à coller dans le relais pour que son journal ne garde pas les liens personnels.
# Le mode est lu dans le site nginx installé (/etc/nginx/sites-enabled/seniors). Ne modifie rien.
# Options : --aide.
# =============================================================================
set -Eeuo pipefail

while [[ $# -gt 0 ]]; do
    case "$1" in
        --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "Option inconnue : $1 (voir --aide)" >&2; exit 1 ;;
    esac
done

# Lancé depuis l'archive : bibliothèque à côté ; installé dans /usr/local/bin : celle de la version en service.
LIB="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)/lib/commun.sh"
[[ -r "$LIB" ]] || LIB="/opt/seniors/current/scripts/lib/commun.sh"
[[ -r "$LIB" ]] || { echo "Activités Seniors n'est pas installé sur ce serveur ($LIB introuvable)." >&2; exit 1; }
# shellcheck source=scripts/lib/commun.sh
. "$LIB"
exiger_root
[[ -r "$SENIORS_ENV_FICHIER" ]] || echec "Activités Seniors n'est pas installé : $SENIORS_ENV_FICHIER introuvable."
[[ -e "$SENIORS_SITE_NGINX" ]] \
    || attention "Site nginx « seniors » absent ($SENIORS_SITE_NGINX) : installation faite avec --sans-nginx ?"

afficher_infos_relais "$(nom_du_site)" "$(relais_du_site "$SENIORS_SITE_NGINX")" "$(liaison_du_site "$SENIORS_SITE_NGINX")"
