# Guide de l'administrateur

Menu **Administration** : la page **« Je veux… »** liste ce que vous pouvez faire, en langage courant. Vous ne voyez
que les tâches permises par vos droits.

## Ajouter un collègue

1. « Ajouter un collègue » : prénom et nom, adresse e-mail, mode de connexion (mot de passe de l'application ; ou
   annuaire de la collectivité, ou compte Microsoft, si la DSI les a activés), puis **son rôle**.
2. Vérifiez le récapitulatif, touchez « Oui, créer le compte ».
3. La personne reçoit un e-mail pour choisir son mot de passe. À sa première connexion, elle active la double
   authentification.

Rôles proposés (profils préréglés), chacun décrit à l'écran : **Administrateur** ; **Agent** (tout, sauf les données
personnelles : il gère les comptes de ses collègues, sauf les comptes administrateurs et DPO) ; **Gestionnaire** (organise les activités au quotidien) ;
**Animateur** (pointage et lecture des inscrits, sans coordonnées ni statistiques) ; **DPO** (délégué à la protection
des données : seulement les données personnelles, voir plus bas). Le récapitulatif montre ce que le rôle choisi
permet.

## Voir qui peut faire quoi, créer ou supprimer un profil

« Je veux… » → **Créer, modifier ou supprimer un profil (rôle)** (ou le bouton « Qui peut faire quoi ? » de « Collègues
et droits ») : un tableau, une ligne par droit, une colonne par profil.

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
  ou une activité), la personne est déconnectée et le code lui est demandé à la connexion suivante.

Réglage de départ (un intervenant extérieur n'a pas de compte :
voir « Intervenants extérieurs : le lien de pointage ») :

| Ce que la personne peut faire | Administrateur | Agent | Gestionnaire | Animateur |
|---|---|---|---|---|
| Séances et inscrits (inscrire, créer, modifier, annuler) | Voir et modifier | Voir et modifier | Voir et modifier | Voir seulement |
| Faire le pointage | Oui | Oui | Oui | Oui |
| Ajouter une personne au pointage | Oui | Oui | Oui | Sur les activités où il est animateur |
| Confirmer ou non les inscriptions « à confirmer » | Oui | Oui | Oui | Non |
| Fiches des participants | Voir et modifier | Voir et modifier | Voir et modifier | Celles de ses inscrits, en lecture |
| Téléphone et e-mail des participants | Toutes | Toutes | Toutes | Non |
| Personnes à contacter (sans e-mail) | Voir et noter « prévenu(e) » | Voir et noter « prévenu(e) » | Voir et noter « prévenu(e) » | Non |
| Préparer le renouvellement de fin d’année | Oui | Oui | Oui | Non |
| Absences répétées | Oui | Oui | Oui | Oui |
| Statistiques et export Excel | Oui | Oui | Oui | Non |
| Activités, formules, sites, lieux et intervenants | Oui | Oui | Oui | Non |
| Paramètres et e-mails aux participants | Oui | Oui | Non | Non |
| Journal : qui a modifié quoi | Oui | Oui | Non | Non |
| Comptes et droits des collègues | Oui | Oui | Non | Non |
| Données personnelles : export, anonymisation, conservation et consultations des fiches | Oui | Oui | Non | Non |
| Double authentification à la connexion | Obligatoire | Obligatoire | Obligatoire | Obligatoire (peut être rendue facultative) |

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

**Qui règle qui** (versions 1.4.2 et 1.4.3, comme pour le conservatoire). L'**administrateur** (tous les droits :
profil « Administrateur ») règle tous les comptes et tous les profils. Une personne qui gère les comptes sans être
administrateur (par exemple un **Agent**, qui a tout sauf « Données personnelles ») est autonome pour les comptes de
ses collègues : elle voit tous les comptes, mais ne règle que ceux qui n'ont aucun droit de plus que les siens :
jamais son propre compte, ni un compte administrateur, ni un compte DPO (qui a « Données personnelles »). Elle ne
donne jamais un droit qu'elle n'a pas, ni « Données personnelles » : **seul l'administrateur crée les comptes DPO**.
Les profils « Administrateur » et « DPO » ne se modifient que par l'administrateur. Un compte réservé à
l'administrateur porte la mention « Administrateur seulement » dans la liste des collègues. Il reste toujours au
moins un administrateur actif. Un compte DPO n'est jamais proposé comme animateur d'une activité.

## Voir comme un collègue ou un profil

