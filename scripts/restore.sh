#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — restauration de la base à partir d'une copie de sécurité.
#
#     sudo /opt/seniors/current/scripts/restore.sh /var/backups/seniors/seniors-20261110-013000.dump
#     sudo /opt/seniors/current/scripts/restore.sh --nettoyer      (anciennes bases gardées par les restaurations)
#
# ATTENTION : tout ce qui a été saisi après la copie est perdu.
# Déroulé :
#   1. l'empreinte SHA-256 de la copie (seniors-….dump.sha256, écrite avec chaque sauvegarde) est vérifiée ;
#   2. l'application est arrêtée et l'état actuel est copié par précaution (préfixe « avant-restauration ») : si
#      cette copie échoue, RIEN n'est changé et l'application est relancée (sauf option --sans-copie-prealable) ;
#   3. la copie est restaurée dans une base temporaire, avec le compte de l'application (jamais « postgres »), en
#      une seule transaction, arrêt à la première erreur : la base en service n'est pas touchée ;
#   4. seulement si tout a réussi, les noms sont échangés : la base restaurée prend la place de la base en service,
#      qui est GARDÉE sous le nom seniors_avant_restauration_<date> (à supprimer après quelques jours :
#      --nettoyer ; la supervision le rappelle au-delà de 7 jours) ;
#   5. migrations, fiches anonymisées à la demande des personnes depuis la copie anonymisées de nouveau (liste gardée
#      hors de la base : /var/lib/seniors-effacements/effacements.txt), contrôle de la clé du serveur
#      (SENIORS_TOTP_KEY) sur les secrets restaurés ; si une étape échoue, l'ancienne base est remise en service ;
#   6. redémarrage et contrôle de l'application.
# Les bases créées ici sont fermées à tout autre rôle que leur propriétaire (REVOKE CONNECT … FROM PUBLIC).
# Options :
#   --sans-copie-prealable  continuer même si la copie de précaution échoue (disque plein, par exemple ; l'ancienne
#                           base reste gardée sous un autre nom)
#   --sans-empreinte        restaurer une copie qui n'a pas de fichier .sha256 à côté d'elle (copie d'avant la 1.18.1)
#   --sans-redemarrage      ne pas redémarrer (utilisée par deploy/rollback.sh, qui fait la suite lui-même)
#   --nettoyer              lister les bases gardées par les restaurations et proposer de supprimer chacune
#   --oui                   ne pas poser de question
#   --aide
# Procédure et essai de restauration : docs/exploitation/sauvegarde-restauration.md.
# =============================================================================
set -Eeuo pipefail
umask 077

SCRIPTS_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
# shellcheck source=scripts/lib/commun.sh
. "$SCRIPTS_DIR/lib/commun.sh"

FICHIER=""
REDEMARRER=1
SANS_COPIE=0
SANS_EMPREINTE=0
NETTOYER=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --sans-redemarrage) REDEMARRER=0; shift ;;
        --sans-copie-prealable) SANS_COPIE=1; shift ;;
        --sans-empreinte) SANS_EMPREINTE=1; shift ;;
        --nettoyer) NETTOYER=1; shift ;;
        --oui) OUI=1; shift ;;
        --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        -*) echec "Option inconnue : $1 (voir --aide)." ;;
        *)
            [[ -z "$FICHIER" ]] || echec "Une seule copie peut être indiquée (voir --aide)."
            FICHIER="$1"; shift ;;
    esac
done
exiger_root
if ! nom_de_base_valide "$SENIORS_BASE" || ! nom_de_base_valide "$SENIORS_UTILISATEUR"; then
    echec "Nom de base ou de compte invalide : rien n'a été changé."
fi

