#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — désinstallation complète : l'application ET toutes ses données. IRRÉVERSIBLE.
#
# À lancer en root (sans sudo : « su - » d'abord), depuis le dossier d'une archive décompressée :
#     cd /root/seniors-<version> && ./deploy/desinstaller.sh
#
# D'abord, avant de supprimer quoi que ce soit : une DERNIÈRE COPIE CHIFFRÉE de la base, rangée hors de
# /var/backups/seniors, dans /root/seniors-derniere-copie-<date>.dump.chiffre (phrase de passe tapée deux fois à
# l'écran, 12 caractères au moins ; sans elle, la copie est illisible). Si cette copie échoue, rien n'est supprimé.
#
# Supprime ensuite, après confirmation (taper le nom du site) :
#   - les services (application, envoi des e-mails, tâches quotidiennes, sauvegarde de la nuit) ;
#   - la base PostgreSQL « seniors » et son rôle : participants, adhésions, inscriptions, pointages, comptes des
#     agents, journal, e-mails… ; et les bases gardées par une restauration (seniors_avant_restauration_…) ;
#   - l'application (/opt/seniors), les commandes seniors-manage, seniors-infos-relais,
#     seniors-mise-a-jour-systeme, seniors-copie-hors-serveur et seniors-controle-supervision, l'utilisateur
#     système « seniors » ;
#   - l'état lu par la supervision et les repères des alertes (/var/lib/seniors, /var/lib/seniors-alertes) ;
#   - la liste des fiches anonymisées gardée hors de la base (/var/lib/seniors-effacements) ;
#   - la configuration (/etc/seniors : clés, mots de passe de la messagerie et du compte de service de l'annuaire) ;
#   - le site nginx « seniors », celui qui refuse les visites sans le nom du site (le site par défaut de Debian est
#     remis), et leurs journaux (/var/log/nginx/seniors, et leur règle de rotation /etc/logrotate.d/seniors) ; le
#     réglage du journal du système posé par Activités Seniors (/etc/systemd/journald.conf.d/seniors.conf) ;
#   - le pare-feu local, s'il a été posé par ./deploy/regler-ouverture.sh (les règles de la DSI ne sont pas touchées).
# Garde :
#   - la dernière copie chiffrée (/root/seniors-derniere-copie-<date>.dump.chiffre) ;
#   - les sauvegardes du serveur (/var/backups/seniors), sauf avec --supprimer-sauvegardes ; elles contiennent des
#     données personnelles : une réinstallation reprend leur purge (35 jours), sinon les supprimer à la main ;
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
#   --supprimer-sauvegardes  supprime aussi les sauvegardes du serveur (/var/backups/seniors)
#   --sans-derniere-copie    ne fait pas la dernière copie chiffrée (seulement si la base est illisible et qu'une
#                            copie récente existe hors du serveur)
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

# Dernière copie de la base avant la désinstallation : hors de /var/backups/seniors, chiffrée.
SENIORS_DERNIERE_COPIE_DOSSIER="/root"

derniere_copie_chiffree() {
    # derniere_copie_chiffree : copie la base, chiffrée par une phrase de passe, dans $SENIORS_DERNIERE_COPIE_DOSSIER,
    # puis la relit (déchiffrée, table des matières de pg_restore). Code ≠ 0 si quoi que ce soit échoue : rien n'est
    # laissé à moitié écrit.
    local phrase copie libre exige
    info "0. Dernière copie de la base, chiffrée (avant toute suppression)"
    command -v openssl >/dev/null || { attention "openssl introuvable : apt-get install openssl."; return 1; }
    exige="$(place_exigee_mo "$SENIORS_SAUVEGARDES" 500)"
    libre="$(place_libre_mo "$SENIORS_DERNIERE_COPIE_DOSSIER")"
    if [[ ! "$libre" =~ ^[0-9]+$ || "$libre" -lt "$exige" ]]; then
        attention "Place insuffisante dans $SENIORS_DERNIERE_COPIE_DOSSIER : ${libre:-?} Mo libres, $exige Mo exigés."
        return 1
    fi
    echo "  Notez la phrase de passe sur papier, rangée à l'abri : sans elle, la copie est illisible." >&2
    phrase="$(demander_phrase_de_passe)" || { attention "Phrase de passe non confirmée."; return 1; }
    copie="$SENIORS_DERNIERE_COPIE_DOSSIER/seniors-derniere-copie-$(date +%Y%m%d-%H%M%S).dump.chiffre"
    if ! (umask 077 && runuser -u postgres -- pg_dump --format=custom --no-owner --dbname="$SENIORS_BASE" \
        | chiffrer_vers "$copie.partiel" "$phrase"); then
        rm -f -- "$copie.partiel"
        attention "Copie de la base impossible (message ci-dessus)."
        return 1
    fi
    if ! copie_chiffree_lisible "$copie.partiel" "$phrase"; then
        rm -f -- "$copie.partiel"
        attention "La copie chiffrée ne se relit pas."
        return 1
    fi
    chmod 600 "$copie.partiel"
    mv -- "$copie.partiel" "$copie"
    ok "Dernière copie chiffrée : $copie"
}

