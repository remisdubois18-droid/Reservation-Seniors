**Projet de texte — à faire relire par le service juridique avant signature.**

# Convention de mise à disposition du logiciel Activités Seniors

> Texte rédigé avec l'aide d'un outil d'IA ; ce n'est pas un avis juridique. Les éléments entre crochets en majuscules
> sont à remplir (liste en fin de document). Les « Notes à l'attention du service juridique » sont à retirer du texte
> signé. Guide : [`README.md`](README.md).

## Entre les soussignés

**[NOM DE L'AUTEUR]**, demeurant [ADRESSE DE L'AUTEUR], agissant à titre personnel, ci-après « l'Auteur » ;

et

**[DÉNOMINATION EXACTE DE LA COLLECTIVITÉ]**, [ADRESSE DE LA COLLECTIVITÉ], représentée par
[NOM ET FONCTION DE L'AUTORITÉ SIGNATAIRE DE LA COLLECTIVITÉ], habilité(e) par
[IDENTIFIANT DE LA DÉLIBÉRATION OU DE LA DÉCISION AUTORISANT LA SIGNATURE], ci-après « la Collectivité ».[^1]

## Préambule

L'Auteur est l'auteur de Rendevo, application web de réservation qu'il a développée à titre personnel. Le logiciel
Activités Seniors en est une adaptation, réalisée avec l'aide d'outils d'intelligence artificielle : il en reprend
l'architecture, le modèle de sécurité et les modules de connexion et d'exploitation, et les applique à la gestion des
activités d'un service destiné aux personnes âgées (activités, séances, inscriptions, listes d'attente, pointage des
présences sur tablette, statistiques). L'Auteur l'a personnalisé pour répondre aux besoins du Service Seniors de la
Collectivité ([STRUCTURES DU SERVICE SENIORS]) et le destine aussi à d'autres organismes. Il accepte que la
Collectivité l'utilise **gratuitement et durablement**, sans lui en transférer la propriété.

La présente convention fixe ce cadre : propriété, gratuité, hébergement, code source, données, sécurité, continuité et
fin. La licence d'utilisation (fichier `LICENSE`, annexe 1) fixe le détail des droits d'utilisation.

## Article 1 - Objet et documents contractuels

1.1. La convention organise la mise à disposition gratuite du logiciel Activités Seniors à la Collectivité.

1.2. Elle comprend : la présente convention ; l'annexe 1, licence d'utilisation ; l'annexe 2, modèle de bordereau de
remise d'une version. Les mots définis dans la licence (Logiciel, Version, Données, Bénéficiaires, Utilisateurs, Modification…) ont le même sens ici.

1.3. Pour l'étendue des droits d'utilisation, la licence prévaut ; pour l'hébergement, les données et la sécurité, la
convention prévaut (article 16 de la licence).

## Article 2 - Propriété du Logiciel

2.1. Le Logiciel est une création de l'Auteur, issue de Rendevo. La Collectivité ne l'a ni commandé ni financé.

2.2. La Collectivité **reconnaît que l'Auteur est et reste seul titulaire de tous les droits** de propriété
intellectuelle sur le Logiciel et sa Documentation. Elle ne revendique et ne revendiquera aucun droit sur le Logiciel,
à quelque titre et sur quelque fondement que ce soit, légal, réglementaire ou contractuel ; pour autant que de besoin,
le présent article vaut stipulation contraire à toute disposition qui lui attribuerait de tels droits.[^2] Aucun
échange entre les parties, quels qu'en soient l'objet et la date, ne lui donne de droit sur le Logiciel.

2.3. **Aucune demande d'effacement.** La Collectivité ne peut exiger de l'Auteur, à aucun moment ni pour aucune cause,
y compris après la fin de la convention ou de la licence, qu'il détruise, efface, rende, retire ou cesse d'exploiter le
Logiciel, son code source, ses Versions ou leurs copies, ni qu'il cesse de le faire évoluer ou de le mettre à la
disposition d'autres organismes (article 2.3 de la licence).

2.4. **Aucun droit n'est cédé.** La Collectivité ne reçoit que les droits d'utilisation prévus par la licence. Les
documents qu'elle établit elle-même (registre des traitements, analyse d'impact, homologation, procédures, supports de
formation) lui appartiennent.

2.5. Les Données ne font pas partie du Logiciel : elles appartiennent à la Collectivité (article 6).

## Article 3 - Licence et gratuité

