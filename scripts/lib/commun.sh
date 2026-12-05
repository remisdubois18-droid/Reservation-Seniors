#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — fonctions communes des scripts d'exploitation (chargées par « . »).
# =============================================================================

# Emplacements sur le serveur (les mêmes partout : documentation, systemd, nginx).
# shellcheck disable=SC2034  # variables utilisées par les scripts qui chargent ce fichier
SENIORS_UTILISATEUR="seniors"
SENIORS_RACINE="/opt/seniors"
SENIORS_VERSIONS="$SENIORS_RACINE/releases"
SENIORS_COURANTE="$SENIORS_RACINE/current"
SENIORS_CONFIG_DIR="/etc/seniors"
SENIORS_ENV_FICHIER="$SENIORS_CONFIG_DIR/seniors.env"
SENIORS_SAUVEGARDES="/var/backups/seniors"
SENIORS_BASE="seniors"
SENIORS_UNITES=(seniors.service seniors-emails.timer seniors-quotidien.timer seniors-sauvegarde.timer)
# Site nginx actif (lien vers sites-available/seniors) : dit si ce serveur est derrière le relais de la DSI.
SENIORS_SITE_NGINX="/etc/nginx/sites-enabled/seniors"

# « su » sans « - » garde le PATH de l'utilisateur : sans /usr/sbin, ldconfig, nginx… sont introuvables.
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

info() { printf '\033[1;34m==>\033[0m %s\n' "$*" >&2; }
ok() { printf '\033[1;32m ok\033[0m %s\n' "$*" >&2; }
attention() { printf '\033[1;33m /!\\\033[0m %s\n' "$*" >&2; }
echec() { printf '\033[1;31mÉCHEC\033[0m %s\n' "$*" >&2; exit 1; }

exiger_root() {
    [[ $EUID -eq 0 ]] || echec "Ce script doit être lancé en root : « sudo … », ou « su - » puis la commande."
}

confirmer() {
    # confirmer "Question ?" : vrai si l'opérateur répond oui (ou si OUI=1).
    [[ "${OUI:-0}" == "1" ]] && return 0
    local reponse
    read -r -p "$1 [o/N] " reponse
    [[ "$reponse" =~ ^[oOyY] ]]
}

version_de() {
    # version_de DOSSIER : contenu du fichier VERSION.
    tr -d '[:space:]' < "$1/VERSION"
}

lancer_avec_config() {
    # lancer_avec_config UTILISATEUR DOSSIER COMMANDE… : lance une commande avec /etc/seniors/seniors.env lu par
    # systemd EXACTEMENT comme pour le service (EnvironmentFile) — jamais par « . » de bash, qui interpréterait
    # les espaces, < > ( ) et $ des valeurs (expéditeur des e-mails, filtre LDAP, mots de passe…).
    local utilisateur="$1" dossier="$2"
    shift 2
    systemd-run --quiet --wait --pipe --collect --uid="$utilisateur" --gid="$utilisateur" \
        --working-directory="$dossier" -p EnvironmentFile="$SENIORS_ENV_FICHIER" \
        -E PYTHONDONTWRITEBYTECODE=1 -E PYTHONUNBUFFERED=1 ${SENIORS_ENV_SUPPLEMENTAIRE:+-E "$SENIORS_ENV_SUPPLEMENTAIRE"} \
        -- "$@"
}

gerer() {
    # gerer COMMANDE… : lance manage.py de la version courante, sous l'utilisateur du service, avec sa configuration.
    local dossier="${SENIORS_DOSSIER_GESTION:-$SENIORS_COURANTE}"
    lancer_avec_config "$SENIORS_UTILISATEUR" "$dossier" "$dossier/venv/bin/python" manage.py "$@"
}

nom_du_site() {
    # Premier nom de SENIORS_ALLOWED_HOSTS : Django refuse une requête dont l'en-tête Host n'y figure pas.
    sed -n 's/^SENIORS_ALLOWED_HOSTS=[[:space:]]*\([^,[:space:]]*\).*/\1/p' "$SENIORS_ENV_FICHIER" | head -n 1
}

controle_sante() {
    # controle_sante : 10 essais sur /sante, directement sur gunicorn (127.0.0.1:8000), avec le nom du site et
    # l'en-tête du frontal HTTPS (sinon : refus « Host » ou redirection vers HTTPS).
    local essai hote
    hote="$(nom_du_site)"
    for essai in $(seq 1 10); do
        if curl -fsS --max-time 3 -H "Host: ${hote:-localhost}" -H "X-Forwarded-Proto: https" \
            http://127.0.0.1:8000/sante >/dev/null 2>&1; then
            return 0
        fi
        sleep 1
        : "$essai"
    done
    return 1
}

