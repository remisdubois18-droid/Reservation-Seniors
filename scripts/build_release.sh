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
#   kit-RESSE-<version>.zip         LE KIT remis à la DSI, TOUT AU MÊME ENDROIT, rangé exactement comme celui de
#                                     Rendevo (le site du conservatoire) : un seul fichier pour mettre à jour, tout
#                                     réinstaller ou installer un serveur neuf. Copié dans /root du serveur, puis
#                                     « python3 -m zipfile -e kit-RESSE-<version>.zip /root » : tout arrive dans
#                                     /root/kit-RESSE-<version>, rien ailleurs, en deux parties :
#                                       LISEZMOI.txt     par où commencer ;
#                                       serveur/         ce qui sert sur le serveur : l'archive d'installation, les deux
#                                                        scripts de mise à jour SANS QUESTION, l'un pour l'application
#                                                        seule (Seniors-mise-a-jour-application-<version>.sh), l'autre
#                                                        pour le système seul (Seniors-mise-a-jour-systeme-<version>.sh),
#                                                        faits depuis scripts/mise-a-jour-automatique.sh (ils contiennent
#                                                        l'empreinte de l'archive d'installation), la fiche des valeurs propres à
#                                                        Montluçon (seniors-fiche-infos.sh), le fichier de réponses à
#                                                        remplir (reponses-modele.conf, produit par deploy/assistant.sh
#                                                        --modele) et SHA256SUMS (empreintes de tous ces fichiers) ;
#                                       documentation/   ce qui se lit : la procédure d'exploitation en Word, modifiable
#                                                        (PRJ-RESSE-Procedure-Exploitation-v1.0.docx), les guides en
#                                                        texte
#                                                        (PROCEDURE-INSTALLATION.md, GUIDE-INSTALLATION-SIMPLE.md,
#                                                        GUIDE-MISE-A-JOUR-SIMPLE.md, GUIDE-TOUT-EFFACER-ET-REINSTALLER.md,
#                                                        GUIDE-ADMINISTRATEUR.md), le dossier de projet en Word
#                                                        (docs/projet/PRJ-RESSE_*_v1.0.docx : conception fonctionnelle,
#                                                        DAT, guide développeur, guide utilisateur, RGPD, sauvegarde et
#                                                        restauration), inventaire-logiciel-CycloneDX.json
#                                                        (l'inventaire des bibliothèques de l'archive d'installation,
#                                                        lisible par machine, produit par cyclonedx-py depuis
#                                                        requirements.txt) et code-source/ (le code source complet, à
#                                                        conserver).
#   kit-RESSE-<version>.zip.sha256    l'empreinte SHA-256 du kit, à recopier dans la documentation de livraison (le kit
#                                     n'est pas signé : c'est cette empreinte, transmise à part, qui l'authentifie).
#
# Refuse de construire si l'arbre git a des modifications non validées. La version vient du fichier VERSION. Une même
# version reconstruite donne les mêmes archives et le même kit (dates figées à celle du dernier commit).
#
# Procédure d'exploitation : docs/exploitation/PRJ-RESSE-Procedure-Exploitation-v1.0.docx, au format de la procédure
# validée par la DSI pour Rendevo (PRJ-RESCO), mise telle quelle dans le kit (--sans-procedure : kit sans elle). Le
# dossier détaillé (docs/exploitation/dossier-exploitation.md, scripts/fabriquer-procedure-word.sh) reste dans le dépôt.
PROCEDURE_WORD="docs/exploitation/PRJ-RESSE-Procedure-Exploitation-v1.0.docx"
#
# Dossier de projet (Word, charte DSI) : docs/projet/, remis tel quel dans documentation/ du kit, dans cet ordre. Il
# reste hors de l'archive d'installation (inutile sur le serveur) et figure dans le code source complet.
DOSSIER_PROJET=(
    docs/projet/PRJ-RESSE_Dossier_Conception_Fonctionnelle_v1.0.docx
    docs/projet/PRJ-RESSE_Dossier_Architecture_Technique_DAT_v1.0.docx
    docs/projet/PRJ-RESSE_Guide_Developpeur_v1.0.docx
    docs/projet/PRJ-RESSE_Guide_Utilisateur_v1.0.docx
    docs/projet/PRJ-RESSE_Dossier_RGPD_DPD_v1.0.docx
    docs/projet/PRJ-RESSE_Fiche_Sauvegarde_Restauration_v1.0.docx
)
#
# Vérification du kit : il se vérifie tout seul sur le serveur, rien n'est à remettre à part. Une fois décompressé,
# « sha256sum -c SHA256SUMS » lancé dans serveur/ répond OK pour chaque fichier, et chacun des deux scripts de mise à
# jour vérifie l'archive avec l'empreinte écrite en lui.
#
# Outils du poste (requirements-dev.txt) : cyclonedx-py (inventaire CycloneDX), cherché dans .venv/bin, sinon
# indiqué par la variable CYCLONEDX_PY.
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
    # Vérifiée dès le début : la procédure au format validé par la DSI, au numéro de ce kit.
    [[ -f "$PROCEDURE_WORD" ]] || { echo "Procédure d'exploitation absente : $PROCEDURE_WORD." >&2; exit 1; }
    python3 -I - "$PROCEDURE_WORD" "kit-RESSE-$VERSION.zip" <<'PYEOF' ||