Pour vérifier qu'un collègue voit bien ce qu'il lui faut (ni plus, ni moins), vous pouvez regarder l'application
**avec ses yeux**. Réservé aux personnes qui gèrent les comptes et les droits.

1. **Un collègue** : « Collègues et droits », touchez la personne, puis **« Voir comme »**.
   **Un profil** : « Qui peut faire quoi ? », en bas de la page, **« Voir comme »** à côté du profil. Vous voyez
   alors ce que verrait un nouveau compte qui reçoit ce profil (sans réglage par site, sans activité animée).
2. L'application s'affiche comme pour cette personne : même menu, mêmes écrans, mêmes refus. Un bandeau foncé, en haut
   de chaque page, le rappelle : « Aperçu : vous voyez l'outil comme … ».
3. Pour finir : bouton **« Revenir à mon compte »** dans le bandeau. L'aperçu s'arrête aussi tout seul au bout de
   **30 minutes**, quand vous vous déconnectez, si le compte est désactivé ou reçoit le droit de gérer les comptes, ou
   si le profil est supprimé. Si vous changez les droits de la personne entre-temps, l'aperçu suit ses nouveaux droits.

Bon à savoir :

- **Lecture seule** : pendant l'aperçu, rien ne peut être modifié (inscrire, pointer, enregistrer… sont refusés avec
  le message « Aperçu en lecture seule »). Les téléchargements et exports (statistiques Excel, export d'une fiche),
  le pointage hors connexion et « Mon compte » ne sont pas disponibles.
- **Téléphone et e-mail des participants** : affichés seulement si la personne regardée **et vous** avez le droit de
  les voir. L'aperçu ne vous montre jamais plus que ce que vous voyez déjà.
- **Pas pour les administrateurs** : un compte ou un profil qui gère lui-même les comptes voit déjà toute
  l'administration ; « Voir comme » ne lui est pas proposé. Pas non plus pour vous-même.
- **Pas plus de droits que vous** : si la personne ou le profil a un droit que vous n'avez pas (par exemple les
  statistiques ou le journal), « Voir comme » est refusé et le message dit lequel.
- **Journal** : le début et la fin de chaque aperçu sont notés à votre nom (« Voir qui a modifié quoi », catégorie
  « Comptes et droits »).

## Intervenants extérieurs : le lien de pointage

Un intervenant extérieur (professeur de yoga…) **n'a pas de compte**. « Je veux… » → **Envoyer un lien de pointage à
un intervenant extérieur** (ou « Gérer les intervenants ») → l'intervenant (ou « Ajouter un intervenant ») :

1. Cochez **« Intervenant extérieur »**, puis indiquez **son adresse e-mail**, **les activités qu'il pointe** et la
   **date de fin** du lien (31 décembre proposé). Enregistrez.
2. Touchez **« Envoyer le lien de pointage »** : il reçoit un e-mail avec son lien personnel.
3. Le jour de la séance, le lien lui montre ses séances du jour ; dès l'heure de début, la liste des inscrits
   (prénoms et noms seulement) avec « Présent / Absent », puis « Valider ». Il ne voit ni fiches, ni coordonnées, ni
   autres jours, et ne peut pas corriger un pointage validé : les agents le corrigent si besoin. Le pointage indique
   « validé par … (intervenant extérieur, lien de pointage) ».

**« Rendre le lien inutilisable »** si le lien a pu être transféré ; le lien cesse aussi de fonctionner après sa date
de fin, si son adresse e-mail change, s'il est désactivé ou si « Intervenant extérieur » est décoché. Le lien se gère
avec le droit « Comptes et droits des collègues » (il donne accès aux noms des inscrits) ; le nom et le statut de
l'intervenant, avec le droit « Activités, formules, sites, lieux et intervenants ».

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
- **Animateurs de l'activité** (dans la fiche de l'activité) : les collègues cochés peuvent ajouter une personne au
  pointage des séances de cette activité, même sans accès aux fiches ; sur les autres activités, non.
- **Gérer les formules** : ajouter, renommer, désactiver (« Formule 1 », « Formule 2 », « UTV » au départ).

Les séances se créent dans le menu Activités : « Créer une séance » ou « Créer des séances répétées » (même jour et
même heure chaque semaine, jours fériés sautés si vous le souhaitez).

## Régler les paramètres

