#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — pare-feu local de ce serveur (nftables, facultatif), chargé par « . » après commun.sh.
#
# Proposé par ./deploy/regler-ouverture.sh (deploy/install.sh --ouverture), jamais avec --oui. Jamais gardé sans la
# confirmation qu'une NOUVELLE connexion SSH marche encore : sinon retiré tout seul au bout de 3 minutes, même si la
# session se coupe (retrait programmé par systemd). Les règles (regles_parefeu, commun.sh) sont dans une table à part :
# celles de la DSI ne sont pas touchées.
# Utilise les outils des questions de deploy/install.sh (titre, explication, oui_non, demander_valide) et ses
# variables OUI, TRAVAIL, SOURCE, RELAIS, LIAISON.
# =============================================================================
SECOURS_PAREFEU="seniors-parefeu-secours"
SENIORS_DOSSIER_UNITES="${SENIORS_DOSSIER_UNITES:-/etc/systemd/system}"

parefeu_en_place() { [[ -f "$SENIORS_PAREFEU_FICHIER" ]]; }

autre_parefeu_actif() {
    # Écrit le nom du pare-feu déjà géré sur ce serveur par un autre outil (ufw, firewalld) ; faux s'il n'y en a pas.
    local outil
    for outil in ufw firewalld; do
        if systemctl is-active --quiet "$outil" 2>/dev/null; then echo "$outil"; return 0; fi
    done
    return 1
}

ports_site() {
    # Ports du site, tels que le pare-feu les ouvre (pour les messages).
    case "$(mode_parefeu "$RELAIS" "$LIAISON")" in
        direct) echo "80 et 443, pour tous" ;;
        https) echo "443, depuis le relais ($RELAIS) seulement" ;;
        http) echo "80, depuis le relais ($RELAIS) seulement" ;;
    esac
}

mettre_a_jour_parefeu() {
    # Pare-feu local déjà en place : ses règles suivent l'ouverture (relais, liaison), avec le même réseau
    # d'administration, donc le même accès SSH. Rien s'il n'y en a pas.
    parefeu_en_place || return 0
    local admin
    admin="$(reglage_parefeu ADMINISTRATION)"
    if [[ -z "$admin" ]] || ! command -v nft >/dev/null; then
        attention "Pare-feu local illisible ($SENIORS_PAREFEU_FICHIER) : relancer ./deploy/regler-ouverture.sh."
        return 0
    fi
    regles_parefeu "$(mode_parefeu "$RELAIS" "$LIAISON")" "$RELAIS" "$admin" "$(reglage_parefeu SSH)" \
        "$(reglage_parefeu AUTRES_PORTS)" > "$TRAVAIL/parefeu-maj.nft"
    cmp -s "$TRAVAIL/parefeu-maj.nft" "$SENIORS_PAREFEU_FICHIER" && return 0
    if nft -c -f "$TRAVAIL/parefeu-maj.nft" 2>/dev/null && nft -f "$TRAVAIL/parefeu-maj.nft"; then
        install -m 600 "$TRAVAIL/parefeu-maj.nft" "$SENIORS_PAREFEU_FICHIER"
        ok "Pare-feu local mis à jour : site ouvert sur le port $(ports_site) ; SSH inchangé."
    else
        attention "Pare-feu local non mis à jour (nftables refuse les règles) : relancer ./deploy/regler-ouverture.sh."
    fi
}

retirer_parefeu() {
    # Retire le pare-feu local (ne peut couper aucun accès).
    systemctl disable --now seniors-parefeu.service >/dev/null 2>&1 || true
    nft delete table inet "$SENIORS_PAREFEU_TABLE" >/dev/null 2>&1 || true
    rm -f "$SENIORS_PAREFEU_FICHIER"
    ok "Pare-feu local retiré : ce serveur est de nouveau ouvert comme avant (règles de la DSI seulement)."
}

