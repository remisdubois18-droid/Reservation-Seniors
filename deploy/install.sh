#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — installation sur un serveur Debian 13, en une fois.
#
# À lancer en root (sans sudo : « su - » d'abord), depuis le dossier de l'archive décompressée :
#     tar xzf seniors-<version>.tar.gz && cd seniors-<version>
#     ./deploy/install.sh
#
# Le script pose TOUTES ses questions au début, sans rien modifier : nom du site, collectivité, messagerie (le mot de
# passe est saisi masqué), relais de la DSI éventuel, certificat HTTPS, premier administrateur, annuaire de la
# collectivité (facultatif : connexion des agents avec leur mot de passe Windows ; mot de passe du compte de service
# saisi masqué). Il affiche un récapitulatif à corriger ou valider, puis installe tout sans autre question :
#   1. paquets Debian : python3, python3-venv, postgresql, libpq5 (pilote PostgreSQL), nginx, curl, openssl ;
#   2. utilisateur système « seniors » (sans shell) et dossiers ;
#   3. base PostgreSQL « seniors » (socket Unix, AUCUN mot de passe, rien sur le réseau) ;
#   4. /etc/seniors/seniors.env complet : clés générées, site, messagerie, collectivité, annuaire ;
#   5. certificat dans /etc/ssl/seniors (fichiers de la DSI, .pfx accepté, ou certificat de test) ; rien derrière le
#      relais de la DSI, qui gère alors le certificat ;
#   6. application dans /opt/seniors/releases/<version>/ (lien « current »), migrations ;
#   7. services systemd, commandes « seniors-manage », « seniors-infos-relais » et « seniors-mise-a-jour-systeme »
#      (correctifs de sécurité de Debian, à lancer après l'installation), site nginx ;
#   8. contrôles (application, HTTPS ; derrière le relais : HTTP en local), envoi d'un e-mail de test et essai de
#      connexion à l'annuaire s'il est réglé (en cas d'échec : correction et nouvel essai) ;
#   9. première sauvegarde, premier administrateur (e-mail pour choisir son mot de passe), vérification complète.
#
# Derrière le relais de la DSI (Nginx Proxy Manager, qui gère le certificat et transmet les visites en HTTP) :
# répondre à la question « Adresse IP du relais » (ou --frontal) ; nginx n'écoute alors qu'en HTTP (port 80),
# seniors-frontal.conf. Sans relais (réponse vide, cas par défaut), rien ne change : nginx gère HTTPS lui-même.
#
# Les réponses (jamais le mot de passe) sont gardées dans /root/seniors-installation.conf et proposées au
# lancement suivant. Relançable sans danger : une installation existante garde sa configuration ; le script ne
# demande que ce qui manque (messagerie encore à l'exemple, certificat, premier administrateur). L'annuaire d'une
# installation existante se règle, se corrige ou se coupe avec --annuaire.
#
# Options :
#   --server-name NOM      nom du site (sinon demandé)
#   --frontal IP[,IP…]     adresse du relais de la DSI placé devant ce serveur (plusieurs : séparées par des virgules) :
#                          nginx écoute en HTTP seulement, le certificat est géré par le relais
#   --reponses FICHIER     réponses proposées (défaut : /root/seniors-installation.conf)
#   --changer-certificat   seulement installer ou remplacer le certificat HTTPS, puis recharger nginx
#   --annuaire             seulement régler (ou corriger, ou couper) la connexion par l'annuaire de la collectivité,
#                          puis l'essayer ; réglages d'avant remis si l'essai échoue et qu'on le demande
#   --sans-nginx           n'installe pas le site nginx
#   --oui                  aucune question : réponses du fichier et des options ; mot de passe du relais dans la
#                          variable d'environnement SENIORS_SMTP_PASSWORD, d'un .pfx dans SENIORS_PFX_PASSWORD, du
#                          compte de service de l'annuaire dans SENIORS_LDAP_BIND_PASSWORD
#   --aide                 affiche cette aide
# =============================================================================
set -Eeuo pipefail
umask 022

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE="$(cd "$DEPLOY_DIR/.." && pwd)"
# shellcheck source=scripts/lib/commun.sh
. "$SOURCE/scripts/lib/commun.sh"
# shellcheck source=scripts/lib/reponses.sh
. "$SOURCE/scripts/lib/reponses.sh"

SSL_DIR="/etc/ssl/seniors"
OPTION_NOM=""
OPTION_RELAIS=""
AVEC_NGINX=1
SEULEMENT_CERTIFICAT=0
SEULEMENT_ANNUAIRE=0
FICHIER_REPONSES="$SENIORS_REPONSES"
# Adresses du relais de la DSI retenues (vide = pas de relais : nginx gère HTTPS lui-même).
RELAIS=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --server-name) OPTION_NOM="${2:-}"; shift 2 ;;
        --frontal) OPTION_RELAIS="$(normaliser_relais "${2:-}")"
            [[ -n "$OPTION_RELAIS" ]] || echec "--frontal : indiquez l'adresse IP du relais (ex. --frontal 192.0.2.10)."
            shift 2 ;;
        --reponses) FICHIER_REPONSES="${2:-}"; shift 2 ;;
        --changer-certificat) SEULEMENT_CERTIFICAT=1; shift ;;
        --annuaire) SEULEMENT_ANNUAIRE=1; shift ;;
        --sans-nginx) AVEC_NGINX=0; shift ;;
        --oui) OUI=1; shift ;;
        --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echec "Option inconnue : $1 (voir --aide)" ;;
    esac
done
exiger_root
if [[ "$SEULEMENT_CERTIFICAT" == "1" && "$SEULEMENT_ANNUAIRE" == "1" ]]; then
    echec "--changer-certificat et --annuaire : l'un après l'autre, pas ensemble."
fi
if [[ -n "$OPTION_RELAIS" && "$AVEC_NGINX" == "0" ]]; then
    echec "--frontal et --sans-nginx ne vont pas ensemble : derrière le relais de la DSI, c'est nginx qui reçoit" \
        "ses visites."
fi
OUI="${OUI:-0}"
if [[ "$OUI" != "1" && ! -t 0 ]]; then
    echec "Pas de clavier : lancez le script dans un terminal, ou avec --oui et un fichier de réponses."
fi
TRAVAIL="$(mktemp -d)"
trap 'rm -rf "$TRAVAIL"' EXIT

# =============================================================================
# Outils des questions
# =============================================================================
titre() { printf '\n\033[1m%s\033[0m\n' "$*" >&2; }
explication() { printf '  \033[2m%s\033[0m\n' "$@" >&2; }

demander() {
    # demander VARIABLE "Question" : la valeur actuelle est proposée (modifiable, Entrée = la garder).
    local variable="$1" reponse
    [[ "$OUI" == "1" ]] && return 0
    read -r -e -i "${!variable:-}" -p "  $2 : " reponse
    reponse="$(sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' <<< "$reponse")"
    printf -v "$variable" '%s' "$reponse"
}

demander_valide() {
    # demander_valide VARIABLE "Question" CONTRÔLE "Message si refusé"
    while true; do
        demander "$1" "$2"
        if "$3" "${!1:-}"; then return 0; fi
        [[ "$OUI" == "1" ]] && echec "$4 : « ${!1:-} » (fichier $FICHIER_REPONSES)"
        attention "$4"
    done
}

oui_non() {
    # oui_non "Question" o|n : réponse par défaut si l'on tape Entrée (et en mode --oui).
    local reponse
    if [[ "$OUI" == "1" ]]; then [[ "$2" == "o" ]]; return; fi
    read -r -p "  $1 [$([[ "$2" == "o" ]] && echo "O/n" || echo "o/N")] " reponse
    reponse="${reponse:-$2}"
    [[ "$reponse" =~ ^[oOyY] ]]
}

nom_valide() { local n="${1,,}"; [[ "$n" =~ ^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$ ]]; }
email_valide() { [[ "$1" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]]; }
email_ou_vide() { [[ -z "$1" ]] || email_valide "$1"; }
port_valide() { [[ "$1" =~ ^[0-9]{1,5}$ ]] && (( $1 >= 1 && $1 <= 65535 )); }
non_vide() { [[ -n "$1" ]]; }
fichier_lisible() { [[ -f "$1" && -r "$1" ]]; }
fichier_ou_vide() { [[ -z "$1" ]] || fichier_lisible "$1"; }

# =============================================================================
# Certificat : contrôle et préparation (dans $TRAVAIL, rien n'est installé avant la confirmation)
# =============================================================================
blocs_certificats() { tr -d '\r' | awk '/-----BEGIN CERTIFICATE-----/{p=1} p{print} /-----END CERTIFICATE-----/{p=0}'; }

certificats_en_pem() {
    # certificats_en_pem FICHIER : tous les certificats du fichier en PEM (fichier PEM, ou DER : .cer de Windows).
    if grep -q -- '-----BEGIN CERTIFICATE-----' "$1" 2>/dev/null; then
        blocs_certificats < "$1"
    else
        openssl x509 -inform DER -in "$1" 2>/dev/null
    fi
}

