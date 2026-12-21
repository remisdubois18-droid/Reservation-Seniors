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
    local source="$1" version cible empreinte
    version="$(version_de "$source")"
    empreinte="$(empreinte_code "$source")"
    cible="$SENIORS_VERSIONS/$version"
    if [[ -d "$cible" && "$(cat "$cible/.empreinte-code" 2>/dev/null)" != "$empreinte" ]]; then
        # Même numéro mais autre code (par exemple une ancienne version d'essai au même numéro) : jamais réutilisé,
        # la nouvelle version s'installe à côté, dans un dossier qui porte l'empreinte de son code.
        attention "Un autre code porte déjà le numéro $version dans $cible : il est laissé tel quel."
        cible="$SENIORS_VERSIONS/$version-$empreinte"
    fi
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
        echo "$empreinte" > "$cible/.empreinte-code"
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

empreinte_code() {
    # empreinte_code DOSSIER : empreinte courte du code de l'archive (bibliothèques, environnement Python et fichiers
    # statiques exclus) ; distingue deux codes différents qui porteraient le même numéro de version.
    (cd "$1" && find . -type f ! -path './wheels/*' ! -path './venv/*' ! -path './static_collected/*' \
        ! -path './.git/*' ! -path './dist/*' ! -name '.empreinte-code' ! -name '*.pyc' -print0 \
        | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -c1-12)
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
        echo "  ./deploy/regler-ouverture.sh avec l'adresse du relais (docs/exploitation/installation.md)."
    fi
}

# =============================================================================
# Annuaire de la collectivité (LDAP / Active Directory, facultatif) : les agents que l'administrateur rattache se
# connectent avec leur mot de passe Windows. Contrôles des réponses de deploy/install.sh (aucun accès au réseau ici ;
# l'essai de connexion est « seniors-manage tester_annuaire »).
# =============================================================================
# Certificat de l'autorité de l'annuaire, recopié en PEM par install.sh (lisible par le service).
SENIORS_ANNUAIRE_CA="$SENIORS_CONFIG_DIR/annuaire-ca.pem"
# Groupes imbriqués compris (règle « LDAP_MATCHING_RULE_IN_CHAIN » d'Active Directory) ; comptes désactivés exclus.
SENIORS_LDAP_MEMBRE_DE="memberOf:1.2.840.113556.1.4.1941:="
SENIORS_LDAP_ACTIF="(!(userAccountControl:1.2.840.113556.1.4.803:=2))"

