"""Fabriques de données de test (100 % fictives) et outils communs aux tests de toutes les applications."""

import datetime as dt
import itertools
from unittest import mock

from django.test import TestCase

from core import timeutils
from core.middleware import SESSION_ACTIVITE, SESSION_CONNEXION_LE, SESSION_MFA
from core.models import (
    Activite,
    Adhesion,
    Agent,
    Ensemble,
    Formule,
    Inscription,
    Intervenant,
    Lieu,
    ModeleDroits,
    Participant,
    Seance,
)

_compteur = itertools.count(1)

# Mardi 10 novembre 2026, 9 h 40 (date du prototype), heure de Paris.
MAINTENANT = timeutils.aware(dt.datetime(2026, 11, 10, 9, 40))


def creer_agent(profil="agent", email=None, nom=None, **droits):
    n = next(_compteur)
    agent = Agent(email=email or f"agent{n}@exemple.fr", nom_complet=nom or f"Agent {n}")
    agent.appliquer_modele(ModeleDroits.objects.get(code=profil))
    for champ, valeur in droits.items():
        setattr(agent, champ, valeur)
    agent.set_password("Mot-de-passe-Solide-1")
    agent.save()
    return agent


def ensemble(nom="Maison des Aînés"):
    return Ensemble.objects.get(nom=nom)


def formule(nom="Formule 1"):
    return Formule.objects.get(nom=nom)


def creer_activite(nom=None, ens=None, formules=None, capacite=15, **extra):
    activite = Activite.objects.create(
        nom=nom or f"Activité {next(_compteur)}",
        ensemble=ens or ensemble(),
        capacite_defaut=capacite,
        **extra,
    )
    activite.formules.set(formules if formules is not None else Formule.objects.all())
    return activite


def creer_lieu(nom=None, sites=None):
    """Lieu rattaché aux sites donnés (par défaut : tous les sites)."""
    lieu = Lieu.objects.create(nom=nom or f"Salle {next(_compteur)}")
    lieu.sites.set(sites if sites is not None else Ensemble.objects.all())
    return lieu


def creer_intervenant(nom=None, exterieur=True, **extra):
    return Intervenant.objects.create(nom=nom or f"Intervenant {next(_compteur)}", exterieur=exterieur, **extra)


def creer_seance(activite=None, date=None, debut=(10, 0), fin=(11, 0), capacite=None, **extra):
    activite = activite or creer_activite()
    return Seance.objects.create(
        activite=activite,
        date=date or dt.date(2026, 11, 12),
        heure_debut=dt.time(*debut),
        heure_fin=dt.time(*fin),
        capacite=capacite or activite.capacite_defaut,
        lieu=extra.pop("lieu", None) or activite.lieu_defaut,
        intervenant=extra.pop("intervenant", None) or activite.intervenant_defaut,
        **extra,
    )


def creer_participant(nom=None, prenom=None, email="", telephone="", annee=2026, formules=("Formule 1",), **extra):
    n = next(_compteur)
    participant = Participant.objects.create(
        nom=nom or f"Nom{n}", prenom=prenom or f"Prénom{n}", email=email, telephone=telephone, **extra
    )
    if annee:
        adhesion = Adhesion.objects.create(participant=participant, annee=annee)
        adhesion.formules.set(Formule.objects.filter(nom__in=formules))
    return participant


def inscrire_direct(participant, seance, statut=Inscription.Statut.INSCRIT, **extra):
    """Inscription posée directement en base (sans les règles), pour préparer un test."""
    return Inscription.objects.create(participant=participant, seance=seance, statut=statut, **extra)


def jeton_de(participant):
    """Jeton du lien personnel actuel de la fiche (refabriqué : la base n'en garde que l'empreinte), ou None."""
    from core.services import lien_personnel

    return lien_personnel.jeton_de(Participant.objects.get(pk=participant.pk))


def lien_envoye(participant, derniere_seance=None):
    """Adresse du lien personnel telle qu'un e-mail la porte, citant des séances jusqu'au `derniere_seance` (par
    défaut aujourd'hui)."""
    from core.services import lien_personnel

    lien_personnel.pour_un_email(participant, derniere_seance or timeutils.today())
    return f"/annuler/{jeton_de(participant)}/"


def donner_lien_pointage(intervenant):
    """Donne un lien de pointage à l'intervenant (sel et empreinte en base) ; renvoie le jeton."""
    from core import jetons

    sel, empreinte = jetons.nouveau(jetons.POINTAGE)
    Intervenant.objects.filter(pk=intervenant.pk).update(pointage_sel=sel, pointage_empreinte=empreinte)
    intervenant.pointage_sel, intervenant.pointage_empreinte = sel, empreinte
    return jetons.jeton(sel, jetons.POINTAGE)


def corps_envoye(message):
    """Texte tel qu'il part (le lien personnel y est mis au moment de l'envoi)."""
    from core.services import emails

    return emails.corps_a_envoyer(message)


def ouvrir_lien(client, participant, derniere_seance=None, **extra):
    """Ouvre le lien personnel comme depuis l'e-mail : la session est ouverte, les pages sont à /annuler/."""
    adresse = lien_envoye(participant, derniere_seance)
    reponse = client.get(adresse, **extra)
    if reponse.status_code != 302:
        raise AssertionError(f"Le lien ne s'ouvre pas : {reponse.status_code}")
    return adresse


def connecter(client, agent):
    client.force_login(agent)
    session = client.session
    maintenant = int(timeutils.now().timestamp())
    session[SESSION_MFA] = True
    session[SESSION_CONNEXION_LE] = maintenant
    session[SESSION_ACTIVITE] = maintenant
    session.save()


class TestAvecHeure(TestCase):
    """Fige l'heure au mardi 10 novembre 2026, 9 h 40 (modifiable avec self.regler_heure)."""

    maintenant = MAINTENANT

    def setUp(self):
        super().setUp()
        self._patch = mock.patch("core.timeutils.now", side_effect=lambda: self.maintenant)
        self._patch.start()
        self.addCleanup(self._patch.stop)

    def regler_heure(self, annee, mois, jour, heure=9, minute=0):
        self.maintenant = timeutils.aware(dt.datetime(annee, mois, jour, heure, minute))
