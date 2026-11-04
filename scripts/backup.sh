#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — copie de sécurité de la base (format personnalisé de pg_dump, compressé).
#
#     sudo /opt/seniors/current/scripts/backup.sh          (lancé aussi chaque nuit par seniors-sauvegarde.timer)
#
# Écrit /var/backups/seniors/seniors-AAAAMMJJ-HHMMSS.dump (lisible par root seul) et affiche son chemin.
# Garde les copies des 35 derniers jours (variable SENIORS_GARDER_JOURS). La configuration du serveur
# (/etc/seniors/seniors.env, qui contient les clés) n'est PAS dans cette copie : sauvegardez-la à part
# (docs/exploitation/sauvegarde-restauration.md).
# Options : --prefixe TEXTE (ex. « avant-maj »), --aide.
# =============================================================================
set -Eeuo pipefail
umask 077

# shellcheck source=scripts/lib/commun.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/commun.sh"

PREFIXE="seniors"
while [[ $# -gt 0 ]]; do
    case "$1" in
        --prefixe) PREFIXE="seniors-${2:-}"; shift 2 ;;
        --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echec "Option inconnue : $1" ;;
    esac
done
exiger_root
install -d -m 700 "$SENIORS_SAUVEGARDES"
FICHIER="$SENIORS_SAUVEGARDES/$PREFIXE-$(date +%Y%m%d-%H%M%S).dump"
runuser -u postgres -- pg_dump --format=custom --no-owner --dbname="$SENIORS_BASE" > "$FICHIER.partiel"
mv "$FICHIER.partiel" "$FICHIER"
# Vérification : la copie doit être lisible par pg_restore.
pg_restore --list "$FICHIER" >/dev/null || echec "Copie illisible : $FICHIER"
find "$SENIORS_SAUVEGARDES" -name 'seniors-*.dump' -mtime +"${SENIORS_GARDER_JOURS:-35}" -delete
echo "$FICHIER"
