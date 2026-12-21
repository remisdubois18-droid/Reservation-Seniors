"""Export complet des données dans un format ouvert (réversibilité, article 15.4 de la licence).

Une archive ZIP : un fichier CSV par table métier (séparateur « ; », UTF-8, en-têtes en français), plus un fichier
LISEZMOI.txt qui l'explique. Les colonnes « (n° dans …) » renvoient à la colonne « N° » d'un autre fichier : c'est
ce qui relie, par exemple, une inscription à sa personne et à sa séance.

Jamais exportés : les secrets (mots de passe, double authentification, codes de secours, jetons des liens
personnels et des liens de pointage), les identifiants internes non devinables (uuid), les adresses IP et les
détails techniques du journal, ni les tables techniques (sessions, file d'envoi des e-mails, essais de connexion).

Lancé seulement par la commande du serveur « seniors-manage exporter_tout » (root) : jamais depuis un écran.
"""

import csv
import datetime as dt
import io
import re
import zipfile

from core import journal, timeutils
from core.models import (
    CHAMPS_DROITS,
    AContacter,
    Activite,
    Adhesion,
    Agent,
    CorrectionPointage,
    DemandeDonnees,
    DroitSecteur,
    EmailAutomatique,
    Ensemble,
    Evenement,
    FeuillePointage,
    Formule,
    Inscription,
    Intervenant,
    Lieu,
    LignePointage,
    ModeleDroits,
    ModeleEmail,
    Parametres,
    Participant,
    Seance,
    SerieInscriptions,
)

# Fichier, modèle, colonnes (noms des champs). Parametres : tous ses réglages modifiables (voir _champs).
TABLES = [
    ("participants.csv", Participant, [
        "id", "nom", "prenom", "email", "telephone", "note", "actif", "desactive_le", "anonymise_le", "cree_par",
        "cree_le", "modifie_le",
    ]),
    ("adhesions.csv", Adhesion, [
        "id", "participant", "annee", "formules", "statut", "cree_le", "modifie_le", "renouvelee_le",
        "renouvelee_par",
    ]),
    ("demandes_donnees_personnelles.csv", DemandeDonnees, [
        "id", "participant", "type", "precisions", "recue_le", "traitee_le", "traitee_par_nom",
    ]),
    ("sites.csv", Ensemble, ["id", "nom", "adresse", "ordre", "actif"]),
    ("lieux.csv", Lieu, ["id", "nom", "sites", "actif"]),
    ("formules.csv", Formule, ["id", "nom", "ordre", "actif"]),
    ("intervenants.csv", Intervenant, [
        "id", "nom", "email", "actif", "activites_pointees", "lien_valable_jusqu_au", "lien_envoye_le",
    ]),
    ("activites.csv", Activite, [
        "id", "nom", "ensemble", "description", "lieu_defaut", "intervenant_defaut", "capacite_defaut", "actif",
        "formules", "animateurs",
    ]),
    ("seances.csv", Seance, [
        "id", "activite", "date", "heure_debut", "heure_fin", "lieu", "intervenant", "capacite", "statut",
        "motif_annulation", "cree_par", "cree_le", "modifie_le", "anonymisee_le", "inscrits_anonymes",
        "presents_anonymes", "absents_anonymes",
    ]),
    ("inscriptions_chaque_semaine.csv", SerieInscriptions, [
        "id", "participant", "activite", "date_fin", "cree_par", "cree_le",
    ]),
    ("inscriptions.csv", Inscription, [
        "id", "participant", "seance", "statut", "position", "serie", "ajoute_sur_place", "depassement_autorise_par",
        "place_reservee", "depuis_liste_attente", "cree_le", "cree_par", "attente_depuis", "confirme_le",
        "confirme_par", "retire_le", "retire_par", "motif_retrait", "retrait_tardif", "retrait_justifie",
        "statut_avant_retrait", "retire_par_la_personne", "rappel_le",
    ]),
    ("feuilles_pointage.csv", FeuillePointage, [
        "id", "seance", "valide_le", "valide_par", "valide_par_intervenant", "source", "version", "modifie_le",
    ]),
    ("presences.csv", LignePointage, ["id", "feuille", "participant", "inscription", "present", "ajoute_sur_place"]),
    ("corrections_pointage.csv", CorrectionPointage, ["id", "feuille", "participant", "avant", "apres", "par", "le"]),
    ("a_contacter.csv", AContacter, [
        "id", "participant", "seance", "raison", "detail", "cree_le", "prevenu_le", "prevenu_par",
    ]),
    ("comptes.csv", Agent, [
        "id", "email", "nom_complet", "is_active", "profil", "profil_ajuste", "mode_connexion", "cree_le",
        *CHAMPS_DROITS,
    ]),
    ("profils.csv", ModeleDroits, [
        "id", "code", "nom", "description", "ordre", "double_authentification", *CHAMPS_DROITS,
    ]),
    ("droits_par_secteur.csv", DroitSecteur, ["id", "agent", "ensemble", "activite", "niveau"]),
    ("modeles_emails.csv", ModeleEmail, [
        "id", "code", "sujet", "corps", "actif", "copie_service", "delai_heures", "modifie_le", "modifie_par",
    ]),
    ("emails_automatiques.csv", EmailAutomatique, [
        "id", "nom", "moment", "delai", "unite", "destinataires", "portee", "sites", "activites", "sujet", "corps",
        "actif", "copie_service", "cree_le", "cree_par", "modifie_le", "modifie_par",
    ]),
    ("parametres.csv", Parametres, None),
    ("journal.csv", Evenement, [
        "id", "le", "agent", "agent_libelle", "categorie", "action", "resume", "participant", "seance", "cible_agent",
    ]),
]

