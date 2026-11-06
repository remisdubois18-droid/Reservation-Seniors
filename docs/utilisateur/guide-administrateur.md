# Guide de l'administrateur

Menu **Administration** : la page **« Je veux… »** liste ce que vous pouvez faire, en langage courant. Vous ne voyez
que les tâches permises par vos droits.

## Ajouter un collègue

1. « Ajouter un collègue » : prénom et nom, adresse e-mail, mode de connexion (mot de passe de l'application ; ou
   annuaire de la collectivité, ou compte Microsoft, si la DSI les a activés), puis **son rôle**.
2. Vérifiez le récapitulatif, touchez « Oui, créer le compte ».
3. La personne reçoit un e-mail pour choisir son mot de passe. À sa première connexion, elle active la double
   authentification.

Rôles proposés (profils préréglés), chacun décrit à l'écran : **Administrateur** ; **Agent** (réglage de départ de
tout le service : tout comme l'administrateur) ; **Gestionnaire** (organise les activités au quotidien) ;
**Animateur** (pointage et lecture des inscrits, sans coordonnées ni statistiques). Le récapitulatif montre ce que le
rôle choisi permet.

## Voir qui peut faire quoi

« Je veux… » → **Voir qui peut faire quoi selon le profil** (ou le bouton « Qui peut faire quoi ? » de « Collègues et
droits ») : un tableau, une ligne par droit, une colonne par profil. On y règle aussi chaque profil (« Régler un profil
préréglé ») ; cela ne change pas les comptes existants. Réglage de départ :

| Ce que la personne peut faire | Administrateur | Agent | Gestionnaire | Animateur | Intervenant extérieur |
|---|---|---|---|---|---|
| Séances et inscrits (inscrire, créer, modifier, annuler) | Voir et modifier | Voir et modifier | Voir et modifier | Voir seulement | Seulement celles qu’il anime |
| Faire le pointage | Oui | Oui | Oui | Oui | Sur ses séances |
| Ajouter une personne au pointage | Oui | Oui | Oui | Non | Non |
| Confirmer ou non les inscriptions « à confirmer » | Oui | Oui | Oui | Non | Non |
| Fiches des participants | Voir et modifier | Voir et modifier | Voir et modifier | Non | Non |
| Téléphone et e-mail des participants | Toutes | Toutes | Toutes | Non | Non |
| Personnes à contacter (sans e-mail) | Voir et noter « prévenu(e) » | Voir et noter « prévenu(e) » | Voir et noter « prévenu(e) » | Non | Non |
| Préparer le renouvellement de fin d’année | Oui | Oui | Oui | Non | Non |
| Absences répétées | Oui | Oui | Oui | Oui | Non |
| Statistiques et export Excel | Oui | Oui | Oui | Non | Non |
| Activités, formules, lieux et ensembles | Oui | Oui | Oui | Non | Non |
| Paramètres et e-mails aux participants | Oui | Oui | Non | Non | Non |
| Journal : qui a modifié quoi | Oui | Oui | Non | Non | Non |
| Comptes et droits des collègues | Oui | Oui | Non | Non | Non |
| Données personnelles : export et anonymisation d’une fiche | Oui | Oui | Non | Non | Non |

Dans « Collègues et droits », chaque personne a le résumé de ses droits réels ; « (ajusté) » signale des droits qui ne
sont plus exactement ceux de son profil. La fiche d'un collègue détaille chaque droit.

## Changer les droits d'une personne

Touchez la personne, puis « Changer les droits » :

- **Partir d'un profil préréglé** (bouton) puis ajuster.
- **Sur toutes les activités** : aucun accès, lecture (voir les séances et les inscrits) ou modification (inscrire,
  retirer, créer et modifier les séances).
- **Exceptions par secteur** : un autre niveau pour un ensemble entier (Maison des Aînés…) ou pour une seule activité.
  L'activité l'emporte sur l'ensemble.
