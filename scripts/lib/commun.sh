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
# Liste des fiches anonymisées à la demande des personnes, gardée hors de la base (identifiants seuls) : dossier
# d'état propre (StateDirectory=seniors-effacements, au compte seniors, 0700), distinct de /var/lib/seniors (état
# lu par la supervision). Réappliquée après une restauration (reappliquer_effacements).
SENIORS_EFFACEMENTS_DIR="/var/lib/seniors-effacements"
SENIORS_EFFACEMENTS="$SENIORS_EFFACEMENTS_DIR/effacements.txt"
# Fiches déjà anonymisées juste avant la copie de la dernière mise à jour (deploy/upgrade.sh, deploy/rollback.sh).
SENIORS_EFFACEMENTS_AVANT_MAJ="$SENIORS_RACINE/.effacements-avant-maj"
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

effacements_notes() {
    # Vrai si la liste des fiches anonymisées gardée hors de la base contient au moins un identifiant.
    [[ -s "$SENIORS_EFFACEMENTS" ]]
}

fiches_anonymisees() {
    # Identifiants des fiches anonymisées de la base en service, un par ligne. Échec si la base ne répond pas.
    runuser -u postgres -- psql -X -q -A -t -v ON_ERROR_STOP=1 -d "$SENIORS_BASE" \
        -c "SELECT uuid FROM core_participant WHERE anonymise_le IS NOT NULL" 2>/dev/null </dev/null
}

completer_liste_effacements() {
    # À lancer application arrêtée, juste avant de remplacer la base : ajoute à $SENIORS_EFFACEMENTS les fiches
    # anonymisées de la base en service qui y manquent (écriture ratée, rattrapée d'habitude la nuit), pour qu'elles
    # soient refaites sur la copie restaurée. Faux si la base ne répond pas ou si la liste ne s'écrit pas.
    local fiches manquantes dossier
    fiches="$(fiches_anonymisees)" || return 1
    [[ -n "$fiches" ]] || return 0
    dossier="$(dirname "$SENIORS_EFFACEMENTS")"
    if [[ ! -f "$SENIORS_EFFACEMENTS" ]]; then
        [[ -d "$dossier" ]] || install -d -o "$SENIORS_UTILISATEUR" -g "$SENIORS_UTILISATEUR" -m 700 "$dossier" || return 1
        install -o "$SENIORS_UTILISATEUR" -g "$SENIORS_UTILISATEUR" -m 600 /dev/null "$SENIORS_EFFACEMENTS" || return 1
    fi
    manquantes="$(grep -vxFf "$SENIORS_EFFACEMENTS" <<<"$fiches" || true)"
    [[ -z "$manquantes" ]] || printf '%s\n' "$manquantes" >> "$SENIORS_EFFACEMENTS"
}

noter_effacements_avant_maj() {
    # noter_effacements_avant_maj : au début d'une mise à jour, juste AVANT la copie de la base, note les fiches déjà
    # anonymisées (identifiants techniques seuls). Elles le sont aussi dans la copie : un retour arrière avec la base
    # ne les ferait pas revenir. Échec : pas de liste, le retour arrière reste prudent.
    local provisoire
    rm -f "$SENIORS_EFFACEMENTS_AVANT_MAJ"
    provisoire="$(mktemp)"
    if fiches_anonymisees > "$provisoire"; then
        install -m 600 "$provisoire" "$SENIORS_EFFACEMENTS_AVANT_MAJ"
    fi
    rm -f "$provisoire"
}

effacements_depuis_la_maj() {
    # Vrai si une fiche au moins a été anonymisée depuis la copie d'avant la mise à jour : elle reviendrait en clair avec
    # cette copie. Fiches lues dans la liste ET dans la base (la liste n'est complétée que la nuit suivante si son
    # écriture a échoué). Base illisible : vrai, par prudence.
    local actuelles copie avant=/dev/null
    actuelles="$(fiches_anonymisees)" || return 0
    if [[ -f "$SENIORS_EFFACEMENTS" ]]; then actuelles+=$'\n'"$(cat "$SENIORS_EFFACEMENTS")"; fi
    # Liste d'avant absente (mise à jour faite par une version plus ancienne), ou plus récente que la copie (mise à jour
    # suivante interrompue avant sa copie) : elle ne décrit pas la copie, toute fiche anonymisée compte.
    copie="$(cat "$SENIORS_RACINE/.derniere-sauvegarde-avant-maj" 2>/dev/null || true)"
    if [[ -f "$SENIORS_EFFACEMENTS_AVANT_MAJ" && -f "$copie" && ! "$SENIORS_EFFACEMENTS_AVANT_MAJ" -nt "$copie" ]]; then
        avant="$SENIORS_EFFACEMENTS_AVANT_MAJ"
    fi
    # Sans -q : avec pipefail, une lecture interrompue passerait pour « aucune ».
    # shellcheck disable=SC2143
    [[ -n "$(grep -v '^[[:space:]]*$' <<<"$actuelles" | grep -vxFf "$avant")" ]]
}

sait_reappliquer_effacements() {
    # sait_reappliquer_effacements DOSSIER : vrai si la version de ce dossier sait refaire les effacements.
    [[ -f "$1/core/management/commands/reappliquer_effacements.py" ]]
}

reappliquer_effacements() {
    # Après une restauration : refait les anonymisations notées dans $SENIORS_EFFACEMENTS (une copie restaurée ne
    # doit pas faire revenir une personne qui a demandé l'effacement). Échec : l'application reste arrêtée.
    local dossier="${SENIORS_DOSSIER_GESTION:-$SENIORS_COURANTE}"
    if ! sait_reappliquer_effacements "$dossier"; then
        effacements_notes || return 0
        echec "Cette version ne sait pas refaire les effacements notés dans $SENIORS_EFFACEMENTS : l'application \
reste arrêtée. Remettez une version récente, puis lancez « seniors-manage reappliquer_effacements »."
    fi
    info "Effacements demandés par les personnes : réapplication"
    gerer reappliquer_effacements \
        || echec "Effacements non réappliqués : l'application reste arrêtée. Corrigez, puis relancez « seniors-manage \
reappliquer_effacements » et « systemctl start ${SENIORS_UNITES[*]} »."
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
    # site_nginx MODÈLE NOM [RELAIS] [LIAISON] : écrit le site nginx à installer. « seniors.exemple.fr » devient NOM.
    # Modèle du relais (seniors-frontal.conf) : les jokers « # @FRONTAUX@ » et « # @RELAIS_DE_CONFIANCE@ » deviennent
    # une ligne « set_real_ip_from ADRESSE; » et « ADRESSE 1; » par adresse du relais (RELAIS : adresses séparées par
    # des virgules). LIAISON = https (le relais joint ce serveur en HTTPS) : écoute en 443, et le joker « # @TLS@ »
    # reçoit les réglages TLS de seniors.conf (même dossier) ; LIAISON = http (défaut) : écoute en 80, joker retiré.
    # seniors.conf, sans joker, ressort tel que sed le donne.
    local modele="$1" nom="$2" relais="${3:-}" liaison="${4:-http}" frontaux="" confiance="" tls="" adresse
    local -a adresses=()
    IFS=',' read -r -a adresses <<< "$relais"
    for adresse in "${adresses[@]}"; do
        [[ -n "$adresse" ]] || continue
        frontaux+="    set_real_ip_from $adresse;"$'\n'
        confiance+="    $adresse 1;"$'\n'
    done
    if [[ "$liaison" == https ]]; then
        tls="    http2 on;"$'\n'
        tls+="$(sed -n '/^[[:space:]]*ssl_certificate[[:space:]]/,/^[[:space:]]*ssl_session_tickets[[:space:]]/p' \
            "$(dirname "$modele")/seniors.conf")"$'\n'
    fi
    sed "s/seniors.exemple.fr/$nom/g" "$modele" \
        | LIGNES="$frontaux" CONFIANCE="$confiance" TLS="$tls" LIAISON="$liaison" awk '
        /^[[:space:]]*# @FRONTAUX@[[:space:]]*$/ { printf "%s", ENVIRON["LIGNES"]; next }
        /^[[:space:]]*# @RELAIS_DE_CONFIANCE@[[:space:]]*$/ { printf "%s", ENVIRON["CONFIANCE"]; next }
        /^[[:space:]]*# @TLS@[[:space:]]*$/ { printf "%s", ENVIRON["TLS"]; next }
        ENVIRON["LIAISON"] == "https" && /^[[:space:]]*listen 80;/ { sub(/listen 80;/, "listen 443 ssl;") }
        ENVIRON["LIAISON"] == "https" && /^[[:space:]]*listen \[::\]:80;/ { sub(/listen \[::\]:80;/, "listen [::]:443 ssl;") }
        { print }' | limites_nginx | durcir_site_nginx
}

