#!/usr/bin/env bash
# =============================================================================
# seniors-fiche-infos.sh — relève, sur le serveur d'Activités Seniors, les informations de la « fiche des valeurs
# propres à Montluçon » (procédure d'exploitation, fin de la section 2). Même rôle que rendevo-fiche-infos.sh pour
# Rendevo, le site du conservatoire.
#
#   Usage, en root :   bash /root/kit-RESSE-<version>/serveur/seniors-fiche-infos.sh
#
# Ne modifie RIEN sur le serveur. N'écrit AUCUN mot de passe ni aucune clé. Le résultat s'affiche à l'écran et est
# écrit dans /root/fiche-seniors-<date>.txt (et une copie dans le dossier personnel du compte SSH, pour la récupérer
# avec l'outil de copie habituel).
# =============================================================================
set -uo pipefail
umask 077
export LC_ALL=C.UTF-8
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

if [[ "${1:-}" == "--aide" || "${1:-}" == "-h" ]]; then
    sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
    exit 0
fi
if [[ "$(id -u)" != "0" ]]; then
    echo "À lancer en root : tapez d'abord  su -  puis  bash $(readlink -f "${BASH_SOURCE[0]}")" >&2
    exit 1
fi

ENV_FILE="${SENIORS_FICHE_ENV:-/etc/seniors/seniors.env}"
RACINE="${SENIORS_FICHE_RACINE:-/opt/seniors}"
DOSSIER_SORTIE="${SENIORS_FICHE_SORTIE:-/root}"
if [[ ! -r "$ENV_FILE" || ! -e "$RACINE/current" ]]; then
    echo "Activités Seniors ne semble pas installé sur ce serveur ($ENV_FILE ou $RACINE/current absent)." >&2
    exit 1
fi

SORTIE="$DOSSIER_SORTIE/fiche-seniors-$(date +%Y-%m-%d).txt"

