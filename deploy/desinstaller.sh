#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — désinstallation complète : l'application ET toutes ses données. IRRÉVERSIBLE.
#
# À lancer en root (sans sudo : « su - » d'abord), depuis le dossier d'une archive décompressée :
#     cd /root/seniors-<version> && ./deploy/desinstaller.sh
#
# Supprime, après confirmation (taper le nom du site) :
#   - les services (application, envoi des e-mails, tâches quotidiennes, sauvegarde de la nuit) ;
#   - la base PostgreSQL « seniors » et son rôle : participants, adhésions, inscriptions, pointages, comptes des
#     agents, journal, e-mails… ;
#   - l'application (/opt/seniors), les commandes seniors-manage, seniors-infos-relais,
#     seniors-mise-a-jour-systeme, seniors-copie-hors-serveur et seniors-controle-supervision, l'utilisateur
#     système « seniors » ;
#   - l'état lu par la supervision et les repères des alertes (/var/lib/seniors, /var/lib/seniors-alertes) ;
#   - la configuration (/etc/seniors : clés, mots de passe de la messagerie et du compte de service de l'annuaire) ;
#   - les sauvegardes (/var/backups/seniors) ;
#   - le site nginx « seniors », celui qui refuse les visites sans le nom du site (le site par défaut de Debian est
#     remis), et leurs journaux (/var/log/nginx/seniors-*) ;
#   - le pare-feu local, s'il a été posé par ./deploy/regler-ouverture.sh (les règles de la DSI ne sont pas touchées).
# Garde :
#   - le certificat (/etc/ssl/seniors), fourni par la DSI et réutilisé par une nouvelle installation ;
#   - les paquets Debian (PostgreSQL, nginx, Python) et les correctifs automatiques de Debian, s'ils ont été activés
#     par seniors-mise-a-jour-systeme (ils protègent le serveur, avec ou sans l'application) ;
#   - les réglages NON secrets (nom du site, relais de messagerie sans son mot de passe, expéditeur, collectivité,
#     adresse du relais de la DSI, annuaire sans le mot de passe du compte de service ; jamais l'adresse ni le nom
#     d'une personne, comme le premier administrateur) dans /root/seniors-installation.conf, et le certificat de l'autorité de l'annuaire dans
#     /root/seniors-annuaire-ca.pem : deploy/install.sh les propose pour réinstaller sans rien retaper, sauf les
#     mots de passe (messagerie, compte de service de l'annuaire).
#
# Options :
#   --garder-sauvegardes     ne supprime pas /var/backups/seniors
#   --supprimer-certificat   supprime aussi le certificat (/etc/ssl/seniors)
#   --ne-rien-garder         n'écrit pas /root/seniors-installation.conf (et supprime celui qui existe)
#   --aide                   affiche cette aide
# =============================================================================
set -Eeuo pipefail
umask 077

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE="$(cd "$DEPLOY_DIR/.." && pwd)"
# shellcheck source=scripts/lib/commun.sh
. "$SOURCE/scripts/lib/commun.sh"
# shellcheck source=scripts/lib/reponses.sh
. "$SOURCE/scripts/lib/reponses.sh"

