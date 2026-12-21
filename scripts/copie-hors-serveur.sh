#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — copie des clés et des sauvegardes HORS du serveur, chiffrée (à faire chaque semaine).
#
# Une sauvegarde qui reste sur le disque du serveur disparaît avec lui (panne, vol, effacement). Et sans les clés de
# /etc/seniors/seniors.env, une sauvegarde retrouvée ne suffit pas : les liens envoyés aux participants ne marchent
# plus et chaque agent doit réactiver sa double authentification. Ce programme prépare donc deux fichiers CHIFFRÉS
# (phrase de passe choisie à l'écran), à copier sur deux supports différents, rangés à deux endroits différents :
#   seniors-cles-<date>.chiffre        les clés et réglages (dossier /etc/seniors) ;
#   seniors-sauvegarde-<date>.chiffre  une sauvegarde de la base, faite à l'instant, sans les sessions ouvertes ;
#   seniors-empreintes-<date>.sha256   les empreintes SHA-256 des deux, pour repérer un fichier abîmé.
# Les deux sont séparés exprès : une sauvegarde volée sans les clés ne permet pas de fabriquer les codes des agents.
#
# À lancer en root (installé dans /usr/local/bin) :
#     seniors-copie-hors-serveur --pour gestion      prépare les deux fichiers dans /home/gestion/seniors-a-copier/,
#                                                    à récupérer avec WinSCP (connexion avec ce compte)
#     seniors-copie-hors-serveur --fait              une fois les fichiers copiés : les retire du serveur, note la date
#     seniors-copie-hors-serveur --dsi               la DSI récupère elle-même chaque nuit /var/backups/seniors et
#                                                    /etc/seniors avec son outil de sauvegarde (chiffré, hors du
#                                                    serveur) : le noter une fois pour toutes
#     seniors-copie-hors-serveur --etat              date de la dernière copie
#     seniors-copie-hors-serveur --ouvrir FICHIER    déchiffre une copie (reconstruction du serveur, exercice annuel)
#     seniors-copie-hors-serveur --aide              cette aide
#
# La phrase de passe (12 caractères au moins) est demandée deux fois à l'écran (variable SENIORS_COPIE_PHRASE : pour
# les essais automatiques seulement). Notez-la sur papier, rangée à l'abri : sans elle, les copies sont illisibles. Elle n'est
# écrite nulle part sur le serveur. Chiffrement : openssl (AES-256, clé dérivée de la phrase par PBKDF2, 600 000
# tours), déjà installé sur le serveur.
#
# La date de la dernière copie est notée dans /var/backups/seniors/derniere-copie-hors-serveur. Le contrôle de la
# nuit la reprend dans l'état lu par la supervision et alerte au-delà de 8 jours (docs/exploitation/supervision.md).
# =============================================================================
set -Eeuo pipefail
umask 077

# readlink -f : le script peut être appelé par son raccourci (/usr/local/bin/seniors-copie-hors-serveur).
SCRIPTS_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
LIB="$SCRIPTS_DIR/lib/commun.sh"
if [[ ! -r "$LIB" ]]; then
    SCRIPTS_DIR="/opt/seniors/current/scripts"
    LIB="$SCRIPTS_DIR/lib/commun.sh"
fi
# shellcheck source=scripts/lib/commun.sh
. "$LIB"

usage() {
    sed -n '2,/^# =====/p' "$(readlink -f "${BASH_SOURCE[0]}")" | sed 's/^# \{0,1\}//' | head -n -1
}

# SENIORS_ESSAI_* : autres emplacements, pour les essais automatiques (core/tests/test_copie_hors_serveur.py).
SAUVEGARDES="${SENIORS_ESSAI_SAUVEGARDES:-$SENIORS_SAUVEGARDES}"
CONFIG="${SENIORS_ESSAI_CONFIG:-$SENIORS_CONFIG_DIR}"
NOM_DOSSIER="seniors-a-copier"
CHIFFRE=(-aes-256-cbc -pbkdf2 -iter 600000 -md sha256)
EN_ATTENTE="$SAUVEGARDES/.copie-hors-serveur-en-attente"
# Phrase des essais automatiques : retirée de l'environnement tout de suite, pour qu'aucun programme lancé ensuite
# (pg_dump sous le compte postgres, tar, openssl…) ne la reçoive.
PHRASE_ESSAI="${SENIORS_COPIE_PHRASE:-}"
unset SENIORS_COPIE_PHRASE

