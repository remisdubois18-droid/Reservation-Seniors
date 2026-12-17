#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — fabrique la livraison dans dist/ (sur le poste de développement, avec Internet).
#
#     scripts/build_release.sh                   livraison complète (dépôt git propre exigé)
#     scripts/build_release.sh --sans-procedure
#                                                kit SANS la procédure d'exploitation en Word (poste sans les outils
#                                                ci-dessous, intégration continue) : à ne jamais remettre à la DSI
#     scripts/build_release.sh --aide
#
# Produit dans dist/ :
#   seniors-<version>.tar.gz          archive à INSTALLER : le code de la version validée (git archive de HEAD, tous les
#                                     tests compris, dont le test de bout en bout e2e/ ; sans l'intégration continue
#                                     .github/, le prototype de l'auteur docs/maquette/ ni les outils de développement
#                                     outils/) et les bibliothèques Python (« roues », dossier wheels/) téléchargées et
#                                     vérifiées par leurs empreintes : installation sans Internet sur le serveur.
#                                     Plateforme préférée : manylinux2014 (celle de l'inventaire de
#                                     THIRD-PARTY-NOTICES.md) ; manylinux_2_26/2_28 pour les paquets publiés seulement
#                                     ainsi.
#   seniors-<version>-source.tar.gz   code source COMPLET de la version validée, sans les roues : c'est la « remise du
#                                     code source à chaque version » de la convention.
#   SHA256SUMS                        empreintes des deux archives.
#   kit-seniors-<version>.zip         LE KIT remis à la DSI, TOUT AU MÊME ENDROIT, rangé exactement comme celui de
#                                     Rendevo (le site du conservatoire) : un seul fichier pour mettre à jour, tout
#                                     réinstaller ou installer un serveur neuf. Copié dans /root du serveur, puis
#                                     « python3 -m zipfile -e kit-seniors-<version>.zip /root » : tout arrive dans
#                                     /root/kit-seniors-<version>, rien ailleurs, en deux parties :
#                                       LISEZMOI.txt     par où commencer ;
#                                       serveur/         ce qui sert sur le serveur : l'archive d'installation, le script
#                                                        de mise à jour SANS QUESTION
#                                                        Seniors-mise-a-jour-automatique-<version>.sh (fait depuis
#                                                        scripts/mise-a-jour-automatique.sh : il contient l'empreinte de
#                                                        l'archive d'installation), la fiche des valeurs propres à
#                                                        Montluçon (seniors-fiche-infos.sh), le fichier de réponses à
#                                                        remplir (reponses-modele.conf, produit par deploy/assistant.sh
#                                                        --modele) et SHA256SUMS (empreintes de tous ces fichiers) ;
#                                       documentation/   ce qui se lit : la procédure d'exploitation en Word, modifiable
#                                                        (DSI_Procedure-Exploitation-Seniors_v<X.Y>.docx, faite par
#                                                        scripts/fabriquer-procedure-word.sh), les guides en texte
#                                                        (PROCEDURE-INSTALLATION.md, GUIDE-INSTALLATION-SIMPLE.md,
#                                                        GUIDE-MISE-A-JOUR-SIMPLE.md, GUIDE-TOUT-EFFACER-ET-REINSTALLER.md,
#                                                        GUIDE-ADMINISTRATEUR.md) et code-source/ (le code source complet,
#                                                        à conserver).
#
# Refuse de construire si l'arbre git a des modifications non validées. La version vient du fichier VERSION. Une même
# version reconstruite donne les mêmes archives (dates figées à celle du dernier commit) ; le document Word, lui, porte
# sa date de fabrication : l'empreinte du kit change donc à chaque construction, pas celles des archives.
#
# Procédure d'exploitation : docs/exploitation/dossier-exploitation.md, mise en Word selon la charte documentaire de la
# DSI. Outils nécessaires sur le poste qui construit : pandoc et python-docx (requirements-dev.txt) ; absents, la
# construction s'arrête au début (sauf avec --sans-procedure).
#
# Vérification du kit : il se vérifie tout seul sur le serveur, rien n'est à remettre à part. Une fois décompressé,
# « sha256sum -c SHA256SUMS » lancé dans serveur/ répond OK pour chaque fichier, et le script de mise à jour vérifie
# l'archive avec l'empreinte écrite en lui.
# =============================================================================
set -Eeuo pipefail
umask 022
cd "$(dirname "${BASH_SOURCE[0]}")/.."

