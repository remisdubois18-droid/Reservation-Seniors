# Guide de l'administrateur

Menu **Administration** : la page **« Je veux… »** liste ce que vous pouvez faire, en langage courant. Vous ne voyez
que les tâches permises par vos droits. Ce guide est aussi dans l'application : menu **Aide**.

## Ajouter un collègue

1. « Ajouter un collègue » : prénom et nom, adresse e-mail, mode de connexion (mot de passe de l'application ; ou
   annuaire de la collectivité, ou compte Microsoft, si la DSI les a activés), puis **son rôle**.
2. Vérifiez le récapitulatif, touchez « Oui, créer le compte ».
3. La personne reçoit un e-mail pour choisir son mot de passe (compte de l'annuaire ou Microsoft : un e-mail avec le
   lien d'activation). Elle a **3 jours** pour ouvrir ce lien puis se connecter dans le même navigateur et activer la
   double authentification : le mot de passe seul ne suffit pas pour installer un téléphone. Passé ce délai, la fiche
   du collègue l'indique : touchez « Renvoyer » (lien d'accès). Elle reçoit un e-mail d'avertissement à l'activation.

Rôles proposés (profils préréglés), chacun décrit à l'écran : **Administrateur** ; **Agent** (séances, inscriptions,
fiches, statistiques, activités et listes, et comptes des collègues ; ne règle ni les paramètres et textes des e-mails,
ni le journal, ni les données personnelles) ; **Responsable** (comme un agent, plus les profils et le
journal : seul l'administrateur le donne, à la personne qu'il choisit pour l'épauler) ; **Gestionnaire** (organise
les activités au quotidien) ; **Animateur** (pointage et lecture des inscrits, sans coordonnées ni statistiques) ;
**DPO** (délégué à la protection des données : seulement les données personnelles, voir plus bas). Le récapitulatif
montre ce que le rôle choisi permet.

## Voir qui peut faire quoi, créer ou supprimer un profil

« Je veux… » → **Créer, modifier ou supprimer un profil (rôle)** (ou le bouton « Qui peut faire quoi ? » de « Collègues
et droits ») : un tableau, une ligne par droit, une colonne par profil.

Les profils sont communs à tout le service : seuls l'administrateur et les responsables les créent, les modifient ou les
suppriment. Un agent voit le tableau et choisit parmi les profils existants.

- **Créer un profil** : un nom (« Accueil mairie annexe »…), une phrase « pour qui », puis les droits ; on peut partir
  des droits d'un profil existant et les ajuster. Le profil est ensuite proposé à « Ajouter un collègue ».
- **Modifier un profil** (touchez-le) : nom, phrase et droits. Cela s'applique aux comptes créés ensuite ; les comptes
  existants gardent leurs droits.
- **Supprimer un profil** (en bas de sa page) : les comptes qui l'avaient gardent exactement leurs droits, affichés
  « Droits personnalisés ». Le profil « Administrateur » ne se supprime pas.
