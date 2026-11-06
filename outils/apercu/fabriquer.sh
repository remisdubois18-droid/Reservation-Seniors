#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — aperçu navigable de l'application, en un seul fichier HTML (sur le poste de développement).
#
#     outils/apercu/fabriquer.sh [HH:MM]
#
# Crée une base séparée « seniors_apercu » avec les données de démonstration (la base de développement n'est pas
# touchée), capture les écrans des quatre profils, l'écran de connexion et des exemples d'états après une action
# (récapitulatifs, séance annulée…), la page d'annulation d'une participante et des exemples d'e-mails, puis écrit
# dist/apercu-activites-seniors.html. L'horloge est figée au jeudi de la semaine en cours, à l'heure donnée (10:15
# par défaut : la séance du matin est en cours). Le fichier s'ouvre sans serveur dans un navigateur récent ; rien
# n'y est enregistré, sauf les remarques, gardées dans le navigateur.
# Connexion à PostgreSQL : variables SENIORS_DB_HOST, SENIORS_DB_USER, SENIORS_DB_PASSWORD et SENIORS_DB_PORT.
# =============================================================================
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
HEURE="${1:-10:15}"
[[ "$HEURE" =~ ^[0-2][0-9]:[0-5][0-9]$ ]] || { echo "Heure attendue au format HH:MM (par exemple 10:15)." >&2; exit 1; }
PYTHON=".venv/bin/python"
[[ -x "$PYTHON" ]] || { echo "Environnement .venv absent : voir docs/developpement.md." >&2; exit 1; }

export SENIORS_ENV=dev SENIORS_DEBUG=0 SENIORS_DB_NAME=seniors_apercu APERCU_HEURE="$HEURE"
export PGHOST="${SENIORS_DB_HOST:-localhost}" PGPORT="${SENIORS_DB_PORT:-5432}" PGUSER="${SENIORS_DB_USER:-postgres}"
export PGPASSWORD="${SENIORS_DB_PASSWORD:-}"
TRAVAIL="$(mktemp -d)"
trap 'rm -rf "${TRAVAIL:?}"' EXIT

echo "Base seniors_apercu (données de démonstration)…"
dropdb --if-exists seniors_apercu
createdb seniors_apercu
"$PYTHON" manage.py migrate -v 0
"$PYTHON" outils/apercu/capture.py --seed  # données créées à l'heure figée

echo "Capture des écrans (quelques minutes)…"
"$PYTHON" outils/apercu/capture.py "$TRAVAIL/pages.json" 2> "$TRAVAIL/journal.txt" || { cat "$TRAVAIL/journal.txt" >&2; exit 1; }
grep -E "pages$|^MANQUE|^ÉCHEC" "$TRAVAIL/journal.txt" || true

mkdir -p dist
python3 outils/apercu/construire.py "$TRAVAIL/pages.json" . dist/apercu-activites-seniors.html
