"""Capture les écrans d'Activités Seniors (données de démonstration) pour l'aperçu navigable.

Lancé par outils/apercu/fabriquer.sh (base séparée « seniors_apercu », données de démonstration).
Parcourt, pour chaque profil de démonstration, les pages reliées entre elles (requêtes GET), avec des
plafonds par type de page, et enregistre le HTML rendu par Django. Pour l'administratrice, ajoute des « états après
une action » (récapitulatifs, séance annulée…), obtenus par des envois préparés dans des transactions annulées :
les données de démonstration ne changent pas.
"""

import json
import os
import re
import sys
from collections import deque
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

sys.path.insert(0, os.getcwd())
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "seniors.settings")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.db import transaction  # noqa: E402
from django.test import Client  # noqa: E402

from core import jetons, timeutils  # noqa: E402
from core.middleware import SESSION_ACTIVITE, SESSION_CONNEXION_LE, SESSION_MFA  # noqa: E402
from core.models import (  # noqa: E402
    Activite,
    Agent,
    Formule,
    Inscription,
    Intervenant,
    ModeleDroits,
    Parametres,
    Participant,
    Seance,
)
from core.services import inscriptions as regles  # noqa: E402

settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"  # aucun e-mail écrit pendant la capture
import datetime as dt  # noqa: E402

# Horloge figée (APERCU_HEURE=HH:MM, heure de Paris) au jeudi de la semaine en cours : la séance du matin est en
# cours et les exemples préparés (retrait tardif de la séance du lendemain…) ne dépendent pas du jour de la capture.
if os.environ.get("APERCU_HEURE"):
    _h, _m = (int(x) for x in os.environ["APERCU_HEURE"].split(":"))
    _jeudi = timeutils.lundi_de(timeutils.today()) + dt.timedelta(days=3)
    _instant = timeutils.aware(dt.datetime.combine(_jeudi, dt.time(_h, _m)))
    timeutils.now = lambda: _instant


class Annuler(Exception):
    pass

PROFILS = [
    ("administrateur", "admin@exemple.fr", "Hélène Administratrice — administratrice"),
    ("agent", "agent@exemple.fr", "Claire Fabre — agent d'accueil"),
    ("animateur", "animateur@exemple.fr", "Julien Rey — animateur"),
]
DEPARTS = [
    "/accueil/", "/activites/", "/participants/", "/statistiques/", "/administration/", "/mon-compte/",
    "/participants/absences-repetees/", "/participants/renouvellement/", "/participants/a-contacter/",
    "/participants/nouvelle-fiche/", "/activites/nouvelle-seance/", "/accueil/ecarts-hors-connexion/",
    "/accueil/hors-connexion/", "/n-existe-pas/",
]
# (motif, plafond) : nombre de pages différentes gardées par motif (la première partie de l'adresse sert de clé).
PLAFONDS = [
    (r"^/participants/fiche/[0-9a-f-]+/$", 45),
    (r"^/participants/fiche/[0-9a-f-]+/\w+/$", 12),
    (r"^/participants/absences-repetees/[0-9a-f-]+/$", 4),
    (r"^/activites/seance/[0-9a-f-]+/$", 45),
    (r"^/activites/seance/[0-9a-f-]+/(modifier|annuler|inscrire)/$", 12),
    (r"^/activites/seance/([0-9a-f-]+)/inscrire/[0-9a-f-]+/$", 4),
    (r"^/activites/inscription/", 20),
    (r"^/activites/nouvelle-seance/[0-9a-f-]+/$", 3),
    (r"^/activites/seances-repetees/", 2),
    (r"^/accueil/pointage/[0-9a-f-]+/$", 40),
    (r"^/accueil/pointage/[0-9a-f-]+/ajouter/$", 6),
    (r"^/administration/donnees-personnelles/", 14),
    (r"^/administration/collegues/[0-9a-f-]+/\w+/$", 12),
    (r"^/administration/activites/[0-9a-f-]+/$", 4),
    (r"^/administration/listes/\w+/[0-9a-f-]+/$", 6),
    (r"^/administration/e-mails/[\w-]+/$", 8),
    (r"^/administration/intervenants/[0-9a-f-]+/$", 8),
    (r"^/administration/listes/(lieux|sites)/[0-9a-f-]+/$", 12),
    (r"^/administration/profils/\w+/$", 6),
]
PLAFOND_REQUETES = {"/accueil/": 20, "/activites/": 9, "/administration/journal/": 3, "/statistiques/": 8,
                    "/participants/nouvelle-fiche/": 6}
