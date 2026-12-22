#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — mise à jour vers la version de l'archive décompressée.
#
#     tar xzf seniors-0.2.0.tar.gz && cd seniors-0.2.0 && sudo ./deploy/upgrade.sh
#
# Déroulé : sauvegarde de la base, installation de la nouvelle version à côté de l'ancienne, arrêt de l'envoi des
# e-mails et des tâches de la nuit, migrations, bascule du lien « current », redémarrage, contrôle /sante, remise en
# route des tâches, retrait des anciennes versions (les 3 dernières sont gardées). Si le contrôle échoue, retour
# automatique à la version précédente, avec ses services. Si le script s'arrête en cours de route, il dit où il en
# est et la commande à lancer (deploy/rollback.sh --restaurer-base quand la base a déjà changé).
# Site nginx : seules les limites par adresse (débit des pages, connexions simultanées ; SENIORS_NGINX_REQUETES,
# SENIORS_NGINX_CONNEXIONS dans seniors.env), l'emplacement du lien de mot de passe hors journal, les délais de
# réception courts, l'en-tête HSTS des réponses de nginx et la version cachée sur le port 80 y sont ajoutés ou réglés ;
# ancien site gardé à côté. Visites sans le nom du site refusées (deploy/nginx/seniors-noms-inconnus.conf).
# Connexion par l'annuaire sans chiffrement réglée sans date de fin : date fixée à 90 jours et annoncée (AUT-07).
# Site nginx d'une version plus ancienne : à la fin, propose de le récrire (deploy/regler-ouverture.sh) ; jamais avec
# --oui, qui dit seulement que cela reste à faire.
# Adresse des alertes (panne et sécurité) : demandée une seule fois, si aucune n'est réglée ; jamais avec --oui.
# Options : --oui (sans question), --aide.
# =============================================================================
set -Eeuo pipefail
umask 022

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE="$(cd "$DEPLOY_DIR/.." && pwd)"
# shellcheck source=scripts/lib/commun.sh
. "$SOURCE/scripts/lib/commun.sh"
# shellcheck source=scripts/lib/reponses.sh
. "$SOURCE/scripts/lib/reponses.sh"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --oui) OUI=1; shift ;;
        --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echec "Option inconnue : $1" ;;
    esac
done
exiger_root
[[ -L "$SENIORS_COURANTE" ]] || echec "Aucune installation trouvée : utilisez deploy/assistant.sh."

ANCIENNE="$(readlink -f "$SENIORS_COURANTE")"
NOUVELLE_VERSION="$(version_de "$SOURCE")"
REPERE_BASE="$SENIORS_RACINE/.base-modifiee-par-maj"
info "Version actuelle : $(version_de "$ANCIENNE") → nouvelle : $NOUVELLE_VERSION"
confirmer "Continuer la mise à jour ?" || exit 0
# Réponse déjà donnée au script du kit (scripts/mise-a-jour-automatique.sh), sinon demandée ici ; écrite une fois la
# nouvelle version en service.
ALERTES="${SENIORS_ALERTES_EMAIL:-}"
if [[ -z "$ALERTES" && "${OUI:-0}" != "1" ]]; then ALERTES="$(question_alertes_mise_a_jour "$SOURCE")"; fi
alertes_valides "$ALERTES" || ALERTES=""