# Tout est dans main() : bash lit le script en entier avant de commencer, il peut donc supprimer
# /opt/seniors même s'il est lancé depuis /opt/seniors/current/deploy/.
main() {
    local garder_sauvegardes=1 supprimer_certificat=0 garder_reglages=1 derniere_copie=1
    while [[ $# -gt 0 ]]; do
        case "$1" in
            # Ancienne option (avant 1.6.0) : c'est désormais le choix par défaut.
            --garder-sauvegardes) garder_sauvegardes=1; shift ;;
            --supprimer-sauvegardes) garder_sauvegardes=0; shift ;;
            --sans-derniere-copie) derniere_copie=0; shift ;;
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
    [[ -d "$SENIORS_EFFACEMENTS_DIR" ]] && elements+=("Liste des fiches anonymisées : $SENIORS_EFFACEMENTS_DIR")
    if [[ -d "$SENIORS_SAUVEGARDES" ]]; then
        nb_sauvegardes="$(find "$SENIORS_SAUVEGARDES" -name '*.dump' | wc -l)"
        if [[ "$garder_sauvegardes" == "0" ]]; then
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
    if [[ "$base" == "1" && "$derniere_copie" == "1" ]]; then
        echo "  Fait d'abord : une dernière copie chiffrée de la base, dans $SENIORS_DERNIERE_COPIE_DOSSIER (phrase de passe demandée)." >&2
    fi
    if [[ "$garder_sauvegardes" == "1" && -d "$SENIORS_SAUVEGARDES" ]]; then
        echo "  Gardé : les sauvegardes du serveur ($SENIORS_SAUVEGARDES, $nb_sauvegardes copie(s)) ; --supprimer-sauvegardes pour les effacer aussi." >&2
    fi
    echo "  Gardé : le certificat (/etc/ssl/seniors), les paquets Debian (PostgreSQL, nginx, Python)." >&2
    [[ "$garder_reglages" == "1" ]] && echo "  Gardé : les réglages sans secret dans $SENIORS_REPONSES (pour réinstaller)." >&2
    echo >&2
    attention "Aucun retour possible. Les copies de sauvegarde faites HORS du serveur par la DSI ne sont pas touchées."
    attention "Pointages faits hors connexion sur une tablette et pas encore envoyés : ils seront perdus."
    echo >&2

    local attendu="${site:-SUPPRIMER}" saisie
    read -r -p "Pour confirmer, tapez « $attendu » (autre chose = annuler) : " saisie
    [[ "$saisie" == "$attendu" ]] || { info "Annulé : rien n'a été supprimé."; exit 0; }

    # --- Dernière copie chiffrée de la base, AVANT toute suppression ---------------------------------------------
    if [[ "$base" == "1" && "$derniere_copie" == "1" ]]; then
        # Application et tâches arrêtées d'abord (rien n'est supprimé) : aucune saisie ne peut manquer à la copie.
        local en_route=(seniors.service seniors-emails.timer seniors-quotidien.timer)
        systemctl stop "${en_route[@]}" seniors-emails.service seniors-quotidien.service >/dev/null 2>&1 || true
        derniere_copie_chiffree || {
            systemctl start "${en_route[@]}" >/dev/null 2>&1 || true
            info "Annulé : rien n'a été supprimé."
            exit 1
        }
    fi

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
    rm -rf "$SENIORS_JOURNAUX_SITE"
    rm -f "$SENIORS_LOGROTATE" "$SENIORS_JOURNALD"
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
    # Bases gardées par une restauration (ancienne base, base temporaire interrompue) : mêmes données personnelles.
    if command -v psql >/dev/null && systemctl is-active --quiet postgresql; then
        while IFS='|' read -r nom _; do
            nom_de_base_mise_de_cote "$nom" || continue
            if runuser -u postgres -- dropdb --if-exists --force "$nom"; then
                ok "Base gardée par une restauration « $nom » supprimée."
            else
                attention "Base « $nom » non supprimée : runuser -u postgres -- dropdb --force $nom"
            fi
        done < <(bases_mises_de_cote 2>/dev/null)
    fi
    if command -v psql >/dev/null && systemctl is-active --quiet postgresql; then
        runuser -u postgres -- dropuser --if-exists "$SENIORS_UTILISATEUR" 2>/dev/null \
            || attention "Rôle PostgreSQL « $SENIORS_UTILISATEUR » non supprimé (il possède encore autre chose)."
    fi
    ok "Base « $SENIORS_BASE » supprimée."

    info "4. Application, configuration et sauvegardes"
    rm -rf "$SENIORS_RACINE" "$SENIORS_CONFIG_DIR" /usr/local/bin/seniors-manage /usr/local/bin/seniors-infos-relais \
        /usr/local/bin/seniors-mise-a-jour-systeme /usr/local/bin/seniors-copie-hors-serveur \
        /usr/local/bin/seniors-controle-supervision "$SENIORS_ETAT_DIR" /var/lib/seniors-alertes \
        "$SENIORS_EFFACEMENTS_DIR"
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
    [[ -e "$SENIORS_EFFACEMENTS_DIR" ]] && restes+=("$SENIORS_EFFACEMENTS_DIR")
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
    if [[ "$garder_sauvegardes" == "1" && -d "$SENIORS_SAUVEGARDES" ]]; then
        echo "    - les sauvegardes gardées ($SENIORS_SAUVEGARDES) : une réinstallation reprend leur purge (35 jours) ;" >&2
        echo "      sans réinstallation, les supprimer quand elles ne servent plus : rm -rf $SENIORS_SAUVEGARDES ;" >&2
    fi
    compgen -G "$SENIORS_DERNIERE_COPIE_DOSSIER/seniors-derniere-copie-*.dump.chiffre" >/dev/null && \
        echo "    - la dernière copie chiffrée ($SENIORS_DERNIERE_COPIE_DOSSIER/seniors-derniere-copie-…) : la garder jusqu'à ce que la réinstallation soit vérifiée, puis la supprimer ;" >&2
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