EXCLUS = re.compile(r"^/(static/|connexion/deconnexion|apercu/|statistiques/export|sw\.js|manifest|sante|"
                    r"accueil/hors-connexion/(donnees|jeton|envoyer))")
TOTAL_MAX = 600


class Liens(HTMLParser):
    def __init__(self):
        super().__init__()
        self.liens = []
        self.titre = ""
        self._dans_titre = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            self.liens.append(a["href"])
        if tag == "title":
            self._dans_titre = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._dans_titre = False

    def handle_data(self, data):
        if self._dans_titre:
            self.titre += data


def normaliser(adresse, base):
    absolue = urljoin("http://localhost" + base, adresse)
    morceaux = urlsplit(absolue)
    if morceaux.hostname not in ("localhost", None) or morceaux.scheme not in ("http", "https"):
        return None
    chemin = morceaux.path + (("?" + morceaux.query) if morceaux.query else "")
    return chemin


def accepte(chemin, compteurs):
    sans_requete, _, requete = chemin.partition("?")
    if EXCLUS.match(sans_requete):
        return False
    if requete:
        cle = "?" + sans_requete
        plafond = PLAFOND_REQUETES.get(sans_requete, 4)
        if compteurs.get(cle, 0) >= plafond:
            return False
        compteurs[cle] = compteurs.get(cle, 0) + 1
        return True
    for motif, plafond in PLAFONDS:
        m = re.match(motif, sans_requete)
        if m:
            cle = motif + "".join(m.groups())  # un groupe capturé = un plafond par objet (par séance…)
            if compteurs.get(cle, 0) >= plafond:
                return False
            compteurs[cle] = compteurs.get(cle, 0) + 1
            return True
    return True


def client_connecte(email):
    client = Client(HTTP_HOST="localhost")
    agent = Agent.objects.get(email=email)
    client.force_login(agent)
    session = client.session
    maintenant = int(timeutils.now().timestamp())
    session[SESSION_MFA] = True
    session[SESSION_CONNEXION_LE] = maintenant
    session[SESSION_ACTIVITE] = maintenant
    session.save()
    return client


def parcourir(client, departs, total_max=TOTAL_MAX):
    pages, vus, compteurs = {}, set(), {}
    file = deque()
    for d in departs:
        if d not in vus:
            vus.add(d)
            file.append(d)
    while file and len(pages) < total_max:
        chemin = file.popleft()
        reponse = client.get(chemin)
        statut = reponse.status_code
        type_ = reponse.get("Content-Type", "")
        entree = {"statut": statut}
        if statut in (301, 302):
            cible = normaliser(reponse["Location"], chemin)
            entree["redirection"] = cible
            if cible and cible not in vus and accepte(cible, compteurs):
                vus.add(cible)
                file.append(cible)
        elif "text/html" in type_:
            html = reponse.content.decode()
            analyse = Liens()
            analyse.feed(html)
            entree["titre"] = analyse.titre.replace(" · Activités Seniors", "").strip()
            entree["html"] = html
            for lien in analyse.liens:
                cible = normaliser(lien, chemin)
                if cible and cible not in vus and accepte(cible, compteurs):
                    vus.add(cible)
                    file.append(cible)
        else:
            entree["fichier"] = type_
        pages[chemin] = entree
    return pages


# --- États après une action ----------------------------------------------------------------------------------
JOURNAL = []


def garder(pages, cle, reponse, etat=None, post=None, confirme=False, champs=()):
    html = reponse.content.decode()
    analyse = Liens()
    analyse.feed(html)
    pages[cle] = {"statut": reponse.status_code, "html": html,
                  "titre": analyse.titre.replace(" · Activités Seniors", "").strip()}
    if etat:
        pages[cle]["etat"] = etat
    if post:
        pages[cle]["post"] = post
        pages[cle]["confirme"] = confirme
        pages[cle]["champs"] = sorted(champs)
    return html