# Arrêt imprévu (migration ou contrôle en échec, disque plein…) : dire où en est le serveur et quoi faire.
ETAPE=""
TACHES_ARRETEES=0
# Base peut-être modifiée PAR CE LANCEMENT (migrations commencées) ; le repère sur le disque, lui, peut venir d'une
# mise à jour précédente.
BASE_TOUCHEE=0
UNITES_NOUVELLES=0
CIBLE=""
arret_imprevu() {
    local code=$? commande="$BASH_COMMAND" ligne="$1" en_service
    # Dans un sous-shell (installation de la version) : c'est le script principal qui fait le bilan.
    [[ "$BASH_SUBSHELL" -gt 0 ]] && exit "$code"
    trap - ERR
    [[ -n "$ETAPE" ]] || exit "$code"
    en_service="$(readlink -f "$SENIORS_COURANTE" 2>/dev/null || echo "?")"
    # Services de la nouvelle version déjà posés, mais l'ancienne toujours en service : on remet les siens.
    if [[ "$UNITES_NOUVELLES" == "1" && "$en_service" == "$ANCIENNE" ]]; then
        installer_unites_et_commandes "$ANCIENNE" || true
    fi
    printf '\n' >&2
    attention "MISE À JOUR ARRÊTÉE pendant : $ETAPE (commande en échec : « $commande », ligne $ligne)."
    attention "Version en service : $(version_de "$en_service" 2>/dev/null || echo "?") ($en_service)."
    if [[ "$BASE_TOUCHEE" == "1" ]]; then
        attention "La base de données a peut-être déjà été modifiée par la $NOUVELLE_VERSION :" \
            "ne pas laisser le site ainsi. L'envoi des e-mails et les tâches de la nuit restent arrêtés."
        attention "Commande à lancer (en root) : $CIBLE/deploy/rollback.sh --restaurer-base" \
            "(remet la copie de la base faite au début : $SAUVEGARDE)."
    else
        [[ "$TACHES_ARRETEES" == "1" ]] && { relancer_taches_de_fond || true; }
        if [[ "$en_service" == "$ANCIENNE" ]]; then
            attention "La base de données n'a pas été modifiée : l'ancienne version reste en service, rien à faire."
        else
            attention "Commande à lancer (en root) : ${CIBLE:-$SOURCE}/deploy/rollback.sh"
        fi
    fi
    attention "Envoyer ces lignes au contact technique avant de relancer la mise à jour."
    exit "$code"
}
trap 'arret_imprevu $LINENO' ERR

ETAPE="copie de la base"
info "Sauvegarde de la base avant mise à jour"
noter_effacements_avant_maj
SAUVEGARDE="$("$SOURCE/scripts/backup.sh" --prefixe avant-maj)"
ok "Sauvegarde : $SAUVEGARDE"
echo "$SAUVEGARDE" > "$SENIORS_RACINE/.derniere-sauvegarde-avant-maj"
echo "$ANCIENNE" > "$SENIORS_RACINE/.version-precedente"

ETAPE="installation de la version $NOUVELLE_VERSION"
CIBLE="$(installer_version "$SOURCE")"
# Repère lu par la mise à jour sans question (scripts/mise-a-jour-automatique.sh), par le message d'arrêt ci-dessus et
# par deploy/rollback.sh : la base change-t-elle ? Plan illisible = on le suppose (prudence). Il reste en place après
# la mise à jour : un retour arrière du code seul est alors à éviter.
rm -f "$REPERE_BASE"
if ! SENIORS_DOSSIER_GESTION="$CIBLE" gerer migrate --plan 2>/dev/null | grep -q "No planned migration operations"; then
    echo "$NOUVELLE_VERSION" > "$REPERE_BASE"
fi
ETAPE="arrêt de l'envoi des e-mails et des tâches de la nuit"
TACHES_ARRETEES=1
arreter_taches_de_fond
ETAPE="migrations de la base"
[[ -e "$REPERE_BASE" ]] && BASE_TOUCHEE=1
info "Migrations"
SENIORS_DOSSIER_GESTION="$CIBLE" gerer migrate --noinput -v 0
# Base créée par une version plus ancienne : connexion fermée aux autres rôles, comme à l'installation.
fermer_base_aux_autres_roles "$SENIORS_BASE" || attention "Base « $SENIORS_BASE » non fermée aux autres rôles."
ETAPE="contrôle de la configuration (check --deploy)"
SENIORS_DOSSIER_GESTION="$CIBLE" gerer check --deploy --fail-level ERROR >/dev/null

