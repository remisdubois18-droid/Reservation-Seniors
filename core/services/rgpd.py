"""Droits des personnes (section 12) : export de la fiche (droit d'accès) et anonymisation (droit à l'effacement).

L'anonymisation garde seulement ce qui sert aux statistiques : une fiche « Anonyme #n » sans identité, ses inscriptions
et ses présences ou absences aux séances, datées au jour (sans l'heure). Tout le reste est effacé :
- nom, prénom, e-mail, téléphone, note, lien personnel d'annulation, motifs de retrait saisis par les agents ;
- adhésions (années et formules), séries « chaque semaine », e-mails en file, lignes « À contacter », demandes sur
  les données, e-mails automatiques déjà traités ;
- heures exactes : création de la fiche, inscriptions, confirmations, retraits, rappels et corrections du pointage
  ne gardent que la date (une heure précise permettrait de recouper avec une copie d'e-mail) ;
- lien avec le journal des actions et le journal des consultations : les lignes restent, sans la personne ni les
  détails (le journal ne contient jamais son nom dans le texte : core/journal.py).
Seules les lignes « Identité vérifiée » et « Fiche anonymisée » du journal restent reliées à la fiche anonyme (preuve
du traitement de la demande).
L'identifiant de la fiche est aussi noté hors de la base (core/services/effacements.py) : une copie de sécurité
restaurée ne fait pas revenir la personne.
"""

import datetime as dt
import json

from django.db import transaction

from core import journal, timeutils
from core.journal import C
from core.models import (
    AContacter,
    Consultation,
    CorrectionPointage,
    DemandeDonnees,
    EmailEnFile,
    EnvoiAutomatique,
    Evenement,
    Inscription,
    LignePointage,
    Parametres,
    Participant,
)
from core.services import effacements, emails, lien_personnel
from core.services import inscriptions as regles


def exporter(participant):
    """Toutes les données d'une personne, lisibles (dictionnaire prêt pour JSON)."""

    def date(valeur):
        return valeur.isoformat() if valeur else None

    return {
        "fiche": {
            "nom": participant.nom,
            "prenom": participant.prenom,
            "email": participant.email,
            "telephone": participant.telephone,
            "note_interne": participant.note,
            "fiche_active": participant.actif,
            "creee_le": date(participant.cree_le),
            "desactivee_le": date(participant.desactive_le),
            "lien_personnel_d_annulation": (
                "actif" if lien_personnel.est_valable(participant) and participant.actif
                and Parametres.charger().annulation_par_lien else "inactif"
            ),
            "lien_personnel_valable_jusqu_au": date(lien_personnel.valable_jusquau(participant)),
        },
        "adhesions": [
            {"annee": a.annee, "statut": a.get_statut_display(), "formules": [f.nom for f in a.formules.all()]}
            for a in participant.adhesions.prefetch_related("formules").order_by("annee")
        ],
        "inscriptions": [
            {
                "activite": i.seance.activite.nom,
                "seance": f"{i.seance.date.isoformat()} {i.seance.heure_debut:%H:%M}",
                "statut": i.get_statut_display(),
                "inscrite_le": date(i.cree_le),
                "retiree_le": date(i.retire_le),
                "motif_retrait": i.motif_retrait,
                "retrait_justifie": i.retrait_justifie if i.retrait_tardif else None,
                "annulee_par_la_personne": i.retire_par_la_personne,
            }
            for i in participant.inscriptions.select_related("seance__activite").order_by("seance__date")
        ],
        "presences": [
            {
                "activite": ligne.feuille.seance.activite.nom,
                "seance": ligne.feuille.seance.date.isoformat(),
                "present": ligne.present,
            }
            for ligne in LignePointage.objects.filter(participant=participant)
            .select_related("feuille__seance__activite")
            .order_by("feuille__seance__date")
        ],
        "emails": [
            {"cree_le": date(m.cree_le), "envoye_le": date(m.envoye_le), "adresse": m.destinataire,
             # Jamais de lien personnel dans la copie remise (audit du 21 décembre 2026, PUB-05).
             "objet": m.sujet, "texte": emails.masquer_liens(m.corps), "statut": m.get_statut_display()}
            for m in EmailEnFile.objects.filter(participant=participant).order_by("cree_le")
        ],
        "a_contacter": [
            {"raison": a.get_raison_display(), "detail": a.detail,
             "seance": f"{a.seance.activite.nom} {a.seance.date.isoformat()}" if a.seance else None,
             "cree_le": date(a.cree_le), "prevenu_le": date(a.prevenu_le),
             "prevenu_par": a.prevenu_par.nom_complet if a.prevenu_par else None}
            for a in participant.a_contacter.select_related("seance__activite", "prevenu_par").order_by("cree_le")
        ],
        "demandes_sur_les_donnees": [
            {"demande": d.get_type_display(), "recue_le": date(d.recue_le), "precisions": d.precisions,
             "traitee_le": date(d.traitee_le)}
            for d in participant.demandes_donnees.order_by("recue_le")
        ],
        "journal": [
            {"le": date(e.le), "par": e.agent_libelle, "action": e.resume}
            for e in Evenement.objects.filter(participant=participant).order_by("le")
        ],
    }


def exporter_json(participant):
    return json.dumps(exporter(participant), ensure_ascii=False, indent=2)


# Lignes du journal qui restent reliées à la fiche anonyme (preuve du traitement de la demande d'effacement).
PREUVES_DE_L_EFFACEMENT = ("identite_verifiee", "fiche_anonymisee")


