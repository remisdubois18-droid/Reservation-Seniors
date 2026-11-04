#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — première installation sur un serveur Debian 13.
#
# À lancer en root, depuis le dossier de l'archive décompressée :
#     tar xzf seniors-0.1.0.tar.gz && cd seniors-0.1.0
#     sudo ./deploy/install.sh --server-name seniors.exemple.fr
#
# Ce que fait le script (relançable sans danger : ce qui existe déjà est conservé) :
#   1. installe les paquets Debian : python3, python3-venv, postgresql, libpq5 (pilote PostgreSQL), nginx, curl ;
#   2. crée l'utilisateur système « seniors » (sans shell) et les dossiers ;
#   3. crée le rôle et la base PostgreSQL « seniors » (socket Unix, AUCUN mot de passe, rien sur le réseau) ;
#   4. crée /etc/seniors/seniors.env avec des clés générées (s'il n'existe pas) ;
#   5. installe l'application dans /opt/seniors/releases/<version>/ et active le lien « current » ;
#   6. applique les migrations ;
#   7. installe les unités systemd, la configuration nginx et la commande « seniors-manage », démarre tout ;
#   8. contrôle /sante, fait une première sauvegarde, propose de créer le premier administrateur.
#
# Options :
#   --server-name NOM   nom de domaine public (obligatoire)
#   --sans-nginx        n'installe pas la configuration nginx
#   --oui               répond « oui » aux questions
#   --aide              affiche cette aide
# =============================================================================
set -Eeuo pipefail
umask 022

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE="$(cd "$DEPLOY_DIR/.." && pwd)"
# shellcheck source=scripts/lib/commun.sh
. "$SOURCE/scripts/lib/commun.sh"

NOM_SERVEUR=""
AVEC_NGINX=1
while [[ $# -gt 0 ]]; do
    case "$1" in
        --server-name) NOM_SERVEUR="${2:-}"; shift 2 ;;
        --sans-nginx) AVEC_NGINX=0; shift ;;
        --oui) OUI=1; shift ;;
        --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echec "Option inconnue : $1 (voir --aide)" ;;
    esac
done
exiger_root
[[ -n "$NOM_SERVEUR" ]] || echec "Indiquez le nom de domaine : --server-name seniors.exemple.fr"

info "1. Paquets Debian"
if [[ "${SENIORS_SANS_APT:-0}" != "1" ]]; then
    apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3 python3-venv postgresql libpq5 nginx curl >/dev/null
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 13) else 1)' \
    || echec "Python 3.13 ou plus récent est nécessaire (Debian 13)."

info "2. Utilisateur et dossiers"
id -u "$SENIORS_UTILISATEUR" >/dev/null 2>&1 \
    || useradd --system --home-dir "$SENIORS_RACINE" --shell /usr/sbin/nologin "$SENIORS_UTILISATEUR"
install -d -m 755 "$SENIORS_RACINE" "$SENIORS_VERSIONS"
install -d -m 750 -g "$SENIORS_UTILISATEUR" "$SENIORS_CONFIG_DIR"
install -d -m 700 "$SENIORS_SAUVEGARDES"

info "3. Base PostgreSQL"
systemctl enable --now postgresql >/dev/null
if ! runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='$SENIORS_BASE'" | grep -q 1; then
    runuser -u postgres -- createuser "$SENIORS_UTILISATEUR"
fi
if ! runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_database WHERE datname='$SENIORS_BASE'" | grep -q 1; then
    runuser -u postgres -- createdb -O "$SENIORS_UTILISATEUR" -E UTF8 "$SENIORS_BASE"
fi
ok "Base « $SENIORS_BASE » prête (connexion locale sans mot de passe)."

info "4. Configuration"
if [[ ! -f "$SENIORS_ENV_FICHIER" ]]; then
    cle() { python3 -c 'import secrets; print(secrets.token_urlsafe(64))'; }
    sed -e "s|^SENIORS_SECRET_KEY=.*|SENIORS_SECRET_KEY=$(cle)|" \
        -e "s|^SENIORS_TOTP_KEY=.*|SENIORS_TOTP_KEY=$(cle)|" \
        -e "s|^SENIORS_SITE_URL=.*|SENIORS_SITE_URL=https://$NOM_SERVEUR|" \
        -e "s|^SENIORS_ALLOWED_HOSTS=.*|SENIORS_ALLOWED_HOSTS=$NOM_SERVEUR|" \
        "$SOURCE/deploy/env/seniors.env.example" > "$SENIORS_ENV_FICHIER"
    chown root:"$SENIORS_UTILISATEUR" "$SENIORS_ENV_FICHIER"
    chmod 640 "$SENIORS_ENV_FICHIER"
    ok "$SENIORS_ENV_FICHIER créé : complétez la messagerie (SENIORS_SMTP_*) puis « systemctl restart seniors »."
    attention "Gardez une copie de $SENIORS_ENV_FICHIER en lieu sûr : sans SENIORS_TOTP_KEY, chaque agent devra réactiver son téléphone."
else
    ok "$SENIORS_ENV_FICHIER existe déjà : conservé."
fi

info "5. Application"
CIBLE="$(installer_version "$SOURCE")"
activer_version "$CIBLE"

info "6. Migrations"
gerer migrate --noinput -v 0
gerer check --deploy --fail-level ERROR >/dev/null

info "7. Services"
install -m 644 "$SOURCE"/deploy/systemd/*.service "$SOURCE"/deploy/systemd/*.timer /etc/systemd/system/
install -m 755 "$SOURCE/scripts/manage.sh" /usr/local/bin/seniors-manage
systemctl daemon-reload
systemctl enable --now "${SENIORS_UNITES[@]}" >/dev/null
if [[ "$AVEC_NGINX" == "1" ]]; then
    if [[ -f /etc/nginx/sites-available/seniors ]]; then
        sed "s/seniors.exemple.fr/$NOM_SERVEUR/g" "$SOURCE/deploy/nginx/seniors.conf" > /etc/nginx/sites-available/seniors.nouveau
        attention "Configuration nginx existante conservée ; le modèle de cette version est dans /etc/nginx/sites-available/seniors.nouveau."
    else
        sed "s/seniors.exemple.fr/$NOM_SERVEUR/g" "$SOURCE/deploy/nginx/seniors.conf" > /etc/nginx/sites-available/seniors
    fi
    ln -sfn /etc/nginx/sites-available/seniors /etc/nginx/sites-enabled/seniors
    if [[ -f /etc/ssl/seniors/fullchain.pem ]]; then
        nginx -t && systemctl reload nginx
    else
        attention "Certificat absent : déposez fullchain.pem et privkey.pem dans /etc/ssl/seniors/, puis « nginx -t && systemctl reload nginx »."
    fi
fi

info "8. Contrôles"
controle_sante || echec "L'application ne répond pas sur /sante : voir « journalctl -u seniors -n 50 »."
ok "L'application répond."
"$SOURCE/scripts/backup.sh" >/dev/null && ok "Première sauvegarde faite dans $SENIORS_SAUVEGARDES."
if [[ "${OUI:-0}" == "1" ]]; then
    info "Mode sans question : créez l'administrateur avec « sudo seniors-manage createadmin --email … --nom \"…\" »."
elif confirmer "Créer maintenant le premier compte administrateur ?"; then
    read -r -p "Adresse e-mail : " EMAIL
    read -r -p "Prénom et nom : " NOM
    gerer createadmin --email "$EMAIL" --nom "$NOM"
fi
ok "Installation terminée : https://$NOM_SERVEUR"
