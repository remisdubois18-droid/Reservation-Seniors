#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — fichier des réponses de l'installation (chargé par « . » après commun.sh).
#
# /root/seniors-installation.conf garde les réponses NON secrètes (nom du site, messagerie sans mot de passe,
# expéditeur, collectivité, annuaire sans mot de passe, premier administrateur, adresse du relais de la DSI) :
# deploy/install.sh les propose par défaut, ce qui permet de réinstaller sans tout retaper. Écrit par install.sh à la fin, et par desinstaller.sh avant
# de tout supprimer.
#
# Format : NOM=valeur, une par ligne, sans guillemets. Le fichier n'est JAMAIS exécuté par bash (les valeurs
# peuvent contenir < > ( ) $ et des espaces) : il est lu ligne à ligne.
# Les lignes SENIORS_…=… sont des réglages supplémentaires recopiés tels quels dans /etc/seniors/seniors.env
# (recette…). Les réglages SENIORS_LDAP_… qu'y écrivaient les versions d'avant sont lus comme réponses LDAP_….
# =============================================================================

# shellcheck disable=SC2034  # variables utilisées par les scripts qui chargent ce fichier
SENIORS_REPONSES="/root/seniors-installation.conf"
# Questions de l'installation, dans l'ordre du fichier.
# RELAIS : adresse(s) du relais de la DSI placé devant ce serveur, séparées par des virgules ; vide = pas de relais.
# RELAIS_LIAISON : comment le relais joint ce serveur : https (recommandé : certificat interne sur ce serveur) ou http
# (seulement sur un réseau dédié, isolé des postes) ; vide = https pour une nouvelle installation.
# ALERTES_EMAIL : adresses qui reçoivent les alertes de panne et de sécurité, séparées par des virgules ; « aucun » =
# pas d'adresse. Réglage gardé dans la base (seniors-manage regler_alertes).
# LDAP_… : annuaire de la collectivité (vide = pas de connexion par l'annuaire). LDAP_SECOURS : second serveur,
# essayé quand le premier ne répond pas (« nom:port » s'il écoute sur un autre port). LDAP_GROUPE : nom complet du groupe
# des agents autorisés ; LDAP_FILTRE : filtre écrit à la main par la DSI, gardé tel quel (vide en général) ;
# LDAP_TEST : adresse d'un agent cherchée lors de l'essai de connexion. LDAP_STARTTLS=oui : liaison chiffrée par
# StartTLS (ldap://, port 389, SENIORS_LDAP_TLS=starttls, certificat vérifié). LDAP_SANS_CHIFFREMENT=oui : liaison en
# clair (ldap://, SENIORS_LDAP_TLS=non), seulement sur décision de la DSI et jusqu'à LDAP_EN_CLAIR_JUSQUAU (AAAA-MM-JJ,
# trois mois au plus). LDAP_IP, LDAP_SECOURS_IP : adresses IPv4 des serveurs, inscrites dans /etc/hosts (vide = le DNS
# les trouve).
REPONSES_CLES=(NOM_DU_SITE COLLECTIVITE SMTP_SERVEUR SMTP_PORT SMTP_IDENTIFIANT EXPEDITEUR_ADRESSE EXPEDITEUR_NOM
    ALERTES_EMAIL LDAP_SERVEUR LDAP_SECOURS LDAP_PORT LDAP_STARTTLS LDAP_SANS_CHIFFREMENT LDAP_EN_CLAIR_JUSQUAU LDAP_IP
    LDAP_SECOURS_IP LDAP_CERTIFICAT LDAP_COMPTE
    LDAP_BASE LDAP_GROUPE LDAP_FILTRE LDAP_ATTRIBUT LDAP_TEST
    ADMIN_EMAIL ADMIN_NOM RELAIS RELAIS_LIAISON CERTIFICAT CERTIFICAT_FICHIER CLE_FICHIER)