PROCEDURE=1
while [[ $# -gt 0 ]]; do
    case "$1" in
        --sans-procedure) PROCEDURE=0; shift ;;
        -h | --aide | --help) sed -n '3,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' | head -n -1; exit 0 ;;
        *) echo "Option inconnue : $1 (voir --aide)." >&2; exit 1 ;;
    esac
done

git rev-parse --is-inside-work-tree >/dev/null 2>&1 \
    || { echo "Pas de dépôt git ici : voir « Livrer une version » dans docs/developpement.md." >&2; exit 1; }
[[ -z "$(git status --porcelain)" ]] || { echo "Modifications non validées : faites « git commit » d'abord." >&2; exit 1; }
# Les textes juridiques font partie de la livraison : pas d'archive sans eux.
for obligatoire in LICENSE THIRD-PARTY-NOTICES.md docs/juridique/convention-mise-a-disposition.md; do
    git cat-file -e "HEAD:$obligatoire" 2>/dev/null || { echo "$obligatoire manque dans la version validée." >&2; exit 1; }
done
VERSION="$(tr -d '[:space:]' < VERSION)"
[[ "$VERSION" =~ ^[0-9]+(\.[0-9]+){1,2}([A-Za-z0-9._+-]*)$ ]] || { echo "VERSION invalide : « $VERSION »." >&2; exit 1; }
if [[ "$PROCEDURE" == "1" ]]; then
    # Vérifié dès le début : inutile de télécharger les roues pour s'arrêter à la fin.
    scripts/fabriquer-procedure-word.sh --verifier || { echo "La procédure d'exploitation en Word ne peut pas être" \
        "fabriquée sur ce poste (outils absents ci-dessus). Installez-les, ou construisez avec --sans-procedure" \
        "(kit à ne pas remettre à la DSI)." >&2; exit 1; }
else
    echo " /!\\ --sans-procedure : le kit n'aura PAS la procédure d'exploitation. Ne le remettez pas à la DSI." >&2
fi
SOURCE_DATE_EPOCH="$(git log -1 --format=%ct)"
export SOURCE_DATE_EPOCH

NOM="seniors-$VERSION"
SOURCE_NOM="$NOM-source"
TRAVAIL="$(mktemp -d)"
trap 'rm -rf "${TRAVAIL:?}"' EXIT
mkdir -p dist

# emballer DOSSIER_PARENT NOM FICHIER : archive reproductible (ordre trié, propriétaires neutres, date figée, gzip sans
# horodatage).
emballer() {
    tar -C "$1" --sort=name --owner=0 --group=0 --numeric-owner --mtime="@$SOURCE_DATE_EPOCH" -cf - "$2" \
        | gzip -n -9 > "$3"
}

# --- 1. Archive d'installation : code et roues ------------------------------------------------------------------------
echo "==> Archive d'installation $NOM.tar.gz" >&2
git archive --format=tar --prefix="$NOM/" HEAD -- . ':!.github' ':!docs/maquette' ':!outils' | tar -x -C "$TRAVAIL"
python3 -m pip download --quiet --require-hashes --only-binary=:all: --no-deps \
    --platform manylinux2014_x86_64 --platform manylinux_2_17_x86_64 \
    --platform manylinux_2_26_x86_64 --platform manylinux_2_28_x86_64 \
    --python-version 3.13 --implementation cp --dest "$TRAVAIL/$NOM/wheels" -r requirements.txt