Délai de retrait justifié (24 h), seuil d'absences répétées (3), période de calcul (année civile), adresse générique
du service (copie des e-mails), création rapide de fiche au pointage, réservation de place par une inscription « à
confirmer », déconnexion après inactivité. La carte **Données personnelles (RGPD)** est décrite plus bas.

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
- **Texte** : les repères entre accolades (`{prenom}`, `{activite}`, `{date}`, `{seances}`…) sont remplacés
  automatiquement ; `{annulation}` ajoute la phrase avec le lien personnel d'annulation.
- **Régler le lien d'annulation** : chaque personne a un lien personnel (dans la confirmation et le rappel) pour voir
  ses prochaines activités et annuler sa venue, sans compte. Vous pouvez le désactiver pour tous, et choisir ce que
  devient une annulation faite après le délai de retrait : **à qualifier par un agent** (par défaut), justifiée ou non
  justifiée d'office.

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
réglages, texte et suppression sont notés au journal.

## Suivre les e-mails envoyés

« Je veux… » → **Suivre les e-mails envoyés** (thème « E-mails et réglages » ; accessible à qui voit les fiches) :
chaque e-mail envoyé aux participants et aux intervenants extérieurs, du plus récent au plus ancien, avec son état.

| État | Ce que cela veut dire | Que faire |
|---|---|---|
| **Parti** | La messagerie de la collectivité l'a accepté. | Rien. Si la personne dit ne pas l'avoir reçu : ouvrez-le → « Elle ne l'a pas reçu » : elle passe dans « À contacter ». |
| **En attente** | Il part dans la minute ; ou un essai a raté et l'application réessaie seule (5 min, 15 min, 1 h, 3 h, 12 h). | Rien, sauf si le bandeau rouge « Des e-mails ne partent pas » reste affiché : prévenir la personne qui gère le serveur. |
| **Échec** | Non remis après 6 essais. La personne est **ajoutée d'office à « À contacter »**. L'écran dit si le problème vient de **son adresse** (erronée, n'existe plus) ou de **la messagerie**. | Adresse : la vérifier avec la personne, corriger la fiche, la prévenir par téléphone. Messagerie : une fois réparée, « Renvoyer cet e-mail » ou « Les renvoyer » (échecs des 7 derniers jours dont la séance n'a pas commencé). |
| **Plus utile** | Pas envoyé : séance commencée ou annulée, venue annulée, fiche désactivée. | Rien. |

- Onglets par état, recherche par nom, objet ou adresse exacte ; bouton **E-mails envoyés** sur chaque fiche.
- L'adresse n'est montrée qu'à qui voit les coordonnées de la personne ; le lien personnel (annulation, pointage)
  n'est jamais affiché.
- Quand un e-mail finit par partir après un renvoi, la ligne « À contacter » correspondante se ferme seule.
- Les e-mails aux collègues (accès, mot de passe) partent tout de suite et n'apparaissent pas ici : un échec est
  affiché à l'écran (« L'e-mail d'accès n'a pas pu partir ») et noté au journal.

## Fin d'année : le renouvellement

1. À partir du **15 décembre** (date réglable), « Préparer le renouvellement de fin d'année » : cochez les personnes
   qui continuent. Leur formule de l'année suivante reprend celle de l'année en cours (pour la changer : fiche →
   « Modifier le renouvellement »).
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

Le **journal** garde toutes les actions sensibles (qui, quoi, quand), avec des filtres par dates, agent et type. Il
ne contient jamais le nom d'un participant ni celui d'un intervenant extérieur dans son texte : la personne est
affichée à côté, tant que sa fiche existe. Un compte supprimé garde son nom dans le journal.

**Qui a consulté les fiches** (« Je veux… » → Suivi, droit « Données personnelles » : DPO et administrateur) : chaque
ouverture d'une fiche, de son formulaire de modification, de la liste des participants, des absences d'une personne,
de la préparation du renouvellement, des personnes à contacter ou des écrans « Données personnelles » (et chaque
export) ajoute une ligne : qui, quand, quel écran, quelle fiche (ou
combien de fiches pour une liste). Aucune donnée de la fiche n'y est écrite. Filtres par dates et par agent ; depuis
l'écran « Données personnelles » d'une personne, **« Voir qui a consulté cette fiche »**. Pendant un aperçu « Voir
comme », la consultation est notée à votre nom.

## Données personnelles