# Fichier où se trouve chaque objet relié (colonnes « (n° dans …) »).
FICHIER_DU_MODELE = {modele: fichier for fichier, modele, _ in TABLES}

# En-têtes des champs sans libellé français dans le modèle.
ENTETES = {
    "id": "N°",
    "cree_le": "Créé le",
    "cree_par": "Créé par",
    "modifie_le": "Modifié le",
    "modifie_par": "Modifié par",
    "participant": "Personne",
    "seance": "Séance",
    "activite": "Activité",
    "feuille": "Feuille de pointage",
    "inscription": "Inscription",
    "agent": "Compte",
    "renouvelee_le": "Renouvelée le",
    "renouvelee_par": "Renouvelée par",
    "confirme_le": "Confirmée le",
    "confirme_par": "Confirmée par",
    "statut_avant_retrait": "Statut avant le retrait",
    "valide_par": "Validée par",
    "valide_par_intervenant": "Validée par l’intervenant",
    "source": "Façon de pointer",
    "version": "Nombre de validations",
    "par": "Corrigée par",
    "le": "Le",
    "raison": "Raison",
    "detail": "Détail",
    "prevenu_le": "Prévenue le",
    "prevenu_par": "Prévenue par",
    "agent_libelle": "Nom du compte",
    "categorie": "Catégorie",
    "action": "Action",
    "resume": "Résumé",
    "cible_agent": "Compte concerné",
    "code": "Code",
    "serie": "Inscription chaque semaine",
    "ensemble": "Site",
    "lieu": "Lieu",
    "intervenant": "Intervenant",
    "inscrits_anonymes": "Inscrits (après effacement des noms)",
    "presents_anonymes": "Présents (après effacement des noms)",
    "absents_anonymes": "Absents (après effacement des noms)",
    "retire_par": "Retiré par",
}

# Une cellule qui commence ainsi serait lue comme une formule par un tableur (injection de formule) : elle est
# précédée d'une apostrophe. Un numéro de téléphone (+33 6 …) reste tel quel.
DEBUT_DE_FORMULE = ("=", "+", "-", "@", "\t", "\r")
TELEPHONE = re.compile(r"[+\-]?[\d\s().+\-]*")

