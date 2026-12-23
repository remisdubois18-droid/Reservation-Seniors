#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — retour à la version précédente.
#
#     sudo /opt/seniors/current/deploy/rollback.sh                    # code seulement
#     sudo /opt/seniors/current/deploy/rollback.sh --restaurer-base   # code + base d'avant la mise à jour
#
# Sans option, seul le code revient en arrière (suffisant si la mise à jour n'a pas modifié la base).
# Avec --restaurer-base, la base est remise dans l'état de la sauvegarde faite par upgrade.sh juste avant la
# mise à jour : les saisies faites depuis sont PERDUES (le script le rappelle et demande confirmation).
# Si la dernière mise à jour a modifié la base (repère /opt/seniors/.base-modifiee-par-maj), le retour du code seul
# laisse l'ancienne version sur une base qu'elle ne connaît pas : le script le dit et demande confirmation.
# Les services systemd et les commandes (seniors-manage…) de la version remise en service sont remis avec elle.
# Options : --version DOSSIER (version précise), --oui, --aide.
# =============================================================================
set -Eeuo pipefail

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/lib/commun.sh
. "$DEPLOY_DIR/../scripts/lib/commun.sh"

RESTAURER=0
VERSION_CIBLE=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --restaurer-base) RESTAURER=1; shift ;;
        --version) VERSION_CIBLE="${2:-}"; shift 2 ;;
        --oui) OUI=1; shift ;;
        --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echec "Option inconnue : $1" ;;
    esac
done
exiger_root

if [[ -z "$VERSION_CIBLE" ]]; then
    [[ -f "$SENIORS_RACINE/.version-precedente" ]] || echec "Version précédente inconnue : utilisez --version."
    VERSION_CIBLE="$(cat "$SENIORS_RACINE/.version-precedente")"
fi
[[ -d "$VERSION_CIBLE" ]] || VERSION_CIBLE="$SENIORS_VERSIONS/$VERSION_CIBLE"
[[ -d "$VERSION_CIBLE" ]] || echec "Version introuvable : $VERSION_CIBLE"

REPERE_BASE="$SENIORS_RACINE/.base-modifiee-par-maj"
# Chemin réel, relevé avant que /opt/seniors/current change : l'ancienne version ne connaît pas toujours --nettoyer.
SCRIPT_RESTAURATION="$(readlink -f "$DEPLOY_DIR/..")/scripts/restore.sh"
REFUS_EFFACEMENTS="Retour avec la base impossible vers $(version_de "$VERSION_CIBLE") : des fiches ont été anonymisées \
depuis la mise à jour ($SENIORS_EFFACEMENTS), ou la base ne répond pas pour le vérifier, et cette version ne sait pas \
refaire ces effacements. Rien n'a été changé. Faites le retour arrière sans --restaurer-base, ou demandez à l'auteur."
if [[ "$RESTAURER" == "1" ]] && ! sait_reappliquer_effacements "$VERSION_CIBLE" && effacements_depuis_la_maj; then
    # La base d'avant la mise à jour ferait revenir des personnes anonymisées depuis, et cette version ne sait pas
    # refaire leur effacement : rien n'est changé. Les fiches déjà anonymisées avant la mise à jour le sont aussi dans la
    # copie : elles n'empêchent pas ce retour.
    echec "$REFUS_EFFACEMENTS"
fi
info "Retour à $(version_de "$VERSION_CIBLE") ($VERSION_CIBLE)"
if [[ "$RESTAURER" == "0" && -e "$REPERE_BASE" ]]; then
    attention "La mise à jour vers la $(tr -d '[:space:]' <"$REPERE_BASE") a modifié la base de données : revenir au" \
        "code seul laisse l'ancienne version sur une base qu'elle ne connaît pas (erreurs, e-mails en échec, liens" \
        "personnels déjà envoyés refusés)."
    attention "Pour revenir à l'état d'avant la mise à jour : $DEPLOY_DIR/rollback.sh --restaurer-base"
    confirmer "Revenir quand même au code seul, sans restaurer la base ?" || exit 0