# phrase_de_passe CONFIRMER : la phrase (sortie standard), lue à l'écran (deux fois si CONFIRMER=1) ou dans
# SENIORS_COPIE_PHRASE (essais automatiques).
phrase_de_passe() {
    local confirmer="$1" phrase seconde essai
    if [[ -n "$PHRASE_ESSAI" ]]; then
        if [[ "$confirmer" == "1" && ${#PHRASE_ESSAI} -lt 12 ]]; then
            echec "Phrase de passe trop courte (${#PHRASE_ESSAI} caractères) : 12 au moins."
        fi
        printf '%s' "$PHRASE_ESSAI"
        return 0
    fi
    [[ -r /dev/tty ]] || echec "Aucun terminal pour taper la phrase de passe : lancez la commande dans une fenêtre de connexion au serveur."
    for essai in 1 2 3; do
        read -r -s -p "Phrase de passe des copies (12 caractères au moins, rien ne s'affiche) : " phrase </dev/tty || phrase=""
        printf '\n' >&2
        if [[ "$confirmer" != "1" ]]; then
            printf '%s' "$phrase"
            return 0
        fi
        if [[ ${#phrase} -lt 12 ]]; then
            attention "Trop courte (${#phrase} caractères) : 12 au moins, par exemple quatre mots. Recommencez ($essai sur 3)."
            continue
        fi
        read -r -s -p "La même phrase, une seconde fois : " seconde </dev/tty || seconde=""
        printf '\n' >&2
        if [[ "$phrase" == "$seconde" ]]; then
            printf '%s' "$phrase"
            return 0
        fi
        attention "Les deux saisies diffèrent. Recommencez ($essai sur 3)."
    done
    echec "Phrase de passe non confirmée : rien n'a été préparé. Relancez la commande."
}

# chiffrer SORTIE PHRASE : chiffre l'entrée standard dans SORTIE. La phrase passe par un descripteur, jamais par la
# ligne de commande (visible des autres processus) ni par un fichier.
chiffrer() {
    openssl enc -e "${CHIFFRE[@]}" -salt -pass fd:3 -out "$1" 3<<<"$2"
}

dechiffrer() {
    openssl enc -d "${CHIFFRE[@]}" -pass fd:3 -in "$1" 3<<<"$2"
}

sauvegarder_sans_sessions() {
    # sauvegarder_sans_sessions FICHIER : sauvegarde de la base faite à l'instant, réservée à cette copie. La table des
    # sessions (django_session : connexions déjà passées par la double authentification) y est vide : une copie
    # volée ne permet pas de reprendre une session, une restauration ne les fait pas revivre. Leur reflet
    # (core_sessionagent : adresse IP et appareil, gardés seulement le temps de la session) non plus, comme dans la
    # sauvegarde de chaque nuit.
    # SENIORS_ESSAI_PG_DUMP : faux pg_dump, pour les essais automatiques.
    if [[ -n "${SENIORS_ESSAI_PG_DUMP:-}" ]]; then
        "$SENIORS_ESSAI_PG_DUMP" --exclude-table-data=django_session --exclude-table-data=core_sessionagent >"$1"
        return
    fi
    runuser -u postgres -- pg_dump --format=custom --no-owner --exclude-table-data=django_session \
        --exclude-table-data=core_sessionagent --dbname="$SENIORS_BASE" >"$1" && pg_restore --list "$1" >/dev/null
}

mettre_a_jour_etat() {
    # L'état lu par la supervision reprend la nouvelle date (sans alerte) ; aux essais, seulement s'il est demandé.
    if [[ -z "${SENIORS_ESSAI_SAUVEGARDES:-}" || -n "${SENIORS_ESSAI_ETAT_DIR:-}" ]]; then
        "$SCRIPTS_DIR/etat-supervision.sh" >/dev/null 2>&1 || true
    fi
}

preparer() {
    local compte="$1" maison maison_id dossier date_copie phrase sauvegarde groupe gid f rc
    maison="$(getent passwd "$compte" | cut -d: -f6)" ||
        echec "Compte « $compte » inconnu sur ce serveur : indiquez votre identifiant (celui de WinSCP), par exemple --pour gestion."
    # SENIORS_COPIE_DESTINATION : autre dossier parent que le dossier personnel (essais automatiques).
    maison="${SENIORS_COPIE_DESTINATION:-$maison}"
    [[ -n "$maison" && -d "$maison" ]] || echec "Le compte « $compte » n'a pas de dossier personnel : indiquez un autre compte."
    groupe="$(id -gn "$compte")"
    gid="$(id -g "$compte")"
    phrase="$(phrase_de_passe 1)"

    info "Chiffrement des deux fichiers"
    # Sécurité : le compte choisi est maître de son dossier personnel ; il pourrait y poser, pendant l'opération, un
    # lien symbolique vers un fichier de root (/etc/shadow…) que root suivrait en écrivant ou en changeant des droits.
    # Les fichiers sont donc fabriqués, relus et mis à leurs droits dans un dossier temporaire réservé à root (dans
    # /var/tmp, qui est sur disque : une sauvegarde peut être grosse). Le dossier de dépôt est ensuite créé d'un coup
    # par root, fermé à tous (mkdir -m 0700, qui échoue si le nom existe, lien compris). On y entre (cd -P) et on
    # vérifie que c'est bien lui : à root, vide, rangé directement dans le dossier personnel (le compte a pu, entre
    # les deux, l'échanger contre un lien vers un autre dossier vide de root). Puis on lui donne, en agissant sur
    # « . » (l'inode vérifié, sans suivre aucun chemin du compte), le groupe du compte et les droits 0750, quels que
    # soient ceux hérités du dossier personnel (bit setgid, ACL par défaut posée par la DSI) : le compte lit et
    # récupère les fichiers avec WinSCP, mais ne peut rien y créer. Les fichiers y sont enfin déplacés par un chemin
    # relatif : rien ne peut plus être détourné.
    TRAVAIL="$(mktemp -d "${SENIORS_COPIE_TMP:-/var/tmp}/seniors-copie.XXXXXXXX")" ||
        echec "Impossible de créer un dossier de travail dans ${SENIORS_COPIE_TMP:-/var/tmp} (disque plein ?) : rien n'a été préparé."
    trap 'rm -rf -- "$TRAVAIL"' EXIT
    date_copie="$(date +%Y%m%d-%H%M)"
    install -d -m 0700 "$TRAVAIL/base" "$TRAVAIL/empreinte"
    sauvegarde="$TRAVAIL/base/seniors-copie-$date_copie.dump"
    if ! sauvegarder_sans_sessions "$sauvegarde" || [[ ! -s "$sauvegarde" ]]; then
        echec "La sauvegarde de l'instant a échoué (message ci-dessus ; la base ne répond pas ?) : rien n'a été préparé. Relancez la commande ; si le refus revient : journalctl -u postgresql -n 50."
    fi
    # Empreinte de la sauvegarde, vérifiée à l'ouverture.
    (cd "$(dirname "$sauvegarde")" && sha256sum "$(basename "$sauvegarde")") >"$TRAVAIL/empreinte/$(basename "$sauvegarde").sha256"
    tar -C / -cf - "${CONFIG#/}" | chiffrer "$TRAVAIL/seniors-cles-$date_copie.chiffre" "$phrase"
    # Avec la sauvegarde : la liste des fiches anonymisées gardée hors de la base (identifiants seuls), pour qu'une
    # base remise depuis cette copie ne fasse pas revenir ces personnes (scripts/restore.sh la réapplique).
    effacements=()
    liste_effacements="${SENIORS_ESSAI_EFFACEMENTS:-$SENIORS_EFFACEMENTS}"
    [[ -s "$liste_effacements" ]] && effacements=(-C "$(dirname "$liste_effacements")" "$(basename "$liste_effacements")")
    tar -C "$(dirname "$sauvegarde")" -cf - "$(basename "$sauvegarde")" \
        -C "$TRAVAIL/empreinte" "$(basename "$sauvegarde").sha256" "${effacements[@]}" |
        chiffrer "$TRAVAIL/seniors-sauvegarde-$date_copie.chiffre" "$phrase"
    # Relecture : chaque fichier se déchiffre avec la phrase donnée (sinon rien n'est laissé).
    for f in "$TRAVAIL"/*.chiffre; do
        dechiffrer "$f" "$phrase" | tar -tf - >/dev/null ||
            echec "Relecture impossible de $(basename "$f") : rien n'a été préparé. Relancez la commande."
    done
    rm -f -- "$sauvegarde"
    # Empreintes SHA-256 des deux fichiers chiffrés, copiées avec eux : un fichier abîmé pendant le transport ou sur
    # son support est repéré avant de l'ouvrir (--ouvrir les vérifie), sans avoir besoin de la phrase de passe.
    (cd "$TRAVAIL" && sha256sum "seniors-cles-$date_copie.chiffre" "seniors-sauvegarde-$date_copie.chiffre") \
        >"$TRAVAIL/seniors-empreintes-$date_copie.sha256"
    chown "$compte:$groupe" "$TRAVAIL"/*.chiffre "$TRAVAIL"/*.sha256
    chmod 0400 "$TRAVAIL"/*.chiffre "$TRAVAIL"/*.sha256

    dossier="$maison/$NOM_DOSSIER"
    # Le dossier personnel lui-même ne peut pas être échangé par le compte (son dossier parent est à root).
    maison_id="$(stat -L -c '%d:%i' -- "$maison")"
    # Dossier d'une copie précédente (ou nom déjà pris) : retiré. rm ne suit pas les liens symboliques.
    rm -rf -- "$dossier"
    if ! (umask 077 && mkdir -m 0700 -- "$dossier"); then
        echec "Impossible de créer le dossier $dossier (raison ci-dessus) : rien n'a été préparé. Relancez la commande ; si le refus revient, indiquez un autre compte avec --pour."
    fi
    # Codes de sortie : 1 = dossier échangé ou modifié, 2 = droits impossibles à poser, 3 = dépôt des fichiers impossible.
    rc=0
    (
        cd -P -- "$dossier" || exit 1
        [[ "$(stat -c '%u' .)" == 0 && "$(stat -c '%d:%i' ..)" == "$maison_id" &&
            -z "$(find . -mindepth 1 -maxdepth 1 -print -quit)" ]] || exit 1
        # ACL retirée d'abord (setfacl -b redonne au groupe ses droits d'origine), droits posés ensuite. Sans setfacl,
        # l'ACL reste mais chmod la borne : personne d'autre que root ne peut rien créer ici. 00750 et non 0750 :
        # chmod garde sinon le bit setgid d'un dossier.
        if command -v setfacl >/dev/null 2>&1; then setfacl -b . 2>/dev/null || true; fi
        chgrp -- "$gid" . && chmod 00750 . || exit 2
        [[ "$(stat -c '%u:%g:%a' .)" == "0:$gid:750" ]] || exit 2
        mv -- "$TRAVAIL"/*.chiffre "$TRAVAIL"/*.sha256 ./ || exit 3
        # Repère du dossier (périphérique:inode), vérifié par --fait avant de le retirer.
        stat -c '%d:%i' . >"$TRAVAIL/repere" || exit 3
    ) || rc=$?
    if [[ "$rc" -ne 0 ]]; then
        rm -rf -- "$dossier"
        case "$rc" in
            2) echec "Impossible de donner au dossier $dossier les droits voulus (à root, groupe $groupe, droits 0750) : rien n'a été laissé. Le dossier personnel de « $compte » ne garde sans doute pas les droits des fichiers (partage réseau ?) : indiquez un autre compte avec --pour, dont le dossier personnel est sur ce serveur." ;;
            3) echec "Impossible de déposer les fichiers dans $dossier (raison ci-dessus, disque plein ?) : rien n'a été laissé. Libérez de la place dans $maison, puis relancez la commande." ;;
            *) echec "Le dossier $dossier a été modifié pendant la préparation : rien n'a été laissé. Relancez la commande." ;;
        esac
    fi
    printf '%s\n%s\n' "$dossier" "$(cat "$TRAVAIL/repere")" >"$EN_ATTENTE"
    rm -rf -- "$TRAVAIL"
    trap - EXIT

    cat >&2 <<EOF

Deux fichiers chiffrés sont prêts dans $dossier :
  seniors-cles-$date_copie.chiffre        → sur le support n° 1 (les clés)
  seniors-sauvegarde-$date_copie.chiffre  → sur le support n° 2 (les données)
  seniors-empreintes-$date_copie.sha256   → sur les deux supports (empreintes, pour repérer un fichier abîmé)
1. Avec WinSCP (connexion avec le compte « $compte »), ouvrez le dossier $NOM_DOSSIER et copiez chaque fichier sur
   son support (clé USB chiffrée ou dossier du stockage chiffré de la DSI). Sur chaque support, gardez les copies
   des 5 dernières semaines et supprimez les plus anciennes (comme sur le serveur : 35 jours).
2. Rangez les deux supports à deux endroits différents, hors du bâtiment si possible. Gardez la phrase de passe sur
   papier, à l'abri, ailleurs que les supports.
3. Puis tapez ici :  seniors-copie-hors-serveur --fait
EOF
}

fait() {
    local dossier="" repere=""
    if [[ -r "$EN_ATTENTE" ]]; then
        dossier="$(sed -n 1p "$EN_ATTENTE")"
        repere="$(sed -n 2p "$EN_ATTENTE")"
    fi
    if [[ -n "$dossier" ]]; then
        # Seulement le dossier préparé par root (même inode, toujours à root) : le compte choisi a pu le renommer ou
        # le remplacer.
        if [[ "$(basename "$dossier")" == "$NOM_DOSSIER" && -d "$dossier" && ! -L "$dossier" && -n "$repere" &&
            "$(stat -c '%d:%i:%u' -- "$dossier")" == "$repere:0" ]]; then
            rm -rf -- "$dossier"
            ok "Fichiers retirés du serveur : $dossier"
        else
            attention "Le dossier $dossier a été déplacé, renommé ou remplacé : rien n'a été retiré. Supprimez vous-même les fichiers seniors-*.chiffre restés dans le dossier personnel."
        fi
    fi
    rm -f -- "$EN_ATTENTE"
    date -u +%F >"$(copie_hors_serveur_temoin)"
    mettre_a_jour_etat
    ok "Copie hors du serveur notée le $(date +%d/%m/%Y). Prochaine copie : dans une semaine, le $(date -d '+7 days' +%d/%m/%Y)."
}

verifier_empreinte() {
    # verifier_empreinte FICHIER : compare FICHIER à son empreinte, notée dans le fichier seniors-empreintes-….sha256
    # rangé à côté de lui ; arrêt si elle diffère.
    local fichier="$1" nom ligne liste
    nom="$(basename "$fichier")"
    for liste in "$(dirname "$fichier")"/seniors-empreintes-*.sha256; do
        [[ -r "$liste" ]] || continue
        ligne="$(grep -F "  $nom" "$liste" | head -n 1)" || continue
        [[ -n "$ligne" ]] || continue
        if (cd "$(dirname "$fichier")" && printf '%s\n' "$ligne" | sha256sum --check --quiet --strict >/dev/null 2>&1); then
            ok "Empreinte du fichier conforme ($(basename "$liste"))."
            return 0
        fi
        echec "Empreinte différente de celle notée dans $(basename "$liste") : $nom est abîmé ou modifié. Prenez la copie de l'autre support ou celle d'une autre semaine."
    done
    attention "Pas de fichier seniors-empreintes-….sha256 à côté de $nom : empreinte non vérifiée."
}

ouvrir() {
    local fichier="$1" phrase dossier
    [[ -f "$fichier" && -r "$fichier" ]] || echec "Fichier introuvable : $fichier"
    verifier_empreinte "$fichier"
    phrase="$(phrase_de_passe 0)"
    dossier="${SENIORS_COPIE_OUVERTURE:-/root}/seniors-copie-ouverte-$(date +%Y%m%d-%H%M%S)"
    install -d -m 0700 "$dossier"
    if ! dechiffrer "$fichier" "$phrase" | tar -C "$dossier" --no-same-owner -xf -; then
        rm -rf -- "$dossier"
        echec "Impossible d'ouvrir $fichier : phrase de passe différente de celle de la copie, ou fichier abîmé. Rien n'a été modifié."
    fi
    ok "Copie ouverte dans $dossier :"
    (cd "$dossier" && find . -type f | sed 's#^\./#  #' | sort) >&2
    if compgen -G "$dossier/seniors-*.dump" >/dev/null; then
        if ! (cd "$dossier" && sha256sum --check --quiet --strict ./*.sha256); then
            rm -rf -- "$dossier"
            echec "Empreinte de la sauvegarde différente de celle notée à la copie : copie abîmée, ne pas la restaurer. Prenez la copie d'une autre semaine."
        fi
        ok "Empreinte de la sauvegarde conforme."
        # Commande seule sur sa ligne, en retrait : copiée-collée telle quelle pendant une reconstruction.
        if [[ -f "$dossier/effacements.txt" ]]; then
            cat >&2 <<EOF
Sur un serveur reconstruit, remettez d'abord la liste des fiches anonymisées (copiez-collez la ligne suivante) :
    install -d -o seniors -g seniors -m 700 $SENIORS_EFFACEMENTS_DIR && cat $dossier/effacements.txt >> $SENIORS_EFFACEMENTS && chown seniors:seniors $SENIORS_EFFACEMENTS && chmod 600 $SENIORS_EFFACEMENTS
EOF
        fi
        cat >&2 <<EOF
Pour remettre ces données en service (application installée ; la base actuelle est remplacée), copiez-collez la
ligne suivante :
    /opt/seniors/current/scripts/restore.sh $(find "$dossier" -maxdepth 1 -type f -name 'seniors-*.dump' | sort | tail -n 1)
Puis supprimez $dossier.
EOF
    else
        cat >&2 <<EOF
Pour reconstruire le serveur : AVANT de lancer l'installation, remettez ces fichiers en place :
    install -d -m 0750 /etc/seniors && cp -a $dossier/${CONFIG#/}/. /etc/seniors/
(l'installation garde un fichier de configuration existant, donc les mêmes clés). Puis supprimez $dossier.
EOF
    fi
}

ACTION=""
CIBLE=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --pour)
            [[ -n "${2:-}" ]] || echec "--pour attend votre identifiant sur le serveur (celui de WinSCP), par exemple --pour gestion."
            ACTION=preparer
            CIBLE="$2"
            shift 2
            ;;
        --ouvrir)
            [[ -n "${2:-}" ]] || echec "--ouvrir attend le fichier .chiffre à ouvrir."
            ACTION=ouvrir
            CIBLE="$2"
            shift 2
            ;;
        --fait | --dsi | --etat)
            ACTION="${1#--}"
            shift
            ;;
        -h | --help | --aide)
            usage
            exit 0
            ;;
        *) echec "Option inconnue : $1 (voir --aide)." ;;
    esac
done
[[ -n "$ACTION" ]] || {
    usage
    exit 1
}
exiger_root
for commande in openssl tar sha256sum; do
    command -v "$commande" >/dev/null || echec "Commande absente : $commande (paquet Debian du même nom)."
done
case "$ACTION" in
    preparer) preparer "$CIBLE" ;;
    fait) fait ;;
    dsi)
        printf 'dsi %s\n' "$(date -u +%F)" >"$(copie_hors_serveur_temoin)"
        mettre_a_jour_etat
        ok "Noté : la DSI récupère elle-même chaque nuit $SAUVEGARDES et $CONFIG hors du serveur (chiffrés). Son outil doit l'alerter si une nuit manque. Pour revenir aux copies préparées ici : seniors-copie-hors-serveur --pour <identifiant>."
        ;;
    etat)
        if etat="$(copie_hors_serveur_etat)"; then
            ok "Copie hors du serveur : $etat."
        else
            attention "Copie hors du serveur : $etat. À faire : seniors-copie-hors-serveur --pour <identifiant>."
            exit 1
        fi
        ;;
    ouvrir) ouvrir "$CIBLE" ;;
esac