def cle_etat(pages, adresse, nom):
    # Adresse nouvelle (récapitulatif rendu à l'adresse du formulaire déjà capturé…) : suffixe « apercu=nom ».
    return adresse if adresse not in pages else adresse + ("&" if "?" in adresse else "?") + "apercu=" + nom


def etat(client, pages, nom, libelle, post=None, donnees=None, suivre=False, lire=None, attendu=None):
    """Envoie un formulaire préparé et/ou lit des pages, garde les rendus, puis annule tout en base."""
    textes = []
    try:
        with transaction.atomic():
            if post:
                chemin = post()
                envoi = donnees() if donnees else {}
                r = client.post(chemin, envoi, follow=suivre)
                q = r.request.get("QUERY_STRING", "")
                final = r.request["PATH_INFO"] + ("?" + q if q else "")
                champs = [k for k, v in envoi.items() if v not in ("", None, [])]
                textes.append(garder(pages, cle_etat(pages, final, nom), r, libelle, chemin, "confirme" in envoi, champs))
            for adresse in (lire() if lire else []):
                textes.append(garder(pages, cle_etat(pages, adresse, nom), client.get(adresse), libelle))
            raise Annuler
    except Annuler:
        pass
    except Exception as erreur:  # noqa: BLE001
        JOURNAL.append(f"ÉCHEC {nom} : {erreur!r}")
        return
    ok = attendu is None or any(attendu in t for t in textes)
    JOURNAL.append(f"{'ok   ' if ok else 'MANQUE'} {nom}" + ("" if ok else f" (texte attendu : {attendu})"))


def lundi():
    return timeutils.lundi_de(timeutils.today())


def seance(activite, decalage):
    return Seance.objects.get(activite__nom=activite, date=lundi() + dt.timedelta(days=decalage))


def personne(prenom, nom):
    return Participant.objects.get(prenom=prenom, nom=nom)


