# Journal des versions

Format : [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/). Numérotation : `VERSION`.

## [Non publié]

### Lot 1 — Socle
- Projet Django 5.2 (Python 3.13, PostgreSQL), configuration par variables d'environnement ; production par défaut
  (refus de démarrer sans clé secrète ni clé TOTP), e-mails écrits dans `var/mail/` en développement.
- Modèle de données complet (section 6) avec identifiants non devinables.
- Comptes agents, double authentification obligatoire (TOTP, codes de secours), verrouillage progressif, limite par
  adresse IP, déconnexion après inactivité ; connexion facultative par l'annuaire (LDAP) et par le compte Microsoft
  (OpenID Connect), désactivées par défaut.
- Module unique de droits (`core/permissions.py`) : secteurs, niveaux, coordonnées, profils préréglés.
- Journal des actions sensibles, gabarit de base et charte du prototype, commande `seed_demo`.
