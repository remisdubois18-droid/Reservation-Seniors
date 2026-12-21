#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — mise à jour vers la version de l'archive décompressée.
#
#     tar xzf seniors-0.2.0.tar.gz && cd seniors-0.2.0 && sudo ./deploy/upgrade.sh
#
# Déroulé : sauvegarde de la base, installation de la nouvelle version à côté de l'ancienne, migrations,
# bascule du lien « current », redémarrage, contrôle /sante. Si le contrôle échoue, retour automatique à la
# version précédente (la base sauvegardée juste avant peut être restaurée avec deploy/rollback.sh).
# Site nginx : seules les limites par adresse (débit des pages, connexions simultanées ; SENIORS_NGINX_REQUETES,
# SENIORS_NGINX_CONNEXIONS dans seniors.env), l'emplacement du lien de mot de passe hors journal, les délais de
# réception courts, l'en-tête HSTS des réponses de nginx et la version cachée sur le port 80 y sont ajoutés ou réglés ;
# ancien site gardé à côté. Visites sans le nom du site refusées (deploy/nginx/seniors-noms-inconnus.conf).
# Options : --oui (sans question), --aide.
# =============================================================================
set -Eeuo pipefail
umask 022

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE="$(cd "$DEPLOY_DIR/.." && pwd)"
# shellcheck source=scripts/lib/commun.sh
. "$SOURCE/scripts/lib/commun.sh"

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
info "Version actuelle : $(version_de "$ANCIENNE") → nouvelle : $NOUVELLE_VERSION"
confirmer "Continuer la mise à jour ?" || exit 0

info "Sauvegarde de la base avant mise à jour"
SAUVEGARDE="$("$SOURCE/scripts/backup.sh" --prefixe avant-maj)"
ok "Sauvegarde : $SAUVEGARDE"
echo "$SAUVEGARDE" > "$SENIORS_RACINE/.derniere-sauvegarde-avant-maj"
echo "$ANCIENNE" > "$SENIORS_RACINE/.version-precedente"

CIBLE="$(installer_version "$SOURCE")"
# Repère lu par la mise à jour sans question (scripts/mise-a-jour-automatique.sh) : la base change-t-elle ? Plan
# illisible = on le suppose (prudence).
rm -f "$SENIORS_RACINE/.base-modifiee-par-maj"
if ! SENIORS_DOSSIER_GESTION="$CIBLE" gerer migrate --plan 2>/dev/null | grep -q "No planned migration operations"; then
    echo "$NOUVELLE_VERSION" > "$SENIORS_RACINE/.base-modifiee-par-maj"
fi
info "Migrations"
SENIORS_DOSSIER_GESTION="$CIBLE" gerer migrate --noinput -v 0
SENIORS_DOSSIER_GESTION="$CIBLE" gerer check --deploy --fail-level ERROR >/dev/null

install -m 644 "$SOURCE"/deploy/systemd/*.service "$SOURCE"/deploy/systemd/*.timer /etc/systemd/system/
install -m 755 "$SOURCE/scripts/manage.sh" /usr/local/bin/seniors-manage
install -m 755 "$SOURCE/scripts/infos-relais.sh" /usr/local/bin/seniors-infos-relais
install -m 755 "$SOURCE/scripts/mettre-a-jour-systeme.sh" /usr/local/bin/seniors-mise-a-jour-systeme
install -m 755 "$SOURCE/scripts/copie-hors-serveur.sh" /usr/local/bin/seniors-copie-hors-serveur
install -m 755 "$SOURCE/scripts/controle-supervision.sh" /usr/local/bin/seniors-controle-supervision
retirer_reglages_abandonnes "$SENIORS_ENV_FICHIER"
systemctl daemon-reload
activer_version "$CIBLE"
systemctl restart seniors.service
if controle_sante; then
    # Durée de conservation (chaque nuit, 0 h 20) : annoncer ce qui sera effacé, sans rien modifier.
    if bilan="$(gerer purger_donnees --essai 2>/dev/null)" && [[ -n "$bilan" ]]; then
        info "Conservation des données des participants, cette nuit à 0 h 20 (définitif) :"
        printf '    %s\n' "$bilan" >&2
        printf '    %s\n' "Durée réglable : Administration → « Régler les paramètres » → Données personnelles (RGPD)." >&2
    fi
    # Site nginx : seules les protections de 1.5.2 et 1.13.1 sont ajoutées, les limites réglées (le reste est gardé tel
    # quel) ; visites sans le nom du site refusées (sauf si un autre site du serveur le fait déjà).
    mettre_a_jour_site_nginx || true
    if [[ -e "$SENIORS_SITE_NGINX" ]]; then
        installer_noms_inconnus "$SOURCE/deploy/nginx/seniors-noms-inconnus.conf" \
            "$(relais_du_site "$SENIORS_SITE_NGINX")" || true
    fi
    # État lu par la supervision, tout de suite (ensuite : chaque nuit).
    "$SENIORS_COURANTE/scripts/etat-supervision.sh" >/dev/null 2>&1 || true
    ok "Mise à jour vers $NOUVELLE_VERSION terminée."
    # Le site nginx n'est pas récrit par la mise à jour : un site d'une version plus ancienne peut écrire un lien
    # personnel refusé dans le journal d'accès, et, derrière le relais, sert encore toute machine du réseau.
    if [[ -e "$SENIORS_SITE_NGINX" ]] && ! site_a_jour "$SENIORS_SITE_NGINX"; then
        attention "Site nginx d'une version précédente$([[ -n "$(relais_du_site "$SENIORS_SITE_NGINX")" ]] \
            && echo " (derrière le relais : il répond encore à toute machine du réseau)")." \
            "Le récrire : ./deploy/regler-ouverture.sh (Entrée garde les réponses)."
    fi
else
    attention "La nouvelle version ne répond pas : retour à la version précédente."
    activer_version "$ANCIENNE"
    systemctl restart seniors.service
    echec "Mise à jour annulée. Si des migrations ont changé la base (voir CHANGELOG.md) : ./deploy/rollback.sh --restaurer-base (en root)"
fi
