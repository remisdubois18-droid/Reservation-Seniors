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
#      correctifs de sécurité de Debian rendus automatiques (unattended-upgrades, needrestart), sauf
#      --sans-correctifs-automatiques ;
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
# Derrière le relais de la DSI (Nginx Proxy Manager, qui gère le certificat public) : répondre à la question
# « Adresse IP du relais » (ou --frontal) ; nginx ne sert alors que le relais (seniors-frontal.conf), de préférence
# en HTTPS (port 443, certificat interne sur ce serveur : liaison chiffrée), sinon en HTTP (port 80, seulement sur
# un réseau dédié, isolé des postes). Sans relais (réponse vide, cas par défaut), nginx gère HTTPS lui-même.
# Pare-feu local (nftables, facultatif) : proposé par ./deploy/regler-ouverture.sh.
#
# Les réponses (jamais le mot de passe) sont gardées dans /root/seniors-installation.conf et proposées au
# lancement suivant. Relançable sans danger : une installation existante garde sa configuration ; le script ne
# demande que ce qui manque (messagerie encore à l'exemple, certificat, premier administrateur).
#
# Installation complète : ./deploy/assistant.sh (c'est ce script ; même nom que pour Rendevo, le site du conservatoire).
# Avant ou après l'installation, chaque partie se règle à part, avec son propre script, lancé depuis le dossier de
# l'archive ou depuis /opt/seniors/current (mêmes noms que pour Rendevo) :
#   ./deploy/regler-systeme.sh     le système seul : paquets Debian, PostgreSQL, heure, correctifs automatiques, contrôles
#   ./deploy/regler-annuaire.sh    connexion des agents par l'annuaire de la collectivité (= --annuaire) ; avec
#                                  --depuis-conservatoire, les réglages de Rendevo sont repris
#   ./deploy/regler-ouverture.sh   ouverture sur l'extérieur : nom public du site, relais de la DSI, certificat
#                                  (= --ouverture ; certificat seul : --changer-certificat)
#   ./deploy/regler-messagerie.sh  relais d'envoi des e-mails, puis e-mail de test (= --messagerie)
# Fiche des valeurs propres à Montluçon (lecture seule) : bash /root/kit-RESSE-<version>/serveur/seniors-fiche-infos.sh
# (comme rendevo-fiche-infos.sh pour le conservatoire). Informations détaillées du serveur : scripts/collecter-infos.sh.
#
# Options :
#   --server-name NOM      nom du site (sinon demandé)
#   --frontal IP[,IP…]     adresse du relais de la DSI placé devant ce serveur (plusieurs : séparées par des virgules) :
#                          le certificat public est géré par le relais, nginx ne sert que lui
#   --liaison https|http   avec le relais : liaison chiffrée (https, recommandé, certificat interne sur ce serveur) ou
#                          en clair (http, seulement sur un réseau dédié, isolé des postes)
#   --reponses FICHIER     réponses proposées (défaut : /root/seniors-installation.conf)
#   --changer-certificat   seulement installer ou remplacer le certificat HTTPS, puis recharger nginx
#   --annuaire             seulement régler (ou corriger, ou couper) la connexion par l'annuaire de la collectivité,
#                          puis l'essayer ; réglages d'avant remis si l'essai échoue et qu'on le demande
#   --depuis-conservatoire [FICHIER]
#                          avec --annuaire : réglages proposés = ceux de Rendevo (le site du conservatoire), lus dans
#                          FICHIER (défaut : /etc/resco/resco.env, Rendevo installé sur ce serveur ; sinon le fichier
#                          écrit par scripts/exporter-annuaire-conservatoire.sh), mot de passe du compte de service
#                          compris (jamais affiché)
#   --ouverture            seulement ouvrir le site sur l'extérieur (ou changer cette ouverture) : nom public du site,
#                          relais de la DSI, certificat ; adresse des liens envoyés par e-mail et site nginx mis à jour ;
#                          pare-feu local proposé (gardé seulement si l'accès SSH marche encore)
#   --messagerie           seulement régler le relais d'envoi des e-mails, puis envoyer un e-mail de test
#   --sans-nginx           n'installe pas le site nginx
#   --sans-correctifs-automatiques
#                          ne rend pas automatiques les correctifs de sécurité de Debian (la DSI applique ses propres
#                          règles) ; ils restent à appliquer avec seniors-mise-a-jour-systeme --sans-automatique
#   --modele               affiche le modèle du fichier de réponses, déjà rempli pour seniors.montlucon.fr (rangé dans
#                          le kit sous le nom reponses-modele.conf), sans rien modifier ; copié dans
#                          /root/seniors-installation.conf, ses réponses sont proposées par ./deploy/install.sh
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
# shellcheck source=scripts/lib/parefeu.sh
. "$SOURCE/scripts/lib/parefeu.sh"

SSL_DIR="/etc/ssl/seniors"
OPTION_NOM=""
OPTION_RELAIS=""
AVEC_NGINX=1
CORRECTIFS_AUTO=1
SEULEMENT_CERTIFICAT=0
SEULEMENT_ANNUAIRE=0
SEULEMENT_OUVERTURE=0
SEULEMENT_MESSAGERIE=0
# --depuis-conservatoire : fichier des réglages de Rendevo à reprendre (vide = non).
DEPUIS_CONSERVATOIRE=""
FICHIER_REPONSES="$SENIORS_REPONSES"
# Adresses du relais de la DSI retenues (vide = pas de relais : nginx gère HTTPS lui-même), et liaison avec lui.
RELAIS=""
LIAISON="https"
OPTION_LIAISON=""
# 1 : le certificat demandé sert seulement à la liaison chiffrée avec le relais (certificat interne).
CERT_POUR_RELAIS=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --server-name) OPTION_NOM="${2:-}"; shift 2 ;;
        --frontal) OPTION_RELAIS="$(normaliser_relais "${2:-}")"
            [[ -n "$OPTION_RELAIS" ]] || echec "--frontal : indiquez l'adresse IP du relais (ex. --frontal 192.0.2.10)."
            shift 2 ;;
        --liaison) OPTION_LIAISON="${2:-}"
            liaison_valide "$OPTION_LIAISON" || echec "--liaison : https (recommandé) ou http."
            shift 2 ;;
        --reponses) FICHIER_REPONSES="${2:-}"; shift 2 ;;
        --changer-certificat) SEULEMENT_CERTIFICAT=1; shift ;;
        --annuaire) SEULEMENT_ANNUAIRE=1; shift ;;
        --depuis-conservatoire)
            if [[ -n "${2:-}" && "${2:-}" != --* ]]; then DEPUIS_CONSERVATOIRE="$2"; shift 2
            else DEPUIS_CONSERVATOIRE="/etc/resco/resco.env"; shift; fi ;;
        --ouverture) SEULEMENT_OUVERTURE=1; shift ;;
        --messagerie) SEULEMENT_MESSAGERIE=1; shift ;;
        --sans-nginx) AVEC_NGINX=0; shift ;;
        --sans-correctifs-automatiques) CORRECTIFS_AUTO=0; shift ;;
        --oui) OUI=1; shift ;;
        --modele) MODELE=1; shift ;;
        --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echec "Option inconnue : $1 (voir --aide)" ;;
    esac
done
if [[ "${MODELE:-0}" == "1" ]]; then
    # Modèle du fichier de réponses (aucun secret, rien n'est modifié) : les valeurs du site seniors.montlucon.fr,
    # communes avec le conservatoire (même relais d'envoi des e-mails), le reste à compléter.
    cat <<'MODELE_FIN'
# Activités Seniors — fichier de réponses pour une installation sans question (modèle du kit).
# Format : NOM=valeur, une par ligne, sans guillemets. AUCUN mot de passe ici : ils se donnent au lancement, par les
# variables SENIORS_SMTP_PASSWORD (relais d'envoi des e-mails), SENIORS_PFX_PASSWORD (certificat .pfx) et
# SENIORS_LDAP_BIND_PASSWORD (compte de service de l'annuaire), ou se tapent si l'on lance sans --oui.
# Utilisation, en root, dans le dossier de l'archive décompressée :
#     cp /root/kit-RESSE-<version>/serveur/reponses-modele.conf /root/seniors-installation.conf
#     nano /root/seniors-installation.conf            (compléter les lignes vides utiles)
#     ./deploy/install.sh                             (les réponses sont proposées, Entrée les garde)
# Une valeur vide = question sans réponse : l'installation la demande. Avec --oui (sans question), les parties vides
# sont sautées (pas d'administrateur, pas de certificat…) : préférer l'installation avec questions ci-dessus.
NOM_DU_SITE=seniors.montlucon.fr
COLLECTIVITE=Ville de Montluçon
# Relais d'envoi des e-mails : le même que pour le conservatoire.
SMTP_SERVEUR=mail.montlucon.com
SMTP_PORT=587
# Identifiant du compte d'Activités Seniors sur le relais : un compte propre, créé par la DSI (dossier d'exploitation,
# section 11) ; vide = relais qui accepte ce serveur sans mot de passe, et le mot de passe n'est alors pas demandé.
SMTP_IDENTIFIANT=
EXPEDITEUR_ADRESSE=rendevo1@mairie-montlucon.fr
EXPEDITEUR_NOM=Service Seniors
# Adresse qui reçoit les alertes de panne et de sécurité (plusieurs : séparées par des virgules ; aucun = pas d'adresse).
ALERTES_EMAIL=dsiinfra@mairie-montlucon.fr
# Annuaire de la collectivité : laisser vide ici, puis, après l'installation, reprendre les réglages du
# conservatoire avec ./deploy/regler-annuaire.sh --depuis-conservatoire (le groupe du service senior est demandé à part).
LDAP_SERVEUR=
LDAP_SECOURS=
LDAP_PORT=
LDAP_STARTTLS=
LDAP_SANS_CHIFFREMENT=
LDAP_EN_CLAIR_JUSQUAU=
LDAP_IP=
LDAP_SECOURS_IP=
LDAP_CERTIFICAT=
LDAP_COMPTE=
LDAP_BASE=
LDAP_GROUPE=
LDAP_FILTRE=
LDAP_ATTRIBUT=
LDAP_TEST=
# Premier administrateur : adresse e-mail professionnelle, prénom et nom.
ADMIN_EMAIL=
ADMIN_NOM=
# Adresse IP du relais de la DSI (Nginx Proxy Manager) placé devant ce serveur ; vide = pas de relais.
RELAIS=
# Liaison entre le relais et ce serveur : https (recommandé, chiffrée) ou http (seulement sur un réseau dédié).
RELAIS_LIAISON=https
# Certificat HTTPS (sans relais, ou relais en HTTPS : certificat interne) : fichiers (CERTIFICAT_FICHIER et
# CLE_FICHIER, déposés dans /root/), autosigne (certificat de test, ou certificat créé sur ce serveur derrière le
# relais) ou plus_tard.
CERTIFICAT=
CERTIFICAT_FICHIER=
CLE_FICHIER=
MODELE_FIN
    exit 0
