"""Prépare les tests de bout en bout (e2e/), sur une copie locale ou dans l'intégration continue seulement (COD-05).

    SENIORS_ENV=dev .venv/bin/python manage.py preparer_e2e [--sessions 2] [--env-fichier FICHIER]

- Compte administrateur de test « e2e-admin@exemple.invalid » : mot de passe et secret de double authentification
  tirés au hasard à chaque préparation, jamais affichés ;
- deux séances du jour déjà commencées, non pointées, avec trois inscrits chacune (activités « E2E 1 » et « E2E 2 »,
  refaites à chaque préparation) ;
- sessions ouvertes par une VRAIE connexion, par les mêmes pages qu'un agent : adresse et mot de passe, puis le code
  de l'application d'authentification (première session) ou un code de secours (les suivantes : un même code ne
  sert qu'une fois).

Écrit SENIORS_SESSION, SENIORS_SESSION_2… (valeur du cookie « seniors_session ») et SENIORS_SEANCE (une des deux
séances) sur la sortie, ou dans le fichier
--env-fichier (droits 0600, ajouté à la fin : $GITHUB_ENV dans l'intégration continue, où les valeurs sont aussi
masquées dans le journal). Refuse tout sauf une base locale dédiée dont le nom finit par « _e2e »
(SENIORS_DB_NAME=seniors_e2e), en développement.
"""

import datetime as dt
import os
import secrets

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.test import Client

from accounts import codes_secours, totp
from core import timeutils
from core.models import Activite, Agent, Ensemble, Formule, Inscription, ModeleDroits, Seance
from core.tests import fabriques

EMAIL = "e2e-admin@exemple.invalid"
PREFIXE = "E2E "
HOTES_LOCAUX = ("localhost", "127.0.0.1", "::1")


def verifier_environnement():
    """Base locale dédiée (nom finissant par « _e2e »), en développement ; ou la base « test_… » de la suite de tests.
    Jamais la base habituelle, ni le socket du serveur (réglage de production), même avec SENIORS_ENV=dev ou test."""
    base = settings.DATABASES["default"]
    nom = str(base["NAME"])
    if settings.SENIORS_ENV == "test" and nom.startswith("test_"):
        return
    if settings.SENIORS_ENV != "dev":
        raise CommandError("Réservé à une copie locale ou à l'intégration continue (SENIORS_ENV=dev).")
    if base["HOST"] not in HOTES_LOCAUX:
        raise CommandError("Réservé à une base locale (localhost ou 127.0.0.1).")
    if not nom.endswith("_e2e"):
        raise CommandError(f"Base « {nom} » : utilisez une base dédiée dont le nom finit par _e2e.")


@transaction.atomic
def preparer_compte():
    """Compte administrateur de test, double authentification déjà installée ; renvoie (agent, mot de passe)."""
    mot_de_passe = "E2e-" + secrets.token_urlsafe(18)
    agent = Agent.objects.filter(email=EMAIL).first() or Agent(email=EMAIL, nom_complet="Administrateur E2E")
    agent.appliquer_modele(ModeleDroits.objects.get(code="administrateur"))
    agent.is_active = True
    agent.set_password(mot_de_passe)
    agent.mot_de_passe_change_le = timeutils.now()
    agent.totp_secret = totp.generate_secret()
    agent.totp_confirme_le = timeutils.now()
    agent.totp_dernier_pas = 0
    agent.echecs_connexion = 0
    agent.verrouille_jusqua = None
    agent.save()
    return agent, mot_de_passe


