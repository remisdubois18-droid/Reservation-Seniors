#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — état du serveur pour l'outil de supervision de la DSI (audit du 21 décembre 2026, EXP-01).
#
# Lancé en root, sans intervention : chaque nuit après les tâches de la nuit (seniors-quotidien.service, avec
# --alerter) et après la sauvegarde de la nuit (seniors-sauvegarde.service), et par seniors-copie-hors-serveur.
# À la main :  sudo /opt/seniors/current/scripts/etat-supervision.sh
#
# Écrit /var/lib/seniors/etat-supervision.txt, lisible par tous (aucun secret, aucune donnée de participant) :
#   sauvegarde_derniere, sauvegarde_age_heures   dernière sauvegarde de la base (/var/backups/seniors)
#   copie_hors_serveur                           dernière copie hors du serveur (seniors-copie-hors-serveur)
#   emails_en_attente_plus_1h                    e-mails qui attendent de partir depuis plus d'une heure
#   place_libre_pourcent, place_libre_go         place libre du disque le plus rempli (/, sauvegardes, base)
#   certificat_fin, certificat_jours_restants    fin du certificat HTTPS de ce serveur (« gere-ailleurs » derrière
#                                                le relais de la DSI, qui le surveille)
#   etat=OK ou etat=ALERTE, puis une ligne « anomalie=… » par problème trouvé (dont une ancienne base gardée par
#   une restauration depuis plus de 7 jours).
# Seuils : sauvegarde de plus de 26 heures, copie hors du serveur de plus de 8 jours (ou jamais faite), un e-mail
# en attente depuis plus d'une heure, moins de 10 % de place libre, certificat qui expire dans moins de 21 jours.
# Le contrôle « seniors-controle-supervision » lit ce fichier pour l'outil de supervision
# (docs/exploitation/supervision.md).
#
# Note aussi, pour l'alerte de panne, les adresses qui reçoivent les alertes (/var/lib/seniors/adresses-alertes) :
# elles servent quand la base ne répond plus.
# Options :
#   --alerter   s'il y a un problème, alerte aussi par e-mail (seniors-alerte@etat.service)
#   --aide
# =============================================================================
set -Euo pipefail
umask 022

ALERTER=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --alerter) ALERTER=1; shift ;;
        --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "Option inconnue : $1 (voir --aide)" >&2; exit 1 ;;
    esac
done

# Lancé depuis l'archive : bibliothèque à côté ; sinon celle de la version en service.
LIB="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)/lib/commun.sh"
[[ -r "$LIB" ]] || LIB="/opt/seniors/current/scripts/lib/commun.sh"
# shellcheck source=scripts/lib/commun.sh
. "$LIB"
exiger_root

# SENIORS_ESSAI_* : autres emplacements, pour les essais automatiques (core/tests/test_supervision.py).
ETAT_DIR="${SENIORS_ESSAI_ETAT_DIR:-$SENIORS_ETAT_DIR}"
SAUVEGARDES="${SENIORS_ESSAI_SAUVEGARDES:-$SENIORS_SAUVEGARDES}"
SITE="${SENIORS_ESSAI_SITE_NGINX:-$SENIORS_SITE_NGINX}"
ENV_FICHIER="${SENIORS_ESSAI_ENV:-$SENIORS_ENV_FICHIER}"
DISQUES=("/" "$SAUVEGARDES" /var/lib/postgresql)
[[ -n "${SENIORS_ESSAI_DISQUES:-}" ]] && read -r -a DISQUES <<<"$SENIORS_ESSAI_DISQUES"

SEUIL_SAUVEGARDE_HEURES=26
SEUIL_PLACE_POURCENT=10
SEUIL_CERTIFICAT_JOURS=21

sql() {
    # sql REQUÊTE : une valeur lue dans la base, en lecture seule, comme la sauvegarde (compte postgres du serveur).
    if [[ -n "${SENIORS_ESSAI_SQL:-}" ]]; then
        "$SENIORS_ESSAI_SQL" "$1"
    else
        runuser -u postgres -- psql -X -q -A -t -v ON_ERROR_STOP=1 -d "$SENIORS_BASE" \
            -c "SET default_transaction_read_only = on; $1" 2>/dev/null | tail -n 1
    fi
}

ANOMALIES=()
anomalie() { ANOMALIES+=("$*"); }
maintenant="$(date +%s)"

# --- Dossier de l'état : à root, lisible par tous, jamais un lien (root y écrit) ------------------------------
[[ -L "$ETAT_DIR" ]] && { echo "$ETAT_DIR est un lien symbolique : rien n'est écrit." >&2; exit 1; }
install -d -m 0755 -o root -g root "$ETAT_DIR" || exit 1
chown root:root "$ETAT_DIR" && chmod 0755 "$ETAT_DIR" || exit 1