3.1. L'Auteur concède à la Collectivité la licence jointe en annexe 1 : droit d'utilisation **gratuit, durable, non
exclusif et réservé à la Collectivité** pour les besoins du Service Seniors, avec le droit de faire héberger le Logiciel par la DSI et de le faire
modifier et maintenir par la DSI ou par un prestataire.

3.2. La convention et la licence sont conclues **sans aucune contrepartie financière**, dans un sens comme dans
l'autre. L'Auteur ne reçoit ni rémunération, ni indemnité, ni remboursement de frais au titre du Logiciel. La
Collectivité n'est tenue à aucun retour de ses Modifications et reste libre, à tout moment, de choisir un autre outil.[^3]

3.3. **Usage réservé à la Collectivité.** La Collectivité ne vend, ne donne, ne prête ni ne publie le Logiciel, n'en
communique pas le code source hors des cas prévus par la licence et ne le met pas à la disposition d'un autre organisme
sans l'accord écrit de l'Auteur (articles 5.3, 7 et 8 de la licence). L'Auteur reste libre de le proposer à d'autres
organismes (article 9 de la licence).

## Article 4 - Hébergement et exploitation

4.1. Le Logiciel est hébergé sur les serveurs de la direction des systèmes d'information de la Collectivité (DSI),
[LIEU D'HÉBERGEMENT], ou d'un hébergeur agissant pour son compte et lié par le contrat écrit prévu à l'article 4.2 de
la licence. La DSI en assure l'installation, les mises à jour du
système et des Versions, les certificats, les sauvegardes quotidiennes de la base et de la configuration, et la
supervision, à l'aide des guides fournis (`docs/exploitation/`).

4.2. Le Logiciel est conçu pour être joint par Internet depuis les tablettes du service, connectées en 4G. Cette
exposition est décidée par la Collectivité après l'avis de la DSI et du RSSI (article 7.4).

4.3. L'Auteur n'a **aucun accès** aux serveurs ni aux Données de production. S'il doit intervenir, il le fait sous le
contrôle de la DSI, sur un environnement de recette alimenté de données fictives, ou dans le cadre d'un avenant
(article 6.3).

4.4. L'Auteur peut proposer de nouvelles Versions et des corrections, **au mieux de ses disponibilités, sans engagement
de délai ni de service** (article 13 de la licence). La Collectivité décide seule de les installer, après recette.

## Article 5 - Code source et versions

5.1. À chaque Version, l'Auteur remet à la DSI : l'archive de livraison `seniors-<version>.tar.gz`, qui contient le
**code source complet** et les bibliothèques Python nécessaires, vérifiées par leurs empreintes (les paquets du
système, dont la bibliothèque PostgreSQL `libpq5`, viennent de Debian) ; le fichier `SHA256SUMS`,
transmis aussi par un second canal (courriel distinct, par exemple) ; la Documentation à jour ; le journal des
versions (`CHANGELOG.md`) ; les fichiers `LICENSE` et `THIRD-PARTY-NOTICES.md`. Le dépôt de code de l'Auteur et son historique ne
sont pas remis.

5.2. La Collectivité conserve une copie de référence de chaque Version dans un espace à accès restreint qu'elle
contrôle, jamais public ([DÉPÔT DE LA COLLECTIVITÉ]). Chaque remise est consignée par un bordereau (modèle en
annexe 2), signé à réception par la DSI.

5.3. Avant chaque remise, l'Auteur fait passer, au mieux, les tests automatisés et le contrôle des failles connues des
dépendances (`pip-audit`), et en reporte le résultat sur le bordereau.

5.4. Une Version modifiée par la Collectivité ou son prestataire est identifiée comme telle (article 6.3 de la
licence).

## Article 6 - Données

6.1. Les Données appartiennent à la Collectivité, **responsable de traitement** au sens du règlement général sur la
protection des données (RGPD).

6.2. La Collectivité peut les exporter à tout moment, sans l'Auteur : **export Excel** des statistiques, **export
JSON** de la fiche d'une personne (droit d'accès), **sauvegarde PostgreSQL complète** (`pg_dump`), relisible avec les
outils libres de PostgreSQL et convertible dans d'autres formats.

6.3. Par défaut, l'Auteur **n'a accès à aucune Donnée de production** et n'en reçoit aucune, même pour un
diagnostic : les essais se font avec les données fictives fournies (`seed_demo`). Si un accès devenait nécessaire, il
ferait l'objet d'un avenant conforme à l'article 28 du RGPD, après avis du délégué à la protection des données (DPO)
et du RSSI.

