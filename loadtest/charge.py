#!/usr/bin/env python3
"""Essai de charge d'Activités Seniors, À LANCER SEULEMENT SUR UN POSTE DE DÉVELOPPEMENT (constat MET-11).

Reprend les mesures de l'audit du 21 décembre 2026 sur un volume réaliste (3 000 personnes, 3 439 séances,
59 198 inscriptions), puis éprouve les règles sous concurrence avec de vrais fils d'exécution, chacun avec sa
connexion à PostgreSQL :

  1. préparation : volume fictif sur deux ans autour d'aujourd'hui (--echelle pour un volume réduit) ;
  2. pages : temps médian et nombre de requêtes à la base de l'accueil, de la semaine, d'une séance, de la liste des
     participants, d'une fiche, du renouvellement et des statistiques sur deux ans, comparés aux chiffres de l'audit ;
  3. pages en même temps : --fils agents ouvrent l'accueil et la semaine ensemble (médiane et 95e centile) ;
  4. dernière place : --fils personnes s'inscrivent en même temps sur une séance de 5 places ; jamais plus de 5
     inscrits, les autres en liste d'attente, numérotés sans trou ;
  5. envoi hors connexion en double : le même pointage reçu --fils fois en même temps n'est enregistré qu'une fois.

Le script s'arrête en erreur (code 1) si une règle n'est pas tenue ou si une page répond autre chose que 200.

Garde-fous : il refuse de tourner ailleurs qu'en développement (SENIORS_ENV=dev), sur une base PostgreSQL locale
(localhost ou 127.0.0.1, jamais par le socket du serveur) dont le nom finit par « _charge » : il y crée des milliers de
fiches fictives. Seule exception : la base « test_… » que crée la suite de tests. Il ne parle à
aucun serveur extérieur ; les e-mails restent dans la file, sans relais réglé.

    export SENIORS_ENV=dev SENIORS_DB_HOST=localhost SENIORS_DB_USER=postgres SENIORS_DB_PASSWORD=postgres
    export SENIORS_DB_NAME=seniors_charge
    createdb -h localhost -U postgres seniors_charge
    .venv/bin/python loadtest/charge.py                  # volume de l'audit (quelques minutes)
    .venv/bin/python loadtest/charge.py --echelle 0.1    # dix fois moins, pour un essai rapide
    dropdb -h localhost -U postgres seniors_charge       # après l'essai

Les temps dépendent du poste : ils se comparent d'une version à l'autre sur la même machine, pas à des seuils.
"""

import argparse
import datetime as dt
import os
import random
import statistics
import sys
import threading
import time

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "seniors.settings")

# Mesures de l'audit (millisecondes, machine partagée : indicatives).
AUDIT_MS = {
    "accueil": "28",
    "semaine": "18",
    "séance": "26 à 28",
    "liste des participants": "653",
    "fiche": "700",
    "renouvellement": "1 010",
    "statistiques sur 2 ans": "1 185",
}
VOLUME = {"personnes": 3000, "seances": 3439, "inscriptions": 59198}
HOTES_LOCAUX = ("localhost", "127.0.0.1", "::1")


class Refus(Exception):
    """Essai refusé ou règle non tenue : le message dit pourquoi."""


def verifier_environnement(settings):
    """Refuse tout sauf une base locale dédiée, en développement, ou la base de test que crée la suite de tests (son
    nom commence par « test_ ») ; jamais la base habituelle, même avec SENIORS_ENV=test."""
    base = settings.DATABASES["default"]
    if settings.SENIORS_ENV == "test" and str(base["NAME"]).startswith("test_"):
        return
    if settings.SENIORS_ENV not in ("dev", "test"):
        raise Refus(f"SENIORS_ENV={settings.SENIORS_ENV} : l'essai de charge ne tourne qu'en développement (dev).")
    if base["HOST"] not in HOTES_LOCAUX:
        raise Refus(f"Base sur {base['HOST']} : l'essai de charge ne tourne que sur une base locale.")
    if not str(base["NAME"]).endswith("_charge") or settings.SENIORS_ENV != "dev":
        raise Refus(f"Base « {base['NAME']} » : utilisez une base dédiée dont le nom finit par _charge.")


