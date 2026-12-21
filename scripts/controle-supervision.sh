#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — contrôle pour l'outil de supervision de la DSI (Centreon, Nagios, Zabbix, Icinga…).
#
#     seniors-controle-supervision            (installé dans /usr/local/bin ; tout compte du serveur, root inutile)
#
# Une ligne de résultat et un code de sortie, au format des greffons Nagios, que la plupart des outils de
# supervision savent lire (agent NRPE, SNMP « extend », Zabbix « system.run » ou UserParameter…) :
#   0  OK        tout va bien ;
#   2  CRITICAL  le site ne répond pas, l'état de la nuit est trop ancien ou absent (tâches de la nuit arrêtées),
#                ou le contrôle de la nuit a trouvé un problème (détail sur la ligne) ;
#   3  UNKNOWN   état illisible.
# Lit l'état écrit chaque nuit par scripts/etat-supervision.sh (/var/lib/seniors/etat-supervision.txt) et
# interroge le site sur ce serveur (http://127.0.0.1:8000/sante). Ne modifie rien.
# Options :
#   --fichier CHEMIN   autre fichier d'état
#   --sans-sante       ne pas interroger le site (quand l'outil de la DSI contrôle déjà /sante de l'extérieur)
#   --aide
# Détail : docs/exploitation/supervision.md.
# =============================================================================
set -uo pipefail
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

FICHIER="/var/lib/seniors/etat-supervision.txt"
SANTE=1
while [[ $# -gt 0 ]]; do
    case "$1" in
        --fichier)
            [[ $# -ge 2 && -n "$2" ]] || { echo "UNKNOWN - --fichier attend un chemin (voir --aide)"; exit 3; }
            FICHIER="$2"; shift 2 ;;
        --sans-sante) SANTE=0; shift ;;
        --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "UNKNOWN - option inconnue : $1 (voir --aide)"; exit 3 ;;
    esac
done
# L'état est écrit vers 0 h 20 et 1 h 30 : plus de 26 heures, les tâches de la nuit ne tournent plus.
AGE_MAX_HEURES=26

valeur() { sed -n "s/^$1=//p" "$FICHIER" | head -n 1; }

if [[ ! -r "$FICHIER" ]]; then
    echo "CRITICAL - Activités Seniors : état de la nuit absent ($FICHIER) : tâches de la nuit jamais passées ?"
    exit 2
fi
ecrit="$(valeur ecrit_le_epoch)"
if [[ ! "$ecrit" =~ ^[0-9]+$ ]]; then
    echo "UNKNOWN - Activités Seniors : état de la nuit illisible ($FICHIER)"
    exit 3
fi
age=$(( ($(date +%s) - ecrit) / 3600 ))
site="$(valeur site)"
# Mesures pour les graphiques (« label=valeur[unité];avertissement;critique »), seulement celles qui ont une valeur.
mesures=""
mesure() { [[ "$2" =~ ^[0-9]+$ ]] && mesures+="${mesures:+ }$1=$2$3"; }
mesure sauvegarde_age_heures "$(valeur sauvegarde_age_heures)" ";;26"
mesure emails_en_attente "$(valeur emails_en_attente_plus_1h)" ";;0"
mesure place_libre "$(valeur place_libre_pourcent)" "%;;10:"
problemes=()
if (( age > AGE_MAX_HEURES )); then
    problemes+=("état de la nuit vieux de $age heures (tâches de la nuit arrêtées ? systemctl status seniors-quotidien.timer)")
fi
if [[ "$SANTE" == "1" ]]; then
    reponse="$(curl -fsS --max-time 10 -H "Host: ${site:-localhost}" -H "X-Forwarded-Proto: https" \
        http://127.0.0.1:8000/sante 2>/dev/null)"
    [[ "$reponse" == "ok" ]] || problemes+=("le site ne répond pas (/sante : ${reponse:-pas de réponse})")
fi
while IFS= read -r ligne; do
    problemes+=("$ligne")
done < <(sed -n 's/^anomalie=//p' "$FICHIER")
if [[ "$(valeur etat)" != "OK" && "$(valeur etat)" != "ALERTE" ]]; then
    echo "UNKNOWN - Activités Seniors : état de la nuit illisible ($FICHIER)"
    exit 3
fi

if (( ${#problemes[@]} > 0 )); then
    texte="$(printf '%s ; ' "${problemes[@]}")"
    echo "CRITICAL - Activités Seniors : ${texte% ; }${mesures:+ | $mesures}"
    exit 2
fi
echo "OK - Activités Seniors : site, sauvegarde ($(valeur sauvegarde_age_heures) h), copie hors du serveur" \
    "($(valeur copie_hors_serveur)), e-mails, place libre ($(valeur place_libre_pourcent) %), certificat" \
    "($(valeur certificat_fin))${mesures:+ | $mesures}"
exit 0