cle_publique() { openssl x509 -in "$1" -noout -pubkey 2>/dev/null | openssl pkey -pubin -outform DER 2>/dev/null | sha256sum; }
cle_publique_de_cle() { openssl pkey -in "$1" -pubout -outform DER 2>/dev/null | sha256sum; }
est_autosigne() {
    [[ "$(openssl x509 -in "$1" -noout -subject 2>/dev/null | cut -d= -f2-)" \
        == "$(openssl x509 -in "$1" -noout -issuer 2>/dev/null | cut -d= -f2-)" ]]
}

resume_certificat() {
    # resume_certificat FICHIER : « émis par …, valable jusqu'au … » (ou « certificat de test »).
    local fin emetteur
    fin="$(date -d "$(openssl x509 -in "$1" -noout -enddate | cut -d= -f2)" '+%d/%m/%Y' 2>/dev/null || echo '?')"
    if est_autosigne "$1"; then
        echo "certificat de test (autosigné), valable jusqu'au $fin"
    else
        emetteur="$(openssl x509 -in "$1" -noout -issuer -nameopt multiline 2>/dev/null \
            | sed -n 's/^ *commonName *= *//p' | head -n 1)"
        echo "émis par ${emetteur:-?}, valable jusqu'au $fin"
    fi
}

controler_certificat() {
    # controler_certificat FULLCHAIN CLÉ NOM : vrai si utilisable pour NOM ; explique sinon.
    local cert="$1" cle="$2" nom="$3"
    if ! openssl x509 -in "$cert" -noout 2>/dev/null; then
        attention "Le certificat est illisible."; return 1
    fi
    if ! openssl pkey -in "$cle" -noout -passin pass: 2>/dev/null; then
        attention "La clé privée est illisible, ou protégée par un mot de passe (demandez-la sans mot de passe à la DSI," \
            "ou le fichier .pfx)."
        return 1
    fi
    if [[ "$(cle_publique "$cert")" != "$(cle_publique_de_cle "$cle")" ]]; then
        attention "La clé privée ne correspond pas à ce certificat (ce ne sont pas les fichiers d'une même paire)."
        return 1
    fi
    if ! openssl x509 -in "$cert" -noout -checkend 0 >/dev/null 2>&1; then
        attention "Ce certificat est expiré."; return 1
    fi
    if ! openssl x509 -in "$cert" -noout -checkhost "$nom" 2>/dev/null | grep -q 'does match'; then
        attention "Ce certificat n'est pas fait pour « $nom » (noms couverts : $(openssl x509 -in "$cert" -noout \
            -ext subjectAltName 2>/dev/null | grep -o 'DNS:[^,]*' | tr '\n' ' '))."
        return 1
    fi
    return 0
}

preparer_certificat() {
    # preparer_certificat CERTIFICAT CLÉ_OU_VIDE CHAÎNE_OU_VIDE : construit $TRAVAIL/fullchain.pem et privkey.pem
    # (certificat du site en premier, puis la chaîne). Fichier .pfx/.p12 : la clé et la chaîne sont dedans.
    local fichier="$1" cle="$2" chaine="$3" mdp="" legacy="" c trouve=0
    rm -f "$TRAVAIL"/c*.pem "$TRAVAIL"/tous.pem "$TRAVAIL/fullchain.pem" "$TRAVAIL/privkey.pem"
    if [[ "$fichier" =~ \.(pfx|p12|PFX|P12)$ ]]; then
        if [[ "$OUI" == "1" ]]; then
            mdp="${SENIORS_PFX_PASSWORD:-}"
        else
            read -r -s -p "  Mot de passe du fichier .pfx (saisie masquée) : " mdp; echo >&2
        fi
        pfx() { PFX_MDP="$mdp" openssl pkcs12 -in "$fichier" -passin env:PFX_MDP ${legacy:+-legacy} "$@" 2>/dev/null; }
        if ! pfx -nokeys -clcerts >/dev/null; then
            legacy=1
            pfx -nokeys -clcerts >/dev/null || { attention "Fichier .pfx illisible ou mot de passe incorrect."; return 1; }
        fi
        pfx -nokeys | blocs_certificats > "$TRAVAIL/tous.pem"
        pfx -nocerts -nodes | openssl pkey -out "$TRAVAIL/privkey.pem" 2>/dev/null \
            || { attention "Pas de clé privée dans le fichier .pfx."; return 1; }
    else
        certificats_en_pem "$fichier" > "$TRAVAIL/tous.pem"
        [[ -s "$TRAVAIL/tous.pem" ]] || { attention "Aucun certificat lisible dans $fichier."; return 1; }
        openssl pkey -in "$cle" -passin pass: -out "$TRAVAIL/privkey.pem" 2>/dev/null \
            || openssl pkey -inform DER -in "$cle" -passin pass: -out "$TRAVAIL/privkey.pem" 2>/dev/null \
            || { attention "Clé privée illisible, ou protégée par un mot de passe : demandez-la sans mot de passe."; \
                 return 1; }
    fi
    if [[ -n "$chaine" ]]; then certificats_en_pem "$chaine" >> "$TRAVAIL/tous.pem"; fi
    # Un certificat par fichier, puis celui qui correspond à la clé en premier.
    awk -v d="$TRAVAIL" '/-----BEGIN CERTIFICATE-----/{n++} n{print > (d "/c" sprintf("%03d", n) ".pem")}' \
        "$TRAVAIL/tous.pem"
    : > "$TRAVAIL/fullchain.pem"
    for c in "$TRAVAIL"/c[0-9]*.pem; do
        if [[ "$trouve" == "0" && "$(cle_publique "$c")" == "$(cle_publique_de_cle "$TRAVAIL/privkey.pem")" ]]; then
            cat "$c" "$TRAVAIL/fullchain.pem" > "$TRAVAIL/f.tmp" && mv "$TRAVAIL/f.tmp" "$TRAVAIL/fullchain.pem"
            trouve=1
        else
            cat "$c" >> "$TRAVAIL/fullchain.pem"
        fi
    done
    [[ "$trouve" == "1" ]] || { attention "Aucun des certificats ne correspond à la clé privée."; return 1; }
    controler_certificat "$TRAVAIL/fullchain.pem" "$TRAVAIL/privkey.pem" "$NOM" || return 1
    chmod 600 "$TRAVAIL/fullchain.pem" "$TRAVAIL/privkey.pem"
}

question_certificat() {
    # Choisit CERT_CHOIX : garder | fichiers | autosigne | plus_tard (et CERT_RESUME pour le récapitulatif).
    local choix=""
    titre "Certificat HTTPS pour $NOM"
    if [[ -f "$SSL_DIR/fullchain.pem" && -f "$SSL_DIR/privkey.pem" ]]; then
        if controler_certificat "$SSL_DIR/fullchain.pem" "$SSL_DIR/privkey.pem" "$NOM"; then
            CERT_RESUME="déjà en place : $(resume_certificat "$SSL_DIR/fullchain.pem")"
            explication "Certificat trouvé dans $SSL_DIR : $(resume_certificat "$SSL_DIR/fullchain.pem")."
            if [[ "$SEULEMENT_CERTIFICAT" == "0" ]] && oui_non "Le garder ?" o; then
                CERT_CHOIX=garder; return 0
            fi
        else
            explication "Le certificat présent dans $SSL_DIR ne convient pas (voir ci-dessus) : il sera remplacé."
        fi
    fi
    if [[ "$OUI" == "1" ]]; then
        choix="${R_CERTIFICAT:-}"
    else
        explication "1) J'ai les fichiers du certificat (donnés par la DSI : .pem, .crt, .cer, .key, ou un seul .pfx)" \
            "2) Certificat de test (autosigné) : le navigateur affiche un avertissement et les tablettes ne pourront" \
            "   pas installer l'application ; à remplacer ensuite (./deploy/install.sh --changer-certificat)" \
            "3) Plus tard : le site ne répondra pas en HTTPS d'ici là"
        while [[ ! "$choix" =~ ^[123]$ ]]; do
            read -r -p "  Votre choix [1/2/3] : " choix
        done
        case "$choix" in 1) choix=fichiers ;; 2) choix=autosigne ;; 3) choix=plus_tard ;; esac
    fi
    case "$choix" in
        fichiers)
            explication "Déposez d'abord les fichiers sur le serveur (par exemple dans /root/), puis donnez leur chemin."
            while true; do
                demander_valide R_CERTIFICAT_FICHIER "Fichier du certificat (ou .pfx)" fichier_lisible \
                    "Fichier introuvable ou illisible"
                local cle_fichier="" chaine_fichier=""
                if [[ ! "$R_CERTIFICAT_FICHIER" =~ \.(pfx|p12|PFX|P12)$ ]]; then
                    demander_valide R_CLE_FICHIER "Fichier de la clé privée" fichier_lisible \
                        "Fichier introuvable ou illisible"
                    cle_fichier="$R_CLE_FICHIER"
                    certificats_en_pem "$R_CERTIFICAT_FICHIER" > "$TRAVAIL/lu.pem" || true
                    if [[ "$(grep -c 'BEGIN CERTIFICATE' "$TRAVAIL/lu.pem")" == "1" ]] \
                        && ! est_autosigne "$TRAVAIL/lu.pem" && [[ "$OUI" != "1" ]]; then
                        explication "Ce fichier ne contient que le certificat du site : ajoutez la chaîne (certificats" \
                            "intermédiaires de l'autorité) si vous l'avez, sinon les tablettes peuvent le refuser."
                        demander_valide chaine_fichier "Fichier de la chaîne (Entrée s'il n'y en a pas)" \
                            fichier_ou_vide "Fichier introuvable ou illisible"
                    fi
                fi
                if preparer_certificat "$R_CERTIFICAT_FICHIER" "$cle_fichier" "$chaine_fichier"; then
                    CERT_CHOIX=fichiers
                    CERT_RESUME="fichiers fournis : $(resume_certificat "$TRAVAIL/fullchain.pem")"
                    ok "Certificat valable pour $NOM : $(resume_certificat "$TRAVAIL/fullchain.pem")."
                    return 0
                fi
                [[ "$OUI" == "1" ]] && echec "Certificat inutilisable (fichier $FICHIER_REPONSES)."
                oui_non "Essayer d'autres fichiers ?" o || { CERT_CHOIX=plus_tard; CERT_RESUME="plus tard"; return 0; }
            done ;;
        autosigne) CERT_CHOIX=autosigne; CERT_RESUME="certificat de test (autosigné), créé pour $NOM" ;;
        *) CERT_CHOIX=plus_tard; CERT_RESUME="plus tard (déposer les fichiers dans $SSL_DIR)" ;;
    esac
}

