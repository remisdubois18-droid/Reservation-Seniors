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
