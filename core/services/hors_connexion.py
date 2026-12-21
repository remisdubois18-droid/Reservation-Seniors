"""Pointage hors connexion (section 10).

- En ligne, la tablette garde en mémoire les séances du jour et leurs listes d'inscrits : identifiant, prénom et nom
  seulement, JAMAIS les coordonnées (`donnees_du_jour`).
- Hors connexion, l'agent pointe et valide ; le pointage est enregistré sur l'appareil puis envoyé automatiquement
  au retour de la connexion (`recevoir`). Chaque envoi porte un identifiant tiré au hasard par l'appareil : un envoi
  répété (coupure pendant la réponse) n'est traité qu'une fois.
- Si la séance a été pointée entre-temps sur un autre appareil : les deux versions sont gardées (journal et
  EnvoiHorsConnexion), l'écart est montré à l'agent, qui choisit (`resoudre`).
"""

import datetime as dt
import re
import uuid

from django.db import IntegrityError, transaction

from core import journal, saisie, timeutils
from core.journal import C, libelle_seance
from core.models import EnvoiHorsConnexion, FeuillePointage, Participant, Seance
from core.services import pointage

Issue = EnvoiHorsConnexion.Issue
_IDENTIFIANT = re.compile(r"[A-Za-z0-9_-]{8,64}")


class EnvoiInvalide(Exception):
    pass


def donnees_du_jour(droits, jour=None):
    jour = jour or timeutils.today()
    seances = droits.filtrer_seances(
        Seance.objects.filter(date=jour, statut=Seance.Statut.PREVUE).select_related("activite", "lieu")
    ).order_by("heure_debut")
    resultat = []
    for seance in seances:
        if not droits.peut_pointer(seance):
            continue
        resultat.append({
            "uuid": str(seance.uuid),
            "activite": seance.activite.nom,
            "couleur": seance.activite.couleur,
            "pictogramme": seance.activite.pictogramme,
            "date": seance.date.isoformat(),
            "debut": seance.debut.isoformat(),
            "fin": seance.fin.isoformat(),
            "horaire": f"{timeutils.heure_courte(seance.heure_debut)} – {timeutils.heure_courte(seance.heure_fin)}",
            "lieu": str(seance.lieu) if seance.lieu else "",
            "pointe": FeuillePointage.objects.filter(seance=seance).exists(),
            "inscrits": [
                {"uuid": str(i.participant.uuid), "prenom": i.participant.prenom, "nom": i.participant.nom, "ordre": n}
                for n, i in enumerate(pointage.inscrits_a_pointer(seance))
            ],
        })
    return {"jour": jour.isoformat(), "genere_le": timeutils.now().isoformat(), "seances": resultat}


def _lire(corps):
    try:
        identifiant = str(corps["id_client"])
        seance_uuid = str(corps["seance"])
        presences = {str(k): bool(v) for k, v in dict(corps["presences"]).items()}
        valide_le = dt.datetime.fromisoformat(str(corps["valide_le"]))
    except (KeyError, TypeError, ValueError) as erreur:
        raise EnvoiInvalide("format") from erreur
    if not _IDENTIFIANT.fullmatch(identifiant) or len(presences) > 1000:
        raise EnvoiInvalide("format")
    if _uuid(seance_uuid) is None or not saisie.date_heure_valable(valide_le):
        raise EnvoiInvalide("format")
    if any(_uuid(cle) is None for cle in presences):  # gardées telles quelles dans l'envoi : identifiants seulement
        raise EnvoiInvalide("format")
    if valide_le.tzinfo is None:
        valide_le = timeutils.aware(valide_le)
    return identifiant, seance_uuid, presences, valide_le


def _ecart(feuille, presences_par_id):
    validees = dict(feuille.lignes.values_list("participant_id", "present"))
    differences = []
    for participant_id in sorted(set(validees) | set(presences_par_id)):
        avant, appareil = validees.get(participant_id), presences_par_id.get(participant_id)
        if avant != appareil:
            differences.append((participant_id, avant, appareil))
    return differences


def _a_verifier(feuille, presences_par_id):
    """Personnes que l'appareil n'a pas vues comme la feuille : inscrites après son chargement (liste d'attente qui
    avance…), donc notées présentes par défaut ; ou retirées entre-temps (annulation avec le lien…) mais notées
    présentes sur l'appareil, donc absentes de la feuille. Rien n'est changé : l'agent vérifie le pointage."""
    lignes = {ligne.participant_id: ligne for ligne in feuille.lignes.all()}
    non_vues = [pid for pid, ligne in lignes.items() if pid not in presences_par_id and not ligne.ajoute_sur_place]
    retirees_vues = [pid for pid, present in presences_par_id.items() if present and pid not in lignes]
    resultat = {}
    if non_vues:
        resultat["presentes_par_defaut"] = sorted(non_vues)
    if retirees_vues:
        resultat["retirees_vues_presentes"] = sorted(retirees_vues)
    return resultat


