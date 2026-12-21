"""Droits des personnes (section 12) : export de la fiche (droit d'accès) et anonymisation (droit à l'effacement).

L'anonymisation garde les statistiques (présences, absences, inscriptions) mais efface tout ce qui permet de
reconnaître la personne : nom, prénom, e-mail, téléphone, note, motifs de retrait saisis par les agents, e-mails
en file, lignes « À contacter », et les détails du journal la concernant (le journal ne contient jamais son nom
dans le texte : core/journal.py).
"""

import json

from django.db import transaction

from core import journal, timeutils
from core.journal import C
from core.models import (
    AContacter,
    DemandeDonnees,
    EmailEnFile,
    Evenement,
    Inscription,
    LignePointage,
    Parametres,
)
from core.services import inscriptions as regles
from core.services import lien_personnel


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
             "objet": m.sujet, "texte": m.corps, "statut": m.get_statut_display()}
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


@transaction.atomic
def renouveler_lien(par, participant):
    """Lien personnel d'annulation transféré ou perdu : l'ancien ne fonctionne plus ; un nouveau part avec le prochain
    e-mail (et dans les e-mails encore en file, mis à jour). Noté au journal dans la même transaction. Renvoie False
    si la personne n'a pas de lien (fiche anonymisée ou jamais d'e-mail)."""
    if not participant.jeton_annulation:
        return False
    lien_personnel.rendre_inutilisable(participant)
    journal.noter(par, C.RGPD, "lien_annulation_renouvele", "Lien personnel d’annulation rendu inutilisable",
                  participant=participant)
    return True


@transaction.atomic
def anonymiser(agent, participant, motif="Demande de la personne"):
    """Efface l'identité de la personne. Irréversible."""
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
    # Les motifs de retrait sont du texte libre saisi par les agents (« hospitalisée »…) : effacés aussi.
    participant.inscriptions.exclude(motif_retrait="").update(motif_retrait="")
    AContacter.objects.filter(participant=participant).delete()
    EmailEnFile.objects.filter(participant=participant).delete()
    # Demandes sur les données (précisions en texte libre) : l'effacement les traite, elles disparaissent avec
    # l'identité ; le journal garde la trace de l'anonymisation.
    DemandeDonnees.objects.filter(participant=participant).delete()
    Evenement.objects.filter(participant=participant).update(details={})
    journal.noter(agent, C.RGPD, "fiche_anonymisee", f"Fiche anonymisée ({motif})", participant=participant)
    return participant