import sys, zipfile
texte = zipfile.ZipFile(sys.argv[1]).read("word/document.xml").decode("utf-8")
sys.exit(0 if sys.argv[2] in texte else 1)
PYEOF
        { echo "La procédure $PROCEDURE_WORD ne cite pas kit-RESSE-$VERSION.zip : mettez-la au numéro de ce kit." >&2
          exit 1; }
else
    echo " /!\\ --sans-procedure : le kit n'aura PAS la procédure d'exploitation. Ne le remettez pas à la DSI." >&2
fi
CYCLONEDX_PY="${CYCLONEDX_PY:-.venv/bin/cyclonedx-py}"
[[ -x "$CYCLONEDX_PY" ]] || { echo "cyclonedx-py introuvable ($CYCLONEDX_PY) : .venv/bin/pip install --require-hashes -r requirements-dev.txt" >&2; exit 1; }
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
git archive --format=tar --prefix="$NOM/" HEAD -- . ':!.github' ':!docs/maquette' ':!docs/projet' ':!outils' | tar -x -C "$TRAVAIL"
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

# --- 3. Scripts de mise à jour sans question : l'application seule, le système seul (faits pour cette version) ----------
# Deux scripts séparés, pour ne jamais devoir mettre à jour Debian en même temps que l'application (ni l'inverse).
SCRIPT_APPLI="Seniors-mise-a-jour-application-$VERSION.sh"
SCRIPT_SYSTEME="Seniors-mise-a-jour-systeme-$VERSION.sh"
EMPREINTE="$(sha256sum "dist/$NOM.tar.gz" | cut -c1-64)"
for partie in application systeme; do
    if [[ "$partie" == "application" ]]; then script="$SCRIPT_APPLI"; else script="$SCRIPT_SYSTEME"; fi
    echo "==> Script de mise à jour sans question ($partie) : $script" >&2
    # La version ne contient que des chiffres, lettres et « . _ + - » (contrôlé plus haut) : rien à protéger pour sed.
    sed -e "s/@VERSION@/$VERSION/g" -e "s/@EMPREINTE@/$EMPREINTE/g" -e "s/@PARTIE@/$partie/g" \
        scripts/mise-a-jour-automatique.sh > "$TRAVAIL/$script"
    if grep -qE '@(VERSION|EMPREINTE|PARTIE)@' "$TRAVAIL/$script" || ! grep -qxF "EMPREINTE=\"$EMPREINTE\"" "$TRAVAIL/$script" \
        || ! grep -qxF "VERSION=\"$VERSION\"" "$TRAVAIL/$script" || ! grep -qxF "PARTIE=\"$partie\"" "$TRAVAIL/$script" \
        || ! bash -n "$TRAVAIL/$script"; then
        echo "Script de mise à jour sans question mal formé (scripts/mise-a-jour-automatique.sh, partie $partie)." >&2
        exit 1
    fi