# =============================================================================
# Nettoyage des anciennes bases gardées par les restaurations
# =============================================================================
if [[ "$NETTOYER" == "1" ]]; then
    [[ -z "$FICHIER" ]] || echec "--nettoyer ne prend pas de copie (voir --aide)."
    LISTE="$(bases_mises_de_cote)" || echec "PostgreSQL ne répond pas : rien n'a été supprimé."
    if [[ -z "$LISTE" ]]; then
        ok "Aucune base gardée par une restauration : rien à supprimer."
        exit 0
    fi
    SUPPRIMEES=0
    # Liste lue par le descripteur 4 : l'entrée standard reste au clavier pour les questions.
    while IFS='|' read -r -u 4 nom note taille; do
        nom_de_base_mise_de_cote "$nom" || continue
        note="${note#"$SENIORS_PREFIXE_MISE_DE_COTE"}"
        info "Base « $nom » ($taille) : ${note:-gardée par une restauration}."
        if confirmer "Supprimer la base « $nom » (elle contient des données personnelles) ?"; then
            pg_admin -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$nom'" >/dev/null
            pg_admin -c "DROP DATABASE \"$nom\"" >/dev/null
            ok "Base « $nom » supprimée."
            SUPPRIMEES=$((SUPPRIMEES + 1))
        else
            info "Base « $nom » gardée."
        fi
    done 4<<<"$LISTE"
    ok "$SUPPRIMEES base(s) supprimée(s). La base en service « $SENIORS_BASE » n'a pas été touchée."
    exit 0
fi

# =============================================================================
# Contrôles de la copie (rien n'est encore changé)
# =============================================================================
[[ -n "$FICHIER" ]] || echec "Indiquez la copie à restaurer (voir --aide)."
[[ -f "$FICHIER" && -r "$FICHIER" ]] || echec "Copie introuvable : $FICHIER"
FICHIER="$(readlink -f "$FICHIER")"
if [[ -f "$FICHIER.sha256" ]]; then
    empreinte_copie_conforme "$FICHIER" \
        || echec "Empreinte SHA-256 différente de celle notée à la sauvegarde : copie abîmée ou modifiée, ne pas la \
restaurer. Prenez une autre copie. Rien n'a été changé."
    ok "Empreinte SHA-256 de la copie conforme."
elif [[ "$SANS_EMPREINTE" == "1" ]]; then
    attention "Aucune empreinte à côté de la copie ($FICHIER.sha256) : restauration sans vérification (--sans-empreinte)."
else
    echec "Aucune empreinte à côté de la copie ($FICHIER.sha256) : son intégrité ne peut pas être vérifiée. Prenez une \
copie qui a la sienne, ou relancez avec --sans-empreinte si vous êtes sûr de son origine. Rien n'a été changé."
fi
pg_restore --list "$FICHIER" >/dev/null 2>&1 || echec "Copie illisible par pg_restore : $FICHIER. Rien n'a été changé."

DATE_REPERE="$(date +%Y%m%d%H%M%S)"
BASE_TEMPORAIRE="${SENIORS_BASE}_restauration_${DATE_REPERE}"
ANCIENNE_BASE="${SENIORS_BASE}_avant_restauration_${DATE_REPERE}"
if ! nom_de_base_valide "$BASE_TEMPORAIRE" || ! nom_de_base_valide "$ANCIENNE_BASE"; then
    echec "Nom de base invalide : rien n'a été changé."
fi

attention "La base « $SENIORS_BASE » va être remplacée par $FICHIER : ce qui a été saisi depuis sera perdu."
attention "L'ancienne base sera gardée sous le nom « $ANCIENNE_BASE » (à supprimer après quelques jours : --nettoyer)."
confirmer "Confirmez-vous la restauration ?" || exit 0

# Copie ouverte dès maintenant : la copie de précaution (backup.sh) purge les copies anciennes du dossier des
# sauvegardes ; celle que l'on restaure reste lisible même si elle en fait partie.
exec 3<"$FICHIER"

# Étape atteinte, pour la sortie (a_la_sortie) : avant (rien de changé), arret (application arrêtée), temporaire (base
# temporaire créée), echange (base restaurée en service, suite pas finie), fini.
PHASE="avant"
PID_PRINCIPAL=$BASHPID
SAUVEGARDES_ARRETEES=()

dire() {
    # Message qui ne peut pas faire échouer la sortie (terminal fermé, tuyau coupé).
    attention "$@" || true
}