emballer "$TRAVAIL" "$NOM" "dist/$NOM.tar.gz"

# --- 2. Archive du code source complet ---------------------------------------------------------------------------------
echo "==> Code source complet $SOURCE_NOM.tar.gz" >&2
mkdir -p "$TRAVAIL/source"
git archive --format=tar --prefix="$SOURCE_NOM/" HEAD | tar -x -C "$TRAVAIL/source"
emballer "$TRAVAIL/source" "$SOURCE_NOM" "dist/$SOURCE_NOM.tar.gz"
(cd dist && sha256sum "$NOM.tar.gz" "$SOURCE_NOM.tar.gz" > SHA256SUMS)

# Pièces juridiques présentes dans les deux archives.
for archive in "$NOM" "$SOURCE_NOM"; do
    tar tzf "dist/$archive.tar.gz" > "$TRAVAIL/contenu.lst"
    for obligatoire in LICENSE THIRD-PARTY-NOTICES.md docs/juridique/convention-mise-a-disposition.md; do
        grep -qxF "$archive/$obligatoire" "$TRAVAIL/contenu.lst" \
            || { echo "L'archive $archive.tar.gz ne contient pas $obligatoire." >&2; exit 1; }
    done
done

# --- 3. Script de mise à jour sans question (fait pour cette version seulement) ---------------------------------------
SCRIPT_AUTO="Seniors-mise-a-jour-automatique-$VERSION.sh"
echo "==> Script de mise à jour sans question : $SCRIPT_AUTO" >&2
EMPREINTE="$(sha256sum "dist/$NOM.tar.gz" | cut -c1-64)"
# La version ne contient que des chiffres, lettres et « . _ + - » (contrôlé plus haut) : rien à protéger pour sed.
sed -e "s/@VERSION@/$VERSION/g" -e "s/@EMPREINTE@/$EMPREINTE/g" scripts/mise-a-jour-automatique.sh > "$TRAVAIL/$SCRIPT_AUTO"
if grep -qE '@(VERSION|EMPREINTE)@' "$TRAVAIL/$SCRIPT_AUTO" || ! grep -qxF "EMPREINTE=\"$EMPREINTE\"" "$TRAVAIL/$SCRIPT_AUTO" \
    || ! grep -qxF "VERSION=\"$VERSION\"" "$TRAVAIL/$SCRIPT_AUTO" || ! bash -n "$TRAVAIL/$SCRIPT_AUTO"; then
    echo "Script de mise à jour sans question mal formé (scripts/mise-a-jour-automatique.sh)." >&2
    exit 1
fi

# --- 4. Le kit (.zip) remis à la DSI : tout au même endroit, en deux parties (comme celui du conservatoire) -------------
KIT="kit-seniors-$VERSION.zip"
echo "==> Kit : dist/$KIT" >&2
KIT_DOSSIER="$TRAVAIL/kit"
KIT_SERVEUR="$KIT_DOSSIER/serveur"
KIT_DOC="$KIT_DOSSIER/documentation"
mkdir -p "$KIT_SERVEUR" "$KIT_DOC/code-source"
# Partie « serveur » : tout ce qui sert sur le serveur, vérifié par un SHA256SUMS qui lui est propre.
cp "dist/$NOM.tar.gz" "$KIT_SERVEUR/"
install -m 0755 "$TRAVAIL/$SCRIPT_AUTO" "$KIT_SERVEUR/$SCRIPT_AUTO"
install -m 0755 scripts/seniors-fiche-infos.sh "$KIT_SERVEUR/seniors-fiche-infos.sh"
bash deploy/assistant.sh --modele > "$KIT_SERVEUR/reponses-modele.conf"
grep -q '^NOM_DU_SITE=' "$KIT_SERVEUR/reponses-modele.conf" \
    || { echo "Modèle du fichier de réponses vide ou incomplet (deploy/assistant.sh --modele)." >&2; exit 1; }
