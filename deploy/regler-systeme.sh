#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — préparer ou remettre en état SEULEMENT le système : tout ce qui est obligatoire pour que le site
# fonctionne, sans toucher aux réglages du site ni aux données.
#
# À lancer en root (sans sudo : « su - » d'abord), depuis le dossier de l'archive décompressée :
#     cd /root/kit-seniors-<version>/serveur/seniors-<version>
#     ./deploy/regler-systeme.sh
#
# Ce qu'il fait (peut être lancé avant l'installation, ou après, autant de fois que nécessaire) :
#   - contrôle le système : Debian 13, processeur x86-64 ;
#   - installe ou complète les paquets Debian : python3 et python3-venv (Python 3.13), postgresql et libpq5 (base de
#     données), nginx (serveur web), curl, openssl, ca-certificates, systemd-timesyncd (heure) ;
#   - démarre PostgreSQL (et nginx si Activités Seniors est installé) et les active au démarrage du serveur ;
#   - synchronise l'heure (serveurs de temps de la DSI, ou ceux de Debian) ;
#   - active, si demandé, les correctifs de sécurité automatiques de Debian (comme seniors-mise-a-jour-systeme) ;
#   - vérifie tout : paquets, Python 3.13, PostgreSQL, heure, correctifs automatiques, espace disque, et, si Activités
#     Seniors est installé, nginx et l'application (/sante).
# Il n'y a ni PHP ni autre langage à installer : l'application est écrite en Python, ses bibliothèques sont dans
# l'archive. La base d'Activités Seniors et sa configuration sont créées par l'installation complète
# (./deploy/assistant.sh). Même script, même rôle que pour Rendevo, le site du conservatoire.
#
# Options :
#   --serveurs-temps "NOM [NOM…]"   serveurs de temps de la DSI (sinon demandés, Entrée garde ceux déjà réglés ; --serveurs-temps "" = ceux de Debian)
#   --sans-correctifs-automatiques  ne touche pas aux correctifs automatiques (la DSI applique ses propres règles)
#   --oui                           aucune question (serveurs de temps : option ci-dessus, sinon ceux de Debian)
#   --aide                          affiche cette aide
# Journal : /root/seniors-regler-systeme-<date>.log
# =============================================================================
set -Eeuo pipefail
umask 022

OUI=0
AUTOMATIQUE=1
SERVEURS_TEMPS=""
SERVEURS_TEMPS_DONNES=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --oui) OUI=1; shift ;;
        --sans-correctifs-automatiques) AUTOMATIQUE=0; shift ;;
        --serveurs-temps) SERVEURS_TEMPS="${2:-}"; SERVEURS_TEMPS_DONNES=1; shift 2 || shift ;;
        --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "Option inconnue : $1 (voir --aide)" >&2; exit 1 ;;
    esac
done

RACINE_ARCHIVE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
# shellcheck source=scripts/lib/commun.sh
. "$RACINE_ARCHIVE/scripts/lib/commun.sh"
exiger_root
command -v apt-get >/dev/null || echec "apt-get introuvable : ce script est fait pour Debian."

JOURNAL="/root/seniors-regler-systeme-$(date +%Y%m%d-%H%M%S).log"
exec > >(tee -ai "$JOURNAL") 2>&1
info "Activités Seniors : réglage du système seul (journal : $JOURNAL)."
SYSTEMD=0
[[ -d /run/systemd/system ]] && SYSTEMD=1
export DEBIAN_FRONTEND=noninteractive
APT_OPTIONS=(-y -q -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold -o DPkg::Lock::Timeout=600)
PROBLEMES=0
probleme() { attention "$@"; PROBLEMES=$((PROBLEMES + 1)); }

# Un nom de serveur de temps : lettres, chiffres, points et tirets (ou une adresse IP).
serveurs_temps_valides() {
    local nom
    for nom in $1; do
        [[ "$nom" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$ ]] || return 1
    done
}

# --- 1. Le système ------------------------------------------------------------------------------------------------
info "1/6 Système"
if grep -qE '^VERSION_ID="?13' /etc/os-release 2>/dev/null; then
    ok "Debian 13."
else
    probleme "Ce serveur n'est pas une Debian 13 ($(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-inconnu}")) :" \
        "Activités Seniors est prévu pour Debian 13."
