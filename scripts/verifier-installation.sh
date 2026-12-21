#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — vérification d'une installation et rapport à envoyer au contact technique.
#
#     sudo bash verifier-installation.sh            (le nom du site est lu dans /etc/seniors/seniors.env)
#     sudo bash verifier-installation.sh seniors.ville.fr
#
# Les contrôles HTTPS passent par la machine elle-même (127.0.0.1) : ils marchent même si le nom n'existe pas
# encore dans le DNS (installation de test). Derrière le relais de la DSI (site nginx installé avec --frontal : lignes
# set_real_ip_from), le certificat public et la redirection vers HTTPS sont l'affaire du relais : la page est contrôlée
# comme le relais la demande (en HTTPS sur le port 443 si la liaison est chiffrée, en HTTP sur le port 80 sinon), et
# l'on vérifie que ce serveur refuse toute autre machine que le relais. Pare-feu local : contrôlé s'il est posé.
#
# Écrit /root/rapport-verification-seniors-<date>.txt. Le rapport ne contient AUCUN secret : ni clé, ni mot de
# passe, ni donnée de participant (les valeurs sensibles sont remplacées par « renseigné » / « vide »).
# Ne modifie rien sur le serveur.
# =============================================================================
set -u
# « su » sans « - » garde le PATH de l'utilisateur : sans /usr/sbin, nginx et ldconfig sont introuvables.
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
if [[ $EUID -ne 0 ]]; then echo "À lancer en root : « sudo bash $0 », ou « su - » puis « bash $0 »." >&2; exit 1; fi
RAPPORT="/root/rapport-verification-seniors-$(date +%Y%m%d-%H%M).txt"
ENV=/etc/seniors/seniors.env
NOM="${1:-$(sed -n 's/^SENIORS_ALLOWED_HOSTS=[[:space:]]*\([^,[:space:]]*\).*/\1/p' "$ENV" 2>/dev/null | head -n 1)}"
if [[ -z "$NOM" ]]; then echo "Nom du site introuvable dans $ENV. Usage : bash $0 <nom> (en root)" >&2; exit 1; fi
OK=0; KO=0
# Relais de la DSI déclaré dans le site nginx (vide : nginx gère lui-même HTTPS) — même lecture que relais_du_site
# (scripts/lib/commun.sh), ce script étant aussi livré seul dans le kit.
SITE_NGINX=/etc/nginx/sites-enabled/seniors
RELAIS=""
LIAISON=""
if [[ -r "$SITE_NGINX" ]]; then
    RELAIS=$(sed -n 's/^[[:space:]]*set_real_ip_from[[:space:]]\{1,\}\([^;[:space:]]\{1,\}\)[[:space:]]*;.*/\1/p' \
        "$SITE_NGINX" | paste -sd, -)
fi
# Liaison avec le relais (même lecture que liaison_du_site) : https si nginx écoute en 443 avec un certificat.
if [[ -n "$RELAIS" ]]; then
    LIAISON=http
    grep -qE '^[[:space:]]*listen[[:space:]]+([^;]*:)?443[[:space:]]+ssl' "$SITE_NGINX" && LIAISON=https
fi
PAREFEU=/etc/seniors/parefeu.nft

titre() { printf '\n===== %s =====\n' "$1"; }
resultat() {  # resultat <libellé> <0|autre>
    if [[ "$2" == 0 ]]; then printf '[OK]     %s\n' "$1"; OK=$((OK + 1)); else printf '[ÉCHEC]  %s\n' "$1"; KO=$((KO + 1)); fi
}
valeur() { grep -E "^$1=" "$ENV" 2>/dev/null | head -1 | cut -d= -f2-; }
secret() { [[ -n "$(valeur "$1")" ]] && echo "renseigné" || echo "vide"; }
verifie() {  # verifie <libellé> <commande…> : OK si la commande réussit.
    local libelle="$1"
    shift
    if "$@"; then resultat "$libelle" 0; else resultat "$libelle" 1; fi
}
pas() { ! "$@"; }
nombre_positif() { [[ "$1" =~ ^[1-9][0-9]*$ ]]; }
cles_presentes() { [[ -n "$(valeur SENIORS_SECRET_KEY)" && -n "$(valeur SENIORS_TOTP_KEY)" ]]; }