installer_version() {
    # installer_version DOSSIER_ARCHIVE : copie le code dans releases/<version>, crée l'environnement Python
    # (bibliothèques de l'archive, vérifiées par leurs empreintes), rassemble les fichiers statiques.
    # Appelée dans « CIBLE="$(installer_version …)" », où bash désactive « set -e » : il est rétabli ici.
    set -e
    local source="$1" version cible
    version="$(version_de "$source")"
    cible="$SENIORS_VERSIONS/$version"
    # Le pilote PostgreSQL (psycopg, en pur Python) charge la bibliothèque libpq5 de Debian.
    ldconfig -p 2>/dev/null | grep 'libpq\.so\.5 ' >/dev/null \
        || echec "Bibliothèque PostgreSQL absente : installer le paquet Debian libpq5 (apt-get install libpq5)."
    if [[ -d "$cible" ]]; then
        attention "La version $version est déjà installée dans $cible : elle est réutilisée."
    else
        info "Installation de la version $version dans $cible"
        install -d -m 755 "$cible"
        # Installation interrompue : le dossier incomplet est retiré (sinon le passage suivant le « réutiliserait »).
        trap 'rm -rf "${cible:?}"' ERR
        cp -a "$source"/. "$cible"/
        rm -rf "${cible:?}/.git" "${cible:?}/dist"
        python3 -m venv "$cible/venv"
        if [[ -d "$source/wheels" ]]; then
            "$cible/venv/bin/pip" install --quiet --no-index --find-links "$source/wheels" \
                --require-hashes -r "$cible/requirements.txt"
        else
            attention "Pas de dossier wheels/ dans l'archive : téléchargement depuis PyPI (accès Internet requis)."
            "$cible/venv/bin/pip" install --quiet --require-hashes -r "$cible/requirements.txt"
        fi
        chown -R root:root "$cible"
        chmod -R go-w "$cible"
    fi
    info "Fichiers statiques"
    SENIORS_ENV_SUPPLEMENTAIRE="SENIORS_STATIC_ROOT=$cible/static_collected" lancer_avec_config root "$cible" \
        "$cible/venv/bin/python" manage.py collectstatic --noinput --clear -v 0
    echo "$cible"
}

activer_version() {
    # activer_version DOSSIER : bascule le lien « current » de façon atomique.
    ln -sfn "$1" "$SENIORS_RACINE/.current.nouveau"
    mv -Tf "$SENIORS_RACINE/.current.nouveau" "$SENIORS_COURANTE"
}

# =============================================================================
# Relais de la DSI (Nginx Proxy Manager) placé devant ce serveur : c'est lui qui gère alors le certificat HTTPS et
# transmet les visites en HTTP. Sans relais, nginx de ce serveur gère lui-même HTTPS (mode par défaut).
# =============================================================================

adresse_relais_valide() {
    # adresse_relais_valide TEXTE : vrai pour UNE adresse IPv4 (192.0.2.10) ou IPv6, ni 127.x / ::1 (ce serveur
    # lui-même), ni 0.0.0.0 / :: (« n'importe qui »). Pas de réseau entier (/24…) : on ne croit que le relais.
    local a="${1,,}" octet="(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])" sans
    if [[ "$a" =~ ^$octet\.$octet\.$octet\.$octet$ ]]; then
        [[ "$a" != 127.* && "$a" != 0.0.0.0 ]]
        return
    fi
    # IPv6 : 3 à 8 groupes hexadécimaux séparés par « : », au plus un « :: » (qui remplace les groupes absents).
    [[ "$a" =~ ^[0-9a-f]{0,4}(:[0-9a-f]{0,4}){2,7}$ ]] || return 1
    sans="${a/::/}"
    [[ "$sans" != *::* ]] || return 1
    if [[ "$a" != *::* ]]; then
        [[ "$a" =~ ^[0-9a-f]{1,4}(:[0-9a-f]{1,4}){7}$ ]] || return 1
    fi
    [[ "$a" != *:::* && "$a" != "::" && "$a" != "::1" ]]
}

normaliser_relais() {
    # normaliser_relais TEXTE : la liste des adresses du relais, toujours écrite de la même façon : sans espaces, en
    # minuscules (IPv6).
    local texte="${1//[[:space:]]/}"
    printf '%s\n' "${texte,,}"
}