fi
exiger_root
if (( SEULEMENT_CERTIFICAT + SEULEMENT_ANNUAIRE + SEULEMENT_OUVERTURE + SEULEMENT_MESSAGERIE > 1 )); then
    echec "--changer-certificat, --annuaire, --ouverture et --messagerie : l'un après l'autre, pas ensemble."
fi
if [[ -n "$DEPUIS_CONSERVATOIRE" && "$SEULEMENT_ANNUAIRE" != "1" ]]; then
    echec "--depuis-conservatoire va avec --annuaire (ou ./deploy/regler-annuaire.sh --depuis-conservatoire)."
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
    # demander VARIABLE "Question" : la valeur actuelle est proposée entre crochets, comme pour Rendevo (Entrée = la
    # garder, « aucun » = l'effacer). Jamais préremplie sur la ligne : la procédure dit d'écrire la réponse en entier.
    local variable="$1" reponse
    [[ "$OUI" == "1" ]] && return 0
    if [[ -n "${!variable:-}" && -z "${CROCHETS_EXPLIQUES:-}" ]]; then
        explication "Entre crochets [ ] : la réponse proposée. Entrée = la garder ; aucun = l'effacer."
        CROCHETS_EXPLIQUES=1
    fi
    read -r -e -p "  $2${!variable:+ [${!variable}]} : " reponse || echec "Saisie interrompue."
    reponse="$(sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' <<< "$reponse")"
    if [[ -z "$reponse" ]]; then return 0; fi
    if [[ "${reponse,,}" == aucun ]]; then reponse=""; fi
    printf -v "$variable" '%s' "$reponse"
}

demander_valide() {
    # demander_valide VARIABLE "Question" CONTRÔLE "Message si refusé" : après un refus, la valeur d'avant est proposée.
    local avant="${!1:-}"
    while true; do
        demander "$1" "$2"
        if "$3" "${!1:-}"; then return 0; fi
        [[ "$OUI" == "1" ]] && echec "$4 : « ${!1:-} » (fichier $FICHIER_REPONSES)"
        attention "$4"
        printf -v "$1" '%s' "$avant"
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
        if [[ "$CERT_POUR_RELAIS" == "1" ]]; then
            # Derrière le relais, le certificat ne sert qu'à chiffrer la liaison avec le relais, qui ne le vérifie
            # pas : un certificat interne au nom du serveur convient.
            explication "(Certificat interne, pas au nom de « $nom » : il convient pour la liaison avec le relais.)"
            return 0
        fi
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
    # CERT_POUR_RELAIS=1 : certificat interne pour la liaison chiffrée avec le relais (pas de « plus tard » : sans
    # certificat, le relais ne joindrait plus ce serveur ; un certificat créé ici convient, le relais l'accepte).
    local choix="" refus=plus_tard
    if [[ "$CERT_POUR_RELAIS" == "1" ]]; then
        refus=autosigne
        titre "Certificat interne pour la liaison avec le relais"
        explication "Il chiffre les échanges entre le relais de la DSI et ce serveur (mots de passe, données des" \
            "participants). Les visiteurs ne le voient pas : ils voient celui du relais."
    else
        titre "Certificat HTTPS pour $NOM"
    fi
    if [[ -f "$SSL_DIR/fullchain.pem" && -f "$SSL_DIR/privkey.pem" ]]; then
        if controler_certificat "$SSL_DIR/fullchain.pem" "$SSL_DIR/privkey.pem" "$NOM"; then
            CERT_RESUME="déjà en place : $(resume_certificat "$SSL_DIR/fullchain.pem")"
            explication "Certificat trouvé dans $SSL_DIR : $(resume_certificat "$SSL_DIR/fullchain.pem")."
            if [[ "$CERT_POUR_RELAIS" != "1" ]] && est_autosigne "$SSL_DIR/fullchain.pem"; then
                explication "(Autosigné : les tablettes le refusent. À garder seulement en attendant celui de la DSI.)"
            fi
            if [[ "$SEULEMENT_CERTIFICAT" == "0" ]] && oui_non "Le garder ?" o; then
                CERT_CHOIX=garder; return 0
            fi
        else
            explication "Le certificat présent dans $SSL_DIR ne convient pas (voir ci-dessus) : il sera remplacé."
        fi
    fi
    if [[ "$OUI" == "1" ]]; then
        choix="${R_CERTIFICAT:-}"
        [[ "$CERT_POUR_RELAIS" == "1" && "$choix" != fichiers ]] && choix=autosigne
    elif [[ "$CERT_POUR_RELAIS" == "1" ]]; then
        explication "1) J'ai les fichiers du certificat interne (donnés par la DSI : .pem, .crt, .cer, .key, ou un .pfx)" \
            "2) Certificat créé sur ce serveur (autosigné) : le relais l'accepte, la liaison est chiffrée de même"
        while [[ ! "$choix" =~ ^[12]$ ]]; do
            read -r -p "  Votre choix [1/2] : " choix
        done
        case "$choix" in 1) choix=fichiers ;; 2) choix=autosigne ;; esac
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
                    if [[ "$(grep -c 'BEGIN CERTIFICATE' "$TRAVAIL/lu.pem")" == "1" ]] && [[ "$CERT_POUR_RELAIS" != "1" ]] \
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
                    ok "Certificat utilisable : $(resume_certificat "$TRAVAIL/fullchain.pem")."
                    return 0
                fi
                [[ "$OUI" == "1" ]] && echec "Certificat inutilisable (fichier $FICHIER_REPONSES)."
                oui_non "Essayer d'autres fichiers ?" o || { choix="$refus"; break; }
            done ;;
    esac
    case "$choix" in
        fichiers) ;;
        autosigne)
            CERT_CHOIX=autosigne
            if [[ "$CERT_POUR_RELAIS" == "1" ]]; then
                CERT_RESUME="certificat créé sur ce serveur (autosigné), pour la liaison chiffrée avec le relais"
            else
                CERT_RESUME="certificat de test (autosigné), créé pour $NOM"
            fi ;;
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
                # Derrière le relais, il n'est pas vérifié : longue validité, pour ne pas avoir à le refaire.
                openssl req -x509 -newkey rsa:2048 -nodes -days "$([[ "$CERT_POUR_RELAIS" == "1" ]] && echo 3650 || echo 365)" \
                    -subj "/CN=$NOM" \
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
    # recharger_nginx : vrai si nginx accepte la configuration et tourne. Il faut le certificat, sauf derrière le
    # relais de la DSI avec une liaison en HTTP.
    [[ ( -n "$RELAIS" && "$LIAISON" == http ) || -f "$SSL_DIR/fullchain.pem" ]] || return 1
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
    # Page de connexion en HTTPS, par la machine elle-même (marche même sans DNS). Derrière le relais, le serveur
    # croit l'en-tête X-Forwarded-Proto venant de lui-même, comme venant du relais (sans relais, nginx le remplace).
    local code
    code="$(curl -sk -o /dev/null -w '%{http_code}' --max-time 10 --resolve "$1:443:127.0.0.1" \
        -H "X-Forwarded-Proto: https" "https://$1/connexion/" 2>/dev/null || true)"
    [[ "$code" == "200" ]]
}

controle_http_local() {
    # Derrière le relais de la DSI (liaison en HTTP) : page de connexion en HTTP sur 127.0.0.1, avec le nom du site
    # dans l'en-tête Host et le protocole du visiteur, comme le relais les envoie.
    local code
    code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 -H "Host: $1" -H "X-Forwarded-Proto: https" \
        "http://127.0.0.1/connexion/" 2>/dev/null || true)"
    [[ "$code" == "200" ]]
}

certificat_de_test_face_au_public() {
    # Vrai si, sans relais, le certificat en place est autosigné (certificat de test, ou certificat interne créé pour
    # la liaison avec un relais retiré depuis) : les visiteurs le voient et les tablettes le refusent.
    [[ "$AVEC_NGINX" == "1" && -z "$RELAIS" && -f "$SSL_DIR/fullchain.pem" ]] && est_autosigne "$SSL_DIR/fullchain.pem"
}

controle_relais_local() {
    # controle_relais_local NOM : derrière le relais, la page de connexion répond-elle en local, comme pour le relais ?
    if [[ "$LIAISON" == https ]]; then controle_https "$1"; else controle_http_local "$1"; fi
}

question_relais() {
    # Remplit R_RELAIS : adresses du relais de la DSI placé devant ce serveur, ou vide (pas de relais) ; puis, avec un
    # relais, R_RELAIS_LIAISON (https ou http) et CERT_POUR_RELAIS.
    local question="Adresse IP du relais de la DSI placé devant ce serveur (Entrée = aucun)"
    [[ -n "${R_RELAIS:-}" ]] && question="Adresse IP du relais de la DSI placé devant ce serveur (aucun = pas de relais)"
    titre "Relais de la DSI (Nginx Proxy Manager)"
    explication "Si la DSI publie le site sur Internet par son relais, c'est le relais qui gère le certificat HTTPS" \
        "public ; ce serveur ne reçoit alors les visites que du relais." \
        "Sans relais : Entrée (ou aucun, si une adresse est proposée), ce serveur gère lui-même son certificat." \
        "Plusieurs adresses : séparées par des virgules."
    local refus="Adresse invalide : une adresse IP (ex. 192.0.2.10), ni 127.0.0.1 ni un réseau ;"
    refus+=" plusieurs : séparées par des virgules"
    demander_valide R_RELAIS "$question" relais_valide "$refus"
    R_RELAIS="$(normaliser_relais "${R_RELAIS:-}")"
    CERT_POUR_RELAIS=0
    [[ -n "$R_RELAIS" ]] || return 0
    question_liaison
    [[ "$R_RELAIS_LIAISON" == https ]] && CERT_POUR_RELAIS=1
    return 0
}

