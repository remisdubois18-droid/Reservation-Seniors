# Points encore ouverts

> Règles ou choix **pas encore tranchés**. Ils ne sont pas inventés : la valeur par défaut est indiquée, et chaque point
> est soit **réglable dans l'administration** (Administration → Régler les paramètres, sauf mention contraire), soit un
> **choix provisoire écrit dans le code** (colonne « Où le changer »), à faire trancher par le métier. Mettre ce document
> à jour à chaque décision.

## Réglables dans l'administration

| N° | Sujet | Ce qui est ouvert | Valeur par défaut | Où le changer |
|---|---|---|---|---|
| PO-01 | RG-22 — inscription « à confirmer » | Une inscription « à confirmer » réserve-t-elle une place ? | **Non** : pas de place réservée et pas d'e-mail tant qu'un agent ne l'a pas confirmée. | « Une inscription à confirmer réserve une place » |
| PO-02 | Adresse générique du service | L'adresse n'est pas encore créée. | Champ vide : aucun e-mail n'est mis en copie. | « Adresse générique du service » |
| PO-03 | Durées de conservation (RG-27) | Fiches désactivées et journal : durées à fixer avec le délégué à la protection des données. | Champs vides : la commande `purger_donnees` ne supprime ni n'anonymise rien. | « Durées de conservation (RGPD) » |
| PO-06 | Profil « Gestionnaire » | Repris du repère validé en réunion (« Quatre profils proposés » du prototype) : séances, inscriptions et listes d'attente, fiches et coordonnées, activités et formules, statistiques ; pas de comptes ni de droits. Les paramètres, le journal et les données personnelles n'y sont pas cités. | Ces trois droits ne sont pas donnés. | Administration → Voir qui peut faire quoi selon le profil → Gestionnaire |
| PO-07 | Période de calcul des absences | « Année civile » est la valeur validée ; une seconde valeur (12 derniers mois) est proposée. | Année civile. | « Période de calcul des absences » |
| PO-09 | Retour d'une personne dont la fiche a été désactivée | Le cahier des charges ne prévoit pas ce retour : la fiche désactivée reste en lecture seule. | **Non** : pas de réactivation ; pour un retour, créer une nouvelle fiche (les homonymes sont signalés). Si le réglage est activé, un agent qui modifie les fiches peut réactiver la fiche avec une adhésion pour l'année en cours (journalisé). | « Permettre de réactiver une fiche désactivée » |
| PO-10 | Date d'ouverture du renouvellement | « À partir de mi-décembre » (RG-25). | 15 décembre. | « Ouverture du renouvellement : jour / mois » |
| PO-11 | Personne en liste d'attente qui atteint ensuite le seuil d'absences | RG-22 vise les « nouvelles » inscriptions. | **Oui** : la place en liste d'attente prise avant le seuil reste valable ; le passage automatique l'inscrit. Sinon, elle passe « à confirmer ». | « Une place en liste d'attente prise avant le seuil reste valable » |
| PO-13 | Ajout sur place (RG-14) | La règle cite la fiche existante et la place restante (dépassement possible depuis, avec accord tracé). | **Non** : l'adhésion et la formule ne sont pas vérifiées pour une personne présente (seulement : fiche active, place restante, pas déjà sur la liste). | « À l'ajout sur place, vérifier l'adhésion et la formule » |
| PO-14 | Création rapide au pointage (RG-15) | Contenu de la fiche minimale. | Désactivée. Si activée : nom et prénom seulement, sans adhésion ; la fiche est signalée « à compléter » dans le journal. | « Création rapide d'une fiche depuis le pointage » |
| PO-22 | Annulation par la personne avec le lien de ses e-mails, après le délai de retrait (RG-09) | Le cahier des charges ne prévoit pas que la personne annule elle-même ; RG-09 fait choisir l'agent. Avec le rappel 48 h avant, une annulation faite dans les 24 h qui suivent le rappel n'est pas tardive ; plus tard, elle l'est. | **À qualifier** par un agent (« Justifié » / « Non justifié » sur la fiche, la page « Absences répétées » et l'accueil) ; ne compte pas comme absence tant qu'elle n'est pas qualifiée. Autres choix : justifiée ou non justifiée d'office. | Administration → Choisir les e-mails… → « Régler le lien d'annulation » |
| PO-23 | Copie des e-mails à l'adresse générique du service | RG-19 cite la copie pour le passage depuis la liste d'attente. | Copie pour les messages d'information (liste d'attente, séance modifiée ou annulée) ; **pas de copie** pour la confirmation d'inscription et le rappel (un message par inscription encombrerait la boîte du service). Une copie ne reproduit jamais le lien personnel d'annulation (elle part alors en message séparé). | Administration → Choisir les e-mails… (chaque e-mail) |

## Choix provisoires écrits dans le code (à trancher)

| N° | Sujet | Ce qui est ouvert | Comportement actuel | Où le changer |
|---|---|---|---|---|
| PO-04 | Statistiques | Indicateurs exacts du bilan annuel ; séparation par site à confirmer à l'usage. | Indicateurs décrits dans `docs/exigences.md` (section 7.6) ; filtre « tous les sites / chacun séparément ». | `statistiques/calculs.py` |
| PO-05 | Hébergement exposé sur internet | À valider avec la DSI et le RSSI. | Mesures de sécurité du niveau de Rendevo (HTTPS, double authentification, limitation des essais, en-têtes). | `docs/securite/mesures.md` |
| PO-08 | Champs supplémentaires de la fiche | Tout champ en plus de nom, prénom, e-mail, téléphone, note est à valider avec le délégué à la protection des données. | Aucun champ supplémentaire. | `core/models/participants.py` |
| PO-12 | Taux de remplissage | Définition à confirmer. | Places occupées (inscrits) ÷ places proposées, sur les séances non annulées de la période. | `statistiques/calculs.py` |
| PO-16 | Annuler une séance déjà commencée (intervenant absent…) | Non prévu. | Refusé : une séance commencée ne se modifie ni ne s'annule ; les absences se notent au pointage (l'écran l'explique). | `core/services/seances.py` |
| PO-17 | Même pointage validé sur deux appareils en ligne | Que garder quand deux tablettes valident la même séance ? | La seconde validation n'écrase rien sans le montrer : l'écran « Pointage déjà validé sur un autre appareil » liste les personnes qui changeraient ; l'agent garde sa saisie (correction tracée) ou revient. Même principe que les écarts hors connexion (section 10). | `accueil/views.py` (`pointage`) |
| PO-18 | Modification du seul nombre de places | « Toute modification ou annulation prévient les inscrits » (7.4). | Un changement qui ne touche que le nombre de places ne déclenche pas de message aux inscrits (rien ne change pour eux) ; tout autre changement les prévient. | `core/services/seances.py` (`modifier`) |
| PO-20 | Format de l'export remis à une personne (droit d'accès) | À fixer avec le délégué à la protection des données. | Fichier JSON complet (fiche, adhésions, inscriptions, présences, e-mails reçus, demandes de contact, historique). Une version lisible (PDF ou texte) reste à décider. | `core/services/rgpd.py` |
| PO-21 | Coordonnées d'une nouvelle fiche saisie par un compte « celles de ses secteurs » | Une fiche sans inscription n'appartient à aucun secteur. | Ces comptes ne saisissent pas le téléphone, l'e-mail ni la note à la création (ils ne pourraient pas les voir ni les corriger ensuite) ; un compte « toutes » les complète. Autre choix possible : fiche visible par son créateur jusqu'à la première inscription. | `core/permissions.py` (`peut_saisir_coordonnees_nouvelle_fiche`) |