relais_valide() {
    # relais_valide TEXTE : vrai si TEXTE est vide (pas de relais) ou une liste d'adresses du relais séparées par
    # des virgules (espaces tolérés).
    local texte adresse
    local -a adresses=()
    texte="$(normaliser_relais "$1")"
    [[ -z "$texte" ]] && return 0
    [[ "$texte" != ,* && "$texte" != *, && "$texte" != *,,* ]] || return 1
    IFS=',' read -r -a adresses <<< "$texte"
    for adresse in "${adresses[@]}"; do
        adresse_relais_valide "$adresse" || return 1
    done
}

site_nginx() {
    # site_nginx MODÈLE NOM [RELAIS] : écrit le site nginx à installer. « seniors.exemple.fr » devient NOM ; le joker
    # « # @FRONTAUX@ » du modèle (seniors-frontal.conf) devient une ligne « set_real_ip_from ADRESSE; » par adresse
    # du relais (RELAIS : adresses séparées par des virgules). seniors.conf, sans joker, ressort tel que sed le donne.
    local modele="$1" nom="$2" relais="${3:-}" lignes="" adresse
    local -a adresses=()
    IFS=',' read -r -a adresses <<< "$relais"
    for adresse in "${adresses[@]}"; do
        [[ -n "$adresse" ]] && lignes+="    set_real_ip_from $adresse;"$'\n'
    done
    sed "s/seniors.exemple.fr/$nom/g" "$modele" | LIGNES="$lignes" awk '
        /^[[:space:]]*# @FRONTAUX@[[:space:]]*$/ { printf "%s", ENVIRON["LIGNES"]; next }
        { print }'
}

relais_du_site() {
    # relais_du_site FICHIER : adresses du relais déclarées dans le site nginx FICHIER (en général
    # $SENIORS_SITE_NGINX : lignes set_real_ip_from), séparées par des virgules ; rien si le site gère lui-même HTTPS
    # (certificat) ou s'il n'est pas installé.
    local site="$1"
    [[ -r "$site" ]] || return 0
    grep -qE '^[[:space:]]*ssl_certificate[[:space:]]' "$site" && return 0
    sed -n 's/^[[:space:]]*set_real_ip_from[[:space:]]\{1,\}\([^;[:space:]]\{1,\}\)[[:space:]]*;.*/\1/p' "$site" \
        | paste -sd, -
}

filtrer_adresses_ipv4() {
    # Lit la sortie de « ip -o -4 addr show » et écrit, une par ligne, les adresses IPv4 par lesquelles le relais
    # peut joindre ce serveur : ni 127.x (la machine elle-même), ni celles de Docker (docker0, br-…, veth…).
    awk '{
        interface = $2; sub(/@.*/, "", interface); split($4, morceaux, "/"); adresse = morceaux[1]
        if (adresse == "" || interface == "lo" || adresse ~ /^127\./) next
        if (interface ~ /^(docker|br-|veth)/) next
        print adresse
    }'
}

adresses_ipv4_internes() {
    # Adresses IPv4 internes de ce serveur, séparées par « , » (vide si la commande « ip » manque).
    { ip -o -4 addr show 2>/dev/null || true; } | filtrer_adresses_ipv4 | paste -sd, - | sed 's/,/, /g'
}

afficher_infos_relais() {
    # afficher_infos_relais NOM RELAIS : ce que la personne qui gère le relais de la DSI (Nginx Proxy Manager) doit
    # renseigner pour publier le site. RELAIS vide : nginx de ce serveur gère lui-même le certificat (https / 443).
    local nom="$1" relais="$2" adresses schema=https port=443
    adresses="$(adresses_ipv4_internes)"
    if [[ -n "$relais" ]]; then schema=http; port=80; fi
    echo "Informations à donner à la personne qui gère le relais (Nginx Proxy Manager) :"
    echo "  Nom du site (Domain Names)                  : ${nom:-introuvable}"
    echo "  Adresse du serveur (Forward Hostname / IP)  : ${adresses:-introuvable (voir la commande « ip -4 addr »)}"
    echo "  Protocole (Scheme)                          : $schema"
    echo "  Port (Forward Port)                         : $port"
    if [[ "$adresses" == *,* ]]; then
        echo "  (Plusieurs adresses : donner celle du réseau par lequel le relais joint ce serveur.)"
    fi
    if [[ -n "$relais" ]]; then
        echo "  Adresse du relais attendue par ce serveur   : $relais"
        echo "  Accès (Access List) : « Publicly Accessible »."
        echo "  À cocher : « Block Common Exploits » ; onglet SSL : le certificat du site et « Force SSL »."
        echo "  À NE PAS cocher : « Cache Assets », « Websockets Support » ; onglet SSL : « HSTS Enabled »"
        echo "  (ce serveur gère déjà la mise en cache de ses fichiers, et l'application pose déjà HSTS)."
        echo "  Pare-feu : le port 80 de ce serveur doit être joignable SEULEMENT depuis le relais."
    else
        echo "  Ce serveur gère lui-même son certificat HTTPS : aucun relais n'y est déclaré. Placé derrière un relais"
        echo "  sans le déclarer, il ne connaîtrait pas l'adresse réelle des visiteurs : dans ce cas, relancer"
        echo "  ./deploy/install.sh avec l'adresse du relais (docs/exploitation/installation.md)."
    fi
}