exec > >(tee "$RAPPORT") 2>&1
echo "Rapport de vérification — Activités Seniors"
echo "Date : $(date '+%d/%m/%Y %H:%M:%S %Z')   Serveur : $(hostname)   Nom vérifié : $NOM"
[[ -n "$RELAIS" ]] && echo "Publication : derrière le relais de la DSI ($RELAIS), qui gère le certificat HTTPS public ;" \
    "liaison avec ce serveur en $([[ "$LIAISON" == https ]] && echo "HTTPS (chiffrée)" || echo "HTTP (en clair)")"

titre "1. Système"
grep -E '^(PRETTY_NAME)=' /etc/os-release
echo "Mémoire : $(free -h | awk '/^Mem/ {print $2}')   Processeurs : $(nproc)   Disque libre (/) : $(df -h / | awk 'NR==2 {print $4}')"
echo "Version installée : $(cat /opt/seniors/current/VERSION 2>/dev/null || echo 'introuvable')   ($(readlink -f /opt/seniors/current 2>/dev/null))"
python3 --version 2>&1; psql --version 2>&1 | head -1; nginx -v 2>&1
ldconfig -p | grep -q 'libpq\.so\.5 '; resultat "Bibliothèque PostgreSQL libpq5 présente" $?
# Correctifs de Debian : même lecture de « apt-config dump » que maj_auto_dans_config (scripts/lib/commun.sh).
echo "Mises à jour de Debian en attente (dernière recherche) : $(apt-get -s upgrade 2>/dev/null | grep -c '^Inst ')"
apt-config dump 2>/dev/null | awk '
    function actif(valeur) { return valeur ~ /^"([1-9][0-9]*[smhd]?|always)";$/ }
    /^APT::Periodic::Enable / { coupe = ($2 == "\"0\";") }
    /^APT::Periodic::Update-Package-Lists / { listes = actif($2) }
    /^APT::Periodic::Unattended-Upgrade / { auto = actif($2) }
    END { exit !(listes && auto && !coupe) }'
resultat "Correctifs de sécurité de Debian automatiques (sinon : seniors-mise-a-jour-systeme)" $?
NOYAU=$(find /boot -maxdepth 1 -name 'vmlinuz-*' -printf '%f\n' 2>/dev/null | sed 's/^vmlinuz-//' | sort -V | tail -n 1)
if [[ -e /run/reboot-required || ( -n "$NOYAU" && "$NOYAU" != "$(uname -r)" ) ]]; then
    echo "Redémarrage du serveur en attente : nouveau noyau installé (systemctl reboot, à un moment calme)."
fi

titre "2. Services"
for unite in seniors postgresql nginx seniors-emails.timer seniors-quotidien.timer seniors-sauvegarde.timer; do
    systemctl is-active --quiet "$unite"; resultat "Service $unite actif ($(systemctl is-active "$unite"))" $?
done
verifie "Dernier envoi d'e-mails sans erreur (seniors-emails.service)" pas systemctl is-failed --quiet seniors-emails.service
systemctl list-timers 'seniors-*' --no-pager 2>/dev/null | head -6
# Alertes de panne et état de la nuit lu par la supervision (docs/exploitation/supervision.md).
alertes_branchees() {
    local unite
    for unite in seniors seniors-emails seniors-quotidien seniors-sauvegarde; do
        systemctl show -p OnFailure --value "$unite.service" 2>/dev/null | grep -q 'seniors-alerte@' || return 1
    done
}
verifie "Alerte en cas de panne du site, des e-mails, des tâches et de la sauvegarde de la nuit (seniors-alerte@)" alertes_branchees
# Gestes d'exploitation (copie hors du serveur, adresse des alertes) : signalés « à faire », sans compter en échec
# (une installation neuve ne les a pas encore faits).
if command -v seniors-controle-supervision >/dev/null; then
    CONTROLE=$(seniors-controle-supervision --sans-sante 2>&1)
    if [[ "${CONTROLE:0:2}" == OK ]]; then
        resultat "État de la nuit sans problème (seniors-controle-supervision)" 0
    else
        echo "[À FAIRE] Supervision : ${CONTROLE%% | *}"
    fi
else
    resultat "Commande seniors-controle-supervision installée" 1
fi