def ms(secondes):
    return f"{secondes * 1000:.0f}"


# --- 1. Préparation ------------------------------------------------------------------------------------------


def preparer(echelle, graine=2026):
    """Volume fictif, écrit avec les fabriques de test ; renvoie un agent administrateur et les données utiles."""
    from django.db import transaction

    from core import timeutils
    from core.models import Activite, Adhesion, Ensemble, Formule, Inscription, Participant, Seance
    from core.tests import fabriques

    hasard = random.Random(graine)
    nb_personnes = max(30, round(VOLUME["personnes"] * echelle))
    nb_seances = max(20, round(VOLUME["seances"] * echelle))
    par_seance = VOLUME["inscriptions"] / VOLUME["seances"]
    aujourd_hui = timeutils.today()
    annee = aujourd_hui.year
    with transaction.atomic():
        admin = fabriques.creer_agent("administrateur", email=f"charge-{time.time_ns()}@exemple.invalid")
        ensembles = list(Ensemble.objects.filter(actif=True)) or [fabriques.ensemble()]
        activites = [
            fabriques.creer_activite(nom=f"Charge {i + 1}", ens=ensembles[i % len(ensembles)], capacite=18)
            for i in range(20)
        ]
        personnes = Participant.objects.bulk_create(
            [Participant(nom=f"Charge{i:05d}", prenom=f"Personne{i:05d}") for i in range(nb_personnes)],
            batch_size=2000,
        )
        adhesions = Adhesion.objects.bulk_create(
            [Adhesion(participant=p, annee=annee) for p in personnes], batch_size=2000
        )
        formules = list(Formule.objects.all())
        Adhesion.formules.through.objects.bulk_create(
            [Adhesion.formules.through(adhesion_id=a.pk, formule_id=f.pk) for a in adhesions for f in formules],
            batch_size=5000,
        )
        debut_periode = aujourd_hui - dt.timedelta(days=730)
        duree = (aujourd_hui + dt.timedelta(days=60) - debut_periode).days
        seances = Seance.objects.bulk_create(
            [
                Seance(
                    activite=(activite := hasard.choice(activites)),
                    date=debut_periode + dt.timedelta(days=hasard.randrange(duree)),
                    heure_debut=dt.time(9 + (i % 7)),
                    heure_fin=dt.time(10 + (i % 7)),
                    capacite=activite.capacite_defaut,
                )
                for i in range(nb_seances)
            ],
            batch_size=2000,
        )
        inscriptions = []
        for seance in seances:
            nombre = min(nb_personnes, max(1, round(hasard.gauss(par_seance, 3))))
            for rang, personne in enumerate(hasard.sample(personnes, nombre)):
                en_attente = rang >= seance.capacite
                inscriptions.append(Inscription(
                    participant=personne, seance=seance,
                    statut=Inscription.Statut.EN_ATTENTE if en_attente else Inscription.Statut.INSCRIT,
                    position=rang - seance.capacite + 1 if en_attente else None,
                ))
        Inscription.objects.bulk_create(inscriptions, batch_size=5000)
    a_venir = min((s for s in seances if s.date >= aujourd_hui), key=lambda s: s.date, default=seances[0])
    print(f"Préparé : {len(personnes)} personnes, {len(seances)} séances, {len(inscriptions)} inscriptions, "
          f"{Activite.objects.count()} activités.")
    return {"admin": admin, "personne": personnes[0], "seance": a_venir, "debut": debut_periode,
            "fin": aujourd_hui}


# --- 2. et 3. Pages ------------------------------------------------------------------------------------------


def pages(donnees):
    return {
        "accueil": "/accueil/",
        "semaine": "/activites/",
        "séance": f"/activites/seance/{donnees['seance'].uuid}/",
        "liste des participants": "/participants/",
        "fiche": f"/participants/fiche/{donnees['personne'].uuid}/",
        "renouvellement": "/participants/renouvellement/",
        "statistiques sur 2 ans": f"/statistiques/?debut={donnees['debut'].isoformat()}"
                                  f"&fin={donnees['fin'].isoformat()}",
    }


def client_connecte(agent):
    from django.test import Client

    from core.tests.fabriques import connecter

    client = Client()
    connecter(client, agent)
    return client


