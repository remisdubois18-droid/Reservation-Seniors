# Mesures de sécurité

> Application exposée sur Internet (tablettes en 4G sur les lieux d'activité), avec des données personnelles de
> personnes âgées. L'hébergement exposé doit être **validé par la DSI et le RSSI** avant la mise en service.
> Niveau visé : celui de Rendevo, du même auteur.

## 1. Accès

| Mesure | Détail | Où |
|---|---|---|
| Deux pages publiques par lien personnel | Tout exige un agent connecté, sauf la connexion (qui est aussi la page d'accueil `/`, en affichage seulement : le formulaire envoie vers `/connexion/`, limité aussi par nginx), `/sante`, les fichiers statiques, le manifeste, le service worker et deux pages ouvertes par un lien personnel reçu par e-mail : l'annulation d'un participant et le pointage d'un intervenant extérieur (lignes suivantes). Aucun compte ne se crée depuis le site. | `core/middleware.py` |
| Page personnelle d'annulation (`/annuler/<jeton>/`) | Lien des e-mails de confirmation et de rappel. Jeton aléatoire de 256 bits par fiche ; montre seulement le prénom et les séances à venir ; seule action : annuler sa venue ou quitter une liste d'attente, après confirmation par un formulaire protégé (rien ne change sur un simple affichage, que les messageries font parfois d'elles-mêmes). Jetons faux limités par adresse IP (20 en 15 min, compteur séparé de celui de la connexion) et par nginx (30/min) ; ni cache ni indexation ; `Referrer-Policy: strict-origin` (seule l'origine du site sert de référent, et le navigateur envoie l'en-tête `Origin` que la protection contre la falsification de requête vérifie) ; absent du journal d'accès nginx (qui n'enregistre d'ailleurs jamais l'en-tête Referer), et masqué (« [masqué] ») dans les journaux de l'application et dans le journal d'erreurs nginx ; pages d'erreur de cette adresse adressées à la personne, sans renvoi vers la connexion des agents. La copie d'un e-mail au service ne reproduit pas le lien. Inutilisable si la fiche est désactivée ou anonymisée, ou si l'annulation par lien est désactivée ; révocable (nouveau lien), et renouvelé quand l'adresse e-mail de la fiche est corrigée ou retirée (les e-mails encore en file reçoivent le nouveau lien). Action journalisée « La personne (lien de l'e-mail) », sans adresse IP. | `participants/annulation.py`, `core/services/annulation.py`, `deploy/nginx/` |
| Lien de pointage d'un intervenant extérieur (`/pointage/<jeton>/`) | Remplace un compte : envoyé par l'administration (droit « comptes et droits »), avec une date de fin. Jeton aléatoire de 256 bits ; montre seulement les séances du jour des activités cochées et, dès l'heure de début, les prénoms et noms de leurs inscrits ; seule action : valider le pointage d'une séance pas encore pointée, après confirmation par un formulaire protégé ; ni fiches, ni coordonnées, ni correction. Mêmes protections que la page d'annulation (essais limités avec un compteur séparé, `strict-origin`, `no-store`, jeton absent du journal d'accès nginx et masqué dans les autres journaux). Inutilisable après la date de fin, si l'adresse change, si l'intervenant est désactivé ou n'est plus « extérieur », ou une fois rendu inutilisable. Pointage journalisé au nom de l'intervenant (« … (lien de pointage) »). Pas de double authentification : le lien remplace un compte, et ses limites ci-dessus (séances du jour, prénoms et noms, pointage seul, date de fin) en tiennent lieu. | `accueil/lien.py`, `core/services/lien_pointage.py` |
| Double authentification obligatoire | Code TOTP (application d'authentification) ou code de secours, à chaque connexion. **Activation au bout d'un lien reçu par e-mail** : le téléphone ne s'installe qu'après avoir ouvert dans le même navigateur le lien d'activation (ou, compte local, le lien pour choisir son mot de passe), pendant les 72 heures qui suivent la création du compte, le renvoi du lien d'accès ou la réinitialisation ; passé ce délai, l'administration renvoie le lien. Le mot de passe seul ne suffit plus. Lien d'activation à usage unique (il meurt à l'activation, à l'envoi d'un nouveau lien, au changement d'adresse ou de mode de connexion), jamais enregistré (fabriqué au moment de l'envoi). E-mail d'avertissement à l'agent à chaque activation (avec l'adresse IP) et à chaque réinitialisation ; activation notée au journal avec l'adresse IP. Seule exception réglable : un profil limité au pointage (ni fiches, ni coordonnées, ni modification des séances, ni administration), pour lequel l'administration décoche la case, **et seulement depuis le réseau de la collectivité (plages réglées par l'administrateur) ou une tablette reconnue** ; ailleurs, le code est demandé comme à tous. Vérifiée à chaque page avec les droits réels du compte (session fermée si les droits s'élargissent), connexion sans code notée au journal. Aucun autre profil ni compte ne peut s'en passer. | `accounts/activation.py`, `accounts/services.py`, `core/permissions.py` (`double_authentification_exigee`) |
| Secret TOTP chiffré | Chiffré en base avec `SENIORS_TOTP_KEY` (hors base) ; codes de secours stockés en empreinte HMAC ; anti-rejeu des codes. | `core/chiffrement.py`, `accounts/codes_secours.py` |
| Mots de passe | Argon2 ; 12 caractères et trois sortes au moins ; refus des mots de passe courants (liste française livrée et liste de Django), même déguisés (majuscules, chiffres et signes ajoutés, 0 pour o, @ pour a…), des mots du contexte (Seniors, Montluçon, mairie, l'année, azerty, motdepasse, mots du nom du service), des répétitions et des suites, et des mots de passe compromis connus (fichier d'empreintes SHA-1 livré avec l'application, tiré des listes publiques SecLists ; la DSI peut en indiquer un plus complet avec `SENIORS_EMPREINTES_COMPROMISES` ; aucun appel extérieur) ; comparaison à durée constante pour un compte inconnu. | `accounts/validators.py`, `seniors/settings.py` |
| Limitation des essais | Compte : suspension 1, 5, 15 puis 60 min tous les 5 échecs (annuaire : 30 min après 3) ; adresse IP : 20 échecs en 15 min (connexion, liens d'annulation et liens de pointage comptés séparément), 10 demandes « mot de passe oublié » en 15 min ; « mot de passe oublié » : un lien par compte toutes les 15 min, 3 par heure ; nginx : 10 requêtes/min sur `/connexion/`, 30 sur `/annuler/` et `/pointage/`, et pour tout le site 10 pages par seconde (rafale de 20) et 20 connexions simultanées par adresse (réponse 429 au-delà ; réglables : `SENIORS_NGINX_REQUETES`, `SENIORS_NGINX_CONNEXIONS`). | `accounts/services.py`, `core/security.py`, `deploy/nginx/` |
| Frein global aux essais en série | Échecs de connexion de tous les comptes et de toutes les adresses comptés sur une heure (une adresse IPv4, un réseau /64 en IPv6 ; un essai sur un compte suspendu ou Microsoft compte aussi). À partir de 30, chaque réseau (/24 en IPv4, /48 en IPv6) n'a plus droit qu'à un essai de mot de passe toutes les 3 s (10 s à partir de 100 échecs, 30 s à partir de 300) ; « Patientez quelques secondes » au-delà. Chaque réseau a sa part : un attaquant ne peut pas prendre celle des autres. Jamais freinés : les appareils reconnus (de n'importe quel compte, donc aussi les tablettes) et le réseau de la collectivité (qui échappe aussi à la limite par adresse). Au premier franchissement, puis au plus une fois par heure : alerte au journal et e-mail à l'adresse réglée par l'administrateur (« Sécurité des connexions »), sinon à tous les administrateurs. Mesuré sur une copie locale : 60 essais d'un mot de passe courant sur 30 comptes depuis 30 adresses, aucun refusé avant ; ralentis et l'administrateur prévenu après. | `core/security.py` |
| Appareil reconnu | Après une connexion complète (mot de passe et code), cookie signé « seniors_appareil » (90 jours, `HttpOnly`, limité à `/connexion/`, sans secret de l'agent). Sur cet appareil, pour ce compte, ni la suspension du compte, ni la limite par adresse IP, ni le frein global ne s'appliquent : quelqu'un qui tape de faux mots de passe ne bloque plus l'agent sur son appareil habituel. L'appareil a son propre plafond (10 essais par quart d'heure, 30 par jour ; une connexion compte un essai, avant la vérification, et chaque code faux en compte un) ; au-delà, il redevient un inconnu. Sur une tablette reconnue, un compte limité au pointage (sans code) a la même protection, ses échecs comptés sous le plafond de la tablette. Le cookie n'est jamais posé après une connexion sans code, et meurt au changement de mot de passe, d'adresse, de mode de connexion, de double authentification, et à la fermeture des sessions. Exception : un compte de l'annuaire reste suspendu après 3 échecs, même sur un appareil reconnu (pour ne jamais faire verrouiller son compte dans l'annuaire). Bouton « Débloquer » sur la fiche du collègue. | `accounts/appareils.py` |
| Sessions limitées | 10 heures au plus ; déconnexion après inactivité (60 min, réglable de 5 à 480) ; cookies `HttpOnly`, `Secure`, `SameSite=Lax` ; nouvelle clé de session à la connexion. | `core/middleware.py` |
| Sessions fermées à distance | Numéro de version des sessions sur chaque compte, vérifié à chaque page : toutes les sessions du compte (tous appareils, tous modes de connexion : local, annuaire, Microsoft) sont fermées à la désactivation, à la réinitialisation de la double authentification ou du mot de passe (lien), au changement d'adresse e-mail ou de mode de connexion, à la perte d'un droit, et par le bouton « Fermer toutes les sessions » de la fiche du collègue, qui liste les sessions ouvertes (date, dernière activité, adresse IP, appareil). Changer son propre mot de passe ferme ses autres sessions. Une réactivation ne rouvre jamais les sessions d'avant. | `core/services/sessions.py`, `core/middleware.py` |
| Droits | Module unique ; menu limité ; refus propre (403) d'une adresse directe ; intervenants extérieurs sans compte, limités par leur lien aux séances du jour de leurs activités. | `core/permissions.py` |
| « Voir comme » (aperçu des droits) | Réservé au droit « comptes et droits » ; cible : un compte actif autre que soi, ou un profil (agent transitoire jamais enregistré), jamais un compte ou un profil qui gère lui-même les comptes. Lancé et terminé par un formulaire protégé ; gardé dans la session ; fin au bout de 30 minutes, à la déconnexion, ou dès que la cible ou l'agent réel ne remplit plus les conditions. **Lecture seule stricte** : toute requête autre que GET, HEAD, OPTIONS refusée (sauf fin de l'aperçu et déconnexion), ainsi que les exports et téléchargements, le mode hors connexion et « Mon compte » ; toute écriture en base pendant la requête est en plus refusée (garde-fou de la base, sauf le journal). Coordonnées des participants : seulement si la cible **et** l'agent réel peuvent les voir. Début et fin notés au journal, au nom de l'agent réel ; toute écriture du journal pendant l'aperçu lui est attribuée, avec la mention de l'aperçu. | `core/voir_comme.py` |
| Annuaire / Microsoft | Facultatifs, désactivés par défaut, isolés chacun dans un module ; LDAPS et certificat vérifié (serveur de secours essayé seulement si le premier ne répond pas), sauf liaison en clair décidée par la DSI (`SENIORS_LDAP_TLS=non` : mots de passe des agents en clair entre le serveur et l'annuaire, avertissement à chaque contrôle ; à remplacer par LDAPS dès que possible) ; comptes rattachés un par un par l'administrateur, limités au groupe choisi, comptes Windows désactivés exclus ; jeton OIDC vérifié entièrement. | `accounts/directory.py`, `accounts/oidc.py` |

## 2. Échanges et navigateur

| Mesure | Détail |
|---|---|
| HTTPS obligatoire | Redirection, HSTS un an (sans `includeSubDomains` ni `preload` : les autres sous-domaines de la collectivité ne dépendent pas de l'application — avertissements `security.W005` et `W021` volontairement masqués). TLS 1.2 et 1.3. |
| Derrière le relais de la DSI (facultatif) | Le chiffrement HTTPS s'arrête au relais (Nginx Proxy Manager), qui détient le certificat et redirige HTTP vers HTTPS ; entre le relais et le serveur, HTTP sur le réseau interne, port 80 joignable **seulement depuis le relais** (pare-feu). nginx du serveur ne croit l'adresse du visiteur (`X-Forwarded-For`) que venant du relais ; HSTS reste posé par l'application (pas par le relais). |
| Politique de sécurité du contenu | `default-src 'self'`, aucun script ni style en ligne, `frame-ancestors 'none'`, `object-src 'none'`, `base-uri 'none'`. |
| Autres en-têtes | `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `Cross-Origin-Opener-Policy`, `Permissions-Policy` restrictive, `noindex`. |
| CSRF | Jeton sur tout formulaire ; envoi hors connexion avec un jeton frais. |
| Aucune donnée personnelle dans les adresses | Identifiants internes non devinables ; recherche de personnes filtrée sur l'appareil, jamais dans l'adresse. Seule l'adresse de la page personnelle d'annulation contient un secret (le jeton) : elle n'est pas journalisée. |
| Pages des agents non mises en cache | `Cache-Control: no-store`. |
| Déconnexion | La page efface les données du mode hors connexion et le cache du service worker (les réponses réseau arrivées après coup ne réécrivent plus rien) ; le serveur renvoie `Clear-Site-Data: "cache"`. Seules restent les préférences d'affichage du pointage ; la page de connexion remet ensuite en cache la feuille de style et le script communs, sans aucune donnée personnelle. |

## 3. Données sur la tablette (hors connexion)

Seulement les séances du jour et les **prénoms et noms** des inscrits (jamais e-mail, téléphone ni note), et les
pointages en attente d'envoi. Effacés après envoi et à la déconnexion ; le cache du service worker ne contient aucune
donnée de participant. **Recommandation** : tablettes verrouillées par code, gérées par la DSI, sans compte partagé.

## 4. Serveur

| Mesure | Détail |
|---|---|
| Moindre privilège | Utilisateur système `seniors` sans shell ; code en lecture seule (root) ; gunicorn sur 127.0.0.1 ; PostgreSQL par socket Unix sans mot de passe ; services systemd durcis (`ProtectSystem=strict`, filtres d'appels système, aucune capacité). |
| Secrets | `/etc/seniors/seniors.env` (640, root:seniors) ; jamais dans le dépôt ni dans les journaux (variables masquées dans les rapports d'erreur). |
| Dépendances | Bibliothèques Python peu nombreuses, épinglées avec empreintes, installées depuis l'archive ; `pip-audit` régulier. Aucune bibliothèque native embarquée pour PostgreSQL : le pilote `psycopg` utilise la bibliothèque `libpq5` de Debian, mise à jour avec le système. |
| Correctifs du système | `seniors-mise-a-jour-systeme` : correctifs de Debian (nginx, PostgreSQL, OpenSSL, Python, noyau) installés après une copie de sécurité de la base, puis automatiquement chaque matin (`unattended-upgrades`), avec redémarrage des services qui utilisent encore une bibliothèque corrigée (`needrestart`) ; avis quand un nouveau noyau demande un redémarrage. Contrôlé par `verifier-installation.sh`. |
| Sauvegardes | Chaque nuit, root seul, 35 jours ; copie hors serveur et chiffrée par la DSI. |

## 5. Traçabilité

Journal applicatif de toutes les actions sensibles (inscriptions, retraits, pointages et corrections, séances,
fiches, comptes, droits, paramètres, connexions, exports, anonymisations) avec l'agent, l'heure et l'adresse IP ;
consultable dans l'administration (droit séparé). Le texte du journal ne contient pas le nom des participants.

## 6. Limites connues

- E-mails aux collègues (mot de passe oublié, invitation, lien d'accès, avis au DPO d'une demande sur les données) :
  jamais envoyés pendant la requête, mais mis dans la file d'envoi (minuterie `seniors-emails`, délai de la messagerie
  5 s par essai). La page « Mot de passe oublié » répond pareil, dans le même temps, que l'adresse soit celle d'un compte
  ou non ; au plus un lien par compte toutes les 15 minutes et trois par heure ; dix demandes par adresse IP en
  15 minutes (toutes comptées ; réseau /64 en IPv6). La page ne cherche même pas le compte : elle enregistre
  l'empreinte (HMAC) de l'adresse tapée, la minuterie d'envoi fait le reste ; mêmes requêtes en base pour toute
  adresse. Le lien pour choisir son mot de passe n'est jamais enregistré : la file garde le texte avec « [lien
  personnel, masqué] », le lien est fabriqué au moment de l'envoi (`core/services/emails_agents.py`). Il n'est écrit
  ni dans les journaux de nginx (emplacement `/connexion/mot-de-passe/` sans journal) ni dans ceux de l'application
  (masqué). Le suivi des e-mails ne montre les e-mails aux collègues qu'à qui règle les comptes (avis RGPD : à qui a
  « Données personnelles ») et ne les renvoie pas. Les agents qui passent tous par une même adresse IP publique partagent ces limites
  par adresse (et celles de nginx : `SENIORS_NGINX_REQUETES`, `SENIORS_NGINX_CONNEXIONS` se relèvent dans
  `seniors.env`).
- Le lien personnel d'annulation est valable tant que la fiche est active : un e-mail transféré permet à son
  destinataire de voir le prénom et les activités à venir de la personne et d'annuler sa venue. En cas de doute :
  Administration → données personnelles de la personne → « Rendre inutilisable son lien d'annulation » (un nouveau
  lien part avec le prochain e-mail), ou désactiver l'annulation par lien pour tous. Les e-mails déjà envoyés restent
  dans la file d'envoi (base de données) jusqu'à la purge : les protéger comme le reste de la base.

- Quelqu'un qui lit à la fois la base **et** `/etc/seniors/seniors.env` peut fabriquer les codes de double
  authentification : protéger le serveur et ses sauvegardes.
- Pas de rotation automatique de `SENIORS_TOTP_KEY` (voir `docs/exploitation/configuration.md`).
- Tablette ou téléphone perdu : verrouillage de l'appareil obligatoire ; suivre la procédure « Tablette perdue » du
  guide de l'administrateur (fermer toutes les sessions du compte, faire changer le mot de passe, faire effacer
  l'appareil à distance par l'outil de gestion des tablettes de la DSI).
- Frein global : pendant une attaque, une personne qui se connecte depuis un appareil **jamais utilisé**, sur un
  réseau d'où vient aussi l'attaque, peut devoir patienter quelques secondes ; les appareils reconnus et le réseau de
  la collectivité ne sont pas freinés. Une attaque répartie sur un très grand nombre de réseaux différents n'est
  ralentie que par le verrou de chaque compte, la limite par adresse et le refus des mots de passe courants ; elle
  déclenche l'alerte.
- La connexion sans code d'un profil limité au pointage n'est vérifiée qu'à la connexion : une session ouverte sur le
  réseau de la collectivité reste ouverte si l'appareil en sort (jusqu'à la déconnexion par inactivité ou 10 heures).
  Tablette perdue : fermer les sessions de **chaque** collègue qui s'en servait.
- Après une déconnexion **automatique** (inactivité, durée maximale), les noms des inscrits du jour sont effacés dès
  qu'une page s'ouvre hors session (page de connexion), mais les pointages en attente restent sur la tablette pour
  pouvoir être envoyés à la reconnexion ; ils sont effacés au « Quitter » suivant. Choix volontaire : ne pas perdre un
  pointage fait sans réseau.
- Pas encore de test d'intrusion : à prévoir avec le RSSI avant l'ouverture sur Internet.