appliquer_parefeu() {
    # appliquer_parefeu FICHIER : charge les règles avec un retrait automatique programmé dans 3 minutes ; ne les garde
    # (et ne les recharge au démarrage) qu'après confirmation qu'une nouvelle connexion SSH marche.
    local nouveau="$1" remise reponse="" nft
    nft="$(command -v nft)"
    # Ce que fait le retrait automatique : remettre le pare-feu d'avant s'il y en avait un, sinon retirer la table.
    if parefeu_en_place; then
        remise="$nft -f $SENIORS_PAREFEU_FICHIER"
    else
        remise="$nft delete table inet $SENIORS_PAREFEU_TABLE"
    fi
    systemctl stop "$SECOURS_PAREFEU.timer" "$SECOURS_PAREFEU.service" >/dev/null 2>&1 || true
    systemctl reset-failed "$SECOURS_PAREFEU.timer" "$SECOURS_PAREFEU.service" >/dev/null 2>&1 || true
    # Programmé par systemd : a lieu même si cette session SSH est coupée.
    if ! systemd-run --quiet --unit="$SECOURS_PAREFEU" --on-active=180 /bin/sh -c "$remise"; then
        attention "Le retrait automatique n'a pas pu être programmé : pare-feu non posé, rien n'a changé."
        return 0
    fi
    if ! nft -f "$nouveau"; then
        /bin/sh -c "$remise" >/dev/null 2>&1 || true
        systemctl stop "$SECOURS_PAREFEU.timer" >/dev/null 2>&1 || true
        attention "nftables refuse ces règles : pare-feu non posé, rien n'a changé."
        return 0
    fi
    echo >&2
    attention "Pare-feu appliqué. MAINTENANT : sans fermer cette fenêtre, ouvrez une NOUVELLE connexion SSH à ce" \
        "serveur depuis votre poste habituel."
    explication "Sans réponse « o » dans les 3 minutes, le pare-feu est retiré tout seul."
    read -r -t 170 -p "  La nouvelle connexion SSH marche-t-elle ? [o/N] " reponse || true
    if [[ "$reponse" =~ ^[oOyY] ]]; then
        systemctl stop "$SECOURS_PAREFEU.timer" >/dev/null 2>&1 || true
        install -m 600 "$nouveau" "$SENIORS_PAREFEU_FICHIER"
        install -m 644 "$SOURCE/deploy/systemd/seniors-parefeu.service" "$SENIORS_DOSSIER_UNITES/seniors-parefeu.service"
        systemctl daemon-reload
        # Démarré tout de suite (et pas seulement au prochain démarrage du serveur) : sinon un rechargement de
        # nftables par la DSI (« flush ruleset ») effacerait les règles sans les remettre.
        systemctl enable --now seniors-parefeu.service >/dev/null 2>&1 || true
        ok "Pare-feu local gardé ; rechargé à chaque démarrage (seniors-parefeu.service)."
    else
        echo >&2
        /bin/sh -c "$remise" >/dev/null 2>&1 || true
        systemctl stop "$SECOURS_PAREFEU.timer" >/dev/null 2>&1 || true
        info "Pare-feu retiré : rien n'a changé. Vérifier le réseau d'administration indiqué, puis relancer" \
            "./deploy/regler-ouverture.sh."
    fi
}