def _au_jour(valeur):
    """Horodatage ramené au début de son jour (heure de Paris) : la date reste, l'heure disparaît."""
    if valeur is None:
        return None
    return timeutils.aware(dt.datetime.combine(valeur.astimezone(timeutils.PARIS).date(), dt.time(0, 0)))


def _dates_seulement(lignes, champs):
    """Ne garde que la date des horodatages `champs` de ces lignes (mise à jour directe, sans auto_now)."""
    objets = list(lignes)
    for objet in objets:
        for champ in champs:
            setattr(objet, champ, _au_jour(getattr(objet, champ)))
    lignes.model.objects.bulk_update(objets, champs)


@transaction.atomic
def renouveler_lien(par, participant):
    """Lien personnel d'annulation transféré ou perdu : l'ancien ne fonctionne plus ; un nouveau part avec le prochain
    e-mail (et dans les e-mails encore en file, mis à jour). Noté au journal dans la même transaction. Renvoie False
    si la personne n'a pas de lien (fiche anonymisée ou jamais d'e-mail)."""
    if not (participant.lien_empreinte or participant.lien_ancienne_empreinte):
        return False
    lien_personnel.rendre_inutilisable(participant)
    journal.noter(par, C.RGPD, "lien_annulation_renouvele", "Lien personnel d’annulation rendu inutilisable",
                  participant=participant)
    return True


@transaction.atomic
def anonymiser(agent, participant, motif="Demande de la personne"):
    """Efface l'identité de la personne et tout ce qui permettrait de la retrouver (docstring du module).
    Irréversible."""
    reference = f"#{participant.pk}"
    futures = participant.inscriptions.exclude(statut=Inscription.Statut.RETIRE).filter(
        seance__date__gte=timeutils.today()
    )
    # Toutes les fiches que les retraits peuvent toucher, d'abord (ordre de core/services/inscriptions.py).
    regles.verrouiller_personnes([participant.pk], futures.values_list("seance", flat=True), attentes=True)
    for inscription in futures.select_related("seance"):
        if not inscription.seance.est_commencee():
            regles.retirer(agent, inscription, justifie=True, motif="Fiche anonymisée")
    participant.nom = "Anonyme"
    participant.prenom = reference
    participant.email = ""
    participant.telephone = ""
    participant.note = ""
    lien_personnel.effacer(participant)  # le lien personnel des e-mails ne fonctionne plus
    participant.actif = False
    participant.desactive_le = participant.desactive_le or timeutils.now()
    participant.anonymise_le = timeutils.now()
    participant.save()
    Participant.objects.filter(pk=participant.pk).update(
        cree_le=_au_jour(participant.cree_le), desactive_le=_au_jour(participant.desactive_le)
    )
    # Les motifs de retrait sont du texte libre saisi par les agents (« hospitalisée »…) : effacés aussi. Les
    # inscriptions gardées ne gardent que des dates.
    participant.inscriptions.update(motif_retrait="")
    _dates_seulement(participant.inscriptions.all(),
                     ["cree_le", "attente_depuis", "confirme_le", "retire_le", "rappel_le"])
    _dates_seulement(CorrectionPointage.objects.filter(participant=participant), ["le"])
    participant.adhesions.all().delete()
    participant.series.all().delete()
    AContacter.objects.filter(participant=participant).delete()
    EmailEnFile.objects.filter(participant=participant).delete()
    EnvoiAutomatique.objects.filter(participant=participant).delete()
    # Demandes sur les données (précisions en texte libre) : l'effacement les traite, elles disparaissent avec
    # l'identité ; le journal garde la trace de l'anonymisation.
    DemandeDonnees.objects.filter(participant=participant).delete()
    # La vérification de l'identité, notée juste avant (RGP-11), reste reliée à la fiche anonyme : avec la ligne
    # « Fiche anonymisée », c'est la preuve du traitement de la demande.
    Evenement.objects.filter(participant=participant).exclude(action__in=PREUVES_DE_L_EFFACEMENT).update(
        participant=None, details={}
    )
    Consultation.objects.filter(participant=participant).update(participant=None)
    journal.noter(agent, C.RGPD, "fiche_anonymisee", f"Fiche anonymisée ({motif})", participant=participant)
    effacements.noter_apres_enregistrement(participant.uuid)
    return participant


def resultat_anonymisation(participant):
    """Ce que l'anonymisation fera, en phrases simples (écran de confirmation)."""
    inscriptions = participant.inscriptions.count()
    pointages = LignePointage.objects.filter(participant=participant).count()
    adresse_service = Parametres.charger().adresse_service
    effaces = [
        "le nom, le prénom, l’e-mail, le téléphone et la note de la fiche, et son lien personnel d’annulation ;",
        "les adhésions (années et formules) et les inscriptions « chaque semaine » ;",
        "les motifs de retrait, les e-mails en attente ou déjà traités, les personnes à contacter et les demandes "
        "sur les données ;",
        "l’heure exacte des inscriptions et des pointages : seule la date reste ;",
        "le lien entre la personne et le journal des actions et des consultations (les lignes restent, sans elle).",
    ]
    gardes = (
        "Ses inscriptions aux séances à venir qui n’ont pas commencé sont retirées (la place est libérée). Une fiche "
        f"« Anonyme #{participant.pk} », sans identité, garde pour les statistiques ses {inscriptions} "
        f"inscription(s), retirées comprises, et ses {pointages} présence(s) ou absence(s), datées au jour."
    )
    boite = (
        f"Les copies des e-mails envoyées à l’adresse du service ({adresse_service}) ne sont pas dans "
        "l’application : supprimez celles qui concernent cette personne dans cette boîte e-mail."
        if adresse_service else ""
    )
    return {"effaces": effaces, "gardes": gardes, "boite": boite}