relancer_si_demande() {
    # Remet l'application en route (sauf --sans-redemarrage : l'appelant s'en charge) et les copies de la base.
    if [[ "$REDEMARRER" == "1" ]]; then
        systemctl start seniors.service seniors-emails.timer seniors-quotidien.timer 2>/dev/null || true
    fi
    relancer_sauvegardes
}

relancer_sauvegardes() {
    local minuteur
    for minuteur in "${SAUVEGARDES_ARRETEES[@]}"; do
        systemctl start "$minuteur" 2>/dev/null || true
    done
    SAUVEGARDES_ARRETEES=()
}

a_la_sortie() {
    # Toute sortie avant la fin (echec, erreur, Ctrl-C, terminal fermé) : remet l'état d'avant selon l'étape atteinte.
    # Ni « set -e » ni signal ne doivent l'interrompre : elle va jusqu'au bout.
    local code=$?
    [[ "$BASHPID" == "$PID_PRINCIPAL" ]] || return 0
    set +e
    trap '' HUP INT TERM PIPE
    trap - EXIT
    case "$PHASE" in
        arret)
            relancer_si_demande ;;
        temporaire)
            pg_admin -c "DROP DATABASE IF EXISTS \"$BASE_TEMPORAIRE\" WITH (FORCE)" >/dev/null 2>&1
            relancer_si_demande ;;
        echange)
            # La base restaurée peut contenir des personnes à anonymiser de nouveau : jamais laissée en service.
            dire "Restauration interrompue : retour à la base d'avant."
            systemctl stop seniors.service 2>/dev/null
            if remettre_ancienne_base "$ANCIENNE_BASE" "$BASE_TEMPORAIRE" 2>/dev/null; then
                relancer_si_demande
                dire "L'ancienne base est de nouveau en service : rien n'a été changé. Corrigez la cause (message plus \
haut), puis relancez la restauration."
            else
                # Le service ne doit pas repartir seul (redémarrage du serveur) sur la base restaurée.
                systemctl disable seniors.service >/dev/null 2>&1
                dire "Retour impossible : l'application reste arrêtée et ne redémarrera pas seule. Vérifiez à la main \
les bases « $SENIORS_BASE » et « $ANCIENNE_BASE » (runuser -u postgres -- psql -l), puis « systemctl enable --now \
seniors.service »."
            fi ;;
    esac
    if [[ "$PHASE" != "avant" && "$PHASE" != "fini" && "$code" == "0" ]]; then code=1; fi
    exit "$code"
}
trap a_la_sortie EXIT

PHASE="arret"
systemctl stop seniors.service seniors-emails.timer seniors-quotidien.timer \
    seniors-emails.service seniors-quotidien.service 2>/dev/null || true
# Copies de la nuit et de la journée suspendues pendant la restauration : une copie lancée pendant l'échange serait
# coupée, ou copierait la base restaurée avant que les effacements soient refaits.
for minuteur in seniors-sauvegarde.timer seniors-sauvegarde-horaire.timer; do
    if systemctl is-active --quiet "$minuteur" 2>/dev/null; then
        systemctl stop "$minuteur" 2>/dev/null && SAUVEGARDES_ARRETEES+=("$minuteur")
    fi
done

# Personnes effacées depuis la copie : toutes notées avant de quitter la base en service. N'empêche pas de restaurer une
# base perdue.
completer_liste_effacements || attention "Base en service illisible : seuls les effacements déjà notés dans \
$SENIORS_EFFACEMENTS seront refaits."

# =============================================================================
# Copie de précaution de l'état actuel
# =============================================================================
info "Copie de l'état actuel, par précaution"
if ! "$SCRIPTS_DIR/backup.sh" --prefixe avant-restauration >/dev/null; then
    if [[ "$SANS_COPIE" == "1" ]]; then
        attention "Copie de précaution impossible : restauration poursuivie (--sans-copie-prealable). L'ancienne base \
reste gardée sous le nom « $ANCIENNE_BASE »."
    else
        echec "Copie de précaution impossible (message plus haut : place libre ?) : rien n'a été changé. Corrigez la \
cause, ou relancez avec --sans-copie-prealable (l'ancienne base reste de toute façon gardée sous un autre nom)."
    fi