# --- Correctifs de sécurité du serveur (scripts/mettre-a-jour-systeme.sh, verifier-installation.sh) ----------------
# Réglages écrits par seniors-mise-a-jour-systeme : des fichiers à part, ceux de Debian ne sont pas modifiés.
SENIORS_APT_AUTO="/etc/apt/apt.conf.d/52seniors-mises-a-jour-auto"
SENIORS_NEEDRESTART="/etc/needrestart/conf.d/seniors.conf"

lire_simulation_apt() {
    # Lit la sortie de « apt-get -s upgrade » : une ligne par paquet à mettre à jour, son nom suivi de « * » quand la
    # nouvelle version vient du dépôt des correctifs de sécurité de Debian.
    awk '/^Inst / { print $2 ($0 ~ /-security|Debian-Security/ ? "*" : "") }'
}

maj_auto_dans_config() {
    # Lit la sortie de « apt-config dump » : vrai si les correctifs s'installent tout seuls (listes rafraîchies et
    # installation sans surveillance, au moins une fois par jour) et que rien ne coupe ces tâches.
    awk '
        function actif(valeur) { return valeur ~ /^"([1-9][0-9]*[smhd]?|always)";$/ }
        /^APT::Periodic::Enable / { coupe = ($2 == "\"0\";") }
        /^APT::Periodic::Update-Package-Lists / { listes = actif($2) }
        /^APT::Periodic::Unattended-Upgrade / { auto = actif($2) }
        END { exit !(listes && auto && !coupe) }'
}

services_a_redemarrer() {
    # Lit la sortie de « needrestart -b » : les services qui utilisent encore une ancienne bibliothèque, un par ligne.
    awk -F': ' '$1 == "NEEDRESTART-SVC" && $2 != "" { print $2 }'
}

noyau_a_changer() {
    # Lit la sortie de « needrestart -b » : vrai si un nouveau noyau est installé mais pas encore utilisé (le serveur
    # doit redémarrer pour qu'il serve).
    awk -F': ' '$1 == "NEEDRESTART-KSTA" && ($2 == 2 || $2 == 3) { trouve = 1 } END { exit !trouve }'
}

# --- Réglages abandonnés (deploy/install.sh, deploy/upgrade.sh) ---------------------------------------------
# retirer_reglages_abandonnes FICHIER : retire de seniors.env le nom de l'auteur (plus affiché depuis 0.2.3).
# Le réglage reste, vide : sans lui, une version d'avant 0.2.3 remise en service (retour arrière automatique
# ou deploy/rollback.sh) afficherait de nouveau un nom en pied de page.
retirer_reglages_abandonnes() {
    local fichier="$1"
    [[ -f "$fichier" ]] || return 0
    grep -qx 'SENIORS_AUTHOR_NAME=' "$fichier" && return 0
    sed -i -e '/^SENIORS_AUTHOR_NAME=/d' -e "/^# Laissé vide exprès : une version d'avant 0.2.3/d" \
        -e 's/^# Titulaire des droits et collectivité .*/# Collectivité, affichée en pied de page./' \
        "$fichier"
    [[ -z "$(tail -c 1 "$fichier")" ]] || echo >>"$fichier"
    printf '%s\n' "# Laissé vide exprès : une version d'avant 0.2.3 remise en service n'affiche ainsi aucun nom." \
        'SENIORS_AUTHOR_NAME=' >>"$fichier"
}
