"""Droits des personnes (section 12) : export de la fiche (droit d'accès) et anonymisation (droit à l'effacement).

L'anonymisation garde les statistiques (présences, absences, inscriptions) mais efface tout ce qui permet de
reconnaître la personne : nom, prénom, e-mail, téléphone, note, e-mails en file, lignes « À contacter », et les
détails du journal la concernant (le journal ne contient jamais son nom dans le texte : core/journal.py).
"""

import json

from django.db import transaction

from core import journal, timeutils
from core.journal import C
from core.models import AContacter, EmailEnFile, Evenement, Inscription, LignePointage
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
        "journal": [
            {"le": date(e.le), "par": e.agent_libelle, "action": e.resume}
            for e in Evenement.objects.filter(participant=participant).order_by("le")
        ],
    }


def exporter_json(participant):
    return json.dumps(exporter(participant), ensure_ascii=False, indent=2)


@transaction.atomic
def anonymiser(agent, participant, motif="Demande de la personne"):
    """Efface l'identité de la personne. Irréversible."""
    reference = f"#{participant.pk}"
    futures = participant.inscriptions.exclude(statut=Inscription.Statut.RETIRE).filter(
        seance__date__gte=timeutils.today()
    )
    for inscription in futures.select_related("seance"):
        if not inscription.seance.est_commencee():
            regles.retirer(agent, inscription, justifie=True, motif="Fiche anonymisée")
    participant.nom = "Anonyme"
    participant.prenom = reference
    participant.email = ""
    participant.telephone = ""
    participant.note = ""
    participant.actif = False
    participant.desactive_le = participant.desactive_le or timeutils.now()
    participant.anonymise_le = timeutils.now()
    participant.save()
    AContacter.objects.filter(participant=participant).delete()
    EmailEnFile.objects.filter(participant=participant).delete()
    Evenement.objects.filter(participant=participant).update(details={})
    journal.noter(agent, C.RGPD, "fiche_anonymisee", f"Fiche anonymisée ({motif})", participant=participant)
    return participant
