#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — correctifs de sécurité de tout le serveur, sauf l'application : Debian, nginx, PostgreSQL,
# OpenSSL, Python, noyau…
#
#     seniors-mise-a-jour-systeme              (en root ; installée dans /usr/local/bin par deploy/install.sh)
#     bash scripts/mettre-a-jour-systeme.sh    (depuis le dossier de l'archive)
#
# Déroulé :
#   1. cherche les mises à jour de Debian et les affiche (« * » : correctif de sécurité) ;
#   2. fait une copie de sécurité de la base (si l'application est installée) ;
#   3. installe les mises à jour ; les fichiers de réglages modifiés sur ce serveur sont gardés tels quels ;
#   4. active les correctifs automatiques : chaque matin, Debian installe tout seul ses correctifs (paquet
#      unattended-upgrades) puis redémarre les services qui utilisaient une bibliothèque corrigée (paquet needrestart) ;
#   5. redémarre dès maintenant ces services, puis contrôle que l'application répond ;
#   6. dit s'il faut redémarrer le serveur (nouveau noyau) : à faire à un moment calme, « systemctl reboot » ;
#      l'application repart toute seule.
# Relançable à tout moment (par exemple chaque mois) : sans mise à jour en attente, il ne fait que les contrôles.
# L'application et ses bibliothèques Python ne changent pas ici : elles changent avec une nouvelle version
# (deploy/upgrade.sh).
# Les mises à jour restent à l'intérieur de la version de Debian en service (Debian 13, PostgreSQL 17) : le passage à
# Debian 14 et à la version suivante de PostgreSQL se prépare à part, avant la fin de support (calendrier et étapes :
# partie G de la procédure d'exploitation, docs/exploitation/dossier-exploitation.md).
# Détail de chaque commande : /var/log/seniors-mise-a-jour-systeme.log.
# Options :
#   --oui                 sans question
#   --sans-automatique    n'active pas les correctifs automatiques (la DSI applique ses propres règles)
#   --aide
# =============================================================================
set -Eeuo pipefail
umask 022

OUI=0
AUTOMATIQUE=1
while [[ $# -gt 0 ]]; do
    case "$1" in
        --oui) OUI=1; shift ;;
        --sans-automatique) AUTOMATIQUE=0; shift ;;
        --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "Option inconnue : $1 (voir --aide)" >&2; exit 1 ;;
    esac
done

# Lancé depuis l'archive : bibliothèque à côté ; installé dans /usr/local/bin : celle de la version en service.
LIB="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)/lib/commun.sh"
[[ -r "$LIB" ]] || LIB="/opt/seniors/current/scripts/lib/commun.sh"
[[ -r "$LIB" ]] || { echo "Bibliothèque introuvable ($LIB) : lancer depuis le dossier de l'archive." >&2; exit 1; }
# shellcheck source=scripts/lib/commun.sh
. "$LIB"
SCRIPTS="$(cd "$(dirname "$LIB")/.." && pwd)"
exiger_root
command -v apt-get >/dev/null || echec "apt-get introuvable : ce script est fait pour Debian."

JOURNAL="/var/log/seniors-mise-a-jour-systeme.log"
export DEBIAN_FRONTEND=noninteractive
# needrestart passe à l'étape 5, une seule fois, et pas au milieu de l'installation des paquets.
export NEEDRESTART_SUSPEND=1
# Fichiers de réglages modifiés sur ce serveur : gardés (jamais de question). Attente si Debian installe déjà
# ses correctifs automatiques au même moment.
APT_OPTIONS=(-y -q -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold
    -o DPkg::Lock::Timeout=600)
SYSTEMD=0
[[ -d /run/systemd/system ]] && SYSTEMD=1
APPLI=0
[[ -f "$SENIORS_ENV_FICHIER" && -L "$SENIORS_COURANTE" ]] && APPLI=1

lancer() {
    # lancer COMMANDE… : sortie dans le journal ; en cas d'échec, ses dernières lignes à l'écran.
    printf '\n===== %s : %s =====\n' "$(date '+%d/%m/%Y %H:%M:%S')" "$*" >> "$JOURNAL"
    if ! "$@" >> "$JOURNAL" 2>&1; then
        tail -n 15 "$JOURNAL" | sed 's/^/    /' >&2
        return 1
    fi
}

noyau_en_attente() {
    # Vrai si le serveur doit redémarrer pour utiliser le noyau installé. needrestart sait le dire ; sinon, le
    # noyau le plus récent de /boot est comparé à celui qui tourne.
    local dernier
    if command -v needrestart >/dev/null; then
        needrestart -b 2>/dev/null | noyau_a_changer && return 0
    fi
    [[ -e /run/reboot-required ]] && return 0
    dernier="$(find /boot -maxdepth 1 -name 'vmlinuz-*' -printf '%f\n' 2>/dev/null | sed 's/^vmlinuz-//' \
        | sort -V | tail -n 1)"
    [[ -n "$dernier" && "$dernier" != "$(uname -r)" ]]
}