question_liaison() {
    # Remplit R_RELAIS_LIAISON : https (recommandé) ou http. Proposé : la réponse déjà donnée, sinon https.
    local choix=""
    liaison_valide "${R_RELAIS_LIAISON:-}" || R_RELAIS_LIAISON=https
    [[ "$OUI" == "1" ]] && return 0
    titre "Liaison entre le relais et ce serveur"
    explication "1) En HTTPS (recommandé) : les mots de passe et les données des participants passent chiffrés entre" \
        "   le relais et ce serveur. Il faut un certificat sur ce serveur : celui que la DSI délivre (autorité" \
        "   interne), ou un certificat créé ici, que le relais accepte." \
        "2) En HTTP : tout passe en clair sur le réseau interne. Seulement si ce serveur et le relais sont sur un" \
        "   réseau dédié, isolé des postes ; la DSI doit l'écrire dans le dossier d'exploitation." \
        "Quel que soit le choix, la DSI règle le relais en conséquence (informations affichées à la fin)."
    while [[ ! "$choix" =~ ^[12]$ ]]; do
        read -r -p "  Votre choix [1/2] (Entrée = $([[ "$R_RELAIS_LIAISON" == https ]] && echo 1 || echo 2)) : " choix
        [[ -z "$choix" ]] && choix="$([[ "$R_RELAIS_LIAISON" == https ]] && echo 1 || echo 2)"
    done
    if [[ "$choix" == 1 ]]; then R_RELAIS_LIAISON=https; else R_RELAIS_LIAISON=http; fi
}

resume_relais() {
    # resume_relais RELAIS LIAISON : ligne « Relais DSI » des récapitulatifs.
    if [[ -z "$1" ]]; then
        echo "aucun (ce serveur gère lui-même HTTPS, ports 80 et 443)"
    elif [[ "$2" == https ]]; then
        echo "$1 (liaison chiffrée en HTTPS, port 443, depuis le relais seulement)"
    else
        echo "$1 (liaison EN CLAIR en HTTP, port 80, depuis le relais seulement : réseau dédié exigé)"
    fi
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
    # question_serveur_annuaire VARIABLE "Question" : nom d'un serveur de l'annuaire, écrit « nom », « nom:port »,
    # « ldaps://nom:port » ou « ldap://nom:port » (vide accepté). Une adresse IP est expliquée, et gardée seulement si
    # on le confirme. ldap:// tapé : SCHEMA_TAPE=ldap (liaison en clair demandée, confirmée ensuite).
    local variable="$1" hote_port hote port
    while true; do
        demander_valide "$variable" "$2" serveur_annuaire_ou_vide \
            "Nom invalide (ex. dc01.ville.local, dc01.ville.local:636 ou ldap://dc01.ville.local:389)"
        [[ -n "${!variable}" ]] || return 0
        [[ "$(schema_annuaire "${!variable}")" == ldap ]] && SCHEMA_TAPE=ldap
        hote_port="$(decouper_serveur_annuaire "${!variable}")"
        hote="${hote_port% *}"
        port="${hote_port#* }"
        printf -v "$variable" '%s' "$hote${port:+:$port}"
        if est_adresse_ipv4 "$hote"; then
            attention "$hote est une adresse IP : le certificat de l'annuaire porte le NOM du serveur, une connexion" \
                "chiffrée serait refusée. Sur un PC de la mairie, « nslookup $hote » donne ce nom (ligne « Nom : »)."
            [[ "$OUI" == "1" ]] && return 0
            oui_non "Garder quand même cette adresse IP ?" n || continue
        fi
        return 0
    done
}

question_ip_annuaire() {
    # question_ip_annuaire VARIABLE NOM : adresse IPv4 du serveur NOM, inscrite dans /etc/hosts (vide = le DNS). Celle
    # déjà inscrite est proposée ; si le DNS ne connaît pas NOM, on explique qu'il en faut une.
    local variable="$1" nom="$2"
    est_adresse_ipv4 "$nom" && { printf -v "$variable" '%s' ""; return 0; }
    [[ -n "${!variable:-}" ]] || printf -v "$variable" '%s' "$(adresse_dans_hosts "$nom")"
    if [[ -z "${!variable}" ]] && ! getent hosts "$nom" >/dev/null 2>&1; then
        explication "« $nom » n'est pas connu du DNS de ce serveur : donnez son adresse IP (fournie par la DSI)."
    fi
    [[ -z "${!variable}" ]] || explication "Adresse proposée : aucun = passer par le DNS."
    demander_valide "$variable" "Adresse IP de $nom, inscrite dans /etc/hosts (Entrée vide = passer par le DNS)" \
        ipv4_ou_vide "Adresse IPv4 invalide (ex. 10.0.0.5), ou aucun"
}