installer_certificat() {
    local date_jour
    date_jour="$(date +%Y%m%d-%H%M%S)"
    case "$CERT_CHOIX" in
        fichiers|autosigne)
            install -d -m 700 "$SSL_DIR"
            local f
            for f in fullchain.pem privkey.pem; do
                [[ -f "$SSL_DIR/$f" ]] && mv -f "$SSL_DIR/$f" "$SSL_DIR/$f.ancien-$date_jour"
            done
            if [[ "$CERT_CHOIX" == "fichiers" ]]; then
                install -m 600 "$TRAVAIL/fullchain.pem" "$SSL_DIR/fullchain.pem"
                install -m 600 "$TRAVAIL/privkey.pem" "$SSL_DIR/privkey.pem"
            else
                openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj "/CN=$NOM" \
                    -addext "subjectAltName=DNS:$NOM" -keyout "$SSL_DIR/privkey.pem" \
                    -out "$SSL_DIR/fullchain.pem" 2>/dev/null
                chmod 600 "$SSL_DIR"/*.pem
            fi
            ok "Certificat installé dans $SSL_DIR ($(resume_certificat "$SSL_DIR/fullchain.pem"))." ;;
        garder) ok "Certificat gardé : $(resume_certificat "$SSL_DIR/fullchain.pem")." ;;
        *) attention "Pas de certificat : déposez fullchain.pem et privkey.pem plus tard avec" \
            "« ./deploy/install.sh --changer-certificat »." ;;
    esac
}

recharger_nginx() {
    # recharger_nginx : vrai si nginx accepte la configuration et tourne. Sans relais, il faut le certificat ;
    # derrière le relais de la DSI, nginx n'en a pas besoin (HTTP seulement).
    [[ -n "$RELAIS" || -f "$SSL_DIR/fullchain.pem" ]] || return 1
    if nginx -t >/dev/null 2>&1; then
        systemctl enable nginx >/dev/null 2>&1 || true
        systemctl reload-or-restart nginx
    else
        attention "nginx refuse la configuration :"
        nginx -t 2>&1 | sed 's/^/      /' >&2 || true
        return 1
    fi
}

controle_https() {
    # Page de connexion en HTTPS, par la machine elle-même (marche même sans DNS).
    local code
    code="$(curl -sk -o /dev/null -w '%{http_code}' --max-time 10 --resolve "$1:443:127.0.0.1" \
        "https://$1/connexion/" 2>/dev/null || true)"
    [[ "$code" == "200" ]]
}

controle_http_local() {
    # Derrière le relais de la DSI : page de connexion en HTTP sur 127.0.0.1, avec le nom du site dans l'en-tête Host
    # (comme le relais l'envoie). Le certificat et HTTPS sont l'affaire du relais.
    local code
    code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 -H "Host: $1" "http://127.0.0.1/connexion/" \
        2>/dev/null || true)"
    [[ "$code" == "200" ]]
}

question_relais() {
    # Remplit R_RELAIS : adresses du relais de la DSI placé devant ce serveur, ou vide (pas de relais).
    local question="Adresse IP du relais de la DSI placé devant ce serveur (Entrée = aucun)"
    [[ -n "${R_RELAIS:-}" ]] && question="Adresse IP du relais de la DSI placé devant ce serveur (effacer = aucun)"
    titre "Relais de la DSI (Nginx Proxy Manager)"
    explication "Si la DSI publie le site sur Internet par son relais, c'est le relais qui gère le certificat HTTPS ;" \
        "ce serveur reçoit alors les visites en HTTP, et seulement depuis le relais." \
        "Sans relais : laisser vide, ce serveur gère lui-même son certificat." \
        "Plusieurs adresses : séparées par des virgules."
    local refus="Adresse invalide : une adresse IP (ex. 192.0.2.10), ni 127.0.0.1 ni un réseau ;"
    refus+=" plusieurs : séparées par des virgules"
    demander_valide R_RELAIS "$question" relais_valide "$refus"
    R_RELAIS="$(normaliser_relais "${R_RELAIS:-}")"
}

# =============================================================================
# Annuaire de la collectivité (Active Directory, facultatif) : connexion des agents avec leur mot de passe Windows
# =============================================================================
attribut_annuaire_valide() { [[ "${1,,}" == mail || "${1,,}" == userprincipalname ]]; }

preparer_ca_annuaire() {
    # preparer_ca_annuaire FICHIER : $TRAVAIL/annuaire-ca.pem, les certificats de FICHIER (PEM, ou .cer de Windows).
    # FICHIER vide : rien (autorités reconnues par Debian). Explique et échoue si le fichier ne convient pas.
    rm -f "$TRAVAIL/annuaire-ca.pem"
    [[ -n "$1" ]] || return 0
    if ! fichier_lisible "$1"; then attention "Fichier introuvable ou illisible : $1"; return 1; fi
    certificats_en_pem "$1" > "$TRAVAIL/annuaire-ca.pem" 2>/dev/null || true
    if ! openssl x509 -in "$TRAVAIL/annuaire-ca.pem" -noout 2>/dev/null; then
        attention "Aucun certificat lisible dans $1 (attendu : le certificat de l'autorité, en .cer ou .pem)."
        return 1
    fi
    if ! openssl x509 -in "$TRAVAIL/annuaire-ca.pem" -noout -checkend 0 >/dev/null 2>&1; then
        attention "Ce certificat est expiré : demandez à la DSI celui de l'autorité en service."
        return 1
    fi
    chmod 644 "$TRAVAIL/annuaire-ca.pem"
}

resume_autorite() {
    # resume_autorite FICHIER : « Nom de l'autorité, valable jusqu'au … » (premier certificat du fichier).
    local nom fin
    nom="$(openssl x509 -in "$1" -noout -subject -nameopt multiline 2>/dev/null \
        | sed -n 's/^ *commonName *= *//p' | head -n 1)"
    fin="$(date -d "$(openssl x509 -in "$1" -noout -enddate | cut -d= -f2)" '+%d/%m/%Y' 2>/dev/null || echo '?')"
    echo "${nom:-autorité sans nom}, valable jusqu'au $fin"
}

question_serveur_annuaire() {
    # question_serveur_annuaire VARIABLE "Question" : nom d'un serveur de l'annuaire, écrit « nom » ou « nom:port »
    # (vide accepté). Une adresse IP est expliquée, et gardée seulement si on le confirme.
    local variable="$1" hote_port hote port
    while true; do
        demander_valide "$variable" "$2" serveur_annuaire_ou_vide \
            "Nom invalide (ex. dc01.ville.local ; la liaison doit être chiffrée : ldaps://, jamais ldap://)"
        [[ -n "${!variable}" ]] || return 0
        hote_port="$(decouper_serveur_annuaire "${!variable}")"
        hote="${hote_port% *}"
        port="${hote_port#* }"
        printf -v "$variable" '%s' "$hote${port:+:$port}"
        if est_adresse_ipv4 "$hote"; then
            attention "$hote est une adresse IP : le certificat de l'annuaire porte le NOM du serveur, la connexion" \
                "serait refusée. Sur un PC de la mairie, « nslookup $hote » donne ce nom (ligne « Nom : »)."
            [[ "$OUI" == "1" ]] && return 0
            oui_non "Garder quand même cette adresse IP ?" n || continue
        elif ! getent hosts "$hote" >/dev/null; then
            explication "(« $hote » n'est pas connu du DNS de ce serveur : à voir avec la DSI.)"
        fi
        return 0
    done
}

