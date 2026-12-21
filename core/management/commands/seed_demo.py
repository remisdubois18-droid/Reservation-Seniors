"""Données de démonstration 100 % fictives (section 13 des exigences).

Activités de l'exemple, une trentaine de participants inventés, formules « Formule 1 », « Formule 2 », « UTV »,
un mois de séances (trois semaines passées avec leurs pointages, une semaine et demie à venir) et des comptes de
démonstration. Un bandeau « Données de démonstration » s'affiche ensuite sur toutes les pages.

Refusée en production. Toutes les personnes sont inventées ; les adresses sont en @exemple.fr (domaine réservé).
"""

import datetime as dt
import random
import secrets
import unicodedata

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts import activation
from core import journal, timeutils
from core.feries import ferie
from core.journal import C
from core.models import (
    Activite,
    Adhesion,
    Agent,
    Ensemble,
    FeuillePointage,
    Formule,
    Inscription,
    Intervenant,
    Lieu,
    LignePointage,
    ModeleDroits,
    Parametres,
    Participant,
    Seance,
)

PARTICIPANTS = [
    ("Bernard", "Dupont"), ("Marie", "Colin"), ("Lucien", "Garnier"), ("Monique", "Leclerc"), ("Paul", "Petit"),
    ("Simone", "Robert"), ("Paul", "Martin"), ("Jacqueline", "Moreau"), ("André", "Lefèvre"), ("Colette", "Fournier"),
    ("Henri", "Mercier"), ("Josette", "Bonnet"), ("Gérard", "Faure"), ("Yvette", "Roux"), ("Marcel", "Vincent"),
    ("Odette", "Chevalier"), ("Ginette", "Perrin"), ("Roger", "Morel"), ("Denise", "Gauthier"), ("Jean", "Masson"),
    ("Lucienne", "Blanchard"), ("Michel", "Barbier"), ("Annie", "Renaud"), ("Claude", "Picard"), ("Evelyne", "Rousseau"),
    ("Philippe", "Girard"), ("Françoise", "Blanc"), ("Suzanne", "Arnaud"), ("Robert", "Brun"), ("Mireille", "Caron"),
    ("Daniel", "Fontaine"), ("Nicole", "Dumas"),
]

ADRESSES_SITES = {
    "Maison des Aînés": "12 rue des Tilleuls",
    "Université du Temps de Vivre": "3 place de la Mairie",
}
# nom, ensemble, lieu, intervenant (extérieur ?), capacité, pictogramme, couleur, description, formules,
# créneaux (jour de semaine 0 = lundi, début, fin)
ACTIVITES = [
    ("Gym douce", "Maison des Aînés", "Salle des Tilleuls", ("Sophie Lambert", True), 20, "a_gym", "vert",
     "Des exercices doux pour garder la forme, assis ou debout.", ["Formule 1", "Formule 2"],
     [(1, (9, 30), (10, 30)), (3, (9, 30), (10, 30))]),
    ("Atelier mémoire", "Maison des Aînés", "Salle 2", ("Claire Fabre", False), 15, "a_memo", "prune",
     "Des jeux et des exercices pour entretenir sa mémoire.", ["Formule 1", "Formule 2"],
     [(1, (10, 45), (11, 45))]),
    ("Atelier numérique", "Université du Temps de Vivre", "Salle informatique", ("Julien Rey", False), 10, "a_num",
     "bleu", "Apprendre à se servir d’une tablette ou d’un téléphone.", ["Formule 2", "UTV"],
     [(1, (14, 0), (15, 30)), (4, (10, 0), (11, 30))]),
    ("Marche santé", "Maison des Aînés", "Entrée du parc", ("Sophie Lambert", True), 25, "a_walk", "olive",
     "Une marche en groupe, à son rythme, accompagnée.", ["Formule 1", "Formule 2", "UTV"],
     [(0, (9, 30), (11, 0))]),
    ("Atelier nutrition", "Université du Temps de Vivre", "Salle 3", ("Anne Vidal", True), 12, "a_food", "ocre",
     "Des conseils simples pour bien manger au quotidien.", ["UTV"],
     [(0, (14, 0), (15, 30))]),
    ("Conférence Bien vieillir", "Université du Temps de Vivre", "Auditorium", ("Olivier Duval", True), 80, "a_conf",
     "brique", "Une conférence ouverte à tous, suivie d’un temps d’échange.", ["Formule 1", "Formule 2", "UTV"],
     [(2, (16, 0), (17, 30))]),
]