ETAPE="mise en service de la version $NOUVELLE_VERSION"
UNITES_NOUVELLES=1
installer_unites_et_commandes "$SOURCE"
retirer_reglages_abandonnes "$SENIORS_ENV_FICHIER"
borner_annuaire_en_clair "$SENIORS_ENV_FICHIER"
activer_version "$CIBLE"
# Une version qui ne démarre pas (restart en échec) suit le même retour automatique qu'une version qui ne répond pas.
if systemctl restart seniors.service && controle_sante; then
    relancer_taches_de_fond
    TACHES_ARRETEES=0
    ETAPE=""
    # Durée de conservation (chaque nuit, 0 h 20) : annoncer ce qui sera effacé, sans rien modifier.
    if bilan="$(gerer purger_donnees --essai 2>/dev/null)" && [[ -n "$bilan" ]]; then
        info "Conservation des données des participants, cette nuit à 0 h 20 (définitif) :"
        while IFS= read -r ligne; do printf '    %s\n' "$ligne" >&2; done <<<"$bilan"
        printf '    %s\n' "Durées réglables : Administration → « Régler la conservation des données » (profil DPO ou administrateur)." >&2
    fi
    # Site nginx : seules les protections de 1.5.2 et 1.13.1 sont ajoutées, les limites réglées (le reste est gardé tel
    # quel) ; visites sans le nom du site refusées (sauf si un autre site du serveur le fait déjà).
    # Journaux techniques : dossier et rotation des journaux du site, durée du journal du système (seniors.env).
    if DUREE_JOURNAUX="$(installer_regles_journaux "")"; then
        info "Journaux techniques : durée $DUREE_JOURNAUX"
    else
        attention "Journaux techniques : dossier ou règles non installés ($SENIORS_JOURNAUX_SITE, $SENIORS_LOGROTATE)."
    fi
    mettre_a_jour_site_nginx || true
    if [[ -e "$SENIORS_SITE_NGINX" ]]; then
        installer_noms_inconnus "$SOURCE/deploy/nginx/seniors-noms-inconnus.conf" \
            "$(relais_du_site "$SENIORS_SITE_NGINX")" || true
    fi
    regler_alertes "$ALERTES" --si-vide
    if [[ -z "$(alertes_en_place)" && ! -e "$ALERTES_REPERE" ]]; then
        attention "Aucune adresse ne reçoit les alertes de panne et de sécurité : à indiquer dans" \
            "Administration → « Régler les paramètres »."
    fi
    # État lu par la supervision, tout de suite (ensuite : chaque nuit).
    "$SENIORS_COURANTE/scripts/etat-supervision.sh" >/dev/null 2>&1 || true
    # Les 3 dernières versions sont gardées (dont celle d'avant, pour deploy/rollback.sh) ; chaque version garde son
    # environnement Python, plusieurs centaines de Mo.
    nettoyer_versions "$SENIORS_VERSIONS" 3 "$CIBLE" "$ANCIENNE" || attention "Anciennes versions non retirées."
    ok "Mise à jour vers $NOUVELLE_VERSION terminée."
    # Comptes dispensés du code de sécurité : seulement depuis le réseau de la collectivité ou une tablette reconnue.
    if comptes="$(gerer verifier_comptes_sans_code 2>/dev/null)" && [[ -n "$comptes" ]]; then
        while IFS= read -r ligne; do attention "$ligne"; done <<<"$comptes"
    fi
    # Le site nginx n'est pas récrit par la mise à jour : un site d'une version plus ancienne peut écrire un lien
    # personnel refusé dans le journal d'accès, et, derrière le relais, sert encore toute machine du réseau. Lancé par
    # le script du kit (SENIORS_MAJ_KIT), c'est lui qui pose la question.
    [[ -n "${SENIORS_MAJ_KIT:-}" ]] || proposer_ouverture || true
else
    ETAPE=""
    attention "La nouvelle version ne répond pas : retour à la version précédente."
    activer_version "$ANCIENNE"
    installer_unites_et_commandes "$ANCIENNE" || attention "Services de la version précédente non remis."
    systemctl restart seniors.service || true
    if [[ "$BASE_TOUCHEE" == "1" ]]; then
        echec "Mise à jour annulée, mais la base a déjà été modifiée par la $NOUVELLE_VERSION : l'envoi des e-mails et" \
            "les tâches de la nuit restent arrêtés. Commande à lancer (en root) :" \
            "$CIBLE/deploy/rollback.sh --restaurer-base"
    fi
    relancer_taches_de_fond || true
    echec "Mise à jour annulée : la base n'a pas été modifiée, l'ancienne version est remise en service."
fi
