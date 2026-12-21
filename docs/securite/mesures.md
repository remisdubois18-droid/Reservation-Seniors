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
| Double authentification obligatoire | Code TOTP (application d'authentification) ou code de secours, à chaque connexion ; activée à la première connexion. Seule exception réglable : un profil limité au pointage (ni fiches, ni coordonnées, ni modification des séances, ni administration), pour lequel l'administration décoche la case ; vérifiée à chaque page avec les droits réels du compte (session fermée si les droits s'élargissent), connexion sans code notée au journal. Aucun autre profil ni compte ne peut s'en passer. | `accounts/`, `core/permissions.py` (`double_authentification_exigee`) |
| Secret TOTP chiffré | Chiffré en base avec `SENIORS_TOTP_KEY` (hors base) ; codes de secours stockés en empreinte HMAC ; anti-rejeu des codes. | `core/chiffrement.py`, `accounts/codes_secours.py` |
| Mots de passe | Argon2 ; 12 caractères et trois sortes au moins ; comparaison à durée constante pour un compte inconnu. | `seniors/settings.py` |
| Limitation des essais | Compte : suspension 1, 5, 15 puis 60 min tous les 5 échecs (annuaire : 30 min après 3) ; adresse IP : 20 échecs en 15 min (connexion, liens d'annulation et liens de pointage comptés séparément), 10 demandes « mot de passe oublié » en 15 min ; « mot de passe oublié » : un lien par compte toutes les 15 min, 3 par heure ; nginx : 10 requêtes/min sur `/connexion/`, 30 sur `/annuler/` et `/pointage/`, et pour tout le site 10 pages par seconde (rafale de 20) et 20 connexions simultanées par adresse (réponse 429 au-delà ; réglables : `SENIORS_NGINX_REQUETES`, `SENIORS_NGINX_CONNEXIONS`). | `accounts/services.py`, `core/security.py`, `deploy/nginx/` |
| Sessions limitées | 10 heures au plus ; déconnexion après inactivité (60 min, réglable de 5 à 480) ; cookies `HttpOnly`, `Secure`, `SameSite=Lax` ; nouvelle clé de session à la connexion. | `core/middleware.py` |
| Droits | Module unique ; menu limité ; refus propre (403) d'une adresse directe ; intervenants extérieurs sans compte, limités par leur lien aux séances du jour de leurs activités. | `core/permissions.py` |
| Cloisonnement par site (audit du 21/12/2026, DRO-01) | Être animateur d'une activité compte comme un droit de lecture sur elle (avec pointage et lecture des fiches de ses inscrits) dans « qui règle qui » et « Voir comme ». Un animateur ne se choisit que parmi les comptes que l'on peut régler, sur une activité dont on peut modifier les séances ; une activité ne change de site que si on la modifie des deux côtés. Un lien de pointage ne s'ouvre que sur des activités que la personne connectée peut modifier ; celui d'un intervenant qui pointe une autre activité ne se règle ni ne s'envoie. | `core/permissions.py`, `core/voir_comme.py`, `administration/forms_referentiels.py`, `administration/views_intervenants.py` |
| Gestion des comptes resserrée (DRO-02) | Profil « Agent » livré sans « comptes », « paramètres » ni « journal » ; gestion des comptes réservée à l'administrateur et au profil « Responsable » qu'il donne ; seul l'administrateur donne les droits « comptes », « paramètres » et « données personnelles » et change l'adresse e-mail d'un compte, son mode de connexion et le compte de l'annuaire ou de Microsoft rattaché. Les comptes « Agent » non administrateurs perdent ces droits à la mise à jour (noté au journal). Avis de sécurité sans lien, par la file d'envoi, à l'adresse du compte (l'ancienne si elle change) lors d'un changement d'adresse, de mode de connexion ou d'une réinitialisation de la double authentification. | `core/migrations/0036_droits_resserres.py`, `core/services/comptes.py`, `accounts/mails.py` |
| Liens dans les textes envoyés (DRO-03) | Textes des e-mails, e-mails créés et page « Vos données personnelles » : toute adresse de site hors de cnil.fr, de l'adresse de l'application et des domaines réglés par l'administrateur est refusée à l'enregistrement (adresses ambiguës refusées : identifiant avant « @ », barre oblique inversée). Même vérification pour les textes repris dans ces e-mails (nom du service, noms d'activité, de site, de lieu et d'intervenant, adresse d'un site, motif d'annulation). Sur la page publique, une adresse hors liste s'affiche sans lien. | `core/liens.py`, `administration/forms.py`, `core/views.py` |
| Absences et inscription par secteur (DRO-05) | La liste des absences répétées ne montre que les personnes qui ont une absence comptée ou une inscription « à confirmer » sur une activité que l'agent peut lire, et seulement ces séances ; le nombre reste celui de la règle (toutes activités). Le détail d'une personne demande l'accès à sa fiche. L'écran « inscrire une personne » ne montre que ses inscriptions à venir sur les activités lisibles. | `core/services/absences.py`, `participants/views.py`, `activites/views.py` |
| Textes des e-mails surveillés (DRO-06) | Ancien et nouveau objet et texte notés au journal à chaque changement d'un e-mail, à la création d'un e-mail et à chaque changement de la page « Vos données personnelles » ; avis par la file d'envoi à chaque administrateur et à l'adresse du DPO (réglée par le DPO ou l'administrateur seulement ; l'ancienne adresse est prévenue quand elle change). « Rétablir le texte d'origine » pour les e-mails du service. | `core/services/textes_emails.py` |
| Recherche du suivi des e-mails (DRO-11) | La recherche sur l'adresse exacte du destinataire n'est faite que pour un compte qui voit toutes les coordonnées. | `administration/views_emails.py` |
| Écran laissé ouvert (DRO-12) | Le serveur donne à chaque page d'un agent connecté la limite d'inactivité ; sans geste sur l'écran pendant ce temps, la page est masquée derrière « Session terminée » (rien n'est effacé de l'appareil). Script commun, avec un appel possible avant la fin pour un avertissement. | `core/static/core/fin-de-session.js` |
| « Voir comme » (aperçu des droits) | Réservé au droit « comptes et droits » ; cible : un compte actif autre que soi, ou un profil (agent transitoire jamais enregistré), jamais un compte ou un profil qui gère lui-même les comptes. Lancé et terminé par un formulaire protégé ; gardé dans la session ; fin au bout de 30 minutes, à la déconnexion, ou dès que la cible ou l'agent réel ne remplit plus les conditions. **Lecture seule stricte** : toute requête autre que GET, HEAD, OPTIONS refusée (sauf fin de l'aperçu et déconnexion), ainsi que les exports et téléchargements, le mode hors connexion et « Mon compte » ; toute écriture en base pendant la requête est en plus refusée (garde-fou de la base, sauf le journal). Coordonnées des participants : seulement si la cible **et** l'agent réel peuvent les voir. Début et fin notés au journal, au nom de l'agent réel ; toute écriture du journal pendant l'aperçu lui est attribuée, avec la mention de l'aperçu. | `core/voir_comme.py` |
| Annuaire / Microsoft | Facultatifs, désactivés par défaut, isolés chacun dans un module ; LDAPS et certificat vérifié (serveur de secours essayé seulement si le premier ne répond pas), sauf liaison en clair décidée par la DSI (`SENIORS_LDAP_TLS=non` : mots de passe des agents en clair entre le serveur et l'annuaire, avertissement à chaque contrôle ; à remplacer par LDAPS dès que possible) ; comptes rattachés un par un par l'administrateur, limités au groupe choisi, comptes Windows désactivés exclus ; jeton OIDC vérifié entièrement (compte membre du locataire, dispense du code de l'application seulement si Microsoft vient de redemander mot de passe et double authentification) ; contrôles repris de Rendevo (`docs/securite/socle-commun-rendevo.md`). | `accounts/directory.py`, `accounts/oidc.py` |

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
- Une tablette perdue avec une session ouverte donne accès à l'application jusqu'à la déconnexion par inactivité :
  verrouillage de la tablette obligatoire ; désactiver le compte en cas de perte. À la fin de l'inactivité, la page
  restée ouverte se masque (« Session terminée »), mais seulement si aucun geste n'a été fait sur elle.
- Après une déconnexion **automatique** (inactivité, durée maximale), les noms des inscrits du jour sont effacés dès
  qu'une page s'ouvre hors session (page de connexion), mais les pointages en attente restent sur la tablette pour
  pouvoir être envoyés à la reconnexion ; ils sont effacés au « Quitter » suivant. Choix volontaire : ne pas perdre un
  pointage fait sans réseau.
- Pas encore de test d'intrusion : à prévoir avec le RSSI avant l'ouverture sur Internet.