poser_questions_annuaire() {
    # Remplit R_LDAP_* et LDAP_MDP (mot de passe du compte de service, jamais écrit ailleurs que dans seniors.env).
    # Nom du serveur vide : pas de connexion par l'annuaire.
    local saisie
    titre "Annuaire de la collectivité (Active Directory) : facultatif"
    explication "Pour que des agents se connectent avec leur identifiant et leur mot de passe Windows. Aucun compte" \
        "n'est créé tout seul : l'administrateur choisit, compte par compte, qui se connecte ainsi." \
        "À demander à la DSI : nom des serveurs, certificat de leur autorité, compte de service, groupe des agents." \
        "Vide = pas de connexion par l'annuaire (réglable plus tard : ./deploy/install.sh --annuaire)."
    explication "Nom complet du serveur, tel qu'il figure dans son certificat (ex. dc01.ville.local), pas son adresse IP."
    question_serveur_annuaire R_LDAP_SERVEUR "Serveur de l'annuaire"
    if [[ -z "$R_LDAP_SERVEUR" ]]; then LDAP_MDP=""; return 0; fi
    if [[ "$R_LDAP_SERVEUR" == *:* ]]; then
        R_LDAP_PORT="${R_LDAP_SERVEUR##*:}"
        R_LDAP_SERVEUR="${R_LDAP_SERVEUR%:*}"
    fi
    explication "Second serveur, de secours : il sert quand le premier ne répond pas (Entrée = aucun)."
    while true; do
        question_serveur_annuaire R_LDAP_SECOURS "Serveur de secours"
        [[ "${R_LDAP_SECOURS%:*}" != "$R_LDAP_SERVEUR" ]] && break
        [[ "$OUI" == "1" ]] && echec "Le serveur de secours est le même que le premier (fichier $FICHIER_REPONSES)."
        attention "C'est le même serveur que le premier : indiquez l'autre, ou rien."
    done
    R_LDAP_PORT="${R_LDAP_PORT:-636}"
    demander_valide R_LDAP_PORT "Port de la connexion chiffrée (LDAPS, 636 en général)" port_valide \
        "Port invalide (en général 636)"
    explication "Certificat de l'autorité qui a signé celui des serveurs de l'annuaire (fichier .cer ou .pem de la" \
        "DSI, déposé par exemple dans /root/). Entrée sans rien : autorités publiques reconnues par Debian."
    demander_valide R_LDAP_CERTIFICAT "Fichier du certificat de l'autorité" preparer_ca_annuaire \
        "Indiquez le certificat de l'autorité (.cer ou .pem), ou rien"
    explication "Compte de service en lecture seule, créé par la DSI pour l'application : nom complet" \
        "(CN=svc-seniors,OU=…,DC=ville,DC=local) ou identifiant (svc-seniors@ville.local)."
    demander_valide R_LDAP_COMPTE "Compte de service" compte_service_valide \
        "Compte invalide : nom complet (CN=…,DC=…) ou identifiant (nom@domaine)"
    if [[ "$OUI" != "1" ]]; then
        saisie=""
        read -r -s -p "  Mot de passe du compte de service (saisie masquée${LDAP_MDP:+ ; Entrée = garder celui en place}) : " \
            saisie
        echo >&2
        [[ -n "$saisie" ]] && LDAP_MDP="$saisie"
        [[ -n "$LDAP_MDP" ]] || attention "Sans ce mot de passe, la connexion par l'annuaire ne fonctionnera pas."
    fi
    [[ -n "$R_LDAP_BASE" ]] || R_LDAP_BASE="$(base_proposee_annuaire "$R_LDAP_COMPTE" "$R_LDAP_SERVEUR")"
    explication "Endroit où chercher les comptes des agents, en nom complet : tout le domaine (DC=ville,DC=local)" \
        "ou un dossier (OU=Agents,DC=ville,DC=local)."
    demander_valide R_LDAP_BASE "Endroit où chercher" nom_complet_valide \
        "Nom complet invalide (ex. OU=Agents,DC=ville,DC=local)"
    if [[ -n "$R_LDAP_FILTRE" ]]; then
        explication "Filtre écrit à la main par la DSI, gardé tel quel : $R_LDAP_FILTRE"
        if oui_non "Le remplacer par le choix d'un groupe ?" n; then R_LDAP_FILTRE=""; fi
    fi
    if [[ -z "$R_LDAP_FILTRE" ]]; then
        explication "Groupe des agents autorisés (conseillé) : seuls ses membres, directement ou par un groupe qu'il" \
            "contient, pourront être rattachés. Nom complet (ex. CN=GG_Seniors,OU=Groupes,DC=ville,DC=local)." \
            "Vide = tous les comptes actifs de l'endroit choisi. Les comptes désactivés sont toujours exclus."
        demander_valide R_LDAP_GROUPE "Groupe des agents autorisés" nom_complet_ou_vide \
            "Nom complet invalide (ex. CN=GG_Seniors,OU=Groupes,DC=ville,DC=local)"
    fi
    explication "Champ de l'annuaire qui contient l'adresse e-mail des agents (celle de leur compte dans" \
        "l'application) : mail en général, userPrincipalName si l'identifiant Windows est l'adresse e-mail."
    R_LDAP_ATTRIBUT="${R_LDAP_ATTRIBUT:-mail}"
    demander_valide R_LDAP_ATTRIBUT "Champ de l'adresse e-mail (mail ou userPrincipalName)" attribut_annuaire_valide \
        "Réponse attendue : mail ou userPrincipalName"
    if [[ "${R_LDAP_ATTRIBUT,,}" == mail ]]; then R_LDAP_ATTRIBUT=mail; else R_LDAP_ATTRIBUT=userPrincipalName; fi
    R_LDAP_TEST="${R_LDAP_TEST:-${R_ADMIN_EMAIL:-}}"
    explication "Adresse e-mail d'un agent autorisé, cherchée dans l'annuaire lors de l'essai (vide = pas de recherche)."
    demander_valide R_LDAP_TEST "Adresse pour l'essai" email_ou_vide "Adresse e-mail invalide"
}

recapitulatif_annuaire() {
    # Lignes de l'annuaire dans le récapitulatif (aucun mot de passe affiché).
    local ligne
    if [[ -z "$R_LDAP_SERVEUR" ]]; then
        printf '  Annuaire       : %s\n' "aucun (pas de connexion par l'annuaire)" >&2
        return 0
    fi
    printf '  Annuaire       : %s\n' "$(uri_annuaire "$R_LDAP_SERVEUR" "$R_LDAP_PORT" "$R_LDAP_SECOURS")" >&2
    if [[ -s "$TRAVAIL/annuaire-ca.pem" ]]; then
        ligne="$(resume_autorite "$TRAVAIL/annuaire-ca.pem")"
    else
        ligne="autorités publiques reconnues par Debian"
    fi
    printf '  Autorité       : %s\n' "$ligne" >&2
    printf '  Compte service : %s\n' "$R_LDAP_COMPTE, mot de passe $([[ -n "$LDAP_MDP" ]] && echo saisi || echo 'NON saisi')" >&2
    printf '  Chercher dans  : %s\n' "$R_LDAP_BASE" >&2
    if [[ -n "$R_LDAP_FILTRE" ]]; then
        ligne="filtre écrit à la main : $R_LDAP_FILTRE"
    elif [[ -n "$R_LDAP_GROUPE" ]]; then
        ligne="$R_LDAP_GROUPE (comptes actifs)"
    else
        ligne="aucun : tous les comptes actifs de l'endroit choisi"
    fi
    printf '  Groupe         : %s\n' "$ligne" >&2
    printf '  Adresse e-mail : %s\n' "champ $R_LDAP_ATTRIBUT${R_LDAP_TEST:+ ; essai avec $R_LDAP_TEST}" >&2
}

ecrire_annuaire() {
    # Réglages de l'annuaire dans seniors.env (le mot de passe du compte de service ne va QUE là) ; certificat de
    # l'autorité recopié en PEM dans $SENIORS_ANNUAIRE_CA. Nom du serveur vide : connexion par l'annuaire coupée.
    local nom ca=""
    if [[ -z "$R_LDAP_SERVEUR" ]]; then
        for nom in URI CA_FILE BIND_DN BIND_PASSWORD BASE_DN USER_FILTER; do
            regler "$SENIORS_ENV_FICHIER" "SENIORS_LDAP_$nom" ""
        done
        regler "$SENIORS_ENV_FICHIER" SENIORS_LDAP_LOGIN_ATTRIBUTE mail
        return 0
    fi
    if [[ -s "$TRAVAIL/annuaire-ca.pem" ]]; then
        cmp -s "$TRAVAIL/annuaire-ca.pem" "$SENIORS_ANNUAIRE_CA" \
            || install -m 644 -o root -g root "$TRAVAIL/annuaire-ca.pem" "$SENIORS_ANNUAIRE_CA"
        ca="$SENIORS_ANNUAIRE_CA"
        # shellcheck disable=SC2034  # lue par ecrire_reponses (scripts/lib/reponses.sh)
        R_LDAP_CERTIFICAT="$SENIORS_ANNUAIRE_CA"
    fi
    regler "$SENIORS_ENV_FICHIER" SENIORS_LDAP_URI "$(uri_annuaire "$R_LDAP_SERVEUR" "$R_LDAP_PORT" "$R_LDAP_SECOURS")"
    regler "$SENIORS_ENV_FICHIER" SENIORS_LDAP_CA_FILE "$ca"
    regler "$SENIORS_ENV_FICHIER" SENIORS_LDAP_BIND_DN "$R_LDAP_COMPTE"
    regler "$SENIORS_ENV_FICHIER" SENIORS_LDAP_BIND_PASSWORD "$LDAP_MDP"
    regler "$SENIORS_ENV_FICHIER" SENIORS_LDAP_BASE_DN "$R_LDAP_BASE"
    regler "$SENIORS_ENV_FICHIER" SENIORS_LDAP_USER_FILTER "${R_LDAP_FILTRE:-$(filtre_annuaire "$R_LDAP_GROUPE")}"
    regler "$SENIORS_ENV_FICHIER" SENIORS_LDAP_LOGIN_ATTRIBUTE "$R_LDAP_ATTRIBUT"
}

