#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — collecte des informations du serveur, EN LECTURE SEULE, pour préparer une installation, une
# mise à jour, la connexion par l'annuaire ou l'ouverture sur l'extérieur.
#
# À lancer en root (sans sudo : « su - » d'abord), sur le serveur d'Activités Seniors (et, si besoin, sur celui de
# Rendevo, le site du conservatoire) :
#     bash collecter-infos.sh
#
# Ne modifie RIEN : lit des fichiers, interroge systemd, nginx, le DNS, et essaie d'ouvrir une connexion vers
# l'annuaire et le relais de messagerie (sans rien y envoyer). Aucun mot de passe, aucune clé n'est écrit : les
# réglages secrets sont remplacés par « (renseigné, N caractères) » ou « (vide) ». Aucune donnée des participants.
#
# Rapport écrit dans /root/collecte-infos-<serveur>-<date>.txt (et affiché) : il peut être transmis tel quel.
# Options : --sortie FICHIER (autre emplacement du rapport), --aide.
# =============================================================================
# Lecture seule, pour un rapport : « ls » suffit (noms de fichiers simples), et valeur relit le fichier lu ligne à ligne.
# shellcheck disable=SC2010,SC2012,SC2094
set -uo pipefail
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
export LC_ALL=C.UTF-8

SORTIE="/root/collecte-infos-$(hostname -s 2>/dev/null || echo serveur)-$(date +%Y%m%d-%H%M).txt"
while [[ $# -gt 0 ]]; do
    case "$1" in
        --sortie) SORTIE="${2:?--sortie FICHIER}"; shift 2 ;;
        --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "Option inconnue : $1 (voir --aide)" >&2; exit 1 ;;
    esac
done
if [[ $EUID -ne 0 ]]; then
    echo "À lancer en root (« su - » puis la commande) : certains fichiers ne sont lisibles que par root." >&2
    exit 1
fi

SENIORS_ENV="/etc/seniors/seniors.env"
RESCO_ENV="/etc/resco/resco.env"

titre() { printf '\n=== %s ===\n' "$*"; }
ligne() { printf '  %-34s %s\n' "$1" "$2"; }
existe() { command -v "$1" >/dev/null 2>&1; }

valeur() {
    # valeur FICHIER NOM : valeur de NOM=… (première occurrence), guillemets de bord retirés.
    [[ -r "$1" ]] || return 0
    grep -E "^$2=" "$1" | head -n 1 | cut -d= -f2- | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' \
        -e 's/^"\(.*\)"$/\1/' -e "s/^'\\(.*\\)'\$/\\1/"
}

est_secret() { [[ "$1" =~ (PASSWORD|SECRET|_KEY$|TOKEN|_KEY_) ]]; }

reglages_masques() {
    # reglages_masques FICHIER PRÉFIXE : chaque NOM=valeur commençant par PRÉFIXE, secrets masqués.
    local fichier="$1" prefixe="$2" nom val
    [[ -r "$fichier" ]] || { echo "  (absent : $fichier)"; return 0; }
    while IFS= read -r l; do
        [[ "$l" =~ ^(${prefixe}[A-Z0-9_]*)=(.*)$ ]] || continue
        nom="${BASH_REMATCH[1]}"
        val="$(valeur "$fichier" "$nom")"
        if est_secret "$nom"; then
            if [[ -n "$val" ]]; then val="(renseigné, ${#val} caractères)"; else val="(vide)"; fi
        fi
        printf '  %s=%s\n' "$nom" "$val"
    done < "$fichier"
}

resume_certificat() {
    # resume_certificat FICHIER : sujet, émetteur, dates et noms couverts du premier certificat.
    local f="$1"
    [[ -r "$f" ]] || { echo "  (absent : $f)"; return 0; }
    existe openssl || { echo "  (openssl absent)"; return 0; }
    openssl x509 -in "$f" -noout -subject -issuer -startdate -enddate 2>/dev/null | sed 's/^/  /' \
        || echo "  (illisible)"
    openssl x509 -in "$f" -noout -ext subjectAltName 2>/dev/null | grep -o 'DNS:[^,]*\|IP Address:[^,]*' \
        | tr '\n' ' ' | sed 's/^/  Noms couverts : /; s/ $/\n/'
    printf '  Certificats dans le fichier : %s\n' "$(grep -c 'BEGIN CERTIFICATE' "$f" 2>/dev/null || echo 0)"
}

port_joignable() {
    # port_joignable HÔTE PORT : « ouvert » / « fermé ou filtré » (connexion TCP seule, 4 s, rien n'est envoyé).
    # shellcheck disable=SC2016  # $1 et $2 développés par le bash lancé (pas collés dans la commande)
    if timeout 4 bash -c 'exec 3<>"/dev/tcp/$1/$2"' _ "$1" "$2" 2>/dev/null; then echo "ouvert"; else echo "fermé ou filtré"; fi
}

hotes_des_uri() {
    # hotes_des_uri "ldaps://a:636 ldap://b:389" : « hôte port » par ligne.
    local u h p
    for u in ${1//,/ }; do
        h="${u#*://}"; h="${h%%/*}"
        if [[ "$h" == *:* ]]; then p="${h##*:}"; h="${h%:*}"
        elif [[ "$u" == ldap://* ]]; then p=389; else p=636; fi
        echo "$h $p"
    done
}

annuaire() {
    # annuaire URI : pour chaque serveur, ligne de /etc/hosts, résolution, ports 389 et 636.
    local h p
    while read -r h p; do
        [[ -n "$h" ]] || continue
        echo "  Serveur $h (port réglé : $p)"
        ligne "  /etc/hosts" "$(awk -v nom="${h,,}" '{ l = $0; sub(/#.*/, "", l); n = split(l, c, /[[:space:]]+/)
            for (i = 2; i <= n; i++) if (tolower(c[i]) == nom) { print; break } }' /etc/hosts 2>/dev/null \
            | tr -s ' \t' ' ' | head -n 3 | paste -sd'|' - || true)"
        ligne "  Résolution (getent)" "$(getent hosts "$h" | awk '{print $1}' | paste -sd' ' - || true)"
        ligne "  Port $p" "$(port_joignable "$h" "$p")"
        [[ "$p" == 389 ]] || ligne "  Port 389 (sans chiffrement)" "$(port_joignable "$h" 389)"
        [[ "$p" == 636 ]] || ligne "  Port 636 (LDAPS)" "$(port_joignable "$h" 636)"
    done < <(hotes_des_uri "$1")
}

collecte() {
    echo "Collecte d'informations (lecture seule) — $(date '+%d/%m/%Y %H:%M')"
    echo "Aucun mot de passe ni aucune clé dans ce rapport."

    titre "Serveur"
    ligne "Nom" "$(hostname -f 2>/dev/null || hostname)"
    ligne "Système" "$(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-inconnu}")"
    ligne "Noyau" "$(uname -r)"
    ligne "Démarré depuis" "$(uptime -p 2>/dev/null || true)"
    ligne "Heure synchronisée" "$(timedatectl show -p NTPSynchronized --value 2>/dev/null || echo '?')"
    ligne "Fuseau" "$(timedatectl show -p Timezone --value 2>/dev/null || echo '?')"
    ligne "Mémoire" "$(free -h 2>/dev/null | awk '/^Mem/ {print $2 " (libre : " $7 ")"}')"
    ligne "Disque /" "$(df -h / 2>/dev/null | awk 'NR==2 {print $2 " (libre : " $4 ")"}')"
    ligne "sudo installé" "$(existe sudo && echo oui || echo non)"
    echo "  Adresses IPv4 :"
    ip -o -4 addr show 2>/dev/null | awk '{print "    " $2 " " $4}'
    ligne "Passerelle" "$(ip route show default 2>/dev/null | awk '{print $3; exit}')"
    ligne "Serveurs DNS" "$(awk '/^nameserver/ {print $2}' /etc/resolv.conf 2>/dev/null | paste -sd' ' -)"
    ligne "Domaine de recherche DNS" "$(awk '/^(search|domain)/ {$1=""; print}' /etc/resolv.conf 2>/dev/null | xargs)"
    ligne "Adresse publique vue d'Internet" "(non testée : le serveur ne contacte aucun site extérieur)"

    titre "Logiciels"
    for paquet in nginx postgresql python3 openssl curl unattended-upgrades needrestart nftables ufw; do
        ligne "$paquet" "$(dpkg-query -W -f='${Version}' "$paquet" 2>/dev/null || echo 'absent')"
    done

    titre "Activités Seniors"
    if [[ -e /opt/seniors/current ]]; then
        ligne "Version en service" "$(cat /opt/seniors/current/VERSION 2>/dev/null) ($(readlink -f /opt/seniors/current))"
        ligne "Versions présentes" "$(ls /opt/seniors/releases 2>/dev/null | paste -sd' ' -)"
    else
        echo "  Non installé (/opt/seniors/current absent)."
    fi
    for u in seniors.service seniors-emails.timer seniors-quotidien.timer seniors-sauvegarde.timer; do
        ligne "$u" "$(systemctl is-active "$u" 2>/dev/null; true) / $(systemctl is-enabled "$u" 2>/dev/null; true)"
    done
    echo "  Réglages ($SENIORS_ENV, secrets masqués) :"
    reglages_masques "$SENIORS_ENV" SENIORS_ | sed 's/^/  /'
    if [[ -r /root/seniors-installation.conf ]]; then
        echo "  Réponses de l'installation (/root/seniors-installation.conf) :"
        grep -E '^[A-Z_]+=' /root/seniors-installation.conf | while IFS= read -r l; do
            est_secret "${l%%=*}" && l="${l%%=*}=(masqué)"
            echo "    $l"
        done
    fi
    ligne "Commandes installées" "$(ls /usr/local/bin 2>/dev/null | grep '^seniors' | paste -sd' ' -)"
    ligne "Sauvegardes" "$(ls -1 /var/backups/seniors/*.dump 2>/dev/null | wc -l) copie(s), dernière : $(ls -1t /var/backups/seniors/*.dump 2>/dev/null | head -n 1 | xargs -r basename)"

    titre "Site web (nginx)"
    ligne "nginx" "$(systemctl is-active nginx 2>/dev/null; true)"
    ligne "Configuration valide (nginx -t)" "$(nginx -t >/dev/null 2>&1 && echo oui || echo NON)"
    ligne "Sites activés" "$(ls /etc/nginx/sites-enabled 2>/dev/null | paste -sd' ' -)"
    for site in /etc/nginx/sites-enabled/*; do
        [[ -r "$site" ]] || continue
        echo "  $site :"
        grep -hE '^[[:space:]]*(server_name|listen|ssl_certificate|ssl_certificate_key|set_real_ip_from|real_ip_header|proxy_pass|return)[[:space:]]' \
            "$site" | sed -e 's/^[[:space:]]*/    /' | sort -u
    done
    echo "  Certificat d'Activités Seniors (/etc/ssl/seniors/fullchain.pem) :"
    resume_certificat /etc/ssl/seniors/fullchain.pem | sed 's/^/  /'
    if [[ -d /etc/letsencrypt/live ]]; then
        ligne "Let's Encrypt" "$(ls /etc/letsencrypt/live 2>/dev/null | grep -v README | paste -sd' ' -)"
    fi

    titre "Ouverture sur l'extérieur"
    local nom
    nom="$(valeur "$SENIORS_ENV" SENIORS_ALLOWED_HOSTS | cut -d, -f1 | tr -d '[:space:]')"
    ligne "Nom du site" "${nom:-inconnu}"
    if [[ -n "$nom" ]]; then
        # Avec le protocole du visiteur, comme le relais de la DSI l'envoie (sans relais, nginx le remplace).
        ligne "Résolution du nom (DNS de ce serveur)" "$(getent hosts "$nom" | awk '{print $1}' | paste -sd' ' - || true)"
        ligne "Page /sante en local (HTTPS)" "$(curl -sk -o /dev/null -w '%{http_code}' --max-time 5 --resolve "$nom:443:127.0.0.1" -H "X-Forwarded-Proto: https" "https://$nom/sante" 2>/dev/null || echo 'pas de réponse')"
        ligne "Page /sante en local (HTTP)" "$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 -H "Host: $nom" -H "X-Forwarded-Proto: https" http://127.0.0.1/sante 2>/dev/null || echo 'pas de réponse')"
    fi
    echo "  Ports en écoute (TCP) :"
    ss -ltnH 2>/dev/null | awk '{print $4}' | sort -u | sed 's/^/    /'
    echo "  Pare-feu :"
    if existe nft; then
        ligne "  nftables (règles)" "$(nft list ruleset 2>/dev/null | grep -cE 'dport|saddr' || true) règle(s) de port ou d'adresse"
        nft list ruleset 2>/dev/null | grep -E 'policy|dport|saddr' | sed 's/^[[:space:]]*/      /' | head -n 40
    fi
    if existe ufw; then ufw status 2>/dev/null | sed 's/^/      /' | head -n 20; fi
    ligne "  iptables (règles)" "$(iptables -S 2>/dev/null | grep -c -- '-A' || echo 0)"

    titre "Messagerie (relais SMTP)"
    local smtp port_smtp
    smtp="$(valeur "$SENIORS_ENV" SENIORS_SMTP_HOST)"
    port_smtp="$(valeur "$SENIORS_ENV" SENIORS_SMTP_PORT)"
    ligne "Relais" "${smtp:-non réglé}${port_smtp:+, port $port_smtp}"
    if [[ -n "$smtp" && "$smtp" != *exemple.fr ]]; then
        ligne "Résolution" "$(getent hosts "$smtp" | awk '{print $1}' | paste -sd' ' - || true)"
        ligne "Port ${port_smtp:-587}" "$(port_joignable "$smtp" "${port_smtp:-587}")"
    fi

    titre "Annuaire (LDAP) d'Activités Seniors"
    local uri
    uri="$(valeur "$SENIORS_ENV" SENIORS_LDAP_URI)"
    if [[ -n "$uri" ]]; then
        annuaire "$uri"
        echo "  Autorité (SENIORS_LDAP_CA_FILE) :"
        resume_certificat "$(valeur "$SENIORS_ENV" SENIORS_LDAP_CA_FILE)" | sed 's/^/  /'
        if existe seniors-manage; then
            echo "  Contrôle pas à pas (seniors-manage tester_annuaire, lecture seule) :"
            timeout 60 seniors-manage tester_annuaire 2>&1 | sed 's/^/    /' | head -n 30
        fi
    else
        echo "  Non réglé (SENIORS_LDAP_URI vide ou absent)."
    fi

    titre "Rendevo (site du conservatoire), s'il est sur ce serveur"
    if [[ -r "$RESCO_ENV" ]]; then
        ligne "Version" "$(cat /opt/resco/current/VERSION 2>/dev/null || echo '?')"
        echo "  Réglages de l'annuaire et du site ($RESCO_ENV, secrets masqués) :"
        reglages_masques "$RESCO_ENV" RESCO_LDAP_ | sed 's/^/  /'
        ligne "  RESCO_SITE_URL" "$(valeur "$RESCO_ENV" RESCO_SITE_URL)"
        uri="$(valeur "$RESCO_ENV" RESCO_LDAP_URI)"
        if [[ -n "$uri" ]]; then
            annuaire "$uri"
            echo "  Autorité (RESCO_LDAP_CA_FILE) :"
            resume_certificat "$(valeur "$RESCO_ENV" RESCO_LDAP_CA_FILE)" | sed 's/^/  /'
        fi
        echo "  Lignes de /etc/hosts écrites par Rendevo :"
        grep -F '# Rendevo' /etc/hosts 2>/dev/null | sed 's/^/    /' || true
    else
        echo "  Absent ($RESCO_ENV introuvable)."
    fi
    echo
    echo "Fin de la collecte."
}

umask 077
collecte 2>&1 | tee "$SORTIE"
echo >&2
echo "Rapport écrit dans $SORTIE (sans aucun secret) : il peut être transmis tel quel." >&2