def ajouter_etats(client, pages):
    num6 = lambda: seance("Atelier numérique", 4)  # noqa: E731
    blanchard = lambda: personne("Lucienne", "Blanchard")  # noqa: E731
    girard = lambda: personne("Philippe", "Girard")  # noqa: E731
    inscrire_blanchard = lambda: f"/activites/seance/{num6().uuid}/inscrire/{blanchard().uuid}/"  # noqa: E731
    etat(client, pages, "recapitulatif-chaque-semaine", "Récapitulatif « Inscrire chaque semaine »",
         inscrire_blanchard, lambda: {"chaque_semaine": "on", "jusqu_au": ""}, attendu="Blanchard")
    etat(client, pages, "serie-enregistree", "Inscription chaque semaine enregistrée",
         inscrire_blanchard, lambda: {"chaque_semaine": "on", "jusqu_au": "", "confirme": "1"}, suivre=True,
         lire=lambda: [f"/activites/inscription/{Inscription.objects.get(participant=blanchard(), seance=num6()).uuid}/retirer/",
                       f"/participants/fiche/{blanchard().uuid}/"], attendu="toutes les séances suivantes")
    etat(client, pages, "inscription-liste-attente", "Inscription placée sur la liste d'attente",
         inscrire_blanchard, suivre=True)
    etat(client, pages, "inscription-faite", "Inscription faite",
         lambda: f"/activites/seance/{seance('Atelier numérique', 11).uuid}/inscrire/{blanchard().uuid}/", suivre=True)

    memoire = lambda: seance("Atelier mémoire", 8)  # noqa: E731
    etat(client, pages, "seance-annulee", "Séance annulée (inscrits sans e-mail à contacter)",
         lambda: f"/activites/seance/{memoire().uuid}/annuler/", lambda: {"motif": "Salle indisponible"}, suivre=True,
         lire=lambda: [f"/activites/seance/{memoire().uuid}/", f"/activites/seance/{memoire().uuid}/?onglet=seance",
                       f"/accueil/?jour={memoire().date}", "/accueil/", "/participants/a-contacter/", "/administration/"],
         attendu="Salle indisponible")

    barbier = lambda: personne("Michel", "Barbier")  # noqa: E731
    etat(client, pages, "inscription-a-confirmer", "Inscription « à confirmer » (absences répétées)",
         lambda: f"/activites/seance/{num6().uuid}/inscrire/{barbier().uuid}/", suivre=True,
         lire=lambda: [f"/participants/absences-repetees/{barbier().uuid}/", f"/participants/fiche/{barbier().uuid}/"],
         attendu="confirmer")

    # Retrait tardif (moins de 24 h avant la séance de demain) : le premier inscrit de la séance.
    retrait = lambda: f"/activites/inscription/{num6().inscriptions.filter(statut=Inscription.Statut.INSCRIT).order_by('cree_le').first().uuid}/retirer/"  # noqa: E731
    etat(client, pages, "retrait-tardif", "Retrait tardif non justifié (la liste d'attente avance)",
         retrait, lambda: {"justification": "non", "motif": ""}, suivre=True,
         lire=lambda: [f"/activites/seance/{num6().uuid}/?onglet=attente"],
         attendu="retiré")
    etat(client, pages, "retrait-sans-choix", "Retrait tardif sans choix « Justifié / Non justifié »",
         retrait, lambda: {}, attendu="Justifié")

    def annulation_par_lien():
        from core.services import annulation

        inscription = num6().inscriptions.filter(statut=Inscription.Statut.INSCRIT).order_by("cree_le").first()
        annulation.annuler(inscription.participant, inscription)
        return ["/accueil/", "/participants/absences-repetees/", f"/participants/fiche/{inscription.participant.uuid}/"]
    etat(client, pages, "annulation-a-qualifier", "Annulation tardive faite avec le lien de l'e-mail (à qualifier)",
         lire=annulation_par_lien, attendu="à qualifier")

    gym = lambda: seance("Gym douce", 3)  # noqa: E731

    def pointage():
        premier = gym().inscriptions.filter(statut=Inscription.Statut.INSCRIT).select_related("participant").first()
        return {f"etat-{premier.participant.uuid}": "absent", "confirme": "1"}
    etat(client, pages, "pointage-valide", "Pointage validé",
         lambda: f"/accueil/pointage/{gym().uuid}/", pointage, suivre=True, attendu="Pointage")

    numerique = lambda: Activite.objects.get(nom="Atelier numérique")  # noqa: E731

    def repetees(**extra):
        a = numerique()
        return {"premier_jour": (lundi() + dt.timedelta(days=18)).isoformat(),
                "dernier_jour": f"{timeutils.today().year}-12-31", "heure_debut": "10:00", "heure_fin": "11:30",
                "lieu": a.lieu_defaut_id or "", "intervenant": a.intervenant_defaut_id or "", "capacite": "10",
                "sauter_feries": "on", **extra}
    etat(client, pages, "recapitulatif-seances-repetees", "Récapitulatif des séances répétées",
         lambda: f"/activites/seances-repetees/{numerique().uuid}/", repetees, attendu="Noël")
    etat(client, pages, "seances-creees", "Séances répétées créées",
         lambda: f"/activites/seances-repetees/{numerique().uuid}/", lambda: repetees(confirme="1"), suivre=True)

    marche = lambda: seance("Marche santé", 7)  # noqa: E731

    def modification(**extra):
        s = marche()
        return {"heure_debut": "10:00", "heure_fin": "11:30", "lieu": s.lieu_id or "", "intervenant": s.intervenant_id or "",
                "capacite": s.capacite, **extra}
    etat(client, pages, "recapitulatif-modification", "Récapitulatif de modification d'une séance",
         lambda: f"/activites/seance/{marche().uuid}/modifier/", modification, attendu="10h00")
    etat(client, pages, "seance-modifiee", "Séance modifiée (inscrits prévenus)",
         lambda: f"/activites/seance/{marche().uuid}/modifier/", lambda: modification(confirme="1"), suivre=True,
         lire=lambda: ["/participants/a-contacter/"])

    def ecart():
        s = Seance.objects.filter(feuille__isnull=False, activite__nom="Gym douce").order_by("-date").first()
        lignes = list(s.feuille.lignes.select_related("participant"))
        presences = {str(ligne.participant.uuid): (not ligne.present) if n < 2 else ligne.present
                     for n, ligne in enumerate(lignes)}
        r = client.post("/accueil/hors-connexion/envoyer/", json.dumps(
            {"id_client": "apercu-ecart-0001", "seance": str(s.uuid), "presences": presences,
             "valide_le": s.debut.isoformat()}), content_type="application/json")
        return [r.json()["ecart"], "/accueil/ecarts-hors-connexion/", "/administration/"]
    etat(client, pages, "ecart-hors-connexion", "Écart de pointage hors connexion à régler", lire=ecart, attendu="version")

    def collegue(**extra):
        return {"nom_complet": "Marc Durand", "email": "marc.durand@exemple.fr",
                "profil": ModeleDroits.objects.get(code="agent").pk, "mode_connexion": "local", **extra}
    etat(client, pages, "recapitulatif-collegue", "Récapitulatif « Ajouter un collègue »",
         lambda: "/administration/collegues/ajouter/", collegue, attendu="Marc Durand")
    etat(client, pages, "collegue-cree", "Collègue ajouté (lien d'accès envoyé)",
         lambda: "/administration/collegues/ajouter/", lambda: collegue(confirme="1"), attendu="Marc Durand")
    sophie = Intervenant.objects.filter(nom="Sophie Lambert").first()
    if sophie:
        etat(client, pages, "lien-pointage-envoye", "Lien de pointage envoyé à une intervenante extérieure",
             lambda: f"/administration/intervenants/{sophie.uuid}/", lambda: {"action": "envoyer_lien"}, suivre=True,
             attendu="Lien de pointage envoyé")

    def rapide():
        Parametres.objects.filter(pk=1).update(creation_rapide_pointage=True)
        # La séance du jour (commencée) est complète : deux places de plus pour montrer l'ajout possible.
        Seance.objects.filter(pk=gym().pk).update(capacite=gym().capacite + 2)
        return [f"/accueil/pointage/{gym().uuid}/ajouter/"]
    etat(client, pages, "creation-rapide-active", "Ajout sur place avec création rapide de fiche (paramètre activé)",
         lire=rapide, attendu="création rapide")

    def conflit():
        a = Activite.objects.get(nom="Atelier mémoire")
        jour = lundi() + dt.timedelta(days=7)
        client.post(f"/activites/nouvelle-seance/{a.uuid}/", {
            "date": jour.isoformat(), "heure_debut": "10:00", "heure_fin": "11:00", "lieu": a.lieu_defaut_id or "",
            "intervenant": a.intervenant_defaut_id or "", "capacite": "15"})
        s = Seance.objects.get(activite=a, date=jour, heure_debut=dt.time(10, 0))
        return [f"/activites/seance/{s.uuid}/inscrire/{girard().uuid}/"]
    etat(client, pages, "conflit-horaire", "Refus pour conflit d'horaire", lire=conflit, attendu="même créneau")

    f1 = lambda: Formule.objects.get(nom="Formule 1").pk  # noqa: E731
    etat(client, pages, "fiche-incomplete", "Fiche sans formule (message d'erreur)",
         lambda: "/participants/nouvelle-fiche/", lambda: {"nom": "Durand", "prenom": "Marc"}, attendu="formule")
    etat(client, pages, "homonyme", "Fiche homonyme à confirmer",
         lambda: "/participants/nouvelle-fiche/", lambda: {"nom": "Dupont", "prenom": "Bernard", "formules": [f1()]},
         attendu="Dupont")

    def desactivee():
        v = personne("Marcel", "Vincent")
        for i in v.inscriptions.exclude(statut=Inscription.Statut.RETIRE).filter(seance__date__gt=timeutils.today()):
            regles.retirer(None, i, justifie=True, motif="Adhésion non renouvelée")
        Participant.objects.filter(pk=v.pk).update(actif=False, desactive_le=timeutils.now())
        return ["/participants/?vue=desactivees", f"/participants/fiche/{v.uuid}/"]
    etat(client, pages, "fiche-desactivee", "Fiche désactivée (lecture seule)", lire=desactivee,
         attendu="Désactivée")

    # Renouvellement : ouvert à partir du 15 décembre (horloge avancée au 16 décembre, nouvelle session).
    avant = timeutils.now
    seize = timeutils.aware(dt.datetime(timeutils.today().year, 12, 16, 10, 15))
    timeutils.now = lambda: seize
    try:
        c = client_connecte("admin@exemple.fr")
        arnaud = personne("Suzanne", "Arnaud")
        etat(c, pages, "renouvellement-ouvert", "Renouvellement ouvert (à partir du 15 décembre)",
             lire=lambda: ["/participants/renouvellement/", f"/participants/fiche/{arnaud.uuid}/",
                           f"/participants/fiche/{arnaud.uuid}/renouveler/"], attendu="enouveler")
        tous = [str(u) for u in Participant.objects.filter(actif=True).order_by("nom").values_list("uuid", flat=True)]
        etat(c, pages, "recapitulatif-renouvellement", "Récapitulatif du renouvellement",
             lambda: "/participants/renouvellement/", lambda: {"renouveler": tous[:-3]})
    finally:
        timeutils.now = avant


