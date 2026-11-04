# Points encore ouverts

> Règles ou choix **non tranchés par le métier**. Ils ne sont pas inventés dans le code : chaque point est
> paramétrable (ou facilement modifiable) et la valeur retenue par défaut est indiquée. Mettre ce document à jour
> à chaque décision.

| N° | Sujet | Ce qui est ouvert | Comportement actuel (par défaut) | Où le changer |
|---|---|---|---|---|
| PO-01 | RG-22 — inscription « à confirmer » | Une inscription « à confirmer » réserve-t-elle une place ? | **Non** : elle ne réserve pas de place et n'envoie pas d'e-mail tant qu'un agent ne l'a pas confirmée. | Administration → Régler les paramètres → « Une inscription à confirmer réserve une place » |
| PO-02 | Adresse générique du service | L'adresse n'est pas encore créée. | Champ vide : aucun e-mail n'est mis en copie. | Administration → Régler les paramètres |
| PO-03 | Durées de conservation (RG-27) | Fiches désactivées et journal : durées à fixer avec le délégué à la protection des données. | Champs vides : la commande `purger_donnees` ne supprime ni n'anonymise rien. | Administration → Régler les paramètres |
| PO-04 | Statistiques | Indicateurs exacts du bilan annuel ; séparation par ensemble à confirmer à l'usage. | Indicateurs décrits dans `docs/exigences.md` (section 7.6) ; filtre « les deux ensembles / chacun séparément ». | `statistiques/calculs.py` |
| PO-05 | Hébergement exposé sur internet | À valider avec la DSI et le RSSI. | Mesures de sécurité du niveau de Rendevo (HTTPS, double authentification, limitation des essais, en-têtes). | `docs/securite/mesures.md` |
| PO-06 | Profil « Gestionnaire » | Le contenu exact du préréglage validé en réunion n'est pas détaillé dans le cahier des charges. | Inscriptions, séances, fiches et statistiques, coordonnées de ses secteurs, pas d'administration. | Administration → Changer les droits d'une personne → modèles de droits |
| PO-07 | Période de calcul des absences | « Année civile » est la valeur validée ; une seconde valeur (12 derniers mois) est proposée. | Année civile. | Administration → Régler les paramètres |
| PO-08 | Champs supplémentaires de la fiche | Tout champ en plus de nom, prénom, e-mail, téléphone, note est à valider avec le délégué à la protection des données. | Aucun champ supplémentaire. | `core/models/participants.py` |