# --- Sauvegarde de la nuit ---------------------------------------------------------------------------------------
sauvegarde_derniere="aucune"
sauvegarde_age=""
# Sauvegardes de la nuit seulement (seniors-AAAAMMJJ-…), pas celles faites avant une mise à jour ou une restauration :
# elles masqueraient une sauvegarde de la nuit arrêtée.
derniere="$(find "$SAUVEGARDES" -maxdepth 1 -type f -name 'seniors-[0-9]*.dump' -printf '%T@\n' 2>/dev/null \
    | sort -n | tail -n 1)"
if [[ -n "$derniere" ]]; then
    derniere="${derniere%%.*}"
    sauvegarde_derniere="$(date -d "@$derniere" +%Y-%m-%dT%H:%M:%S%:z)"
    sauvegarde_age=$(( (maintenant - derniere) / 3600 ))
    (( sauvegarde_age <= SEUIL_SAUVEGARDE_HEURES )) ||
        anomalie "Sauvegarde de la base : la dernière a $sauvegarde_age heures (seniors-sauvegarde.service)"
else
    anomalie "Sauvegarde de la base : aucune dans $SAUVEGARDES (seniors-sauvegarde.service)"
fi

# --- Copie hors du serveur (EXP-02) ------------------------------------------------------------------------------
if copie="$(copie_hors_serveur_etat)"; then :; else
    [[ "$copie" == dernière* ]] && copie_texte="$copie, il y a plus de $SENIORS_COPIE_MAX_JOURS jours" || copie_texte="$copie"
    anomalie "Copie hors du serveur : $copie_texte (à faire chaque semaine : seniors-copie-hors-serveur)"
fi

# --- E-mails qui attendent depuis plus d'une heure, adresses des alertes -----------------------------------------
emails="$(sql "SELECT count(*) FROM core_emailenfile WHERE statut = 'a_envoyer' AND cree_le < now() - interval '1 hour'")"
if [[ "$emails" =~ ^[0-9]+$ ]]; then
    (( emails == 0 )) || anomalie "E-mails : $emails en attente depuis plus d'une heure (messagerie injoignable ?)"
else
    emails="inconnu"
    anomalie "Base de données : ne répond pas (e-mails en attente non comptés)"
fi
if adresses="$(sql "SELECT adresses_alertes FROM core_parametres WHERE id = 1")" && [[ "$emails" != "inconnu" ]]; then
    groupe="$SENIORS_UTILISATEUR"
    getent group "$groupe" >/dev/null 2>&1 || groupe=root
    if tmp="$(mktemp "$ETAT_DIR/.adresses.XXXXXX")"; then
        if ! { printf '%s\n' "$adresses" >"$tmp" && chgrp "$groupe" "$tmp" && chmod 0640 "$tmp" &&
            mv -f "$tmp" "$ETAT_DIR/adresses-alertes"; }; then
            rm -f "$tmp"
        fi
    fi
fi

# --- Anciennes bases gardées par une restauration (données personnelles) -----------------------------------------
# scripts/restore.sh garde l'ancienne base quelques jours (seniors_avant_restauration_AAAAMMJJHHMMSS) : au-delà de
# 7 jours, elle doit être supprimée (restore.sh --nettoyer). Base injoignable : déjà signalée plus haut.
bases_gardees="$(sql "SELECT count(*) FROM pg_database WHERE datname ~ '^${SENIORS_BASE}_(avant_)?restauration_[0-9]{14}\$'
    AND to_timestamp(right(datname, 14), 'YYYYMMDDHH24MISS') < now() - interval '7 days'")"
if [[ "$bases_gardees" =~ ^[0-9]+$ ]] && (( bases_gardees > 0 )); then
    anomalie "Restauration : $bases_gardees ancienne(s) base(s) gardée(s) depuis plus de 7 jours (données personnelles) :" \
        "à supprimer avec $SENIORS_COURANTE/scripts/restore.sh --nettoyer"
fi

# --- Place libre : le disque le plus rempli -----------------------------------------------------------------------
place_pourcent=""
place_go=""
place_point=""
for chemin in "${DISQUES[@]}"; do
    [[ -e "$chemin" ]] || continue
    read -r point utilise dispo < <(df -P -k "$chemin" 2>/dev/null | awk 'NR == 2 { sub("%", "", $5); print $6, $5, $4 }')
    [[ "$utilise" =~ ^[0-9]+$ ]] || continue
    libre=$(( 100 - utilise ))
    if [[ -z "$place_pourcent" ]] || (( libre < place_pourcent )); then
        place_pourcent="$libre"
        place_go=$(( dispo / 1048576 ))
        place_point="$point"
    fi
