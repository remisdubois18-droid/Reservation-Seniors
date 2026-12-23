# Guide de l'agent

Ce guide explique, pas à pas, ce que vous ferez chaque jour avec l'application **Activités Seniors**, sur la tablette
ou sur l'ordinateur. Vous le retrouvez dans l'application : menu **Aide**.

## 1. Se connecter

1. Ouvrez l'application (l'icône « Seniors » sur la tablette, ou l'adresse donnée par le service) : la première page
   est la connexion. Il n'est pas possible de créer un compte soi-même : demandez-le à un
   collègue agent ou à un administrateur.
2. Tapez votre **adresse e-mail** et votre **mot de passe**, puis touchez « Se connecter ».
3. Ouvrez l'application d'authentification de votre téléphone et tapez le **code à 6 chiffres** affiché pour
   « Activités Seniors ».

**La première fois** : ouvrez d'abord le lien reçu par e-mail (« Votre accès à Activités Seniors » ou « Activez la
double authentification »), **dans le navigateur où vous allez vous connecter**, dans les 3 jours. Puis connectez-vous :
l'application vous montre un code carré (QR). Installez une application d'authentification sur votre téléphone
(Microsoft Authenticator, FreeOTP ou Aegis), scannez le code, puis tapez le code à 6 chiffres. Notez ensuite vos
**10 codes de secours** sur papier et rangez-les : ils servent si vous perdez votre téléphone. Vous recevez un e-mail
qui confirme l'activation : si vous n'êtes pas à l'origine de cet e-mail, prévenez tout de suite l'administration.
Lien expiré (plus de 3 jours) : demandez à l'administration de vous le renvoyer.

**Compte limité au pointage** : si l'administration l'a réglé pour votre profil, le mot de passe suffit (pas de code
ni de téléphone), mais seulement depuis le réseau de la collectivité ou une tablette reconnue (où un collègue s'est
déjà connecté avec son code) ; ailleurs, le code est demandé. « Mon compte » l'indique. Si vos droits s'élargissent
ensuite, l'application vous déconnecte et vous demandera le code à la connexion suivante.

**Sans rien faire pendant une heure** (durée réglée par l'administrateur), l'application vous déconnecte. Remplir
un formulaire sans l'enregistrer ne compte pas : deux minutes avant la déconnexion, une fenêtre « Votre session va se
fermer » s'affiche ; touchez **« Rester connecté »** pour garder ce que vous êtes en train de saisir. Un écran
resté ouvert se masque ensuite derrière « Session terminée » : touchez « Se reconnecter ». Les pointages pas encore
envoyés restent gardés sur la tablette. Pour partir, touchez **« Quitter »** en haut à droite : cela efface aussi les
séances du jour et les noms des inscrits gardés sur la tablette. Restent vos réglages d'affichage du pointage, et les
pointages pas encore envoyés (voir « Pointer sans réseau »).

## 2. Faire le pointage

1. Sur l'**Accueil**, le jour d'aujourd'hui est choisi. Touchez un autre jour en haut pour voir avant ou après.
2. Touchez **« Faire le pointage »** à côté de l'activité.
3. **Tout le monde est déjà noté présent.** Touchez **« Absent »** pour les personnes qui ne sont pas venues.
4. Touchez **« Valider le pointage »** : l'application récapitule les absents. Touchez **« Oui, valider »**.

À savoir :

- Le pointage s'ouvre à l'heure de début de la séance (avant : bouton gris « Pointage le jour même »).
- Boutons en haut de la liste : **ordre alphabétique** ou **ordre d'inscription**, et **« Prénom Nom »** ou
  **« Nom Prénom »**. La tablette se souvient de votre choix.
- **Une personne non inscrite est venue, ou s'inscrit au dernier moment ?** Touchez « Ajouter une personne » (sur l'écran
  de pointage, ou dans la séance : « Ajouter une personne (séance commencée) », pendant et après la séance),
  cherchez son nom, touchez-le. Si la
  séance est complète, l'application demande d'**autoriser le dépassement des places** : c'est enregistré à votre nom
  (visible dans la séance et dans le journal).
- **Une erreur ?** Rouvrez le pointage, touchez **« Corriger le pointage »**. Chaque correction est gardée.
- Si une collègue a ouvert le même pointage sur une autre tablette, un message vous prévient. Vous pouvez continuer.