# Réponses qui désignent une personne : lues (fichier modèle rempli pour --oui) mais jamais écrites dans le fichier
# gardé sur le serveur, et jamais pré-remplies dans les questions.
REPONSES_PERSONNELLES=(ADMIN_EMAIL ADMIN_NOM LDAP_TEST)
# Réglages de seniors.env repris par les questions (jamais recopiés comme « supplémentaires »).
REPONSES_REGLAGES_REPRIS="SENIORS_SITE_URL SENIORS_ALLOWED_HOSTS SENIORS_LICENSEE_NAME SENIORS_MAIL_FROM \
SENIORS_SMTP_HOST SENIORS_SMTP_PORT SENIORS_SMTP_USER SENIORS_LDAP_URI SENIORS_LDAP_CA_FILE SENIORS_LDAP_TLS \
SENIORS_LDAP_EN_CLAIR_JUSQUAU SENIORS_LDAP_BIND_DN SENIORS_LDAP_BASE_DN SENIORS_LDAP_USER_FILTER SENIORS_LDAP_LOGIN_ATTRIBUTE"

# --- Adresse qui reçoit les alertes (panne et sécurité) : une seule question, la même que pour Rendevo ---------------
ALERTES_QUESTION="Adresse e-mail prévenue des pannes et des alertes de sécurité (plusieurs : séparées par des virgules ; \
aucun = pas d'adresse)"
# Repère : réponse « aucun » donnée sur ce serveur (la mise à jour ne repose pas la question).
ALERTES_REPERE="$SENIORS_RACINE/.alertes-demandees"