# env_val CLE : valeur d'un réglage de /etc/seniors/seniors.env (jamais appelé pour un secret).
env_val() { sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*//p" "$ENV_FILE" | tail -n 1 | sed 's/^"\(.*\)"$/\1/'; }
# Réponses de l'installation (jamais un mot de passe), pour ce qui n'est pas dans seniors.env.
REPONSES=/root/seniors-installation.conf
rep_val() { [[ -r "$REPONSES" ]] && sed -n "s/^$1=//p" "$REPONSES" | tail -n 1; }

# ligne LIBELLÉ VALEUR : une ligne de la fiche ; valeur vide → « (à compléter à la main) ».
ligne() {
    local libelle="$1" n
    n=$((60 - ${#libelle}))
    ((n < 1)) && n=1
    printf '  %s%*s: %s\n' "$libelle" "$n" "" "${2:-(à compléter à la main)}"
}
titre() { printf '\n== %s\n' "$1"; }

compte_ssh="$(logname 2>/dev/null || true)"
[[ "$compte_ssh" == "root" ]] && compte_ssh=""
ip_serveur="$(hostname -I 2>/dev/null | xargs)"
site="$(env_val SENIORS_SITE_URL)"
site="${site#*://}"
site="${site%%/*}"
relais="$(env_val SENIORS_TRUSTED_PROXIES | tr ',' '\n' | grep -vxE '127\.0\.0\.1|::1|' | paste -sd, -)"
ntp="$(sed -n 's/^[[:space:]]*NTP[[:space:]]*=[[:space:]]*//p' /etc/systemd/timesyncd.conf.d/*.conf 2>/dev/null | head -n 1)"
if apt-config dump 2>/dev/null | grep -qE '^APT::Periodic::Unattended-Upgrade "1";'; then maj_auto=oui; else maj_auto=non; fi

# Service, administrateurs : lus dans la base, sans rien modifier.
BASE_INFOS="$(seniors-manage shell -c '
from core.models import Agent, Parametres
p = Parametres.charger()
print("SERVICE=" + (p.nom_service or ""))
print("ADRESSE_SERVICE=" + (p.adresse_service or ""))
for a in Agent.objects.filter(is_active=True, comptes=True).order_by("pk"):
    print("ADMIN=" + a.nom_complet + " <" + a.email + "> (" + a.get_mode_connexion_display()
          + (", double authentification active" if a.a_double_authentification else ", sans double authentification") + ")")
' 2>/dev/null || true)"
base_val() { sed -n "s/^$1=//p" <<<"$BASE_INFOS" | head -n 1; }

{
    echo "FICHE DES VALEURS PROPRES À MONTLUÇON (Activités Seniors) — relevée sur le serveur le $(date '+%d/%m/%Y à %H:%M')"
    echo "Aucun mot de passe n'est écrit ici : ils restent à l'endroit prévu par la DSI pour les mots de passe."

    titre "Serveur"
    ligne "Nom de la machine Activités Seniors" "$(hostname -f 2>/dev/null || hostname)"
    ligne "Adresse IP interne du serveur" "$ip_serveur"
    ligne "Compte SSH de connexion (avant de passer root)" "$compte_ssh"
    ligne "Version de Debian" "$(cat /etc/debian_version 2>/dev/null)"
    ligne "Version d'Activités Seniors en service" "$(cat "$RACINE/current/VERSION" 2>/dev/null)"
    ligne "Serveur(s) de temps de la DSI" "${ntp:-serveurs de Debian}"
    ligne "Mises à jour de sécurité automatiques" "$maj_auto"

    titre "Site et relais"
    ligne "Nom du site" "$site"
    ligne "Adresse IP du relais Nginx Proxy Manager, vue par le serveur" "$relais"
    ligne "Administrateur du relais (nom, téléphone)" ""
    if [[ -n "$relais" ]]; then
        ligne "Certificat HTTPS" "sur le relais de la DSI"
    elif [[ -r /etc/ssl/seniors/fullchain.pem ]]; then
        ligne "Certificat HTTPS" "$(openssl x509 -in /etc/ssl/seniors/fullchain.pem -noout -issuer -enddate 2>/dev/null |
            sed 's/^issuer=/émis par /; s/^notAfter=/valable jusqu au /' | paste -sd' ' -)"
    else
        ligne "Certificat HTTPS" ""
    fi

    titre "Envoi des e-mails"
    ligne "Relais d'envoi des e-mails (SMTP) : nom" "$(env_val SENIORS_SMTP_HOST)"
    ligne "Port du relais" "$(env_val SENIORS_SMTP_PORT)"
    ligne "Identifiant sur le relais" "$(env_val SENIORS_SMTP_USER)"
    ligne "Expéditeur des e-mails" "$(env_val SENIORS_MAIL_FROM)"

    titre "Service et administrateurs"
    ligne "Collectivité" "$(env_val SENIORS_LICENSEE_NAME)"
    ligne "Nom du service" "$(base_val SERVICE)"
    ligne "Adresse générique du service" "$(base_val ADRESSE_SERVICE)"
    ligne "Délégué à la protection des données" ""
    admins="$(sed -n 's/^ADMIN=//p' <<<"$BASE_INFOS")"
    if [[ -n "$admins" ]]; then
        echo "  Agents qui gèrent les comptes (comptes actifs) :"
        while IFS= read -r a; do echo "    - $a"; done <<<"$admins"
    else
        ligne "Agents qui gèrent les comptes" ""
    fi

    titre "Annuaire de la collectivité"
    adresse="$(env_val SENIORS_LDAP_URI)"
    if [[ -n "$adresse" ]]; then
        ligne "Adresse du contrôleur" "$adresse"
        hote="${adresse#*://}"
        hote="${hote%%[:/ ,]*}"
        ligne "Adresse IPv4 fixe de ce contrôleur" \
            "$(awk -v n="${hote,,}" '$1 !~ /^#/ && tolower($2) == n { print $1; exit }' /etc/hosts)"
        case "$(env_val SENIORS_LDAP_TLS | tr '[:upper:]' '[:lower:]')" in
            non)
                ligne "Connexion sans chiffrement décidée par la DSI, jusqu'au" "$(env_val SENIORS_LDAP_EN_CLAIR_JUSQUAU)"
                ligne "Fichier de l'autorité de certification" "sans objet (connexion sans chiffrement)" ;;
            starttls)
                ligne "Chiffrement de la connexion" "StartTLS (certificat vérifié)"
                ligne "Fichier de l'autorité de certification" "$(env_val SENIORS_LDAP_CA_FILE)" ;;
            *)
                ligne "Chiffrement de la connexion" "LDAPS (certificat vérifié)"
                ligne "Fichier de l'autorité de certification" "$(env_val SENIORS_LDAP_CA_FILE)" ;;
        esac
        ligne "Compte de service en lecture seule" "$(env_val SENIORS_LDAP_BIND_DN)"
        ligne "Unité d'organisation (base de recherche) des agents" "$(env_val SENIORS_LDAP_BASE_DN)"
        ligne "Filtre de recherche des agents (groupe d'admission compris)" "$(env_val SENIORS_LDAP_USER_FILTER)"
        ligne "Attribut qui porte l'adresse e-mail" "$(env_val SENIORS_LDAP_LOGIN_ATTRIBUTE)"
        ligne "Groupe des agents du service Seniors" "$(rep_val LDAP_GROUPE)"
    else
        echo "  Connexion par l'annuaire : non réglée sur ce serveur."
    fi

    titre "Copies et contacts"
    derniere="$(find /var/backups/seniors -maxdepth 1 -type f -name '*.dump' -printf '%TY-%Tm-%Td %TH:%TM  %f\n' 2>/dev/null | sort | tail -n 1)"
    ligne "Dernière sauvegarde de la base sur le serveur" "${derniere:-aucune}"
    ligne "Coffre de la DSI où est copiée la configuration (/etc/seniors)" ""
    ligne "Référent de la DSI (nom, téléphone)" ""
    ligne "Auteur de l'application à prévenir (nom, adresse e-mail)" ""

    titre "Réglages relais (commande seniors-infos-relais)"
    seniors-infos-relais 2>/dev/null | sed 's/^/  /' || echo "  (commande indisponible)"
} >"$SORTIE"

cat "$SORTIE"
echo
echo "Fiche écrite dans : $SORTIE"
if [[ -n "$compte_ssh" && -d "/home/$compte_ssh" ]]; then
    install -m 0600 -o "$compte_ssh" "$SORTIE" "/home/$compte_ssh/$(basename "$SORTIE")" &&
        echo "Copie à récupérer avec l'outil de copie habituel : /home/$compte_ssh/$(basename "$SORTIE")"
fi
echo "Une fois les valeurs reportées dans la procédure, supprimez ces fichiers (ils décrivent le réseau interne)."