def etats_connexion(pages):
    from django.contrib.auth.tokens import default_token_generator

    from accounts import activation as activation_par_lien
    from accounts import services as comptes_services
    from accounts import totp
    from core.middleware import SESSION_EXPIREE

    anonyme = Client(HTTP_HOST="localhost")
    try:
        with transaction.atomic():
            claire = Agent.objects.get(email="agent@exemple.fr")

            def etape():
                c = Client(HTTP_HOST="localhost")
                s = c.session
                s[comptes_services.SESSION_AGENT] = claire.pk
                s[comptes_services.SESSION_DEBUT] = int(timeutils.now().timestamp())
                s[comptes_services.SESSION_VERSION_ATTENTE] = claire.version_session
                s.save()
                return c
            garder(pages, "/connexion/activation/?apercu=lien-requis", etape().get("/connexion/activation/"),
                   "Première connexion : ouvrir d’abord le lien reçu par e-mail")
            activation_par_lien.ouvrir(claire)
            avec_lien = etape()
            avec_lien.get(re.sub(r"^https?://[^/]+", "", activation_par_lien.lien(claire)))
            garder(pages, "/connexion/activation/", avec_lien.get("/connexion/activation/"), "Première connexion : activation de la double authentification")
            lien = f"/connexion/mot-de-passe/{claire.uuid}/{default_token_generator.make_token(claire)}/"
            garder(pages, lien, anonyme.get(lien), "Choisir son mot de passe (lien reçu par e-mail)")
            garder(pages, "/connexion/mot-de-passe-oublie/?apercu=lien-envoye",
                   anonyme.post("/connexion/mot-de-passe-oublie/", {"email": "agent@exemple.fr"}), "Lien envoyé",
                   "/connexion/mot-de-passe-oublie/", False, ["email"])
            garder(pages, "/connexion/?apercu=refus",
                   anonyme.post("/connexion/", {"email": "agent@exemple.fr", "mot_de_passe": "faux"}),
                   "Mot de passe incorrect")
            comptes_services.activer_double_authentification(claire, totp.generate_secret())
            garder(pages, "/connexion/code/", etape().get("/connexion/code/"), "Saisie du code à 6 chiffres")
            c = Client(HTTP_HOST="localhost")
            s = c.session
            s[SESSION_EXPIREE] = True
            s.save()
            garder(pages, "/connexion/?apercu=session-expiree", c.get("/connexion/"), "Déconnexion après inactivité")
            raise Annuler
    except Annuler:
        pass
    except Exception as erreur:  # noqa: BLE001
        JOURNAL.append(f"ÉCHEC connexion : {erreur!r}")