@transaction.atomic
def preparer_seances():
    """Deux séances du jour commencées depuis 30 minutes, non pointées, trois inscrits chacune."""
    Seance.objects.filter(activite__nom__startswith=PREFIXE).delete()
    Activite.objects.filter(nom__startswith=PREFIXE).delete()
    maintenant = timeutils.local_now()
    debut = max(maintenant - dt.timedelta(minutes=30), maintenant.replace(hour=0, minute=0, second=0, microsecond=0))
    fin = min(maintenant + dt.timedelta(hours=1), maintenant.replace(hour=23, minute=59, second=0, microsecond=0))
    ensemble = Ensemble.objects.filter(actif=True).first()
    formules = list(Formule.objects.all())
    seances = []
    for numero in (1, 2):
        activite = fabriques.creer_activite(nom=f"{PREFIXE}{numero}", ens=ensemble, formules=formules)
        seance = fabriques.creer_seance(activite, date=maintenant.date(), debut=(debut.hour, debut.minute),
                                        fin=(fin.hour, fin.minute), capacite=10)
        for rang in range(3):
            personne = fabriques.creer_participant(nom=f"Essai{numero}{rang}", prenom=f"Personne{rang}",
                                                   annee=maintenant.year, formules=[f.nom for f in formules])
            fabriques.inscrire_direct(personne, seance, statut=Inscription.Statut.INSCRIT)
        seances.append(seance)
    return seances


def ouvrir_session(agent, mot_de_passe, code):
    """Connexion par les pages de l'application ; renvoie la valeur du cookie de session."""
    client = Client(REMOTE_ADDR="127.0.0.1")
    reponse = client.post("/connexion/", {"email": agent.email, "mot_de_passe": mot_de_passe})
    if reponse.status_code != 302 or not reponse["Location"].startswith("/connexion/code/"):
        raise CommandError(f"Connexion refusée à l'étape du mot de passe (réponse {reponse.status_code}).")
    reponse = client.post("/connexion/code/", {"code": code})
    if reponse.status_code != 302 or reponse["Location"].startswith("/connexion/"):
        raise CommandError(f"Connexion refusée à l'étape du code (réponse {reponse.status_code}).")
    if client.get("/accueil/").status_code != 200:
        raise CommandError("La session ouverte n'ouvre pas l'Accueil.")
    return client.cookies[settings.SESSION_COOKIE_NAME].value


class Command(BaseCommand):
    help = "Prépare les tests de bout en bout (copie locale ou intégration continue seulement)."

    def add_arguments(self, parser):
        parser.add_argument("--sessions", type=int, default=2, choices=range(1, 6))
        parser.add_argument("--env-fichier", help="fichier où ajouter les lignes SENIORS_SESSION=… ($GITHUB_ENV)")

    def handle(self, *args, **options):
        verifier_environnement()
        agent, mot_de_passe = preparer_compte()
        seances = preparer_seances()
        codes = codes_secours.generer(agent)
        valeurs = []
        for rang in range(options["sessions"]):
            code = totp.current_code(agent.totp_secret) if rang == 0 else codes[rang]
            nom = "SENIORS_SESSION" if rang == 0 else f"SENIORS_SESSION_{rang + 1}"
            valeurs.append(f"{nom}={ouvrir_session(agent, mot_de_passe, code)}")
        # Séance du jour pour l'écran de pointage de e2e/fin_de_session.js.
        valeurs.append(f"SENIORS_SEANCE={seances[-1].uuid}")
        if os.environ.get("GITHUB_ACTIONS") == "true":
            # Intégration continue : les valeurs n'apparaissent pas dans le journal des étapes suivantes.
            for ligne in valeurs:
                if ligne.startswith("SENIORS_SESSION"):
                    self.stdout.write(f"::add-mask::{ligne.split('=', 1)[1]}")
        if options["env_fichier"]:
            descripteur = os.open(options["env_fichier"], os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(descripteur, "a", encoding="utf-8") as fichier:
                fichier.write("".join(f"{ligne}\n" for ligne in valeurs))
            self.stdout.write(f"{len(valeurs)} session(s) écrite(s) dans {options['env_fichier']}.")
        else:
            for ligne in valeurs:
                self.stdout.write(ligne)
        self.stdout.write(f"{len(seances)} séances du jour prêtes ({', '.join(s.activite.nom for s in seances)}).")
