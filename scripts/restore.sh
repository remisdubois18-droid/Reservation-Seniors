#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — restauration de la base à partir d'une copie de sécurité.
#
#     sudo /opt/seniors/current/scripts/restore.sh /var/backups/seniors/seniors-20261110-013000.dump
#
# ATTENTION : la base actuelle est REMPLACÉE par la copie ; tout ce qui a été saisi depuis est perdu.
# Une copie de l'état actuel est faite juste avant (préfixe « avant-restauration »).
# Les fiches anonymisées à la demande des personnes depuis la copie sont anonymisées de nouveau avant le redémarrage
# (liste gardée hors de la base : /var/lib/seniors-effacements/effacements.txt ; docs/exploitation/sauvegarde-restauration.md).
# L'application est arrêtée pendant la restauration, puis redémarrée et contrôlée.
# Options : --sans-redemarrage (utilisée par rollback.sh), --oui, --aide.
# =============================================================================
set -Eeuo pipefail

SCRIPTS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/lib/commun.sh
. "$SCRIPTS_DIR/lib/commun.sh"

FICHIER=""
REDEMARRER=1
while [[ $# -gt 0 ]]; do
    case "$1" in
        --sans-redemarrage) REDEMARRER=0; shift ;;
        --oui) OUI=1; shift ;;
        --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) FICHIER="$1"; shift ;;
    esac
done
exiger_root
[[ -f "$FICHIER" ]] || echec "Copie introuvable : $FICHIER"
pg_restore --list "$FICHIER" >/dev/null || echec "Copie illisible : $FICHIER"
attention "La base « $SENIORS_BASE » va être remplacée par $FICHIER."
confirmer "Confirmez-vous la restauration ?" || exit 0

systemctl stop seniors.service seniors-emails.timer seniors-quotidien.timer \
    seniors-emails.service seniors-quotidien.service 2>/dev/null || true
info "Copie de l'état actuel, au cas où"
"$SCRIPTS_DIR/backup.sh" --prefixe avant-restauration >/dev/null || attention "Copie préalable impossible."
info "Restauration"
runuser -u postgres -- dropdb --if-exists --force "$SENIORS_BASE"
runuser -u postgres -- createdb -O "$SENIORS_UTILISATEUR" -E UTF8 "$SENIORS_BASE"
runuser -u postgres -- pg_restore --no-owner --role="$SENIORS_UTILISATEUR" --dbname="$SENIORS_BASE" < "$FICHIER"
ok "Base restaurée."
if [[ "$REDEMARRER" == "1" ]]; then
    gerer migrate --noinput -v 0
    reappliquer_effacements
    systemctl start seniors.service seniors-emails.timer seniors-quotidien.timer
    if controle_sante; then
        ok "L'application répond."
    else
        echec "L'application ne répond pas : journalctl -u seniors -n 50"
    fi
fi
if [[ "$REDEMARRER" == "0" ]]; then
    # Retour arrière : deploy/rollback.sh réapplique les effacements avec la version remise en service.
    attention "Effacements pas encore réappliqués : avant de redémarrer l'application, lancez « seniors-manage \
reappliquer_effacements » (deploy/rollback.sh le fait lui-même)."
fi