essayer_annuaire() {
    # Essai de connexion à l'annuaire (seniors-manage tester_annuaire) ; en cas d'échec, propose de corriger les
    # réponses et réessaie. Vrai si tout est bon.
    while true; do
        explication "Essai de connexion à l'annuaire${R_LDAP_TEST:+ (recherche de $R_LDAP_TEST)}…"
        if gerer tester_annuaire ${R_LDAP_TEST:+"$R_LDAP_TEST"} > "$TRAVAIL/annuaire.txt" 2>&1; then
            sed 's/^/      /' "$TRAVAIL/annuaire.txt" >&2
            ok "Connexion par l'annuaire prête : l'administrateur peut rattacher les comptes des agents."
            return 0
        fi
        attention "La connexion à l'annuaire ne fonctionne pas encore :"
        sed 's/^/      /' "$TRAVAIL/annuaire.txt" >&2
        if [[ "$OUI" == "1" ]] || ! oui_non "Corriger les réglages de l'annuaire et réessayer ?" o; then
            attention "À reprendre plus tard, depuis le dossier de l'archive : ./deploy/install.sh --annuaire"
            return 1
        fi
        poser_questions_annuaire
        ecrire_annuaire
        systemctl restart seniors.service
        controle_sante || true
        if [[ -z "$R_LDAP_SERVEUR" ]]; then
            attention "Connexion par l'annuaire coupée (réglable plus tard : ./deploy/install.sh --annuaire)."
            return 1
        fi
    done
}

# --- Changer seulement le certificat ------------------------------------------------------------------------
if [[ "$SEULEMENT_CERTIFICAT" == "1" ]]; then
    [[ -f "$SENIORS_ENV_FICHIER" ]] || echec "Activités Seniors n'est pas installé : lancez ./deploy/install.sh."
    RELAIS_EN_PLACE="$(relais_du_site "$SENIORS_SITE_NGINX")"
    if [[ -n "$RELAIS_EN_PLACE" ]]; then
        info "Ce serveur est derrière le relais de la DSI ($RELAIS_EN_PLACE) : le certificat HTTPS est géré par le" \
            "relais (Nginx Proxy Manager) et se change là-bas. Rien à faire sur ce serveur."
        exit 0
    fi
    command -v openssl >/dev/null || echec "openssl est nécessaire (apt-get install openssl)."
    NOM="$(nom_du_site)"
    lire_reponses "$FICHIER_REPONSES"
    question_certificat
    [[ "$CERT_CHOIX" == "plus_tard" ]] && exit 0
    installer_certificat
    recharger_nginx && ok "nginx rechargé." || exit 1
    if controle_https "$NOM"; then
        ok "https://$NOM/ répond avec le nouveau certificat."
    else
        attention "https://$NOM/ ne répond pas : « nginx -t » et « journalctl -u nginx -n 30 »."
    fi
    exit 0
fi

# --- Régler seulement l'annuaire (installation existante) -------------------------------------------------------
if [[ "$SEULEMENT_ANNUAIRE" == "1" ]]; then
    [[ -f "$SENIORS_ENV_FICHIER" ]] || echec "Activités Seniors n'est pas installé : lancez ./deploy/install.sh."
    if [[ ! -f "$SENIORS_COURANTE/accounts/management/commands/tester_annuaire.py" ]]; then
        echec "La version installée ne sait pas encore essayer la connexion à l'annuaire : mettez-la d'abord à jour" \
            "(./deploy/upgrade.sh), puis relancez ./deploy/install.sh --annuaire."
    fi
    command -v openssl >/dev/null || echec "openssl est nécessaire (apt-get install openssl)."
    lire_reponses "$FICHIER_REPONSES"
    # Réglages en place proposés (sinon ceux du fichier des réponses ; avec --oui, ceux du fichier s'il nomme un
    # serveur) ; le mot de passe actuel est gardé si l'on tape Entrée.
    ANNUAIRE_AVANT="$(valeur_dans "$SENIORS_ENV_FICHIER" SENIORS_LDAP_URI)"
    if [[ -n "$ANNUAIRE_AVANT" ]] && [[ "$OUI" != "1" || -z "$R_LDAP_SERVEUR" ]]; then
        reponses_annuaire "$SENIORS_ENV_FICHIER"
    fi
    LDAP_MDP="${SENIORS_LDAP_BIND_PASSWORD:-$(valeur_dans "$SENIORS_ENV_FICHIER" SENIORS_LDAP_BIND_PASSWORD)}"
    printf "\n\033[1;34m  Activités Seniors : connexion par l'annuaire de la collectivité\033[0m\n" >&2
    if [[ -n "$ANNUAIRE_AVANT" ]]; then
        explication "Réglages actuels proposés (Entrée = garder). Pour couper la connexion par l'annuaire : effacer" \
            "le nom du serveur."
    fi
    while true; do
        poser_questions_annuaire
        titre "Récapitulatif"
        recapitulatif_annuaire
        if [[ -z "$R_LDAP_SERVEUR" ]]; then
            [[ -n "$ANNUAIRE_AVANT" ]] || { info "Rien à changer : la connexion par l'annuaire n'est pas réglée."; exit 0; }
            attention "La connexion par l'annuaire sera COUPÉE : les agents qui se connectent par l'annuaire ne pourront" \
                "plus se connecter (l'administrateur peut leur donner un mot de passe de l'application)."
        fi
        echo >&2
        [[ "$OUI" == "1" ]] && break
        reponse=""
        read -r -p "  Enregistrer ? o = oui, c = corriger une réponse, a = abandonner [o/c/a] " reponse
        case "$reponse" in
            [oOyY]*) break ;;
            [aA]*) info "Abandon : rien n'a été modifié."; exit 0 ;;
            *) explication "Reprise des questions (Entrée garde la réponse déjà donnée)." ;;
        esac
    done
    # Réglages d'avant gardés de côté : remis si l'essai échoue et qu'on le demande.
    cp -p "$SENIORS_ENV_FICHIER" "$TRAVAIL/seniors.env.avant"
    [[ -f "$SENIORS_ANNUAIRE_CA" ]] && cp -p "$SENIORS_ANNUAIRE_CA" "$TRAVAIL/annuaire-ca.avant"
    ecrire_annuaire
    systemctl restart seniors.service
    controle_sante || attention "L'application ne répond pas : « journalctl -u seniors -n 50 »."
    RESULTAT=0
    if [[ -z "$R_LDAP_SERVEUR" ]]; then
        ok "Connexion par l'annuaire coupée."
    elif ! essayer_annuaire; then
        RESULTAT=1
        if [[ -n "$ANNUAIRE_AVANT" && "$OUI" != "1" ]] \
            && oui_non "Remettre les réglages de l'annuaire d'avant (ceux qui étaient en place) ?" o; then
            cat "$TRAVAIL/seniors.env.avant" > "$SENIORS_ENV_FICHIER"
            if [[ -f "$TRAVAIL/annuaire-ca.avant" ]]; then cat "$TRAVAIL/annuaire-ca.avant" > "$SENIORS_ANNUAIRE_CA"; fi
            systemctl restart seniors.service
            controle_sante || true
            ok "Réglages d'avant remis : rien n'a changé."
            exit 1
        fi
    fi
    # Réponses gardées pour une prochaine fois (jamais le mot de passe).
    if [[ ! -r "$FICHIER_REPONSES" ]]; then
        reponses_depuis_config "$SENIORS_ENV_FICHIER" "$SOURCE/deploy/env/seniors.env.example"
        [[ -e "$SENIORS_SITE_NGINX" ]] && R_RELAIS="$(relais_du_site "$SENIORS_SITE_NGINX")"
    fi
    ecrire_reponses "$SENIORS_REPONSES"
    exit "$RESULTAT"
fi

# =============================================================================
# A. Questions (rien n'est modifié sur le serveur avant la confirmation)
# =============================================================================
printf "\n\033[1;34m  Installation d'Activités Seniors %s\033[0m\n" "$(version_de "$SOURCE")" >&2
explication "Toutes les questions maintenant, puis un récapitulatif ; l'installation se fait ensuite sans vous."

# Contrôles d'information (rien de bloquant).
if ! grep -qE '^VERSION_ID="?13' /etc/os-release 2>/dev/null; then
    attention "Ce serveur n'est pas une Debian 13 ($(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-inconnu}")) :" \
        "installation non garantie."