def mesurer_pages(donnees, repetitions):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    client = client_connecte(donnees["admin"])
    print(f"\nPages (médiane sur {repetitions} affichages) :")
    print(f"  {'page':<26}{'ms':>8}{'requêtes':>10}   audit (ms)")
    for nom, adresse in pages(donnees).items():
        temps = []
        for _ in range(repetitions):
            with CaptureQueriesContext(connection) as requetes:
                debut = time.perf_counter()
                reponse = client.get(adresse)
                temps.append(time.perf_counter() - debut)
            if reponse.status_code != 200:
                raise Refus(f"{nom} ({adresse}) : réponse {reponse.status_code}")
        print(f"  {nom:<26}{ms(statistics.median(temps)):>8}{len(requetes):>10}   {AUDIT_MS[nom]}")


def en_parallele(actions):
    """Chaque action dans son propre fil (sa propre connexion à la base) ; renvoie résultats ou exceptions."""
    from django.db import connection

    resultats = [None] * len(actions)
    depart = threading.Barrier(len(actions), timeout=30)

    def lancer(rang, action):
        try:
            depart.wait()
            resultats[rang] = action()
        except Exception as erreur:  # noqa: BLE001 — le rapport montre l'exception
            resultats[rang] = erreur
        finally:
            connection.close()

    fils = [threading.Thread(target=lancer, args=(rang, action)) for rang, action in enumerate(actions)]
    for f in fils:
        f.start()
    for f in fils:
        f.join(timeout=300)
    return resultats


def pages_en_meme_temps(donnees, nb_fils):
    from core.tests.fabriques import creer_agent

    agents = [creer_agent("agent", email=f"charge-{time.time_ns()}-{i}@exemple.invalid") for i in range(nb_fils)]
    adresses = pages(donnees)

    def parcours(agent):
        client = client_connecte(agent)
        temps = []
        for nom in ("accueil", "semaine", "séance"):
            debut = time.perf_counter()
            reponse = client.get(adresses[nom])
            temps.append(time.perf_counter() - debut)
            if reponse.status_code != 200:
                raise Refus(f"{nom} : réponse {reponse.status_code}")
        return temps

    resultats = en_parallele([lambda a=agent: parcours(a) for agent in agents])
    erreurs = [r for r in resultats if isinstance(r, Exception)]
    if erreurs:
        raise Refus(f"{len(erreurs)} parcours en erreur, dont : {erreurs[0]!r}")
    temps = sorted(t for r in resultats for t in r)
    p95 = temps[min(len(temps) - 1, round(0.95 * len(temps)))]
    print(f"\n{nb_fils} agents en même temps (accueil, semaine, séance) : médiane {ms(statistics.median(temps))} ms, "
          f"95e centile {ms(p95)} ms.")


# --- 4. et 5. Règles sous concurrence ------------------------------------------------------------------------


def derniere_place(nb_fils):
    from core import timeutils
    from core.models import Inscription
    from core.services import inscriptions as regles
    from core.tests import fabriques

    capacite = 5
    seance = fabriques.creer_seance(
        fabriques.creer_activite(nom="Charge dernière place"),
        date=timeutils.today() + dt.timedelta(days=7), capacite=capacite,
    )
    agent = fabriques.creer_agent("agent", email=f"charge-{time.time_ns()}@exemple.invalid")
    personnes = [fabriques.creer_participant(annee=timeutils.today().year) for _ in range(nb_fils)]
    debut = time.perf_counter()
    resultats = en_parallele([lambda p=p: regles.inscrire(agent, p, seance) for p in personnes])
    duree = time.perf_counter() - debut
    erreurs = [r for r in resultats if isinstance(r, Exception)]
    inscrits = Inscription.objects.filter(seance=seance, statut=Inscription.Statut.INSCRIT).count()
    positions = sorted(Inscription.objects.filter(seance=seance, statut=Inscription.Statut.EN_ATTENTE)
                       .values_list("position", flat=True))
    print(f"\nDernière place : {nb_fils} inscriptions en même temps sur {capacite} places en {ms(duree)} ms : "
          f"{inscrits} inscrites, {len(positions)} en liste d'attente.")
    if erreurs:
        raise Refus(f"{len(erreurs)} inscriptions en erreur, dont : {erreurs[0]!r}")
    if inscrits != min(capacite, nb_fils) or positions != list(range(1, nb_fils - inscrits + 1)):
        raise Refus(f"Capacité ou liste d'attente fausse : {inscrits} inscrites, positions {positions}")