fi
if [[ "$(uname -m)" == "x86_64" ]]; then
    ok "Processeur x86-64."
else
    probleme "Processeur $(uname -m) : les bibliothèques livrées dans l'archive sont faites pour x86-64."
fi

# --- 2. Questions (toutes avant de modifier quoi que ce soit) ---------------------------------------------------------
CONF_TEMPS="/etc/systemd/timesyncd.conf.d/seniors.conf"
SERVEURS_TEMPS_ACTUELS=""
if [[ -f "$CONF_TEMPS" ]]; then
    SERVEURS_TEMPS_ACTUELS="$(sed -n 's/^NTP=//p' "$CONF_TEMPS" | tail -n 1)"
fi
if [[ "$SERVEURS_TEMPS_DONNES" == "0" ]]; then
    # Relancé sans --serveurs-temps : les serveurs déjà réglés sont gardés (Entrée les garde aussi).
    SERVEURS_TEMPS="$SERVEURS_TEMPS_ACTUELS"
    if [[ "$OUI" == "0" ]]; then
        if [[ -n "$SERVEURS_TEMPS_ACTUELS" ]]; then
            printf '\nServeurs de temps de la DSI, séparés par des espaces (Entrée : garder « %s ») : ' \
                "$SERVEURS_TEMPS_ACTUELS" >&2
        else
            printf '\nServeurs de temps de la DSI, séparés par des espaces (Entrée : ceux de Debian) : ' >&2
        fi
        read -r reponse_temps || reponse_temps=""
        [[ -n "$reponse_temps" ]] && SERVEURS_TEMPS="$reponse_temps"
    fi
fi
serveurs_temps_valides "$SERVEURS_TEMPS" || echec "Serveurs de temps mal écrits : « $SERVEURS_TEMPS »."
if [[ "$OUI" == "0" ]]; then
    info "Récapitulatif"
    info "    paquets Debian      : installés ou complétés (rien n'est retiré)"
    info "    heure               : ${SERVEURS_TEMPS:-serveurs de temps de Debian}"
    if [[ "$AUTOMATIQUE" == "1" ]]; then
        info "    correctifs auto     : activés"
    else
        info "    correctifs auto     : non touchés"
    fi
    confirmer "Appliquer ces réglages ?" || echec "Rien n'a été modifié."
fi

# --- 3. Paquets ---------------------------------------------------------------------------------------------------
info "2/6 Paquets Debian"
PAQUETS=(python3 python3-venv postgresql libpq5 nginx curl openssl ca-certificates systemd-timesyncd)
if [[ "${SENIORS_SANS_APT:-0}" != "1" ]]; then
    apt-get update -q >/dev/null || probleme "Liste des paquets non rafraîchie (miroir ou proxy de la DSI joignable ?)."
    apt-get "${APT_OPTIONS[@]}" install --no-install-recommends "${PAQUETS[@]}" >/dev/null \
        || echec "Installation des paquets impossible (détail : $JOURNAL). Vérifiez l'accès au miroir Debian."
fi
for paquet in "${PAQUETS[@]}"; do
    dpkg-query -W -f='${Status}' "$paquet" 2>/dev/null | grep -q 'install ok installed' \
        || probleme "Paquet $paquet absent."
done
if python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 13) else 1)' 2>/dev/null; then
    ok "Paquets présents, Python $(python3 -c 'import platform; print(platform.python_version())')."
else
    probleme "Python 3.13 ou plus récent est nécessaire (Debian 13)."
fi

# --- 4. Services --------------------------------------------------------------------------------------------------
info "3/6 Services"
INSTALLEE=0
[[ -L "$SENIORS_COURANTE" ]] && INSTALLEE=1
SERVICES=(postgresql)
[[ "$INSTALLEE" == "1" ]] && SERVICES+=(nginx)
if [[ "$SYSTEMD" == "1" ]]; then
    for service in "${SERVICES[@]}"; do
        systemctl enable --now "$service" >/dev/null 2>&1 || true
        if systemctl is-active --quiet "$service"; then
            ok "$service démarré, et au démarrage du serveur."
        else
            probleme "$service ne démarre pas : journalctl -u $service"
        fi
    done
else
    attention "systemd absent (conteneur ?) : services non vérifiés."
fi