titre "3. Application"
# Directement sur gunicorn : il faut le nom du site (sinon refus 400 « Host ») et l'en-tête HTTPS du frontal.
SANTE=$(curl -fsS --max-time 10 -H "Host: $NOM" -H "X-Forwarded-Proto: https" http://127.0.0.1:8000/sante 2>&1)
verifie "Contrôle de santé local (/sante = « $SANTE »)" test "$SANTE" = "ok"
seniors-manage check --deploy 2>&1 | tail -15; resultat "Contrôle de sécurité Django (check --deploy)" "${PIPESTATUS[0]}"
EN_ATTENTE=$(seniors-manage showmigrations --plan 2>/dev/null | grep -c '\[ \]')
verifie "Base de données à jour (migrations en attente : $EN_ATTENTE)" test "$EN_ATTENTE" = 0
seniors-manage shell -c "
from core.models import Agent, EmailEnFile, Ensemble, Activite, Participant
print('Comptes actifs :', Agent.objects.filter(is_active=True).count(), '| dont gestion des comptes :', Agent.objects.filter(is_active=True, comptes=True).count())
print('Sites :', Ensemble.objects.count(), '| Activités :', Activite.objects.count(), '| Fiches :', Participant.objects.count())
print('E-mails : envoyés', EmailEnFile.objects.filter(statut='envoye').count(), '| en attente', EmailEnFile.objects.filter(statut='a_envoyer').count(), '| en échec', EmailEnFile.objects.filter(statut='echec').count())
" 2>&1 | tail -3
ALERTES=$(seniors-manage shell -c "from core.models import Parametres; print(len(Parametres.charger().adresses_alertes))" 2>/dev/null | tail -n 1)
if nombre_positif "$ALERTES"; then
    resultat "Adresse des alertes de panne renseignée" 0
else
    echo "[À FAIRE] Adresse qui reçoit les alertes de panne : Administration → « Régler les paramètres »"
fi

titre "4. Configuration (sans aucun secret)"
echo "SENIORS_ENV=$(valeur SENIORS_ENV)"
echo "SENIORS_SITE_URL=$(valeur SENIORS_SITE_URL)"
echo "SENIORS_ALLOWED_HOSTS=$(valeur SENIORS_ALLOWED_HOSTS)"
echo "SENIORS_MAIL_FROM=$(valeur SENIORS_MAIL_FROM)"
echo "SENIORS_SMTP_HOST=$(valeur SENIORS_SMTP_HOST)   SENIORS_SMTP_PORT=$(valeur SENIORS_SMTP_PORT)"
echo "SENIORS_SMTP_USER : $(secret SENIORS_SMTP_USER)   SENIORS_SMTP_PASSWORD : $(secret SENIORS_SMTP_PASSWORD)"
echo "SENIORS_SECRET_KEY : $(secret SENIORS_SECRET_KEY)   SENIORS_TOTP_KEY : $(secret SENIORS_TOTP_KEY)"
echo "SENIORS_LICENSEE_NAME=$(valeur SENIORS_LICENSEE_NAME)"
stat -c 'Droits de %n : %a %U:%G' "$ENV" 2>&1
verifie "Fichier de configuration protégé (640)" test "$(stat -c %a "$ENV" 2>/dev/null)" = 640
verifie "Adresse du site = https://$NOM" test "$(valeur SENIORS_SITE_URL)" = "https://$NOM"
verifie "Clés générées présentes" cles_presentes
if [[ -n "$(valeur SENIORS_LDAP_URI)" ]]; then
    echo "SENIORS_LDAP_URI=$(valeur SENIORS_LDAP_URI)   SENIORS_LDAP_TLS=$(valeur SENIORS_LDAP_TLS)$(
        [[ -z "$(valeur SENIORS_LDAP_EN_CLAIR_JUSQUAU)" ]] || echo "   SENIORS_LDAP_EN_CLAIR_JUSQUAU=$(valeur SENIORS_LDAP_EN_CLAIR_JUSQUAU)")"
    echo "SENIORS_LDAP_BIND_DN=$(valeur SENIORS_LDAP_BIND_DN)   SENIORS_LDAP_BIND_PASSWORD : $(secret SENIORS_LDAP_BIND_PASSWORD)"
    echo "SENIORS_LDAP_BASE_DN=$(valeur SENIORS_LDAP_BASE_DN)"
    # Contrôle pas à pas (connexion chiffrée, compte de service, endroit, groupe), sans aucun mot de passe affiché.
    seniors-manage tester_annuaire 2>&1 | sed 's/^/  /'
    resultat "Connexion à l'annuaire de la collectivité (seniors-manage tester_annuaire)" "${PIPESTATUS[0]}"
fi