PAGE_EMAIL = """{% extends "participants/annulation/_base.html" %}
{% block titre %}{{ titre }}{% endblock %}
{% block contenu %}
<div class="notice p mb20">{% ic 'info' %}<div class="grow">Aperçu : exemple d’e-mail reçu par la personne (texte réglable dans
Administration → Choisir les e-mails envoyés aux participants). Le lien ouvre sa page personnelle.</div></div>
<div class="card pad-lg"><p class="muted small">À : {{ email.destinataire }}{% if email.copie %} · Copie : {{ email.copie }}{% endif %}</p>
<h1 class="h2 mb16">{{ email.sujet }}</h1><p class="lead">{{ corps }}</p></div>
{% endblock %}"""


def pages_participant():
    """Ce que voit une participante : e-mails reçus (exemples) et sa page personnelle d'annulation."""
    from django.template import engines
    from django.test import RequestFactory
    from django.utils.html import escape
    from django.utils.safestring import mark_safe

    from core.models import EmailEnFile, ModeleEmail
    from core.services import emails

    pages = {}
    anonyme = Client(HTTP_HOST="localhost")
    gabarit = engines["django"].from_string(PAGE_EMAIL)
    try:
        with transaction.atomic():
            inscription = (
                Inscription.objects.filter(statut=Inscription.Statut.INSCRIT, seance__date__gt=timeutils.today(),
                                           participant__actif=True)
                .exclude(participant__email="").select_related("participant", "seance__activite")
                .order_by("seance__date", "seance__heure_debut").first()
            )
            personne_ = inscription.participant
            exemples = [
                ("confirmation", "E-mail de confirmation d’inscription",
                 lambda: emails.confirmer_inscriptions(personne_, [inscription])),
                ("rappel", "E-mail de rappel avant la séance",
                 lambda: emails.mettre_en_file(personne_, inscription.seance, ModeleEmail.Code.RAPPEL_SEANCE)),
            ]
            for nom, titre, creer in exemples:
                EmailEnFile.objects.filter(participant=personne_).delete()
                email = creer()
                lien = emails.lien_annulation(personne_)
                chemin = lien.removeprefix(settings.SENIORS_SITE_URL)
                corps = escape(emails.corps_a_envoyer(email)).replace(
                    escape(lien), f'<a class="lien" href="{chemin}">{escape(lien)}</a>')
                html = gabarit.render({"email": email, "titre": titre, "corps": mark_safe(corps.replace("\n", "<br>")),
                                       "service": Parametres.charger().nom_service},
                                      RequestFactory().get("/", HTTP_HOST="localhost"))
                pages[f"/apercu/e-mails/{nom}/"] = {"statut": 200, "html": html, "titre": titre}
            # Le lien des e-mails ouvre la session, puis la page s'affiche à une adresse sans jeton.
            anonyme.get(emails.lien_annulation(personne_).removeprefix(settings.SENIORS_SITE_URL))
            adresse = "/annuler/"
            pages.update(parcourir(anonyme, [adresse], 4))
            envoi = {"inscription": str(inscription.uuid), "personne": str(personne_.uuid)}
            garder(pages, f"{adresse}?confirmer={inscription.uuid}", anonyme.get(f"{adresse}?confirmer={inscription.uuid}"),
                   "Confirmer l’annulation")
            r = anonyme.post(adresse, {**envoi, "confirme": "1"}, follow=True)
            garder(pages, cle_etat(pages, adresse + f"?annulee={inscription.uuid}", "annulee"), r,
                   "Venue annulée (la place est proposée à la liste d’attente)", adresse, True, [*envoi, "confirme"])
            garder(pages, "/annuler/lien-perime/", anonyme.get("/annuler/" + "x" * 43 + "/"), "Lien plus valable")
            raise Annuler
    except Annuler:
        pass
    except Exception as erreur:  # noqa: BLE001
        JOURNAL.append(f"ÉCHEC participant : {erreur!r}")
    return pages