fi
if [[ "$(timedatectl show -p NTPSynchronized --value 2>/dev/null)" == "no" ]]; then
    attention "L'heure du serveur n'est pas synchronisée : la double authentification exige une heure juste" \
        "(« timedatectl status » ; serveur de temps de la DSI)."
fi
if [[ "${SENIORS_SANS_APT:-0}" != "1" ]] && ! command -v openssl >/dev/null; then
    { apt-get update -qq && apt-get install -y -qq openssl >/dev/null; } || echec "openssl introuvable : apt-get install openssl"
fi

lire_reponses "$FICHIER_REPONSES"
[[ -r "$FICHIER_REPONSES" ]] && explication "Réponses précédentes proposées ($FICHIER_REPONSES)."
EXISTANTE=0
[[ -f "$SENIORS_ENV_FICHIER" ]] && EXISTANTE=1
SMTP_MDP="${SENIORS_SMTP_PASSWORD:-}"
LDAP_MDP="${SENIORS_LDAP_BIND_PASSWORD:-}"
[[ -n "$OPTION_NOM" ]] && R_NOM_DU_SITE="$OPTION_NOM"
# Relais proposé : celui du site nginx en place (installation existante), sinon celui du fichier ; --frontal l'emporte.
if [[ "$EXISTANTE" == "1" && -e "$SENIORS_SITE_NGINX" ]]; then R_RELAIS="$(relais_du_site "$SENIORS_SITE_NGINX")"; fi
[[ -n "$OPTION_RELAIS" ]] && R_RELAIS="$OPTION_RELAIS"
if [[ "$OUI" == "1" && "$EXISTANTE" == "0" && -z "${R_NOM_DU_SITE:-}" ]]; then
    echec "Indiquez le nom du site : --server-name seniors.ville.fr (ou NOM_DU_SITE dans $FICHIER_REPONSES)."
fi

poser_questions_messagerie() {
    titre "Messagerie (relais SMTP de la collectivité, donné par la DSI)"
    explication "Les e-mails partent par ce relais : invitations des agents, confirmations, rappels, annulations."
    demander R_SMTP_SERVEUR "Serveur du relais (vide = régler plus tard)"
    [[ -z "$R_SMTP_SERVEUR" ]] && return 0
    R_SMTP_PORT="${R_SMTP_PORT:-587}"
    demander_valide R_SMTP_PORT "Port (587 = STARTTLS, 465 = SSL, 25 = sans chiffrement)" port_valide \
        "Port invalide (un nombre, en général 587)"
    explication "Identifiant : laisser vide si le relais accepte ce serveur sans mot de passe (autorisé par son adresse IP)."
    demander R_SMTP_IDENTIFIANT "Identifiant"
    if [[ -n "$R_SMTP_IDENTIFIANT" && "$OUI" != "1" ]]; then
        local saisie=""
        read -r -s -p "  Mot de passe du relais (saisie masquée${SMTP_MDP:+ ; Entrée = garder celui déjà tapé}) : " saisie
        echo >&2
        [[ -n "$saisie" ]] && SMTP_MDP="$saisie"
    fi
    [[ -z "$R_SMTP_IDENTIFIANT" ]] && SMTP_MDP=""
    if [[ -z "$R_EXPEDITEUR_ADRESSE" ]] && email_valide "$R_SMTP_IDENTIFIANT"; then
        R_EXPEDITEUR_ADRESSE="$R_SMTP_IDENTIFIANT"
    fi
    explication "Adresse d'expédition : une vraie boîte du service, consultée (les avis de non-remise y arrivent)."
    demander_valide R_EXPEDITEUR_ADRESSE "Adresse d'expédition" email_valide "Adresse e-mail invalide"
    R_EXPEDITEUR_NOM="${R_EXPEDITEUR_NOM:-Service Seniors}"
    demander R_EXPEDITEUR_NOM "Nom affiché de l'expéditeur"
}

poser_questions() {
    local messagerie_a_regler=1
    if [[ "$EXISTANTE" == "1" ]]; then
        NOM="$(nom_du_site)"
        titre "Installation existante trouvée : $NOM"
        explication "Sa configuration ($SENIORS_ENV_FICHIER, clés comprises) est gardée telle quelle." \
            "Pour une mise à jour : ./deploy/upgrade.sh ; pour tout effacer : ./deploy/desinstaller.sh" \
            "Pour régler la connexion par l'annuaire de la collectivité : ./deploy/install.sh --annuaire"
        if [[ -n "$(valeur_dans "$SENIORS_ENV_FICHIER" SENIORS_SMTP_HOST)" \
            && "$(valeur_dans "$SENIORS_ENV_FICHIER" SENIORS_SMTP_HOST)" != *exemple.fr ]]; then
            messagerie_a_regler=0
        fi
    else
        titre "Site"
        explication "Le nom tapé par les agents et les tablettes, sans https:// (ex. seniors.ville.fr)."
        demander_valide R_NOM_DU_SITE "Nom du site" nom_valide "Nom invalide (lettres minuscules, chiffres, points, tirets)"
        R_NOM_DU_SITE="${R_NOM_DU_SITE,,}"
        NOM="$R_NOM_DU_SITE"
        if ! getent hosts "$NOM" >/dev/null; then
            explication "(« $NOM » n'est pas encore connu du DNS de ce serveur : à faire créer par la DSI pour les tablettes.)"
        fi
        explication "Collectivité, affichée en pied de page (ex. Ville de Montluçon)."
        demander R_COLLECTIVITE "Collectivité"
    fi

    if [[ "$EXISTANTE" == "0" || "$messagerie_a_regler" == "1" ]]; then
        poser_questions_messagerie
        MESSAGERIE_A_ECRIRE=1
    else
        MESSAGERIE_A_ECRIRE=0
    fi

    CERT_CHOIX=garder
    CERT_RESUME=""
    if [[ "$AVEC_NGINX" == "1" ]]; then
        question_relais
        if [[ -n "$R_RELAIS" ]]; then
            CERT_CHOIX=relais
            CERT_RESUME="géré par le relais de la DSI (rien à installer sur ce serveur)"
        else
            question_certificat
        fi
    fi

    ADMIN_A_CREER=1
    if [[ "$EXISTANTE" == "1" ]] && command -v psql >/dev/null \
        && [[ "$(runuser -u postgres -- psql -d "$SENIORS_BASE" -tAc 'SELECT count(*) FROM core_agent' 2>/dev/null \
        || echo 0)" -gt 0 ]]; then
        ADMIN_A_CREER=0
    else
        titre "Premier administrateur"
        explication "Il reçoit un e-mail pour choisir son mot de passe, puis active la double authentification" \
            "sur son téléphone. Les autres comptes se créent ensuite dans l'application. Vide = plus tard."
        demander_valide R_ADMIN_EMAIL "Son adresse e-mail professionnelle" email_ou_vide "Adresse e-mail invalide"
        if [[ -n "$R_ADMIN_EMAIL" ]]; then
            R_ADMIN_EMAIL="${R_ADMIN_EMAIL,,}"
            demander_valide R_ADMIN_NOM "Son prénom et son nom" non_vide "Le nom est nécessaire"
        else
            ADMIN_A_CREER=0
        fi
    fi

    if [[ "$EXISTANTE" == "0" ]]; then
        poser_questions_annuaire
        ANNUAIRE_A_ECRIRE=1
    else
        ANNUAIRE_A_ECRIRE=0
    fi
}

recapitulatif() {
    local expediteur acces="sans identifiant"
    titre "Récapitulatif"
    printf '  Site           : %s\n' "https://$NOM" >&2
    if [[ "$EXISTANTE" == "0" ]]; then
        printf '  Collectivité   : %s\n' "${R_COLLECTIVITE:-(vide)}" >&2
    fi
    if [[ "$MESSAGERIE_A_ECRIRE" == "1" ]]; then
        if [[ -n "$R_SMTP_SERVEUR" ]]; then
            expediteur="${R_EXPEDITEUR_NOM:+$R_EXPEDITEUR_NOM <}$R_EXPEDITEUR_ADRESSE${R_EXPEDITEUR_NOM:+>}"
            if [[ -n "$R_SMTP_IDENTIFIANT" ]]; then
                acces="identifiant $R_SMTP_IDENTIFIANT, mot de passe $([[ -n "$SMTP_MDP" ]] && echo saisi || echo 'NON saisi')"
            fi
            printf '  Messagerie     : %s\n' "$R_SMTP_SERVEUR, port $R_SMTP_PORT, $acces" >&2
            printf '  Expéditeur     : %s\n' "$expediteur" >&2
        else
            printf '  Messagerie     : %s\n' "plus tard (aucun e-mail ne partira d'ici là)" >&2
        fi
    else
        printf '  Messagerie     : %s\n' "réglages actuels gardés" >&2
    fi
    if [[ "$AVEC_NGINX" == "1" ]]; then
        if [[ -n "$R_RELAIS" ]]; then
            printf '  Relais DSI     : %s\n' "$R_RELAIS (visites reçues en HTTP, port 80, depuis le relais seulement)" \
                >&2
        else
            printf '  Relais DSI     : %s\n' "aucun (ce serveur gère lui-même HTTPS)" >&2
        fi
        printf '  Certificat     : %s\n' "$CERT_RESUME" >&2
    fi
    if [[ "$ADMIN_A_CREER" == "1" ]]; then
        printf '  Administrateur : %s\n' "$R_ADMIN_NOM <$R_ADMIN_EMAIL>" >&2
    elif [[ "$EXISTANTE" == "1" ]]; then
        printf '  Administrateur : %s\n' "comptes déjà présents" >&2
    else
        printf '  Administrateur : %s\n' "plus tard (seniors-manage createadmin)" >&2
    fi
    if [[ "$ANNUAIRE_A_ECRIRE" == "1" ]]; then
        recapitulatif_annuaire
    else
        printf '  Annuaire       : %s\n' "réglages actuels gardés (pour les changer : ./deploy/install.sh --annuaire)" >&2
    fi
    echo >&2
}