if [[ -n "$RELAIS" ]]; then titre "5. nginx (derrière le relais de la DSI)"; else titre "5. HTTPS et nginx"; fi
nginx -t 2>&1 | tail -2; nginx -t >/dev/null 2>&1; resultat "Configuration nginx valide" $?
if [[ -z "$RELAIS" || "$LIAISON" == https ]]; then
    # shellcheck disable=SC2012  # affichage pour le rapport
    ls -l /etc/ssl/seniors/ 2>&1 | sed 's/^/Certificat déposé : /'
fi
if ! systemctl is-active --quiet nginx; then
    echo "nginx arrêté — dernières lignes de son journal :"
    journalctl -u nginx -n 8 --no-pager 2>/dev/null | tail -8
fi
grep -q 'location ~ \^/(annuler|pointage)/' /etc/nginx/sites-available/seniors 2>/dev/null; resultat "nginx à jour (liens /annuler/ et /pointage/ hors journal)" $?
grep -q 'limit_conn seniors_simultanees' /etc/nginx/sites-available/seniors 2>/dev/null \
    && grep -q 'limit_req zone=seniors_site ' /etc/nginx/sites-available/seniors; resultat "nginx limite le débit et les connexions simultanées par adresse" $?
grep -q 'location ^~ /connexion/mot-de-passe/' /etc/nginx/sites-available/seniors 2>/dev/null; resultat "nginx à jour (lien de mot de passe hors journal)" $?
# shellcheck disable=SC2016  # « $seniors_journal » : texte cherché dans le site, pas une variable du script
grep -qF 'if=$seniors_journal;' /etc/nginx/sites-available/seniors 2>/dev/null
resultat "nginx à jour (liens personnels hors journal même refusés ; sinon : ./deploy/regler-ouverture.sh)" $?
grep -q 'client_header_timeout' /etc/nginx/sites-available/seniors 2>/dev/null; resultat "nginx à jour (délais de réception courts)" $?
# Visite sans le nom du site (robot qui balaie les adresses IP) : connexion fermée sans réponse (code « 000 »).
# Seulement si ce refus est celui d'Activités Seniors (sinon un autre site du serveur joue ce rôle) et nginx tourne.
if [[ -e /etc/nginx/sites-enabled/seniors-noms-inconnus ]] && systemctl is-active --quiet nginx; then
    INCONNU=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 -H "Host: nom-inconnu.invalid" http://127.0.0.1/ \
        2>/dev/null)
    verifie "Visites sans le nom du site refusées (réponse : ${INCONNU:-000})" test "${INCONNU:-000}" = 000
else
    echo "Visites sans le nom du site : laissées à un autre site du serveur (ou nginx arrêté)."
