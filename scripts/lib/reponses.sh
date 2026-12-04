#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — fichier des réponses de l'installation (chargé par « . » après commun.sh).
#
# /root/seniors-installation.conf garde les réponses NON secrètes (nom du site, messagerie sans mot de passe,
# expéditeur, collectivité, premier administrateur, adresse du relais de la DSI) : deploy/install.sh les propose par
# défaut, ce qui permet de réinstaller sans tout retaper. Écrit par install.sh à la fin, et par desinstaller.sh avant
# de tout supprimer.
#
# Format : NOM=valeur, une par ligne, sans guillemets. Le fichier n'est JAMAIS exécuté par bash (les valeurs
# peuvent contenir < > ( ) $ et des espaces) : il est lu ligne à ligne.
# Les lignes SENIORS_…=… sont des réglages supplémentaires recopiés tels quels dans /etc/seniors/seniors.env
# (connexion par l'annuaire, recette…).
# =============================================================================

# shellcheck disable=SC2034  # variables utilisées par les scripts qui chargent ce fichier
SENIORS_REPONSES="/root/seniors-installation.conf"
# Questions de l'installation, dans l'ordre du fichier.
# RELAIS : adresse(s) du relais de la DSI placé devant ce serveur, séparées par des virgules ; vide = pas de relais.
REPONSES_CLES=(NOM_DU_SITE COLLECTIVITE SMTP_SERVEUR SMTP_PORT SMTP_IDENTIFIANT EXPEDITEUR_ADRESSE EXPEDITEUR_NOM
    ADMIN_EMAIL ADMIN_NOM RELAIS CERTIFICAT CERTIFICAT_FICHIER CLE_FICHIER)
# Réglages de seniors.env repris par les questions (jamais recopiés comme « supplémentaires »).
REPONSES_REGLAGES_REPRIS="SENIORS_SITE_URL SENIORS_ALLOWED_HOSTS SENIORS_LICENSEE_NAME SENIORS_MAIL_FROM \
SENIORS_SMTP_HOST SENIORS_SMTP_PORT SENIORS_SMTP_USER"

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

lire_reponses() {
    # lire_reponses FICHIER : charge les réponses dans les variables R_<CLÉ> et les réglages supplémentaires
    # dans le tableau R_SUPPLEMENTAIRES (« SENIORS_…=valeur »).
    local fichier="$1" cle ligne
    R_SUPPLEMENTAIRES=()
    [[ -r "$fichier" ]] || return 0
    for cle in "${REPONSES_CLES[@]}"; do
        printf -v "R_$cle" '%s' "$(valeur_dans "$fichier" "$cle")"
    done
    while IFS= read -r ligne; do
        if [[ "$ligne" =~ ^SENIORS_[A-Z0-9_]+= ]]; then R_SUPPLEMENTAIRES+=("$ligne"); fi
    done < "$fichier"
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
    return 0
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