# --- 1. Mises à jour en attente ---------------------------------------------------------------------------------
info "1/6 Recherche des mises à jour de Debian"
lancer dpkg --configure -a || true
lancer apt-get -q -o DPkg::Lock::Timeout=600 update \
    || echec "Les dépôts de Debian ne répondent pas : vérifier que ce serveur peut les joindre (Internet, ou le" \
        "miroir de la DSI). Détail : $JOURNAL"
mapfile -t PAQUETS < <(apt-get -s upgrade --with-new-pkgs 2>/dev/null | lire_simulation_apt)
NB=${#PAQUETS[@]}
NB_SECURITE=0
for paquet in "${PAQUETS[@]}"; do
    if [[ "$paquet" == *'*' ]]; then NB_SECURITE=$((NB_SECURITE + 1)); fi
done
if [[ "$NB" -eq 0 ]]; then
    ok "Debian est à jour : aucune mise à jour en attente."
else
    info "$NB mise(s) à jour en attente, dont $NB_SECURITE correctif(s) de sécurité (marqués « * ») :"
    printf '%s\n' "${PAQUETS[@]}" | paste -sd' ' - | fold -s -w 100 | sed 's/^/    /' >&2
    confirmer "Installer ces mises à jour maintenant ? L'application peut s'interrompre une minute." \
        || { info "Abandon : rien n'a été modifié."; exit 0; }
fi

# --- 2. Copie de sécurité de la base ----------------------------------------------------------------------------
if [[ "$NB" -gt 0 && "$APPLI" == "1" ]]; then
    info "2/6 Copie de sécurité de la base (PostgreSQL fait partie des mises à jour possibles)"
    SAUVEGARDE="$("$SCRIPTS/backup.sh" --prefixe avant-maj-systeme)" \
        || echec "Copie de sécurité impossible : rien n'a été mis à jour."
    ok "Copie de sécurité : $SAUVEGARDE"
else
    info "2/6 Copie de sécurité de la base : $([[ "$APPLI" == "1" ]] && echo "inutile (rien à installer)" \
        || echo "application non installée")"
fi

# --- 3. Installation --------------------------------------------------------------------------------------------
if [[ "$NB" -gt 0 ]]; then
    info "3/6 Installation des mises à jour (quelques minutes)"
    lancer apt-get "${APT_OPTIONS[@]}" upgrade --with-new-pkgs \
        || echec "L'installation des mises à jour a échoué (voir ci-dessus ; détail : $JOURNAL)." \
            "Relancer la commande ; si l'échec revient, envoyer ce journal à la DSI."
    ok "$NB mise(s) à jour installée(s)."
else
    info "3/6 Installation des mises à jour : rien à installer"
fi

# --- 4. Correctifs automatiques ---------------------------------------------------------------------------------
AUTO_ACTIVES=0
if [[ "$AUTOMATIQUE" == "1" ]]; then
    info "4/6 Correctifs automatiques de Debian"
    lancer apt-get "${APT_OPTIONS[@]}" install --no-install-recommends unattended-upgrades needrestart \
        || echec "Installation de unattended-upgrades et needrestart impossible (détail : $JOURNAL)."
    cat > "$SENIORS_APT_AUTO" <<'FIN'
// Activités Seniors (seniors-mise-a-jour-systeme) : chaque jour, Debian rafraîchit la liste des mises à jour et
// installe tout seul ses correctifs (paquet unattended-upgrades, réglages de Debian dans 50unattended-upgrades).
APT::Periodic::Enable "1";
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
FIN
    chmod 644 "$SENIORS_APT_AUTO"
    install -d -m 755 "$(dirname "$SENIORS_NEEDRESTART")"
    cat > "$SENIORS_NEEDRESTART" <<'FIN'
# Activités Seniors (seniors-mise-a-jour-systeme) : après chaque mise à jour, automatique ou non, redémarrer sans
# question les services qui utilisent encore une ancienne bibliothèque. Sinon, la faille corrigée resterait active
# jusqu'au prochain redémarrage du serveur.
$nrconf{restart} = 'a';
FIN
    chmod 644 "$SENIORS_NEEDRESTART"
    if [[ "$SYSTEMD" == "1" ]]; then
        systemctl enable --now apt-daily.timer apt-daily-upgrade.timer >/dev/null 2>&1 \
            || attention "Les tâches quotidiennes de Debian (apt-daily, apt-daily-upgrade) n'ont pas pu être activées."
    fi
    if apt-config dump 2>/dev/null | maj_auto_dans_config; then
        AUTO_ACTIVES=1
        ok "Correctifs automatiques actifs : chaque matin (vers 6 h), puis redémarrage des services concernés."
    else
        COUPES="$(grep -lE 'APT::Periodic::(Enable|Update-Package-Lists|Unattended-Upgrade)[[:space:]]+"0"' \
            /etc/apt/apt.conf /etc/apt/apt.conf.d/* 2>/dev/null | paste -sd' ' -)" || true
        attention "Un autre réglage de ce serveur coupe les correctifs automatiques${COUPES:+ ($COUPES)} :" \
            "voir avec la DSI."
    fi
else
    info "4/6 Correctifs automatiques : non touchés (--sans-automatique)"
    apt-config dump 2>/dev/null | maj_auto_dans_config && AUTO_ACTIVES=1
fi

# --- 5. Services qui utilisent une ancienne bibliothèque ----------------------------------------------------------
info "5/6 Services à redémarrer"
if [[ "$SYSTEMD" == "0" ]]; then
    attention "systemd ne tourne pas ici : rien n'est redémarré."
elif command -v needrestart >/dev/null; then
    mapfile -t SERVICES < <(needrestart -b 2>/dev/null | services_a_redemarrer)
    if [[ ${#SERVICES[@]} -eq 0 ]]; then
        ok "Aucun service n'utilise d'ancienne bibliothèque."
    else
        info "Redémarrage de : ${SERVICES[*]}"
        lancer needrestart -r a -q || attention "needrestart a signalé une erreur (détail : $JOURNAL)."
        mapfile -t RESTANTS < <(needrestart -b 2>/dev/null | services_a_redemarrer)
        if [[ ${#RESTANTS[@]} -gt 0 ]]; then
            attention "Pas redémarrés automatiquement : ${RESTANTS[*]} (le redémarrage du serveur s'en charge)."
        else
            ok "Services redémarrés."
        fi
    fi
elif [[ "$NB" -gt 0 && "$APPLI" == "1" ]]; then
    # Sans needrestart : au moins l'application (bibliothèque PostgreSQL libpq5, Python) et nginx (OpenSSL).
    if systemctl restart seniors.service && systemctl restart nginx.service; then
        ok "Application et nginx redémarrés."
    else
        attention "Redémarrage de l'application ou de nginx en échec : systemctl status seniors nginx"
    fi
fi
SANTE_OK=1
if [[ "$APPLI" == "1" && "$SYSTEMD" == "1" ]]; then
    if controle_sante; then
        ok "L'application répond."
    else
        SANTE_OK=0
        attention "L'application ne répond pas : systemctl restart seniors ; journalctl -u seniors -n 50"
    fi
fi

# --- 6. Noyau ---------------------------------------------------------------------------------------------------
info "6/6 Noyau"
REDEMARRER=0
if noyau_en_attente; then
    REDEMARRER=1
    attention "Nouveau noyau installé : redémarrer le serveur à un moment calme (« systemctl reboot »)." \
        "L'application repart toute seule."
else
    ok "Pas besoin de redémarrer le serveur."
fi

# --- Bilan ------------------------------------------------------------------------------------------------------
echo >&2
echo "  Bilan :" >&2
echo "    Mises à jour installées    : $NB (dont $NB_SECURITE correctif(s) de sécurité)" >&2
if [[ "$AUTO_ACTIVES" == "1" ]]; then
    echo "    Correctifs automatiques    : actifs (chaque matin)" >&2
else
    if [[ "$AUTOMATIQUE" == "1" ]]; then
        echo "    Correctifs automatiques    : NON actifs (un autre réglage les coupe : voir ci-dessus)" >&2
    else
        echo "    Correctifs automatiques    : NON actifs (--sans-automatique : à faire par la DSI)" >&2
    fi
fi
echo "    Redémarrage du serveur     : $([[ "$REDEMARRER" == "1" ]] && echo "À FAIRE (systemctl reboot)" \
    || echo "pas nécessaire")" >&2
if [[ "$APPLI" == "1" ]]; then
    echo "    Application                : version $(version_de "$SENIORS_COURANTE")$([[ "$SANTE_OK" == "1" ]] \
        || echo ", NE RÉPOND PAS")" >&2
    echo "    (L'application et ses bibliothèques Python changent avec une nouvelle version : deploy/upgrade.sh.)" >&2
fi
echo "    Détail                     : $JOURNAL" >&2
[[ "$SANTE_OK" == "1" ]]
