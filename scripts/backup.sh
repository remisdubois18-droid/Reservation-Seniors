#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — copie de sécurité de la base (format personnalisé de pg_dump, compressé).
#
#     sudo /opt/seniors/current/scripts/backup.sh          (lancé aussi chaque nuit par seniors-sauvegarde.timer)
#
# Écrit /var/backups/seniors/seniors-AAAAMMJJ-HHMMSS.dump (lisible par root seul) et son empreinte SHA-256
# (seniors-….dump.sha256, à vérifier avant une restauration : sha256sum -c), puis affiche le chemin de la copie.
# Jamais copiés : les sessions ouvertes (table django_session : des sessions déjà passées par la double
# authentification, qu'une copie volée ou une restauration ferait revivre) et leur reflet core_sessionagent (adresse
# IP et appareil, gardés seulement le temps de la session). Les agents se reconnectent après une restauration.
# Avant de commencer : retire les restes d'une copie interrompue (*.partiel) et vérifie la place libre (500 Mo au
# moins, ou deux fois la dernière copie si c'est plus ; variable SENIORS_SAUVEGARDE_MIN_LIBRE_MO). Une seule copie à
# la fois : une copie demandée pendant une autre attend sa fin.
# Garde les copies des 35 derniers jours (variable SENIORS_GARDER_JOURS) ; les copies faites dans la journée
# (--horaire, quand la copie toutes les heures est activée : deploy/regler-sauvegarde.sh) sont gardées 48 heures.
# Garde aussi la dernière copie de la liste des fiches anonymisées (/var/backups/seniors/effacements.txt).
# La configuration du serveur (/etc/seniors/seniors.env, qui contient les clés) n'est PAS dans cette copie :
# sauvegardez-la à part (docs/exploitation/sauvegarde-restauration.md).
# Options : --prefixe TEXTE (ex. « avant-maj »), --horaire, --aide.
# =============================================================================
set -Eeuo pipefail
umask 077

# shellcheck source=scripts/lib/commun.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/commun.sh"

PREFIXE="seniors"
while [[ $# -gt 0 ]]; do
    case "$1" in
        --prefixe) PREFIXE="seniors-${2:-}"; shift 2 ;;
        --horaire) PREFIXE="seniors-horaire"; shift ;;
        --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echec "Option inconnue : $1" ;;
    esac
done
exiger_root
MIN_LIBRE_MO="${SENIORS_SAUVEGARDE_MIN_LIBRE_MO:-500}"
GARDER_JOURS="${SENIORS_GARDER_JOURS:-35}"
[[ "$MIN_LIBRE_MO" =~ ^[0-9]+$ && "$GARDER_JOURS" =~ ^[0-9]+$ && "$GARDER_JOURS" -ge 1 ]] \
    || echec "Réglage invalide : SENIORS_SAUVEGARDE_MIN_LIBRE_MO et SENIORS_GARDER_JOURS sont des nombres entiers."
install -d -m 700 "$SENIORS_SAUVEGARDES"

# Une seule copie à la fois (la copie d'avant une mise à jour peut tomber pendant celle de la nuit) : la seconde
# attend, 30 minutes au plus.
exec 8>"$SENIORS_SAUVEGARDES/.verrou"
if command -v flock >/dev/null 2>&1; then
    flock -w 1800 8 || echec "Une autre copie de la base est en cours depuis plus de 30 minutes : aucune copie faite."
fi

# Restes d'une copie interrompue (serveur arrêté, disque plein) : la purge ne les voit pas.
while IFS= read -r reste; do
    [[ -n "$reste" ]] && attention "Reste d'une copie interrompue supprimé : $reste"
done < <(retirer_copies_partielles "$SENIORS_SAUVEGARDES")

EXIGE_MO="$(place_exigee_mo "$SENIORS_SAUVEGARDES" "$MIN_LIBRE_MO")"
LIBRE_MO="$(place_libre_mo "$SENIORS_SAUVEGARDES")"
[[ "$LIBRE_MO" =~ ^[0-9]+$ ]] || echec "Place libre illisible dans $SENIORS_SAUVEGARDES : aucune copie faite."
if [[ "$LIBRE_MO" -lt "$EXIGE_MO" ]]; then
    echec "Place insuffisante dans $SENIORS_SAUVEGARDES : $LIBRE_MO Mo libres, $EXIGE_MO Mo exigés. Aucune copie faite."
fi

FICHIER="$SENIORS_SAUVEGARDES/$PREFIXE-$(date +%Y%m%d-%H%M%S).dump"
PARTIEL="$FICHIER.partiel"
trap 'rm -f -- "$PARTIEL"' EXIT
runuser -u postgres -- pg_dump --format=custom --no-owner --exclude-table-data=django_session \
    --exclude-table-data=core_sessionagent --dbname="$SENIORS_BASE" > "$PARTIEL"
# Vérification avant de lui donner son nom définitif : lisible par pg_restore, avec des données.
TABLE_DES_MATIERES="$(pg_restore --list "$PARTIEL" 2>/dev/null)" || echec "Copie illisible : aucune copie faite."
grep -q 'TABLE DATA' <<<"$TABLE_DES_MATIERES" || echec "Copie sans aucune donnée : aucune copie faite."
# Empreinte écrite AVANT de donner son nom à la copie : une copie définitive a toujours la sienne (une empreinte
# restée seule après un arrêt est retirée par le passage suivant).
EMPREINTE="$(sha256sum < "$PARTIEL" | cut -c1-64)"
printf '%s  %s\n' "$EMPREINTE" "$(basename "$FICHIER")" > "$FICHIER.sha256"
mv -- "$PARTIEL" "$FICHIER"
# Liste des fiches anonymisées (identifiants seuls, hors de la base) : dernière copie à côté des sauvegardes, pour
# un nouveau serveur (docs/exploitation/sauvegarde-restauration.md).
if [[ -f "$SENIORS_EFFACEMENTS" ]]; then
    install -m 600 "$SENIORS_EFFACEMENTS" "$SENIORS_SAUVEGARDES/effacements.txt"
fi
find "$SENIORS_SAUVEGARDES" -maxdepth 1 -name 'seniors-*.dump' -mtime +"$GARDER_JOURS" -delete
purger_copies_horaires "$SENIORS_SAUVEGARDES" 48 >/dev/null
retirer_empreintes_orphelines "$SENIORS_SAUVEGARDES"
echo "$FICHIER"