def pages_intervenant():
    """Ce que voit une intervenante extérieure avec son lien de pointage (sans compte) : ses séances du jour, le
    pointage d'une séance commencée, la confirmation et le pointage enregistré."""
    pages = {}
    anonyme = Client(HTTP_HOST="localhost")
    try:
        with transaction.atomic():
            sophie = Intervenant.objects.get(nom="Sophie Lambert")
            adresse = f"/pointage/{jetons.jeton(sophie.pointage_sel, jetons.POINTAGE)}/"
            pages.update(parcourir(anonyme, [adresse], 6))
            seance_ = next(s for s in Seance.objects.filter(
                date=timeutils.today(), activite__in=sophie.activites_pointees.all()).order_by("heure_debut")
                if s.est_commencee() and not hasattr(s, "feuille"))
            page = f"{adresse}{seance_.uuid}/"
            inscrits = list(seance_.inscriptions.filter(statut=Inscription.Statut.INSCRIT).select_related("participant"))
            envoi = {f"etat-{i.participant.uuid}": ("absent" if n == 0 else "present") for n, i in enumerate(inscrits)}
            garder(pages, cle_etat(pages, page, "confirmer"), anonyme.post(page, envoi), "Confirmer le pointage",
                   page, False, envoi)
            r = anonyme.post(page, {**envoi, "confirme": "1"}, follow=True)
            garder(pages, cle_etat(pages, page, "enregistre"), r, "Pointage enregistré", page, True,
                   [*envoi, "confirme"])
            garder(pages, "/pointage/lien-perime/", anonyme.get("/pointage/" + "x" * 43 + "/"), "Lien plus valable")
            raise Annuler
    except Annuler:
        pass
    except Exception as erreur:  # noqa: BLE001
        JOURNAL.append(f"ÉCHEC intervenant : {erreur!r}")
    return pages


