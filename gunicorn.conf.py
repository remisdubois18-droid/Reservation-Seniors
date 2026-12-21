"""Réglages de gunicorn lus au démarrage (gunicorn lit ./gunicorn.conf.py dans le dossier de travail du service,
/opt/seniors/current) ; les autres réglages sont sur la ligne de commande de deploy/systemd/seniors.service.

Ici plutôt que dans le service systemd : ce fichier change avec le code. Un retour à une version précédente (rollback)
remet aussi ses réglages, alors que le fichier du service, lui, reste celui de la dernière mise à jour.
"""

# Pas de prise de commande (gunicornc, depuis gunicorn 25.1) : personne ne pilote les processus de l'application à
# distance, et le service n'a le droit d'écrire nulle part (ProtectSystem=strict) pour la créer.
control_socket_disable = True