while true; do
    poser_questions
    recapitulatif
    [[ "$OUI" == "1" ]] && break
    reponse=""
    read -r -p "  Lancer l'installation ? o = oui, c = corriger une réponse, a = abandonner [o/c/a] " reponse
    case "$reponse" in
        [oOyY]*) break ;;
        [aA]*) info "Abandon : rien n'a été modifié sur le serveur."; exit 0 ;;
        *) explication "Reprise des questions (Entrée garde la réponse déjà donnée)." ;;
    esac
done
if [[ "$AVEC_NGINX" == "1" ]]; then RELAIS="$R_RELAIS"; fi

# =============================================================================
# B. Installation (plus aucune question, sauf si l'e-mail de test est refusé)
# =============================================================================
ETAPES=9
etape() { printf '\n\033[1;34m==> Étape %s/%s : %s\033[0m\n' "$1" "$ETAPES" "$2" >&2; }

ecrire_messagerie() {
    # Réglages de la messagerie dans seniors.env (le mot de passe ne va QUE là).
    local depart
    [[ -n "$R_SMTP_SERVEUR" ]] || return 0
    depart="$R_EXPEDITEUR_ADRESSE"
    [[ -n "$R_EXPEDITEUR_NOM" ]] && depart="$R_EXPEDITEUR_NOM <$R_EXPEDITEUR_ADRESSE>"
    regler "$SENIORS_ENV_FICHIER" SENIORS_MAIL_FROM "$depart"
    regler "$SENIORS_ENV_FICHIER" SENIORS_SMTP_HOST "$R_SMTP_SERVEUR"
    regler "$SENIORS_ENV_FICHIER" SENIORS_SMTP_PORT "$R_SMTP_PORT"
    regler "$SENIORS_ENV_FICHIER" SENIORS_SMTP_USER "$R_SMTP_IDENTIFIANT"
    regler "$SENIORS_ENV_FICHIER" SENIORS_SMTP_PASSWORD "$SMTP_MDP"
}

etape 1 "Paquets Debian"
if [[ "${SENIORS_SANS_APT:-0}" != "1" ]]; then
    apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3 python3-venv postgresql libpq5 nginx curl openssl \
        >/dev/null
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 13) else 1)' \
    || echec "Python 3.13 ou plus récent est nécessaire (Debian 13)."
ok "Paquets présents."

etape 2 "Utilisateur et dossiers"
id -u "$SENIORS_UTILISATEUR" >/dev/null 2>&1 \
    || useradd --system --home-dir "$SENIORS_RACINE" --shell /usr/sbin/nologin "$SENIORS_UTILISATEUR"
install -d -m 755 "$SENIORS_RACINE" "$SENIORS_VERSIONS"
install -d -m 750 -g "$SENIORS_UTILISATEUR" "$SENIORS_CONFIG_DIR"
install -d -m 700 "$SENIORS_SAUVEGARDES"
ok "Utilisateur « $SENIORS_UTILISATEUR » et dossiers prêts."

etape 3 "Base PostgreSQL"
systemctl enable --now postgresql >/dev/null 2>&1
if ! runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='$SENIORS_UTILISATEUR'" | grep -q 1; then
    runuser -u postgres -- createuser "$SENIORS_UTILISATEUR"
fi
if ! runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_database WHERE datname='$SENIORS_BASE'" | grep -q 1; then
    runuser -u postgres -- createdb -O "$SENIORS_UTILISATEUR" -E UTF8 "$SENIORS_BASE"
fi
ok "Base « $SENIORS_BASE » prête (connexion locale sans mot de passe)."

etape 4 "Configuration"
if [[ "$EXISTANTE" == "0" ]]; then
    cle() { python3 -c 'import secrets; print(secrets.token_urlsafe(64))'; }
    install -m 640 -o root -g "$SENIORS_UTILISATEUR" "$SOURCE/deploy/env/seniors.env.example" "$SENIORS_ENV_FICHIER"
    regler "$SENIORS_ENV_FICHIER" SENIORS_SECRET_KEY "$(cle)"
    regler "$SENIORS_ENV_FICHIER" SENIORS_TOTP_KEY "$(cle)"
    regler "$SENIORS_ENV_FICHIER" SENIORS_SITE_URL "https://$NOM"
    regler "$SENIORS_ENV_FICHIER" SENIORS_ALLOWED_HOSTS "$NOM"
    regler "$SENIORS_ENV_FICHIER" SENIORS_LICENSEE_NAME "$R_COLLECTIVITE"
    for ligne in "${R_SUPPLEMENTAIRES[@]}"; do
        regler "$SENIORS_ENV_FICHIER" "${ligne%%=*}" "${ligne#*=}"
    done
    ok "$SENIORS_ENV_FICHIER créé (clés générées)."
else
    ok "$SENIORS_ENV_FICHIER existant gardé."
fi
if [[ "$MESSAGERIE_A_ECRIRE" == "1" ]]; then
    ecrire_messagerie
    if [[ -n "$R_SMTP_SERVEUR" ]]; then
        ok "Messagerie réglée."
    else
        attention "Messagerie à régler plus tard dans $SENIORS_ENV_FICHIER."
    fi
fi
if [[ "$ANNUAIRE_A_ECRIRE" == "1" && -n "$R_LDAP_SERVEUR" ]]; then
    ecrire_annuaire
    ok "Annuaire réglé (essai de connexion à l'étape 8)."
fi
chown root:"$SENIORS_UTILISATEUR" "$SENIORS_ENV_FICHIER"
chmod 640 "$SENIORS_ENV_FICHIER"

etape 5 "Certificat"
if [[ "$AVEC_NGINX" != "1" ]]; then
    ok "Sans nginx (--sans-nginx) : pas de certificat."
elif [[ -n "$RELAIS" ]]; then
    ok "Certificat géré par le relais de la DSI (Nginx Proxy Manager) : rien à installer sur ce serveur."
else
    installer_certificat
fi

etape 6 "Application (quelques minutes)"
CIBLE="$(installer_version "$SOURCE")"
activer_version "$CIBLE"
gerer migrate --noinput -v 0
gerer check --deploy --fail-level ERROR >/dev/null
ok "Version $(version_de "$SOURCE") installée, base à jour."