fi
DNS=$(getent hosts "$NOM" | awk '{print $1}' | head -1)
echo "Le nom $NOM pointe vers : ${DNS:-(aucune adresse : nom absent du DNS, normal pour une installation de test)}"
if [[ -n "$RELAIS" ]]; then
    echo "Relais de la DSI attendu : $RELAIS ; certificat public et redirection HTTP → HTTPS : faits par le relais."
    # Comme le relais : avec le nom du site et le protocole du visiteur (X-Forwarded-Proto), crus venant de ce serveur.
    if [[ "$LIAISON" == https ]]; then
        COMME_LE_RELAIS=(-k --resolve "$NOM:443:127.0.0.1" "https://$NOM/")
    else
        COMME_LE_RELAIS=(-H "Host: $NOM" "http://127.0.0.1/")
    fi
    EN_TETES=$(curl -sS -I --max-time 15 -H "X-Forwarded-Proto: https" "${COMME_LE_RELAIS[@]}" 2>&1)
    echo "$EN_TETES" | grep -iE '^(HTTP/|strict-transport-security|content-security-policy|x-frame-options)' | cut -c1-120
    echo "$EN_TETES" | head -1 | grep -qE ' 200'
    resultat "Page de connexion accessible en local, comme pour le relais ($LIAISON, nom $NOM)" $?
    echo "$EN_TETES" | grep -qi '^strict-transport-security'; resultat "HSTS présent (posé par l'application)" $?
    # Le protocole n'est plus forcé : sans « X-Forwarded-Proto: https », l'application renvoie vers HTTPS.
    curl -sS -o /dev/null -w '%{http_code}' --max-time 10 "${COMME_LE_RELAIS[@]}" 2>/dev/null | grep -qE '30[18]'
    resultat "Visite annoncée en HTTP par le relais : renvoyée vers HTTPS par l'application" $?
    # shellcheck disable=SC2016  # « $seniors_depuis_relais » : texte cherché dans le site, pas une variable du script
    grep -qE '^[[:space:]]*if \(\$seniors_depuis_relais = 0\)' "$SITE_NGINX" 2>/dev/null
    resultat "nginx ne sert que le relais (sinon : relancer ./deploy/regler-ouverture.sh)" $?
    # Essai réel : une machine autre que le relais (ici ce serveur, par son adresse sur le réseau) doit être refusée.
    ADRESSE_RESEAU=$(ip -o -4 addr show 2>/dev/null | awk '$2 != "lo" && $2 !~ /^(docker|br-|veth)/ {
        split($4, a, "/"); print a[1]; exit }')
    if [[ -n "$ADRESSE_RESEAU" && ",$RELAIS," != *",$ADRESSE_RESEAU,"* ]]; then
        if [[ "$LIAISON" == https ]]; then
            CODE=$(curl -sk -o /dev/null -w '%{http_code}' --max-time 10 --interface "$ADRESSE_RESEAU" \
                --resolve "$NOM:443:$ADRESSE_RESEAU" "https://$NOM/connexion/" 2>/dev/null)
        else
            CODE=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 --interface "$ADRESSE_RESEAU" \
                -H "Host: $NOM" "http://$ADRESSE_RESEAU/connexion/" 2>/dev/null)
        fi
        verifie "Visite venant d'une autre machine que le relais refusée ($ADRESSE_RESEAU → réponse ${CODE:-aucune})" \
            test "$CODE" = 403
    fi
    if [[ "$LIAISON" == http ]]; then
        echo "[À VOIR]  Liaison EN CLAIR entre le relais et ce serveur (port 80) : mots de passe et données des"
        echo "          participants passent en clair. Seulement sur un réseau dédié, isolé des postes, écrit dans le"
        echo "          dossier d'exploitation. Recommandé : liaison en HTTPS (./deploy/regler-ouverture.sh)."
    else
        FIN=$(echo | openssl s_client -connect 127.0.0.1:443 2>/dev/null | openssl x509 -noout -enddate 2>/dev/null)
        echo "Certificat interne (liaison avec le relais) : ${FIN:-illisible}"
        verifie "Certificat interne lisible" test -n "$FIN"
    fi
    # Adresse réelle des visiteurs : si le relais ne complète pas X-Forwarded-For, nginx note SON adresse pour
    # chaque visite (et la limitation des essais par adresse bloquerait tout le monde à la fois).
    VUES_DU_RELAIS=0
    IFS=',' read -r -a ADRESSES_RELAIS <<< "$RELAIS"
    for adresse in "${ADRESSES_RELAIS[@]}"; do
        n=$(tail -n 500 /var/log/nginx/seniors/seniors-access.log 2>/dev/null \
            | awk -v a="$adresse" '$1 == a { n++ } END { print n + 0 }')
        VUES_DU_RELAIS=$((VUES_DU_RELAIS + n))
    done
    verifie "Adresse réelle des visiteurs transmise par le relais (visites à l'adresse du relais : $VUES_DU_RELAIS)" \
        test "$VUES_DU_RELAIS" = 0
    # Adresse du relais mal déclarée : nginx ne croit pas le vrai relais et note l'adresse de celui-ci pour presque
    # chaque visite. Signalé si au moins 8 visites sur 10 (sur 20 au moins) viennent d'une même adresse INTERNE non
    # déclarée. Les adresses publiques des visiteurs ne sont jamais écrites dans le rapport.
    read -r PLUS_VUE NB_PLUS_VUE NB_VISITES < <(tail -n 500 /var/log/nginx/seniors/seniors-access.log 2>/dev/null | awk '
        $1 != "127.0.0.1" && $1 != "::1" { n[$1]++; total++ }
        END { for (a in n) if (n[a] > max) { max = n[a]; adresse = a }
              if (total >= 20 && max * 10 >= total * 8) print adresse, max, total }')
    if [[ -n "${PLUS_VUE:-}" && ",$RELAIS," != *",$PLUS_VUE,"* ]] \
        && [[ "$PLUS_VUE" =~ ^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.|f[cd][0-9a-f]{2}:) ]]; then
        echo "[À VOIR]  $NB_PLUS_VUE visites sur $NB_VISITES viennent de $PLUS_VUE (adresse interne, non déclarée)."
        echo "          Si c'est l'adresse du relais, elle est mal déclarée (déclarée : $RELAIS) : tous les visiteurs"
        echo "          auraient la même adresse. Corriger : relancer ./deploy/assistant.sh avec $PLUS_VUE."
    fi