- **Participants** : fiches (aucun accès, lecture, modification) et **coordonnées** (aucune, celles de ses secteurs,
  toutes).
- **Autres fonctions** : pointage, statistiques, activités et listes, paramètres, journal, comptes et droits, données
  personnelles.

Depuis la fiche du compte : renvoyer l'e-mail d'accès, **réinitialiser la double authentification** (téléphone perdu),
**désactiver** le compte (départ). Il reste toujours au moins une personne qui peut gérer les comptes.

## Donner un accès « pointage seul » à un intervenant

« Donner un accès « pointage seul » à un intervenant » : choisissez l'intervenant, tapez son e-mail. Il ne verra que
les séances qu'il anime, et pourra seulement pointer. L'intervenant doit d'abord exister (« Gérer les lieux et les
ensembles » → Intervenants).

## Activités, formules, lieux, ensembles

- **Créer ou modifier une activité** : nom, ensemble, description, lieu et intervenant par défaut, nombre de places,
  pictogramme, couleur, **formules autorisées**. Une activité qui ne sert plus se désactive (rien ne s'efface).
- **Gérer les formules** : ajouter, renommer, désactiver (« Formule 1 », « Formule 2 », « UTV » au départ).
- **Lieux, ensembles, intervenants** : même principe.

Les séances se créent dans le menu Activités : « Créer une séance » ou « Créer des séances répétées » (même jour et
même heure chaque semaine, jours fériés sautés si vous le souhaitez).

## Régler les paramètres

Délai de retrait justifié (24 h), seuil d'absences répétées (3), période de calcul (année civile), adresse générique
du service (copie des e-mails), création rapide de fiche au pointage, réservation de place par une inscription « à
confirmer », déconnexion après inactivité, **durées de conservation** (à fixer avec le délégué à la protection des
données).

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

## Fin d'année : le renouvellement

1. À partir du **15 décembre**, « Préparer le renouvellement de fin d'année » : cochez les personnes qui continuent.
   Leur formule de l'année suivante reprend celle de l'année en cours (pour la changer : fiche → « Modifier le
   renouvellement »).
2. Le **1er janvier**, l'application désactive seule les fiches non renouvelées et annule leurs inscriptions futures.
   Les fiches désactivées restent consultables. Une personne qui revient : fiche → « Réactiver la fiche ».

## Voir qui a modifié quoi

Le **journal** garde toutes les actions sensibles (qui, quoi, quand), avec des filtres par dates, agent et type.

## Données personnelles

« Je veux… » → **Répondre à une demande sur les données personnelles** : cherchez la personne (fiche active ou
désactivée), puis **exportez ses données** (demande d'accès : fiche, adhésions, inscriptions, présences, e-mails reçus,
demandes de contact, historique) ou **anonymisez la fiche** (demande d'effacement, définitif : nom, coordonnées, note
et motifs de retrait, lien personnel d'annulation). Le même écran s'ouvre depuis la fiche (bouton « Données
personnelles »). Si le lien d'annulation d'une personne a pu être transféré à quelqu'un d'autre : **« Rendre
inutilisable son lien d'annulation »** (un nouveau lien part avec son prochain e-mail). Corriger l'adresse e-mail
d'une fiche renouvelle aussi le lien automatiquement.

## Règles encore à trancher

« Régler les paramètres » → **Règles encore à trancher avec le métier** : contrôle de l'adhésion à l'ajout sur place,
place en liste d'attente prise avant le seuil d'absences, réactivation d'une fiche désactivée, date d'ouverture du
renouvellement. Les valeurs par défaut sont celles décrites dans `docs/points-ouverts.md` : ne les changer qu'après
décision.

## Écarts de pointage hors connexion

Si une tablette a pointé sans réseau une séance déjà pointée ailleurs, « Régler les écarts de pointage hors
connexion » montre les différences ; choisissez la version à garder.