def recevoir(agent, droits, corps):
    """Traite un pointage envoyé par un appareil. Renvoie l'EnvoiHorsConnexion (issue : appliqué, identique…)."""
    identifiant, seance_uuid, presences_uuid, valide_le = _lire(corps)
    deja = EnvoiHorsConnexion.objects.filter(identifiant_client=identifiant).first()
    if deja is not None:
        return deja
    seance = Seance.objects.select_related("activite").filter(uuid=seance_uuid).first()
    if seance is None or not droits.peut_pointer(seance):
        raise EnvoiInvalide("droits")
    if seance.anonymisee_le is not None:
        raise EnvoiInvalide("conservation")  # durée de conservation dépassée : rien n'est gardé
    presences = _par_identifiant(presences_uuid)
    maintenant = timeutils.now()
    valide_le = min(max(valide_le, seance.debut), maintenant)
    donnees = {"presences": presences_uuid, "valide_sur_appareil_le": valide_le.isoformat()}
    try:
        with transaction.atomic():
            feuille = pointage.feuille_de(seance)
            issue = None
            if feuille is None:
                if not pointage.ouvert(seance):
                    issue = Issue.REFUSE
                else:
                    try:
                        feuille = pointage.valider(agent, seance, presences,
                                                   source=FeuillePointage.Source.HORS_CONNEXION, valide_le=valide_le)
                        issue = Issue.APPLIQUE
                        a_verifier = _a_verifier(feuille, presences)
                        if a_verifier:
                            donnees["a_verifier"] = a_verifier
                    except pointage.ErreurPointage as erreur:
                        if erreur.code == "deja_valide":
                            # Validé sur un autre appareil pendant cet envoi : comparaison comme ci-dessous.
                            feuille = pointage.feuille_de(seance)
                        else:
                            issue = Issue.REFUSE
            if issue is None:
                differences = _ecart(feuille, presences)
                issue = Issue.CONFLIT if differences else Issue.IDENTIQUE
                donnees["ecart"] = [[p, a, b] for p, a, b in differences]
            envoi = EnvoiHorsConnexion.objects.create(
                identifiant_client=identifiant, seance=seance, agent=agent, valide_sur_appareil_le=valide_le,
                donnees=donnees, issue=issue,
            )
    except IntegrityError:  # même envoi reçu deux fois en même temps
        return EnvoiHorsConnexion.objects.get(identifiant_client=identifiant)
    if donnees.get("a_verifier"):
        journal.noter(agent, C.POINTAGE, "pointage_hors_connexion_a_verifier",
                      f"Pointage hors connexion : liste des inscrits changée après le chargement de l’appareil, "
                      f"pointage à vérifier — {libelle_seance(seance)}", seance=seance, details=donnees["a_verifier"])
    if issue == Issue.CONFLIT:
        journal.noter(agent, C.POINTAGE, "pointage_hors_connexion_ecart",
                      f"Pointage hors connexion différent du pointage déjà validé — {libelle_seance(seance)}",
                      seance=seance, details=donnees)
    elif issue == Issue.IDENTIQUE:
        journal.noter(agent, C.POINTAGE, "pointage_hors_connexion_identique",
                      f"Pointage hors connexion identique au pointage validé — {libelle_seance(seance)}", seance=seance)
    return envoi


def _uuid(texte):
    try:
        return uuid.UUID(texte)
    except ValueError:
        return None


def _par_identifiant(presences_uuid):
    """{uuid du participant (texte): présent} → {identifiant interne: présent} (participants inconnus ignorés)."""
    uuids = {texte: _uuid(texte) for texte in presences_uuid}
    connus = dict(Participant.objects.filter(uuid__in=[u for u in uuids.values() if u]).values_list("uuid", "id"))
    return {connus[uuids[texte]]: present for texte, present in presences_uuid.items() if uuids[texte] in connus}


@transaction.atomic
def resoudre(agent, envoi, retenir_appareil):
    """L'agent choisit : garder le pointage déjà validé, ou retenir celui de son appareil (correction tracée)."""
    envoi = EnvoiHorsConnexion.objects.select_for_update().get(pk=envoi.pk)
    if envoi.issue != Issue.CONFLIT:
        return envoi
    if retenir_appareil:
        presences = _par_identifiant(envoi.donnees["presences"])
        pointage.corriger(agent, envoi.seance, presences)
        envoi.issue = Issue.RETENU
    else:
        envoi.issue = Issue.ECARTE
    envoi.resolu_le = timeutils.now()
    envoi.resolu_par = agent
    envoi.save()
    journal.noter(agent, C.POINTAGE, "ecart_resolu",
                  ("Écart réglé : version de l’appareil retenue" if retenir_appareil
                   else "Écart réglé : pointage déjà validé conservé") + f" — {libelle_seance(envoi.seance)}",
                  seance=envoi.seance)
    return envoi