done

# --- 4. Le kit (.zip) remis à la DSI : tout au même endroit, en deux parties (comme celui du conservatoire) -------------
KIT="kit-RESSE-$VERSION.zip"
echo "==> Kit : dist/$KIT" >&2
KIT_DOSSIER="$TRAVAIL/kit"
KIT_SERVEUR="$KIT_DOSSIER/serveur"
KIT_DOC="$KIT_DOSSIER/documentation"
mkdir -p "$KIT_SERVEUR" "$KIT_DOC/code-source"
# Partie « serveur » : tout ce qui sert sur le serveur, vérifié par un SHA256SUMS qui lui est propre.
cp "dist/$NOM.tar.gz" "$KIT_SERVEUR/"
install -m 0755 "$TRAVAIL/$SCRIPT_APPLI" "$KIT_SERVEUR/$SCRIPT_APPLI"
install -m 0755 "$TRAVAIL/$SCRIPT_SYSTEME" "$KIT_SERVEUR/$SCRIPT_SYSTEME"
install -m 0755 scripts/seniors-fiche-infos.sh "$KIT_SERVEUR/seniors-fiche-infos.sh"
bash deploy/assistant.sh --modele > "$KIT_SERVEUR/reponses-modele.conf"
grep -q '^NOM_DU_SITE=' "$KIT_SERVEUR/reponses-modele.conf" \
    || { echo "Modèle du fichier de réponses vide ou incomplet (deploy/assistant.sh --modele)." >&2; exit 1; }
(cd "$KIT_SERVEUR" && sha256sum "$NOM.tar.gz" "$SCRIPT_APPLI" "$SCRIPT_SYSTEME" seniors-fiche-infos.sh reponses-modele.conf > SHA256SUMS)
# Partie « documentation » : ce qui se lit, et le code source complet à conserver.
cp "dist/$SOURCE_NOM.tar.gz" "$KIT_DOC/code-source/"
cp docs/exploitation/procedure-installation.md "$KIT_DOC/PROCEDURE-INSTALLATION.md"
cp docs/exploitation/guide-installation-simple.md "$KIT_DOC/GUIDE-INSTALLATION-SIMPLE.md"
cp docs/exploitation/procedure-mise-a-jour.md "$KIT_DOC/GUIDE-MISE-A-JOUR-SIMPLE.md"
cp docs/exploitation/repartir-de-zero.md "$KIT_DOC/GUIDE-TOUT-EFFACER-ET-REINSTALLER.md"
cp docs/utilisateur/guide-administrateur.md "$KIT_DOC/GUIDE-ADMINISTRATEUR.md"
PROCEDURE_NOM="(procédure d'exploitation en Word : absente de ce kit d'essai)"
if [[ "$PROCEDURE" == "1" ]]; then
    DOCX="$PROCEDURE_WORD"
    cp "$DOCX" "$KIT_DOC/"
    PROCEDURE_NOM="$(basename "$DOCX")"
fi
for doc in "${DOSSIER_PROJET[@]}"; do
    [[ -f "$doc" ]] || { echo "Document du dossier de projet absent : $doc." >&2; exit 1; }
    cp "$doc" "$KIT_DOC/"
done
# Inventaire des bibliothèques (CycloneDX, JSON) : exactement celles de requirements.txt, donc des roues de l'archive
# d'installation, avec leurs empreintes. Reproductible (date du dernier commit, sans numéro tiré au hasard) ; la
# version validée de requirements.txt (git show), jamais une copie de travail.
INVENTAIRE="$KIT_DOC/inventaire-logiciel-CycloneDX.json"
git show HEAD:requirements.txt > "$TRAVAIL/requirements.txt"
"$CYCLONEDX_PY" requirements --output-reproducible --mc-type application --of JSON -o "$INVENTAIRE.brut" \
    "$TRAVAIL/requirements.txt"
