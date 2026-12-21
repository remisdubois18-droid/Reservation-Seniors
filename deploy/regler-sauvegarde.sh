#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — copie de la base TOUTES LES HEURES pendant les heures d'ouverture (facultative).
#
# Par défaut, la base n'est copiée qu'une fois, chaque nuit à 1 h 30 : une panne en fin de journée peut faire perdre
# les saisies du jour. Avec la copie toutes les heures, on perd au plus une heure. Ces copies de la journée sont
# gardées 48 heures (celles de la nuit, 35 jours), dans /var/backups/seniors.
#
# À lancer en root (sans sudo : « su - » d'abord), depuis /opt/seniors/current ou le dossier de l'archive :
#     ./deploy/regler-sauvegarde.sh --etat                         dit si la copie toutes les heures est active
#     ./deploy/regler-sauvegarde.sh --activer                      l'active, du lundi au vendredi, de 8 h à 18 h
#     ./deploy/regler-sauvegarde.sh --activer --de 9 --a 17 --jours lun-sam
#     ./deploy/regler-sauvegarde.sh --desactiver                   revient à la seule copie de la nuit
#
# Options :
#   --de HEURE      première copie de la journée, à HEURE h 05 (0 à 23 ; 8 par défaut)
#   --a HEURE       dernière copie de la journée, à HEURE h 05 (0 à 23 ; 18 par défaut)
#   --jours JOURS   lun-ven (par défaut), lun-sam ou tous
#   --aide          cette aide
# Le réglage est gardé dans /etc/systemd/system/seniors-sauvegarde-horaire.timer.d/plage.conf : il reste en place
# après une mise à jour de l'application.
# =============================================================================
set -Eeuo pipefail
umask 022

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/lib/commun.sh
. "$DEPLOY_DIR/../scripts/lib/commun.sh"

MINUTEUR="seniors-sauvegarde-horaire.timer"
REGLAGE_DIR="/etc/systemd/system/$MINUTEUR.d"
ACTION=""
DE=8
A=18
JOURS="lun-ven"
while [[ $# -gt 0 ]]; do
    case "$1" in
        --etat) ACTION=etat; shift ;;
        --activer) ACTION=activer; shift ;;
        --desactiver) ACTION=desactiver; shift ;;
        --de) DE="${2:-}"; shift 2 || shift ;;
        --a) A="${2:-}"; shift 2 || shift ;;
        --jours) JOURS="${2:-}"; shift 2 || shift ;;
        --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echec "Option inconnue : $1 (voir --aide)" ;;
    esac
done
[[ -n "$ACTION" ]] || echec "Indiquez --etat, --activer ou --desactiver (voir --aide)."
exiger_root
[[ -f "/etc/systemd/system/$MINUTEUR" ]] \
    || echec "Copie toutes les heures inconnue de cette installation : mettez d'abord l'application à jour (partie A)."

case "$ACTION" in
    etat)
        if systemctl is-enabled --quiet "$MINUTEUR" 2>/dev/null; then
            ok "Copie toutes les heures : ACTIVE ($(sed -n 's/^OnCalendar=\(.\{1,\}\)/\1/p' \
                "$REGLAGE_DIR/plage.conf" 2>/dev/null | tail -n 1))."
            systemctl list-timers "$MINUTEUR" --no-pager 2>/dev/null | sed -n '1,2p' >&2 || true
        else
            ok "Copie toutes les heures : non active (seulement la copie de la nuit, à 1 h 30)."
        fi
        ;;
    activer)
        PLAGE="$(plage_sauvegarde_horaire "$JOURS" "$DE" "$A")" \
            || echec "Plage invalide : --de et --a de 0 à 23 (--de avant --a), --jours lun-ven, lun-sam ou tous."
        install -d -m 755 "$REGLAGE_DIR"
        printf '%s\n' "# Réglé par ./deploy/regler-sauvegarde.sh le $(date '+%d/%m/%Y %H:%M')." "[Timer]" \
            "OnCalendar=" "$PLAGE" > "$REGLAGE_DIR/plage.conf"
        chmod 644 "$REGLAGE_DIR/plage.conf"
        systemctl daemon-reload
        systemctl enable --now "$MINUTEUR" >/dev/null 2>&1
        systemctl restart "$MINUTEUR"
        ok "Copie toutes les heures activée : ${JOURS}, de $((10#$DE)) h 05 à $((10#$A)) h 05 (gardées 48 heures)."
        ;;
    desactiver)
        systemctl disable --now "$MINUTEUR" >/dev/null 2>&1 || true
        rm -rf -- "$REGLAGE_DIR"
        systemctl daemon-reload
        ok "Copie toutes les heures désactivée : seule reste la copie de la nuit (1 h 30)."
        ;;
esac