poser_questions_annuaire() {
    # Remplit R_LDAP_* et LDAP_MDP (mot de passe du compte de service, jamais écrit ailleurs que dans seniors.env).
    # Nom du serveur vide : pas de connexion par l'annuaire.
    local saisie defaut_port avant_ldap=""
    [[ "${R_LDAP_SANS_CHIFFREMENT:-}" == oui || "${R_LDAP_STARTTLS:-}" == oui ]] && avant_ldap=oui
    local serveur_avant="${R_LDAP_SERVEUR:-}" secours_avant="${R_LDAP_SECOURS:-}"
    titre "Annuaire de la collectivité (Active Directory) : facultatif"
    explication "Pour que des agents se connectent avec leur identifiant et leur mot de passe Windows. Aucun compte" \
        "n'est créé tout seul : l'administrateur choisit, compte par compte, qui se connecte ainsi." \
        "À demander à la DSI : nom des serveurs, certificat de leur autorité, compte de service, groupe des agents" \
        "(ce sont les mêmes que pour Rendevo, le site du conservatoire : ./deploy/regler-annuaire.sh --depuis-conservatoire)." \
        "Vide ou aucun = pas de connexion par l'annuaire (réglable plus tard : ./deploy/regler-annuaire.sh)."
    explication "Nom complet du serveur, tel qu'il figure dans son certificat (ex. dc01.ville.local), pas son adresse IP." \
        "Liaison chiffrée par StartTLS (port 389), ou sans chiffrement sur décision de la DSI : écrire ldap://nom:389."
    SCHEMA_TAPE=""
    if [[ ( "${R_LDAP_SANS_CHIFFREMENT:-}" == oui || "${R_LDAP_STARTTLS:-}" == oui ) && -n "${R_LDAP_SERVEUR:-}" \
          && "$R_LDAP_SERVEUR" != ldap://* ]]; then
        R_LDAP_SERVEUR="ldap://${R_LDAP_SERVEUR#*://}${R_LDAP_PORT:+:$R_LDAP_PORT}"
    fi
    question_serveur_annuaire R_LDAP_SERVEUR "Serveur de l'annuaire"
    if [[ -z "$R_LDAP_SERVEUR" ]]; then
        LDAP_MDP=""; R_LDAP_SANS_CHIFFREMENT=""; R_LDAP_STARTTLS=""; R_LDAP_EN_CLAIR_JUSQUAU=""
        return 0
    fi
    if [[ "$R_LDAP_SERVEUR" == *:* ]]; then
        R_LDAP_PORT="${R_LDAP_SERVEUR##*:}"
        R_LDAP_SERVEUR="${R_LDAP_SERVEUR%:*}"
    elif [[ "$SCHEMA_TAPE" == ldap && "${R_LDAP_SANS_CHIFFREMENT:-}" != oui && "${R_LDAP_STARTTLS:-}" != oui ]]; then
        R_LDAP_PORT=""
    fi
    if [[ "$SCHEMA_TAPE" == ldap ]]; then
        explication "Adresse ldap:// : la liaison est chiffrée par StartTLS (port 389), avec le certificat de l'annuaire" \
            "vérifié comme en LDAPS ; rien n'est envoyé si l'annuaire refuse de chiffrer. Sans chiffrement, seulement si" \
            "la DSI l'a décidé (par exemple, annuaire sans certificat valable), et pour trois mois au plus."
        if oui_non "Liaison chiffrée par StartTLS (conseillé) ?" "$([[ "${R_LDAP_SANS_CHIFFREMENT:-}" == oui ]] && echo n || echo o)"; then
            R_LDAP_STARTTLS=oui
            R_LDAP_SANS_CHIFFREMENT=""
        else
            R_LDAP_STARTTLS=""
            explication "Liaison SANS chiffrement : le mot de passe du compte de service, et celui de chaque agent" \
                "qui se connecte, circuleront EN CLAIR entre ce serveur et l'annuaire. Sinon : LDAPS (port 636)."
            if oui_non "Connexion SANS chiffrement, décidée par la DSI ?" "$([[ "${R_LDAP_SANS_CHIFFREMENT:-}" == oui ]] && echo o || echo n)"; then
                R_LDAP_SANS_CHIFFREMENT=oui
                attention "Connexion par l'annuaire SANS chiffrement : à remplacer par StartTLS ou LDAPS dès que" \
                    "l'annuaire aura un certificat valable (docs/exploitation/annuaire-ldap.md). Elle sera coupée à la" \
                    "date de fin."
            else
                R_LDAP_SANS_CHIFFREMENT=""
                [[ "${R_LDAP_PORT:-}" == 389 ]] && R_LDAP_PORT=""
            fi
        fi
    else
        R_LDAP_SANS_CHIFFREMENT=""
        R_LDAP_STARTTLS=""
        # Adresse ldap:// abandonnée (StartTLS ou en clair) : son port (389) n'est plus le bon.
        [[ "$avant_ldap" == oui && "${R_LDAP_PORT:-}" == 389 ]] && R_LDAP_PORT=""
    fi
    if [[ "$R_LDAP_SANS_CHIFFREMENT" == oui ]]; then
        explication "Date de fin de la liaison sans chiffrement, décidée avec la DSI : trois mois au plus. Ce jour-là au" \
            "soir, la connexion par l'annuaire sera coupée si rien n'a changé (rappel sur l'accueil de l'administration)."
        date_fin_en_clair_valide "${R_LDAP_EN_CLAIR_JUSQUAU:-}" || R_LDAP_EN_CLAIR_JUSQUAU=""
        demander_valide R_LDAP_EN_CLAIR_JUSQUAU "Date de fin (AAAA-MM-JJ, au plus tard le $(date -d '+92 days' +%F))" \
            date_fin_en_clair_valide "Date attendue : AAAA-MM-JJ, entre aujourd'hui et trois mois plus tard"
    else
        R_LDAP_EN_CLAIR_JUSQUAU=""
    fi
    # Adresse IP proposée seulement pour le serveur auquel elle se rapporte (autre serveur = autre adresse).
    [[ "${R_LDAP_SERVEUR,,}" == "${serveur_avant,,}" ]] || R_LDAP_IP=""
    question_ip_annuaire R_LDAP_IP "$R_LDAP_SERVEUR"
    explication "Second serveur, de secours : il sert quand le premier ne répond pas (vide ou aucun = pas de secours)."
    while true; do
        question_serveur_annuaire R_LDAP_SECOURS "Serveur de secours"
        R_LDAP_SECOURS="${R_LDAP_SECOURS#ldap://}"
        R_LDAP_SECOURS="${R_LDAP_SECOURS#ldaps://}"
        [[ "${R_LDAP_SECOURS%:*}" != "$R_LDAP_SERVEUR" ]] && break
        [[ "$OUI" == "1" ]] && echec "Le serveur de secours est le même que le premier (fichier $FICHIER_REPONSES)."
        attention "C'est le même serveur que le premier : indiquez l'autre, ou aucun."
        R_LDAP_SECOURS=""
    done
    if [[ -n "$R_LDAP_SECOURS" ]]; then
        [[ "${R_LDAP_SECOURS%:*}" == "${secours_avant%:*}" ]] || R_LDAP_SECOURS_IP=""
        question_ip_annuaire R_LDAP_SECOURS_IP "${R_LDAP_SECOURS%:*}"
    else
        R_LDAP_SECOURS_IP=""
    fi
    if [[ "$R_LDAP_SANS_CHIFFREMENT" == oui ]]; then
        defaut_port=389
        R_LDAP_PORT="${R_LDAP_PORT:-$defaut_port}"
        demander_valide R_LDAP_PORT "Port de la connexion sans chiffrement (389 en général)" port_valide \
            "Port invalide (en général 389)"
        R_LDAP_CERTIFICAT=""
        rm -f "$TRAVAIL/annuaire-ca.pem"
    else
        if [[ "$R_LDAP_STARTTLS" == oui ]]; then
            R_LDAP_PORT="${R_LDAP_PORT:-389}"
            demander_valide R_LDAP_PORT "Port de la connexion chiffrée par StartTLS (389 en général)" port_valide \
                "Port invalide (en général 389)"
        else
            R_LDAP_PORT="${R_LDAP_PORT:-636}"
            demander_valide R_LDAP_PORT "Port de la connexion chiffrée (LDAPS, 636 en général)" port_valide \
                "Port invalide (en général 636)"
        fi
        explication "Certificat de l'autorité qui a signé celui des serveurs de l'annuaire (fichier .cer ou .pem de la" \
            "DSI, déposé par exemple dans /root/). Vide ou aucun : autorités publiques reconnues par Debian."
        demander_valide R_LDAP_CERTIFICAT "Fichier du certificat de l'autorité" preparer_ca_annuaire \
            "Indiquez le certificat de l'autorité (.cer ou .pem), ou aucun"
    fi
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
            "Vide ou aucun = tous les comptes actifs de l'endroit choisi. Les comptes désactivés sont toujours exclus."
        demander_valide R_LDAP_GROUPE "Groupe des agents autorisés" nom_complet_ou_vide \
            "Nom complet invalide (ex. CN=GG_Seniors,OU=Groupes,DC=ville,DC=local)"
    fi
    explication "Champ de l'annuaire qui contient l'adresse e-mail des agents (celle de leur compte dans" \
        "l'application) : mail en général, userPrincipalName si l'identifiant Windows est l'adresse e-mail."
    R_LDAP_ATTRIBUT="${R_LDAP_ATTRIBUT:-mail}"
    demander_valide R_LDAP_ATTRIBUT "Champ de l'adresse e-mail (mail ou userPrincipalName)" attribut_annuaire_valide \
        "Réponse attendue : mail ou userPrincipalName"
    if [[ "${R_LDAP_ATTRIBUT,,}" == mail ]]; then R_LDAP_ATTRIBUT=mail; else R_LDAP_ATTRIBUT=userPrincipalName; fi
    explication "Adresse e-mail d'un agent autorisé, cherchée dans l'annuaire lors de l'essai (vide ou aucun = pas de recherche)."
    demander_valide R_LDAP_TEST "Adresse pour l'essai" email_ou_vide "Adresse e-mail invalide"
}

uri_des_reponses() {
    # Valeur de SENIORS_LDAP_URI d'après les réponses.
    local ldap=""
    [[ "${R_LDAP_SANS_CHIFFREMENT:-}" == oui || "${R_LDAP_STARTTLS:-}" == oui ]] && ldap=oui
    uri_annuaire "$R_LDAP_SERVEUR" "$R_LDAP_PORT" "$R_LDAP_SECOURS" "$ldap"
}

recapitulatif_annuaire() {
    # Lignes de l'annuaire dans le récapitulatif (aucun mot de passe affiché).
    local ligne
    if [[ -z "$R_LDAP_SERVEUR" ]]; then
        printf '  Annuaire       : %s\n' "aucun (pas de connexion par l'annuaire)" >&2
        return 0
    fi
    printf '  Annuaire       : %s\n' "$(uri_des_reponses)" >&2
    if [[ "${R_LDAP_SANS_CHIFFREMENT:-}" == oui ]]; then
        printf '  Chiffrement    : %s\n' "AUCUN, décidé par la DSI (mots de passe en clair sur le réseau), jusqu'au $(
            jour_francais "$R_LDAP_EN_CLAIR_JUSQUAU") au soir" >&2
    else
        [[ "${R_LDAP_STARTTLS:-}" == oui ]] && printf '  Chiffrement    : %s\n' "StartTLS, certificat vérifié" >&2
        if [[ -s "$TRAVAIL/annuaire-ca.pem" ]]; then
            ligne="$(resume_autorite "$TRAVAIL/annuaire-ca.pem")"
        else
            ligne="autorités publiques reconnues par Debian"
        fi
        printf '  Autorité       : %s\n' "$ligne" >&2
    fi
    if [[ -n "${R_LDAP_IP:-}${R_LDAP_SECOURS_IP:-}" ]]; then
        ligne="${R_LDAP_IP:+$R_LDAP_SERVEUR = $R_LDAP_IP}"
        [[ -z "${R_LDAP_SECOURS_IP:-}" ]] || ligne+="${ligne:+ ; }${R_LDAP_SECOURS%:*} = $R_LDAP_SECOURS_IP"
        printf '  /etc/hosts     : %s\n' "$ligne" >&2
    fi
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

filtrage_apres_reglage() {
    # Filtrage des adresses jointes par l'application (s'il est actif) remis à jour après un changement de la
    # messagerie ou de l'annuaire : sinon les e-mails ou la connexion par l'annuaire resteraient bloqués.
    rafraichir_filtrage_sorties "deploy/install.sh" \
        || attention "Filtrage des adresses jointes par l'application à revoir : ./deploy/regler-systeme.sh"
}

ecrire_annuaire() {
    # Réglages de l'annuaire dans seniors.env (le mot de passe du compte de service ne va QUE là) ; certificat de
    # l'autorité recopié en PEM dans $SENIORS_ANNUAIRE_CA ; serveurs inscrits dans /etc/hosts si leur adresse est
    # donnée. Nom du serveur vide : connexion par l'annuaire coupée. Les lignes de /etc/hosts écrites pour des serveurs
    # qui ne servent plus sont retirées.
    local nom ca="" uri_avant hote_port
    local -a avant=()
    uri_avant="$(valeur_dans "$SENIORS_ENV_FICHIER" SENIORS_LDAP_URI)"
    read -r -a avant <<< "${uri_avant//,/ }"
    for nom in "${avant[@]}"; do
        hote_port="$(decouper_serveur_annuaire "$nom")" || continue
        nom="${hote_port% *}"
        [[ "$nom" == "${R_LDAP_SERVEUR:-}" && -n "${R_LDAP_IP:-}" ]] && continue
        [[ "$nom" == "${R_LDAP_SECOURS%:*}" && -n "${R_LDAP_SECOURS_IP:-}" ]] && continue
        retirer_de_hosts "$nom"
    done
    if [[ -z "$R_LDAP_SERVEUR" ]]; then
        for nom in URI CA_FILE TLS EN_CLAIR_JUSQUAU BIND_DN BIND_PASSWORD BASE_DN USER_FILTER; do
            regler "$SENIORS_ENV_FICHIER" "SENIORS_LDAP_$nom" ""
        done
        regler "$SENIORS_ENV_FICHIER" SENIORS_LDAP_LOGIN_ATTRIBUTE mail
        filtrage_apres_reglage
        return 0
    fi
    if [[ -n "${R_LDAP_IP:-}" ]]; then
        inscrire_dans_hosts "$R_LDAP_IP" "$R_LDAP_SERVEUR"
    else
        retirer_de_hosts "$R_LDAP_SERVEUR"
    fi
    if [[ -n "$R_LDAP_SECOURS" ]]; then
        if [[ -n "${R_LDAP_SECOURS_IP:-}" ]]; then
            inscrire_dans_hosts "$R_LDAP_SECOURS_IP" "${R_LDAP_SECOURS%:*}"
        else
            retirer_de_hosts "${R_LDAP_SECOURS%:*}"
        fi
    fi
    if [[ "${R_LDAP_SANS_CHIFFREMENT:-}" == oui ]]; then
        regler "$SENIORS_ENV_FICHIER" SENIORS_LDAP_TLS non
        regler "$SENIORS_ENV_FICHIER" SENIORS_LDAP_EN_CLAIR_JUSQUAU "$R_LDAP_EN_CLAIR_JUSQUAU"
        R_LDAP_CERTIFICAT=""
    else
        regler "$SENIORS_ENV_FICHIER" SENIORS_LDAP_TLS "$([[ "${R_LDAP_STARTTLS:-}" == oui ]] && echo starttls)"
        regler "$SENIORS_ENV_FICHIER" SENIORS_LDAP_EN_CLAIR_JUSQUAU ""
        if [[ -s "$TRAVAIL/annuaire-ca.pem" ]]; then
            cmp -s "$TRAVAIL/annuaire-ca.pem" "$SENIORS_ANNUAIRE_CA" \
                || install -m 644 -o root -g root "$TRAVAIL/annuaire-ca.pem" "$SENIORS_ANNUAIRE_CA"
            ca="$SENIORS_ANNUAIRE_CA"
            # shellcheck disable=SC2034  # lue par ecrire_reponses (scripts/lib/reponses.sh)
            R_LDAP_CERTIFICAT="$SENIORS_ANNUAIRE_CA"
        fi
    fi
    regler "$SENIORS_ENV_FICHIER" SENIORS_LDAP_CA_FILE "$ca"
    regler "$SENIORS_ENV_FICHIER" SENIORS_LDAP_BIND_DN "$R_LDAP_COMPTE"
    regler "$SENIORS_ENV_FICHIER" SENIORS_LDAP_BIND_PASSWORD "$LDAP_MDP"
    regler "$SENIORS_ENV_FICHIER" SENIORS_LDAP_BASE_DN "$R_LDAP_BASE"
    regler "$SENIORS_ENV_FICHIER" SENIORS_LDAP_USER_FILTER "${R_LDAP_FILTRE:-$(filtre_annuaire "$R_LDAP_GROUPE")}"
    regler "$SENIORS_ENV_FICHIER" SENIORS_LDAP_LOGIN_ATTRIBUTE "$R_LDAP_ATTRIBUT"
    # L'adresse, qui ouvre la fonction, en dernier.
    regler "$SENIORS_ENV_FICHIER" SENIORS_LDAP_URI "$(uri_des_reponses)"
    filtrage_apres_reglage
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
            attention "À reprendre plus tard, depuis le dossier de l'archive : ./deploy/regler-annuaire.sh"
            return 1
        fi
        poser_questions_annuaire
        ecrire_annuaire
        systemctl restart seniors.service
        controle_sante || true
        if [[ -z "$R_LDAP_SERVEUR" ]]; then
            attention "Connexion par l'annuaire coupée (réglable plus tard : ./deploy/regler-annuaire.sh)."
            return 1
        fi
    done
}

poser_questions_messagerie() {
    titre "Messagerie (relais SMTP de la collectivité, donné par la DSI)"
    explication "Les e-mails partent par ce relais : invitations des agents, confirmations, rappels, annulations."
    demander R_SMTP_SERVEUR "Serveur du relais (vide = régler plus tard)"
    [[ -z "$R_SMTP_SERVEUR" ]] && return 0
    R_SMTP_PORT="${R_SMTP_PORT:-587}"
    demander_valide R_SMTP_PORT "Port (587 = STARTTLS, 465 = SSL, 25 = sans chiffrement)" port_valide \
        "Port invalide (un nombre, en général 587)"
    explication "Identifiant : vide (ou aucun, si une valeur est proposée) si le relais accepte ce serveur sans mot de passe (autorisé par son adresse IP)."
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

reprendre_alertes() {
    # L'adresse réglée dans l'application l'emporte sur la réponse gardée de l'installation (peut-être ancienne) : elle
    # est proposée à l'écran, et laissée telle quelle avec --oui, sauf fichier donné par --reponses.
    local en_place
    if [[ "$OUI" == "1" && "$FICHIER_REPONSES" != "$SENIORS_REPONSES" ]]; then return 0; fi
    en_place="$(alertes_en_place)"
    if [[ -z "$en_place" && -e "$ALERTES_REPERE" ]]; then en_place=aucun; fi
    if [[ -z "$en_place" ]]; then return 0; fi
    if [[ "$OUI" == "1" ]]; then R_ALERTES_EMAIL=""; else R_ALERTES_EMAIL="$en_place"; fi
}

question_alertes() {
    # Une adresse est proposée à l'écran seulement ; avec --oui et sans réponse dans le fichier, rien n'est écrit.
    if [[ "$SEULEMENT_MESSAGERIE" == "1" && ! -f "$SENIORS_COURANTE/core/management/commands/regler_alertes.py" ]]; then
        R_ALERTES_EMAIL=""  # version en service trop ancienne pour ce réglage
        return 0
    fi
    if [[ "$OUI" == "1" ]]; then
        alertes_valides "${R_ALERTES_EMAIL:-}" \
            || echec "Adresse e-mail invalide : ALERTES_EMAIL=$R_ALERTES_EMAIL (fichier $FICHIER_REPONSES)"
        return 0
    fi
    R_ALERTES_EMAIL="${R_ALERTES_EMAIL:-$(alertes_proposees "$SOURCE")}"
    R_ALERTES_EMAIL="$(demander_alertes "$R_ALERTES_EMAIL")"
}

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
    filtrage_apres_reglage
}

installer_site_nginx() {
    # installer_site_nginx : site nginx de NOM (avec ou sans le relais RELAIS, liaison LIAISON), d'après le modèle de
    # cette version. Site en place différent : remplacé (copie gardée) si le relais ou la liaison changent, ou si le
    # site en place servait encore toute machine du réseau ; sinon gardé avec le modèle à côté (.nouveau), sauf
    # FORCER_SITE=1 (ouverture : le nom change, le site doit suivre ; copie gardée).
    local en_place=/etc/nginx/sites-available/seniors
    # Dossier des journaux du site et leur rotation (avant « nginx -t »), durée du journal du système.
    if DUREE_JOURNAUX="$(installer_regles_journaux "")"; then
        info "Journaux techniques : durée $DUREE_JOURNAUX"
    else
        attention "Journaux techniques : dossier ou règles non installés ($SENIORS_JOURNAUX_SITE, $SENIORS_LOGROTATE)."
    fi
    if [[ -n "$RELAIS" ]]; then
        # Derrière le relais de la DSI : ne sert que le relais ; adresse réelle des visiteurs crue seulement venant
        # de lui.
        site_nginx "$SOURCE/deploy/nginx/seniors-frontal.conf" "$NOM" "$RELAIS" "$LIAISON" > "$TRAVAIL/seniors.conf"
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
        if [[ "${FORCER_SITE:-0}" == "1" || "$(relais_du_site "$en_place")" != "$RELAIS" ]] \
            || { [[ -n "$RELAIS" ]] && [[ "$(liaison_du_site "$en_place")" != "$LIAISON" ]]; } \
            || ! site_a_jour "$en_place"; then
            # Relais ajouté, changé ou retiré, liaison changée, nom changé, ou site d'une version plus ancienne (liens
            # personnels écrits dans le journal quand ils sont refusés, ou, derrière le relais, toute machine du
            # réseau servie) : le site en place ne convient plus, il est remplacé (copie gardée).
            ANCIEN_SITE="/etc/nginx/sites-available/seniors.ancien-$(date +%Y%m%d-%H%M%S)"
            mv -f /etc/nginx/sites-available/seniors "$ANCIEN_SITE"
            install -m 644 "$TRAVAIL/seniors.conf" /etc/nginx/sites-available/seniors
            if [[ "${FORCER_SITE:-0}" == "1" ]]; then
                attention "Site nginx récrit pour $NOM ; l'ancien est gardé : $ANCIEN_SITE"
            elif [[ -n "$RELAIS" ]]; then
                attention "Site nginx remplacé pour le relais de la DSI ($(resume_relais "$RELAIS" "$LIAISON")) ;" \
                    "l'ancien est gardé : $ANCIEN_SITE"
            else
                attention "Site nginx remplacé : plus de relais, ce serveur gère HTTPS ;" \
                    "l'ancien est gardé : $ANCIEN_SITE"
            fi
        else
            # Site gardé : seules les protections de cette version y sont ajoutées (contrôle « nginx -t », site
            # d'avant remis en cas de refus).
            mettre_a_jour_site_nginx || true
            if cmp -s "$TRAVAIL/seniors.conf" /etc/nginx/sites-available/seniors; then
                rm -f /etc/nginx/sites-available/seniors.nouveau
            else
                install -m 644 "$TRAVAIL/seniors.conf" /etc/nginx/sites-available/seniors.nouveau
                attention "Configuration nginx existante gardée ; modèle de cette version : /etc/nginx/sites-available/seniors.nouveau"
            fi
        fi
    else
        install -m 644 "$TRAVAIL/seniors.conf" /etc/nginx/sites-available/seniors
    fi
    ln -sfn /etc/nginx/sites-available/seniors /etc/nginx/sites-enabled/seniors
    # Visites sans le nom du site (balayage des adresses IP) refusées, à la place du site par défaut de Debian.
    installer_noms_inconnus "$SOURCE/deploy/nginx/seniors-noms-inconnus.conf" "$RELAIS" || true
}

# --- Changer seulement le certificat ------------------------------------------------------------------------
if [[ "$SEULEMENT_CERTIFICAT" == "1" ]]; then
    [[ -f "$SENIORS_ENV_FICHIER" ]] || echec "Activités Seniors n'est pas installé : lancez ./deploy/assistant.sh."
    RELAIS="$(relais_du_site "$SENIORS_SITE_NGINX")"
    LIAISON="$(liaison_du_site "$SENIORS_SITE_NGINX")"
    if [[ -n "$RELAIS" && "$LIAISON" == http ]]; then
        info "Ce serveur est derrière le relais de la DSI ($RELAIS), joint en HTTP : le certificat HTTPS est géré" \
            "par le relais (Nginx Proxy Manager) et se change là-bas. Rien à faire sur ce serveur."
        exit 0
    fi
    if [[ -n "$RELAIS" ]]; then
        # Liaison chiffrée avec le relais : seul le certificat interne de ce serveur se change ici (celui que voient
        # les visiteurs est sur le relais).
        CERT_POUR_RELAIS=1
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
    [[ -f "$SENIORS_ENV_FICHIER" ]] || echec "Activités Seniors n'est pas installé : lancez ./deploy/assistant.sh."
    if [[ ! -f "$SENIORS_COURANTE/accounts/management/commands/tester_annuaire.py" ]]; then
        echec "La version installée ne sait pas encore essayer la connexion à l'annuaire : mettez-la d'abord à jour" \
            "(./deploy/upgrade.sh), puis relancez ./deploy/regler-annuaire.sh."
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
    if [[ -n "$DEPUIS_CONSERVATOIRE" ]]; then
        # Les mêmes informations que Rendevo (le site du conservatoire), mot de passe compris s'il y est.
        reponses_depuis_conservatoire "$DEPUIS_CONSERVATOIRE" \
            || echec "Réglages du conservatoire introuvables dans $DEPUIS_CONSERVATOIRE (voir ci-dessus)." \
                "Sur le serveur du conservatoire : bash scripts/exporter-annuaire-conservatoire.sh, puis copier le" \
                "fichier écrit ici et relancer avec --depuis-conservatoire /root/annuaire-conservatoire.conf"
        [[ -z "${SENIORS_LDAP_BIND_PASSWORD:-}" ]] || LDAP_MDP="$SENIORS_LDAP_BIND_PASSWORD"
        explication "Réglages de Rendevo (le site du conservatoire) repris de $DEPUIS_CONSERVATOIRE et proposés" \
            "(Entrée = garder ; mot de passe du compte de service $([[ -n "$LDAP_MDP" ]] && echo repris || echo 'à taper'))." \
            "Le groupe des agents autorisés n'est PAS repris : celui du site senior est demandé."
        if [[ "$OUI" == "1" && -z "${R_LDAP_GROUPE:-}" && -z "${R_LDAP_FILTRE:-}" ]]; then
            echec "--depuis-conservatoire --oui : indiquez le groupe des agents du site senior (LDAP_GROUPE=" \
                "dans $FICHIER_REPONSES) ; celui du conservatoire n'est pas repris."
        fi
    elif [[ -n "$ANNUAIRE_AVANT" ]]; then
        explication "Réglages actuels proposés (Entrée = garder). Pour couper la connexion par l'annuaire : écrire" \
            "aucun à la place du nom du serveur."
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
    if [[ "${R_LDAP_SANS_CHIFFREMENT:-}${R_LDAP_STARTTLS:-}" == *oui* ]] \
            && ! grep -q SENIORS_LDAP_EN_CLAIR_JUSQUAU "$SENIORS_COURANTE/seniors/settings.py"; then
        echec "La version installée ne sait pas se connecter à l'annuaire en StartTLS ni avec une date de fin pour la" \
            "liaison sans chiffrement : mettez-la d'abord à jour (./deploy/upgrade.sh), puis relancez" \
            "./deploy/regler-annuaire.sh."
    fi
    # Réglages d'avant gardés de côté : remis si l'essai échoue et qu'on le demande.
    cp -p "$SENIORS_ENV_FICHIER" "$TRAVAIL/seniors.env.avant"
    [[ -f "$SENIORS_ANNUAIRE_CA" ]] && cp -p "$SENIORS_ANNUAIRE_CA" "$TRAVAIL/annuaire-ca.avant"
    [[ -f "$SENIORS_HOSTS" ]] && cp -p "$SENIORS_HOSTS" "$TRAVAIL/hosts.avant"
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
            if [[ -f "$TRAVAIL/hosts.avant" ]]; then cat "$TRAVAIL/hosts.avant" > "$SENIORS_HOSTS"; fi
            filtrage_apres_reglage
            systemctl restart seniors.service
            controle_sante || true
            ok "Réglages d'avant remis : rien n'a changé."
            exit 1
        fi
    fi
    # Réponses gardées pour une prochaine fois (jamais le mot de passe).
    if [[ ! -r "$FICHIER_REPONSES" ]]; then
        reponses_depuis_config "$SENIORS_ENV_FICHIER" "$SOURCE/deploy/env/seniors.env.example"
        if [[ -e "$SENIORS_SITE_NGINX" ]]; then
            R_RELAIS="$(relais_du_site "$SENIORS_SITE_NGINX")"
            [[ -z "$R_RELAIS" ]] || R_RELAIS_LIAISON="$(liaison_du_site "$SENIORS_SITE_NGINX")"
        fi
    fi
    ecrire_reponses "$SENIORS_REPONSES"
    exit "$RESULTAT"
fi

# --- Régler seulement la messagerie (installation existante) ------------------------------------------------------
if [[ "$SEULEMENT_MESSAGERIE" == "1" ]]; then
    [[ -f "$SENIORS_ENV_FICHIER" ]] || echec "Activités Seniors n'est pas installé : lancez ./deploy/assistant.sh."
    lire_reponses "$FICHIER_REPONSES"
    reponses_depuis_config "$SENIORS_ENV_FICHIER" "$SOURCE/deploy/env/seniors.env.example"
    reprendre_alertes
    SMTP_MDP="${SENIORS_SMTP_PASSWORD:-$(valeur_dans "$SENIORS_ENV_FICHIER" SENIORS_SMTP_PASSWORD)}"
    printf "\n\033[1;34m  Activités Seniors : envoi des e-mails\033[0m\n" >&2
    explication "Réglages actuels proposés (Entrée = garder ; le mot de passe en place est gardé si l'on tape Entrée)."
    while true; do
        poser_questions_messagerie
        [[ -n "$R_SMTP_SERVEUR" ]] || { info "Aucun relais indiqué : rien n'a été modifié."; exit 0; }
        question_alertes
        demander_valide R_ADMIN_EMAIL "Adresse qui recevra l'e-mail de test" email_valide "Adresse e-mail invalide"
        [[ "$OUI" == "1" ]] && break
        reponse=""
        read -r -p "  Enregistrer et envoyer l'e-mail de test ? o = oui, c = corriger, a = abandonner [o/c/a] " reponse
        case "$reponse" in
            [oOyY]*) break ;;
            [aA]*) info "Abandon : rien n'a été modifié."; exit 0 ;;
            *) explication "Reprise des questions (Entrée garde la réponse déjà donnée)." ;;
        esac
    done
    cp -p "$SENIORS_ENV_FICHIER" "$TRAVAIL/seniors.env.avant"
    ecrire_messagerie
    systemctl restart seniors.service
    controle_sante || attention "L'application ne répond pas : « journalctl -u seniors -n 50 »."
    RESULTAT=0
    if bash "$SOURCE/scripts/tester-email.sh" "$R_ADMIN_EMAIL" > "$TRAVAIL/email.txt" 2>&1 \
        && ! grep -q '^\[ÉCHEC\]' "$TRAVAIL/email.txt"; then
        ok "E-mail de test accepté par le relais : regardez la boîte de $R_ADMIN_EMAIL (et les indésirables)."
    else
        RESULTAT=1
        attention "L'e-mail de test n'est pas parti :"
        grep -E '^\[ÉCHEC\]|^ +→' "$TRAVAIL/email.txt" | sed 's/^/      /' >&2 || true
        if [[ "$OUI" != "1" ]] && oui_non "Remettre les réglages de la messagerie d'avant ?" o; then
            cat "$TRAVAIL/seniors.env.avant" > "$SENIORS_ENV_FICHIER"
            filtrage_apres_reglage
            systemctl restart seniors.service
            controle_sante || true
            ok "Réglages d'avant remis : rien n'a changé."
            exit 1
        fi
    fi
    regler_alertes "${R_ALERTES_EMAIL:-}"
    ecrire_reponses "$SENIORS_REPONSES"
    exit "$RESULTAT"