python3 -I - "$INVENTAIRE.brut" "$INVENTAIRE" "$VERSION" <<'PYEOF'
import json
import sys

source, destination, version = sys.argv[1:4]
with open(source, encoding="utf-8") as fichier:
    bom = json.load(fichier)
# L'application elle-même, sujet de l'inventaire.
bom.setdefault("metadata", {})["component"] = {
    "type": "application", "bom-ref": f"activites-seniors@{version}", "name": "Activités Seniors", "version": version,
}
if not bom.get("components"):
    sys.exit("Inventaire CycloneDX vide.")
with open(destination, "w", encoding="utf-8") as fichier:
    json.dump(bom, fichier, ensure_ascii=False, indent=2, sort_keys=True)
    fichier.write("\n")
PYEOF
rm -f "$INVENTAIRE.brut"
cat > "$KIT_DOSSIER/LISEZMOI.txt" <<EOF
Activités Seniors $VERSION : le kit complet
==========================================

Site : seniors.montlucon.fr. Tout est dans ce kit : mise à jour, réinstallation complète, serveur neuf, réglage d'une
partie. Sur le serveur, il se copie dans /root et se décompresse dans /root/kit-RESSE-$VERSION ; rien n'est rangé
ailleurs.

Le kit est rangé en deux parties :

  serveur/          CE QUI SERT SUR LE SERVEUR (on y travaille en root)
    $NOM.tar.gz
                    l'application et tous ses scripts : installation (deploy/assistant.sh), mise à jour, réglages
                    séparés (système, annuaire, ouverture vers l'extérieur, messagerie), désinstallation
    $SCRIPT_APPLI
                    la mise à jour sans question de l'APPLICATION seule (partie A)
    $SCRIPT_SYSTEME
                    la mise à jour sans question du SYSTÈME seul, Debian (partie A)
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
    PRJ-RESSE_Dossier_Conception_Fonctionnelle_v1.0.docx
                    le dossier de conception fonctionnelle : règles, parcours, schémas
    PRJ-RESSE_Dossier_Architecture_Technique_DAT_v1.0.docx
                    le dossier d'architecture technique (DAT) : serveur, flux, sécurité, schémas
    PRJ-RESSE_Guide_Developpeur_v1.0.docx
                    le guide développeur : où trouver et modifier une information dans le code
    PRJ-RESSE_Guide_Utilisateur_v1.0.docx
                    le guide utilisateur : l'utilisation au quotidien, et les demandes RGPD pour le DPO
    PRJ-RESSE_Dossier_RGPD_DPD_v1.0.docx
                    la fiche du registre RGPD et les éléments pour le DPO
    PRJ-RESSE_Fiche_Sauvegarde_Restauration_v1.0.docx
                    la sauvegarde, la restauration et la reprise après incident
    inventaire-logiciel-CycloneDX.json
                    l'inventaire des bibliothèques de l'application (format CycloneDX, lisible par machine), avec
                    leurs versions et empreintes
    code-source/    le code source complet, remis à chaque version : à conserver, inutile pour installer

Sur le serveur, en root (su -), toujours dans cet ordre :
  1. Décompresser le kit, puis entrer dans sa partie « serveur » :
         python3 -m zipfile -e kit-RESSE-$VERSION.zip /root && cd /root/kit-RESSE-$VERSION/serveur
  2. Vérifier le kit :
         sha256sum -c SHA256SUMS
     Chaque ligne doit se terminer par OK (ou Réussi). Autre chose : s'arrêter, ne rien installer, recopier le kit.
  3. Mettre à jour (partie A), une partie à la fois, chacune quand on le décide :
         bash $SCRIPT_APPLI      l'application seule (Debian n'est pas touché)
         bash $SCRIPT_SYSTEME      le système seul (l'application reste à sa version)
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
(cd dist && sha256sum "$KIT" > "$KIT.sha256")
echo "Empreinte du kit (dist/$KIT.sha256), à recopier dans la documentation de livraison : $(cut -c1-64 "dist/$KIT.sha256")"