proposer_parefeu() {
    # Propose de poser, de changer ou de retirer le pare-feu local. Rien sans réponse « oui » (jamais avec --oui).
    local outil ssh connexions poste hors="" ecoute choix=""
    if [[ "$OUI" == "1" ]]; then
        parefeu_en_place || info "Pare-feu local (facultatif) : ./deploy/regler-ouverture.sh le propose (avec questions)."
        return 0
    fi
    titre "Pare-feu local de ce serveur (facultatif)"
    if outil="$(autre_parefeu_actif)"; then
        explication "Un pare-feu est déjà géré sur ce serveur ($outil) : rien n'est proposé ici. Y laisser entrer" \
            "seulement : le site (port $(ports_site)) et SSH depuis le réseau d'administration."
        return 0
    fi
    explication "Tout ce qui arrive sur ce serveur est refusé, sauf : le site (port $(ports_site)) ; SSH depuis le" \
        "réseau d'administration ; les autres ports que vous indiquez, depuis ce même réseau." \
        "Utile si la DSI n'a pas déjà un pare-feu devant ce serveur. Les règles de la DSI ne sont pas touchées."
    if parefeu_en_place; then
        explication "En place : SSH depuis $(reglage_parefeu ADMINISTRATION | sed 's/,/, /g')$([[ -n "$(reglage_parefeu AUTRES_PORTS)" ]] && echo " ; autres ports : $(reglage_parefeu AUTRES_PORTS | sed 's/,/, /g')")."
        read -r -p "  g = le garder, c = changer le réseau d'administration ou les ports, r = le retirer [G/c/r] " choix
        case "$choix" in
            [cC]*) ;;
            [rR]*) retirer_parefeu; return 0 ;;
            *) return 0 ;;
        esac
    else
        oui_non "Poser le pare-feu local ?" n || return 0
    fi
    if ! command -v nft >/dev/null; then
        if oui_non "Le paquet nftables manque : l'installer ?" o; then
            DEBIAN_FRONTEND=noninteractive apt-get install -y -qq nftables >/dev/null || true
        fi
        command -v nft >/dev/null || { attention "nftables introuvable : pare-feu non posé."; return 0; }
    fi
    ssh="$(ports_ssh)"
    connexions="$(connexions_ssh "$ssh")"
    R_PAREFEU_ADMIN="$(reglage_parefeu ADMINISTRATION)"
    [[ -n "$R_PAREFEU_ADMIN" ]] || R_PAREFEU_ADMIN="$(paste -sd, - <<< "$connexions")"
    explication "Réseau d'administration : les postes de la DSI autorisés à se connecter en SSH (port $ssh)." \
        "Une adresse (10.1.2.3) ou un réseau (10.1.0.0/16) ; plusieurs : séparés par des virgules."
    [[ -z "$connexions" ]] || explication "Connexion SSH en cours depuis : $(paste -sd, - <<< "$connexions" | sed 's/,/, /g')."
    demander_valide R_PAREFEU_ADMIN "Réseau d'administration" reseaux_valides \
        "Réseau invalide (ex. 10.1.0.0/16 ; ni 0.0.0.0/0, qui laisserait entrer tout le monde, ni 127.0.0.1)"
    R_PAREFEU_ADMIN="$(normaliser_reseaux "$R_PAREFEU_ADMIN")"
    ecoute="$(ss -Hltn 2>/dev/null | ports_a_fermer "$ssh" "$(reglage_parefeu AUTRES_PORTS)")"
    [[ -z "$ecoute" ]] || explication "Autres services à l'écoute sur ce serveur, qui seraient fermés : ports" \
        "${ecoute//,/, } (supervision, sauvegarde… : à voir avec la DSI)."
    R_PAREFEU_PORTS="$(reglage_parefeu AUTRES_PORTS)"
    demander_valide R_PAREFEU_PORTS "Autres ports à laisser ouverts depuis le réseau d'administration (Entrée = aucun)" \
        ports_valides "Ports invalides (ex. 10050 ; plusieurs : séparés par des virgules)"
    R_PAREFEU_PORTS="${R_PAREFEU_PORTS//[[:space:]]/}"
    for poste in $connexions; do
        adresse_dans_reseaux "$poste" "$R_PAREFEU_ADMIN" || hors+="${hors:+, }$poste"
    done
    if [[ -n "$hors" ]]; then
        attention "La connexion SSH en cours vient de $hors, HORS du réseau d'administration indiqué : depuis ce" \
            "poste, toute nouvelle connexion serait refusée."
        oui_non "Continuer quand même ?" n || { info "Pare-feu non posé : rien n'a changé."; return 0; }
    fi
    regles_parefeu "$(mode_parefeu "$RELAIS" "$LIAISON")" "$RELAIS" "$R_PAREFEU_ADMIN" "$ssh" "$R_PAREFEU_PORTS" \
        > "$TRAVAIL/parefeu.nft"
    if ! nft -c -f "$TRAVAIL/parefeu.nft" >/dev/null 2>&1; then
        attention "nftables refuse ces règles : pare-feu non posé, rien n'a changé."
        nft -c -f "$TRAVAIL/parefeu.nft" 2>&1 | sed 's/^/      /' >&2 || true
        return 0
    fi
    titre "Pare-feu proposé"
    local resume
    resume="site (port $(ports_site)) ; SSH (port $ssh) depuis ${R_PAREFEU_ADMIN//,/, }"
    [[ -z "$R_PAREFEU_PORTS" ]] || resume+=" ; ports ${R_PAREFEU_PORTS//,/, } depuis ce même réseau"
    explication "Entrée refusée, sauf : $resume." \
        "Sortie (messagerie, annuaire, mises à jour) : inchangée."
    oui_non "L'appliquer (retiré tout seul dans 3 minutes sans votre confirmation) ?" o || {
        info "Pare-feu non posé : rien n'a changé."; return 0; }
    appliquer_parefeu "$TRAVAIL/parefeu.nft"
}