etape 7 "Services et site nginx"
install -m 644 "$SOURCE"/deploy/systemd/*.service "$SOURCE"/deploy/systemd/*.timer /etc/systemd/system/
install -m 755 "$SOURCE/scripts/manage.sh" /usr/local/bin/seniors-manage
install -m 755 "$SOURCE/scripts/infos-relais.sh" /usr/local/bin/seniors-infos-relais
install -m 755 "$SOURCE/scripts/mettre-a-jour-systeme.sh" /usr/local/bin/seniors-mise-a-jour-systeme
retirer_reglages_abandonnes "$SENIORS_ENV_FICHIER"
systemctl daemon-reload
systemctl enable "${SENIORS_UNITES[@]}" >/dev/null 2>&1
systemctl restart seniors.service
systemctl start "${SENIORS_UNITES[@]}"
controle_sante || echec "L'application ne répond pas : voir « journalctl -u seniors -n 50 »."
ok "Application démarrée."
HTTPS_OK=0
if [[ "$AVEC_NGINX" == "1" ]]; then
    if [[ -n "$RELAIS" ]]; then
        # Derrière le relais de la DSI : HTTP seulement, adresse réelle des visiteurs crue seulement venant du relais.
        site_nginx "$SOURCE/deploy/nginx/seniors-frontal.conf" "$NOM" "$RELAIS" > "$TRAVAIL/seniors.conf"
    else
        site_nginx "$SOURCE/deploy/nginx/seniors.conf" "$NOM" > "$TRAVAIL/seniors.conf"
    fi
    if [[ ! -e /proc/net/if_inet6 ]]; then
        # Serveur sans IPv6 : nginx refuserait de démarrer sur « [::] ».
        sed -i '/listen \[::\]/d' "$TRAVAIL/seniors.conf"
        if [[ -e /etc/nginx/sites-enabled/default ]] && grep -q 'listen \[::\]' /etc/nginx/sites-enabled/default; then
            rm -f /etc/nginx/sites-enabled/default
            attention "IPv6 absent : site nginx par défaut désactivé (il écoute sur IPv6)."
        fi
    fi
    if [[ -f /etc/nginx/sites-available/seniors ]] && ! cmp -s "$TRAVAIL/seniors.conf" /etc/nginx/sites-available/seniors; then
        if [[ "$(relais_du_site /etc/nginx/sites-available/seniors)" != "$RELAIS" ]]; then
            # Relais ajouté, changé ou retiré : le site en place ne convient plus, il est remplacé (copie gardée).
            ANCIEN_SITE="/etc/nginx/sites-available/seniors.ancien-$(date +%Y%m%d-%H%M%S)"
            mv -f /etc/nginx/sites-available/seniors "$ANCIEN_SITE"
            install -m 644 "$TRAVAIL/seniors.conf" /etc/nginx/sites-available/seniors
            if [[ -n "$RELAIS" ]]; then
                attention "Site nginx remplacé pour le relais de la DSI ($RELAIS) ; l'ancien est gardé : $ANCIEN_SITE"
            else
                attention "Site nginx remplacé : plus de relais, ce serveur gère HTTPS ;" \
                    "l'ancien est gardé : $ANCIEN_SITE"
            fi
        else
            install -m 644 "$TRAVAIL/seniors.conf" /etc/nginx/sites-available/seniors.nouveau
            attention "Configuration nginx existante gardée ; modèle de cette version : /etc/nginx/sites-available/seniors.nouveau"
        fi
    else
        install -m 644 "$TRAVAIL/seniors.conf" /etc/nginx/sites-available/seniors
    fi
    ln -sfn /etc/nginx/sites-available/seniors /etc/nginx/sites-enabled/seniors
    if [[ -n "$RELAIS" ]]; then
        if recharger_nginx && controle_http_local "$NOM"; then
            HTTPS_OK=1
            ok "La page de connexion répond en local (http://127.0.0.1, nom $NOM) ; HTTPS est assuré par le relais."
        else
            attention "La page de connexion ne répond pas en local (http://127.0.0.1, nom $NOM) :" \
                "« nginx -t » et « journalctl -u nginx -n 30 »."
        fi
    elif recharger_nginx && controle_https "$NOM"; then
        HTTPS_OK=1
        ok "https://$NOM/ répond."
    elif [[ "$CERT_CHOIX" == "plus_tard" ]]; then
        attention "HTTPS en attente du certificat : ./deploy/install.sh --changer-certificat"
    else
        attention "https://$NOM/ ne répond pas : « nginx -t » et « journalctl -u nginx -n 30 »."
    fi
fi

etape 8 "E-mail de test, annuaire"
EMAIL_OK=0
DEST_TEST="${R_ADMIN_EMAIL:-$R_EXPEDITEUR_ADRESSE}"
if [[ -z "$(valeur_dans "$SENIORS_ENV_FICHIER" SENIORS_SMTP_HOST)" \
    || "$(valeur_dans "$SENIORS_ENV_FICHIER" SENIORS_SMTP_HOST)" == *exemple.fr ]]; then
    attention "Messagerie pas encore réglée : test sauté."
elif [[ -z "$DEST_TEST" ]]; then
    attention "Aucune adresse pour l'e-mail de test : « bash scripts/tester-email.sh votre.adresse@… » plus tard."
else
    while true; do
        explication "Envoi d'un e-mail de test à $DEST_TEST…"
        bash "$SOURCE/scripts/tester-email.sh" "$DEST_TEST" > "$TRAVAIL/email.txt" 2>&1 && RESULTAT=0 || RESULTAT=1
        sleep 1  # le script écrit son rapport par « tee » : laisser finir l'écriture
        if [[ "$RESULTAT" == "0" ]] && ! grep -q '^\[ÉCHEC\]' "$TRAVAIL/email.txt"; then
            EMAIL_OK=1
            ok "E-mail de test accepté par le relais : regardez la boîte de $DEST_TEST (et les indésirables)."
            break
        fi
        attention "L'e-mail de test n'est pas parti :"
        grep -E '^\[ÉCHEC\]|^ +→' "$TRAVAIL/email.txt" | sed 's/^/      /' >&2 || true
        if [[ "$OUI" == "1" ]] || ! oui_non "Corriger les réglages de la messagerie et réessayer ?" o; then
            attention "À reprendre plus tard : nano $SENIORS_ENV_FICHIER, systemctl restart seniors," \
                "puis bash $SOURCE/scripts/tester-email.sh $DEST_TEST"
            break
        fi
        poser_questions_messagerie
        if [[ -z "$R_SMTP_SERVEUR" ]]; then
            attention "Messagerie à régler plus tard dans $SENIORS_ENV_FICHIER (puis systemctl restart seniors)."
            break
        fi
        ecrire_messagerie
        systemctl restart seniors.service
        controle_sante || true
    done
fi
ANNUAIRE_OK=1
if [[ -n "$(valeur_dans "$SENIORS_ENV_FICHIER" SENIORS_LDAP_URI)" ]]; then
    essayer_annuaire || ANNUAIRE_OK=0
elif [[ "$ANNUAIRE_A_ECRIRE" == "1" ]]; then
    explication "Pas de connexion par l'annuaire (réglable plus tard : ./deploy/install.sh --annuaire)."
fi

etape 9 "Sauvegarde, administrateur, vérification"
"$SOURCE/scripts/backup.sh" >/dev/null && ok "Sauvegarde faite dans $SENIORS_SAUVEGARDES."
if [[ "$ADMIN_A_CREER" == "1" ]]; then
    if gerer createadmin --email "$R_ADMIN_EMAIL" --nom "$R_ADMIN_NOM"; then
        ok "Administrateur créé : $R_ADMIN_NOM <$R_ADMIN_EMAIL>."
    else
        attention "Administrateur non créé (voir ci-dessus)."
    fi
fi
# Réponses gardées pour une prochaine fois (jamais le mot de passe).
if [[ "$EXISTANTE" == "0" ]]; then
    R_NOM_DU_SITE="$NOM"
    case "$CERT_CHOIX" in garder|relais) R_CERTIFICAT="" ;; *) R_CERTIFICAT="$CERT_CHOIX" ;; esac
    ecrire_reponses "$SENIORS_REPONSES"
fi
if bash "$SOURCE/scripts/verifier-installation.sh" "$NOM" > "$TRAVAIL/verification.txt" 2>&1; then :; fi
grep -E '^Vérifications réussies' "$TRAVAIL/verification.txt" | sed 's/^/  /' >&2 || true
grep -E '^\[ÉCHEC\]' "$TRAVAIL/verification.txt" | sed 's/^/  /' >&2 || true
grep -E '^Rapport écrit dans' "$TRAVAIL/verification.txt" | sed 's/^/  /' >&2 || true

# =============================================================================
# Bilan
# =============================================================================
printf '\n\033[1;32m  Installation terminée : https://%s\033[0m\n\n' "$NOM" >&2
echo "  À faire maintenant :" >&2
echo "    1. Copier $SENIORS_ENV_FICHIER dans le coffre de la DSI : il contient les clés (sans elles, chaque" >&2
echo "       agent devrait réactiver sa double authentification)." >&2
echo "    2. Appliquer les correctifs de sécurité de Debian et les rendre automatiques :" \
    "seniors-mise-a-jour-systeme" >&2
if [[ "$ADMIN_A_CREER" == "1" ]]; then
    echo "    3. $R_ADMIN_NOM reçoit un e-mail pour choisir son mot de passe (lien aussi affiché ci-dessus)," >&2
    echo "       puis active la double authentification sur son téléphone à la première connexion." >&2
fi
[[ "$EMAIL_OK" == "1" ]] || echo "    - Messagerie à vérifier : bash $SOURCE/scripts/tester-email.sh adresse@…" >&2
[[ "$ANNUAIRE_OK" == "1" ]] || echo "    - Annuaire à corriger : ./deploy/install.sh --annuaire" >&2
[[ "$CERT_CHOIX" == "autosigne" ]] && echo "    - Certificat de test : le remplacer par celui de la DSI dès que possible :" \
    "./deploy/install.sh --changer-certificat" >&2
if [[ -n "$RELAIS" ]]; then
    if [[ "$HTTPS_OK" == "0" ]]; then
        echo "    - La page de connexion ne répond pas encore en local (voir ci-dessus)." >&2
    fi
    echo "    - Faire régler le relais de la DSI avec les informations ci-dessous (détail des réglages :" >&2
    echo "      docs/exploitation/installation.md, « Installation derrière le relais de la DSI »)." >&2
elif [[ "$AVEC_NGINX" == "1" && "$HTTPS_OK" == "0" ]]; then
    echo "    - HTTPS ne répond pas encore (voir ci-dessus)." >&2
fi
echo "    - Premiers réglages dans l'application : docs/exploitation/procedure-installation.md, § 8." >&2
echo >&2
if [[ "$AVEC_NGINX" == "1" ]]; then
    # Aussi à tout moment, sans rien modifier : seniors-infos-relais
    afficher_infos_relais "$NOM" "$RELAIS" | sed 's/^/  /' >&2
    echo >&2
fi