(cd "$KIT_SERVEUR" && sha256sum "$NOM.tar.gz" "$SCRIPT_AUTO" seniors-fiche-infos.sh reponses-modele.conf > SHA256SUMS)
# Partie « documentation » : ce qui se lit, et le code source complet à conserver.
cp "dist/$SOURCE_NOM.tar.gz" "$KIT_DOC/code-source/"
cp docs/exploitation/procedure-installation.md "$KIT_DOC/PROCEDURE-INSTALLATION.md"
cp docs/exploitation/guide-installation-simple.md "$KIT_DOC/GUIDE-INSTALLATION-SIMPLE.md"
cp docs/exploitation/procedure-mise-a-jour.md "$KIT_DOC/GUIDE-MISE-A-JOUR-SIMPLE.md"
cp docs/exploitation/repartir-de-zero.md "$KIT_DOC/GUIDE-TOUT-EFFACER-ET-REINSTALLER.md"
cp docs/utilisateur/guide-administrateur.md "$KIT_DOC/GUIDE-ADMINISTRATEUR.md"
PROCEDURE_NOM="(procédure d'exploitation en Word : absente de ce kit d'essai)"
if [[ "$PROCEDURE" == "1" ]]; then
    DOCX="$(scripts/fabriquer-procedure-word.sh --sortie "$TRAVAIL/procedure" | tail -n 1)"
    [[ -f "$DOCX" ]] || { echo "Procédure d'exploitation non fabriquée (scripts/fabriquer-procedure-word.sh)." >&2; exit 1; }
    cp "$DOCX" "$KIT_DOC/"
    PROCEDURE_NOM="$(basename "$DOCX")"
fi
cat > "$KIT_DOSSIER/LISEZMOI.txt" <<EOF
Activités Seniors $VERSION : le kit complet
==========================================

Site : seniors.montlucon.fr. Tout est dans ce kit : mise à jour, réinstallation complète, serveur neuf, réglage d'une
partie. Sur le serveur, il se copie dans /root et se décompresse dans /root/kit-seniors-$VERSION ; rien n'est rangé
ailleurs.

