#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — mise à jour complète du serveur, SANS AUCUNE QUESTION : application @VERSION@, puis logiciels de
# Debian.
#
# Ce script est fabriqué pour une seule version par scripts/build_release.sh : il contient l'empreinte de l'archive
# seniors-@VERSION@.tar.gz, rangée avec lui dans le kit kit-RESSE-@VERSION@.zip. Rien à taper ni à comparer : cette
# empreinte est vérifiée toute seule.
#
# À lancer en root (sans sudo : « su - » d'abord), sur le serveur où Activités Seniors est déjà installé, une fois le
# kit décompressé dans /root :
#     cd /root/kit-RESSE-@VERSION@/serveur
#     bash Seniors-mise-a-jour-automatique-@VERSION@.sh
#
# L'archive seniors-@VERSION@.tar.gz est cherchée à côté de ce script, puis dans /root.
#
# Dans l'ordre :
#   1. empreinte de l'archive vérifiée : un kit abîmé ou modifié est refusé, et rien n'est changé ;
#   2. archive copiée et ouverte dans un dossier de root (/var/lib/seniors-mise-a-jour), vérifiée de nouveau ;
#   3. application mise à jour par deploy/upgrade.sh --oui : copie de sécurité de la base, nouvelle version, contrôle
#      du site ; en cas d'échec, l'ancienne version revient toute seule (rien à faire si la version en service est
#      déjà la @VERSION@) ;
#   4. logiciels de Debian mis à jour par scripts/mettre-a-jour-systeme.sh --oui (si le serveur joint les dépôts de
#      Debian ou le miroir de la DSI ; sinon rien n'est changé de ce côté) ;
#   5. redémarrage du serveur à la fin, seulement si Debian le demande (nouveau noyau) : le site est coupé environ une
#      minute.
#
# Options :
#   --sans-redemarrage   ne redémarre jamais le serveur (le bilan dit s'il faut le faire)
#   --sans-debian        ne met à jour que l'application (étape 4 sautée)
#   --aide               cette aide
#
# Journal : /var/log/seniors-mise-a-jour/ (un fichier par lancement).
#
# Codes de sortie : 0 tout est fait (ou déjà à jour) ; 1 une partie n'a pas pu se faire, sans dommage (kit absent ou
# refusé, application pas installée ici, dépôts de Debian injoignables, ancienne version remise en service) ;
# 2 INTERVENTION nécessaire (voir le bilan : base déjà modifiée par la nouvelle version, application qui ne répond
# plus…). Un kit plus ancien que la version en service est refusé (retour en arrière : deploy/rollback.sh).
#
# Sécurité : l'empreinte écrite dans ce script, comme « sha256sum -c SHA256SUMS » lancé avant lui dans le dossier du
# kit, repère une archive incomplète ou abîmée pendant une copie ; rien n'est à recevoir à part. Elle ne prouve pas que
# le kit vient de l'auteur (ce script voyage avec lui).
# =============================================================================
set -Eeuo pipefail
umask 077

# Valeurs écrites par scripts/build_release.sh.
VERSION="@VERSION@"
EMPREINTE="@EMPREINTE@"

# Emplacements (modifiables par variable d'environnement, pour les essais).
SENIORS_RACINE="${SENIORS_RACINE:-/opt/seniors}"
SENIORS_KIT_DOSSIERS="${SENIORS_KIT_DOSSIERS:-/root}"
SENIORS_MAJ_TRAVAIL="${SENIORS_MAJ_TRAVAIL:-/var/lib/seniors-mise-a-jour}"
SENIORS_MAJ_JOURNAUX="${SENIORS_MAJ_JOURNAUX:-/var/log/seniors-mise-a-jour}"

info() { printf '%s\n' "$*" >&2; }
arret() {
    printf '\nERREUR : %s\n' "$1" >&2
    printf "Rien n'a été modifié.\n" >&2
    exit 1
}