alertes_valides() {
    # alertes_valides TEXTE : vrai si TEXTE est vide, « aucun », ou jusqu'à 10 adresses séparées par des virgules.
    local adresse
    local -a adresses=()
    [[ -z "$1" || "${1,,}" == aucun ]] && return 0
    [[ "$1" != *$'\n'* && ${#1} -le 500 ]] || return 1
    IFS=, read -r -a adresses <<< "$1"
    (( ${#adresses[@]} >= 1 && ${#adresses[@]} <= 10 )) || return 1
    for adresse in "${adresses[@]}"; do
        adresse="$(sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' <<< "$adresse")"
        [[ "$adresse" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ && "$adresse" != *..* ]] || return 1
    done
}

alertes_proposees() {
    # alertes_proposees DOSSIER_DE_LA_VERSION : adresse proposée quand rien n'est réglé, lue dans le modèle du fichier de
    # réponses (deploy/install.sh --modele) : elle n'est écrite qu'à cet endroit.
    bash "$1/deploy/install.sh" --modele | sed -n 's/^ALERTES_EMAIL=//p'
}

alertes_en_place() {
    # Adresses déjà réglées dans la base (pannes, sinon sécurité) ; rien si aucune, ou si la version en service ne
    # connaît pas encore ces réglages.
    local champ valeur
    for champ in adresses_alertes alerte_securite_email; do
        valeur="$(runuser -u postgres -- psql -d "$SENIORS_BASE" -tAc \
            "SELECT $champ FROM core_parametres WHERE id = 1" 2>/dev/null)" || valeur=""
        if [[ -n "$valeur" ]]; then printf '%s\n' "$valeur"; return 0; fi
    done
}

demander_alertes() {
    # demander_alertes PROPOSÉE : pose la question jusqu'à une réponse valable, écrite sur la sortie. L'adresse proposée
    # est entre crochets (Entrée = la garder), pas préremplie : la procédure dit d'écrire la réponse en entier.
    local reponse
    while true; do
        read -r -p "  $ALERTES_QUESTION [$1] : " reponse || return 1
        reponse="$(sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' <<< "$reponse")"
        reponse="${reponse:-$1}"
        if alertes_valides "$reponse"; then printf '%s\n' "$reponse"; return 0; fi
        attention "Adresse e-mail invalide"
    done
}

question_alertes_mise_a_jour() {
    # question_alertes_mise_a_jour DOSSIER_DE_LA_VERSION : pose la question une seule fois, à la mise à jour, si aucune
    # adresse n'est réglée ; écrit la réponse sur la sortie (rien = pas de question). Entrée = l'adresse proposée.
    [[ -t 0 && ! -e "$ALERTES_REPERE" && -z "$(alertes_en_place)" ]] || return 0
    demander_alertes "$(alertes_proposees "$1")" || true
}

regler_alertes() {
    # regler_alertes ADRESSES [--si-vide] : écrit la réponse dans la base (version en service) et retient la
    # réponse « aucun ». Un échec est annoncé, sans arrêter le script.
    local resultat
    [[ -n "$1" ]] || return 0
    if resultat="$(gerer regler_alertes ${2:+"$2"} -- "$1" 2>&1)"; then
        ok "$(tail -n 1 <<< "$resultat")"
        if [[ "${1,,}" == aucun ]]; then : > "$ALERTES_REPERE" || true; else rm -f "$ALERTES_REPERE" || true; fi
    else
        attention "Adresse des alertes non enregistrée : à régler dans Administration → « Régler les paramètres »" \
            "($(tail -n 1 <<< "$resultat"))."
    fi
}

est_secret() {
    # est_secret NOM : vrai pour une clé ou un mot de passe (jamais écrit dans le fichier des réponses).
    [[ "$1" =~ (PASSWORD|SECRET|_KEY$) ]]
}

valeur_dans() {
    # valeur_dans FICHIER NOM : valeur de « NOM=… » (première occurrence), espaces de bord retirés, comme systemd la
    # lit : entre guillemets doubles, \\ \" \$ et \` redeviennent \ " $ et ` ; entre guillemets simples, telle quelle.
    [[ -r "$1" ]] || return 0
    depuis_systemd "$(grep -E "^$2=" "$1" | head -n 1 | cut -d= -f2-)"
}

depuis_systemd() {
    # depuis_systemd VALEUR_ÉCRITE : la valeur telle que systemd la lit (inverse de pour_systemd).
    local valeur
    valeur="$(sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' <<< "$1")"
    if [[ "$valeur" =~ ^\"(.*)\"$ ]]; then
        valeur="$(sed -E 's/\\([\\"`$])/\1/g' <<< "${BASH_REMATCH[1]}")"
    elif [[ "$valeur" =~ ^\'(.*)\'$ ]]; then
        valeur="${BASH_REMATCH[1]}"
    fi
    printf '%s\n' "$valeur"
}

pour_systemd() {
    # pour_systemd VALEUR : la valeur écrite pour que systemd (EnvironmentFile) la lise À L'IDENTIQUE. Sans
    # guillemets si c'est sans risque ; sinon entre guillemets doubles, avec \ " $ ` précédés de \ (systemd retire
    # une barre oblique inverse, des guillemets de début et les espaces de bord d'une valeur sans guillemets).
    local v="$1"
    if [[ "$v" != *\\* && "$v" != [\"\']* && "$v" != [[:space:]]* && "$v" != *[[:space:]] ]]; then
        printf '%s' "$v"
        return 0
    fi
    v="${v//\\/\\\\}"
    v="${v//\"/\\\"}"
    v="${v//\$/\\\$}"
    v="${v//\`/\\\`}"
    printf '"%s"' "$v"
}

regler() {
    # regler FICHIER NOM VALEUR : remplace « NOM=… » (ou l'ajoute à la fin), valeur écrite par pour_systemd. La
    # valeur passe par l'environnement d'awk : aucun caractère n'est interprété en chemin.
    local fichier="$1" masque
    masque="$(umask)"
    umask 077  # fichier provisoire lisible par root seul : il peut contenir des secrets
    NOM_REGLAGE="$2" VALEUR_REGLAGE="$(pour_systemd "$3")" awk '
        BEGIN { n = ENVIRON["NOM_REGLAGE"]; v = ENVIRON["VALEUR_REGLAGE"]; fait = 0 }
        index($0, n "=") == 1 { if (!fait) print n "=" v; fait = 1; next }
        { print }
        END { if (!fait) print n "=" v }
    ' "$fichier" > "$fichier.tmp"
    umask "$masque"
    cat "$fichier.tmp" > "$fichier"
    rm -f "$fichier.tmp"
}

borner_annuaire_en_clair() {
    # borner_annuaire_en_clair FICHIER : mise à jour d'une installation dont la connexion par l'annuaire passe sans
    # chiffrement, réglée par une version d'avant (audit du 21 décembre 2026, AUT-07). La date de fin, désormais
    # obligatoire, manque : elle est fixée à 90 jours, pour que les agents puissent encore se connecter après la mise
    # à jour, et annoncée. Rien ne change si une date est déjà là ou si la liaison est chiffrée.
    local fichier="$1" fin
    [[ -f "$fichier" && -n "$(valeur_dans "$fichier" SENIORS_LDAP_URI)" ]] || return 0
    [[ "$(valeur_dans "$fichier" SENIORS_LDAP_TLS | tr '[:upper:]' '[:lower:]')" == non ]] || return 0
    [[ -z "$(valeur_dans "$fichier" SENIORS_LDAP_EN_CLAIR_JUSQUAU)" ]] || return 0
    fin="$(date -d '+90 days' +%F)"
    regler "$fichier" SENIORS_LDAP_EN_CLAIR_JUSQUAU "$fin"
    attention "Connexion par l'annuaire SANS chiffrement : elle est désormais limitée dans le temps. Date de fin fixée" \
        "au $(jour_francais "$fin") ; ce jour-là au soir, elle sera coupée. D'ici là, passez en StartTLS (port 389," \
        "certificat vérifié) ou en LDAPS avec la DSI : ./deploy/regler-annuaire.sh (docs/exploitation/annuaire-ldap.md)."
}

lire_reponses() {
    # lire_reponses FICHIER : charge les réponses dans les variables R_<CLÉ> et les réglages supplémentaires
    # dans le tableau R_SUPPLEMENTAIRES (« SENIORS_…=valeur »).
    local fichier="$1" cle ligne
    R_SUPPLEMENTAIRES=()
    for cle in "${REPONSES_CLES[@]}"; do
        printf -v "R_$cle" '%s' ""
    done
    [[ -r "$fichier" ]] || return 0
    for cle in "${REPONSES_CLES[@]}"; do
        printf -v "R_$cle" '%s' "$(valeur_dans "$fichier" "$cle")"
    done
    # Questions posées à l'écran : l'adresse et le nom d'une personne ne sont jamais pré-remplis (même si un fichier
    # d'une version précédente les contient). Avec --oui, le fichier modèle rempli par la DSI fait foi.
    if [[ "${OUI:-0}" != "1" ]]; then
        for cle in "${REPONSES_PERSONNELLES[@]}"; do
            printf -v "R_$cle" '%s' ""
        done
    fi
    local -a annuaire=()
    while IFS= read -r ligne; do
        if [[ "$ligne" =~ ^SENIORS_LDAP_[A-Z_]+= ]]; then
            annuaire+=("$ligne")
        elif [[ "$ligne" =~ ^SENIORS_[A-Z0-9_]+= ]]; then
            R_SUPPLEMENTAIRES+=("$ligne")
        fi
    done < "$fichier"
    # Fichier d'avant 1.0.0 : l'annuaire était dans les réglages supplémentaires.
    if [[ ${#annuaire[@]} -gt 0 && -z "${R_LDAP_SERVEUR:-}" ]]; then
        local provisoire
        provisoire="$(mktemp)"
        printf '%s\n' "${annuaire[@]}" > "$provisoire"
        reponses_annuaire "$provisoire"
        rm -f "$provisoire"
    fi
    return 0
}

reponses_annuaire() {
    # reponses_annuaire FICHIER : R_LDAP_* d'après les réglages SENIORS_LDAP_* de FICHIER (seniors.env, ou les
    # anciens réglages supplémentaires du fichier des réponses) ; tout vide si l'annuaire n'y est pas réglé.
    # R_LDAP_TEST (adresse de l'essai) n'est pas un réglage : elle est gardée.
    local fichier="$1" uri hote_port filtre groupe defaut=636
    local -a uris=()
    R_LDAP_SERVEUR="" R_LDAP_SECOURS="" R_LDAP_PORT="" R_LDAP_CERTIFICAT="" R_LDAP_COMPTE="" R_LDAP_BASE=""
    R_LDAP_GROUPE="" R_LDAP_FILTRE="" R_LDAP_ATTRIBUT="" R_LDAP_SANS_CHIFFREMENT="" R_LDAP_IP="" R_LDAP_SECOURS_IP=""
    R_LDAP_STARTTLS="" R_LDAP_EN_CLAIR_JUSQUAU=""
    uri="$(valeur_dans "$fichier" SENIORS_LDAP_URI)"
    read -r -a uris <<< "${uri//,/ }"
    [[ ${#uris[@]} -gt 0 ]] || return 0
    case "$(valeur_dans "$fichier" SENIORS_LDAP_TLS | tr '[:upper:]' '[:lower:]')" in
        non)
            R_LDAP_SANS_CHIFFREMENT=oui
            R_LDAP_EN_CLAIR_JUSQUAU="$(valeur_dans "$fichier" SENIORS_LDAP_EN_CLAIR_JUSQUAU)"
            defaut=389 ;;
        starttls) R_LDAP_STARTTLS=oui; defaut=389 ;;
    esac
    if hote_port="$(decouper_serveur_annuaire "${uris[0]}")"; then
        R_LDAP_SERVEUR="${hote_port% *}"
        R_LDAP_PORT="${hote_port#* }"
    else
        R_LDAP_SERVEUR="$(sed -E 's#^[A-Za-z]+://##; s#[:/].*$##' <<< "${uris[0]}")"
    fi
    if [[ ${#uris[@]} -gt 1 ]]; then
        if hote_port="$(decouper_serveur_annuaire "${uris[1]}")"; then
            R_LDAP_SECOURS="${hote_port% *}"
            if [[ -n "${hote_port#* }" && "${hote_port#* }" != "${R_LDAP_PORT:-$defaut}" ]]; then
                R_LDAP_SECOURS+=":${hote_port#* }"
            fi
        else
            R_LDAP_SECOURS="$(sed -E 's#^[A-Za-z]+://##; s#[:/].*$##' <<< "${uris[1]}")"
        fi
    fi
    R_LDAP_IP="$(adresse_dans_hosts "$R_LDAP_SERVEUR")"
    [[ -z "$R_LDAP_SECOURS" ]] || R_LDAP_SECOURS_IP="$(adresse_dans_hosts "${R_LDAP_SECOURS%:*}")"
    [[ -n "$R_LDAP_SANS_CHIFFREMENT" ]] || R_LDAP_CERTIFICAT="$(valeur_dans "$fichier" SENIORS_LDAP_CA_FILE)"
    R_LDAP_COMPTE="$(valeur_dans "$fichier" SENIORS_LDAP_BIND_DN)"
    R_LDAP_BASE="$(valeur_dans "$fichier" SENIORS_LDAP_BASE_DN)"
    R_LDAP_ATTRIBUT="$(valeur_dans "$fichier" SENIORS_LDAP_LOGIN_ATTRIBUTE)"
    filtre="$(valeur_dans "$fichier" SENIORS_LDAP_USER_FILTER)"
    if groupe="$(groupe_du_filtre "$filtre")"; then
        R_LDAP_GROUPE="$groupe"
    else
        R_LDAP_FILTRE="$filtre"
    fi
    return 0
}

reponses_depuis_config() {
    # reponses_depuis_config SENIORS_ENV MODELE : complète R_<CLÉ> et R_SUPPLEMENTAIRES à partir d'une
    # configuration existante (sans aucun secret) ; MODELE = seniors.env.example, pour ne garder que les
    # réglages supplémentaires qui en diffèrent.
    local env="$1" modele="$2" depart nom valeur ligne
    [[ -r "$env" ]] || return 0
    R_NOM_DU_SITE="$(valeur_dans "$env" SENIORS_ALLOWED_HOSTS | cut -d, -f1 | tr -d '[:space:]')"
    R_COLLECTIVITE="$(valeur_dans "$env" SENIORS_LICENSEE_NAME)"
    R_SMTP_SERVEUR="$(valeur_dans "$env" SENIORS_SMTP_HOST)"
    R_SMTP_PORT="$(valeur_dans "$env" SENIORS_SMTP_PORT)"
    R_SMTP_IDENTIFIANT="$(valeur_dans "$env" SENIORS_SMTP_USER)"
    depart="$(valeur_dans "$env" SENIORS_MAIL_FROM)"
    if [[ "$depart" =~ ^(.*)\<([^>]+)\>[[:space:]]*$ ]]; then
        R_EXPEDITEUR_ADRESSE="${BASH_REMATCH[2]}"
        R_EXPEDITEUR_NOM="$(echo "${BASH_REMATCH[1]}" | sed -e 's/^[[:space:]"]*//' -e 's/[[:space:]"]*$//')"
    else
        R_EXPEDITEUR_ADRESSE="$depart"
    fi
    # Valeurs d'exemple du modèle : pas des réponses.
    [[ "$R_SMTP_SERVEUR" == *exemple.fr ]] && R_SMTP_SERVEUR=""
    [[ "$R_EXPEDITEUR_ADRESSE" == *exemple.fr ]] && R_EXPEDITEUR_ADRESSE="" && R_EXPEDITEUR_NOM=""
    [[ "$R_NOM_DU_SITE" == *exemple.fr ]] && R_NOM_DU_SITE=""
    R_SUPPLEMENTAIRES=()
    while IFS= read -r ligne; do
        [[ "$ligne" =~ ^(SENIORS_[A-Z0-9_]+)=(.*)$ ]] || continue
        nom="${BASH_REMATCH[1]}"
        valeur="${BASH_REMATCH[2]}"
        est_secret "$nom" && continue
        [[ " $REPONSES_REGLAGES_REPRIS " == *" $nom "* ]] && continue
        [[ -z "$valeur" ]] && continue
        grep -qxF -- "$ligne" "$modele" 2>/dev/null && continue
        R_SUPPLEMENTAIRES+=("$nom=$(depuis_systemd "$valeur")")
    done < "$env"
    reponses_annuaire "$env"
}

ecrire_reponses() {
    # ecrire_reponses FICHIER : écrit R_<CLÉ> et R_SUPPLEMENTAIRES (root seul : 600). Aucun secret.
    local fichier="$1" cle valeur ligne
    (
        umask 077
        {
            echo "# Activités Seniors — réponses de l'installation, proposées par deploy/install.sh."
            echo "# AUCUN secret ici (ni clé, ni mot de passe). Modifiable avec nano : NOM=valeur, sans guillemets."
            echo "# Écrit le $(date '+%d/%m/%Y à %H:%M')."
            for cle in "${REPONSES_CLES[@]}"; do
                valeur="R_$cle"
                # Personne (premier administrateur, adresse de l'essai de l'annuaire) : jamais gardée, jamais
                # proposée à l'installation suivante.
                if [[ " ${REPONSES_PERSONNELLES[*]} " == *" $cle "* ]]; then echo "$cle="; continue; fi
                echo "$cle=${!valeur:-}"
            done
            if [[ ${#R_SUPPLEMENTAIRES[@]} -gt 0 ]]; then
                echo "# Réglages supplémentaires recopiés dans /etc/seniors/seniors.env :"
                for ligne in "${R_SUPPLEMENTAIRES[@]}"; do
                    est_secret "${ligne%%=*}" || echo "$ligne"
                done
            fi
        } > "$fichier.tmp"
        mv -f "$fichier.tmp" "$fichier"
    )
}

# --- Reprise des réglages de l'annuaire de Rendevo (le site du conservatoire) ------------------------------------
# « On utilise les mêmes informations » : deploy/regler-annuaire.sh --depuis-conservatoire lit les réglages RESCO_LDAP_* de
# Rendevo, soit dans /etc/resco/resco.env (Rendevo installé sur ce serveur), soit dans le fichier écrit par
# scripts/exporter-annuaire-conservatoire.sh sur le serveur du conservatoire puis copié ici.

reponses_depuis_conservatoire() {
    # reponses_depuis_conservatoire FICHIER : R_LDAP_* (et LDAP_MDP) d'après les réglages RESCO_LDAP_* de Rendevo :
    # serveurs, chiffrement, compte de service, endroit où chercher, champ de l'e-mail ; jamais le groupe des agents.
    # Échoue (sans rien changer) si FICHIER ne règle pas l'annuaire. Le mot de passe n'est jamais affiché.
    local fichier="$1" uri hote_port hote_secours mdp compte_avant="${R_LDAP_COMPTE:-}"
    local -a uris=()
    [[ -r "$fichier" ]] || { attention "Fichier illisible : $fichier"; return 1; }
    # Une ou plusieurs adresses (séparées par des espaces ou des virgules) : la première, puis celle de secours.
    read -r -a uris <<< "$(valeur_dans "$fichier" RESCO_LDAP_URI | tr ',' ' ')"
    uri="${uris[0]:-}"
    if [[ -z "$uri" ]] || ! hote_port="$(decouper_serveur_annuaire "$uri")"; then
        attention "Aucune connexion par l'annuaire réglée dans $fichier (RESCO_LDAP_URI vide ou illisible)."
        return 1
    fi
    R_LDAP_SERVEUR="${hote_port% *}"
    R_LDAP_SECOURS=""
    R_LDAP_SECOURS_IP=""
    if [[ -n "${uris[1]:-}" ]] && hote_secours="$(decouper_serveur_annuaire "${uris[1]}")"; then
        R_LDAP_SECOURS="${hote_secours% *}"
        R_LDAP_SECOURS_IP="$(valeur_dans "$fichier" ANNUAIRE_SECOURS_IP)"
        [[ -n "$R_LDAP_SECOURS_IP" ]] || R_LDAP_SECOURS_IP="$(adresse_dans_hosts "$R_LDAP_SECOURS")"
    fi
    if (( ${#uris[@]} > 2 )); then
        attention "Rendevo déclare ${#uris[@]} serveurs d'annuaire : seuls les deux premiers sont repris."
    fi
    R_LDAP_SANS_CHIFFREMENT="" R_LDAP_STARTTLS="" R_LDAP_EN_CLAIR_JUSQUAU=""
    if [[ "$(valeur_dans "$fichier" RESCO_LDAP_TLS | tr '[:upper:]' '[:lower:]')" == non ]]; then
        # Date de fin de la liaison en clair (AUT-07) : propre à cette application, demandée à l'installation.
        R_LDAP_SANS_CHIFFREMENT=oui
    elif [[ "$(schema_annuaire "$uri")" == ldap ]]; then
        # Rendevo en ldap:// avec chiffrement = StartTLS, repris tel quel (certificat vérifié de la même façon).
        R_LDAP_STARTTLS=oui
    fi
    R_LDAP_PORT="${hote_port#* }"
    if [[ -z "$R_LDAP_PORT" ]]; then
        if [[ "$(schema_annuaire "$uri")" == ldap ]]; then R_LDAP_PORT=389; else R_LDAP_PORT=636; fi
    fi
    R_LDAP_CERTIFICAT=""
    [[ -n "$R_LDAP_SANS_CHIFFREMENT" ]] || R_LDAP_CERTIFICAT="$(valeur_dans "$fichier" RESCO_LDAP_CA_FILE)"
    R_LDAP_IP="$(valeur_dans "$fichier" ANNUAIRE_IP)"
    [[ -n "$R_LDAP_IP" ]] || R_LDAP_IP="$(adresse_dans_hosts "$R_LDAP_SERVEUR")"
    R_LDAP_COMPTE="$(valeur_dans "$fichier" RESCO_LDAP_BIND_DN)"
    R_LDAP_BASE="$(valeur_dans "$fichier" RESCO_LDAP_BASE_DN)"
    R_LDAP_ATTRIBUT="$(valeur_dans "$fichier" RESCO_LDAP_LOGIN_ATTRIBUTE)"
    R_LDAP_ATTRIBUT="${R_LDAP_ATTRIBUT:-mail}"
    # Le groupe (ou filtre) des agents autorisés n'est PAS repris : les agents du site senior ne sont pas ceux du
    # conservatoire. Celui déjà réglé ici reste proposé ; sinon, il est demandé.
    # Compte de service du conservatoire : à remplacer par un compte propre à Activités Seniors (annuaire-ldap.md).
    attention "Compte de service repris du conservatoire ($R_LDAP_COMPTE) : il est partagé. Demandez à la DSI un" \
        "compte propre à Activités Seniors (lecture seule, non nominatif) et tapez-le à la question « Compte de service »."
    mdp="$(valeur_dans "$fichier" RESCO_LDAP_BIND_PASSWORD)"
    # Mot de passe absent du fichier : celui en place n'est gardé que pour le même compte de service.
    # shellcheck disable=SC2034  # lu par deploy/install.sh
    if [[ -n "$mdp" ]]; then
        LDAP_MDP="$mdp"
    elif [[ "${R_LDAP_COMPTE,,}" != "${compte_avant,,}" ]]; then
        LDAP_MDP=""
    fi
    return 0
}