fi

# --- Ouvrir le site sur l'extérieur (installation existante) -------------------------------------------------------
# Nom public du site, relais de la DSI, certificat : SENIORS_SITE_URL (adresse des liens des e-mails) et
# SENIORS_ALLOWED_HOSTS suivent le nom, le site nginx est récrit (copie gardée), puis tout est contrôlé.
if [[ "$SEULEMENT_OUVERTURE" == "1" ]]; then
    [[ -f "$SENIORS_ENV_FICHIER" ]] || echec "Activités Seniors n'est pas installé : lancez ./deploy/assistant.sh."
    [[ "$AVEC_NGINX" == "1" ]] || echec "--ouverture et --sans-nginx ne vont pas ensemble."
    command -v openssl >/dev/null || echec "openssl est nécessaire (apt-get install openssl)."
    lire_reponses "$FICHIER_REPONSES"
    NOM_AVANT="$(nom_du_site)"
    RELAIS_AVANT="$(relais_du_site "$SENIORS_SITE_NGINX")"
    LIAISON_AVANT="$(liaison_du_site "$SENIORS_SITE_NGINX")"
    R_NOM_DU_SITE="${OPTION_NOM:-$NOM_AVANT}"
    R_RELAIS="${OPTION_RELAIS:-$RELAIS_AVANT}"
    # Liaison proposée : --liaison, sinon celle du site en place (derrière le relais), sinon celle du fichier
    # (https si rien).
    if [[ -n "$OPTION_LIAISON" ]]; then R_RELAIS_LIAISON="$OPTION_LIAISON"
    elif [[ -n "$RELAIS_AVANT" ]]; then R_RELAIS_LIAISON="$LIAISON_AVANT"; fi
    printf "\n\033[1;34m  Activités Seniors : ouverture sur l'extérieur\033[0m\n" >&2
    explication "Aujourd'hui : https://$NOM_AVANT, $([[ -n "$RELAIS_AVANT" ]] && echo "derrière le relais de la DSI ($(resume_relais "$RELAIS_AVANT" "$LIAISON_AVANT"))" || echo "sans relais (ce serveur gère HTTPS)")." \
        "Les valeurs actuelles sont proposées : Entrée les garde."
    while true; do
        titre "Nom public du site"
        explication "Le nom que tapent les agents et les tablettes depuis l'extérieur, sans https:// (ex. seniors.ville.fr)." \
            "La DSI le fait pointer vers ce serveur, ou vers son relais (DNS public)."
        demander_valide R_NOM_DU_SITE "Nom du site" nom_valide "Nom invalide (lettres minuscules, chiffres, points, tirets)"
        R_NOM_DU_SITE="${R_NOM_DU_SITE,,}"
        NOM="$R_NOM_DU_SITE"
        question_relais
        CERT_CHOIX=relais
        CERT_RESUME="géré par le relais de la DSI (rien à installer sur ce serveur)"
        if [[ -z "$R_RELAIS" || "$R_RELAIS_LIAISON" == https ]]; then question_certificat; fi
        titre "Récapitulatif"
        printf '  Site           : %s\n' "https://$NOM$([[ "$NOM" != "$NOM_AVANT" ]] && echo " (avant : $NOM_AVANT)")" >&2
        printf '  Relais DSI     : %s\n' "$(resume_relais "$R_RELAIS" "$R_RELAIS_LIAISON")" >&2
        printf '  Certificat     : %s\n' "$CERT_RESUME" >&2
        if [[ "$NOM" != "$NOM_AVANT" ]]; then
            explication "Les liens déjà envoyés par e-mail avec l'ancien nom ne marcheront plus (annulation, pointage," \
                "choix du mot de passe) : à renvoyer si besoin."
        fi
        if [[ -n "$R_RELAIS" && ( "$R_RELAIS" != "$RELAIS_AVANT" || "$R_RELAIS_LIAISON" != "$LIAISON_AVANT" ) ]]; then
            explication "Le relais devra être réglé en même temps (protocole et port affichés à la fin) : d'ici là, il ne" \
                "joindra plus ce serveur."
        fi
        echo >&2
        [[ "$OUI" == "1" ]] && break
        reponse=""
        read -r -p "  Appliquer ? o = oui, c = corriger une réponse, a = abandonner [o/c/a] " reponse
        case "$reponse" in
            [oOyY]*) break ;;
            [aA]*) info "Abandon : rien n'a été modifié."; exit 0 ;;
            *) explication "Reprise des questions (Entrée garde la réponse déjà donnée)." ;;
        esac
    done
    RELAIS="$R_RELAIS"
    LIAISON="$R_RELAIS_LIAISON"
    if [[ "$NOM" == "$NOM_AVANT" && "$RELAIS" == "$RELAIS_AVANT" && "$CERT_CHOIX" =~ ^(garder|relais|plus_tard)$ ]] \
        && { [[ -z "$RELAIS" ]] || [[ "$LIAISON" == "$LIAISON_AVANT" ]]; } && site_a_jour "$SENIORS_SITE_NGINX"; then
        info "Rien à changer : le site est déjà ouvert ainsi."
        afficher_infos_relais "$NOM" "$RELAIS" "$LIAISON" | sed 's/^/  /' >&2
        proposer_parefeu
        exit 0
    fi
    # État d'avant gardé (réglages, site nginx, certificat) pour pouvoir le remettre si le contrôle échoue.
    cp -p "$SENIORS_ENV_FICHIER" "$TRAVAIL/seniors.env.avant"
    install -d -m 700 "$TRAVAIL/ouverture.avant"
    [[ ! -f /etc/nginx/sites-available/seniors ]] || cp -p /etc/nginx/sites-available/seniors "$TRAVAIL/ouverture.avant/site"
    for f in fullchain.pem privkey.pem; do
        [[ ! -f "$SSL_DIR/$f" ]] || cp -p "$SSL_DIR/$f" "$TRAVAIL/ouverture.avant/$f"
    done
    regler "$SENIORS_ENV_FICHIER" SENIORS_SITE_URL "https://$NOM"
    regler "$SENIORS_ENV_FICHIER" SENIORS_ALLOWED_HOSTS "$NOM"
    ok "Adresse du site : https://$NOM (liens des e-mails et nom accepté)."
    if [[ "$CERT_CHOIX" != relais ]]; then installer_certificat; fi
    FORCER_SITE=0
    [[ "$NOM" != "$NOM_AVANT" ]] && FORCER_SITE=1
    installer_site_nginx
    systemctl restart seniors.service
    controle_sante || attention "L'application ne répond pas : « journalctl -u seniors -n 50 »."
    RESULTAT=0
    if [[ -n "$RELAIS" ]]; then
        if recharger_nginx && controle_relais_local "$NOM"; then
            ok "La page de connexion répond en local (comme pour le relais : $(resume_relais "$RELAIS" "$LIAISON"))."
        else
            RESULTAT=1
            attention "La page de connexion ne répond pas en local : « nginx -t » et « journalctl -u nginx -n 30 »."
        fi
    elif recharger_nginx && controle_https "$NOM"; then
        ok "https://$NOM/ répond (sur ce serveur)."
    elif [[ "$CERT_CHOIX" == "plus_tard" ]]; then
        RESULTAT=1
        attention "HTTPS en attente du certificat : ./deploy/install.sh --changer-certificat"
    else
        RESULTAT=1
        attention "https://$NOM/ ne répond pas : « nginx -t » et « journalctl -u nginx -n 30 »."
    fi
    if [[ "$RESULTAT" == "1" && "$OUI" != "1" ]] \
        && oui_non "Remettre l'ouverture d'avant (https://$NOM_AVANT, réglages, site nginx et certificat) ?" o; then
        cat "$TRAVAIL/seniors.env.avant" > "$SENIORS_ENV_FICHIER"
        if [[ -f "$TRAVAIL/ouverture.avant/site" ]]; then
            install -m 644 "$TRAVAIL/ouverture.avant/site" /etc/nginx/sites-available/seniors
        fi
        for f in fullchain.pem privkey.pem; do
            [[ ! -f "$TRAVAIL/ouverture.avant/$f" ]] || install -m 600 "$TRAVAIL/ouverture.avant/$f" "$SSL_DIR/$f"
        done
        systemctl restart seniors.service
        controle_sante || true
        RELAIS="$RELAIS_AVANT"
        LIAISON="$LIAISON_AVANT"
        recharger_nginx || attention "nginx refuse encore sa configuration : « nginx -t »."
        mettre_a_jour_parefeu
        ok "Ouverture d'avant remise (https://$NOM_AVANT) : rien n'a changé."
        exit 1
    fi
    mettre_a_jour_parefeu
    R_NOM_DU_SITE="$NOM"
    case "$CERT_CHOIX" in garder|relais) R_CERTIFICAT="" ;; *) R_CERTIFICAT="$CERT_CHOIX" ;; esac
    if [[ ! -r "$FICHIER_REPONSES" ]]; then
        reponses_depuis_config "$SENIORS_ENV_FICHIER" "$SOURCE/deploy/env/seniors.env.example"
    fi
    ecrire_reponses "$SENIORS_REPONSES"
    echo >&2
    echo "  Reste à faire par la DSI pour l'ouverture sur l'extérieur :" >&2
    echo "    - DNS public : « $NOM » doit pointer vers $([[ -n "$RELAIS" ]] && echo "le relais de la DSI" || echo "l'adresse publique de ce serveur")." >&2
    if [[ -n "$RELAIS" ]]; then
        echo "    - Relais : publier le site avec les informations ci-dessous, et son certificat pour $NOM ; journal" >&2
        echo "      d'accès sans les liens personnels (onglet « Advanced », lignes ci-dessous)." >&2
        if [[ "$LIAISON" == http ]]; then
            echo "    - Liaison en clair : ce serveur et le relais sur un réseau dédié, isolé des postes, écrit dans le" >&2
            echo "      dossier d'exploitation (ou passer en HTTPS : relancer ./deploy/regler-ouverture.sh)." >&2
        fi
    fi
    if certificat_de_test_face_au_public; then
        echo "    - Certificat de test (autosigné) : les tablettes le refusent ; le remplacer par celui de la DSI :" >&2
        echo "      ./deploy/regler-ouverture.sh" >&2
    fi
    echo "    - Contrôle depuis l'extérieur (tablette en 4G, Wi-Fi coupé) : https://$NOM/ affiche le cadenas." >&2
    echo >&2
    afficher_infos_relais "$NOM" "$RELAIS" "$LIAISON" | sed 's/^/  /' >&2
    echo >&2
    proposer_parefeu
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
reprendre_alertes
[[ -r "$FICHIER_REPONSES" ]] && explication "Réponses précédentes proposées ($FICHIER_REPONSES)."
EXISTANTE=0
[[ -f "$SENIORS_ENV_FICHIER" ]] && EXISTANTE=1
SMTP_MDP="${SENIORS_SMTP_PASSWORD:-}"
LDAP_MDP="${SENIORS_LDAP_BIND_PASSWORD:-}"
[[ -n "$OPTION_NOM" ]] && R_NOM_DU_SITE="$OPTION_NOM"
# Fichier de réponses écrit par une version plus ancienne : un relais sans liaison indiquée était joint en HTTP, et le
# relais est réglé ainsi. On le garde (passer en HTTPS sans régler le relais couperait le site) ; la question propose
# toujours la liaison chiffrée.
if [[ -n "${R_RELAIS:-}" && -z "${R_RELAIS_LIAISON:-}" ]]; then
    R_RELAIS_LIAISON=http
    LIAISON_D_AVANT=1
