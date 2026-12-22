"""Prépare, sur une copie locale seulement, les données du scénario e2e/tablette_partagee.js et affiche les variables
à lui passer : deux agents fictifs qui peuvent pointer (Claire Fabre, Bruno Martin), deux séances du jour déjà
commencées avec trois inscrits fictifs, et des sessions ouvertes (cookies « seniors_session »).

    SENIORS_ENV=dev .venv/bin/python manage.py shell < e2e/tablette_partagee_donnees.py
"""
import datetime as dt

from django.conf import settings
from django.contrib.auth import BACKEND_SESSION_KEY, HASH_SESSION_KEY, SESSION_KEY
from django.contrib.sessions.backends.db import SessionStore

from core import timeutils
from core.middleware import SESSION_ACTIVITE, SESSION_CONNEXION_LE, SESSION_MFA
from core.models import (
    Activite,
    Agent,
    Ensemble,
    Formule,
    Inscription,
    ModeleDroits,
    Participant,
    Seance,
)
from core.services.sessions import SESSION_VERSION

if settings.SENIORS_ENV not in ("dev", "test"):
    raise SystemExit("Réservé à une copie locale.")


def agent(email, nom):
    compte, _ = Agent.objects.get_or_create(email=email, defaults={"nom_complet": nom})
    compte.nom_complet = nom
    compte.appliquer_modele(ModeleDroits.objects.get(code="agent"))
    compte.save()
    return compte


def session(compte):
    s = SessionStore()
    s[SESSION_KEY] = str(compte.pk)
    s[BACKEND_SESSION_KEY] = "django.contrib.auth.backends.ModelBackend"
    s[HASH_SESSION_KEY] = compte.get_session_auth_hash()
    s[SESSION_MFA] = True
    s[SESSION_VERSION] = compte.version_session
    s[SESSION_CONNEXION_LE] = s[SESSION_ACTIVITE] = int(timeutils.now().timestamp())
    s.save()
    return s.session_key


claire = agent("claire.e2e@exemple.fr", "Claire Fabre")
bruno = agent("bruno.e2e@exemple.fr", "Bruno Martin")
ensemble, _ = Ensemble.objects.get_or_create(nom="Maison des Aînés (essai)")
formule, _ = Formule.objects.get_or_create(nom="Formule essai")
maintenant = timeutils.local_now()
# Bornées à la journée : heures valables aussi près de minuit (même règle que manage.py preparer_e2e).
debut = max(maintenant - dt.timedelta(minutes=30), maintenant.replace(hour=0, minute=0)).time()
fin = min(maintenant + dt.timedelta(minutes=60), maintenant.replace(hour=23, minute=59)).time()
debut, fin = debut.replace(second=0, microsecond=0), fin.replace(second=0, microsecond=0)
seances = []
for nom_activite in ("Gym douce (essai)", "Chorale (essai)"):  # deux séances : une par étape de pointage
    activite, _ = Activite.objects.get_or_create(nom=nom_activite, defaults={"ensemble": ensemble})
    activite.formules.add(formule)
    Seance.objects.filter(activite=activite).delete()
    seance = Seance.objects.create(activite=activite, date=maintenant.date(), heure_debut=debut, heure_fin=fin,
                                   capacite=10)
    seances.append(seance)
    for prenom, nom in (("Marie", "Colin"), ("Paul", "Petit"), ("Jeanne", "Roux")):
        personne, _ = Participant.objects.get_or_create(prenom=prenom, nom=nom)
        Inscription.objects.create(participant=personne, seance=seance, statut=Inscription.Statut.INSCRIT)
print(f"SENIORS_SESSION_A={session(claire)}")  # noqa: T201
print(f"SENIORS_SESSION_A2={session(claire)}")  # noqa: T201
print(f"SENIORS_SESSION_A3={session(claire)}")  # noqa: T201
print(f"SENIORS_SESSION_B={session(bruno)}")  # noqa: T201