def etat_codes_secours(client, pages):
    from accounts import services as comptes_services
    from accounts import totp

    def codes():
        moi = Agent.objects.get(email="admin@exemple.fr")
        secret = totp.generate_secret()
        comptes_services.activer_double_authentification(moi, secret)
        Agent.objects.filter(pk=moi.pk).update(totp_dernier_pas=0)
        return {"code": totp.current_code(secret)}
    etat(client, pages, "codes-de-secours", "Nouveaux codes de secours",
         lambda: "/mon-compte/codes-de-secours/", codes, attendu="codes de secours")


def main():
    if sys.argv[1] == "--seed":
        # Données de démonstration créées à l'heure figée, comme la capture (séances passées pointées, etc.).
        from django.core.management import call_command

        call_command("seed_demo", stdout=open(os.devnull, "w"))  # noqa: SIM115
        return
    sortie = sys.argv[1]
    resultat = {"capture_le": timeutils.now().isoformat(), "profils": []}
    # Avant connexion en premier : la page d'accueil du site est la connexion.
    anonyme = Client(HTTP_HOST="localhost")
    pages = parcourir(anonyme, ["/", "/connexion/", "/connexion/mot-de-passe-oublie/"], 6)
    etats_connexion(pages)
    resultat["profils"].append({"code": "deconnecte", "libelle": "Avant connexion (page d'accueil du site)",
                                "pages": pages})
    print(f"{'deconnecte':15} {len(pages):4} pages", file=sys.stderr)
    for code, email, libelle in PROFILS:
        # Chaque profil part des mêmes données : ce que la visite enregistre (ouverture d'un pointage…) est annulé.
        try:
            with transaction.atomic():
                client = client_connecte(email)
                pages = parcourir(client, DEPARTS)
                if code == "administrateur":
                    ajouter_etats(client, pages)
                    etat_codes_secours(client, pages)
                raise Annuler
        except Annuler:
            pass
        resultat["profils"].append({"code": code, "libelle": libelle, "pages": pages})
        print(f"{code:15} {len(pages):4} pages", file=sys.stderr)
    pages = pages_participant()
    resultat["profils"].append({"code": "participant", "libelle": "Participante (lien de ses e-mails, sans compte)",
                                "pages": pages})
    print(f"{'participant':15} {len(pages):4} pages", file=sys.stderr)
    pages = pages_intervenant()
    resultat["profils"].append({"code": "intervenant", "libelle": "Intervenante extérieure (lien de pointage, sans "
                                "compte)", "pages": pages})
    print(f"{'intervenant':15} {len(pages):4} pages", file=sys.stderr)
    print("\n".join(JOURNAL), file=sys.stderr)
    with open(sortie, "w", encoding="utf-8") as f:
        json.dump(resultat, f, ensure_ascii=False)


main()