REDEMARRAGE=1
DEBIAN=1
while [[ $# -gt 0 ]]; do
    case "$1" in
        --sans-redemarrage) REDEMARRAGE=0; shift ;;
        --sans-debian) DEBIAN=0; shift ;;
        -h | --help | --aide)
            sed -n '3,/^# =====/p' "$(readlink -f "${BASH_SOURCE[0]}")" | sed 's/^# \{0,1\}//' | head -n -1
            exit 0
            ;;
        *) arret "Option inconnue : $1 (voir --aide)." ;;
    esac
done

# Le modèle lui-même (dans le dépôt ou dans une version installée) ne met rien à jour.
if [[ ! "$VERSION" =~ ^[0-9]+(\.[0-9]+){1,2}([A-Za-z0-9._+-]*)$ || ! "$EMPREINTE" =~ ^[0-9a-f]{64}$ ]]; then
    arret "Ce fichier est le modèle des scripts de mise à jour : utilisez Seniors-mise-a-jour-automatique-<version>.sh, rangé dans le kit de chaque version."
fi
[[ "$(id -u)" -eq 0 ]] || arret "Ce script doit être lancé en root : tapez « su - », puis relancez la commande."
for outil in sha256sum tar find; do
    command -v "$outil" >/dev/null 2>&1 || arret "Commande $outil introuvable sur ce serveur."
done

# --- Verrou et journal -----------------------------------------------------------------------------------------------
# Un seul lancement à la fois : un second effacerait le dossier de travail du premier.
install -d -m 0700 "$SENIORS_MAJ_TRAVAIL" "$SENIORS_MAJ_JOURNAUX"
exec 9>"$SENIORS_MAJ_TRAVAIL/.verrou"
command -v flock >/dev/null 2>&1 && { flock -n 9 || arret "Une mise à jour est déjà en cours sur ce serveur : attendez sa fin."; }
# Les 20 journaux les plus récents sont gardés.
find "$SENIORS_MAJ_JOURNAUX" -maxdepth 1 -type f -name '*.log' -printf '%T@ %p\n' 2>/dev/null | sort -rn \
    | tail -n +20 | cut -d' ' -f2- | while IFS= read -r ancien; do rm -f -- "$ancien"; done
JOURNAL="$SENIORS_MAJ_JOURNAUX/$(date +%Y%m%d-%H%M%S)-$VERSION.log"
# tee -i : un Ctrl-C n'arrête pas le journal avant le bilan.
exec > >(tee -ai "$JOURNAL") 2>&1

ARCHIVE_NOM="seniors-$VERSION.tar.gz"
info "Activités Seniors : mise à jour automatique vers la version $VERSION (sans question)."
info "Journal de cette mise à jour : $JOURNAL"

# --- 1. L'archive, vérifiée ------------------------------------------------------------------------------------------
ICI="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
CANDIDATS=()
if [[ -f "$ICI/$ARCHIVE_NOM" ]]; then CANDIDATS+=("$ICI/$ARCHIVE_NOM"); fi
for dossier in $SENIORS_KIT_DOSSIERS; do
    [[ -d "$dossier" ]] || continue
    while IFS= read -r -d '' fichier; do
        [[ "$fichier" == "$ICI/$ARCHIVE_NOM" ]] || CANDIDATS+=("$fichier")
    done < <(find "$dossier" -maxdepth 3 -type f -name "$ARCHIVE_NOM" -print0 2>/dev/null)
done
if [[ "${#CANDIDATS[@]}" -eq 0 ]]; then
    arret "Archive $ARCHIVE_NOM introuvable. Décompressez de nouveau le kit dans /root (python3 -m zipfile -e kit-RESSE-$VERSION.zip /root), puis relancez depuis le dossier /root/kit-RESSE-$VERSION/serveur."
fi
ARCHIVE=""
for fichier in "${CANDIDATS[@]}"; do
    if [[ "$(sha256sum "$fichier" | cut -c1-64)" == "$EMPREINTE" ]]; then
        ARCHIVE="$fichier"
        break
    fi
done
if [[ -z "$ARCHIVE" ]]; then
    info "Kit trouvé, mais pas celui attendu (abîmé pendant la copie, ou modifié) :"
    for fichier in "${CANDIDATS[@]}"; do info "    $fichier"; done
    arret "Recopiez le kit dans /root et décompressez-le de nouveau, puis relancez. Si cela continue, appelez la personne qui vous l'a remis."