**Profil DPO** (délégué à la protection des données, version 1.4.2) : seulement « Données personnelles ». Ni séances,
ni fiches, ni absences, ni statistiques, ni comptes. À la connexion, il arrive directement sur l'administration, où il
trouve « Répondre à une demande sur les données personnelles », « Régler la conservation des données », « Voir le
journal des données personnelles » (seulement cette catégorie du journal : exports, anonymisations, demandes,
conservation) et « Voir qui a consulté les fiches ». Seul l'administrateur crée un compte DPO.

**Demandes des personnes** (version 1.4.2, même principe que pour le conservatoire) : la personne ouvre le **lien
personnel** de ses e-mails (confirmation ou rappel d'une activité), puis « Demander mes données ou leur effacement ».
Elle choisit une copie de ses données, la correction d'une information (précision obligatoire) ou leur effacement. Les
comptes qui ont « Données personnelles » (DPO, administrateur) reçoivent un e-mail **sans nom ni coordonnée** (type de
demande, date, date limite de réponse : un mois). Une même demande encore en attente n'est enregistrée qu'une fois ;
cinq demandes par heure et par personne au plus. Les demandes à traiter sont en haut de « Répondre à une demande sur
les données personnelles », avec la date limite (« En retard » une fois passée) ; sur la fiche, elles s'affichent avec
les précisions de la personne. Une copie est traitée d'elle-même quand vous exportez les données, un effacement quand
vous anonymisez la fiche ; sinon (correction faite par le service, réponse donnée) : **« Marquer comme traitée »**
sur la demande. Une demande en attente (et sa fiche) n'est jamais effacée par la durée de conservation. Les précisions
sont effacées dès que la demande est traitée. La personne voit l'état de ses demandes sur la même page de son lien.

« Je veux… » → **Répondre à une demande sur les données personnelles** : cherchez la personne (fiche active ou
désactivée), puis **exportez ses données** (demande d'accès : fiche, adhésions, inscriptions, présences, e-mails reçus,
demandes de contact, historique) ou **anonymisez la fiche** (demande d'effacement). L'écran de confirmation dit
exactement ce qui sera effacé : nom, prénom, coordonnées, note, lien personnel d'annulation ; adhésions et
inscriptions « chaque semaine » ; inscriptions à venir ; motifs de retrait, e-mails en attente, personnes à
contacter, demandes ; heure exacte des inscriptions et des pointages (seule la date reste) ; lien entre la personne et
les journaux. Ne reste qu'une fiche « Anonyme #n », sans identité, avec ses présences et absences passées pour les
statistiques. C'est **définitif**, même si une copie de sécurité plus ancienne est restaurée ensuite : l'identifiant
de la fiche est gardé à part sur le serveur et l'anonymisation est refaite à la fin de la restauration. Si l'adresse
du service est réglée, l'écran rappelle de supprimer aussi, dans cette boîte e-mail, les copies des e-mails envoyés à
la personne : l'application ne peut pas les effacer. Le même écran s'ouvre depuis la fiche (bouton « Données
personnelles »). Si le lien d'annulation d'une personne a pu être transféré à quelqu'un d'autre : **« Rendre
inutilisable son lien d'annulation »** (un nouveau lien part avec son prochain e-mail). Corriger l'adresse e-mail
d'une fiche renouvelle aussi le lien automatiquement.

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

**Page « Vos données personnelles »** : le texte d'information du délégué à la protection des données, modifiable
sur le même écran (une ligne qui finit par « ? » devient un titre). Elle est en lien en bas de chaque e-mail aux
participants et de la page d'annulation. Le lien « Voir la page » l'ouvre : bouton **Imprimer**, pour la remettre à
l'adhésion. La durée de conservation des participants écrite dans le texte (« conservées 24 mois ») suit d'elle-même
la durée réglée.

## Liste d'attente, fiches et renouvellement

« Régler les paramètres » → **Liste d'attente, fiches et renouvellement** : place en liste d'attente prise avant le
seuil d'absences, réactivation d'une fiche désactivée, date d'ouverture du renouvellement. **Rappel du renouvellement
par e-mail** : date d'envoi (par défaut le 20 décembre, jamais avant l'ouverture du renouvellement) et destinataires
(les collègues qui peuvent préparer le renouvellement, l'adresse générique du service, les deux, ou personne). Chaque
réglage indique sa valeur par défaut.

## Écarts de pointage hors connexion

Si une tablette a pointé sans réseau une séance déjà pointée ailleurs, « Régler les écarts de pointage hors
connexion » montre les différences ; choisissez la version à garder.