fi

# =============================================================================
# Restauration dans une base temporaire (la base en service n'est pas touchée)
# =============================================================================
info "Restauration dans la base temporaire « $BASE_TEMPORAIRE »"
PHASE="temporaire"
creer_base_fermee "$BASE_TEMPORAIRE" "base temporaire d'une restauration du $(date +%d/%m/%Y)" \
    || echec "Base temporaire impossible à créer : rien n'a été changé."
# Compte de l'application (jamais « postgres ») : une copie fabriquée ne peut rien faire de plus que l'application.
# Une seule transaction, arrêt à la première erreur : une copie abîmée ne laisse pas une base à moitié remplie.
if ! runuser -u "$SENIORS_UTILISATEUR" -- pg_restore --no-owner --no-acl --single-transaction --exit-on-error \
    --dbname="$BASE_TEMPORAIRE" <&3; then
    echec "Restauration impossible (message plus haut) : la base en service « $SENIORS_BASE » n'a pas été touchée, \
la base temporaire est supprimée. Prenez une autre copie."
fi
exec 3<&-
ok "Copie restaurée dans la base temporaire."

# =============================================================================
# Échange des noms
# =============================================================================
info "Mise en service de la base restaurée"
echanger_bases "$BASE_TEMPORAIRE" "$ANCIENNE_BASE" \
    || echec "Échange des bases impossible (base encore utilisée ?) : la base en service « $SENIORS_BASE » n'a pas été \
touchée."
PHASE="echange"
ok "Base restaurée. Ancienne base gardée sous le nom « $ANCIENNE_BASE »."

if [[ "$REDEMARRER" == "0" ]]; then
    # Retour arrière : deploy/rollback.sh réapplique les effacements avec la version remise en service, puis redémarre.
    PHASE="fini"
    relancer_sauvegardes
    attention "Effacements pas encore réappliqués : avant de redémarrer l'application, lancez « seniors-manage \
reappliquer_effacements » (deploy/rollback.sh le fait lui-même)."
    exit 0
fi

# =============================================================================
# Suite : migrations, effacements, clé du serveur. Un échec remet l'ancienne base en service (a_la_sortie).
# =============================================================================
gerer migrate --noinput -v 0 || echec "Migrations impossibles (message plus haut)."
info "Effacements demandés par les personnes : réapplication"
gerer reappliquer_effacements || echec "Effacements non réappliqués (message plus haut) : la base restaurée n'est pas \
mise en service."
CLE_ILLISIBLE=0
if [[ -f "$SENIORS_COURANTE/core/management/commands/verifier_cle.py" ]]; then
    info "Contrôle de la clé du serveur sur les secrets restaurés"
    # Ne bloque pas : la base restaurée reste utilisable, la bonne clé peut être remise ensuite.
    gerer verifier_cle || CLE_ILLISIBLE=1
fi
PHASE="fini"
trap - EXIT

systemctl start seniors.service seniors-emails.timer seniors-quotidien.timer
relancer_sauvegardes
if controle_sante; then
    ok "L'application répond."
else
    echec "L'application ne répond pas : journalctl -u seniors -n 50. L'ancienne base est gardée sous le nom \
« $ANCIENNE_BASE »."
fi
if [[ "$CLE_ILLISIBLE" == "1" ]]; then
    attention "Clé du serveur différente de celle de la base restaurée (message plus haut) : remettez la clé d'origine \
(SENIORS_TOTP_KEY) dans $SENIORS_ENV_FICHIER, puis « systemctl restart seniors ». Sinon les agents ne peuvent plus \
entrer leur code."
fi
info "Quand tout est vérifié (sous quelques jours : elle contient des données personnelles), supprimez l'ancienne \
base : $SENIORS_COURANTE/scripts/restore.sh --nettoyer"
