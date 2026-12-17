#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — installation complète, du début à la fin (même nom que pour Rendevo, le site du conservatoire).
#
# À lancer en root (sans sudo : « su - » d'abord), depuis le dossier de l'archive décompressée :
#     cd /root/kit-seniors-<version>/serveur
#     tar xzf seniors-<version>.tar.gz && cd seniors-<version>
#     ./deploy/assistant.sh
#
# Toutes les questions d'abord (nom du site, collectivité, messagerie, relais de la DSI, certificat, premier
# administrateur, annuaire de la collectivité), un récapitulatif à valider, puis tout s'installe sans autre question :
# système, base, application, site, contrôles, e-mail de test, essai de l'annuaire, première sauvegarde.
# Sans question : fichier de réponses (serveur/reponses-modele.conf du kit, copié dans /root/seniors-installation.conf)
# et --oui ; modèle de ce fichier : ./deploy/assistant.sh --modele.
#
# C'est ./deploy/install.sh : mêmes questions, mêmes contrôles, mêmes options (./deploy/install.sh --aide).
# Ensuite, chaque partie se règle à part : ./deploy/regler-systeme.sh, ./deploy/regler-annuaire.sh,
# ./deploy/regler-ouverture.sh, ./deploy/regler-messagerie.sh.
# =============================================================================
set -Eeuo pipefail
case "${1:-}" in
    --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
esac
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/install.sh" "$@"