fi
# Relais proposé : celui du site nginx en place (installation existante), sinon celui du fichier ; --frontal l'emporte.
if [[ "$EXISTANTE" == "1" && -e "$SENIORS_SITE_NGINX" ]]; then
    R_RELAIS="$(relais_du_site "$SENIORS_SITE_NGINX")"
    [[ -z "$R_RELAIS" ]] || R_RELAIS_LIAISON="$(liaison_du_site "$SENIORS_SITE_NGINX")"
fi
[[ -n "$OPTION_RELAIS" ]] && R_RELAIS="$OPTION_RELAIS"
[[ -n "$OPTION_LIAISON" ]] && R_RELAIS_LIAISON="$OPTION_LIAISON"
if [[ "${LIAISON_D_AVANT:-0}" == "1" && "$R_RELAIS_LIAISON" == http ]]; then
    attention "Réponses d'une version précédente : liaison avec le relais en HTTP (en clair) gardée, comme le relais" \
        "est réglé. Recommandé : la liaison chiffrée (réponse 1, ou --liaison https), en réglant le relais en même temps."
fi
if [[ "$OUI" == "1" && "$EXISTANTE" == "0" && -z "${R_NOM_DU_SITE:-}" ]]; then
    echec "Indiquez le nom du site : --server-name seniors.ville.fr (ou NOM_DU_SITE dans $FICHIER_REPONSES)."
