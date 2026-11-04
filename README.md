# Activités Seniors

Application web de gestion des activités du Service Seniors (Maison des Aînés, Université du Temps de Vivre).
Documentation complète : voir `docs/` (en cours de rédaction, lot 9).

## Démarrage rapide (développeur)

```bash
python3.13 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements.txt
.venv/bin/pip install -r requirements-dev.txt
export SENIORS_ENV=dev SENIORS_DB_PASSWORD=postgres
createdb -h localhost -U postgres seniors
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo          # données 100 % fictives
.venv/bin/python manage.py runserver
```

Tests : `SENIORS_ENV=test .venv/bin/python manage.py test`
