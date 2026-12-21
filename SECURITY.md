# Signaler une faille de sécurité

Activités Seniors est l'application du Service Seniors de la mairie. Si vous pensez y avoir trouvé une faille de
sécurité, merci de la signaler **en privé**, sans ouvrir de ticket public et sans la publier.

## À qui écrire

Au **contact de sécurité de la mairie** (le RSSI de la collectivité). Son adresse est publiée sur le site lui-même,
au format de la norme RFC 9116 :

    https://<adresse du site>/.well-known/security.txt

Ce fichier donne aussi, quand ils sont fixés, le délai de première réponse et la date jusqu'à laquelle ces
informations sont valables.

Le contact, le délai et la date sont renseignés par le Service Seniors dans l'application : Administration →
« Régler les paramètres » → « Signalement des failles de sécurité ». Tant que le contact n'y est pas renseigné, cette
adresse répond « page introuvable » : écrivez alors à la direction des systèmes d'information (DSI) de la
collectivité, par l'accueil de la mairie.

## Que joindre

- ce que la faille permet de faire, et les étapes pour la reproduire ;
- la version de l'application (affichée en bas de chaque page) ;
- **aucune donnée personnelle réelle** : décrivez ce que vous avez vu sans le recopier.

## Essais

Ne faites jamais d'essai sur le site en service : il contient des données personnelles. Les essais se font sur une
copie installée sur votre propre poste, avec les données fictives de démonstration (`seed_demo`, voir
`docs/developpement.md`).

## Versions corrigées

Seule la dernière version livrée reçoit les corrections. Chaque correction de sécurité figure dans `CHANGELOG.md`.
