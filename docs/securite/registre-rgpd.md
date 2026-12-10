# Registre des activités de traitement — modèle à compléter avec le délégué à la protection des données

> Projet de fiche, à compléter et valider par le délégué à la protection des données (DPO) de la collectivité.
> Les éléments entre crochets sont à remplir.

| Rubrique | Contenu |
|---|---|
| Nom du traitement | Gestion des activités du Service Seniors (application « Activités Seniors ») |
| Responsable de traitement | Ville de Montluçon |
| Service gestionnaire | Service Seniors (Maison des Aînés, Université du Temps de Vivre) |
| DPO | Délégué à la protection des données de la collectivité : dpo@mairie-montlucon.fr |
| Finalités | Organiser les activités ; gérer les adhésions annuelles, les inscriptions et les listes d'attente ; noter les présences ; prévenir les participants d'un changement ; confirmer les inscriptions et rappeler les séances par e-mail (envois réglables dans l'administration) ; permettre à la personne d'annuler sa venue avec un lien personnel, sans compte ; suivre les absences répétées ; produire des statistiques anonymes. |
| Base légale | Intérêt légitime du responsable de traitement (art. 6.1.f), retenu par le DPO. |
| Personnes concernées | Participants adhérents ; agents du service (comptes) ; intervenants (nom ; pour un intervenant extérieur : adresse e-mail et lien de pointage). |
| Données des participants | Nom, prénom ; e-mail et téléphone **facultatifs** ; note interne facultative (aucune donnée de santé) ; adhésions (année, formules) ; inscriptions, retraits et motifs ; présences et absences ; e-mails envoyés (file d'envoi) ; jeton aléatoire du lien personnel d'annulation (effacé à l'anonymisation). Aucun autre champ sans validation du DPO. |
| Données des agents | Nom, e-mail professionnel, droits, secret de double authentification (chiffré), journal des connexions et actions, adresse IP. |
| Destinataires | Agents habilités du Service Seniors, selon leurs droits (coordonnées visibles selon un réglage séparé) ; animateurs d'une activité (comptes de la collectivité) : fiche en lecture seule des personnes inscrites à leurs activités (année en cours et suivantes), coordonnées selon leurs droits ; intervenants extérieurs, par leur lien de pointage (sans compte) : prénoms et noms des inscrits des séances du jour de leurs activités, le jour même. DSI (hébergement). |
| Transferts hors UE | Aucun (hébergement par la DSI ; connexion Microsoft facultative : [À VÉRIFIER si activée]). |
| Durées de conservation | Données d'inscription aux activités : **24 mois après la date de la séance** (DUA 841/16, services aux personnes âgées, repas et animations diverses ; durée fixée par le DPO). Chaque nuit, l'application applique cette durée : une séance de plus de 24 mois ne garde que ses nombres d'inscrits, de présents et d'absents (plus aucun nom, pointage, e-mail ni demande de contact) ; une fiche sans inscription, présence, adhésion ni modification depuis 24 mois est supprimée ; les adhésions, e-mails et demandes de contact de plus de 24 mois aussi ; les lignes du journal de plus de 24 mois ne désignent plus personne. Journal : suppression après une durée facultative (réglage vide : rien n'est supprimé). Sauvegardes : 35 jours. Durées réglables dans Administration → « Régler les paramètres » (RG-27). |
| Sécurité | Voir `docs/securite/mesures.md` (double authentification, HTTPS, droits, journal, chiffrement, sauvegardes). |
| Droits des personnes | Accès : export de la fiche (Administration → Je veux… → « Répondre à une demande sur les données personnelles », ou bouton « Données personnelles » de la fiche). Effacement : anonymisation de la fiche. Rectification : modification de la fiche. Information : page publique « Vos données personnelles » (adresse du site suivie de `/vos-donnees/`), texte du DPO modifiable dans les paramètres ; lien en bas de chaque e-mail aux participants et de la page d'annulation ; à imprimer et à remettre à l'adhésion. |
| Analyse d'impact (AIPD) | [À DÉCIDER avec le DPO : personnes vulnérables (âgées), suivi des absences.] |