fi
confirmer "Continuer ?" || exit 0
if [[ "$RESTAURER" == "1" ]]; then
    [[ -f "$SENIORS_RACINE/.derniere-sauvegarde-avant-maj" ]] \
        || echec "Copie d'avant la mise à jour inconnue : restaurez une copie de /var/backups/seniors avec scripts/restore.sh."
    SAUVEGARDE="$(cat "$SENIORS_RACINE/.derniere-sauvegarde-avant-maj")"
    [[ -f "$SAUVEGARDE" ]] || echec "Copie d'avant la mise à jour introuvable : $SAUVEGARDE"
    attention "La base va être remise à l'état du $(stat -c %y "$SAUVEGARDE" | cut -d. -f1) : les saisies faites depuis seront perdues."
    confirmer "Restaurer la base ?" || exit 0
    OPTIONS_RESTAURATION=(--sans-redemarrage)
    if [[ ! -f "$SAUVEGARDE.sha256" ]]; then
        # Copie faite par une mise à jour d'avant la 1.18.1 : pas d'empreinte. Copie notée par upgrade.sh lui-même.
        attention "Copie d'avant la mise à jour sans empreinte (version d'avant la 1.18.1) : restaurée sans vérification."
        OPTIONS_RESTAURATION+=(--sans-empreinte)
    fi
    # Plus rien ne peut anonymiser une fiche à partir d'ici : contrôle refait (le site restait ouvert pendant les
    # questions), et liste des effacements complétée pour la version qui sait les refaire.
    systemctl stop seniors.service seniors-emails.timer seniors-quotidien.timer seniors-emails.service \
        seniors-quotidien.service
    REFUS=""
    if sait_reappliquer_effacements "$VERSION_CIBLE"; then
        completer_liste_effacements || REFUS="Liste des effacements impossible à compléter ($SENIORS_EFFACEMENTS) : des \
personnes effacées pourraient revenir avec la copie. Rien n'a été changé."
    elif effacements_depuis_la_maj; then
        REFUS="$REFUS_EFFACEMENTS"
    fi
    if [[ -n "$REFUS" ]]; then
        systemctl start seniors.service
        relancer_taches_de_fond
        echec "$REFUS"
    fi
    if ! OUI=1 "$DEPLOY_DIR/../scripts/restore.sh" "$SAUVEGARDE" "${OPTIONS_RESTAURATION[@]}"; then
        # restore.sh ne touche la base en service que si tout a réussi : la version actuelle repart, sur sa base.
        systemctl start seniors.service
        relancer_taches_de_fond
        echec "Base non restaurée (message plus haut) : rien n'a été changé, la version actuelle est remise en route."
    fi
    rm -f "$REPERE_BASE"
fi
if [[ "$RESTAURER" == "0" && ! -f "$VERSION_CIBLE/core/services/emails_agents.py" ]]; then
    # Version d'avant 1.5.2 : elle ne saurait pas envoyer les e-mails aux collègues restés en file (lien fabriqué au
    # moment de l'envoi) ; ils sont retirés de la file avant le retour.
    # Rien ne doit plus mettre d'e-mail en file pendant le retour : minuterie, envoi en cours et application
    # arrêtés (l'application redémarre juste après, dans l'ancienne version).
    systemctl stop seniors-emails.timer seniors-emails.service seniors.service
    gerer retirer_emails_agents || attention "E-mails aux collègues non retirés de la file : voir le suivi des e-mails."
fi
activer_version "$VERSION_CIBLE"
installer_unites_et_commandes "$VERSION_CIBLE"
if [[ "$RESTAURER" == "1" ]]; then
    # Base remise à l'état d'avant la mise à jour : les anonymisations faites depuis sont refaites.
    # Version qui ne sait pas les refaire : contrôlé plus haut, aucune n'est à refaire.
    if sait_reappliquer_effacements "$VERSION_CIBLE"; then reappliquer_effacements; fi
    if [[ -f "$VERSION_CIBLE/core/management/commands/verifier_cle.py" ]]; then
        gerer verifier_cle || attention "Clé du serveur différente de celle de la base restaurée (message plus haut)."
    fi
fi
systemctl restart seniors.service
relancer_taches_de_fond
if controle_sante; then
    ok "Retour arrière terminé."
    if [[ "$RESTAURER" == "1" ]]; then
        attention "La base d'avant ce retour est gardée à part, avec des données personnelles. Une fois tout vérifié," \
            "la supprimer (en root) : $SCRIPT_RESTAURATION --nettoyer"
    fi
else
    echec "L'application ne répond pas : journalctl -u seniors -n 50"
fi
