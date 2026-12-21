**Projet de texte — à faire relire par le service juridique avant signature.**

# Documents juridiques d'Activités Seniors

Ces documents encadrent l'utilisation d'Activités Seniors par la collectivité. **Ce sont des projets** : ils ont été
rédigés avec l'aide d'un outil d'IA, ne constituent pas un avis juridique et doivent être relus avant toute signature.

## En bref

- Le logiciel **appartient à son auteur**. Il est issu de Rendevo, autre logiciel du même auteur. Ce
  n'est pas un logiciel libre, il n'est pas publié et il n'est pas cédé.
- La collectivité a le **droit de l'utiliser gratuitement et durablement** pour son Service Seniors, et **elle seule** :
  elle peut le faire héberger par sa DSI, et le faire modifier ou maintenir par sa DSI ou un prestataire, y compris si
  l'auteur n'est plus disponible.
- Elle reçoit le **code source à chaque version**, qui reste **confidentiel** : il ne sort pas de la collectivité et de
  ses prestataires.
- Elle ne peut **ni le revendre, ni le redistribuer** : pas de publication, pas de don ou de prêt à un autre organisme
  sans l'accord écrit de l'auteur. L'auteur, lui, reste libre de le proposer à d'autres organismes.
- La collectivité ne peut **jamais demander à l'auteur d'effacer, de rendre ou de cesser d'exploiter** le logiciel.
- Les **données** appartiennent à la collectivité, qui peut toujours les exporter (export Excel des statistiques,
  export JSON d'une fiche, sauvegarde PostgreSQL complète).
- Aucune somme n'est versée, dans un sens comme dans l'autre.
- Ces textes sont des **modèles** : chaque organisme utilisateur signe sa propre convention et reçoit sa propre licence.

## Les documents

| Document | Fichier | Rôle |
|---|---|---|
| Licence d'utilisation | [`LICENSE`](../../LICENSE) | Détail des droits : ce que la collectivité peut faire et ne pas faire, durée, responsabilité. Identifiant : `LicenseRef-ActivitesSeniors-Usage-Collectivite`. |
| Convention de mise à disposition | [`convention-mise-a-disposition.md`](convention-mise-a-disposition.md) | Cadre en 12 articles (et un article 7 bis, délai de réaction pour les failles de sécurité, à fixer par les signataires) : propriété, gratuité, hébergement, code source et versions, données, sécurité et RGPD, continuité, durée, résiliation. La licence en est l'annexe 1 ; le bordereau de remise d'une version l'annexe 2. |
| Composants tiers | [`THIRD-PARTY-NOTICES.md`](../../THIRD-PARTY-NOTICES.md) | Django et les autres bibliothèques gardent leur propre licence ; obligations à respecter lors de la livraison. |

## Qui relit quoi

| Relecteur | Points à examiner |
|---|---|
| Service juridique | Ensemble des textes ; notes en fin de licence et de convention (à retirer ensuite), en particulier : identité exacte de la collectivité (commune ou centre communal d'action sociale ?), délibération nécessaire, communication du code source au titre du code des relations entre le public et l'administration (point d'attention : note de l'article 11 de la licence), plafond de responsabilité, juridiction. |
| Délégué à la protection des données | Article 7 de la convention : données traitées, analyse d'impact (public âgé), consigne sur la note interne, durées de conservation. |
| DSI et RSSI | Articles 4, 5 et 7.4 de la convention : hébergement, exposition sur Internet pour les tablettes en 4G, homologation, dépôt de référence des versions. |
| Auteur (et, s'il le souhaite, son conseil) | Ses champs, le plafond de responsabilité. |

## Ordre des étapes et des signatures

1. **L'auteur** remplit ses champs (adresse, adresse électronique).
2. **Le service juridique** relit la licence et la convention, recueille l'avis du DPO, de la DSI et du RSSI, complète
   les champs de la collectivité et retire les notes.
3. **La collectivité** accomplit ses formalités internes : délibération ou décision autorisant la signature.
4. **L'auteur signe** la convention et la licence (annexe 1, paraphée à chaque page), puis **l'autorité habilitée de la
   collectivité signe et paraphe** les deux à son tour. La date de la dernière signature de la convention est la date
   d'entrée en vigueur (article 15.1 de la licence).
5. **Remise de la version** à la DSI, consignée par le bordereau (annexe 2), puis mise en production après
   l'homologation de sécurité. Avant la signature, la DSI peut seulement installer le logiciel **en recette, avec des
   données fictives** (article 10.2 de la convention).

## Champs à remplir

Ils sont entre crochets en majuscules, par exemple `[DÉNOMINATION EXACTE DE LA COLLECTIVITÉ]`,
`[ADRESSE DE L'AUTEUR]` ou `[PLAFOND DE RESPONSABILITÉ]`. La liste complète, avec la personne qui remplit chaque champ,
figure à l'annexe B de la licence et à la fin de la convention. Le nom de l'auteur (`[NOM DE L'AUTEUR]`) s'inscrit
à la signature.

## Après la signature

- Conserver un exemplaire original signé de la convention et de la licence avec le dossier du logiciel.
- À chaque nouvelle version : bordereau de remise, archive et empreintes déposées dans le dépôt de la collectivité,
  `THIRD-PARTY-NOTICES.md` à jour.
- Toute modification de ces textes passe par un avenant signé des deux parties.