done
if [[ -n "$place_pourcent" ]] && (( place_pourcent < SEUIL_PLACE_POURCENT )); then
    anomalie "Place libre : $place_pourcent % sur $place_point ($place_go Go)"
fi

# --- Certificat HTTPS de ce serveur --------------------------------------------------------------------------------
certificat_fin="gere-ailleurs"
certificat_jours=""
fichier_certificat=""
if [[ -r "$SITE" ]]; then
    fichier_certificat="$(sed -n 's/^[[:space:]]*ssl_certificate[[:space:]]\{1,\}\([^;[:space:]]\{1,\}\)[[:space:]]*;.*/\1/p' \
        "$SITE" | head -n 1)"
fi
if [[ -n "${SENIORS_ESSAI_CERTIFICAT:-}" ]]; then fichier_certificat="$SENIORS_ESSAI_CERTIFICAT"; fi
if [[ -n "$fichier_certificat" ]]; then
    fin="$(openssl x509 -enddate -noout -in "$fichier_certificat" 2>/dev/null | sed 's/^notAfter=//')"
    if [[ -n "$fin" ]] && fin_s="$(date -d "$fin" +%s 2>/dev/null)"; then
        certificat_fin="$(date -d "@$fin_s" +%Y-%m-%d)"
        certificat_jours=$(( (fin_s - maintenant) / 86400 ))
        if (( fin_s <= maintenant )); then
            anomalie "Certificat HTTPS : expiré depuis le $(date -d "@$fin_s" +%d/%m/%Y)"
        elif (( certificat_jours < SEUIL_CERTIFICAT_JOURS )); then
            anomalie "Certificat HTTPS : expire le $(date -d "@$fin_s" +%d/%m/%Y) (dans $certificat_jours jours)"
        fi
    else
        certificat_fin="illisible"
        anomalie "Certificat HTTPS : illisible ($fichier_certificat)"
    fi
fi

# --- Écriture (fichier temporaire dans le dossier de root, puis remplacement d'un coup) ---------------------------
site_nom="$(sed -n 's/^SENIORS_ALLOWED_HOSTS=[[:space:]]*\([^,[:space:]]*\).*/\1/p' "$ENV_FICHIER" 2>/dev/null | head -n 1)"
etat="OK"
(( ${#ANOMALIES[@]} == 0 )) || etat="ALERTE"
tmp="$(mktemp "$ETAT_DIR/.etat.XXXXXX")" || exit 1
{
    echo "# Activités Seniors — état du serveur pour la supervision (docs/exploitation/supervision.md). Aucun secret."
    echo "ecrit_le=$(date -d "@$maintenant" +%Y-%m-%dT%H:%M:%S%:z)"
    echo "ecrit_le_epoch=$maintenant"
    echo "serveur=$(hostname)"
    echo "site=$site_nom"
    echo "version=$( (tr -d '[:space:]' <"$SENIORS_COURANTE/VERSION") 2>/dev/null)"
    echo "sauvegarde_derniere=$sauvegarde_derniere"
    echo "sauvegarde_age_heures=$sauvegarde_age"
    echo "copie_hors_serveur=$copie"
    echo "emails_en_attente_plus_1h=$emails"
    echo "place_libre_pourcent=$place_pourcent"
    echo "place_libre_go=$place_go"
    echo "place_libre_point=$place_point"
    echo "certificat_fin=$certificat_fin"
    echo "certificat_jours_restants=$certificat_jours"
    echo "etat=$etat"
    for ligne in "${ANOMALIES[@]}"; do echo "anomalie=$ligne"; done
} >"$tmp"
if ! { chmod 0644 "$tmp" && mv -f "$tmp" "$ETAT_DIR/etat-supervision.txt"; }; then
    rm -f "$tmp"
    exit 1
fi

if [[ "$etat" == "OK" ]]; then
    echo "État pour la supervision : OK ($ETAT_DIR/etat-supervision.txt)."
else
    echo "État pour la supervision : ${#ANOMALIES[@]} problème(s) ($ETAT_DIR/etat-supervision.txt) :"
    printf '  - %s\n' "${ANOMALIES[@]}"
    if [[ "$ALERTER" == "1" && -d /run/systemd/system && -z "${SENIORS_ESSAI_ETAT_DIR:-}" ]]; then
        systemctl start --no-block seniors-alerte@etat.service || true
    fi
fi
exit 0