- **Double authentification** (carte « Connexion » du profil) : obligatoire pour tous les profils au départ. Elle ne
  peut être rendue facultative que pour un profil **limité au pointage** : ni fiches des participants, ni téléphone
  ni e-mail, ni modification des séances (« Voir seulement »), ni statistiques, ni administration. La personne ne
  voit alors que le nom et le prénom des inscrits, ajoute au pointage les personnes autorisées sur les activités dont
  elle est animatrice, et se connecte avec son seul mot de passe. Ce réglage vaut **tout de suite** pour les comptes
  qui ont ce profil (les autres droits, eux, ne changent que pour les comptes créés ensuite). Il est vérifié à chaque
  page : si les droits d'un de ces comptes s'élargissent (droit ajouté sur sa fiche, accès en modification à un site
  ou une activité), la personne est déconnectée et le code lui est demandé à la connexion suivante. **Même
  facultative, la connexion sans code n'est permise que depuis le réseau de la collectivité ou une tablette
  reconnue** (un appareil où un collègue s'est déjà connecté avec son code depuis moins de 90 jours) ; ailleurs, le
  code est demandé. L'écran du profil le rappelle en rouge.

Réglage de départ (un intervenant extérieur n'a pas de compte :
voir « Intervenants extérieurs : le lien de pointage ») :

| Ce que la personne peut faire | Administrateur | Responsable | Agent | Gestionnaire | Animateur |
|---|---|---|---|---|---|
| Séances et inscrits (inscrire, créer, modifier, annuler) | Voir et modifier | Voir et modifier | Voir et modifier | Voir et modifier | Voir seulement |
| Faire le pointage | Oui | Oui | Oui | Oui | Oui |
| Ajouter une personne au pointage | Oui | Oui | Oui | Oui | Sur les activités où il est animateur |
| Confirmer ou non les inscriptions « à confirmer » | Oui | Oui | Oui | Oui | Non |
| Fiches des participants | Voir et modifier | Voir et modifier | Voir et modifier | Voir et modifier | Celles de ses inscrits, en lecture |
| Téléphone et e-mail des participants | Toutes | Toutes | Toutes | Toutes | Non |
| Personnes à contacter (sans e-mail) | Voir et noter « prévenu(e) » | Voir et noter « prévenu(e) » | Voir et noter « prévenu(e) » | Voir et noter « prévenu(e) » | Non |
| Préparer le renouvellement de fin d’année | Oui | Oui | Oui | Oui | Non |
| Absences répétées | Oui | Oui | Oui | Oui | Oui |
| Statistiques et export Excel | Oui | Oui | Oui | Oui | Non |
| Activités, formules, sites, lieux et intervenants | Oui | Oui | Oui | Oui | Non |
| Paramètres et e-mails aux participants | Oui | Non | Non | Non | Non |
| Journal : qui a modifié quoi | Oui | Oui | Non | Non | Non |
| Comptes et droits des collègues | Oui | Oui (sauf administrateurs, DPO et responsables) | Oui (sauf administrateurs, DPO et responsables) | Non | Non |
| Créer, modifier ou supprimer un profil | Oui | Oui (sauf administrateur, DPO et responsable) | Non | Non | Non |
| Données personnelles : copie, limitation, anonymisation, conservation et consultations des fiches | Oui | Non | Non | Non | Non |
| Double authentification à la connexion | Obligatoire | Obligatoire | Obligatoire | Obligatoire | Obligatoire (peut être rendue facultative) |

Un **agent** crée et règle lui-même les comptes de ses collègues, sans passer par la DSI. Le reste de l'administration
(paramètres, textes des e-mails, journal) n'est pas dans son profil : un administrateur peut toujours donner un droit à un
compte ou au profil, s'il le décide. Un compte qui a **à la fois** les comptes et le journal est traité comme un
responsable : seul l'administrateur le crée et le règle.

Les agents se règlent entre eux : si vous retirez un droit à un agent ou désactivez son compte, un autre agent peut revenir
sur ce choix (c'est noté au journal). Un agent limité à certains sites ne peut donner aucun rôle qui dépasse ses droits :
l'administrateur crée alors le compte.

Dans « Collègues et droits », chaque personne a le résumé de ses droits réels ; « (ajusté) » signale des droits qui ne
sont plus exactement ceux de son profil. La fiche d'un collègue détaille chaque droit.

## Changer les droits d'une personne

Touchez la personne, puis « Changer les droits » :

- **Partir d'un profil préréglé** (bouton) puis ajuster.
- **Sur toutes les activités** : aucun accès, lecture (voir les séances et les inscrits) ou modification (inscrire,
  retirer, créer et modifier les séances).
- **Exceptions par secteur** : un autre niveau pour un site entier (Maison des Aînés…) ou pour une seule activité.
  L'activité l'emporte sur le site.
- **Participants** : fiches (aucun accès, lecture, modification) et **coordonnées** (aucune, celles de ses secteurs,
  toutes).
- **Autres fonctions** : pointage, statistiques, activités et listes, paramètres, journal, comptes et droits, données
  personnelles.

Depuis la fiche du compte : renvoyer l'e-mail d'accès, **réinitialiser la double authentification** (téléphone perdu),
**désactiver** le compte (départ). Il reste toujours au moins une personne qui peut gérer les comptes.

**Adresse e-mail, mode de connexion et compte de l'annuaire ou de Microsoft rattaché** : seul l'administrateur les
change (un agent ou un responsable change seulement le nom). Quand l'adresse, le mode de connexion ou la double
authentification d'un compte changent, un **avis de sécurité** part à l'adresse du compte (à l'ancienne adresse si
elle vient de changer), par la file d'envoi, sans lien : la personne qui n'était pas au courant prévient
l'administrateur. Ces avis sont visibles dans « Suivre les e-mails envoyés ».

**Qui règle qui.** L'**administrateur** (tous les droits : profil « Administrateur ») règle tous les comptes et tous
les profils. Lui seul donne les droits **« Paramètres et textes des e-mails »** et **« Données personnelles »**, et les
comptes **avec** le journal (profil « Responsable »). Une personne qui gère les comptes sans être
administrateur (un **Agent** ou un **Responsable**) est autonome pour les comptes de ses collègues : elle voit tous les comptes, mais
ne règle que ceux qui n'ont aucun droit de plus que les siens : jamais son propre compte, ni un compte
administrateur, DPO ou responsable, ni un compte qui a un droit que seul l'administrateur donne. **Être animateur
d'une activité compte comme un droit** (voir ses séances, les pointer, lire la fiche de ses inscrits) : un agent
ou un responsable limité à un site ne règle pas le compte d'un animateur d'un autre site, et ne le « voit » pas comme lui.
Elle ne donne jamais un droit qu'elle n'a pas, ni un droit réservé à l'administrateur : **seul l'administrateur crée
les comptes DPO et responsables**. Les profils « Administrateur », « Responsable » et « DPO » ne se modifient que par
l'administrateur. Un compte réservé à l'administrateur porte la mention « Administrateur seulement » dans la liste des
collègues. Il reste toujours au moins un administrateur actif. Un compte DPO n'est jamais proposé comme animateur
d'une activité.

## Voir comme un collègue ou un profil

Pour vérifier qu'un collègue voit bien ce qu'il lui faut (ni plus, ni moins), vous pouvez regarder l'application
**avec ses yeux**. Réservé aux personnes qui gèrent les comptes et les droits.

1. **Un collègue** : « Collègues et droits », touchez la personne, puis **« Voir comme »**.
   **Un profil** : « Qui peut faire quoi ? », en bas de la page, **« Voir comme »** à côté du profil. Vous voyez
   alors ce que verrait un nouveau compte qui reçoit ce profil (sans réglage par site, sans activité animée).
2. L'application s'affiche comme pour cette personne : même menu, mêmes écrans, mêmes refus. Un bandeau foncé, en haut
   de chaque page, le rappelle : « Aperçu : vous voyez l'outil comme … ».
3. Pour finir : bouton **« Revenir à mon compte »** dans le bandeau. L'aperçu s'arrête aussi tout seul au bout de
   **30 minutes**, quand vous vous déconnectez, si le compte est désactivé ou devient administrateur ou responsable, ou
   si le profil est supprimé. Si vous changez les droits de la personne entre-temps, l'aperçu suit ses nouveaux droits.

Bon à savoir :

- **Lecture seule** : pendant l'aperçu, rien ne peut être modifié (inscrire, pointer, enregistrer… sont refusés avec
  le message « Aperçu en lecture seule »). Les téléchargements et exports (statistiques Excel, export d'une fiche),
  le pointage hors connexion et « Mon compte » ne sont pas disponibles.
- **Téléphone et e-mail des participants** : affichés seulement si la personne regardée **et vous** avez le droit de
  les voir. L'aperçu ne vous montre jamais plus que ce que vous voyez déjà.
- **Pas pour les administrateurs ni les responsables** : ils voient déjà toute l'administration ; « Voir comme »
  n'est pas proposé pour eux. Pas non plus pour vous-même.
- **Pas plus de droits que vous** : si la personne ou le profil a un droit que vous n'avez pas (par exemple les
  statistiques ou le journal), « Voir comme » est refusé et le message dit lequel.
- **Journal** : le début et la fin de chaque aperçu sont notés à votre nom (« Voir qui a modifié quoi », catégorie
  « Comptes et droits »).

## Intervenants extérieurs : le lien de pointage

Un intervenant extérieur (professeur de yoga…) **n'a pas de compte**. « Je veux… » → **Intervenants et liens de
pointage** → **Ajouter un intervenant extérieur** (ou touchez un intervenant déjà dans la liste) :

1. Indiquez son **nom**, **son adresse e-mail**, **les activités qu'il pointe** et la **date de fin** du lien
   (dans deux mois, proposé ; au plus 4 mois après l'envoi, durée maximale réglée par l'administrateur dans « Régler
   les paramètres »). Enregistrez.
2. Dans la carte **« Envoyer le lien »**, touchez **« Envoyer le lien de pointage »** : il reçoit un e-mail avec son
   lien personnel. Après l'envoi, le bouton devient **« Renvoyer le lien »**. **Chaque envoi crée un nouveau lien** :
   celui envoyé avant ne fonctionne plus. La carte indique jusqu'à quand le lien fonctionne et sa **dernière
   utilisation** (dernière séance ouverte avec le lien ; aussi dans la liste des intervenants).
3. Le jour de la séance, le lien lui montre ses séances du jour ; dès l'heure de début, la liste des inscrits
   (prénoms et noms seulement) avec « Présent / Absent », puis « Valider ». Il ne voit ni fiches, ni coordonnées, ni
   autres jours, et ne peut pas corriger un pointage validé : les agents le corrigent si besoin. Le pointage indique
   « validé par … (intervenant extérieur, lien de pointage) ». **Plus de la moitié d'absents** : l'adresse du service
   (« Régler les paramètres ») reçoit un e-mail pour vérifier ce pointage (sans nom de participant), et le journal le
   note.

**« Rendre le lien inutilisable »** si le lien a pu être transféré ; le lien cesse aussi de fonctionner après sa date
de fin, si son adresse e-mail change ou si l'intervenant est désactivé. Le lien se gère avec le droit « Comptes et
droits des collègues » (il donne accès aux noms des inscrits) ; le nom et le statut de l'intervenant, avec le droit
« Activités, formules, sites, lieux et intervenants ».

Pour expliquer le pointage à l'intervenant, remettez-lui la **[fiche de l'intervenant extérieur](fiche-intervenant.md)**
(menu **Aide** → « Fiche de l'intervenant extérieur », bouton « Imprimer cette fiche »).

Seules **les activités dont vous pouvez modifier les séances** sont proposées pour le lien. Si un intervenant pointe
déjà une activité que vous ne pouvez pas modifier (un autre site), son adresse, ses activités et l'envoi du lien sont
réglés par une personne qui le peut ; vous pouvez seulement rendre son lien inutilisable.

## Sites et lieux

« Je veux… » → **Gérer les sites et les lieux** :

- un **site** regroupe des activités : Maison des Aînés, Université du Temps de Vivre, ou un site extérieur
  (gymnase, piscine…), avec son **adresse** (facultative). Les droits des collègues et les statistiques peuvent se
  régler par site ;
- un **lieu** est l'endroit précis d'une séance (salle, parc…). Il est rattaché à un ou plusieurs sites (une salle
  partagée sert à plusieurs). « Ajouter un lieu à ce site » le rattache directement.

Le nom d'un lieu est **propre à chaque site** : la Maison des Aînés et l'Université du Temps de Vivre peuvent avoir
chacune leur « Salle 1 ». Ce sont alors deux lieux distincts : une séance dans l'une n'occupe pas l'autre. Un même
site ne peut pas avoir deux lieux du même nom. Pour une même salle qui sert à plusieurs sites, on crée **un seul
lieu** et on coche tous ses sites : il apparaît « partagé », et une séance d'un site y est signalée aux autres
(« salle déjà prise »). En enregistrant un lieu dont le nom existe déjà dans un autre site, l'application le
rappelle.

En créant une activité ou une séance, seuls **les lieux de son site** sont proposés. Les participants voient dans
leurs e-mails « salle – site, adresse » (par exemple « Salle 2 – Maison des Aînés, 12 rue des Tilleuls »).

## Activités et formules

- **Créer ou modifier une activité** : nom, site, description, lieu (parmi ceux du site) et intervenant par défaut,
  nombre de places, pictogramme, couleur, **formules autorisées**. Une activité qui ne sert plus se désactive (rien ne
  s'efface).
- **Animateurs de l'activité** (dans la fiche de l'activité) : les collègues cochés voient les séances de cette
  activité, en font le pointage, lisent la fiche de ses inscrits et peuvent ajouter une personne au pointage, même
  sans accès aux fiches ; sur les autres activités, non. Sur la fiche, un animateur sans accès aux fiches ne voit que
  ce qui concerne **les activités qu'il anime** : séances à venir, historique, présences, absences et motifs. Dans
  « Absences répétées », il ne voit que ses inscrits (« Seuil atteint », sans le nombre d'absences prises ailleurs) et,
  dans le détail, leurs absences dans ses activités. Comme c'est un droit, seuls **les comptes que vous pouvez
  régler** (« Comptes et droits ») sont proposés, et seulement sur **les activités dont vous pouvez modifier les
  séances**. Une activité ne change de site que si vous pouvez modifier ses séances, ici et sur le nouveau site.
- **Gérer les formules** : ajouter, renommer, désactiver (« Formule 1 », « Formule 2 », « Université du Temps de Vivre » au départ).

Les séances se créent dans le menu Activités : « Créer une séance » ou « Créer des séances répétées » (même jour et
même heure chaque semaine, jours fériés sautés si vous le souhaitez).

## Sessions, blocage et tablette perdue

La fiche d'un collègue (« Collègues et droits », touchez la personne) montre :

- **Sessions ouvertes** : chaque appareil où la personne est connectée (date de connexion, dernière activité, adresse
  IP, appareil). **« Fermer toutes les sessions »** la déconnecte partout, quel que soit son mode de connexion
  (mot de passe de l'application, annuaire ou Microsoft), et ses appareils ne sont plus reconnus. Les sessions sont
  aussi fermées d'elles-mêmes quand vous désactivez le compte, réinitialisez sa double authentification, changez son
  adresse e-mail ou son mode de connexion, ou lui retirez un droit, et quand elle choisit un nouveau mot de passe par
  le lien reçu.
- **Connexion suspendue** (après plusieurs mots de passe faux) : **« Débloquer »** remet les essais à zéro. Sur son
  appareil habituel, la personne n'est pas bloquée par les essais de quelqu'un d'autre.
- **Réinitialiser** (double authentification) : ferme ses sessions ; elle reçoit un e-mail d'avertissement et un lien
  d'activation valable 3 jours.

**Tablette (ou téléphone) perdue ou volée** — à faire tout de suite :

1. Sur la fiche de chaque collègue qui s'en servait : **« Fermer toutes les sessions »**. La tablette n'est plus
   connectée, et n'est plus une tablette reconnue.
2. Demandez à ces collègues de **changer leur mot de passe** (« Mon compte » → « Changer le mot de passe »), ou
   envoyez-leur un nouveau lien (« Renvoyer » sur leur fiche) ; pour un compte de l'annuaire, c'est le mot de passe de
   la collectivité qui se change. Si le téléphone de la double authentification est perdu aussi : « Réinitialiser ».
3. Prévenez la DSI pour qu'elle **efface la tablette à distance** avec son outil de gestion des tablettes : les noms
   des inscrits du jour et les pointages en attente gardés pour le mode hors connexion y sont effacés. Même sans
   cela, la tablette n'affiche plus les noms après la fin de la journée (marge du pointage sans réseau), et un
   pointage fait sur la tablette après cette limite n'est pas enregistré.
4. Vérifiez dans « Voir qui a modifié quoi » (catégorie « Connexions ») qu'aucune connexion suspecte n'a eu lieu.

## Régler les paramètres

Délai de retrait justifié (24 h), seuil d'absences répétées (3), période de calcul (année civile), adresse générique
du service (copie des e-mails), **contact technique et suppléant** (la personne à appeler en cas de panne ou de faille de
sécurité : ils s'affichent en haut de « Je veux… », et un rappel s'y affiche tant que le contact n'est pas renseigné),
création rapide de fiche au pointage, réservation de place par une inscription « à
confirmer », déconnexion après inactivité (60 minutes au départ, de 5 à 480), **marge du pointage sans réseau**
(2 heures au départ, de 0 à 10 : sans réseau, la tablette garde les noms des inscrits et permet de pointer jusqu'à la
fin de la dernière séance du jour plus cette marge, jamais plus de 10 heures après la connexion de l'agent ; un
pointage fait plus tard sur la tablette n'est pas enregistré). Pour l'administrateur seulement : durée maximale du lien
de pointage d'un intervenant extérieur (4 mois au départ, de 1 à 12 ; elle vaut aussi pour les liens déjà envoyés). La carte **Données personnelles (RGPD)** rappelle la durée de conservation ; les durées et le texte « Vos données personnelles » se règlent à part (partie « Données personnelles » plus bas).

**Pour joindre le service** (carte « Le service ») : téléphone, horaires d'ouverture et adresse postale. Ils
s'affichent en gros sur les pages ouvertes aux participants (lien personnel, « Vos données personnelles »,
« Accessibilité »), le téléphone en lien direct pour appeler, et en bas de tous leurs e-mails. Le repère
`{telephone_service}` les met aussi dans le texte d'un e-mail. Un élément laissé vide n'est pas affiché.

**Déclaration d'accessibilité** : la page publique « Accessibilité », en lien en bas de chaque page, est la déclaration
exigée par la loi (article 47 de la loi du 11 février 2005). Tant qu'aucun audit d'accessibilité n'a été fait, l'état
est « non conforme ». Après un audit, réglez ici l'état (non, partiellement ou totalement conforme), la date de la
déclaration, les résultats et les contenus non accessibles, l'adresse e-mail du contact accessibilité et les adresses
du schéma pluriannuel de mise en accessibilité de la collectivité et de son plan d'action de l'année. Les voies de
recours vers le Défenseur des droits sont toujours affichées.

**Domaines autorisés dans les liens** (carte « Liens dans les e-mails et les pages publiques », visible de
l'administrateur seulement) : un domaine par ligne, par exemple celui de la mairie. Les e-mails aux participants
partent de l'adresse officielle du service : pour qu'aucun lien piégé n'y soit glissé, un texte d'e-mail ou la page
« Vos données personnelles » qui cite un site hors de cette liste n'est pas enregistré, avec un message qui dit
quelle adresse pose problème. Toujours acceptés : cnil.fr et l'adresse de l'application. Sur la page publique, une
adresse hors de la liste s'affiche comme simple texte, sans lien. La même vérification s'applique aux textes repris
dans ces e-mails et sur ces pages : nom, téléphone, horaires et adresse du service, déclaration d'accessibilité,
noms des activités, des sites, des lieux et des intervenants, adresse des sites, motif d'annulation d'une séance. Un texte enregistré avant la mise à jour n'est vérifié qu'à son prochain
enregistrement : relisez une fois les textes des e-mails après la mise à jour.

**Adresses qui reçoivent les alertes de panne** (carte « Le service », sous « En cas de panne ou de faille de sécurité ») : une ou plusieurs adresses, séparées par des
virgules, par exemple la boîte de la personne qui gère le serveur et celle de la DSI. Elles reçoivent un e-mail
« [Activités Seniors] Alerte … » quand le site, la sauvegarde de la nuit, l'envoi des e-mails ou les tâches de la nuit
tombent en panne, ou quand le contrôle de la nuit trouve un problème (sauvegarde trop ancienne, copie hors du serveur
de plus de 8 jours, e-mails bloqués, disque presque plein, certificat bientôt expiré). Au plus un e-mail par heure pour
la même panne ; aucune donnée de participant. Tant que la case est vide, « Je veux… » le rappelle sous « Régler les
paramètres ». L'e-mail est à transmettre à la personne qui gère le serveur : il dit quoi faire en premier.

**Sécurité des connexions** (lien en bas de « Régler les paramètres », réservé à l'administrateur) :

- **Adresse qui reçoit les alertes de sécurité** : quand beaucoup d'essais de connexion échouent sur tout le site
  (essais de mots de passe en série), l'application ralentit les appareils inconnus et prévient cette adresse
  (au plus une fois par heure). Vide : tous les administrateurs sont prévenus.
- **Plages d'adresses du réseau de la collectivité** (une par ligne, par exemple `192.0.2.0/24`, à demander à la DSI) :
  seules ces adresses permettent la connexion sans code d'un profil limité au pointage (en plus des tablettes
  reconnues). Vide : seule la tablette reconnue le permet.
- **Verrouillage de l'annuaire de la collectivité** (seulement si la connexion par l'annuaire est réglée) : le nombre
  de mots de passe faux après lequel l'annuaire verrouille le compte Windows, et la durée de ce verrouillage, à
  demander à la DSI (0 si l'annuaire ne verrouille jamais). L'application s'arrête avant l'annuaire : au plus 3 essais,
  et 2 de moins que son seuil, puis l'accès par l'annuaire est suspendu au moins 30 minutes, sur tous les appareils.
  Tant que cette règle n'est pas indiquée, la règle par défaut s'applique (3 essais, puis 30 minutes) et l'accueil
  de l'administration le rappelle. Un seuil de 1 ou 2 est refusé : l'application ne pourrait pas s'arrêter avant
  l'annuaire (voir avec la DSI). « Débloquer » sur la fiche d'un collègue lève aussi cette suspension, mais ne rend
  qu'un essai, pour que l'annuaire ne verrouille pas le compte Windows.

## E-mails aux participants

« Je veux… » → **Choisir les e-mails envoyés aux participants et leur texte**. Pour chaque e-mail :

| E-mail | Quand | Par défaut |
|---|---|---|
| Confirmation d'inscription | Quand un agent inscrit la personne (un seul e-mail pour « Inscrire chaque semaine ») ou confirme une inscription « à confirmer » | Envoyé, sans copie au service |
| Rappel avant la séance | Avant chaque séance où la personne est inscrite | Envoyé **48 heures avant** (réglable de 1 à 168 h), sans copie : la personne a encore 24 h pour annuler sans retrait tardif |
| Inscription depuis la liste d'attente | Quand une place se libère | Envoyé, copie au service |
| Modification de séance | Quand l'horaire, le lieu ou l'intervenant change | Envoyé, copie au service |
| Annulation de séance | Quand une séance est annulée | Envoyé, copie au service |

- **Envoyer cet e-mail** : décochez pour ne plus l'envoyer. Pour les trois messages d'information (liste d'attente,
  séance modifiée ou annulée), les personnes concernées sont alors ajoutées à la liste « À contacter » : elles sont
  toujours prévenues.
- **Copie au service** : l'adresse générique (Régler les paramètres) reçoit une copie.
- **Texte** : les repères entre accolades (`{prenom}`, `{activite}`, `{date}`, `{seances}`, `{telephone_service}`…)
  sont remplacés automatiquement ; `{annulation}` ajoute la phrase avec le lien personnel d'annulation. Les
  coordonnées du service (Régler les paramètres) sont ajoutées d'office en bas de chaque e-mail.
- **Rétablir le texte d'origine** (en bas de la page de l'e-mail, quand son texte a été changé) : l'objet et le texte
  reprennent ceux livrés avec l'application ; les réglages (envoyé ou non, copie, délai) ne changent pas.
- **Chaque changement de texte est surveillé** : l'ancien et le nouveau texte sont notés au journal (« Voir l'ancien
  et le nouveau texte »), et chaque administrateur, ainsi que le délégué à la protection des données si son adresse
  est renseignée (voir « Données personnelles »), reçoit un e-mail d'avis avec les deux textes. Il en va de même à la
  création d'un e-mail et à chaque changement de la page « Vos données personnelles ». Si vous recevez un avis que
  personne n'attendait, vérifiez le texte et rétablissez-le.
- **Régler le lien d'annulation** : chaque personne a un lien personnel (dans la confirmation et le rappel) pour voir
  ses prochaines activités et annuler sa venue, sans compte. Vous pouvez le désactiver pour tous, et choisir ce que
  devient une annulation faite après le délai de retrait : **à qualifier par un agent** (par défaut), justifiée ou non
  justifiée d'office. Après chaque annulation faite avec le lien, la personne reçoit l'e-mail « Confirmation d'une
  annulation faite avec le lien » : toujours envoyé (si ce n'était pas elle, elle l'apprend ainsi), seul son texte
  se règle.
- **Durée de validité du lien** : le lien fonctionne jusqu'à 30 jours après la dernière séance citée dans l'e-mail
  qui le contient ; chaque nouvel e-mail le prolonge. Un lien expiré ne fonctionne plus jamais : l'e-mail suivant en
  contient un nouveau. Cette durée se règle dans **« Répondre à une demande sur les données personnelles »**, en bas
  de l'écran, par le DPO ou l'administrateur seulement.

Les e-mails partent dans la minute ; une personne sans adresse e-mail n'en reçoit pas. Quand le texte contient le
lien personnel, la copie au service part dans un message à part, sans le lien (personne d'autre ne peut annuler à la
place de la personne). Les compteurs « envoyés » ne comptent pas ces copies.

### Créer un e-mail

En bas de la même page, **Créer un e-mail** ajoute un e-mail à vous, pour un besoin propre à certaines activités ou à
certains sites : informations pratiques avant une sortie, message d'accueil à l'inscription, remerciement ou
questionnaire après la séance…

- **Nom** : pour le retrouver dans la liste et dans le suivi des e-mails ; les participants ne le voient pas.
- **Quand l'envoyer ?**
  - **À l'inscription** : quand la personne est inscrite (y compris en passant de la liste d'attente aux inscrits) ;
    un seul e-mail pour « Inscrire chaque semaine », avec toutes les séances de la série.
  - **Avant la séance** : de 1 à 168 heures, ou de 1 à 60 jours avant le début, aux personnes inscrites. Une personne
    inscrite après ce moment le reçoit aussitôt, tant que la séance n'a pas commencé. Si la séance change d'horaire
    ou de lieu avant le départ de l'e-mail, il est refait avec la séance à jour.
  - **Après la séance** : le même délai après la fin, au choix à **toutes les personnes inscrites**, aux **personnes
    venues** ou aux **personnes pointées absentes**. Pour les présents et les absents, l'e-mail attend le pointage
    validé, au plus 7 jours après l'heure prévue. Il ne part que pour les séances dont l'heure d'envoi vient après la
    création de l'e-mail (ou sa remise en service) : créer un e-mail ne l'envoie pas pour les séances passées.
- **Activités concernées** : toutes, celles de certains sites (y compris les activités créées plus tard sur ces
  sites) ou certaines activités.
- **Envoyer cet e-mail** : décochez pour le suspendre sans perdre le texte ; ce qui attendait encore dans la file ne
  part pas. **Copie au service** : décochée par défaut (une copie par personne).
- **Texte** : mêmes repères que les autres e-mails (`{prenom}`, `{activite}`, `{date}`, `{heure}`, `{lieu}`,
  `{seances}`, `{annulation}`…). Un repère mal écrit est signalé à l'enregistrement ; `{annulation}` n'est pas
  accepté après la séance. Une fois l'e-mail enregistré, sa page montre un **aperçu** avec une personne fictive.
- **Supprimer** (en bas de sa page) : il n'est plus envoyé ; ceux déjà partis restent dans le suivi.

Comme les autres, ces e-mails ne partent qu'aux fiches actives qui ont une adresse, jamais deux fois pour la même
personne et la même séance. Une personne sans adresse n'est pas ajoutée à « À contacter » pour eux. Création,
réglages, texte et suppression sont notés au journal (avec l'objet et le texte) ; la création et chaque changement de
texte sont aussi signalés par e-mail aux administrateurs et au délégué à la protection des données.

## Suivre les e-mails envoyés

« Je veux… » → **Suivre les e-mails envoyés** (thème « E-mails et réglages » ; accessible à qui voit les fiches) :
chaque e-mail envoyé aux participants, aux intervenants extérieurs et aux collègues, du plus récent au plus ancien,
avec son état.

| État | Ce que cela veut dire | Que faire |
|---|---|---|
| **Parti** | La messagerie de la collectivité l'a accepté. | Rien. Si la personne dit ne pas l'avoir reçu : ouvrez-le → « Elle ne l'a pas reçu » : elle passe dans « À contacter ». |
| **En attente** | Il part dans la minute ; ou un essai a raté et l'application réessaie seule (5 min, 15 min, 1 h, 3 h, 12 h). | Rien, sauf si le bandeau rouge « Des e-mails ne partent pas » reste affiché : prévenir la personne qui gère le serveur. |
| **Échec** | Non remis après 6 essais. La personne est **ajoutée d'office à « À contacter »**. L'écran dit si le problème vient de **son adresse** (erronée, n'existe plus) ou de **la messagerie**. | Adresse : la vérifier avec la personne, corriger la fiche, la prévenir par téléphone. Messagerie : une fois réparée, « Renvoyer cet e-mail » ou « Les renvoyer » (échecs des 7 derniers jours dont la séance n'a pas commencé). |
| **Plus utile** | Pas envoyé : séance commencée ou annulée, venue annulée, fiche désactivée ; pour un collègue, compte désactivé ou adresse changée entre-temps. | Rien. |

- Onglets par état, recherche par nom, objet ou adresse exacte ; bouton **E-mails envoyés** sur chaque fiche.
- L'adresse n'est montrée qu'à qui voit les coordonnées de la personne ; le lien personnel (annulation, pointage)
  n'est jamais affiché.
- Quand un e-mail finit par partir après un renvoi, la ligne « À contacter » correspondante se ferme seule.
- Les e-mails aux collègues (lien d'accès, invitation, « mot de passe oublié », avis d'une demande sur les données
  personnelles) passent par la même file : ils partent dans la minute, avec les mêmes nouvelles tentatives. Ils ne
  sont montrés qu'à qui règle les comptes (l'avis d'une demande sur les données : à qui a « Données personnelles ») ;
  le lien pour choisir un mot de passe n'est jamais gardé ni affiché. Un échec définitif est noté au journal ; ils ne
  se renvoient pas d'ici : une fois la messagerie réparée, ouvrir la fiche du collègue puis « Renvoyer le lien
  d'accès », ou la personne refait « Mot de passe oublié ».

## Fin d'année : le renouvellement

1. À partir du **15 décembre** (date réglable), « Préparer le renouvellement de fin d'année » : cochez les personnes
   qui continuent. Leur formule de l'année suivante reprend celle de l'année en cours (pour la changer : fiche →
   « Modifier le renouvellement »). La liste s'affiche par pages de 50 : **enregistrez chaque page** avant de passer
   à la suivante (l'enregistrement ne concerne que les personnes affichées). Pour trouver quelqu'un, tapez son nom
   puis Entrée.
2. Jusqu'au 31 décembre, l'Accueil et « Je veux… » affichent **« Renouvellement : N fiches à traiter avant le
   1er janvier »**, avec un lien vers cet écran, pour qui peut renouveler. Le bandeau disparaît quand tout est fait.
3. Vers le **20 décembre** (date réglable), un **e-mail de rappel** part, une seule fois par an, aux collègues qui
   peuvent préparer le renouvellement (ou à l'adresse du service : voir « Régler les paramètres »). Il donne le
   nombre de fiches restantes et le lien. S'il ne reste rien à renouveler, aucun e-mail ne part.
4. Le **1er janvier**, l'application désactive seule les fiches non renouvelées et annule leurs inscriptions à venir ;
   les places libérées vont aux listes d'attente, **sans retour possible** : une inscription annulée ne revient pas,
   même si la fiche est réactivée ensuite. Les fiches désactivées restent consultables, en lecture seule.
5. Une personne qui revient après le 1er janvier : par défaut, **créez une nouvelle fiche** (la fiche désactivée reste
   en lecture seule). Le bouton « Réactiver la fiche » n'apparaît que si « Permettre de réactiver une fiche
   désactivée » est coché dans « Régler les paramètres » ; il crée une adhésion de l'année avec la formule choisie, et
   la personne doit être réinscrite aux séances.

## Voir qui a modifié quoi

« Je veux… » → **Voir qui a modifié quoi (journal)**. Le **journal** garde toutes les actions sensibles (qui, quoi, quand), avec des filtres par dates, agent et type. Pour un texte d'e-mail ou la page « Vos données personnelles », **« Voir l'ancien et le nouveau texte »** déplie les deux versions. Le
journal ne contient jamais le nom d'un participant ni celui d'un intervenant extérieur dans son texte : la personne
est affichée à côté, tant que sa fiche existe. Un compte supprimé garde son nom dans le journal.

## Données personnelles

**Profil DPO** (délégué à la protection des données, version 1.4.2) : seulement « Données personnelles ». Ni séances,
ni fiches, ni absences, ni statistiques, ni comptes. À la connexion, il arrive directement sur l'administration, où il
trouve « Répondre à une demande sur les données personnelles », « Modifier le texte « Vos données personnelles » »,
« Régler la conservation des données », « Voir le
journal des données personnelles » (seulement cette catégorie du journal : exports, anonymisations, demandes,
conservation) et « Voir qui a consulté les fiches ». Seul l'administrateur crée un compte DPO.

**Demandes des personnes** (version 1.4.2, même principe que pour le conservatoire) : la personne ouvre le **lien
personnel** de ses e-mails (confirmation ou rappel d'une activité), puis « Demander mes données ou leur effacement ».
Elle choisit une copie de ses données, la correction d'une information (précision obligatoire), leur effacement, la
**limitation** de leur utilisation ou l'**opposition** à leur utilisation (version 1.16.0). Les comptes qui ont
« Données personnelles » (DPO, administrateur) reçoivent un e-mail **sans nom ni coordonnée** (type de demande, date,
date limite de réponse : un mois). Une même demande encore en attente n'est enregistrée qu'une fois ; cinq demandes
par heure et par personne au plus. Les demandes à traiter sont en haut de « Répondre à une demande sur les données
personnelles », avec la date limite (« En retard » une fois passée) ; sur la fiche, elles s'affichent avec les
précisions de la personne. **Avant de répondre, vérifiez que la demande vient bien de la personne** (par exemple en la
rappelant au numéro de sa fiche). Une fois la réponse donnée : **« Réponse envoyée »** sur la demande (un effacement
se traite de lui-même quand vous anonymisez la fiche). Une demande en attente (et sa fiche) n'est jamais effacée par
la durée de conservation. Les précisions sont effacées dès que la demande est traitée. La personne voit l'état de ses
demandes sur la même page de son lien.

« Je veux… » → **Répondre à une demande sur les données personnelles** : cherchez la personne (fiche active ou
désactivée). Le même écran s'ouvre depuis la fiche (bouton « Données personnelles »). Tous les boutons de cet écran
agissent seulement quand vous cliquez dessus : une adresse ouverte ou rechargée ne fait rien.

- **« Préparer la copie de ses données »** (demande d'accès) : une page en français simple, à imprimer ou à
  enregistrer en PDF (bouton « Imprimer », puis « Enregistrer au format PDF ») : fiche, adhésions, inscriptions,
  présences, e-mails reçus, demandes de contact, demandes sur ses données, historique. Le lien personnel de la
  personne n'y figure pas : la copie ne permet pas d'agir en son nom. Remettez-la à la personne elle-même, puis
  cliquez sur « Réponse envoyée ».
- **« Anonymiser la fiche »** (demande d'effacement). La case **« J'ai vérifié l'identité de la personne »** est
  obligatoire ; la vérification est notée au journal. L'écran de confirmation dit exactement ce qui sera effacé :
  nom, prénom, coordonnées, note, lien personnel d'annulation ; adhésions et inscriptions « chaque semaine » ; motifs
  de retrait, e-mails en attente ou déjà traités, personnes à contacter, demandes ; heure exacte des inscriptions et
  des pointages (seule la date reste) ; lien entre la personne et les journaux. Les inscriptions à venir sont
  retirées. Ne reste qu'une fiche « Anonyme #n », sans identité, avec ses présences et absences passées pour les
  statistiques. C'est **définitif**, même si une copie de sécurité plus ancienne est restaurée ensuite :
  l'identifiant de la fiche est gardé à part sur le serveur et l'anonymisation est refaite à la fin de la
  restauration. Si l'adresse du service est réglée, l'écran rappelle de supprimer aussi, dans cette boîte e-mail,
  les copies des e-mails envoyés à la personne : l'application ne peut pas les effacer.
- **« Limiter l'utilisation de ses données »** (demande de limitation, ou le temps de vérifier une information
  contestée) : la fiche passe en **lecture seule**, **aucun e-mail** ne lui est plus envoyé (ceux en attente ne
  partent pas ; un message d'information, comme une séance annulée, passe par « À contacter ») et elle ne peut plus
  être **inscrite** (ni depuis la liste d'attente, ni sur place). Ses inscriptions déjà faites restent. La fiche
  affiche « Utilisation limitée ». Au 1er janvier, une fiche limitée n'est pas désactivée faute de renouvellement :
  elle reste telle quelle ; après la levée, renouvelez ou corrigez son adhésion depuis la fiche. Les rappels et
  e-mails automatiques attendent la levée. **« Lever la limitation »** remet tout comme avant. Seuls le DPO et
  l'administrateur limitent et lèvent ; chaque geste est noté au journal.
- **Opposition** : selon votre décision, limitez l'utilisation, anonymisez la fiche, ou expliquez à la personne
  pourquoi ses données restent utilisées ; puis « Réponse envoyée ».
- Si le lien d'annulation d'une personne a pu être transféré à quelqu'un d'autre : **« Rendre inutilisable son lien
  d'annulation »** (un nouveau lien part avec son prochain e-mail). Corriger l'adresse e-mail d'une fiche renouvelle
  aussi le lien automatiquement. L'écran de la personne dit jusqu'à quand son lien fonctionne.

En bas de la liste des personnes, **« Lien personnel des e-mails »** : nombre de jours pendant lesquels le lien
fonctionne après la dernière séance citée dans l'e-mail (30 par défaut, de 1 à 365). Une nouvelle durée vaut aussitôt
pour les liens encore valables ; un lien déjà expiré le reste.

**Qui a consulté les fiches** (« Je veux… » → Suivi, droit « Données personnelles » : DPO et administrateur) : chaque
ouverture d'une fiche, de son formulaire de modification, de la liste des participants, des absences d'une personne,
de la préparation du renouvellement, des personnes à contacter ou des écrans « Données personnelles » (et chaque
export) ajoute une ligne : qui, quand, quel écran, quelle fiche (ou
combien de fiches pour une liste). Aucune donnée de la fiche n'y est écrite. Filtres par dates et par agent ; depuis
l'écran « Données personnelles » d'une personne, **« Voir qui a consulté cette fiche »**. Pendant un aperçu « Voir
comme », la consultation est notée à votre nom.

**Conservation des données** (« Je veux… » → **Régler la conservation des données**, droit « Données personnelles »
seulement : DPO et administrateur ; le droit « Paramètres » ne suffit pas). Toutes les durées sont fixées par le
délégué à la protection des données :

- **Données des participants** : 24 mois. Chaque nuit, une séance plus ancienne perd les noms des personnes et ne
  garde que ses nombres d'inscrits, de présents et d'absents (les statistiques restent justes) ; une fiche sans
  inscription, présence, adhésion ni modification depuis cette durée est supprimée. C'est **définitif**. En haut de
  la carte, l'application annonce ce qui sera effacé la nuit suivante.
- **Plus petite durée acceptée pour les participants** : garde-fou contre une faute de frappe ; une durée plus courte
  est refusée. Pour descendre en dessous, baissez d'abord le minimum et enregistrez, puis baissez la durée.
- **Journal des actions**, **journal des consultations**, **comptes des collègues désactivés**, **intervenants
  désactivés** (comptés à partir de la désactivation ; un intervenant qui a encore une séance à venir est gardé).
  Après la durée, les lignes, comptes ou intervenants sont supprimés la nuit ; le nom d'un compte supprimé reste
  dans le journal.

Ces durées n'ont **pas de valeur par défaut** : tant qu'une durée est vide, rien de ce qu'elle concerne n'est
supprimé, et un rappel s'affiche en haut de « Je veux… », seulement pour le DPO et l'administrateur. Si une durée
baisse (ou est renseignée pour la première fois et supprime quelque chose), rien n'est enregistré tout de suite :
l'écran affiche d'abord ce qui sera supprimé la nuit suivante (« N séance(s) perdront les noms… C'est définitif »)
et demande **« Oui, enregistrer ces durées »**. Si une durée est changée sur cet écran de confirmation, les chiffres
sont recalculés et la confirmation redemandée.

**Page « Vos données personnelles »** : le texte d'information du délégué à la protection des données. Seuls les
comptes qui ont « Données personnelles » (profil DPO, administrateur) le modifient : « Je veux… » → **Modifier le
texte « Vos données personnelles »** (une ligne qui finit par « ? » devient un titre). L'écran rappelle ce que la
page « Mes données personnelles » du lien personnel annonce à chaque personne : les deux pages doivent dire la même
chose. La page est en lien en bas de chaque e-mail aux participants et de la page d'annulation. Le lien « Voir la
page » l'ouvre : bouton **Imprimer**, pour la remettre à l'adhésion. Dans la partie « Combien de temps ? », la durée de
conservation des inscriptions écrite en chiffres (« conservées 24 mois ») suit d'elle-même la durée réglée dans
« Régler la conservation des données ».

**Adresse e-mail du délégué à la protection des données** (même écran, réglée par le DPO ou l'administrateur) : elle
reçoit, avec les administrateurs, un avis à chaque changement du texte d'un e-mail, à chaque e-mail créé et à chaque
changement de la page « Vos données personnelles ». Laissée vide, seuls les administrateurs sont prévenus. Quand elle
change, l'ancienne adresse est prévenue aussi.

**Motifs en texte libre** : le motif d'un retrait n'est montré qu'aux comptes qui voient le téléphone et l'e-mail de
la personne ; il est effacé quand la fiche est anonymisée. Le motif d'annulation d'une séance est effacé quand la
séance perd les noms des personnes. Sous chaque champ « Motif », un rappel : ne jamais noter de raison médicale.

## Liste d'attente, fiches et renouvellement

« Régler les paramètres » → **Liste d'attente, fiches et renouvellement** : place en liste d'attente prise avant le
seuil d'absences, réactivation d'une fiche désactivée, date d'ouverture du renouvellement. **Rappel du renouvellement
par e-mail** : date d'envoi (par défaut le 20 décembre, jamais avant l'ouverture du renouvellement) et destinataires
(les collègues qui peuvent préparer le renouvellement, l'adresse générique du service, les deux, ou personne). Chaque
réglage indique sa valeur par défaut.

## Écarts de pointage hors connexion

Si une tablette a pointé sans réseau une séance déjà pointée ailleurs, « Régler les écarts de pointage hors
connexion » montre les différences ; choisissez la version à garder.

Le même écran liste les **envois refusés** : pointages envoyés par une tablette mais pas enregistrés (séance pas encore
commencée, date limite du pointage sans réseau dépassée…). Ouvrez-en un pour voir les présences reçues et la raison
du refus, puis **« Appliquer au pointage »** (il devient le pointage de la séance, ou le corrige s'il en existe déjà
un ; chaque changement est noté) ou **« Laisser de côté »**. Seuls les agents qui peuvent pointer la séance voient ces
envois et peuvent les appliquer ; le pointage d'une séance annulée ne peut pas être appliqué.

Le journal (« Voir qui a modifié quoi », catégorie « Pointage ») note chaque pointage arrivé d'une tablette : adresse
IP, identifiant de la tablette, et, quand un agent a envoyé à son nom les pointages laissés par une collègue sur la
même tablette, le nom de cette collègue. Un pointage fait sur une tablette après la fin de la période sans réseau
apparaît comme « fait après la fin de la session : non enregistré ».
