#!/usr/bin/env bash
# =============================================================================
# Activités Seniors — test de l'envoi des e-mails, étape par étape.
#
#     su -                                   (ou sudo -i)
#     bash tester-email.sh prenom.nom@ville.fr
#
# Lit les réglages de /etc/seniors/seniors.env (SENIORS_SMTP_*, SENIORS_MAIL_FROM) exactement comme l'application,
# puis : nom du relais, port joignable, chiffrement et certificat, et envoi RÉEL d'un e-mail de test à l'adresse
# donnée, avec une explication en français si le relais refuse.
#
# Écrit /root/rapport-email-seniors-<date>.txt. Le rapport ne contient AUCUN secret : le mot de passe du relais
# n'est jamais affiché (seulement « renseigné » / « vide »). Ne modifie rien sur le serveur.
# =============================================================================
set -u
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
if [[ $EUID -ne 0 ]]; then echo "À lancer en root : « su - » (ou « sudo -i ») puis « bash $0 adresse@ville.fr »." >&2; exit 1; fi
DEST="${1:-}"
if [[ ! "$DEST" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]]; then
    echo "Usage : bash $0 votre.adresse@ville.fr   (l'adresse qui recevra l'e-mail de test)" >&2; exit 1
fi
ENV=/etc/seniors/seniors.env
[[ -r "$ENV" ]] || { echo "$ENV introuvable : l'application est-elle installée ?" >&2; exit 1; }
RAPPORT="/root/rapport-email-seniors-$(date +%Y%m%d-%H%M).txt"
valeur() { grep -E "^$1=" "$ENV" | head -1 | cut -d= -f2- | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'$/\1/"; }
secret() { [[ -n "$(valeur "$1")" ]] && echo "renseigné" || echo "vide"; }
titre() { printf '\n===== %s =====\n' "$1"; }
ok() { printf '[OK]     %s\n' "$1"; }
ko() { printf '[ÉCHEC]  %s\n' "$1"; }
conseil() { printf '         → %s\n' "$@"; }

exec > >(tee "$RAPPORT") 2>&1
echo "Test d'envoi d'e-mail — Activités Seniors"
echo "Date : $(date '+%d/%m/%Y %H:%M:%S %Z')   Serveur : $(hostname)   IP : $(hostname -I 2>/dev/null | awk '{print $1}')"

titre "1. Réglages lus dans $ENV"
HOTE="$(valeur SENIORS_SMTP_HOST)"; PORT="$(valeur SENIORS_SMTP_PORT)"; PORT="${PORT:-587}"
echo "SENIORS_MAIL_FROM=$(valeur SENIORS_MAIL_FROM)"
echo "SENIORS_SMTP_HOST=$HOTE   SENIORS_SMTP_PORT=$PORT"
echo "SENIORS_SMTP_STARTTLS=$(valeur SENIORS_SMTP_STARTTLS)   SENIORS_SMTP_SSL=$(valeur SENIORS_SMTP_SSL)   (vide = selon le port : 587 → STARTTLS, 465 → SSL, autre → aucun)"
echo "SENIORS_SMTP_USER : $(secret SENIORS_SMTP_USER)   SENIORS_SMTP_PASSWORD : $(secret SENIORS_SMTP_PASSWORD)"
if [[ -z "$HOTE" || "$HOTE" == *exemple.fr* || "$(valeur SENIORS_MAIL_FROM)" == *exemple.fr* ]]; then
    ko "Réglages d'exemple encore en place"
    conseil "Remplacez SENIORS_SMTP_HOST, SENIORS_SMTP_PORT et SENIORS_MAIL_FROM par les valeurs données par la DSI :" \
            "nano $ENV   puis relancez ce test."
    exit 1
fi
ok "Réglages renseignés"

titre "2. Nom du relais"
if IP="$(getent hosts "$HOTE" | awk '{print $1; exit}')" && [[ -n "$IP" ]]; then
    ok "$HOTE → $IP"
else
    ko "Le serveur ne trouve pas « $HOTE » (DNS)"
    conseil "Vérifiez l'orthographe, ou demandez à la DSI le nom exact du relais (ou son adresse IP)."
    exit 1
fi

titre "3. Port $PORT joignable"
if timeout 8 bash -c "exec 3<>/dev/tcp/$HOTE/$PORT" 2>/dev/null; then
    ok "Connexion à $HOTE:$PORT possible"
else
    ko "Impossible de joindre $HOTE:$PORT (refusé ou délai dépassé)"
    conseil "Un pare-feu bloque sans doute le serveur, ou ce n'est pas le bon port." \
            "Demandez à la DSI d'autoriser $(hostname -I 2>/dev/null | awk '{print $1}') vers $HOTE port $PORT."
    exit 1
fi

titre "4. Chiffrement et certificat du relais"
if command -v openssl >/dev/null; then
    case "$(valeur SENIORS_SMTP_SSL | tr '[:upper:]' '[:lower:]'):$(valeur SENIORS_SMTP_STARTTLS | tr '[:upper:]' '[:lower:]'):$PORT" in
        true:*|1:*|oui:*|yes:*|on:*|:*:465) MODE=(-connect "$HOTE:$PORT") ;;
        *:true:*|*:1:*|*:oui:*|*:yes:*|*:on:*|::587) MODE=(-starttls smtp -connect "$HOTE:$PORT") ;;
        *) MODE=() ;;
    esac
    if [[ ${#MODE[@]} -eq 0 ]]; then
        echo "Pas de chiffrement demandé (port $PORT sans SENIORS_SMTP_STARTTLS=true) : étape sautée."
    else
        SORTIE="$(timeout 15 openssl s_client "${MODE[@]}" -servername "$HOTE" -verify_return_error -brief </dev/null 2>&1)"
        echo "$SORTIE" | grep -E '^(Protocol version|Peer certificate|Verification|Verify return code)|error|errno' | head -8
        if echo "$SORTIE" | grep -q '^Verification: OK'; then
            ok "Chiffrement établi, certificat reconnu"
        else
            ko "Chiffrement impossible ou certificat non reconnu (détail ci-dessus)"
        fi
    fi
else
    echo "openssl absent : étape sautée."
fi

titre "5. Envoi réel d'un e-mail de test à $DEST"
PY=$(cat <<EOF
import smtplib, socket, ssl
from email.message import EmailMessage
from django.conf import settings as s

def dire(code, texte):
    print(f"         → {texte}")

print(f"Réglages vus par l'application : {s.EMAIL_HOST}:{s.EMAIL_PORT}, "
      f"{'SSL' if s.EMAIL_USE_SSL else 'STARTTLS' if s.EMAIL_USE_TLS else 'sans chiffrement'}, "
      f"identifiant {'renseigné' if s.EMAIL_HOST_USER else 'vide'}, expéditeur {s.DEFAULT_FROM_EMAIL}")
etape = "connexion"
try:
    contexte = ssl.create_default_context()
    if s.EMAIL_USE_SSL:
        smtp = smtplib.SMTP_SSL(s.EMAIL_HOST, s.EMAIL_PORT, timeout=s.EMAIL_TIMEOUT, context=contexte)
    else:
        smtp = smtplib.SMTP(s.EMAIL_HOST, s.EMAIL_PORT, timeout=s.EMAIL_TIMEOUT)
    print("[OK]     Connexion")
    smtp.ehlo()
    if s.EMAIL_USE_TLS:
        etape = "starttls"
        smtp.starttls(context=contexte)
        smtp.ehlo()
        print("[OK]     STARTTLS (chiffrement)")
    if s.EMAIL_HOST_USER:
        etape = "authentification"
        smtp.login(s.EMAIL_HOST_USER, s.EMAIL_HOST_PASSWORD)
        print("[OK]     Identifiant et mot de passe acceptés")
    else:
        print("         (pas d'identifiant : le relais doit accepter ce serveur par son adresse IP)")
    etape = "envoi"
    message = EmailMessage()
    message["Subject"] = "Activités Seniors — e-mail de test"
    message["From"] = s.DEFAULT_FROM_EMAIL
    message["To"] = "$DEST"
    message.set_content("Ceci est un e-mail de test envoyé par le serveur Activités Seniors.\n"
                        "S'il est arrivé, l'envoi des e-mails fonctionne.\n")
    smtp.send_message(message)
    smtp.quit()
    print("[OK]     E-mail accepté par le relais")
    print("         → Regardez la boîte de $DEST (et le dossier des indésirables) d'ici quelques minutes.")
except smtplib.SMTPAuthenticationError as e:
    print(f"[ÉCHEC]  Identifiant ou mot de passe refusé ({e.smtp_code})")
    dire(e.smtp_code, "Vérifiez SENIORS_SMTP_USER et SENIORS_SMTP_PASSWORD (sans guillemets ni espace en trop ; mot de "
                        "passe avec \\ : entre guillemets doubles et \\ doublé, voir docs/exploitation/configuration.md).")
    dire(e.smtp_code, "Sur Microsoft 365, l'envoi SMTP avec mot de passe doit être autorisé pour ce compte par la DSI.")
except smtplib.SMTPNotSupportedError as e:
    if etape == "starttls":
        print("[ÉCHEC]  Le relais ne propose pas STARTTLS sur ce port")
        dire(0, "Demandez à la DSI le bon port (587 avec STARTTLS, 465 en SSL), ou, si elle le confirme, SENIORS_SMTP_STARTTLS=false.")
    else:
        print("[ÉCHEC]  Le relais ne demande pas d'identifiant sur ce port")
        dire(0, "Laissez SENIORS_SMTP_USER et SENIORS_SMTP_PASSWORD vides (relais autorisé par adresse IP).")
except smtplib.SMTPSenderRefused as e:
    print(f"[ÉCHEC]  Expéditeur refusé ({e.smtp_code}) : {e.smtp_error.decode(errors='replace')[:160]}")
    if e.smtp_code == 530:
        dire(0, "Le relais exige une authentification : identifiant et mot de passe, ou autorisation de l'adresse IP du serveur.")
    else:
        dire(0, "SENIORS_MAIL_FROM doit être une adresse que le relais accepte (demandez-la à la DSI).")
except smtplib.SMTPRecipientsRefused as e:
    code, texte = next(iter(e.recipients.values()))
    print(f"[ÉCHEC]  Destinataire refusé ({code}) : {texte.decode(errors='replace')[:160]}")
    dire(0, "Souvent « relay denied » : la DSI doit autoriser le serveur à envoyer vers l'extérieur (relais pour son IP).")
except smtplib.SMTPResponseException as e:
    print(f"[ÉCHEC]  Refus du relais à l'étape « {etape} » ({e.smtp_code}) : {e.smtp_error.decode(errors='replace')[:160]}")
except ssl.SSLCertVerificationError as e:
    print(f"[ÉCHEC]  Certificat du relais non reconnu : {e.verify_message}")
    dire(0, "Si le relais a un certificat interne, installez l'autorité de la DSI : copie du .crt dans "
            "/usr/local/share/ca-certificates/ puis « update-ca-certificates ».")
except ssl.SSLError as e:
    print(f"[ÉCHEC]  Chiffrement impossible à l'étape « {etape} » : {e.reason or e}")
    dire(0, "Port et chiffrement ne vont pas ensemble : 465 = SSL, 587 = STARTTLS, 25 = souvent sans chiffrement.")
except (socket.timeout, TimeoutError):
    print(f"[ÉCHEC]  Délai dépassé à l'étape « {etape} »")
    dire(0, "Pare-feu ou mauvais port : demandez à la DSI d'ouvrir le flux du serveur vers le relais.")
except OSError as e:
    print(f"[ÉCHEC]  Connexion impossible à l'étape « {etape} » : {e.strerror or e}")
except ValueError as e:
    print(f"[ÉCHEC]  Réglage incohérent : {e}")
    dire(0, "SENIORS_SMTP_STARTTLS et SENIORS_SMTP_SSL ne peuvent pas être tous deux à true.")
EOF
)
seniors-manage shell --no-imports -c "$PY"

titre "6. File d'attente de l'application"
seniors-manage shell --no-imports -c "
from collections import Counter
from core.models import EmailEnFile
print('Envoyés', EmailEnFile.objects.filter(statut='envoye').count(), '| en attente', EmailEnFile.objects.filter(statut='a_envoyer').count(), '| en échec', EmailEnFile.objects.filter(statut='echec').count())
for erreur, n in Counter(EmailEnFile.objects.exclude(derniere_erreur='').values_list('derniere_erreur', flat=True)).most_common(5):
    print(f'  erreur rencontrée {n} fois : {erreur}')
" 2>&1 | tail -8
echo "Minuterie d'envoi (chaque minute) : $(systemctl is-active seniors-emails.timer 2>/dev/null)"
journalctl -u seniors-emails --since "2 hours ago" --no-pager 2>/dev/null | grep -v -E 'Starting|Finished|Deactivated|Consumed' | tail -6

echo
echo "Rapport enregistré : $RAPPORT (sans secret). Après un changement de $ENV : « systemctl restart seniors »."