else
    # --resolve : on interroge ce serveur-ci même si le DNS ne connaît pas encore le nom ; -k : certificat de test accepté.
    EN_TETES=$(curl -sS -k -I --max-time 15 --resolve "$NOM:443:127.0.0.1" "https://$NOM/" 2>&1)
    echo "$EN_TETES" | grep -iE '^(HTTP/|strict-transport-security|content-security-policy|x-frame-options)' | cut -c1-120
    echo "$EN_TETES" | head -1 | grep -qE ' 200'; resultat "Page de connexion accessible en HTTPS (https://$NOM/)" $?
    echo "$EN_TETES" | grep -qi '^strict-transport-security'; resultat "HSTS présent" $?
    FIN=$(echo | openssl s_client -servername "$NOM" -connect 127.0.0.1:443 2>/dev/null | openssl x509 -noout -enddate -subject 2>/dev/null)
    echo "Certificat : ${FIN:-illisible}"
    verifie "Certificat TLS lisible" test -n "$FIN"
    curl -sS -o /dev/null -w '%{http_code}' --max-time 10 --resolve "$NOM:80:127.0.0.1" "http://$NOM/" 2>/dev/null | grep -qE '30[18]'; resultat "HTTP redirigé vers HTTPS" $?
fi

titre "6. Pare-feu local"
# Facultatif (posé par ./deploy/regler-ouverture.sh). Absent, ce n'est pas un échec : la DSI peut filtrer devant ce
# serveur, et nginx refuse déjà toute autre machine que le relais.
if [[ -f "$PAREFEU" ]]; then
    nft list table inet seniors_parefeu >/dev/null 2>&1; resultat "Pare-feu local actif (table inet seniors_parefeu)" $?
    systemctl is-enabled --quiet seniors-parefeu.service 2>/dev/null
    resultat "Pare-feu local rechargé au démarrage (seniors-parefeu.service)" $?
    MODE_ATTENDU=direct
    [[ -n "$RELAIS" ]] && MODE_ATTENDU="$LIAISON"
    verifie "Pare-feu local réglé pour l'ouverture en place ($MODE_ATTENDU$([[ -n "$RELAIS" ]] && echo ", relais $RELAIS"))" \
        test "$(sed -n 's/^# @MODE=//p' "$PAREFEU")|$(sed -n 's/^# @RELAIS=//p' "$PAREFEU")" = "$MODE_ATTENDU|$RELAIS"
    echo "Entrées acceptées :"
    nft list table inet seniors_parefeu 2>/dev/null | grep -E 'accept comment' | sed -E 's/^[[:space:]]+/  /'
else
    AUTRE=""
    for outil in ufw firewalld; do systemctl is-active --quiet "$outil" 2>/dev/null && AUTRE="$outil"; done
    if [[ -n "$AUTRE" ]]; then
        echo "Pare-feu géré sur ce serveur par $AUTRE (pas par Activités Seniors)."
    else
        echo "[À VOIR]  Aucun pare-feu local posé par Activités Seniors. À poser si la DSI ne filtre pas devant ce"
        echo "          serveur : ./deploy/regler-ouverture.sh (SSH seulement depuis le réseau d'administration$([[ -n "$RELAIS" ]] && echo " ;" || echo ")")"
        [[ -n "$RELAIS" ]] && echo "          site seulement depuis le relais)."
    fi
fi

titre "7. Sauvegardes"
# shellcheck disable=SC2012  # affichage pour le rapport
ls -lht /var/backups/seniors/*.dump 2>&1 | head -5
ls /var/backups/seniors/*.dump >/dev/null 2>&1; resultat "Au moins une sauvegarde présente" $?

titre "8. Erreurs récentes (24 h, sans les adresses des liens)"
journalctl -u seniors -u seniors-emails --since "24 hours ago" -p err --no-pager 2>/dev/null | tail -15 \
    | sed -E 's#/(annuler|pointage)/[^/ ]+#/\1/[masqué]#g; s#/connexion/mot-de-passe/[^ ]+#/connexion/mot-de-passe/[masqué]#g'

titre "BILAN"
echo "Vérifications réussies : $OK   Échecs : $KO"

chmod 600 "$RAPPORT"
echo
echo "Rapport écrit dans : $RAPPORT  (à envoyer au contact technique, il ne contient aucun secret)"
