#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — retour à la version précédente.
#
#     sudo /opt/seniors/current/deploy/rollback.sh                    # code seulement
#     sudo /opt/seniors/current/deploy/rollback.sh --restaurer-base   # code + base d'avant la mise à jour
#
# Sans option, seul le code revient en arrière (suffisant si la mise à jour n'a pas modifié la base).
# Avec --restaurer-base, la base est remise dans l'état de la sauvegarde faite par upgrade.sh juste avant la
# mise à jour : les saisies faites depuis sont PERDUES (le script le rappelle et demande confirmation).
# Options : --version DOSSIER (version précise), --oui, --aide.
# =============================================================================
set -Eeuo pipefail

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/lib/commun.sh
. "$DEPLOY_DIR/../scripts/lib/commun.sh"

RESTAURER=0
VERSION_CIBLE=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --restaurer-base) RESTAURER=1; shift ;;
        --version) VERSION_CIBLE="${2:-}"; shift 2 ;;
        --oui) OUI=1; shift ;;
        --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echec "Option inconnue : $1" ;;
    esac
done
exiger_root

if [[ -z "$VERSION_CIBLE" ]]; then
    [[ -f "$SENIORS_RACINE/.version-precedente" ]] || echec "Version précédente inconnue : utilisez --version."
    VERSION_CIBLE="$(cat "$SENIORS_RACINE/.version-precedente")"
fi
[[ -d "$VERSION_CIBLE" ]] || VERSION_CIBLE="$SENIORS_VERSIONS/$VERSION_CIBLE"
[[ -d "$VERSION_CIBLE" ]] || echec "Version introuvable : $VERSION_CIBLE"

if [[ "$RESTAURER" == "1" ]] && ! sait_reappliquer_effacements "$VERSION_CIBLE" && effacements_notes; then
    # La base d'avant la mise à jour ferait revenir des personnes anonymisées depuis, et cette version ne sait pas
    # refaire leur effacement : rien n'est changé.
    echec "Retour avec la base impossible vers $(version_de "$VERSION_CIBLE") : des fiches ont été anonymisées à la \
demande des personnes ($SENIORS_EFFACEMENTS) et cette version ne sait pas refaire ces effacements. Rien n'a été \
changé. Faites le retour arrière sans --restaurer-base, ou demandez à l'auteur."
fi
info "Retour à $(version_de "$VERSION_CIBLE") ($VERSION_CIBLE)"
confirmer "Continuer ?" || exit 0
if [[ "$RESTAURER" == "1" ]]; then
    SAUVEGARDE="$(cat "$SENIORS_RACINE/.derniere-sauvegarde-avant-maj")"
    attention "La base va être remise à l'état du $(stat -c %y "$SAUVEGARDE" | cut -d. -f1) : les saisies faites depuis seront perdues."
    confirmer "Restaurer la base ?" || exit 0
    systemctl stop seniors.service
    OUI=1 "$DEPLOY_DIR/../scripts/restore.sh" "$SAUVEGARDE" --sans-redemarrage
fi
activer_version "$VERSION_CIBLE"
if [[ "$RESTAURER" == "1" ]]; then
    # Base remise à l'état d'avant la mise à jour : les anonymisations faites depuis sont refaites.
    reappliquer_effacements
fi
systemctl restart seniors.service
systemctl start seniors-emails.timer seniors-quotidien.timer
if controle_sante; then
    ok "Retour arrière terminé."
else
    echec "L'application ne répond pas : journalctl -u seniors -n 50"
fi