fi


poser_questions() {
    local messagerie_a_regler=1
    if [[ "$EXISTANTE" == "1" ]]; then
        NOM="$(nom_du_site)"
        titre "Installation existante trouvée : $NOM"
        explication "Sa configuration ($SENIORS_ENV_FICHIER, clés comprises) est gardée telle quelle." \
            "Pour une mise à jour : ./deploy/upgrade.sh ; pour tout effacer : ./deploy/desinstaller.sh" \
            "Pour régler une partie à part : ./deploy/regler-annuaire.sh (annuaire), ./deploy/regler-ouverture.sh (nom public," \
            "relais de la DSI, certificat), ./deploy/regler-messagerie.sh (e-mails), ./deploy/regler-systeme.sh (système)"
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
        question_alertes  # même sans relais : l'adresse sert dès que les e-mails partent
        MESSAGERIE_A_ECRIRE=1
    else
        MESSAGERIE_A_ECRIRE=0
    fi

    CERT_CHOIX=garder
    CERT_RESUME=""
    if [[ "$AVEC_NGINX" == "1" ]]; then
        question_relais
        if [[ -n "$R_RELAIS" && "$R_RELAIS_LIAISON" == http ]]; then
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
            "sur son téléphone. Les autres comptes se créent ensuite dans l'application. Vide ou aucun = plus tard."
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
        printf '  Alertes        : %s\n' "${R_ALERTES_EMAIL:-(aucune adresse)}" >&2
    else
        printf '  Messagerie     : %s\n' "réglages actuels gardés" >&2
    fi
    if [[ "$AVEC_NGINX" == "1" ]]; then
        printf '  Relais DSI     : %s\n' "$(resume_relais "$R_RELAIS" "${R_RELAIS_LIAISON:-https}")" >&2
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
        printf '  Annuaire       : %s\n' "réglages actuels gardés (pour les changer : ./deploy/regler-annuaire.sh)" >&2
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
if [[ "$AVEC_NGINX" == "1" ]]; then RELAIS="$R_RELAIS"; LIAISON="${R_RELAIS_LIAISON:-https}"; fi

# =============================================================================
# B. Installation (plus aucune question, sauf si l'e-mail de test est refusé)
# =============================================================================
ETAPES=9
etape() { printf '\n\033[1;34m==> Étape %s/%s : %s\033[0m\n' "$1" "$ETAPES" "$2" >&2; }


etape 1 "Paquets Debian"
if [[ "${SENIORS_SANS_APT:-0}" != "1" ]]; then
    apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3 python3-venv postgresql libpq5 nginx curl openssl \
        >/dev/null
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 13) else 1)' \
    || echec "Python 3.13 ou plus récent est nécessaire (Debian 13)."