6.4. À la fin de la convention, les Données restent à la Collectivité ; l'Auteur restitue ou détruit les Données qu'il
aurait pu recevoir. Cette obligation ne porte jamais sur le Logiciel (article 2.3).

## Article 7 - Sécurité et protection des données personnelles

7.1. **Rôles.** La Collectivité, responsable de traitement, tient le registre des traitements, informe les personnes
concernées (participants et agents), fixe les durées de conservation avec son DPO, traite les demandes d'exercice des
droits et notifie les violations de données (articles 33 et 34 du RGPD). Faute d'accès aux Données, l'Auteur n'est pas
sous-traitant.

7.2. **Données traitées.**

| Personnes | Données | Remarques |
|---|---|---|
| Agents et intervenants (comptes) | Nom, e-mail, mot de passe haché, secret de double authentification chiffré, codes de secours, droits, mode de connexion (local, annuaire, compte Microsoft) | Double authentification obligatoire. |
| Participants seniors | Nom, prénom, e-mail et téléphone **facultatifs**, note interne, adhésions, inscriptions, listes d'attente, présences et absences | Coordonnées visibles selon les droits de l'agent. |
| Tous | Journal des actions sensibles (auteur, date, adresse IP, objet) | Durée de conservation à fixer. |
| Tablettes de pointage | Séances du jour, prénoms et noms des inscrits (jamais les coordonnées), pointages en attente d'envoi | Effacés après envoi et à la déconnexion. |

7.3. **Points d'attention.**[^4] Les participants sont des personnes âgées : le DPO apprécie la nécessité d'une
analyse d'impact. La **note interne** est un texte libre : la Collectivité donne consigne aux agents de n'y inscrire
aucune donnée de santé ni autre donnée sensible. Tout champ supplémentaire de la fiche est validé avec le DPO. Les
données d'inscription aux activités sont conservées 24 mois après la date de la séance (durée fixée par le DPO) :
au-delà, l'application les supprime ou les rend anonymes chaque nuit.

7.4. **Hébergement et exposition sur Internet.** L'hébergement par la DSI et l'accès depuis Internet (tablettes en 4G)
sont **à valider avec la DSI et le RSSI avant la mise en production** : homologation de sécurité, HTTPS, double
authentification, limitation des essais de connexion, mises à jour régulières. La DSI peut réduire l'exposition
(réseau privé de l'opérateur mobile, filtrage, passerelle d'accès) sans accord de l'Auteur.

7.5. **Connaissance de cause.** Les mesures de sécurité et leurs limites connues sont décrites dans la Documentation
(`docs/securite/`). La Collectivité sait que le Logiciel a été produit avec l'aide d'outils d'IA et qu'il n'a pas fait
l'objet d'un audit indépendant à la date de signature ; un audit ou un test d'intrusion avant l'ouverture sur Internet
est recommandé.

7.6. **Vulnérabilités.** L'Auteur informe la DSI dès qu'il a connaissance d'une vulnérabilité et propose une
correction, au mieux. La DSI peut informer l'Auteur, de façon confidentielle, d'une vulnérabilité du code original ; elle
n'y est pas tenue. La
Collectivité décide seule des mesures à prendre, y compris la coupure temporaire de l'accès depuis Internet.

## Article 7 bis - Délai de réaction pour les failles de sécurité

7 bis.1. Lorsque l'Auteur a connaissance d'une faille de sécurité du Logiciel, ou d'une bibliothèque qu'il contient
(par exemple Django), il en informe sans attendre le contact technique de la Collectivité et son suppléant, désignés
par le Service Seniors dans l'application (« Régler les paramètres »), puis il réagit dans un **délai fixé par les
signataires** : [DÉLAI DE RÉACTION POUR LES FAILLES DE SÉCURITÉ, fixé par les signataires]. Réagir, c'est accuser
réception, puis proposer une Version corrigée ou, à défaut, une mesure de contournement. Par exception à l'article 9.1,
cet engagement porte sur la réaction, non sur le résultat.

7 bis.2. Sans attendre ce délai, la DSI ou son prestataire peut à tout moment livrer elle-même une Version corrigée, par
la fiche « correctif urgent de Django sans l'auteur » de la Documentation (`docs/exploitation/correctif-urgent-django.md`),
qui ne demande aucune clé ni aucun compte de l'Auteur (article 8.1). Cette Version est identifiée comme modifiée par la
Collectivité ou son prestataire (article 5.4).