Le kit est rangé en deux parties :

  serveur/          CE QUI SERT SUR LE SERVEUR (on y travaille en root)
    $NOM.tar.gz
                    l'application et tous ses scripts : installation (deploy/assistant.sh), mise à jour, réglages
                    séparés (système, annuaire, ouverture vers l'extérieur, messagerie), désinstallation
    $SCRIPT_AUTO
                    la mise à jour sans question (partie A)
    seniors-fiche-infos.sh
                    la fiche des valeurs propres à Montluçon, relevée sur le serveur (ne modifie rien)
    reponses-modele.conf
                    le fichier de réponses, pour une installation sans question
    SHA256SUMS      les empreintes de tous ces fichiers (vérification du kit)

  documentation/    CE QUI SE LIT (sur un poste, ou imprimé)
    $PROCEDURE_NOM
                    la procédure d'exploitation (Word, modifiable), à suivre étape par étape :
                      partie A : mettre à jour sans rien effacer (cas normal)
                      partie B : tout effacer et réinstaller
                      partie C : installer sur un serveur neuf
                      partie D : relais Nginx Proxy Manager de la DSI
                      partie E : annuaire de la collectivité (une seule page de connexion)
    PROCEDURE-INSTALLATION.md, GUIDE-INSTALLATION-SIMPLE.md, GUIDE-MISE-A-JOUR-SIMPLE.md,
    GUIDE-TOUT-EFFACER-ET-REINSTALLER.md
                    les mêmes opérations, en texte
    GUIDE-ADMINISTRATEUR.md
                    l'utilisation de l'administration (collègues et droits, réglages), à remettre à la personne qui
                    administre le site
    code-source/    le code source complet, remis à chaque version : à conserver, inutile pour installer

Sur le serveur, en root (su -), toujours dans cet ordre :
  1. Décompresser le kit, puis entrer dans sa partie « serveur » :
         python3 -m zipfile -e kit-seniors-$VERSION.zip /root && cd /root/kit-seniors-$VERSION/serveur
  2. Vérifier le kit :
         sha256sum -c SHA256SUMS
     Chaque ligne doit se terminer par OK (ou Réussi). Autre chose : s'arrêter, ne rien installer, recopier le kit.
  3. Mettre à jour (partie A) :
         bash $SCRIPT_AUTO
     Pour tout le reste (réinstaller, installer, régler une partie), décompresser l'application :
         tar xzf $NOM.tar.gz && cd $NOM
     puis la suite de la procédure d'exploitation (par exemple ./deploy/assistant.sh ou ./deploy/regler-annuaire.sh).
EOF

# Fichiers (et sous-dossiers) rangés dans un dossier de même nom que le .zip (sans .zip), dates figées : « python3 -m zipfile -e kit.zip
# /root » donne un seul dossier /root/<nom du kit>, rien d'autre. Module zipfile de Python : aucun outil de plus.
rm -f "dist/$KIT"
python3 -I - "$KIT_DOSSIER" "dist/$KIT" "$SOURCE_DATE_EPOCH" <<'PYEOF'
import os
import sys
import time
import zipfile

source, destination, epoch = sys.argv[1], sys.argv[2], int(sys.argv[3])
stamp = time.gmtime(max(epoch, 315532800))[:6]  # le format zip ne connaît pas les dates d'avant 1980
dossier = os.path.basename(destination)[: -len(".zip")] + "/"
provisoire = destination + ".en-cours"
def ajouter_dossier(kit, nom):
    info = zipfile.ZipInfo(nom, date_time=stamp)
    info.external_attr = (0o40755 << 16) | 0x10
    kit.writestr(info, b"")


with zipfile.ZipFile(provisoire, "w") as kit:
    ajouter_dossier(kit, dossier)
    for racine, dossiers, fichiers in os.walk(source):
        dossiers.sort()
        relatif = os.path.relpath(racine, source)
        prefixe = dossier if relatif == "." else dossier + relatif.replace(os.sep, "/") + "/"
        for nom in dossiers:
            ajouter_dossier(kit, prefixe + nom + "/")
        for nom in sorted(fichiers):
            info = zipfile.ZipInfo(prefixe + nom, date_time=stamp)
            # Les archives .tar.gz sont déjà compressées : rangées telles quelles.
            info.compress_type = zipfile.ZIP_STORED if nom.endswith(".gz") else zipfile.ZIP_DEFLATED
            info.external_attr = (0o755 if nom.endswith(".sh") else 0o644) << 16
            with open(os.path.join(racine, nom), "rb") as fichier:
                kit.writestr(info, fichier.read())
os.replace(provisoire, destination)
PYEOF

echo "Archive d'installation : dist/$NOM.tar.gz ($(du -h "dist/$NOM.tar.gz" | cut -f1))"
echo "Code source complet    : dist/$SOURCE_NOM.tar.gz ($(du -h "dist/$SOURCE_NOM.tar.gz" | cut -f1))"
echo "Kit à remettre         : dist/$KIT ($(du -h "dist/$KIT" | cut -f1)) — il contient tout, rien d'autre à envoyer."
echo "Contenu du kit         : $(python3 -I -c 'import sys, zipfile; print(", ".join(n.split("/", 1)[1] for n in zipfile.ZipFile(sys.argv[1]).namelist() if not n.endswith("/")))' "dist/$KIT")"
cat dist/SHA256SUMS
echo "Empreinte du kit, pour mémoire : $(sha256sum "dist/$KIT" | cut -c1-64)"