ok "Paquets présents."
# Correctifs de sécurité de Debian installés tout seuls chaque jour (comme ./deploy/regler-systeme.sh) : un serveur
# ouvert sur Internet ne doit pas attendre qu'on pense à les appliquer.
CORRECTIFS_OK=0
if [[ "$CORRECTIFS_AUTO" == "1" && "${SENIORS_SANS_APT:-0}" != "1" ]]; then
    if NEEDRESTART_SUSPEND=1 DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
            unattended-upgrades needrestart >/dev/null \
        && ecrire_correctifs_automatiques "deploy/install.sh" && activer_taches_apt; then
        if apt-config dump 2>/dev/null | maj_auto_dans_config; then
            CORRECTIFS_OK=1
            ok "Correctifs de sécurité de Debian automatiques (chaque matin)."
        else
            attention "Un autre réglage de ce serveur coupe les correctifs automatiques : voir avec la DSI."
        fi
    else
        attention "Correctifs automatiques non activés (voir ci-dessus) :" \
            "./deploy/regler-systeme.sh après l'installation."
    fi
elif [[ "$CORRECTIFS_AUTO" == "0" ]]; then
    info "Correctifs automatiques non touchés (--sans-correctifs-automatiques) : la DSI applique ses propres règles."
fi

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
# Connexion fermée à tout autre rôle que le propriétaire (les administrateurs de PostgreSQL gardent l'accès), aussi
# pour une base créée par une version plus ancienne.
fermer_base_aux_autres_roles "$SENIORS_BASE" || echec "Impossible de fermer la base « $SENIORS_BASE » aux autres rôles."
ok "Base « $SENIORS_BASE » prête (connexion locale sans mot de passe, fermée aux autres rôles)."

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
elif [[ -n "$RELAIS" && "$LIAISON" == http ]]; then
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
install -m 755 "$SOURCE/scripts/copie-hors-serveur.sh" /usr/local/bin/seniors-copie-hors-serveur
install -m 755 "$SOURCE/scripts/controle-supervision.sh" /usr/local/bin/seniors-controle-supervision
retirer_reglages_abandonnes "$SENIORS_ENV_FICHIER"
systemctl daemon-reload
systemctl enable "${SENIORS_UNITES[@]}" >/dev/null 2>&1
systemctl restart seniors.service
systemctl start "${SENIORS_UNITES[@]}"
controle_sante || echec "L'application ne répond pas : voir « journalctl -u seniors -n 50 »."
ok "Application démarrée."
HTTPS_OK=0
if [[ "$AVEC_NGINX" == "1" ]]; then
    installer_site_nginx
    if [[ -n "$RELAIS" ]]; then
        if recharger_nginx && controle_relais_local "$NOM"; then
            HTTPS_OK=1
            ok "La page de connexion répond en local (comme pour le relais : $(resume_relais "$RELAIS" "$LIAISON"))."
        else
            attention "La page de connexion ne répond pas en local (nom $NOM) :" \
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
    # Pare-feu local déjà posé (réinstallation) : il suit l'ouverture, avec le même accès SSH.
    mettre_a_jour_parefeu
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
    explication "Pas de connexion par l'annuaire (réglable plus tard : ./deploy/regler-annuaire.sh)."
fi

etape 9 "Sauvegarde, administrateur, vérification"
if [[ "$MESSAGERIE_A_ECRIRE" == "1" ]]; then regler_alertes "${R_ALERTES_EMAIL:-}"; fi
"$SOURCE/scripts/backup.sh" >/dev/null && ok "Sauvegarde faite dans $SENIORS_SAUVEGARDES."
# État lu par la supervision, tout de suite après la première sauvegarde (ensuite : chaque nuit).
"$SENIORS_COURANTE/scripts/etat-supervision.sh" >/dev/null 2>&1 || true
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
echo "    1. Copier les clés et une sauvegarde hors du serveur, chiffrées (sans les clés, chaque agent devrait" >&2
echo "       réactiver sa double authentification) : seniors-copie-hors-serveur --pour <votre identifiant>, ou" >&2
echo "       seniors-copie-hors-serveur --dsi si l'outil de sauvegarde de la DSI récupère chaque nuit" >&2
echo "       $SENIORS_SAUVEGARDES et $SENIORS_CONFIG_DIR. Au-delà de 8 jours sans copie, une alerte part." >&2
if [[ "$CORRECTIFS_OK" == "1" ]]; then
    echo "    2. Appliquer dès maintenant les correctifs de sécurité de Debian déjà parus (ensuite, ils" >&2
    echo "       s'installent tout seuls chaque matin) : seniors-mise-a-jour-systeme" >&2
elif [[ "$CORRECTIFS_AUTO" == "0" ]]; then
    echo "    2. Appliquer les correctifs de sécurité de Debian selon les règles de la DSI :" \
        "seniors-mise-a-jour-systeme --sans-automatique" >&2
else
    echo "    2. Appliquer les correctifs de sécurité de Debian et les rendre automatiques :" \
        "seniors-mise-a-jour-systeme" >&2
fi
if [[ "$ADMIN_A_CREER" == "1" ]]; then
    echo "    3. $R_ADMIN_NOM reçoit un e-mail pour choisir son mot de passe (lien aussi affiché ci-dessus)," >&2
    echo "       puis active la double authentification sur son téléphone à la première connexion." >&2
fi
[[ "$EMAIL_OK" == "1" ]] || echo "    - Messagerie à vérifier : bash $SOURCE/scripts/tester-email.sh adresse@…" >&2
[[ "$ANNUAIRE_OK" == "1" ]] || echo "    - Annuaire à corriger : ./deploy/regler-annuaire.sh" >&2
if certificat_de_test_face_au_public; then
    echo "    - Certificat de test : le remplacer par celui de la DSI dès que possible : ./deploy/regler-ouverture.sh" >&2
fi
if [[ -n "$RELAIS" ]]; then
    if [[ "$HTTPS_OK" == "0" ]]; then
        echo "    - La page de connexion ne répond pas encore en local (voir ci-dessus)." >&2
    fi
    echo "    - Faire régler le relais de la DSI avec les informations ci-dessous (détail des réglages :" >&2
    echo "      docs/exploitation/installation.md, « Installation derrière le relais de la DSI »)." >&2
    if [[ "$LIAISON" == http ]]; then
        echo "    - Liaison en clair avec le relais : ce serveur et le relais sur un réseau dédié, isolé des postes," >&2
        echo "      écrit dans le dossier d'exploitation (ou passer en HTTPS : ./deploy/regler-ouverture.sh)." >&2
    fi
elif [[ "$AVEC_NGINX" == "1" && "$HTTPS_OK" == "0" ]]; then
    echo "    - HTTPS ne répond pas encore (voir ci-dessus)." >&2
fi
if [[ "$AVEC_NGINX" == "1" ]] && ! parefeu_en_place; then
    echo "    - Pare-feu local (facultatif, si la DSI n'en a pas devant ce serveur) : ./deploy/regler-ouverture.sh" >&2
fi
echo "    - Premiers réglages dans l'application : docs/exploitation/procedure-installation.md, § 8." >&2
if [[ -z "$(alertes_en_place)" ]]; then
    echo "    - Alertes de panne : renseigner l'adresse qui les reçoit (Administration → « Régler les paramètres »)." >&2
fi
echo "    - Brancher seniors-controle-supervision sur l'outil de supervision de la DSI" \
    "(docs/exploitation/supervision.md)." >&2
echo >&2
if [[ "$AVEC_NGINX" == "1" ]]; then
    # Aussi à tout moment, sans rien modifier : seniors-infos-relais
    afficher_infos_relais "$NOM" "$RELAIS" "$LIAISON" | sed 's/^/  /' >&2
    echo >&2
fi