7 bis.3. Si le délai est dépassé, ou si l'Auteur ne répond pas, la Collectivité n'a ni accord ni mise en demeure à
demander : elle corrige elle-même, ou coupe temporairement l'accès depuis Internet (article 7.6). Cela ne met pas fin à
ses droits.

## Article 8 - Continuité et reprise par un tiers

8.1. La Collectivité peut, **à tout moment**, faire modifier, maintenir et héberger le Logiciel par la DSI ou par un
prestataire de son choix, notamment si l'Auteur n'est plus disponible, sans avoir à demander son accord (article 4 de
la licence).

8.2. L'archive de livraison contient la Documentation (exigences, architecture, développement, exploitation), les
tests automatisés et une commande de données fictives, qui permettent à un développeur de reprendre le Logiciel.

8.3. L'indisponibilité ou le décès de l'Auteur ne mettent pas fin aux droits de la Collectivité ; ses héritiers sont tenus de respecter la licence.

8.4. Si l'Auteur cesse de proposer des Versions, il en informe la Collectivité et lui remet, au mieux et sans frais,
les informations utiles à la reprise.

## Article 9 - Responsabilité

9.1. Le Logiciel est fourni gratuitement, **en l'état**, sans garantie ni obligation de support, dans les limites
permises par la loi (articles 12 et 13 de la licence).

9.2. La responsabilité de l'Auteur, s'il en est retenu une, est limitée à [PLAFOND DE RESPONSABILITÉ], sauf dol, faute
lourde, dommage corporel ou violation de l'article 5.2 de la licence (mêmes exceptions que son article 12.2).

9.3. La Collectivité, responsable du service et des Données, répond des réclamations des usagers et des tiers liées à
son exploitation du Logiciel. Elle vérifie que ses assurances couvrent cet usage.

## Article 10 - Entrée en vigueur et durée

10.1. La convention et la licence entrent en vigueur à la date de la dernière signature, une fois accomplies les
formalités internes de la Collectivité (délibération ou décision autorisant la signature).

10.2. Avant cette date, la DSI peut installer le Logiciel **en recette uniquement, avec des données fictives**, pour
évaluation, sur l'autorisation que l'Auteur donne à l'article 15.1 de la licence et dans le respect de la
confidentialité du code source (article 5.3 de la licence) ; si la convention n'est pas signée, elle supprime ses
copies. Aucune mise en production n'a lieu avant la signature.

10.3. La convention est conclue pour une durée indéterminée.

## Article 11 - Résiliation et fin

11.1. Chaque partie peut mettre fin à la convention par lettre recommandée, avec un préavis de **trois mois**. La
Collectivité peut y mettre fin sans préavis si elle cesse d'utiliser le Logiciel.

11.2. La fin de la convention **ne met pas fin à la licence**, sauf si la Collectivité le demande : la licence suit ses
propres règles (durée légale de protection, résiliation par l'Auteur pour manquement grave seulement, période de
transition de six mois, export des Données : articles 3.3, 15.2 et 15.4 de la licence). Les engagements « au mieux » de
l'Auteur (articles 4.4, 5.3, 7.6, 7 bis.1 et 8.4) cessent avec la convention.

11.3. Restent applicables après la fin : les articles 2, 3.3, 6, 9 et 12.

## Article 12 - Droit applicable et différends

Le droit français s'applique. Les parties cherchent d'abord une solution amiable pendant 60 jours. À défaut, le
différend est porté devant la juridiction compétente selon les règles d'ordre public.[^5]

---

## Signatures

Fait à [LIEU DE SIGNATURE], le [DATE], en deux exemplaires originaux.

| Pour l'Auteur | Pour la Collectivité |
|---|---|
| [NOM DE L'AUTEUR] | [NOM ET FONCTION DE L'AUTORITÉ SIGNATAIRE DE LA COLLECTIVITÉ] |
| Signature précédée de « Lu et approuvé » : | Signature et cachet : |

---

## Annexe 1 - Licence d'utilisation

Le texte de la licence est celui du fichier [`LICENSE`](../../LICENSE) placé à la racine de l'archive de livraison,
dans sa version [NUMÉRO DE VERSION DE LA LICENCE], complété, paraphé et joint à la présente convention.