## 3. Pointer sans réseau

Dans certains lieux, la tablette capte mal. Ce n'est pas grave :

1. **Avant de partir**, quand le réseau marche, connectez-vous et ouvrez l'Accueil : la tablette garde les séances du
   jour, les noms des inscrits et la page de pointage hors connexion. « Quitter » efface tout cela : il suffit de se
   reconnecter et d'ouvrir l'Accueil pour que la tablette le garde de nouveau.
   La tablette ne garde les noms que pour la journée : jusqu'à **2 heures après la fin de la dernière séance du
   jour** (durée réglée par l'administrateur), et jamais plus de 10 heures après votre connexion. Ensuite, la page
   hors connexion n'affiche plus les noms et ne permet plus de pointer ; un pointage fait plus tard sur la tablette
   n'est pas enregistré (un message le dit quand il arrive au serveur) : faites alors le pointage avec le réseau.
2. Sur place, sans réseau, ouvrez l'application : la page **« Pointage hors connexion »** s'affiche. Pointez comme
   d'habitude et validez. Les noms sont rangés et écrits comme vous l'avez choisi sur l'écran de pointage (ordre
   alphabétique ou d'inscription, « Prénom Nom » ou « Nom Prénom »).
3. Un bandeau sombre indique **« Hors connexion — 1 pointage en attente d'envoi »**.
4. Quand le réseau revient, le pointage **part tout seul**. Un message le confirme ; sur l'Accueil, la séance
   passe à « Pointage fait ».

**Pointage refusé** : si le serveur refuse le pointage (séance annulée entre-temps, séance pas encore commencée,
séance que vous ne pouvez pas pointer, délai sans réseau dépassé…), il **reste sur la tablette**, dans un bandeau
rouge qui en donne la raison, avec deux boutons : **« Réessayer »** (par exemple une fois la séance commencée) et
**« Abandonner »** (le pointage est retiré de la tablette). Le serveur garde aussi le pointage refusé dans « Écarts
hors connexion », où un collègue qui peut pointer la séance peut l'**appliquer au pointage**.

**Réseau faible** : parfois la tablette semble connectée, mais rien ne passe. Si l'envoi du pointage ne reçoit pas de
réponse au bout de 15 secondes, le pointage est gardé sur la tablette (message « Le réseau ne répond pas… ») et part
tout seul dès que la connexion le permet. Les absents cochés ne sont pas perdus.

Le bouton **« Pointage hors connexion »** de l'Accueil n'apparaît que lorsque la tablette n'a plus de réseau. Si la
page hors connexion est ouverte alors que le réseau est là, « Faire le pointage » ouvre l'écran de pointage habituel.

**« Quitter » sans réseau** : la déconnexion n'est pas possible tout de suite. La tablette efface aussitôt les noms
des inscrits et affiche « Pas de réseau : la déconnexion n'est pas encore faite ». **Verrouillez la tablette** : la
déconnexion se fera d'elle-même dès le retour du réseau (vos pointages en attente partent d'abord).

**Pointages en attente et « Quitter »** : un pointage pas encore envoyé n'est jamais effacé. Si vous quittez avant son
envoi, l'application vous le dit et le garde sur la tablette : il partira quand vous vous reconnecterez **sur cette
tablette**.