# Tout est dans main() : bash lit le script en entier avant de commencer, il peut donc supprimer
# /opt/seniors même s'il est lancé depuis /opt/seniors/current/deploy/.
main() {
    local garder_sauvegardes=0 supprimer_certificat=0 garder_reglages=1
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --garder-sauvegardes) garder_sauvegardes=1; shift ;;
            --supprimer-certificat) supprimer_certificat=1; shift ;;
            --ne-rien-garder) garder_reglages=0; shift ;;
            --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
            *) echec "Option inconnue : $1 (voir --aide)" ;;
        esac
    done
    exiger_root
    cd /

    # --- Ce qui est installé ------------------------------------------------------------------------------
    local site="" base=0 participants="?" agents="?" nb_sauvegardes=0 elements=()
    [[ -f "$SENIORS_ENV_FICHIER" ]] && site="$(nom_du_site)"
    if command -v psql >/dev/null && systemctl start postgresql 2>/dev/null \
        && runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_database WHERE datname='$SENIORS_BASE'" 2>/dev/null \
        | grep -q 1; then
        base=1
        participants="$(runuser -u postgres -- psql -d "$SENIORS_BASE" -tAc 'SELECT count(*) FROM core_participant' \
            2>/dev/null || echo '?')"
        agents="$(runuser -u postgres -- psql -d "$SENIORS_BASE" -tAc 'SELECT count(*) FROM core_agent' \
            2>/dev/null || echo '?')"
        elements+=("Base de données « $SENIORS_BASE » : $participants fiche(s) de participants, $agents compte(s) d'agents")
    fi
    if [[ -d "$SENIORS_RACINE" ]]; then
        local versions
        local commandes="seniors-manage, seniors-infos-relais, seniors-mise-a-jour-systeme, seniors-copie-hors-serveur, seniors-controle-supervision"
        versions="$(find "$SENIORS_VERSIONS" -mindepth 1 -maxdepth 1 -printf '%f ' 2>/dev/null)"
        elements+=("Application : $SENIORS_RACINE (versions : $versions) et les commandes $commandes")
    fi
    [[ -d "$SENIORS_CONFIG_DIR" ]] && elements+=("Configuration et clés : $SENIORS_CONFIG_DIR")
    if [[ -d "$SENIORS_SAUVEGARDES" ]]; then
        nb_sauvegardes="$(find "$SENIORS_SAUVEGARDES" -name '*.dump' | wc -l)"
        if [[ "$garder_sauvegardes" == "1" ]]; then
            attention "Sauvegardes gardées (--garder-sauvegardes) : $SENIORS_SAUVEGARDES ($nb_sauvegardes copie(s))."
        else
            elements+=("Sauvegardes : $SENIORS_SAUVEGARDES ($nb_sauvegardes copie(s), $(du -sh "$SENIORS_SAUVEGARDES" \
                | cut -f1))")
        fi
    fi
    compgen -G "/etc/systemd/system/seniors*" >/dev/null && elements+=("Services systemd seniors*")
    [[ -e "$SENIORS_PAREFEU_FICHIER" ]] && elements+=("Pare-feu local de ce serveur ($SENIORS_PAREFEU_FICHIER)")
    [[ -e /etc/nginx/sites-available/seniors || -e /etc/nginx/sites-enabled/seniors ]] \
        && elements+=("Site nginx « seniors » et ses journaux")
    id -u "$SENIORS_UTILISATEUR" >/dev/null 2>&1 && elements+=("Utilisateur système « $SENIORS_UTILISATEUR »")
    [[ "$supprimer_certificat" == "1" && -d /etc/ssl/seniors ]] && elements+=("Certificat : /etc/ssl/seniors")

    if [[ ${#elements[@]} -eq 0 ]]; then
        ok "Rien à désinstaller : Activités Seniors n'est pas (ou plus) installé sur ce serveur."
        exit 0
    fi

    printf "\n\033[1;31m  DÉSINSTALLATION COMPLÈTE D'ACTIVITÉS SENIORS%s\033[0m\n\n" "${site:+ ($site)}" >&2
    echo "  Sera supprimé DÉFINITIVEMENT :" >&2
    local element
    for element in "${elements[@]}"; do echo "    - $element" >&2; done
    echo >&2
    echo "  Gardé : le certificat (/etc/ssl/seniors), les paquets Debian (PostgreSQL, nginx, Python)." >&2
    [[ "$garder_reglages" == "1" ]] && echo "  Gardé : les réglages sans secret dans $SENIORS_REPONSES (pour réinstaller)." >&2
    echo >&2
    attention "Aucun retour possible. Les copies de sauvegarde faites HORS du serveur par la DSI ne sont pas touchées."
    attention "Pointages faits hors connexion sur une tablette et pas encore envoyés : ils seront perdus."
    echo >&2

    local attendu="${site:-SUPPRIMER}" saisie
    read -r -p "Pour confirmer, tapez « $attendu » (autre chose = annuler) : " saisie
    [[ "$saisie" == "$attendu" ]] || { info "Annulé : rien n'a été supprimé."; exit 0; }

    # --- Réglages gardés pour réinstaller (avant de supprimer la configuration) --------------------------------
    if [[ "$garder_reglages" == "1" ]]; then
        lire_reponses "$SENIORS_REPONSES"
        reponses_depuis_config "$SENIORS_ENV_FICHIER" "$SOURCE/deploy/env/seniors.env.example"
        # Certificat de l'autorité de l'annuaire : /etc/seniors va être supprimé, une copie est gardée.
        if [[ -n "$R_LDAP_CERTIFICAT" && -f "$R_LDAP_CERTIFICAT" && "$R_LDAP_CERTIFICAT" == "$SENIORS_CONFIG_DIR"/* ]]
        then
            install -m 644 "$R_LDAP_CERTIFICAT" /root/seniors-annuaire-ca.pem
            # shellcheck disable=SC2034  # lue par ecrire_reponses (scripts/lib/reponses.sh)
            R_LDAP_CERTIFICAT=/root/seniors-annuaire-ca.pem
        fi
        # Relais de la DSI : lu dans le site nginx, qui va être supprimé (vide s'il gère lui-même HTTPS).
        # shellcheck disable=SC2034  # R_RELAIS est lue par ecrire_reponses (scripts/lib/reponses.sh)
        if [[ -e "$SENIORS_SITE_NGINX" ]]; then
            R_RELAIS="$(relais_du_site "$SENIORS_SITE_NGINX")"
            # shellcheck disable=SC2034  # lue par ecrire_reponses
            [[ -z "$R_RELAIS" ]] || R_RELAIS_LIAISON="$(liaison_du_site "$SENIORS_SITE_NGINX")"
        fi
        ecrire_reponses "$SENIORS_REPONSES"
        ok "Réglages sans secret gardés dans $SENIORS_REPONSES (aucun mot de passe n'y est)."
    else
        rm -f "$SENIORS_REPONSES"
    fi

    info "1. Arrêt des services"
    local unites=() unite
    for unite in /etc/systemd/system/seniors*.service /etc/systemd/system/seniors*.timer; do
        # Le modèle seniors-alerte@.service ne s'arrête pas (seules ses alertes en cours, ci-dessous).
        [[ -e "$unite" && "$unite" != *@.service ]] && unites+=("$(basename "$unite")")
    done
    systemctl stop 'seniors-alerte@*.service' >/dev/null 2>&1 || true
    if [[ ${#unites[@]} -gt 0 ]]; then
        systemctl disable --now "${unites[@]}" >/dev/null 2>&1 || true
        systemctl stop "${unites[@]}" >/dev/null 2>&1 || true
    fi
    rm -rf /etc/systemd/system/seniors*.service /etc/systemd/system/seniors*.timer /etc/systemd/system/seniors*.d
    systemctl daemon-reload
    systemctl reset-failed 'seniors*' >/dev/null 2>&1 || true
    # Pare-feu local (seniors-parefeu.service, arrêté ci-dessus, le retire déjà) : retiré dans tous les cas.
    if command -v nft >/dev/null; then nft delete table inet "$SENIORS_PAREFEU_TABLE" >/dev/null 2>&1 || true; fi
    ok "Services arrêtés et retirés."

    info "2. Site nginx"
    rm -f /etc/nginx/sites-enabled/seniors /etc/nginx/sites-available/seniors /etc/nginx/sites-available/seniors.nouveau
    if [[ -e /etc/nginx/sites-enabled/seniors-noms-inconnus ]]; then
        rm -f /etc/nginx/sites-enabled/seniors-noms-inconnus
        # Site par défaut de Debian remis, comme avant l'installation (sauf si un autre site joue ce rôle).
        # Sans IPv6, il n'est pas remis : il écoute sur « [::] » et nginx refuserait de démarrer.
        if [[ -f /etc/nginx/sites-available/default && ! -e /etc/nginx/sites-enabled/default \
            && -z "$(autre_serveur_par_defaut)" ]] \
            && { [[ -e /proc/net/if_inet6 ]] || ! grep -q 'listen \[::\]' /etc/nginx/sites-available/default; }; then
            ln -s /etc/nginx/sites-available/default /etc/nginx/sites-enabled/default
        fi
    fi
    rm -f "$SENIORS_NOMS_INCONNUS"
    rm -f /etc/nginx/sites-available/seniors.ancien-*
    rm -f /var/log/nginx/seniors-*
    if command -v nginx >/dev/null && systemctl is-active --quiet nginx; then
        if nginx -t >/dev/null 2>&1; then
            systemctl reload nginx
        else
            attention "nginx signale une erreur dans une autre configuration : « nginx -t » pour la voir."
        fi
    fi
    ok "Site nginx retiré."
    if grep -qF "$SENIORS_HOSTS_MARQUE" "$SENIORS_HOSTS" 2>/dev/null; then
        retirer_marques_de_hosts
        ok "Lignes « Activités Seniors » retirées de $SENIORS_HOSTS (serveur de l'annuaire)."
    fi

    info "3. Base de données"
    if [[ "$base" == "1" ]]; then
        runuser -u postgres -- dropdb --if-exists --force "$SENIORS_BASE"
    fi
    if command -v psql >/dev/null && systemctl is-active --quiet postgresql; then
        runuser -u postgres -- dropuser --if-exists "$SENIORS_UTILISATEUR" 2>/dev/null \
            || attention "Rôle PostgreSQL « $SENIORS_UTILISATEUR » non supprimé (il possède encore autre chose)."
    fi
    ok "Base « $SENIORS_BASE » supprimée."

    info "4. Application, configuration et sauvegardes"
    rm -rf "$SENIORS_RACINE" "$SENIORS_CONFIG_DIR" /usr/local/bin/seniors-manage /usr/local/bin/seniors-infos-relais \
        /usr/local/bin/seniors-mise-a-jour-systeme /usr/local/bin/seniors-copie-hors-serveur \
        /usr/local/bin/seniors-controle-supervision "$SENIORS_ETAT_DIR" /var/lib/seniors-alertes
    if [[ "$garder_sauvegardes" == "0" ]]; then
        rm -rf "$SENIORS_SAUVEGARDES"
    else
        # Sauvegardes gardées : la date de la dernière copie hors du serveur, elle, ne vaut plus (nouvelles clés à la
        # réinstallation) ; sans ce retrait, elle masquerait l'alerte de la copie à refaire.
        rm -f "$SENIORS_SAUVEGARDES/derniere-copie-hors-serveur" "$SENIORS_SAUVEGARDES/.copie-hors-serveur-en-attente"
    fi
    if [[ "$supprimer_certificat" == "1" ]]; then
        rm -rf /etc/ssl/seniors
    fi
    if id -u "$SENIORS_UTILISATEUR" >/dev/null 2>&1; then
        userdel "$SENIORS_UTILISATEUR" 2>/dev/null || attention "Utilisateur « $SENIORS_UTILISATEUR » non supprimé."
    fi
    getent group "$SENIORS_UTILISATEUR" >/dev/null && { groupdel "$SENIORS_UTILISATEUR" 2>/dev/null || true; }
    ok "Fichiers supprimés."

    info "5. Contrôle"
    local restes=()
    [[ -e "$SENIORS_RACINE" ]] && restes+=("$SENIORS_RACINE")
    [[ -e "$SENIORS_CONFIG_DIR" ]] && restes+=("$SENIORS_CONFIG_DIR")
    [[ "$garder_sauvegardes" == "0" && -e "$SENIORS_SAUVEGARDES" ]] && restes+=("$SENIORS_SAUVEGARDES")
    compgen -G "/etc/systemd/system/seniors*" >/dev/null && restes+=("/etc/systemd/system/seniors*")
    id -u "$SENIORS_UTILISATEUR" >/dev/null 2>&1 && restes+=("utilisateur $SENIORS_UTILISATEUR")
    if command -v psql >/dev/null && runuser -u postgres -- psql -tAc \
        "SELECT 1 FROM pg_database WHERE datname='$SENIORS_BASE'" 2>/dev/null | grep -q 1; then
        restes+=("base $SENIORS_BASE")
    fi
    [[ ${#restes[@]} -eq 0 ]] || echec "Il reste : ${restes[*]}"
    ok "Activités Seniors est désinstallé : plus aucune donnée de l'application sur ce serveur."

    echo >&2
    echo "  Reste à faire à la main, si besoin :" >&2
    echo "    - sur chaque tablette : supprimer l'icône « Seniors » et effacer les données du site" >&2
    echo "      (Chrome : Paramètres > Paramètres des sites > Toutes les données des sites > ${site:-le site} > Effacer) ;" >&2
    echo "    - les copies de /etc/seniors/seniors.env (coffre de la DSI) et des sauvegardes faites hors du serveur ;" >&2
    local kits
    kits="$(find /root /home -maxdepth 2 \( -name 'seniors-*.tar.gz' -o -name 'seniors-[0-9]*' -type d \
        -o -name 'rapport-*-seniors-*.txt' \) 2>/dev/null | sort | tr '\n' ' ')"
    [[ -n "$kits" ]] && echo "    - archives et rapports encore présents : $kits" >&2
    if [[ "$garder_reglages" == "1" ]]; then
        echo >&2
        echo "  Pour réinstaller (les réglages gardés seront proposés) : ./deploy/assistant.sh" >&2
    fi
}

main "$@"
