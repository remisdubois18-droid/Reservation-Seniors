#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — connexion des agents par l'annuaire de la collectivité (LDAP / Active Directory).
#
# À lancer en root (sans sudo : « su - » d'abord), depuis le dossier de l'archive décompressée ou depuis
# /opt/seniors/current, sur un serveur où Activités Seniors est déjà installé (./deploy/assistant.sh) :
#     ./deploy/regler-annuaire.sh [--depuis-conservatoire [FICHIER]]
#
# Règle, corrige ou coupe la connexion par l'annuaire : serveur(s), chiffrement, adresse IP inscrite dans /etc/hosts,
# certificat de l'autorité, compte de service (mot de passe saisi masqué), endroit où chercher, groupe des agents,
# champ de l'adresse e-mail. Récapitulatif à valider, puis essai de connexion (seniors-manage tester_annuaire) ; si
# l'essai échoue, les réglages d'avant peuvent être remis.
#
# Mêmes informations que Rendevo, le site du conservatoire : ajouter --depuis-conservatoire.
#   - Rendevo installé sur CE serveur : ./deploy/regler-annuaire.sh --depuis-conservatoire (lit /etc/resco/resco.env) ;
#   - Rendevo sur un AUTRE serveur : là-bas, bash scripts/exporter-annuaire-conservatoire.sh, copier le fichier écrit
#     ici dans /root/, puis ./deploy/regler-annuaire.sh --depuis-conservatoire /root/annuaire-conservatoire.conf
#     (et l'effacer ensuite ; le mot de passe du compte de service n'y est pas : il se tape ici).
# Le compte de service du conservatoire est partagé : la DSI doit en créer un propre à Activités Seniors.
# Les réglages repris sont proposés : Entrée les garde, chacun reste modifiable.
# Liaison chiffrée : LDAPS (ldaps://, port 636) ou StartTLS (ldap://, port 389, certificat vérifié aussi). Liaison
# sans chiffrement (ldap://, SENIORS_LDAP_TLS=non) : seulement sur décision de la DSI, avec une date de fin à trois
# mois au plus, après laquelle la connexion par l'annuaire est coupée (annuaire-ldap.md).
#
# C'est ./deploy/install.sh --annuaire : mêmes questions, mêmes contrôles, mêmes options (--oui, --reponses FICHIER ;
# ./deploy/install.sh --aide). Réponses gardées dans /root/seniors-installation.conf (jamais un mot de passe).
# =============================================================================
set -Eeuo pipefail
case "${1:-}" in
    --aide|-h) sed -n '2,/^# =====/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
esac
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/install.sh" --annuaire "$@"