limite_nginx() {
    # limite_nginx NOM DÉFAUT MIN MAX : valeur entière du réglage NOM (variable d'environnement, sinon
    # /etc/seniors/seniors.env, guillemets permis), ou DÉFAUT s'il est absent ou hors de MIN à MAX (avec un
    # avertissement).
    local nom="$1" defaut="$2" valeur
    valeur="${!nom:-}"
    if [[ -z "$valeur" && -r "$SENIORS_ENV_FICHIER" ]]; then
        valeur="$(sed -n "s/^$nom=[[:space:]]*\\([^[:space:]]*\\)[[:space:]]*\$/\\1/p" "$SENIORS_ENV_FICHIER" | head -n 1)"
    fi
    if [[ "$valeur" =~ ^\"(.*)\"$ || "$valeur" =~ ^\'(.*)\'$ ]]; then
        valeur="${BASH_REMATCH[1]}"
    fi
    if [[ -z "$valeur" ]]; then
        echo "$defaut"
    elif [[ "$valeur" =~ ^[0-9]{1,6}$ ]] && (( 10#$valeur >= $3 && 10#$valeur <= $4 )); then
        echo "$((10#$valeur))"
    else
        attention "$nom=$valeur ignoré (nombre entier de $3 à $4 attendu) : $defaut utilisé."
        echo "$defaut"
    fi
}

limites_nginx() {
    # limites_nginx : recopie le site nginx lu sur l'entrée, en y ajoutant ce qui lui manque des protections de la
    # version 1.5.2, chacune à part :
    #   - limites générales par adresse : débit des pages (emplacement « / ») et connexions simultanées, réglées aux
    #     valeurs de SENIORS_NGINX_REQUETES (pages par seconde, 10 par défaut ; rafale permise : le double) et
    #     SENIORS_NGINX_CONNEXIONS (20 par défaut) ;
    #   - emplacement du lien pour choisir son mot de passe, hors des journaux (copie de l'emplacement /connexion/).
    # Rien d'autre ne change. Si un ajout n'a pas trouvé sa place (site modifié à la main), le site est recopié tel
    # quel, avec un avertissement, et le code de retour est 1.
    local contenu resultat requetes connexions zones serveur commentaire manque=()
    contenu="$(cat)"
    requetes="$(limite_nginx SENIORS_NGINX_REQUETES 10 1 1000)"
    connexions="$(limite_nginx SENIORS_NGINX_CONNEXIONS 20 1 10000)"
    zones="$(cat <<'FIN'
# Limite générale par adresse, en plus des deux limites ci-dessus : débit des pages (emplacement « / ») et
# connexions simultanées (tout le site). Valeurs réglables dans /etc/seniors/seniors.env (SENIORS_NGINX_REQUETES,
# SENIORS_NGINX_CONNEXIONS), appliquées par deploy/install.sh, deploy/regler-ouverture.sh et deploy/upgrade.sh.
limit_req_zone $binary_remote_addr zone=seniors_site:10m rate=10r/s;
limit_conn_zone $binary_remote_addr zone=seniors_simultanees:10m;
FIN
)"
    serveur="$(cat <<'FIN'
    # Connexions simultanées par adresse (une page en ouvre quelques-unes). Au-delà, comme au-delà d'un débit permis,
    # réponse immédiate « 429 Trop de requêtes » : une adresse ne peut pas occuper l'application à elle seule.
    limit_conn seniors_simultanees 20;
    limit_conn_status 429;
    limit_req_status 429;
FIN
)"
    commentaire="$(cat <<'FIN'
    # Lien reçu par e-mail pour choisir son mot de passe : le jeton de l'adresse ouvre le compte, il n'est donc écrit
    # ni dans le journal d'accès ni dans celui des erreurs (les refus de limitation citeraient l'adresse).
FIN
)"
    resultat="$(printf '%s\n' "$contenu" | ZONES="$zones" SERVEUR="$serveur" COMMENTAIRE="$commentaire" \
        AJ_ZONES="$(grep -q 'zone=seniors_site:' <<< "$contenu" || echo 1)" \
        AJ_SERVEUR="$(grep -q 'limit_conn seniors_simultanees' <<< "$contenu" || echo 1)" \
        AJ_PAGES="$(grep -q 'limit_req zone=seniors_site ' <<< "$contenu" || echo 1)" \
        AJ_MDP="$(grep -q 'location ^~ /connexion/mot-de-passe/' <<< "$contenu" || echo 1)" awk '
        BEGIN { z = ENVIRON["AJ_ZONES"]; sv = ENVIRON["AJ_SERVEUR"]; pg = ENVIRON["AJ_PAGES"]; md = ENVIRON["AJ_MDP"] }
        cnx {
            tampon = tampon $0 "\n"
            if ($0 ~ /^    \}$/) {
                printf "%s\n    location ^~ /connexion/mot-de-passe/ {\n        access_log off;\n", ENVIRON["COMMENTAIRE"]
                printf "        error_log /var/log/nginx/seniors/seniors-error.log crit;\n%s    }\n\n%s", corps, tampon
                cnx = 0; md = 0
            } else {
                corps = corps $0 "\n"
            }
            next
        }
        z && /^server \{$/ { print ENVIRON["ZONES"]; print ""; z = 0 }
        md && /^    location \/connexion\/ \{$/ { cnx = 1; tampon = $0 "\n"; corps = ""; next }
        # Juste avant client_max_body_size (bloc principal) : le bloc du port 80 a aussi son « server_tokens off ».
        sv && /^    client_max_body_size / { print ENVIRON["SERVEUR"]; sv = 0 }
        { print }
        pg && /^    location \/ \{$/ { print "        limit_req zone=seniors_site burst=20 nodelay;" }
        END { if (cnx) printf "%s", tampon }' | sed -E \
        -e "s/(zone=seniors_site:10m rate=)[0-9]+r\/s;/\1${requetes}r\/s;/" \
        -e "s/(limit_req zone=seniors_site burst=)[0-9]+ /\1$((requetes * 2)) /" \
        -e "s/(limit_conn seniors_simultanees )[0-9]+;/\1${connexions};/")"
    grep -q 'zone=seniors_site:' <<< "$resultat" || manque+=("zone de débit")
    grep -q 'limit_req zone=seniors_site ' <<< "$resultat" || manque+=("débit des pages")
    grep -q 'limit_conn seniors_simultanees ' <<< "$resultat" || manque+=("connexions simultanées")
    grep -q 'location ^~ /connexion/mot-de-passe/' <<< "$resultat" || manque+=("lien de mot de passe hors journal")
    if [[ ${#manque[@]} -gt 0 ]]; then
        attention "Site nginx modifié à la main : protections non ajoutées (${manque[*]}). Les ajouter d'après" \
            "le modèle deploy/nginx/ de cette version."
        printf '%s\n' "$contenu"
        return 1
    fi
    printf '%s\n' "$resultat"
}

durcir_site_nginx() {
    # durcir_site_nginx : recopie le site nginx lu sur l'entrée, en y ajoutant ce qui lui manque des protections de la
    # version 1.13.1 (chacune à part, sans rien changer d'autre) :
    #   - délais courts pour recevoir la demande du visiteur (client_header_timeout, client_body_timeout : 15 s) ;
    #   - version de nginx cachée aussi sur le port 80 (« server_tokens off » du bloc qui renvoie vers HTTPS) ;
    #   - en-tête X-Forwarded-Proto plus envoyé en double (/etc/nginx/proxy_params l'envoie déjà) ;
    #   - sans relais de la DSI (même joint en HTTPS, il revient au relais et à l'application) : en-tête HSTS sur les
    #     réponses que nginx sert seul (fichiers statiques, refus), à la durée de SENIORS_HSTS_SECONDS (1 an par
    #     défaut ; 0 : pas d'en-tête), jamais en double avec l'application.
    # Un ajout qui ne trouve pas sa place (site modifié à la main) est signalé ; le reste est fait.
    local contenu resultat hsts manque=()
    contenu="$(cat)"
    hsts="${SENIORS_HSTS_SECONDS:-}"
    if [[ -z "$hsts" && -r "$SENIORS_ENV_FICHIER" ]]; then
        hsts="$(sed -n 's/^SENIORS_HSTS_SECONDS=[[:space:]]*["'\'']\{0,1\}\([0-9]*\)["'\'']\{0,1\}[[:space:]]*$/\1/p' \
            "$SENIORS_ENV_FICHIER" | head -n 1)"
    fi
    [[ "$hsts" =~ ^[0-9]{1,10}$ ]] || hsts=31536000
    if (( 10#$hsts > 0 )); then hsts="\"max-age=$((10#$hsts))\""; else hsts='""'; fi
    resultat="$(printf '%s\n' "$contenu" | \
        AJ_DELAIS="$(grep -q 'client_header_timeout' <<< "$contenu" || echo 1)" \
        AJ_HSTS="$(grep -q 'listen 443' <<< "$contenu" && grep -q '^log_format seniors ' <<< "$contenu" \
            && ! grep -qE 'seniors_hsts|set_real_ip_from|seniors_depuis_relais' <<< "$contenu" && echo 1)" awk '
        BEGIN { dl = ENVIRON["AJ_DELAIS"]; hs = ENVIRON["AJ_HSTS"] }
        /^server \{$/ {
            jetons = 0
        }
        /^    server_tokens off;$/ { jetons = 1 }
        /^    location \/\.well-known\/acme-challenge\// && !jetons { print "    server_tokens off;"; jetons = 1 }
        /^        proxy_set_header X-Forwarded-Proto \$scheme;$/ && precedente ~ /include \/etc\/nginx\/proxy_params;/ {
            next
        }
        hs && /^    # L.en-tête HSTS et la politique de sécurité du contenu sont posés par l.application\.$/ {
            print "    # L'\''en-tête HSTS et la politique de sécurité du contenu sont posés par l'\''application ; nginx ajoute le premier"
            print "    # seulement à ses propres réponses (voir « map » plus haut)."
            next
        }
        { print; precedente = $0 }
        hs && /^log_format seniors / {
            print ""
            print "# En-tête HSTS des réponses que nginx sert seul (fichiers statiques, refus « 429 », page d'\''erreur si l'\''application"
            print "# ne répond pas). Les pages de l'\''application ont déjà le leur : rien n'\''est ajouté en double."
            print "map $upstream_http_strict_transport_security $seniors_hsts {"
            print "    \"\" \"max-age=31536000\";"
            print "    default \"\";"
            print "}"
        }
        dl && /^    client_max_body_size / {
            print "    # Délais courts pour recevoir la demande du visiteur (en-têtes, puis contenu) : une connexion lente exprès ne"
            print "    # garde pas longtemps une place (60 s par défaut)."
            print "    client_header_timeout 15s;"
            print "    client_body_timeout 15s;"
        }
        hs && /^    ssl_session_tickets off;$/ { print "    add_header Strict-Transport-Security $seniors_hsts always;" }
        hs && /^        add_header X-Content-Type-Options nosniff always;$/ {
            print "        add_header Strict-Transport-Security $seniors_hsts always;"
        }' | sed -E "s/^(    \"\" )\"max-age=[0-9]+\";$|^(    \"\" )\"\";$/\1\2${hsts};/")"
    grep -q 'client_header_timeout' <<< "$resultat" || manque+=("délais de réception")
    if grep -q 'listen 443' <<< "$resultat" && ! grep -qE 'set_real_ip_from|seniors_depuis_relais' <<< "$resultat"; then
        [[ "$(grep -c 'Strict-Transport-Security .seniors_hsts' <<< "$resultat")" -ge 2 ]] || manque+=("HSTS de nginx")
    fi
    if [[ ${#manque[@]} -gt 0 ]]; then
        attention "Site nginx modifié à la main : protections non ajoutées (${manque[*]}). Les ajouter d'après" \
            "le modèle deploy/nginx/ de cette version."
    fi
    printf '%s\n' "$resultat"
}

SENIORS_NOMS_INCONNUS="/etc/nginx/sites-available/seniors-noms-inconnus"

autre_serveur_par_defaut() {
    # autre_serveur_par_defaut : premier site actif de nginx, autre que celui des noms inconnus d'Activités Seniors et
    # le site par défaut livré par Debian, qui se déclare serveur par défaut (« default_server »), ou rien.
    local fichier
    for fichier in /etc/nginx/sites-enabled/* /etc/nginx/conf.d/*.conf; do
        [[ -e "$fichier" ]] || continue
        [[ "$(readlink -f "$fichier")" == "$SENIORS_NOMS_INCONNUS" ]] && continue
        [[ "$(readlink -f "$fichier")" == /etc/nginx/sites-available/default ]] && continue
        # Serveur par défaut sur le port 80 ou 443 (ceux d'Activités Seniors) ; un autre port ne compte pas.
        if grep -qE '^[^#]*listen[[:space:]]+([^;[:space:]]*:)?(80|443)[[:space:];][^#]*default_server' "$fichier"; then
            printf '%s\n' "$fichier"
            return 0
        fi
    done
}

installer_noms_inconnus() {
    # installer_noms_inconnus MODÈLE [RELAIS] : serveur par défaut de nginx qui refuse les visites sans le nom du site
    # (deploy/nginx/seniors-noms-inconnus.conf ; lignes du port 443 retirées derrière le relais de la DSI). Il
    # remplace le site par défaut de Debian ; rien n'est fait si un autre site joue déjà ce rôle (Rendevo…). Retiré
    # si nginx le refuse. nginx est rechargé s'il tourne et que quelque chose a changé.
    local modele="$1" relais="${2:-}" lien=/etc/nginx/sites-enabled/seniors-noms-inconnus autre provisoire
    local defaut_retire=0
    autre="$(autre_serveur_par_defaut)"
    if [[ -n "$autre" ]]; then
        if [[ -e "$lien" ]]; then
            rm -f "$lien"
            attention "Serveur des noms inconnus d'Activités Seniors retiré : $autre joue déjà ce rôle."
        else
            info "Visites sans le nom du site : laissées à $autre (serveur par défaut d'un autre site)."
            return 0
        fi
    else
        provisoire="$(mktemp)"
        if [[ -n "$relais" ]]; then
            grep -v '# @HTTPS@' "$modele" > "$provisoire"
        else
            sed 's/  # @HTTPS@$//' "$modele" > "$provisoire"
        fi
        [[ -e /proc/net/if_inet6 ]] || sed -i '/listen \[::\]/d' "$provisoire"
        if [[ -e "$lien" ]] && cmp -s "$provisoire" "$SENIORS_NOMS_INCONNUS"; then
            rm -f "$provisoire"
            return 0
        fi
        install -m 644 "$provisoire" "$SENIORS_NOMS_INCONNUS"
        rm -f "$provisoire"
        ln -sfn "$SENIORS_NOMS_INCONNUS" "$lien"
        if [[ -L /etc/nginx/sites-enabled/default \
            && "$(readlink -f /etc/nginx/sites-enabled/default)" == /etc/nginx/sites-available/default ]]; then
            rm -f /etc/nginx/sites-enabled/default
            defaut_retire=1
        fi
        if ! nginx -t >/dev/null 2>&1; then
            # Est-ce lui que nginx refuse ? Essai sans lui : si nginx accepte alors, il est retiré.
            rm -f "$lien"
            if nginx -t >/dev/null 2>&1; then
                if [[ "$defaut_retire" == "1" ]]; then
                    ln -s /etc/nginx/sites-available/default /etc/nginx/sites-enabled/default
                fi
                attention "nginx refuse le serveur des noms inconnus : retiré (« nginx -t » pour voir pourquoi)."
                return 1
            fi
            # nginx refuse autre chose (certificat pas encore déposé…) : il reste en place.
            ln -sfn "$SENIORS_NOMS_INCONNUS" "$lien"
            return 0
        fi
        ok "Visites sans le nom du site refusées (serveur par défaut de nginx ; site par défaut de Debian désactivé)."
    fi
    if [[ -d /run/systemd/system ]] && systemctl is-active --quiet nginx && nginx -t >/dev/null 2>&1; then
        systemctl reload nginx
    fi
}

mettre_a_jour_site_nginx() {
    # mettre_a_jour_site_nginx : protections de limites_nginx ajoutées au site nginx en place (installé par une
    # version d'avant 1.5.2), limites réglées aux valeurs de seniors.env, journaux du site dans leur propre dossier
    # (/var/log/nginx/seniors) ; le reste du site ne change pas (relais de
    # la DSI, nom, réglages faits à la main). Ancien site gardé à côté ; remis si nginx refuse le nouveau.
    local site=/etc/nginx/sites-available/seniors provisoire ancien
    [[ -f "$site" ]] || return 0
    local statut=0
    provisoire="$(mktemp)"
    # Une protection qui ne trouve pas sa place (site modifié à la main) n'empêche pas d'ajouter les autres :
    # limites_nginx recopie alors le site tel quel, durcir_site_nginx fait sa part.
    limites_nginx < "$site" > "$provisoire.limites" || statut=1
    durcir_site_nginx < "$provisoire.limites" | journaux_du_site_a_part > "$provisoire"
    rm -f "$provisoire.limites"
    # Journaux du site dans leur propre dossier (rotation : installer_regles_journaux) : il doit exister avant « nginx -t ».
    install -d -m 0750 "$SENIORS_JOURNAUX_SITE"
    if cmp -s "$provisoire" "$site"; then
        rm -f "$provisoire"
        return "$statut"
    fi
    ancien="$site.ancien-$(date +%Y%m%d-%H%M%S)"
    cp -p "$site" "$ancien"
    install -m 644 "$provisoire" "$site"
    rm -f "$provisoire"
    if nginx -t >/dev/null 2>&1; then
        if systemctl is-active --quiet nginx; then
            systemctl reload nginx
        fi
        ranger_anciens_journaux_du_site "" || attention "Anciens journaux du site non rangés dans $SENIORS_JOURNAUX_SITE."
        ok "Site nginx à jour (protections de cette version ajoutées) ; ancien site : $ancien"
        return "$statut"
    fi
    install -m 644 "$ancien" "$site"
    attention "nginx refuse le site mis à jour : site d'avant remis. Voir « nginx -t »."
    return 1
}

relais_du_site() {
    # relais_du_site FICHIER : adresses du relais déclarées dans le site nginx FICHIER (en général
    # $SENIORS_SITE_NGINX : lignes set_real_ip_from), séparées par des virgules ; rien si le site gère lui-même HTTPS
    # pour les visiteurs (seniors.conf) ou s'il n'est pas installé.
    local site="$1" adresses
    [[ -r "$site" ]] || return 0
    adresses="$(sed -n 's/^[[:space:]]*set_real_ip_from[[:space:]]\{1,\}\([^;[:space:]]\{1,\}\)[[:space:]]*;.*/\1/p' \
        "$site" | paste -sd, -)"
    [[ -z "$adresses" ]] || printf '%s\n' "$adresses"
}

liaison_du_site() {
    # liaison_du_site FICHIER : derrière le relais, comment le relais joint ce serveur : « https » (nginx écoute en 443
    # avec un certificat) ou « http » (port 80). N'a de sens que si relais_du_site n'est pas vide.
    if [[ -r "$1" ]] && grep -qE '^[[:space:]]*listen[[:space:]]+([^;]*:)?443[[:space:]]+ssl' "$1"; then
        echo https
    else
        echo http
    fi
}

site_filtre_le_relais() {
    # site_filtre_le_relais FICHIER : vrai si le site nginx du mode relais ne sert que le relais et ce serveur (un site
    # écrit par une version plus ancienne servait toute machine du réseau).
    # shellcheck disable=SC2016  # « $seniors_depuis_relais » : texte cherché dans le site, pas une variable du script
    [[ -r "$1" ]] && grep -qE '^[[:space:]]*if \(\$seniors_depuis_relais = 0\)' "$1"
}

site_a_jour() {
    # site_a_jour FICHIER : vrai si le site nginx en place a les protections de cette version qu'une mise à jour
    # n'ajoute pas d'elle-même : liens personnels jamais écrits dans le journal d'accès (même refusés) ; limite des
    # connexions comptée sur les seuls envois du formulaire ; derrière le relais, seuls le relais et ce serveur servis.
    # Sinon, il est à récrire (./deploy/regler-ouverture.sh).
    [[ -r "$1" ]] || return 1
    # shellcheck disable=SC2016  # « $seniors_journal » : texte cherché dans le site, pas une variable du script
    grep -qF 'if=$seniors_journal;' "$1" || return 1
    # shellcheck disable=SC2016
    grep -qF 'limit_req_zone $seniors_essai_connexion ' "$1" || return 1
    [[ -z "$(relais_du_site "$1")" ]] || site_filtre_le_relais "$1"
}

proposer_ouverture() {
    # proposer_ouverture : après une mise à jour, site nginx d'une version plus ancienne : propose de le récrire tout de
    # suite (deploy/regler-ouverture.sh de la version en service). Jamais sans clavier ni avec --oui. Faux s'il reste à
    # récrire.
    [[ -e "$SENIORS_SITE_NGINX" ]] || return 0
    site_a_jour "$SENIORS_SITE_NGINX" && return 0
    local relais reponse=""
    relais="$(relais_du_site "$SENIORS_SITE_NGINX")"
    if [[ -t 0 && "${OUI:-0}" != "1" ]]; then
        printf '\n' >&2
        info "Dernière étape : l'entrée du serveur (site nginx)."
        printf '    %s\n' "Le site nginx vient d'une version plus ancienne : ses nouvelles protections attendent." \
            "Les réponses actuelles sont proposées entre crochets : Entrée les garde ; à la fin, « o » applique." >&2
        [[ -z "$relais" ]] || printf '    %s\n' "Ensuite, le site ne répondra plus qu'au relais ($relais)." >&2
        read -r -p "  Régler l'entrée du serveur maintenant ? [O/n] " reponse || reponse=n
        if [[ ! "$reponse" =~ ^[nN] ]]; then
            "$SENIORS_COURANTE/deploy/regler-ouverture.sh" || attention "Réglage de l'entrée du serveur interrompu."
            site_a_jour "$SENIORS_SITE_NGINX" && return 0
        fi
    fi
    attention "RESTE À FAIRE : l'entrée du serveur (site nginx d'une version précédente$([[ -n "$relais" ]] \
        && echo " ; il répond encore à toute machine du réseau")). Commande à lancer (en root) :" \
        "/opt/seniors/current/deploy/regler-ouverture.sh"
    return 1
}

liaison_valide() { [[ "$1" == https || "$1" == http ]]; }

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
    # afficher_infos_relais NOM RELAIS [LIAISON] : ce que la personne qui gère le relais de la DSI (Nginx Proxy
    # Manager) doit renseigner pour publier le site. RELAIS vide : nginx de ce serveur gère lui-même le certificat
    # (https / 443). LIAISON, derrière le relais : https (défaut, recommandé) ou http.
    local nom="$1" relais="$2" liaison="${3:-https}" adresses schema=https port=443
    adresses="$(adresses_ipv4_internes)"
    if [[ -n "$relais" && "$liaison" == http ]]; then schema=http; port=80; fi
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
        echo "  (Ce serveur ne sert que le relais : toute autre machine du réseau reçoit un refus.)"
        if [[ "$liaison" == https ]]; then
            echo "  Liaison chiffrée : ce serveur a son propre certificat interne (le relais n'a pas à le vérifier)."
        else
            echo "  Liaison EN CLAIR (HTTP) : mots de passe et données des participants passent en clair entre le"
            echo "  relais et ce serveur. Seulement si ce serveur et le relais sont sur un réseau dédié, isolé des"
            echo "  postes (à écrire dans le dossier d'exploitation). Recommandé : la liaison en HTTPS"
            echo "  (./deploy/regler-ouverture.sh)."
        fi
        echo "  Accès (Access List) : « Publicly Accessible »."
        echo "  À cocher : « Block Common Exploits » ; onglet SSL : le certificat du site et « Force SSL »."
        echo "  À NE PAS cocher : « Cache Assets », « Websockets Support » ; onglet SSL : « HSTS Enabled »"
        echo "  (ce serveur gère déjà la mise en cache de ses fichiers, et l'application pose déjà HSTS)."
        echo "  Onglet « Advanced » : coller les lignes ci-dessous, pour que le journal du relais ne garde pas les"
        echo "  liens personnels (annulation, pointage, choix du mot de passe) :"
        bloc_journal_relais | sed 's/^/      /'
        echo "  Pare-feu : le port $port de ce serveur doit être joignable SEULEMENT depuis le relais (pare-feu local"
        echo "  proposé par ./deploy/regler-ouverture.sh)."
    else
        echo "  Ce serveur gère lui-même son certificat HTTPS : aucun relais n'y est déclaré. Placé derrière un relais"
        echo "  sans le déclarer, il ne connaîtrait pas l'adresse réelle des visiteurs : dans ce cas, relancer"
        echo "  ./deploy/regler-ouverture.sh avec l'adresse du relais (docs/exploitation/installation.md)."
    fi
}

bloc_journal_relais() {
    # Lignes à coller dans l'onglet « Advanced » de Nginx Proxy Manager : les liens personnels passent au serveur
    # comme le reste, mais ne sont pas écrits dans le journal d'accès du relais. Mêmes chemins que les emplacements
    # sans journal de deploy/nginx/*.conf.
    cat <<'BLOC'
location ~ ^/(annuler|pointage|connexion/mot-de-passe)/ {
    access_log off;
    error_log /data/logs/fallback_error.log crit;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_pass $forward_scheme://$server:$port$request_uri;
}
BLOC
}

# =============================================================================
# Pare-feu local de ce serveur (nftables, facultatif) : proposé par ./deploy/regler-ouverture.sh, qui ne le garde
# qu'après confirmation (retiré automatiquement au bout de 3 minutes sinon). Tout ce qui arrive est refusé, sauf :
# SSH depuis le réseau d'administration ; sans relais, 80 et 443 pour tous ; derrière le relais, le seul port qu'il
# utilise (443 en HTTPS, 80 en HTTP), depuis le relais seulement. Règles dans une table à part (inet seniors_parefeu) :
# celles de la DSI ne sont pas touchées. Rechargé au démarrage par seniors-parefeu.service.
# =============================================================================
SENIORS_PAREFEU_TABLE="seniors_parefeu"
SENIORS_PAREFEU_FICHIER="${SENIORS_PAREFEU_FICHIER:-$SENIORS_CONFIG_DIR/parefeu.nft}"

reseaux_valides() {
    # reseaux_valides TEXTE : une ou plusieurs adresses ou réseaux (10.1.0.0/16, 192.0.2.5, 2001:db8::/48), séparés
    # par des virgules. Ni « tout le monde » (0.0.0.0/0, ::/0), ni la machine elle-même (127.x, ::1).
    local texte="${1//[[:space:]]/}"
    [[ -n "$texte" && "$texte" =~ ^[0-9a-fA-F.:/,]+$ ]] || return 1
    python3 -I -c '
import ipaddress, sys
for morceau in sys.argv[1].split(","):
    reseau = ipaddress.ip_network(morceau, strict=False)
    if reseau.prefixlen == 0 or reseau.is_loopback or reseau.is_unspecified:
        raise SystemExit(1)
' "$texte" 2>/dev/null
}

normaliser_reseaux() {
    # normaliser_reseaux TEXTE : les réseaux écrits comme nftables les attend (10.1.2.0/24 pour 10.1.2.3/24), sans
    # espaces, séparés par des virgules.
    python3 -I -c '
import ipaddress, sys
print(",".join(str(ipaddress.ip_network(m, strict=False)) for m in sys.argv[1].replace(" ", "").split(",") if m))
' "$1"
}

adresse_dans_reseaux() {
    # adresse_dans_reseaux ADRESSE RÉSEAUX : vrai si ADRESSE fait partie d'un des RÉSEAUX (séparés par des virgules).
    python3 -I -c '
import ipaddress, sys
adresse = ipaddress.ip_address(sys.argv[1].split("%")[0])
if getattr(adresse, "ipv4_mapped", None):
    adresse = adresse.ipv4_mapped
reseaux = [ipaddress.ip_network(r, strict=False) for r in sys.argv[2].replace(" ", "").split(",") if r]
raise SystemExit(0 if any(adresse in r for r in reseaux) else 1)
' "$1" "$2" 2>/dev/null
}

ports_valides() {
    # ports_valides TEXTE : vide, ou des numéros de port (1 à 65535) séparés par des virgules.
    local texte="${1//[[:space:]]/}" port
    [[ -z "$texte" ]] && return 0
    [[ "$texte" =~ ^[0-9]{1,5}(,[0-9]{1,5})*$ ]] || return 1
    for port in ${texte//,/ }; do
        (( 10#$port >= 1 && 10#$port <= 65535 )) || return 1
    done
}

_regle_depuis() {
    # _regle_depuis LISTE PORTS COMMENTAIRE : règles nft « accepter PORTS (tcp) depuis LISTE », une par famille
    # d'adresses (IPv4, IPv6). LISTE et PORTS : séparés par des virgules.
    local morceau v4="" v6="" ports="${2//,/, }"
    for morceau in ${1//,/ }; do
        if [[ "$morceau" == *:* ]]; then v6+="${v6:+, }$morceau"; else v4+="${v4:+, }$morceau"; fi
    done
    [[ -z "$v4" ]] || printf '        ip saddr { %s } tcp dport { %s } accept comment "%s"\n' "$v4" "$ports" "$3"
    [[ -z "$v6" ]] || printf '        ip6 saddr { %s } tcp dport { %s } accept comment "%s"\n' "$v6" "$ports" "$3"
}

regles_parefeu() {
    # regles_parefeu MODE RELAIS ADMINISTRATION [PORTS_SSH] [AUTRES_PORTS] : règles nftables à charger (nft -f).
    # MODE : direct (pas de relais), https ou http (liaison avec le relais). RELAIS, ADMINISTRATION, PORTS_SSH (22 par
    # défaut), AUTRES_PORTS : listes séparées par des virgules. Les réglages sont aussi écrits en tête (lignes « # @… »)
    # pour être relus (reglage_parefeu).
    local mode="$1" relais="${2//[[:space:]]/}" admin="${3//[[:space:]]/}" ssh="${4:-22}" autres="${5:-}"
    ssh="${ssh//[[:space:]]/}"
    autres="${autres//[[:space:]]/}"
    cat <<FIN
# Activités Seniors — pare-feu local de ce serveur, écrit par ./deploy/regler-ouverture.sh : relancer ce script
# pour le changer (ne pas modifier ce fichier à la main). Chargé au démarrage par seniors-parefeu.service.
# Tout ce qui arrive est refusé, sauf ce qui est accepté ci-dessous. Les règles de la DSI ne sont pas touchées.
# @MODE=$mode
# @RELAIS=$relais
# @ADMINISTRATION=$admin
# @SSH=$ssh
# @AUTRES_PORTS=$autres
table inet $SENIORS_PAREFEU_TABLE
delete table inet $SENIORS_PAREFEU_TABLE
table inet $SENIORS_PAREFEU_TABLE {
    chain entree {
        type filter hook input priority filter; policy drop;
        ct state established,related accept
        ct state invalid drop
        iif "lo" accept
        meta l4proto { icmp, ipv6-icmp } accept
        udp sport 67 udp dport 68 accept comment "adresse donnée par le réseau (DHCP)"
        udp sport 547 udp dport 546 accept comment "adresse donnée par le réseau (DHCPv6)"
FIN
    _regle_depuis "$admin" "$ssh" "SSH, depuis le réseau d'administration"
    case "$mode" in
        direct) printf '        tcp dport { 80, 443 } accept comment "site, pour tous"\n' ;;
        https) _regle_depuis "$relais" 443 "site, depuis le relais seulement" ;;
        http) _regle_depuis "$relais" 80 "site, depuis le relais seulement" ;;
    esac
    [[ -z "$autres" ]] || _regle_depuis "$admin" "$autres" "autres services, depuis le réseau d'administration"
    printf '    }\n}\n'
}

reglage_parefeu() {
    # reglage_parefeu NOM [FICHIER] : valeur d'un réglage (MODE, RELAIS, ADMINISTRATION, SSH, AUTRES_PORTS) écrit en
    # tête du pare-feu en place ; rien s'il n'y en a pas.
    local fichier="${2:-$SENIORS_PAREFEU_FICHIER}"
    [[ -r "$fichier" ]] || return 0
    sed -n "s/^# @$1=//p" "$fichier" | head -n 1
}

mode_parefeu() {
    # mode_parefeu RELAIS LIAISON : « direct » sans relais, sinon la liaison avec le relais (https ou http).
    if [[ -z "$1" ]]; then echo direct; else echo "${2:-https}"; fi
}

ports_ssh() {
    # Ports d'écoute du serveur SSH, séparés par des virgules (22 si on ne peut pas le savoir).
    local ports
    ports="$(sshd -T 2>/dev/null | awk '$1 == "port" { print $2 }' | sort -un | paste -sd, -)"
    echo "${ports:-22}"
}

filtrer_pairs() {
    # Lit la sortie de « ss -Htn » et écrit, une par ligne, l'adresse des machines d'en face (sans le port).
    awk '{ print $NF }' | sed -E 's/^\[?([^]]*)\]?:[0-9]+$/\1/; s/^::ffff://' | sort -u
}

connexions_ssh() {
    # connexions_ssh PORTS : adresses des postes connectés en ce moment par SSH (une par ligne).
    local port filtre=""
    for port in ${1//,/ }; do filtre+="${filtre:+ or }sport = :$port"; done
    ss -Htn state established "( $filtre )" 2>/dev/null | filtrer_pairs
}

ports_a_fermer() {
    # ports_a_fermer PORTS_SSH [AUTRES_PORTS] : lit la sortie de « ss -Hltn » et écrit (séparés par des virgules) les
    # ports où un service écoute sur le réseau (pas seulement sur la machine elle-même), hors SSH, site (80, 443) et
    # AUTRES_PORTS : ceux que le pare-feu fermerait.
    awk -v gardes=",${1},80,443,${2:-}," '{
        local = $4; port = local; sub(/.*:/, "", port); adresse = substr(local, 1, length(local) - length(port) - 1)
        gsub(/[][]/, "", adresse); sub(/%.*/, "", adresse)
        if (adresse ~ /^127\./ || adresse == "::1") next
        if (index(gardes, "," port ",")) next
        print port
    }' | sort -un | paste -sd, -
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
    # uri_annuaire SERVEUR PORT [SECOURS] [LDAP] : valeur de SENIORS_LDAP_URI, une adresse par serveur,
    # séparées par une espace (ldaps://dc01.ville.local:636 ldaps://dc02.ville.local:636). SECOURS : nom du serveur de
    # secours, suivi de « :port » s'il n'écoute pas sur le même port que le premier. LDAP=oui (StartTLS,
    # SENIORS_LDAP_TLS=starttls, ou liaison en clair décidée par la DSI, SENIORS_LDAP_TLS=non) : adresses ldap://, port
    # 389 par défaut.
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

date_fin_en_clair_valide() {
    # date_fin_en_clair_valide TEXTE : date AAAA-MM-JJ entre aujourd'hui et 92 jours plus tard (fin de la liaison en
    # clair avec l'annuaire, AUT-07 ; même règle que accounts/directory.py).
    local fin
    [[ "$1" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || return 1
    fin="$(date -d "$1" +%F 2>/dev/null)" && [[ "$fin" == "$1" ]] || return 1
    [[ ! "$fin" < "$(date +%F)" && ! "$fin" > "$(date -d '+92 days' +%F)" ]]
}

jour_francais() {
    # jour_francais AAAA-MM-JJ : JJ/MM/AAAA.
    printf '%s\n' "${1:8:2}/${1:5:2}/${1:0:4}"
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

ecrire_correctifs_automatiques() {
    # Correctifs de sécurité de Debian installés tout seuls chaque jour (paquet unattended-upgrades, réglages de Debian
    # dans 50unattended-upgrades), puis services concernés redémarrés sans question (needrestart). $1 : script qui
    # écrit ces réglages (rappelé en commentaire). Les paquets unattended-upgrades et needrestart sont déjà installés.
    # Mêmes réglages que scripts/mettre-a-jour-systeme.sh, qui garde sa propre copie : installé dans /usr/local/bin,
    # il peut tourner avec la bibliothèque d'une version précédente (retour arrière d'une mise à jour).
    local origine="$1"
    cat >"$SENIORS_APT_AUTO" <<FIN
// Activités Seniors ($origine) : chaque jour, Debian rafraîchit la liste des mises à jour et
// installe tout seul ses correctifs (paquet unattended-upgrades, réglages de Debian dans 50unattended-upgrades).
APT::Periodic::Enable "1";
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
FIN
    chmod 644 "$SENIORS_APT_AUTO"
    install -d -m 755 "$(dirname "$SENIORS_NEEDRESTART")"
    cat >"$SENIORS_NEEDRESTART" <<FIN
# Activités Seniors ($origine) : après chaque mise à jour, automatique ou non, redémarrer sans
# question les services qui utilisent encore une ancienne bibliothèque. Sinon, la faille corrigée resterait active
# jusqu'au prochain redémarrage du serveur.
\$nrconf{restart} = 'a';
FIN
    chmod 644 "$SENIORS_NEEDRESTART"
}

activer_taches_apt() {
    # Tâches quotidiennes de Debian qui rafraîchissent la liste des mises à jour et installent les correctifs.
    [[ -d /run/systemd/system ]] || return 0
    systemctl enable --now apt-daily.timer apt-daily-upgrade.timer >/dev/null 2>&1
}

# --- Adresses jointes par l'application (facultatif : ./deploy/regler-systeme.sh --filtrer-sorties) ---------------
# systemd ne laisse alors l'application joindre que le serveur lui-même, le relais d'envoi des e-mails, les serveurs
# de l'annuaire et les serveurs de noms (IPAddressDeny=any, IPAddressAllow=…). Impossible avec la connexion par le
# compte Microsoft, dont les adresses changent sans cesse. Réglages propres au serveur : fichiers à part
# (« drop-in » systemd), jamais dans les unités livrées.
SENIORS_SYSTEMD_DIR="${SENIORS_SYSTEMD_DIR:-/etc/systemd/system}"
SENIORS_RESOLV="${SENIORS_RESOLV:-/etc/resolv.conf}"
SENIORS_UNITES_APPLI=(seniors.service seniors-emails.service seniors-quotidien.service)
SENIORS_FILTRE_SORTIES="seniors-sorties.conf"

filtrage_sorties_actif() { [[ -f "$SENIORS_SYSTEMD_DIR/seniors.service.d/$SENIORS_FILTRE_SORTIES" ]]; }

connexion_microsoft_reglee() {
    # connexion_microsoft_reglee FICHIER_ENV : vrai si la connexion par le compte Microsoft est réglée.
    [[ -n "$(valeur_dans "$1" SENIORS_OIDC_CLIENT_ID)" ]]
}

hotes_sorties_application() {
    # hotes_sorties_application FICHIER_ENV : noms (ou adresses) du relais d'envoi des e-mails et des serveurs de
    # l'annuaire, un par ligne.
    local uri hote
    hote="$(valeur_dans "$1" SENIORS_SMTP_HOST)"
    if [[ -n "$hote" ]]; then printf '%s\n' "$hote"; fi
    # Serveurs séparés par des espaces ou des virgules, comme les lit l'application (accounts/directory.py).
    for uri in $(valeur_dans "$1" SENIORS_LDAP_URI | tr ',' ' '); do
        hote="${uri#*://}"
        hote="${hote%%/*}"
        if [[ "$hote" == \[* ]]; then hote="${hote#[}"; hote="${hote%%]*}"; else hote="${hote%%:*}"; fi
        if [[ -n "$hote" ]]; then printf '%s\n' "$hote"; fi
    done
}

ecrire_filtrage_sorties() {
    # ecrire_filtrage_sorties FICHIER_ENV ORIGINE : écrit (ou met à jour) le filtrage des adresses jointes par
    # l'application. Faux, sans rien écrire, si un nom ne se traduit pas en adresse (le filtrer bloquerait les envois).
    local env="$1" origine="$2" hote trouvees unite dossier
    local -a hotes=() permises=()
    mapfile -t hotes < <(hotes_sorties_application "$env")
    for hote in "${hotes[@]}"; do
        if [[ "$hote" == *:* || "$hote" =~ ^[0-9]+(\.[0-9]+){3}$ ]]; then
            trouvees="$hote"  # déjà une adresse IP
        else
            trouvees="$(getent ahosts "$hote" | awk '{ print $1 }' | sort -u)" || true
        fi
        if [[ -z "$trouvees" ]]; then
            attention "Adresse de « $hote » introuvable : filtrage des sorties non écrit."
            return 1
        fi
        mapfile -t -O "${#permises[@]}" permises <<< "$trouvees"
    done
    # Serveurs de noms (sans la zone d'une adresse locale au lien, « fe80::1%eth0 », que systemd n'accepte pas).
    mapfile -t -O "${#permises[@]}" permises < <(awk '$1 == "nameserver" { sub(/%.*/, "", $2); print $2 }' \
        "$SENIORS_RESOLV" 2>/dev/null)
    mapfile -t permises < <(printf '%s\n' "${permises[@]}" | grep -v '^$' | sort -u)
    for unite in "${SENIORS_UNITES_APPLI[@]}"; do
        dossier="$SENIORS_SYSTEMD_DIR/$unite.d"
        install -d -m 755 "$dossier"
        {
            cat <<FIN
# Activités Seniors ($origine) : l'application ne joint que ce serveur, le relais d'envoi des
# e-mails, les serveurs de l'annuaire et les serveurs de noms. Mis à jour par install.sh (--messagerie,
# --annuaire) et ./deploy/regler-systeme.sh ; retiré par ./deploy/regler-systeme.sh --sans-filtrer-sorties.
[Service]
IPAddressDeny=any
IPAddressAllow=localhost
FIN
            if (( ${#permises[@]} )); then printf 'IPAddressAllow=%s\n' "${permises[@]}"; fi
        } > "$dossier/$SENIORS_FILTRE_SORTIES"
        chmod 644 "$dossier/$SENIORS_FILTRE_SORTIES"
    done
}

retirer_filtrage_sorties() {
    local unite
    for unite in "${SENIORS_UNITES_APPLI[@]}"; do
        rm -f "$SENIORS_SYSTEMD_DIR/$unite.d/$SENIORS_FILTRE_SORTIES"
        rmdir "$SENIORS_SYSTEMD_DIR/$unite.d" 2>/dev/null || true
    done
}

rafraichir_filtrage_sorties() {
    # rafraichir_filtrage_sorties ORIGINE : après un changement de messagerie ou d'annuaire, remet le filtrage (s'il
    # est actif) à jour ; le retire si la connexion Microsoft a été réglée entre-temps. Faux s'il n'a pas pu être
    # mis à jour (l'ancien reste alors en place).
    filtrage_sorties_actif || return 0
    local resultat=0
    if connexion_microsoft_reglee "$SENIORS_ENV_FICHIER"; then
        retirer_filtrage_sorties
        attention "Filtrage des adresses jointes par l'application retiré : la connexion Microsoft est réglée."
    else
        ecrire_filtrage_sorties "$SENIORS_ENV_FICHIER" "$1" || resultat=1
    fi
    if [[ -d /run/systemd/system ]]; then systemctl daemon-reload; fi
    return "$resultat"
}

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

# --- Supervision (scripts/etat-supervision.sh) et copie hors du serveur (scripts/copie-hors-serveur.sh) ----------
# État du serveur écrit chaque nuit pour l'outil de supervision de la DSI (aucun secret, aucune donnée de participant).
# shellcheck disable=SC2034  # variables utilisées par les scripts qui chargent ce fichier
SENIORS_ETAT_DIR="/var/lib/seniors"
# shellcheck disable=SC2034
SENIORS_ETAT_FICHIER="$SENIORS_ETAT_DIR/etat-supervision.txt"
# Au-delà, la copie hors du serveur est en retard : alerte.
SENIORS_COPIE_MAX_JOURS=8

# copie_hors_serveur_temoin : fichier qui contient la date de la dernière copie hors du serveur (AAAA-MM-JJ), ou
# « dsi » si la DSI copie elle-même les sauvegardes et /etc/seniors avec ses outils. SENIORS_ESSAI_SAUVEGARDES :
# autre dossier de sauvegardes (essais automatiques).
copie_hors_serveur_temoin() {
    printf '%s' "${SENIORS_ESSAI_SAUVEGARDES:-$SENIORS_SAUVEGARDES}/derniere-copie-hors-serveur"
}

# copie_hors_serveur_etat : l'état en quelques mots ; vrai si la copie est à jour (8 jours au plus, ou DSI).
copie_hors_serveur_etat() {
    local temoin contenu jour depuis
    temoin="$(copie_hors_serveur_temoin)"
    if [[ ! -r "$temoin" ]]; then
        printf 'jamais faite'
        return 1
    fi
    contenu="$(head -n 1 "$temoin")"
    if [[ "$contenu" == dsi* ]]; then
        printf 'assurée par la DSI'
        return 0
    fi
    jour="${contenu%% *}"
    [[ "$jour" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || { printf 'date illisible'; return 1; }
    depuis="$(date -u -d "$jour" +%s 2>/dev/null)" || { printf 'date illisible'; return 1; }
    printf 'dernière le %s' "$(date -u -d "$jour" +%d/%m/%Y)"
    (( ($(date -u +%s) - depuis) / 86400 <= SENIORS_COPIE_MAX_JOURS ))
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

retirer_empreintes_orphelines() {
    # retirer_empreintes_orphelines DOSSIER : supprime les empreintes (seniors-….dump.sha256) dont la copie a été
    # retirée (durée de conservation dépassée).
    local empreinte
    while IFS= read -r -d '' empreinte; do
        [[ -e "${empreinte%.sha256}" ]] || rm -f -- "$empreinte"
    done < <(find "$1" -maxdepth 1 -type f -name 'seniors-*.dump.sha256' -print0 2>/dev/null)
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

# =============================================================================
# Restauration (scripts/restore.sh) : base temporaire, échange des noms, anciennes bases gardées quelques jours.
# =============================================================================

# Commentaire posé sur les bases créées ou mises de côté par une restauration (lu par « restore.sh --nettoyer »).
SENIORS_PREFIXE_MISE_DE_COTE="Activités Seniors : "

pg_admin() {
    # pg_admin ARGUMENTS… : psql en « postgres » sur la base d'administration, arrêt à la première erreur, résultat
    # brut (colonnes séparées par « | »).
    runuser -u postgres -- psql -X -q -tA -F '|' -v ON_ERROR_STOP=1 -d postgres "$@"
}

nom_de_base_valide() {
    # nom_de_base_valide NOM : vrai si NOM peut être écrit entre guillemets dans une commande SQL sans risque.
    [[ "$1" =~ ^[a-z_][a-z0-9_]{0,62}$ ]]
}

nom_de_base_mise_de_cote() {
    # nom_de_base_mise_de_cote NOM : vrai pour une base créée par une restauration (temporaire, ou ancienne base
    # gardée) : seniors_restauration_AAAAMMJJHHMMSS ou seniors_avant_restauration_AAAAMMJJHHMMSS. Jamais la base en
    # service.
    [[ "$1" != "$SENIORS_BASE" && "$1" =~ ^${SENIORS_BASE}_(avant_)?restauration_[0-9]{14}$ ]]
}

bases_mises_de_cote() {
    # bases_mises_de_cote : une ligne « nom|commentaire|taille » par base créée par une restauration.
    pg_admin -c "SELECT d.datname, coalesce(shobj_description(d.oid, 'pg_database'), ''),
        pg_size_pretty(pg_database_size(d.datname)) FROM pg_database d
        WHERE d.datname ~ '^${SENIORS_BASE}_(avant_)?restauration_[0-9]{14}\$' ORDER BY d.datname"
}

empreinte_copie_conforme() {
    # empreinte_copie_conforme COPIE : vrai si l'empreinte SHA-256 de COPIE est celle notée dans COPIE.sha256 (écrite
    # par scripts/backup.sh au moment de la copie ; format de sha256sum).
    local attendue reelle
    attendue="$(head -c 64 -- "$1.sha256" 2>/dev/null)" || return 1
    [[ "$attendue" =~ ^[0-9a-f]{64}$ ]] || return 1
    reelle="$(sha256sum < "$1" | cut -c1-64)" || return 1
    [[ "$attendue" == "$reelle" ]]
}

creer_base_fermee() {
    # creer_base_fermee NOM NOTE : crée une base vide au compte de l'application, fermée à tout autre rôle
    # (REVOKE CONNECT … FROM PUBLIC), avec le commentaire « Activités Seniors : NOTE ».
    nom_de_base_valide "$1" || return 1
    local note="${SENIORS_PREFIXE_MISE_DE_COTE}$2"
    pg_admin -c "CREATE DATABASE \"$1\" OWNER \"$SENIORS_UTILISATEUR\" ENCODING 'UTF8' TEMPLATE template0" >/dev/null \
        && pg_admin -c "REVOKE CONNECT ON DATABASE \"$1\" FROM PUBLIC" >/dev/null \
        && pg_admin -c "COMMENT ON DATABASE \"$1\" IS '${note//\'/\'\'}'" >/dev/null
}

fermer_base_aux_autres_roles() {
    # fermer_base_aux_autres_roles NOM : seul le propriétaire (et les administrateurs de PostgreSQL) peut s'y connecter.
    nom_de_base_valide "$1" || return 1
    pg_admin -c "REVOKE CONNECT ON DATABASE \"$1\" FROM PUBLIC" >/dev/null
}

_base_existe() {
    # _base_existe NOM : écrit 1 si la base existe, rien sinon ; code ≠ 0 si PostgreSQL ne répond pas.
    pg_admin -c "SELECT 1 FROM pg_database WHERE datname = '$1'"
}

_renommer_en_une_fois() {
    # _renommer_en_une_fois BASE_A_LIBERER COMMANDES_SQL… : coupe les connexions à BASE_A_LIBERER puis passe les
    # commandes en une seule transaction (tout ou rien). Jusqu'à 5 essais : une connexion peut se rouvrir entre-temps
    # (contrôle de la nuit).
    local base="$1" essai
    shift
    local -a requetes=()
    local requete
    for requete in "$@"; do requetes+=(-c "$requete"); done
    for essai in 1 2 3 4 5; do
        pg_admin -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$base' \
AND pid <> pg_backend_pid()" >/dev/null || return 1
        if pg_admin -1 "${requetes[@]}" >/dev/null; then
            return 0
        fi
        sleep "$essai"
    done
    return 1
}

echanger_bases() {
    # echanger_bases TEMPORAIRE ANCIENNE : la base TEMPORAIRE (restaurée) prend le nom de la base en service, qui
    # est gardée sous le nom ANCIENNE. En une seule transaction : si quelque chose échoue, rien n'est changé.
    local temporaire="$1" ancienne="$2" existe date_texte
    if ! nom_de_base_valide "$temporaire" || ! nom_de_base_valide "$ancienne"; then return 1; fi
    existe="$(_base_existe "$SENIORS_BASE")" || return 1
    date_texte="$(date +%d/%m/%Y)"
    if [[ "$existe" == "1" ]]; then
        _renommer_en_une_fois "$SENIORS_BASE" \
            "ALTER DATABASE \"$SENIORS_BASE\" RENAME TO \"$ancienne\"" \
            "ALTER DATABASE \"$temporaire\" RENAME TO \"$SENIORS_BASE\"" \
            "COMMENT ON DATABASE \"$SENIORS_BASE\" IS NULL" \
            "COMMENT ON DATABASE \"$ancienne\" IS '${SENIORS_PREFIXE_MISE_DE_COTE}ancienne base mise de côté par la \
restauration du $date_texte'"
    else
        _renommer_en_une_fois "$temporaire" \
            "ALTER DATABASE \"$temporaire\" RENAME TO \"$SENIORS_BASE\"" \
            "COMMENT ON DATABASE \"$SENIORS_BASE\" IS NULL"
    fi
}

remettre_ancienne_base() {
    # remettre_ancienne_base ANCIENNE TEMPORAIRE : retour arrière d'echanger_bases après un échec de la suite
    # (migrations, effacements). L'ancienne base reprend son nom ; la base restaurée reprend le nom TEMPORAIRE et est
    # supprimée (elle peut contenir des personnes qui ont demandé l'effacement ; la copie reste dans les sauvegardes).
    local ancienne="$1" temporaire="$2" existe
    if ! nom_de_base_valide "$ancienne" || ! nom_de_base_valide "$temporaire"; then return 1; fi
    [[ "$(_base_existe "$ancienne")" == "1" ]] || return 1
    existe="$(_base_existe "$SENIORS_BASE")" || return 1
    if [[ "$existe" == "1" ]]; then
        _renommer_en_une_fois "$SENIORS_BASE" \
            "ALTER DATABASE \"$SENIORS_BASE\" RENAME TO \"$temporaire\"" \
            "ALTER DATABASE \"$ancienne\" RENAME TO \"$SENIORS_BASE\"" \
            "COMMENT ON DATABASE \"$SENIORS_BASE\" IS NULL" || return 1
        pg_admin -c "DROP DATABASE IF EXISTS \"$temporaire\" WITH (FORCE)" >/dev/null \
            || attention "Base restaurée « $temporaire » non supprimée : $SENIORS_COURANTE/scripts/restore.sh --nettoyer"
    else
        _renommer_en_une_fois "$ancienne" \
            "ALTER DATABASE \"$ancienne\" RENAME TO \"$SENIORS_BASE\"" \
            "COMMENT ON DATABASE \"$SENIORS_BASE\" IS NULL"
    fi
}

# =============================================================================
# Journaux techniques : journaux du site (nginx) et journal du système (journald).
# =============================================================================
# Les journaux du site ont leur propre dossier : la règle de rotation de Debian (/etc/logrotate.d/nginx, qui vise
# /var/log/nginx/*.log) ne les voit pas, et la nôtre ne la contredit pas (deux règles pour un même fichier font
# échouer toute la rotation).
SENIORS_JOURNAUX_SITE="/var/log/nginx/seniors"
SENIORS_LOGROTATE="/etc/logrotate.d/seniors"
SENIORS_JOURNALD="/etc/systemd/journald.conf.d/seniors.conf"
# Règle de Debian pour les journaux de nginx, gardée tant que le RSSI et le DPO n'ont pas fixé de durée.
SENIORS_JOURNAUX_JOURS_DEBIAN=14

reglage_serveur() {
    # reglage_serveur NOM : valeur de NOM dans /etc/seniors/seniors.env (guillemets retirés), vide si absent.
    [[ -r "$SENIORS_ENV_FICHIER" ]] || return 0
    sed -n "s/^$1=[[:space:]]*[\"']\{0,1\}\([^\"']*\)[\"']\{0,1\}[[:space:]]*\$/\1/p" "$SENIORS_ENV_FICHIER" | tail -n 1
}

duree_journaux_valide() {
    # duree_journaux_valide JOURS : vide (règles de Debian) ou nombre de jours de 1 à 3650.
    [[ -z "$1" ]] && return 0
    [[ "$1" =~ ^[0-9]{1,4}$ ]] && (( 10#$1 >= 1 && 10#$1 <= 3650 ))
}

taille_journal_valide() {
    # taille_journal_valide TAILLE : vide (règle de systemd) ou une taille comme 500M ou 2G.
    [[ -z "$1" || "$1" =~ ^[1-9][0-9]{0,5}[MG]$ ]]
}

regles_logrotate_site() {
    # regles_logrotate_site [JOURS] : règle de rotation des journaux du site : un fichier par jour, compressé, gardé
    # JOURS jours (vide : 14, la règle de Debian).
    local jours="${1:-$SENIORS_JOURNAUX_JOURS_DEBIAN}"
    jours=$((10#$jours))
    cat <<FIN
# Activités Seniors — rotation des journaux du site (nginx). Écrit par les scripts d'installation : ne pas modifier
# ici. Durée : SENIORS_JOURNAUX_JOURS dans $SENIORS_ENV_FICHIER (fixée par le RSSI et le DPO), puis
# ./deploy/regler-systeme.sh. Vide : $SENIORS_JOURNAUX_JOURS_DEBIAN jours, comme les autres journaux de nginx (règle de Debian).
$SENIORS_JOURNAUX_SITE/seniors-*.log {
	daily
	rotate $jours
	maxage $jours
	missingok
	ifempty
	compress
	delaycompress
	create 0640 www-data adm
	sharedscripts
	postrotate
		invoke-rc.d nginx rotate >/dev/null 2>&1 || true
	endscript
}
FIN
}

regles_journald() {
    # regles_journald JOURS TAILLE : réglage du journal du système (journald) : durée JOURS, place TAILLE. Rien
    # (aucune sortie) si les deux sont vides : les règles de systemd restent.
    local jours="$1" taille="$2"
    [[ -n "$jours" || -n "$taille" ]] || return 0
    printf '%s\n' "# Activités Seniors — journal du système. Écrit par les scripts d'installation : ne pas modifier ici." \
        "# Réglages : SENIORS_JOURNAUX_JOURS et SENIORS_JOURNAL_SYSTEME_TAILLE dans $SENIORS_ENV_FICHIER." "[Journal]"
    [[ -z "$jours" ]] || printf 'MaxRetentionSec=%sday\n' "$((10#$jours))"
    [[ -z "$taille" ]] || printf 'SystemMaxUse=%s\n' "$taille"
}

installer_regles_journaux() {
    # installer_regles_journaux [RACINE] : dossier des journaux du site, règle de rotation, réglage du journal du
    # système, d'après les valeurs de /etc/seniors/seniors.env (SENIORS_JOURNAUX_JOURS, SENIORS_JOURNAL_SYSTEME_TAILLE ;
    # vides : règles de Debian et de systemd). RACINE : autre racine (essais). Écrit la durée retenue.
    local racine="${1:-}" jours taille regles avant="" provisoire
    jours="$(reglage_serveur SENIORS_JOURNAUX_JOURS)"
    taille="$(reglage_serveur SENIORS_JOURNAL_SYSTEME_TAILLE)"
    if ! duree_journaux_valide "$jours"; then
        attention "SENIORS_JOURNAUX_JOURS invalide ($jours : un nombre de jours, de 1 à 3650) : règles de Debian gardées."
        jours=""
    fi
    if ! taille_journal_valide "$taille"; then
        attention "SENIORS_JOURNAL_SYSTEME_TAILLE invalide ($taille : par exemple 500M ou 2G) : règle de systemd gardée."
        taille=""
    fi
    install -d -m 0750 "$racine$SENIORS_JOURNAUX_SITE" || return 1
    chgrp adm "$racine$SENIORS_JOURNAUX_SITE" 2>/dev/null || true
    install -d -m 0755 "$racine$(dirname "$SENIORS_LOGROTATE")" "$racine$(dirname "$SENIORS_JOURNALD")" || return 1
    # Provisoire hors de /etc/logrotate.d (logrotate lirait un reste comme une règle de plus).
    provisoire="$(mktemp "$racine$(dirname "$(dirname "$SENIORS_LOGROTATE")")/.seniors-logrotate.XXXXXX")" || return 1
    if ! { regles_logrotate_site "$jours" > "$provisoire" && chmod 0644 "$provisoire" \
        && mv -f "$provisoire" "$racine$SENIORS_LOGROTATE"; }; then
        rm -f "$provisoire"
        return 1
    fi
    regles="$(regles_journald "$jours" "$taille")"
    [[ -f "$racine$SENIORS_JOURNALD" ]] && avant="$(cat "$racine$SENIORS_JOURNALD")"
    if [[ "$regles" != "$avant" ]]; then
        if [[ -n "$regles" ]]; then
            printf '%s\n' "$regles" > "$racine$SENIORS_JOURNALD" && chmod 0644 "$racine$SENIORS_JOURNALD" || return 1
        else
            rm -f "$racine$SENIORS_JOURNALD"
        fi
        if [[ -z "$racine" && -d /run/systemd/system ]]; then
            systemctl restart systemd-journald >/dev/null 2>&1 || attention "journald non relancé : réglage appliqué au prochain démarrage."
        fi
    fi
    if [[ -n "$jours" ]]; then
        echo "$((10#$jours)) jours"
    else
        echo "non fixée (règles de Debian : $SENIORS_JOURNAUX_JOURS_DEBIAN jours pour le site)"
    fi
}

ranger_anciens_journaux_du_site() {
    # ranger_anciens_journaux_du_site [RACINE] : journaux du site écrits par une version plus ancienne
    # (/var/log/nginx/seniors-*.log et leurs rotations) rangés dans leur nouveau dossier, numéros décalés d'un cran :
    # la règle de rotation du site les reprend et les supprime à la fin de la durée fixée, au lieu de les garder sans
    # fin (la règle de Debian ne fait plus tourner un fichier qui ne reçoit plus rien). À lancer après le rechargement
    # de nginx (il n'écrit plus dans l'ancien fichier). Ne fait rien si c'est déjà fait.
    local racine="${1:-}" nom numero suite fichier
    local ancien="$racine/var/log/nginx" nouveau="$racine$SENIORS_JOURNAUX_SITE"
    [[ -d "$nouveau" ]] || return 0
    for nom in seniors-access.log seniors-error.log; do
        compgen -G "$nouveau/$nom.[0-9]*" >/dev/null && continue
        while read -r numero suite; do
            [[ -n "$numero" ]] || continue
            mv -f -- "$ancien/$nom.$numero$suite" "$nouveau/$nom.$((numero + 1))$suite"
        done < <(for fichier in "$ancien/$nom".[0-9]*; do
                     [[ -f "$fichier" ]] || continue
                     numero="${fichier#"$ancien/$nom."}"
                     numero="${numero%%.*}"
                     [[ "$numero" =~ ^[0-9]+$ ]] || continue
                     printf '%s %s\n' "$numero" "${fichier#"$ancien/$nom.$numero"}"
                 done | sort -rn)
        if [[ -f "$ancien/$nom" ]]; then
            mv -f -- "$ancien/$nom" "$nouveau/$nom.1"
        fi
    done
}

journaux_du_site_a_part() {
    # journaux_du_site_a_part : recopie le site nginx lu sur l'entrée, avec ses journaux dans leur propre dossier
    # (site écrit par une version plus ancienne : /var/log/nginx/seniors-*.log).
    sed -e "s#/var/log/nginx/seniors-\(access\|error\)\.log#$SENIORS_JOURNAUX_SITE/seniors-\1.log#g"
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

unite_lance_l_application() {
    # unite_lance_l_application FICHIER : vrai si ce service systemd (ou le service lancé par ce minuteur) lance un
    # programme de l'application (/opt/seniors/…).
    local fichier="$1" service
    if [[ "$fichier" == *.timer ]]; then
        service="$(sed -n 's/^Unit=[[:space:]]*//p' "$fichier" | head -n 1)"
        fichier="$(dirname "$fichier")/${service:-$(basename "${fichier%.timer}").service}"
    fi
    [[ -f "$fichier" ]] && grep -qE '^Exec[A-Za-z]*=.*/opt/seniors/' "$fichier"
}

installer_unites_et_commandes() {
    # installer_unites_et_commandes DOSSIER [DOSSIER_SYSTEMD] [DOSSIER_COMMANDES] : met en place les services
    # systemd et les commandes (seniors-manage…) de la version DOSSIER. Un service qui n'existe pas dans cette version
    # (ajouté par une version plus récente, retour arrière) et qui lance un programme de l'application
    # (/opt/seniors/…) est arrêté et retiré : il lancerait un script qui ne le connaît pas. Un service qui ne dépend pas
    # de l'application (pare-feu local : nft) reste en place. Les réglages locaux (dossiers seniors*.d) ne sont pas
    # touchés.
    local dossier="$1" systemd="${2:-/etc/systemd/system}" commandes="${3:-/usr/local/bin}" unite nom
    local -a a_retirer=()
    # D'abord la liste (un minuteur se juge par le service qu'il lance), puis le retrait.
    for unite in "$systemd"/seniors*.service "$systemd"/seniors*.timer; do
        [[ -f "$unite" ]] || continue
        nom="$(basename "$unite")"
        if [[ ! -f "$dossier/deploy/systemd/$nom" ]] && unite_lance_l_application "$unite"; then
            a_retirer+=("$unite")
        fi
    done
    for unite in "${a_retirer[@]}"; do
        nom="$(basename "$unite")"
        systemctl disable --now "$nom" >/dev/null 2>&1 || true
        rm -f -- "$unite"
        info "Service $nom retiré (absent de la version $(version_de "$dossier"))."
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
    if [[ -f "$dossier/scripts/copie-hors-serveur.sh" ]]; then
        install -m 755 "$dossier/scripts/copie-hors-serveur.sh" "$commandes/seniors-copie-hors-serveur"
    fi
    if [[ -f "$dossier/scripts/controle-supervision.sh" ]]; then
        install -m 755 "$dossier/scripts/controle-supervision.sh" "$commandes/seniors-controle-supervision"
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
