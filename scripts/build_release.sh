#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — fabrique l'archive de livraison dans dist/ (sur le poste de développement).
#
#     scripts/build_release.sh
#
# dist/seniors-<version>.tar.gz contient : le code de la version validée (git archive de HEAD, tous les tests compris,
# dont le test de bout en bout e2e/ ; sans l'intégration continue .github/, le prototype de l'auteur
# docs/maquette/ ni les outils de développement outils/), les bibliothèques Python (« roues ») téléchargées et vérifiées par leurs
# empreintes (installation sans Internet sur le serveur), et dist/SHA256SUMS. Plateforme préférée : manylinux2014
# (celle de l'inventaire de THIRD-PARTY-NOTICES.md) ; manylinux_2_26/2_28 pour les paquets publiés seulement ainsi.
# Refuse de construire si l'arbre git a des modifications non validées.
# =============================================================================
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
git rev-parse --is-inside-work-tree >/dev/null 2>&1 \
    || { echo "Pas de dépôt git ici : voir « Livrer une version » dans docs/developpement.md." >&2; exit 1; }
[[ -z "$(git status --porcelain)" ]] || { echo "Modifications non validées : faites « git commit » d'abord." >&2; exit 1; }
# Les textes juridiques font partie de la livraison : pas d'archive sans eux.
for obligatoire in LICENSE THIRD-PARTY-NOTICES.md docs/juridique/convention-mise-a-disposition.md; do
    git cat-file -e "HEAD:$obligatoire" 2>/dev/null || { echo "$obligatoire manque dans la version validée." >&2; exit 1; }
done
VERSION="$(tr -d '[:space:]' < VERSION)"
NOM="seniors-$VERSION"
TRAVAIL="$(mktemp -d)"
trap 'rm -rf "${TRAVAIL:?}"' EXIT
git archive --format=tar --prefix="$NOM/" HEAD -- . ':!.github' ':!docs/maquette' ':!outils' | tar -x -C "$TRAVAIL"
python3 -m pip download --quiet --require-hashes --only-binary=:all: --no-deps \
    --platform manylinux2014_x86_64 --platform manylinux_2_17_x86_64 \
    --platform manylinux_2_26_x86_64 --platform manylinux_2_28_x86_64 \
    --python-version 3.13 --implementation cp --dest "$TRAVAIL/$NOM/wheels" -r requirements.txt
mkdir -p dist
tar -C "$TRAVAIL" -czf "dist/$NOM.tar.gz" "$NOM"
(cd dist && sha256sum "$NOM.tar.gz" > SHA256SUMS)
echo "Archive : dist/$NOM.tar.gz"
cat dist/SHA256SUMS