def envoi_en_double(nb_fils):
    from core import timeutils
    from core.models import EnvoiHorsConnexion, FeuillePointage
    from core.permissions import Droits
    from core.services import hors_connexion
    from core.tests import fabriques

    maintenant = timeutils.now()
    local = timeutils.local_now()
    debut = (local - dt.timedelta(minutes=30)).time().replace(second=0, microsecond=0)
    fin = (local - dt.timedelta(minutes=1)).time().replace(second=0, microsecond=0)
    if fin <= debut:  # juste après minuit : séance d'hier soir
        debut, fin = dt.time(0, 0), dt.time(0, 1)
    seance = fabriques.creer_seance(fabriques.creer_activite(nom="Charge hors connexion"),
                                    date=local.date(),
                                    debut=(debut.hour, debut.minute), fin=(fin.hour, fin.minute))
    personne = fabriques.creer_participant(annee=timeutils.today().year)
    fabriques.inscrire_direct(personne, seance)
    agent = fabriques.creer_agent("agent", email=f"charge-{time.time_ns()}@exemple.invalid")
    identifiant = f"charge-{time.time_ns()}"
    corps = {"id_client": identifiant, "seance": str(seance.uuid), "valide_le": maintenant.isoformat(),
             "presences": {str(personne.uuid): True}}
    resultats = en_parallele([lambda: hors_connexion.recevoir(agent, Droits(agent), dict(corps))] * nb_fils)
    erreurs = [r for r in resultats if isinstance(r, Exception)]
    envois = EnvoiHorsConnexion.objects.filter(identifiant_client=identifiant).count()
    feuilles = FeuillePointage.objects.filter(seance=seance).count()
    print(f"\nEnvoi hors connexion reçu {nb_fils} fois en même temps : {envois} envoi enregistré, "
          f"{feuilles} feuille de pointage.")
    if erreurs:
        raise Refus(f"{len(erreurs)} réceptions en erreur, dont : {erreurs[0]!r}")
    if envois != 1 or feuilles != 1 or len({r.pk for r in resultats}) != 1:
        raise Refus("Le même envoi a été enregistré plusieurs fois.")


# --- Lancement -----------------------------------------------------------------------------------------------


def executer(echelle=1.0, repetitions=5, nb_fils=20, sortie=None):
    """Tout l'essai ; lève Refus si une règle n'est pas tenue. Utilisé tel quel par la suite de tests."""
    import contextlib

    from django.conf import settings

    verifier_environnement(settings)
    with contextlib.redirect_stdout(sortie or sys.stdout):
        debut = time.perf_counter()
        donnees = preparer(echelle)
        print(f"(préparation : {time.perf_counter() - debut:.1f} s)")
        mesurer_pages(donnees, repetitions)
        pages_en_meme_temps(donnees, nb_fils)
        derniere_place(nb_fils)
        envoi_en_double(nb_fils)
        print("\nRègles tenues sous concurrence.")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--echelle", type=float, default=1.0, help="part du volume de l'audit (1 = 3 000 personnes)")
    parser.add_argument("--repetitions", type=int, default=5, help="affichages de chaque page pour la médiane")
    parser.add_argument("--fils", type=int, default=20, help="actions lancées en même temps")
    options = parser.parse_args()
    if not 0 < options.echelle <= 5 or options.repetitions < 1 or not 2 <= options.fils <= 100:
        parser.error("--echelle entre 0 et 5, --repetitions 1 au moins, --fils entre 2 et 100")

    import django

    django.setup()
    from django.core.management import call_command

    try:
        from django.conf import settings

        verifier_environnement(settings)
        call_command("migrate", verbosity=0)
        executer(options.echelle, options.repetitions, options.fils)
    except Refus as refus:
        print(f"\nREFUS : {refus}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