COMPTES = [
    ("admin@exemple.fr", "Hélène Administratrice", "administrateur"),
    ("agent@exemple.fr", "Claire Fabre", "agent"),
    ("animateur@exemple.fr", "Julien Rey", "animateur"),
]
MOT_DE_PASSE_DEMO = "Demo-Seniors-2026!"


class Command(BaseCommand):
    help = "Charge des données de démonstration 100 % fictives (refusé en production)."

    def add_arguments(self, parser):
        parser.add_argument("--vider", action="store_true", help="Efface d'abord les activités et les participants.")

    def handle(self, *args, **options):
        if settings.SENIORS_ENV == "production":
            raise CommandError("Refusé : données de démonstration interdites en production.")
        if Participant.objects.exists() and not options["vider"]:
            raise CommandError("Des participants existent déjà. Relancez avec --vider pour tout remplacer.")
        with transaction.atomic():
            if options["vider"]:
                self.vider()
            self.charger()
        self.stdout.write(self.style.SUCCESS("Données de démonstration chargées."))
        self.stdout.write(f"Comptes de démonstration (mot de passe : {MOT_DE_PASSE_DEMO}) :")
        for email, nom, profil in COMPTES:
            self.stdout.write(f"  {email:28} {nom} ({profil})")
        self.stdout.write("Avant la première connexion d'un compte, ouvrez son lien d'activation de la double "
                          "authentification (3 jours, dans le navigateur où vous vous connecterez) :")
        for email, _nom, _profil in COMPTES:
            agent = Agent.objects.get(email=email)
            if not agent.a_double_authentification:
                activation.ouvrir(agent)
                self.stdout.write(f"  {email:28} {activation.lien(agent)}")

    def vider(self):
        Seance.objects.all().delete()
        Participant.objects.all().delete()
        Activite.objects.all().delete()
        Intervenant.objects.all().delete()
        Lieu.objects.all().delete()

    def charger(self):
        hasard = random.Random(2026)  # noqa: S311 — données fictives reproductibles
        aujourd_hui = timeutils.today()
        annee = aujourd_hui.year

        agents = {}
        for email, nom, profil in COMPTES:
            agent = Agent.objects.filter(email=email).first() or Agent(email=email, nom_complet=nom)
            agent.appliquer_modele(ModeleDroits.objects.get(code=profil))
            agent.set_password(MOT_DE_PASSE_DEMO)
            agent.save()
            agents[profil] = agent

        for nom_site, adresse in ADRESSES_SITES.items():  # adresses fictives
            Ensemble.objects.filter(nom=nom_site).update(adresse=adresse)
        intervenants, lieux, activites = {}, {}, []
        for nom, ens, lieu, (interv, ext), cap, picto, couleur, desc, formules, creneaux in ACTIVITES:
            lieux.setdefault(lieu, Lieu.objects.get_or_create(nom=lieu)[0])
            lieux[lieu].sites.add(Ensemble.objects.get(nom=ens))
            if interv not in intervenants:
                intervenants[interv] = Intervenant.objects.create(nom=interv, exterieur=ext)
            activite = Activite.objects.create(
                nom=nom, ensemble=Ensemble.objects.get(nom=ens), description=desc, lieu_defaut=lieux[lieu],
                intervenant_defaut=intervenants[interv], capacite_defaut=cap, pictogramme=picto, couleur=couleur,
            )
            activite.formules.set(Formule.objects.filter(nom__in=formules))
            activites.append((activite, creneaux))
            if ext:  # intervenant extérieur : lien de pointage pour ses activités, valable jusqu'au 31 décembre
                intervenant = intervenants[interv]
                intervenant.activites_pointees.add(activite)
                if not intervenant.jeton_pointage:
                    simple = unicodedata.normalize("NFKD", interv).encode("ascii", "ignore").decode()
                    intervenant.email = f"{simple.lower().replace(' ', '.')}@exemple.fr"
                    intervenant.jeton_pointage = secrets.token_urlsafe(32)
                    intervenant.lien_valable_jusqu_au = timeutils.fin_annee(annee)
                    intervenant.lien_envoye_le = timeutils.now()
                    intervenant.save()

        participants = []
        for i, (prenom, nom) in enumerate(PARTICIPANTS, start=1):
            avec_email = i % 4 != 0  # une personne sur quatre sans e-mail
            participant = Participant.objects.create(
                prenom=prenom, nom=nom,
                email=f"{_simplifier(prenom)}.{_simplifier(nom)}@exemple.fr" if avec_email else "",
                telephone=f"06 00 00 {i:02d} {(i * 37) % 100:02d}",
            )
            adhesion = Adhesion.objects.create(participant=participant, annee=annee)
            formules = ["UTV"] if i % 3 == 0 else (["Formule 1"] if i % 2 else ["Formule 2", "UTV"])
            adhesion.formules.set(Formule.objects.filter(nom__in=formules))
            participants.append((participant, set(formules)))

        lundi = timeutils.lundi_de(aujourd_hui) - dt.timedelta(weeks=3)
        fin = timeutils.lundi_de(aujourd_hui) + dt.timedelta(days=11)
        jour = lundi
        while jour <= fin:
            if not ferie(jour):
                for activite, creneaux in activites:
                    for jour_semaine, debut, fin_h in creneaux:
                        if jour.weekday() == jour_semaine:
                            self.creer_seance(activite, jour, debut, fin_h, participants, hasard, agents["agent"])
            jour += dt.timedelta(days=1)

        parametres = Parametres.charger()
        parametres.donnees_demo = True
        parametres.save()
        journal.noter(None, C.SYSTEME, "seed_demo", "Données de démonstration chargées")

    def creer_seance(self, activite, jour, debut, fin_h, participants, hasard, agent):
        seance = Seance.objects.create(
            activite=activite, date=jour, heure_debut=dt.time(*debut), heure_fin=dt.time(*fin_h),
            capacite=activite.capacite_defaut, lieu=activite.lieu_defaut, intervenant=activite.intervenant_defaut,
            cree_par=agent,
        )
        autorisees = set(activite.formules.values_list("nom", flat=True))
        eligibles = [p for p, formules in participants if formules & autorisees]
        hasard.shuffle(eligibles)
        taux = hasard.uniform(0.6, 1.15)
        nombre = min(len(eligibles), round(seance.capacite * taux))
        inscrits = eligibles[: min(nombre, seance.capacite)]
        attente = eligibles[seance.capacite : nombre] if nombre > seance.capacite else []
        lignes = []
        for participant in inscrits:
            # rappel_le rempli : aucun rappel automatique vers les adresses fictives de la démonstration.
            inscription = Inscription.objects.create(
                participant=participant, seance=seance, statut=Inscription.Statut.INSCRIT, cree_par=agent,
                rappel_le=timeutils.now(),
            )
            lignes.append(inscription)
        for position, participant in enumerate(attente, start=1):
            Inscription.objects.create(
                participant=participant, seance=seance, statut=Inscription.Statut.EN_ATTENTE, position=position,
                attente_depuis=timeutils.now(), cree_par=agent,
            )
        if seance.est_passee():
            feuille = FeuillePointage.objects.create(seance=seance, valide_le=seance.fin, valide_par=agent)
            LignePointage.objects.bulk_create(
                LignePointage(feuille=feuille, participant=i.participant, inscription=i, present=hasard.random() > 0.12,
                              ordre=n)
                for n, i in enumerate(lignes)
            )
            Inscription.objects.filter(seance=seance, statut=Inscription.Statut.EN_ATTENTE).delete()


def _simplifier(texte):
    return "".join(c for c in unicodedata.normalize("NFD", texte) if c.isalpha() and ord(c) < 128).lower()