fi
info "Kit vérifié : $ARCHIVE (empreinte conforme)."

if [[ ! -L "$SENIORS_RACINE/current" ]]; then
    arret "Activités Seniors n'est pas installé sur ce serveur : ce script met à jour une installation existante. Pour une première installation, suivez la partie C de la procédure d'exploitation (installer sur un serveur neuf)."
fi
AVANT="$(readlink -f "$SENIORS_RACINE/current")"
EN_SERVICE="$({ tr -d '[:space:]' <"$SENIORS_RACINE/current/VERSION"; } 2>/dev/null || true)"
info "Version en service : ${EN_SERVICE:-inconnue}."
if [[ -n "$EN_SERVICE" && "$EN_SERVICE" != "$VERSION" \
    && "$(printf '%s\n%s\n' "$VERSION" "$EN_SERVICE" | sort -V | head -n 1)" == "$VERSION" ]]; then
    arret "Ce kit ($VERSION) est plus ancien que la version en service ($EN_SERVICE) : il ne sert pas à revenir en arrière. Utilisez le kit de la version la plus récente (pour revenir en arrière : /opt/seniors/current/deploy/rollback.sh)."
fi

# --- 2. L'archive ouverte dans un dossier de root ----------------------------------------------------------------------
# Copie dans un dossier fermé aux autres comptes, vérifiée de nouveau : l'archive ne peut plus changer entre la
# vérification et l'ouverture. Les dossiers laissés par un lancement précédent (serveur redémarré) sont retirés.
find "$SENIORS_MAJ_TRAVAIL" -mindepth 1 -maxdepth 1 -type d -name 'automatique.*' -exec rm -rf -- '{}' + 2>/dev/null || true
TRAVAIL="$(mktemp -d "$SENIORS_MAJ_TRAVAIL/automatique.XXXXXX")"
trap 'rm -rf -- "$TRAVAIL"' EXIT
cp -- "$ARCHIVE" "$TRAVAIL/$ARCHIVE_NOM" 2>/dev/null ||
    arret "Copie de l'archive impossible dans $SENIORS_MAJ_TRAVAIL : place insuffisante sur le disque ?"
[[ "$(sha256sum "$TRAVAIL/$ARCHIVE_NOM" | cut -c1-64)" == "$EMPREINTE" ]] ||
    arret "L'archive a changé pendant la copie : relancez."
tar -xzf "$TRAVAIL/$ARCHIVE_NOM" -C "$TRAVAIL" --no-same-owner 2>/dev/null ||
    arret "L'archive ne s'ouvre pas : place insuffisante sur le disque ?"
rm -f -- "$TRAVAIL/$ARCHIVE_NOM"
SOURCE="$TRAVAIL/seniors-$VERSION"
[[ -f "$SOURCE/deploy/upgrade.sh" ]] ||
    arret "L'archive ne contient pas l'outil de mise à jour (deploy/upgrade.sh)."

# Empreinte du code de l'archive : la même que celle notée à l'installation (empreinte_code, scripts/lib/commun.sh).
# Une version en service au même numéro mais au code différent (ancienne version d'essai) est remplacée.
CODE_KIT="$(cd "$SOURCE" && find . -type f ! -path './wheels/*' ! -path './venv/*' ! -path './static_collected/*' \
    ! -path './.git/*' ! -path './dist/*' ! -name '.empreinte-code' ! -name '*.pyc' -print0 \
    | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -c1-12)"
CODE_EN_SERVICE="$(cat "$AVANT/.empreinte-code" 2>/dev/null || true)"

# --- 3. L'application -----------------------------------------------------------------------------------------------
APPLI="à jour"
CODE=0
if [[ "$EN_SERVICE" == "$VERSION" && "$CODE_EN_SERVICE" != "$CODE_KIT" ]]; then
    info "La version en service porte le numéro $VERSION mais son code est différent (ancienne version d'essai) : elle est remplacée."
fi
if [[ "$EN_SERVICE" == "$VERSION" && "$CODE_EN_SERVICE" == "$CODE_KIT" ]]; then
    info "✓ déjà à jour : la version $VERSION est en service, l'application n'est pas réinstallée."
    APPLI="déjà à jour ($VERSION)"