## Annexe 2 - Bordereau de remise d'une version

| Rubrique | Valeur |
|---|---|
| Version | [NUMÉRO DE VERSION] |
| Date de remise | [DATE] |
| Archive remise | `seniors-<version>.tar.gz` (code source complet et bibliothèques) |
| Empreinte (`SHA256SUMS`) | Transmise aussi par un second canal |
| Confidentialité | Code source confidentiel dès sa remise, y compris avant la signature de la convention (articles 5.3 et 15.1 de la licence) |
| Changements | Voir `CHANGELOG.md` |
| Tests et contrôle des dépendances | [RÉSULTAT DES TESTS ET DE PIP-AUDIT] |
| Déposée dans | [DÉPÔT DE LA COLLECTIVITÉ] |
| Remise par / reçue par | [NOM DE L'AUTEUR] / [NOM, DSI] |

---

## Champs à remplir (à retirer du texte signé)

| Champ | Par qui |
|---|---|
| [NOM DE L'AUTEUR], [ADRESSE DE L'AUTEUR] | L'Auteur |
| [DÉNOMINATION EXACTE DE LA COLLECTIVITÉ], [ADRESSE DE LA COLLECTIVITÉ], [STRUCTURES DU SERVICE SENIORS] (par exemple « Maison des Aînés, Université du Temps de Vivre ») | La Collectivité (voir note 1) |
| [NOM ET FONCTION DE L'AUTORITÉ SIGNATAIRE DE LA COLLECTIVITÉ], [IDENTIFIANT DE LA DÉLIBÉRATION OU DE LA DÉCISION AUTORISANT LA SIGNATURE] | La Collectivité |
| [LIEU D'HÉBERGEMENT], [DÉPÔT DE LA COLLECTIVITÉ], [NOM, DSI] | La DSI |
| [DÉLAI DE RÉACTION POUR LES FAILLES DE SÉCURITÉ] (article 7 bis.1) | Les deux parties : fixé par les signataires |
| [PLAFOND DE RESPONSABILITÉ] | Les deux parties, avec le service juridique |
| [NUMÉRO DE VERSION DE LA LICENCE], [NUMÉRO DE VERSION], [RÉSULTAT DES TESTS ET DE PIP-AUDIT], [LIEU DE SIGNATURE], [DATE] | À la signature ou à la remise |

---

## Notes à l'attention du service juridique (à retirer du texte signé)

Références contrôlées le 4 novembre 2026 par recherche documentaire (reproductions et commentaires ; Légifrance n'a pas
pu être consulté directement) : merci de les confirmer sur la version en vigueur.

[^1]: Identifier la personne publique qui exploite le Service Seniors : commune, centre communal d'action sociale
    (établissement public distinct, avec son conseil d'administration), intercommunalité ou centre intercommunal. Si
    l'hébergement est assuré par la DSI d'une autre personne publique, une convention entre elles est nécessaire. Une
    licence gratuite assortie de conditions ne relève probablement pas des dons « ni grevés de conditions ni de
    charges » que le maire peut accepter par délégation (article L2122-22, 9°, du code général des collectivités
    territoriales) : une délibération est vraisemblablement nécessaire.
[^2]: La protection par le droit d'auteur d'un code produit avec l'aide d'une IA est incertaine (la licence, article 2.4,
    donne aux restrictions une valeur contractuelle).
[^3]: L'absence de toute contrepartie (ni rémunération, ni retour obligatoire des Modifications, ni exclusivité) vise
    à éviter la requalification de la convention en marché public à titre onéreux (voir, dans la licence, la note de
    l'article 6.2).
[^4]: Les lignes directrices européennes sur l'analyse d'impact citent les personnes âgées parmi les personnes
    vulnérables ; combiné à un autre critère, cela peut rendre l'analyse d'impact obligatoire (article 35 du RGPD) : à
    apprécier par le DPO. Des intervenants extérieurs (vacataires, bénévoles) peuvent recevoir un accès « pointage
    seul » : leur engagement de confidentialité relève de la Collectivité.
[^5]: Les parties ne peuvent pas choisir entre juridictions administrative et judiciaire. Les actions relatives à la
    propriété littéraire et artistique relèvent des tribunaux judiciaires désignés (article L331-1 du code de la
    propriété intellectuelle) ; les autres différends peuvent relever du juge administratif selon la qualification du
    contrat (voir l'article 17 de la licence).