**Tablette partagée** : si une collègue a laissé des pointages en attente, un bandeau vous prévient à votre connexion
(« 2 pointages de Claire Fabre attendent sur cette tablette… »). Elle peut se reconnecter sur cette tablette pour les
envoyer ; ou bien touchez **« Les envoyer à mon nom »** : ils sont enregistrés à votre nom, et le journal garde le nom
de la collègue. Seules les séances que vous avez le droit de pointer peuvent partir ainsi ; les autres restent sur la
tablette pour elle.
Si la séance avait déjà été pointée sur une autre tablette avec des différences, un message vous propose de choisir la
version à garder. Si une personne a été inscrite (liste d'attente qui avance…) ou s'est retirée après le chargement de la tablette, le
message d'envoi le signale (« À vérifier dans le pointage de la séance… ») : la personne inscrite entre-temps est
notée présente par défaut ; ouvrez le pointage de la séance et corrigez-le si besoin (ou ajoutez sur place une personne
retirée qui est finalement venue). Le journal le garde aussi.

## 4. Inscrire une personne

La personne inscrite reçoit un **e-mail de confirmation** (si elle a une adresse), puis un **rappel** avant chaque
séance, avec son lien personnel pour annuler sa venue.

1. Menu **Activités** : la semaine s'affiche. Changez de semaine avec les boutons.
2. Touchez la **séance**.
3. Touchez **« Inscrire une personne »**, tapez le début du **nom ou du prénom**, touchez la personne. Seules les
   personnes dont l'adhésion de l'année comprend une formule de l'activité sont proposées : si quelqu'un manque,
   vérifiez sa fiche (adhésion, formule).
4. Sa fiche apparaît : formule, adhésion, autres inscriptions. Si vous le souhaitez, cochez
   **« Inscrire chaque semaine »** (un récapitulatif s'affiche avant de confirmer).
5. Touchez **« Oui, inscrire »**.

Ce que l'application fait seule :

- **Séance complète** : la personne va sur la **liste d'attente**, à la suite.
- **Pas d'adhésion pour l'année, ou formule qui ne donne pas accès à l'activité, ou déjà inscrite à la même heure** :
  un message explique pourquoi l'inscription est impossible.
- **Personne qui a beaucoup d'absences** : l'inscription est « **à confirmer** ». Un agent doit la confirmer (onglet
  « Inscrits » de la séance, ou « Absences répétées »).

## 5. Retirer une personne

Dans la séance, onglet **Inscrits**, touchez **« Retirer »** à côté du nom.

- Plus de 24 heures avant la séance : le retrait est simplement noté.
- **Moins de 24 heures avant** : choisissez **« Justifié »** ou **« Non justifié »**. Un retrait non justifié compte
  comme une absence. Ce choix peut être changé plus tard depuis la fiche de la personne.
- Le **motif** est facultatif. **Ne notez jamais de raison médicale** (maladie, hospitalisation…) : écrivez plutôt
  « Empêchement » ou laissez vide. Le motif n'est visible que des collègues qui voient le téléphone et l'e-mail de la
  personne.

La place libérée est donnée **automatiquement** à la première personne de la liste d'attente, qui reçoit un e-mail.
Si elle n'a pas d'e-mail, elle apparaît dans la liste **« À contacter »**.

**La personne peut aussi annuler elle-même** avec le lien de ses e-mails (confirmation d'inscription, rappel deux
jours avant), sans compte. Si elle le fait moins de 24 heures avant, l'annulation est **« à qualifier »** : l'accueil
l'indique, et la page **Absences répétées** (ou sa fiche) propose **« Justifié »** ou **« Non justifié »**. Tant que ce
n'est pas choisi, elle ne compte pas comme une absence.

## 6. La séance : modifier ou annuler

Onglet **« La séance »** : **Modifier** (horaire, lieu, intervenant, nombre de places — jamais moins que le nombre
d'inscrits) ou **Annuler la séance**. Les inscrits sont prévenus par e-mail, ou ajoutés à « À contacter ». Le motif
de l'annulation est écrit dans l'e-mail : n'y notez jamais de raison médicale, même celle de l'intervenant (par
exemple « Intervenant indisponible »). Il est effacé avec les noms des personnes, à la fin de la durée de conservation.

## 7. Les participants

Menu **Participants** : la liste à gauche, par pages de 50 (« Précédente », « Suivante »), la fiche à droite. Pour
trouver quelqu'un, tapez au moins 2 lettres de son nom ou de son prénom (les accents ne comptent pas) : seules les
fiches trouvées s'affichent. Sur une fiche ouverte, le même champ permet d'en chercher une autre.

- **Créer une fiche** : nom, prénom, formule ; téléphone et e-mail si la personne le souhaite.
- **Modifier** : depuis la fiche.
- **Absences répétées** : les personnes qui ont atteint le seuil, avec « Voir le détail ». Vous n'y voyez que les
  personnes et les séances des activités que vous voyez ; le nombre d'absences, lui, compte toutes les activités.
  « Voir le détail » demande l'accès à la fiche de la personne.
- **À contacter** : les personnes sans e-mail à prévenir par téléphone. Après l'appel, touchez **« Prévenu(e) »**.
- Si le téléphone et l'e-mail ne s'affichent pas, c'est que votre profil ne le permet pas.

**Fin d'année : le renouvellement.** Chaque personne doit être renouvelée pour l'année suivante, sinon sa fiche est
désactivée le **1er janvier** et ses inscriptions à venir sont annulées (les places vont à la liste d'attente, sans
retour possible).

- À partir du 15 décembre, l'Accueil affiche **« Renouvellement : N fiches à traiter avant le 1er janvier »**.
  Touchez **« Préparer le renouvellement »**, cochez les personnes qui continuent, puis confirmez.
- Pour changer la formule d'une personne : ouvrez sa fiche, puis **« Modifier le renouvellement »**.
- Vers le 20 décembre, vous recevez un e-mail de rappel s'il reste des fiches à renouveler.
- Si vous ne voyez ni le bandeau ni l'écran, c'est que votre profil ne permet pas de modifier les fiches.

## 8. Les statistiques

Menu **Statistiques** : choisissez la période (ce mois, mois dernier, cette année, ou des dates), et un site ou
tous. Touchez **« Exporter pour Excel »** pour obtenir le fichier.

Les données des personnes sont gardées 24 mois : une séance plus ancienne n'affiche plus de noms (« Durée de
conservation passée »), seulement ses nombres d'inscrits, de présents et d'absents, et ne se pointe plus. Les
statistiques la comptent toujours, sauf pour le nombre de personnes différentes.

## 9. Intervenant extérieur (lien de pointage)

Un intervenant extérieur n'a pas de compte : il reçoit par e-mail un **lien de pointage** personnel (envoyé par
l'administration). Le jour de la séance, il ouvre ce lien : ses séances du jour s'affichent ; dès l'heure de début, il
touche la séance, marque **« Absent »** les personnes qui ne sont pas venues (tout le monde est « Présent » au départ),
puis **« Valider le pointage »** et **« Oui, valider »**. Pour une erreur après validation, il prévient le service :
un agent corrige le pointage. Le lien ne marche pas sans réseau.
Une fiche d'une page, à lui remettre, l'explique : [fiche de l'intervenant extérieur](fiche-intervenant.md).

## 10. Créer le compte d'un collègue

Un agent crée lui-même les comptes de ses collègues, sans passer par la DSI.

1. « Je veux… » → **« Ajouter un collègue »** : prénom et nom, adresse e-mail professionnelle, puis le rôle (**Agent**,
   **Gestionnaire** ou **Animateur** ; « Comparer les rôles dans un tableau » les explique).
2. Touchez « Vérifier », relisez, puis **« Oui, créer le compte »**.
3. Votre collègue reçoit un e-mail et a **3 jours** pour activer son compte. Passé ce délai : « Changer les droits d'une
   personne », touchez son nom, puis « Renvoyer » (lien d'accès).

Au même endroit, vous pouvez changer ses droits, réinitialiser sa double authentification (téléphone perdu) ou
**désactiver** son compte quand il quitte le service. Chaque action est notée au journal à votre nom.

L'administrateur reste le seul à créer ou régler les comptes administrateurs, DPO et responsables, à changer une adresse
e-mail et à régler **votre** compte. Vous ne pouvez pas donner un droit que vous n'avez pas.

## 11. En cas de souci

- **Téléphone perdu** : utilisez un code de secours, puis demandez à un collègue agent ou à l'administrateur de réinitialiser
  votre double authentification.
- **« Trop d'essais »** : le blocage peut durer jusqu'à une heure ; en cas de doute, appelez un collègue agent ou l'administrateur, qui peut « Débloquer » votre compte. Sur
  votre appareil habituel (celui où vous vous êtes déjà connecté avec votre code), les essais faux de quelqu'un
  d'autre ne vous bloquent pas.
- **« Beaucoup d'essais de connexion en ce moment »** : l'application ralentit les essais d'un appareil qu'elle ne
  connaît pas pendant une attaque ; patientez quelques secondes et réessayez.
- **Mot de passe refusé car trop simple** : choisissez une phrase de plusieurs mots à vous ; les mots de passe
  courants, les mots comme Seniors, Montluçon, mairie ou l'année, et les répétitions sont refusés.
- **Mot de passe oublié** : lien « Mot de passe oublié ? » sur la page de connexion. L'e-mail arrive dans les
  minutes qui suivent (regardez aussi les courriers indésirables) ; une nouvelle demande n'est possible qu'un
  quart d'heure plus tard.
