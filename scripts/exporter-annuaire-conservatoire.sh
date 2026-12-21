#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — reprendre les réglages de l'annuaire de Rendevo (le site du conservatoire) quand Rendevo est
# installé sur un AUTRE serveur. Ne modifie rien sur le serveur du conservatoire.
#
# 1. Sur le serveur du CONSERVATOIRE, en root (sans sudo : « su - » d'abord) :
#        bash exporter-annuaire-conservatoire.sh
#    Écrit, lisibles par root seul :
#        /root/annuaire-conservatoire.conf      les réglages RESCO_LDAP_* de /etc/resco/resco.env, SANS le mot de
#                                               passe du compte de service (il se tape sur le serveur d'Activités
#                                               Seniors), et l'adresse IP du contrôleur inscrite dans /etc/hosts
#                                               (ANNUAIRE_IP)
#        /root/annuaire-conservatoire-ca.pem    le certificat de l'autorité de la DSI (s'il y en a un)
# 2. Copier ces fichiers dans /root/ du serveur d'Activités Seniors (WinSCP, ou scp), puis, là-bas :
#        ./deploy/regler-annuaire.sh --depuis-conservatoire /root/annuaire-conservatoire.conf
# 3. EFFACER les fichiers des deux serveurs une fois l'annuaire réglé :
#        rm -f /root/annuaire-conservatoire.conf /root/annuaire-conservatoire-ca.pem
#
# Le compte de service repris est celui du conservatoire : la DSI doit créer un compte propre à Activités Seniors
# (lecture seule, non nominatif), à taper ensuite à la question « Compte de service » (docs/exploitation/
# annuaire-ldap.md). Aucun mot de passe n'est recopié dans un fichier, sauf demande expresse.
#
# Rendevo installé sur le MÊME serveur : inutile, lancer directement ./deploy/regler-annuaire.sh --depuis-conservatoire.
# Options : --avec-mot-de-passe (recopie aussi le mot de passe du compte de service dans le fichier : à éviter ; le
# fichier est alors à effacer sans attendre), --sans-mot-de-passe (le choix par défaut), --aide.
# =============================================================================
set -Eeuo pipefail
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

RESCO_ENV="${RESCO_ENV_FILE:-/etc/resco/resco.env}"
DOSSIER="${EXPORT_DOSSIER:-/root}"
AVEC_MOT_DE_PASSE=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --sans-mot-de-passe) AVEC_MOT_DE_PASSE=0; shift ;;
        --avec-mot-de-passe) AVEC_MOT_DE_PASSE=1; shift ;;
        --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "Option inconnue : $1 (voir --aide)" >&2; exit 1 ;;
    esac
done
[[ $EUID -eq 0 || -n "${EXPORT_DOSSIER:-}" ]] || { echo "À lancer en root (« su - » puis la commande)." >&2; exit 1; }
[[ -r "$RESCO_ENV" ]] || { echo "Rendevo n'est pas installé ici : $RESCO_ENV introuvable." >&2; exit 1; }
grep -qE '^RESCO_LDAP_URI=[[:space:]]*[^[:space:]]' "$RESCO_ENV" \
    || { echo "La connexion par l'annuaire n'est pas réglée dans Rendevo (RESCO_LDAP_URI vide)." >&2; exit 1; }

premiere() { grep -E "^$1=" "$RESCO_ENV" | head -n 1 || true; }
valeur() { premiere "$1" | cut -d= -f2- | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//'; }

CONF="$DOSSIER/annuaire-conservatoire.conf"
CA="$DOSSIER/annuaire-conservatoire-ca.pem"
umask 077
# Fichier recréé (jamais réécrit avec les droits d'un ancien fichier) : 600 dès la création.
rm -f -- "$CONF" "$CA"
uri="$(valeur RESCO_LDAP_URI)"
# hote_de URI : le nom du serveur (sans ldap(s)://, ni port, ni chemin).
hote_de() { local h="${1#*://}"; h="${h%%/*}"; printf '%s\n' "${h%:*}"; }
# ip_dans_hosts NOM : l'adresse que /etc/hosts donne à NOM (comparaison exacte du nom).
ip_dans_hosts() {
    awk -v nom="${1,,}" '{ sub(/#.*/, ""); for (i = 2; i <= NF; i++) if (tolower($i) == nom) { print $1; exit } }' \
        /etc/hosts 2>/dev/null || true
}
read -r -a uris <<< "${uri//,/ }"
ip="$(ip_dans_hosts "$(hote_de "${uris[0]}")")"
ip_secours=""
[[ -z "${uris[1]:-}" ]] || ip_secours="$(ip_dans_hosts "$(hote_de "${uris[1]}")")"
ca_source="$(valeur RESCO_LDAP_CA_FILE)"
{
    echo "# Réglages de l'annuaire de Rendevo (conservatoire), exportés le $(date '+%d/%m/%Y à %H:%M') depuis $(hostname -f 2>/dev/null || hostname)."
    echo "# À utiliser sur le serveur d'Activités Seniors : ./deploy/regler-annuaire.sh --depuis-conservatoire $CONF"
    if [[ "$AVEC_MOT_DE_PASSE" == "1" ]]; then
        echo "# CONTIENT LE MOT DE PASSE DU COMPTE DE SERVICE (--avec-mot-de-passe) : à effacer dès l'annuaire réglé."
    else
        echo "# Sans mot de passe : celui du compte de service se tape sur le serveur d'Activités Seniors."
    fi
    for nom in RESCO_LDAP_URI RESCO_LDAP_TLS RESCO_LDAP_BIND_DN RESCO_LDAP_BASE_DN \
        RESCO_LDAP_LOGIN_ATTRIBUTE; do
        premiere "$nom"
    done
    if [[ "$AVEC_MOT_DE_PASSE" == "1" ]]; then premiere RESCO_LDAP_BIND_PASSWORD; fi
    if [[ -n "$ca_source" && -r "$ca_source" ]]; then echo "RESCO_LDAP_CA_FILE=$CA"; fi
    [[ -z "$ip" ]] || echo "ANNUAIRE_IP=$ip"
    [[ -z "$ip_secours" ]] || echo "ANNUAIRE_SECOURS_IP=$ip_secours"
} > "$CONF"
chmod 600 "$CONF"
if [[ -n "$ca_source" && -r "$ca_source" ]]; then
    install -m 600 "$ca_source" "$CA"
fi
echo "Écrit : $CONF$([[ -f "$CA" ]] && echo " et $CA")"
echo "  Annuaire        : $uri$([[ "$(valeur RESCO_LDAP_TLS)" == non ]] && echo ' (SANS chiffrement, décision de la DSI)')"
echo "  Adresse IP      : ${ip:-non inscrite dans /etc/hosts (le DNS trouve le contrôleur)}"
[[ -z "$ip_secours" ]] || echo "  IP du secours   : $ip_secours"
echo "  Compte service  : $(valeur RESCO_LDAP_BIND_DN), mot de passe $([[ "$AVEC_MOT_DE_PASSE" == "1" ]] && echo 'compris (non affiché)' || echo 'non compris (à taper sur le serveur d'"'"'Activités Seniors)')"
echo "  Ce compte est celui du conservatoire : demander à la DSI un compte propre à Activités Seniors."
echo
echo "Ensuite : copier ces fichiers dans /root/ du serveur d'Activités Seniors, y lancer"
echo "  ./deploy/regler-annuaire.sh --depuis-conservatoire $CONF"
echo "puis les EFFACER des deux serveurs : rm -f $CONF $CA"