decouper_serveur_annuaire() {
    # decouper_serveur_annuaire TEXTE : écrit « HÔTE PORT » (PORT vide s'il n'est pas donné) pour dc01.ville.local,
    # dc01.ville.local:636, ldaps://dc01.ville.local:636 ou ldap://dc01.ville.local:389 (le chiffrement se lit à
    # part : schema_annuaire). Échoue pour un nom invalide ou un port hors de 1 à 65535.
    local texte="${1//[[:space:]]/}" hote port=""
    texte="${texte%/}"
    if [[ "${texte,,}" == ldap://* ]]; then texte="${texte:7}"; fi
    if [[ "${texte,,}" == ldaps://* ]]; then texte="${texte:8}"; fi
    if [[ "$texte" =~ ^(.*):([0-9]{1,5})$ ]]; then
        hote="${BASH_REMATCH[1]}"
        port="$((10#${BASH_REMATCH[2]}))"
        (( port >= 1 && port <= 65535 )) || return 1
    else
        hote="$texte"
    fi
    hote="${hote,,}"
    [[ "$hote" =~ ^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*$ ]] || return 1
    printf '%s %s\n' "$hote" "$port"
}

serveur_annuaire_ou_vide() { [[ -z "$1" ]] || decouper_serveur_annuaire "$1" >/dev/null; }

schema_annuaire() {
    # schema_annuaire TEXTE : « ldap » si TEXTE commence par ldap:// (liaison en clair demandée), sinon « ldaps ».
    local texte="${1//[[:space:]]/}"
    if [[ "${texte,,}" == ldap://* ]]; then echo ldap; else echo ldaps; fi
}

uri_annuaire() {
    # uri_annuaire SERVEUR PORT [SECOURS] [SANS_CHIFFREMENT] : valeur de SENIORS_LDAP_URI, une adresse par serveur,
    # séparées par une espace (ldaps://dc01.ville.local:636 ldaps://dc02.ville.local:636). SECOURS : nom du serveur de
    # secours, suivi de « :port » s'il n'écoute pas sur le même port que le premier. SANS_CHIFFREMENT=oui (décision
    # de la DSI, SENIORS_LDAP_TLS=non) : adresses ldap://, port 389 par défaut.
    local schema=ldaps defaut=636 port uri hote_port
    if [[ "${4:-}" == oui ]]; then schema=ldap; defaut=389; fi
    port="${2:-$defaut}"
    uri="$schema://$1:$port"
    if [[ -n "${3:-}" ]] && hote_port="$(decouper_serveur_annuaire "$3")"; then
        uri+=" $schema://${hote_port% *}:"
        if [[ -n "${hote_port#* }" ]]; then uri+="${hote_port#* }"; else uri+="$port"; fi
    fi
    printf '%s\n' "$uri"
}

est_adresse_ipv4() { [[ "$1" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]]; }

ipv4_valide() {
    # ipv4_valide TEXTE : une adresse IPv4 utilisable (chaque nombre de 0 à 255), ni 0.0.0.0 ni 127.x.
    local octet="(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])"
    [[ "$1" =~ ^$octet\.$octet\.$octet\.$octet$ && "$1" != 127.* && "$1" != 0.0.0.0 ]]
}

ipv4_ou_vide() { [[ -z "$1" ]] || ipv4_valide "$1"; }

# --- Serveurs de l'annuaire inscrits dans /etc/hosts (comme Rendevo : la connexion ne dépend plus du DNS) -----------
# Une ligne écrite par ces scripts porte la marque ci-dessous : elle seule est remplacée ou retirée. Une ligne écrite
# par quelqu'un d'autre (la DSI, ou Rendevo installé sur le même serveur) n'est jamais touchée.
SENIORS_HOSTS="${SENIORS_HOSTS_FICHIER:-/etc/hosts}"
SENIORS_HOSTS_MARQUE="# Activités Seniors : serveur de l'annuaire"

_hosts_sans_nom() {
    # _hosts_sans_nom NOM : /etc/hosts sans la ligne MARQUÉE qui nomme NOM (les autres lignes telles quelles).
    awk -v nom="$1" -v marque="$SENIORS_HOSTS_MARQUE" '
        index($0, marque) { ligne = $0; sub(/#.*/, "", ligne); n = split(ligne, champs, /[[:space:]]+/)
            for (i = 1; i <= n; i++) if (tolower(champs[i]) == nom) next }
        { print }' "$SENIORS_HOSTS"
}

_remplacer_hosts() {
    # _remplacer_hosts PROVISOIRE : met PROVISOIRE à la place du contenu de /etc/hosts (mêmes droits, même
    # propriétaire), seulement s'il n'a pas perdu plus d'une ligne (garde-fou contre une lecture ratée).
    local provisoire="$1" avant apres
    avant="$(wc -l < "$SENIORS_HOSTS" 2>/dev/null || echo 0)"
    apres="$(wc -l < "$provisoire")"
    if (( apres + 1 < avant )); then
        rm -f -- "$provisoire"
        attention "$SENIORS_HOSTS n'a pas été modifié (lecture incomplète) : à vérifier à la main."
        return 1
    fi
    cat -- "$provisoire" > "$SENIORS_HOSTS"
    rm -f -- "$provisoire"
}

adresse_dans_hosts() {
    # adresse_dans_hosts NOM [FICHIER] : l'adresse inscrite pour NOM dans /etc/hosts (commentaires ignorés), ou rien.
    local fichier="${2:-$SENIORS_HOSTS}"
    [[ -n "$1" && -r "$fichier" ]] || return 0
    awk -v nom="${1,,}" '{ sub(/#.*/, ""); for (i = 2; i <= NF; i++) if (tolower($i) == nom) { print $1; exit } }' \
        "$fichier"
}

inscrire_dans_hosts() {
    # inscrire_dans_hosts IP NOM : la ligne « IP  NOM  # marque » dans /etc/hosts. Une ligne marquée pour NOM est
    # remplacée ; si une ligne NON marquée nomme déjà NOM, rien n'est écrit (avertissement si l'adresse diffère).
    local ip="$1" nom="${2,,}" autre provisoire
    autre="$({ grep -vF "$SENIORS_HOSTS_MARQUE" "$SENIORS_HOSTS" 2>/dev/null || true; } \
        | awk -v nom="$nom" '{ sub(/#.*/, ""); for (i = 2; i <= NF; i++) if (tolower($i) == nom) { print $1; exit } }')"
    if [[ -n "$autre" ]]; then
        if [[ "$autre" == "$ip" ]]; then
            ok "$SENIORS_HOSTS : $nom y est déjà inscrit avec l'adresse $ip."
        else
            attention "$SENIORS_HOSTS associe déjà $nom à l'adresse $autre (ligne écrite par quelqu'un d'autre) :" \
                "laissée telle quelle. Voyez avec la DSI laquelle de $autre et $ip est la bonne."
        fi
        return 0
    fi
    provisoire="$(mktemp)"
    if [[ -e "$SENIORS_HOSTS" ]] && ! _hosts_sans_nom "$nom" > "$provisoire"; then
        rm -f -- "$provisoire"
        attention "$SENIORS_HOSTS illisible : $nom n'y est pas inscrit."
        return 1
    fi
    printf '%s  %s  %s\n' "$ip" "$nom" "$SENIORS_HOSTS_MARQUE" >> "$provisoire"
    _remplacer_hosts "$provisoire" || return 1
    ok "$SENIORS_HOSTS : $nom inscrit avec l'adresse $ip."
    if grep -q 'manage_etc_hosts' "$SENIORS_HOSTS" 2>/dev/null; then
        attention "$SENIORS_HOSTS est réécrit par cloud-init à chaque démarrage : ajoutez aussi « $ip  $nom » au" \
            "modèle /etc/cloud/templates/hosts.debian.tmpl, sinon la ligne disparaîtra au prochain redémarrage."
    fi
}

retirer_de_hosts() {
    # retirer_de_hosts NOM : retire la ligne marquée qui nomme NOM (rien d'autre n'est touché).
    local nom="${1,,}" provisoire
    [[ -n "$nom" ]] || return 0
    grep -qF "$SENIORS_HOSTS_MARQUE" "$SENIORS_HOSTS" 2>/dev/null || return 0
    provisoire="$(mktemp)"
    _hosts_sans_nom "$nom" > "$provisoire" || { rm -f -- "$provisoire"; return 1; }
    _remplacer_hosts "$provisoire"
}

retirer_marques_de_hosts() {
    # retirer_marques_de_hosts : retire toutes les lignes marquées « Activités Seniors » (désinstallation).
    local provisoire
    grep -qF "$SENIORS_HOSTS_MARQUE" "$SENIORS_HOSTS" 2>/dev/null || return 0
    provisoire="$(mktemp)"
    grep -vF "$SENIORS_HOSTS_MARQUE" "$SENIORS_HOSTS" > "$provisoire" || true
    cat -- "$provisoire" > "$SENIORS_HOSTS"
    rm -f -- "$provisoire"
}

nom_complet_valide() {
    # nom_complet_valide TEXTE : vrai pour un nom complet de l'annuaire (« distinguished name ») : des TYPE=valeur
    # séparés par des virgules, ex. CN=GG_Seniors,OU=Groupes,DC=ville,DC=local. Une virgule DANS un nom s'écrit \,
    # (CN=Dupont\, Jean,OU=…).
    local texte="$1" partie
    local -a parties=()
    texte="${texte//\\\\/}"
    texte="${texte//\\,/}"
    [[ -n "$texte" && "$texte" != *, ]] || return 1
    IFS=',' read -r -a parties <<< "$texte"
    for partie in "${parties[@]}"; do
        [[ "$partie" =~ ^[[:space:]]*[A-Za-z][A-Za-z0-9-]*[[:space:]]*=[[:space:]]*[^[:space:]=] ]] || return 1
    done
}

nom_complet_ou_vide() { [[ -z "$1" ]] || nom_complet_valide "$1"; }

compte_service_valide() {
    # compte_service_valide TEXTE : nom complet (CN=svc-seniors,OU=…), identifiant (svc-seniors@ville.local) ou
    # VILLE\svc-seniors : les trois formes qu'Active Directory accepte.
    nom_complet_valide "$1" || [[ "$1" =~ ^[^@[:space:]]+@[A-Za-z0-9.-]+\.[A-Za-z0-9-]+$ ]] \
        || [[ "$1" =~ ^[A-Za-z0-9._-]+\\[^\\[:space:]]+$ ]]
}

base_proposee_annuaire() {
    # base_proposee_annuaire COMPTE HÔTE : endroit où chercher proposé, tout le domaine (DC=ville,DC=local) : les
    # parties DC= du nom complet du compte de service, sinon le domaine du serveur de l'annuaire (dc01.ville.local),
    # sinon celui de l'identifiant du compte (svc@ville.local). Rien si aucun ne le donne.
    local compte="$1" hote="$2" domaine="" partie resultat=""
    local -a parties=()
    if [[ "$compte" == *=* ]]; then
        IFS=',' read -r -a parties <<< "${compte//\\,/}"
        for partie in "${parties[@]}"; do
            if [[ "$partie" =~ ^[[:space:]]*[Dd][Cc][[:space:]]*=[[:space:]]*([^[:space:]]+)[[:space:]]*$ ]]; then
                resultat+="${resultat:+,}DC=${BASH_REMATCH[1]}"
            fi
        done
    fi
    if [[ -z "$resultat" ]]; then
        if [[ "$hote" == *.* ]] && ! est_adresse_ipv4 "$hote"; then
            domaine="${hote#*.}"
        elif [[ "$compte" == *@*.* ]]; then
            domaine="${compte##*@}"
        fi
        IFS='.' read -r -a parties <<< "$domaine"
        for partie in "${parties[@]}"; do
            [[ -n "$partie" ]] && resultat+="${resultat:+,}DC=$partie"
        done
    fi
    [[ -z "$resultat" ]] || printf '%s\n' "$resultat"
}

filtre_annuaire() {
    # filtre_annuaire GROUPE : filtre des comptes que l'administrateur peut rattacher : les personnes aux comptes
    # actifs et, si GROUPE (nom complet) est donné, membres de ce groupe, directement ou par un groupe qu'il contient.
    local groupe="$1" filtre='(objectClass=user)(objectCategory=person)'
    if [[ -n "$groupe" ]]; then
        # Caractères réservés d'un filtre (RFC 4515), la barre oblique inverse d'abord.
        groupe="${groupe//\\/\\5c}"
        groupe="${groupe//\*/\\2a}"
        groupe="${groupe//"("/\\28}"
        groupe="${groupe//")"/\\29}"
        filtre+="($SENIORS_LDAP_MEMBRE_DE$groupe)"
    fi
    printf '(&%s%s)\n' "$filtre" "$SENIORS_LDAP_ACTIF"
}

groupe_du_filtre() {
    # groupe_du_filtre FILTRE : le groupe d'un filtre écrit par filtre_annuaire (rien pour celui sans groupe, ou un
    # filtre vide) ; échoue pour tout autre filtre (écrit à la main par la DSI : gardé tel quel).
    local filtre="$1" groupe reste
    if [[ -z "$filtre" || "$filtre" == "$(filtre_annuaire "")" ]]; then return 0; fi
    [[ "$filtre" =~ \(memberOf:1\.2\.840\.113556\.1\.4\.1941:=([^()]+)\) ]] || return 1
    groupe="${BASH_REMATCH[1]}"
    # Chaque \ doit précéder deux chiffres hexadécimaux (\28 = « ( ») ; \28 devient \x28 pour printf.
    reste="${groupe//\\[0-9A-Fa-f][0-9A-Fa-f]/}"
    [[ "$reste" != *\\* ]] || return 1
    printf -v groupe '%b' "${groupe//\\/\\x}"
    [[ "$(filtre_annuaire "$groupe")" == "$filtre" ]] || return 1
    printf '%s\n' "$groupe"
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
# retirer_reglages_abandonnes FICHIER : retire de seniors.env le nom de l'auteur (plus affiché depuis 1.0.0).
# Le réglage reste, vide : sans lui, une version d'avant 1.0.0 remise en service (retour arrière automatique
# ou deploy/rollback.sh) afficherait de nouveau un nom en pied de page.
retirer_reglages_abandonnes() {
    local fichier="$1"
    [[ -f "$fichier" ]] || return 0
    grep -qx 'SENIORS_AUTHOR_NAME=' "$fichier" && return 0
    sed -i -e '/^SENIORS_AUTHOR_NAME=/d' -e "/^# Laissé vide exprès : une version d'avant /d" \
        -e 's/^# Titulaire des droits et collectivité .*/# Collectivité, affichée en pied de page./' \
        "$fichier"
    [[ -z "$(tail -c 1 "$fichier")" ]] || echo >>"$fichier"
    printf '%s\n' "# Laissé vide exprès : une version d'avant 1.0.0 remise en service n'affiche ainsi aucun nom." \
        'SENIORS_AUTHOR_NAME=' >>"$fichier"
}

# =============================================================================
# Copies de sécurité de la base (scripts/backup.sh) et dernière copie chiffrée (deploy/desinstaller.sh).
# =============================================================================

place_libre_mo() {
    # place_libre_mo DOSSIER : place libre (en Mo) sur le disque de DOSSIER.
    df -Pm "$1" | awk 'NR == 2 { print $4 }'
}

place_exigee_mo() {
    # place_exigee_mo DOSSIER_DES_COPIES MINIMUM : place à garder libre (en Mo) avant une copie de la base : MINIMUM, ou
    # deux fois la dernière copie si c'est plus (la base grossit, et une copie à moitié écrite ne sert à rien).
    local dossier="$1" minimum="$2" derniere taille=0
    derniere="$(find "$dossier" -maxdepth 1 -type f -name 'seniors-*.dump' -printf '%T@ %s\n' 2>/dev/null \
        | sort -rn | head -n 1 | cut -d' ' -f2)"
    [[ -n "$derniere" ]] && taille=$(( (derniere * 2 + 1048575) / 1048576 ))
    if [[ "$taille" -gt "$minimum" ]]; then echo "$taille"; else echo "$minimum"; fi
}

retirer_copies_partielles() {
    # retirer_copies_partielles DOSSIER : supprime les restes d'une copie interrompue (*.partiel) et écrit leurs noms.
    # À appeler seulement quand aucune autre copie n'est en cours (verrou de scripts/backup.sh).
    find "$1" -maxdepth 1 -type f -name '*.partiel' -print -delete 2>/dev/null || true
}

purger_copies_horaires() {
    # purger_copies_horaires DOSSIER HEURES : supprime les copies faites dans la journée (seniors-horaire-…) de plus
    # de HEURES heures. Les copies de la nuit et d'avant une mise à jour suivent la durée générale (35 jours).
    find "$1" -maxdepth 1 -type f -name 'seniors-horaire-*.dump' -mmin +"$(( $2 * 60 ))" -print -delete \
        2>/dev/null || true
}

plage_sauvegarde_horaire() {
    # plage_sauvegarde_horaire JOURS DE A : écrit la ligne OnCalendar= de systemd pour une copie à la 5e minute de
    # chaque heure, de DE heures à A heures, les JOURS (lun-ven, lun-sam ou tous). Code ≠ 0 si la plage est invalide.
    local jours="$1" de="$2" a="$3" calendrier
    [[ "$de" =~ ^[0-9]{1,2}$ && "$a" =~ ^[0-9]{1,2}$ ]] || return 1
    de=$((10#$de)); a=$((10#$a))
    [[ "$de" -le 23 && "$a" -le 23 && "$de" -le "$a" ]] || return 1
    case "$jours" in
        lun-ven) calendrier="Mon..Fri " ;;
        lun-sam) calendrier="Mon..Sat " ;;
        tous) calendrier="" ;;
        *) return 1 ;;
    esac
    printf 'OnCalendar=%s*-*-* %02d..%02d:05:00\n' "$calendrier" "$de" "$a"
}

# Chiffrement d'une copie : openssl (AES-256, clé dérivée de la phrase de passe par PBKDF2), comme la copie hors du
# serveur de Rendevo. Pour ouvrir une copie :
#     openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -md sha256 -in COPIE.chiffre -out COPIE.dump
SENIORS_CHIFFREMENT=(-aes-256-cbc -pbkdf2 -iter 600000 -md sha256)

demander_phrase_de_passe() {
    # demander_phrase_de_passe : écrit la phrase de passe d'une copie chiffrée (12 caractères au moins), tapée deux
    # fois à l'écran, ou prise dans la variable SENIORS_COPIE_PHRASE (essais, scripts). Code ≠ 0 si elle manque.
    local phrase seconde essai
    if [[ -n "${SENIORS_COPIE_PHRASE:-}" ]]; then
        if [[ ${#SENIORS_COPIE_PHRASE} -lt 12 ]]; then
            attention "Phrase de passe trop courte (${#SENIORS_COPIE_PHRASE} caractères) : 12 au moins."
            return 1
        fi
        printf '%s' "$SENIORS_COPIE_PHRASE"
        return 0
    fi
    [[ -r /dev/tty ]] || { attention "Aucun écran pour taper la phrase de passe."; return 1; }
    for essai in 1 2 3; do
        IFS= read -r -s -p "Phrase de passe de la dernière copie (12 caractères au moins, rien ne s'affiche) : " phrase \
            </dev/tty || phrase=""
        printf '\n' >&2
        if [[ ${#phrase} -lt 12 ]]; then
            attention "Trop courte (${#phrase} caractères) : 12 au moins, par exemple quatre mots. Recommencez ($essai sur 3)."
            continue
        fi
        IFS= read -r -s -p "La même phrase, une seconde fois : " seconde </dev/tty || seconde=""
        printf '\n' >&2
        if [[ "$phrase" == "$seconde" ]]; then
            printf '%s' "$phrase"
            return 0
        fi
        attention "Les deux saisies diffèrent. Recommencez ($essai sur 3)."
    done
    return 1
}

chiffrer_vers() {
    # chiffrer_vers SORTIE PHRASE : chiffre l'entrée standard dans SORTIE. La phrase passe par un descripteur, jamais
    # par la ligne de commande (visible des autres comptes du serveur).
    openssl enc -e "${SENIORS_CHIFFREMENT[@]}" -salt -pass fd:3 -out "$1" 3<<<"$2"
}

dechiffrer() {
    # dechiffrer FICHIER PHRASE : écrit le contenu déchiffré de FICHIER sur la sortie standard.
    openssl enc -d "${SENIORS_CHIFFREMENT[@]}" -pass fd:3 -in "$1" 3<<<"$2"
}

copie_chiffree_lisible() {
    # copie_chiffree_lisible FICHIER PHRASE : vrai si FICHIER se déchiffre EN ENTIER avec PHRASE et contient une copie
    # lisible par pg_restore. pg_restore ne lit que la table des matières, au début : la suite est lue jusqu'au bout,
    # sinon openssl échouerait à écrire dans un tuyau fermé (et la fin du fichier ne serait pas contrôlée).
    # Les deux côtés du tuyau doivent réussir, que l'appelant ait réglé « pipefail » ou non.
    local etats
    dechiffrer "$1" "$2" | { pg_restore --list >/dev/null 2>&1 && cat >/dev/null; }
    etats=("${PIPESTATUS[@]}")
    [[ "${etats[0]}" == 0 && "${etats[1]}" == 0 ]]
}

# =============================================================================
# Mise à jour et retour arrière (deploy/upgrade.sh, deploy/rollback.sh).
# =============================================================================

arreter_taches_de_fond() {
    # arreter_taches_de_fond : arrête l'envoi des e-mails (chaque minute) et les tâches de la nuit, et attend la fin
    # d'un passage en cours (10 minutes au plus, puis il est arrêté) : rien ne doit écrire dans la base pendant les
    # migrations.
    local unite attente
    systemctl stop seniors-emails.timer seniors-quotidien.timer
    for unite in seniors-emails.service seniors-quotidien.service; do
        for attente in $(seq 1 600); do
            systemctl is-active --quiet "$unite" || break
            [[ "$attente" == 1 ]] && info "Attente de la fin de $unite (10 minutes au plus)"
            sleep 1
        done
        systemctl is-active --quiet "$unite" && systemctl stop "$unite"
    done
    return 0
}

relancer_taches_de_fond() {
    # relancer_taches_de_fond : remet en route l'envoi des e-mails et les tâches de la nuit.
    systemctl start seniors-emails.timer seniors-quotidien.timer
}

installer_unites_et_commandes() {
    # installer_unites_et_commandes DOSSIER [DOSSIER_SYSTEMD] [DOSSIER_COMMANDES] : met en place les services
    # systemd et les commandes (seniors-manage…) de la version DOSSIER. Un service qui n'existe pas dans cette version
    # (ajouté par une version plus récente, retour arrière) est arrêté et retiré : il lancerait un script qui ne le
    # connaît pas. Les réglages locaux (dossiers seniors*.d) ne sont pas touchés.
    local dossier="$1" systemd="${2:-/etc/systemd/system}" commandes="${3:-/usr/local/bin}" unite nom
    for unite in "$systemd"/seniors*.service "$systemd"/seniors*.timer; do
        [[ -f "$unite" ]] || continue
        nom="$(basename "$unite")"
        if [[ ! -f "$dossier/deploy/systemd/$nom" ]]; then
            systemctl disable --now "$nom" >/dev/null 2>&1 || true
            rm -f -- "$unite"
            info "Service $nom retiré (absent de la version $(version_de "$dossier"))."
        fi
    done
    install -m 644 "$dossier"/deploy/systemd/*.service "$dossier"/deploy/systemd/*.timer "$systemd"/
    install -m 755 "$dossier/scripts/manage.sh" "$commandes/seniors-manage"
    # Commandes apparues après la 1.0.0 : une version plus ancienne remise en service garde celles déjà posées.
    if [[ -f "$dossier/scripts/infos-relais.sh" ]]; then
        install -m 755 "$dossier/scripts/infos-relais.sh" "$commandes/seniors-infos-relais"
    fi
    if [[ -f "$dossier/scripts/mettre-a-jour-systeme.sh" ]]; then
        install -m 755 "$dossier/scripts/mettre-a-jour-systeme.sh" "$commandes/seniors-mise-a-jour-systeme"
    fi
    systemctl daemon-reload
    # Copie toutes les heures réglée (deploy/regler-sauvegarde.sh) mais retirée par un retour à une version qui ne la
    # connaissait pas : remise en route dès que le service revient.
    if [[ -f "$systemd/seniors-sauvegarde-horaire.timer" && -f "$systemd/seniors-sauvegarde-horaire.timer.d/plage.conf" ]]
    then
        systemctl enable --now seniors-sauvegarde-horaire.timer >/dev/null 2>&1 || true
    fi
}

nettoyer_versions() {
    # nettoyer_versions DOSSIER_VERSIONS GARDER [DOSSIER…] : garde les GARDER versions installées les plus récentes
    # (ordre d'installation), et toujours les DOSSIER donnés (version en service, version précédente) ; supprime les
    # autres, chacune avec son environnement Python.
    local versions="$1" garder="$2" dossier vrai p
    shift 2
    local -a proteges=() gardes=() liste=()
    for p in "$@"; do
        [[ -n "$p" && -d "$p" ]] || continue
        p="$(readlink -f "$p")"
        [[ " ${proteges[*]} " == *" $p "* ]] || proteges+=("$p")
    done
    gardes=("${proteges[@]}")
    mapfile -t liste < <(
        find "$versions" -mindepth 1 -maxdepth 1 -type d -print 2>/dev/null | while IFS= read -r dossier; do
            printf '%s %s\n' "$(stat -c %Y "$dossier/.empreinte-code" 2>/dev/null || stat -c %Y "$dossier")" "$dossier"
        done | sort -rn | cut -d' ' -f2-
    )
    for dossier in "${liste[@]}"; do
        [[ -n "$dossier" ]] || continue
        vrai="$(readlink -f "$dossier")"
        [[ " ${gardes[*]} " == *" $vrai "* ]] && continue
        if [[ "${#gardes[@]}" -lt "$garder" ]]; then
            gardes+=("$vrai")
            continue
        fi
        # Jamais en dehors du dossier des versions, jamais par un lien.
        [[ "$vrai" == "$(readlink -f "$versions")"/* && ! -L "$dossier" ]] || continue
        rm -rf -- "$vrai"
        info "Ancienne version retirée : $vrai"
    done
}