LISEZMOI = """Activités Seniors — export complet des données ({date})

Un fichier par table, au format CSV : séparateur « ; », encodage UTF-8, une ligne d'en-têtes en français.
Ils s'ouvrent avec un tableur (LibreOffice Calc, Excel : Données > À partir d'un fichier texte/CSV, UTF-8).

- La colonne « N° » numérote les lignes de chaque fichier.
- Une colonne « (n° dans un_fichier.csv) » renvoie à la colonne « N° » de ce fichier : par exemple, dans
  inscriptions.csv, « Personne (n° dans participants.csv) » et « Séance (n° dans seances.csv) ».
  Plusieurs numéros sont séparés par des virgules.
- Dates et heures : heure de Paris, au format AAAA-MM-JJ HH:MM:SS.
- Oui / non : « oui » ou « non » ; une case vide = non renseigné.
- Une cellule qui commencerait par = + - ou @ est précédée d'une apostrophe (protection des tableurs).

Ne sont pas exportés : mots de passe, double authentification, jetons des liens personnels et des liens de
pointage, adresses IP, sessions et file d'envoi des e-mails.

Ces fichiers contiennent des données personnelles : à ranger sur un stockage chiffré de la DSI, accès réservé,
et à supprimer quand ils ne servent plus (décision du délégué à la protection des données).

Fichiers :
{fichiers}
"""


def _champs(modele, noms):
    if noms is None:
        return [f for f in modele._meta.concrete_fields if f.editable]
    return [modele._meta.get_field(nom) for nom in noms]


def entete(champ):
    """En-tête français d'une colonne ; « (n° dans …) » pour un objet relié."""
    if champ.name in ENTETES:
        base = ENTETES[champ.name]
    else:
        base = str(champ.verbose_name)
        base = base[:1].upper() + base[1:]
    if champ.is_relation:
        cible = FICHIER_DU_MODELE.get(champ.related_model)
        return f"{base} (n° dans {cible})" if cible else f"{base} (n°)"
    return base


def a_libelle_francais(champ):
    """Vrai si l'en-tête vient d'un libellé écrit (ENTETES ou verbose_name du modèle), pas du nom technique."""
    return champ.name in ENTETES or getattr(champ, "_verbose_name", None) is not None


def protege(texte):
    if texte.startswith(DEBUT_DE_FORMULE) and not TELEPHONE.fullmatch(texte):
        return "'" + texte
    return texte


def valeur(objet, champ):
    if champ.many_to_many:
        return ", ".join(str(pk) for pk in sorted(o.pk for o in getattr(objet, champ.name).all()))
    if champ.is_relation:
        brut = getattr(objet, champ.attname)
        return "" if brut is None else str(brut)
    brut = getattr(objet, champ.attname)
    if brut is None:
        return ""
    if isinstance(brut, bool):
        return "oui" if brut else "non"
    if champ.choices:
        return protege(str(dict(champ.flatchoices).get(brut, brut)))
    if isinstance(brut, dt.datetime):
        return brut.astimezone(timeutils.PARIS).strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(brut, dt.time):
        return brut.strftime("%H:%M")
    if isinstance(brut, dt.date):
        return brut.isoformat()
    return protege(str(brut))


def _lignes(modele, champs):
    requete = modele.objects.order_by("pk")
    m2m = [c.name for c in champs if c.many_to_many]
    if m2m:
        requete = requete.prefetch_related(*m2m)
    for objet in requete.iterator(chunk_size=500):
        yield [valeur(objet, champ) for champ in champs]


def ecrire_archive(flux):
    """Écrit l'archive ZIP dans le flux binaire `flux` ; renvoie {fichier: nombre de lignes}."""
    bilan = {}
    with zipfile.ZipFile(flux, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for fichier, modele, noms in TABLES:
            champs = _champs(modele, noms)
            with archive.open(fichier, "w", force_zip64=True) as brut:
                texte = io.TextIOWrapper(brut, encoding="utf-8-sig", newline="")
                ecrivain = csv.writer(texte, delimiter=";", lineterminator="\r\n")
                ecrivain.writerow([entete(c) for c in champs])
                nombre = 0
                for ligne in _lignes(modele, champs):
                    ecrivain.writerow(ligne)
                    nombre += 1
                texte.flush()
                texte.detach()
            bilan[fichier] = nombre
        fichiers = "\n".join(f"- {fichier} : {nombre} ligne(s)" for fichier, nombre in bilan.items())
        archive.writestr(
            "LISEZMOI.txt",
            LISEZMOI.format(date=timeutils.local_now().strftime("%d/%m/%Y %H:%M"), fichiers=fichiers),
        )
    journal.noter(
        None, Evenement.Categorie.RGPD, "export_complet",
        f"Export complet des données ({len(bilan)} fichiers), par la commande du serveur",
        libelle="Commande du serveur (root)",
    )
    return bilan