# --- 5. Heure -----------------------------------------------------------------------------------------------------
info "4/6 Heure"
if [[ -n "$SERVEURS_TEMPS" ]]; then
    install -d -m 755 "$(dirname "$CONF_TEMPS")"
    printf '# Activités Seniors (deploy/regler-systeme.sh) : serveurs de temps de la DSI.\n[Time]\nNTP=%s\n' \
        "$SERVEURS_TEMPS" >"$CONF_TEMPS"
    chmod 644 "$CONF_TEMPS"
else
    rm -f -- "$CONF_TEMPS"
fi
if [[ "$SYSTEMD" == "1" ]]; then
    systemctl restart systemd-timesyncd >/dev/null 2>&1 || true
    timedatectl set-ntp true >/dev/null 2>&1 || true
    if [[ "$(timedatectl show -p NTP --value 2>/dev/null)" == "yes" ]]; then
        ok "Synchronisation de l'heure active (${SERVEURS_TEMPS:-serveurs de Debian}) ; heure : $(date '+%d/%m/%Y %H:%M')."
    else
        probleme "Synchronisation de l'heure inactive : timedatectl status"
    fi
fi

# --- 6. Correctifs automatiques -----------------------------------------------------------------------------------
info "5/6 Correctifs de sécurité automatiques"
if [[ "$AUTOMATIQUE" == "1" && "${SENIORS_SANS_APT:-0}" != "1" ]]; then
    export NEEDRESTART_SUSPEND=1
    apt-get "${APT_OPTIONS[@]}" install --no-install-recommends unattended-upgrades needrestart >/dev/null \
        || probleme "Installation de unattended-upgrades et needrestart impossible."
    cat >"$SENIORS_APT_AUTO" <<'FIN'
// Activités Seniors (deploy/regler-systeme.sh) : chaque jour, Debian rafraîchit la liste des mises à jour et
// installe tout seul ses correctifs (paquet unattended-upgrades, réglages de Debian dans 50unattended-upgrades).
APT::Periodic::Enable "1";
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
FIN
    chmod 644 "$SENIORS_APT_AUTO"
    install -d -m 755 "$(dirname "$SENIORS_NEEDRESTART")"
    cat >"$SENIORS_NEEDRESTART" <<'FIN'
# Activités Seniors (deploy/regler-systeme.sh) : après chaque mise à jour, redémarrer sans question les services qui
# utilisent encore une ancienne bibliothèque.
$nrconf{restart} = 'a';
FIN
    chmod 644 "$SENIORS_NEEDRESTART"
    if [[ "$SYSTEMD" == "1" ]]; then
        systemctl enable --now apt-daily.timer apt-daily-upgrade.timer >/dev/null 2>&1 || true
    fi
fi
if apt-config dump 2>/dev/null | maj_auto_dans_config; then
    ok "Correctifs automatiques actifs."
elif [[ "$AUTOMATIQUE" == "1" ]]; then
    probleme "Un autre réglage de ce serveur coupe les correctifs automatiques : voir avec la DSI."
else
    info "Correctifs automatiques non actifs (laissés à la DSI : --sans-correctifs-automatiques)."
fi

# --- 7. Contrôles -------------------------------------------------------------------------------------------------
info "6/6 Contrôles"
LIBRE_MO="$(df -Pm / | awk 'NR == 2 { print $4 }')"
if [[ "${LIBRE_MO:-0}" -ge 2048 ]]; then
    ok "Espace disque libre : ${LIBRE_MO} Mo."
else
    probleme "Peu d'espace disque libre : ${LIBRE_MO:-?} Mo (2 Go conseillés)."
fi
if [[ "$INSTALLEE" == "1" ]]; then
    if controle_sante; then
        ok "Activités Seniors répond (version $(version_de "$(readlink -f "$SENIORS_COURANTE")"))."
    else
        probleme "Activités Seniors installé mais ne répond pas : systemctl status seniors"
    fi
else
    info "Activités Seniors n'est pas encore installé : suite avec ./deploy/assistant.sh"
fi

echo >&2
if [[ "$PROBLEMES" == "0" ]]; then
    ok "Système prêt. Journal : $JOURNAL"
else
    attention "$PROBLEMES point(s) à revoir (ci-dessus). Journal : $JOURNAL"
    exit 2
fi