else
    info ""
    info "== Application : $EN_SERVICE → $VERSION"
    # Entrée vide (</dev/null) : aucune question ne peut attendre une réponse ; --oui y répond.
    rm -f "$SENIORS_RACINE/.base-modifiee-par-maj"
    if (cd "$SOURCE" && bash ./deploy/upgrade.sh --oui </dev/null); then
        APPLI="mise à jour vers $VERSION"
    else
        APRES="$(readlink -f "$SENIORS_RACINE/current" 2>/dev/null || true)"
        if [[ -e "$SENIORS_RACINE/.base-modifiee-par-maj" ]]; then
            # La nouvelle version a déjà changé la base : l'ancienne tourne sur une base qui n'est plus la sienne.
            APPLI="ÉCHEC : INTERVENTION nécessaire (base de données déjà modifiée par la $VERSION ; remettre la copie d'avant : /opt/seniors/current/deploy/rollback.sh --restaurer-base)"
            CODE=2
        elif [[ "$APRES" == "$AVANT" ]]; then
            APPLI="ÉCHEC : ancienne version $EN_SERVICE remise en service"
            CODE=1
        else
            APPLI="ÉCHEC : INTERVENTION nécessaire (version en service : $APRES)"
            CODE=2
        fi
    fi
fi

# --- 4. Debian -------------------------------------------------------------------------------------------------------
DEBIAN_BILAN="non fait (--sans-debian)"
A_REDEMARRER=0
if [[ "$DEBIAN" == "1" && "$CODE" -ne 2 ]]; then
    info ""
    info "== Debian seulement (logiciels du serveur)"
    SORTIE_DEBIAN="$TRAVAIL/debian.txt"
    if (umask 022 && bash "$SOURCE/scripts/mettre-a-jour-systeme.sh" --oui </dev/null 2>&1) | tee "$SORTIE_DEBIAN"; then
        DEBIAN_BILAN="à jour"
    elif grep -q 'NE RÉPOND PAS' "$SORTIE_DEBIAN"; then
        DEBIAN_BILAN="fait, mais l'application NE RÉPOND PAS (systemctl restart seniors, puis journalctl -u seniors -n 100)"
        CODE=2
    else
        DEBIAN_BILAN="pas fait ou incomplet (voir ci-dessus : dépôts de Debian injoignables ?)"
        [[ "$CODE" -ne 0 ]] || CODE=1
    fi
    if grep -q 'Redémarrage du serveur *: À FAIRE' "$SORTIE_DEBIAN"; then A_REDEMARRER=1; fi
elif [[ "$CODE" -eq 2 ]]; then
    DEBIAN_BILAN="non fait (l'application demande d'abord une intervention)"
fi

# --- Bilan -----------------------------------------------------------------------------------------------------------
info ""
info "  Bilan de la mise à jour automatique :"
info "    Application            : $APPLI"
info "    Debian                 : $DEBIAN_BILAN"
if [[ "$A_REDEMARRER" == "1" && "$REDEMARRAGE" == "1" && "$CODE" -eq 0 ]]; then
    info "    Redémarrage            : maintenant (nouveau noyau ; le site revient seul en 2 minutes)"
else
    case "$A_REDEMARRER" in
        1) info "    Redémarrage            : À FAIRE à un moment calme (systemctl reboot)" ;;
        *) info "    Redémarrage            : pas nécessaire." ;;
    esac
fi
info "    Journal                : $JOURNAL"
case "$CODE" in
    0) info "Mise à jour automatique terminée." ;;
    1) info "Une partie n'a pas pu se faire, sans dommage : voir le bilan ci-dessus." ;;
    *) info "INTERVENTION nécessaire : voir le bilan ci-dessus, puis envoyer le journal à l'auteur." ;;
esac
if [[ "$A_REDEMARRER" == "1" && "$REDEMARRAGE" == "1" && "$CODE" -eq 0 ]]; then
    info "Redémarrage du serveur maintenant."
    rm -rf -- "$TRAVAIL"
    systemctl reboot
fi
exit "$CODE"
