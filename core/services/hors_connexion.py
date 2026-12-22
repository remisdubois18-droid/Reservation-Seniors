"""Pointage hors connexion (section 10).

- En ligne, la tablette garde en mémoire les séances du jour et leurs listes d'inscrits : identifiant, prénom et nom
  seulement, JAMAIS les coordonnées (`donnees_du_jour`).
- Hors connexion, l'agent pointe et valide ; le pointage est enregistré sur l'appareil puis envoyé automatiquement
  au retour de la connexion (`recevoir`). Chaque envoi porte un identifiant tiré au hasard par l'appareil : un envoi
  répété (coupure pendant la réponse) n'est traité qu'une fois.
- Si la séance a été pointée entre-temps sur un autre appareil : les deux versions sont gardées (journal et
  EnvoiHorsConnexion), l'écart est montré à l'agent, qui choisit (`resoudre`).

Tablette partagée (audit du 21 décembre 2026, DRO-08, DRO-09, MET-01) :
- avec les données du jour, le serveur donne une date limite signée (`jeton_limite`), liée à l'agent, au jour et à
  la session : la fin de la dernière séance du jour plus la marge réglée par l'administrateur
  (Parametres.marge_hors_reseau_heures), jamais après la fin de la session (SESSION_COOKIE_AGE après la connexion).
  Passé cette date, la page hors connexion n'affiche plus les noms et refuse de pointer ;
- chaque envoi porte ce jeton. Un envoi reçu dans la session qui a donné le jeton est accepté (la session ne s'est
  jamais terminée). Sinon, un pointage validé sur l'appareil après la limite (celle du jeton, et au plus la fin de
  la séance plus la marge) n'est pas enregistré : il est gardé tel quel, refusé (motif APRES_FIN_DE_SESSION) et noté
  au journal ;
- un agent connecté peut envoyer, à son nom, les pointages qu'un collègue a laissés sur la tablette, s'il a le droit
  de pointer la séance : le jeton du collègue est alors exigé, et le collègue est noté au journal ;
- l'adresse IP et l'identifiant de l'appareil (tiré au hasard par la tablette) sont notés au journal pour chaque
  envoi.
"""

import datetime as dt
import hashlib
import re
import uuid

from django.conf import settings
from django.core import signing
from django.db import IntegrityError, transaction

from core import journal, saisie, timeutils
from core.journal import C, libelle_seance
from core.models import Agent, EnvoiHorsConnexion, FeuillePointage, Parametres, Participant, Seance
from core.services import pointage

Issue = EnvoiHorsConnexion.Issue
_IDENTIFIANT = re.compile(r"[A-Za-z0-9_-]{8,64}")
SEL_LIMITE = "seniors.hors_connexion.limite"
APRES_FIN_DE_SESSION = "apres_fin_de_session"
MOTIF_ANNULEE = "annulee"
MOTIF_PAS_COMMENCEE = "pas_commencee"
MOTIF_FERME = "ferme"
# Clé de la session où accounts.services.terminer_connexion note l'heure de connexion (core.middleware).
_SESSION_CONNEXION_LE = "connexion_le"


class EnvoiInvalide(Exception):
    """`args[0]` : motif (format, inconnue, droits, conservation, jeton, identifiant), renvoyé à la tablette."""

    @property
    def motif(self):
        return self.args[0] if self.args else "format"


def empreinte_session(request):
    """Désigne la session dans le jeton, sans jamais livrer sa clé."""
    cle = request.session.session_key or ""
    return hashlib.sha256(f"hors-connexion|{cle}".encode("ascii")).hexdigest()[:24]


def marge_hors_reseau():
    return dt.timedelta(hours=Parametres.charger().marge_hors_reseau_heures)


def fin_de_session(request):
    """Fin de la session ouverte : SESSION_COOKIE_AGE après la connexion (maintenant si l'heure manque)."""
    connexion = request.session.get(_SESSION_CONNEXION_LE)
    if not isinstance(connexion, int):
        return timeutils.now()
    return dt.datetime.fromtimestamp(connexion, tz=dt.UTC) + dt.timedelta(seconds=settings.SESSION_COOKIE_AGE)


def donnees_pour_l_appareil(request):
    """Données du jour (donnees_du_jour), avec la date limite de leur usage sans réseau (pour la journée et pour
    chaque séance) et son jeton signé, lié à l'agent, au jour, à la session et à l'identifiant de la tablette."""
    donnees = donnees_du_jour(request.droits)
    # Agent de la session : un onglet resté ouvert par l'agent précédent ne garde pas ces séances à son nom.
    donnees["agent"] = str(request.user.uuid)
    fin_session = fin_de_session(request)
    limite = fin_session
    for seance in donnees["seances"]:
        seance["limite"] = min(fin_session, dt.datetime.fromisoformat(seance["fin"]) + marge_hors_reseau()).isoformat()
    if donnees["seances"]:
        limite = max(dt.datetime.fromisoformat(s["limite"]) for s in donnees["seances"])
    appareil = request.GET.get("appareil", "")
    contenu = {"a": str(request.user.uuid), "j": donnees["jour"], "l": int(limite.timestamp()),
               "s": empreinte_session(request), "d": appareil if _IDENTIFIANT.fullmatch(appareil) else ""}
    donnees["limite"] = limite.isoformat()
    donnees["jeton_limite"] = signing.dumps(contenu, salt=SEL_LIMITE, compress=False)
    return donnees


def lire_jeton(texte):
    """Contenu du jeton donné avec les données du jour, ou None (absent, abîmé, signature fausse)."""
    if not isinstance(texte, str) or not texte or len(texte) > 1000:
        return None
    try:
        contenu = signing.loads(texte, salt=SEL_LIMITE)
    except signing.BadSignature:
        return None
    if not isinstance(contenu, dict) or not all(isinstance(contenu.get(c), t) for c, t in (
            ("a", str), ("j", str), ("l", int), ("s", str), ("d", str))):
        return None
    return contenu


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


def _facultatifs(corps):
    """Identifiant de l'appareil et agent qui a pointé sur la tablette (s'il n'est pas celui qui envoie)."""
    appareil = corps.get("appareil")
    if appareil is not None and (not isinstance(appareil, str) or not _IDENTIFIANT.fullmatch(appareil)):
        raise EnvoiInvalide("format")
    origine = corps.get("agent")
    if origine is not None and (not isinstance(origine, str) or _uuid(origine) is None):
        raise EnvoiInvalide("format")
    return appareil or "", str(_uuid(origine)) if origine else None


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


def recevoir(agent, droits, corps, requete=None):
    """Traite un pointage envoyé par un appareil. Renvoie l'EnvoiHorsConnexion (issue : appliqué, identique…).
    `requete` : requête de l'envoi (adresse IP au journal, session comparée à celle du jeton)."""
    identifiant, seance_uuid, presences_uuid, valide_le = _lire(corps)
    appareil, origine_uuid = _facultatifs(corps)
    jeton = lire_jeton(corps.get("jeton"))
    deja = EnvoiHorsConnexion.objects.select_related("seance", "agent").filter(identifiant_client=identifiant).first()
    if deja is not None:
        # Même envoi reçu de nouveau (réponse perdue) : seulement pour la même séance, et de son auteur (ou de l'agent
        # qui l'a envoyé à son nom). Sinon, la tablette lui donne un nouvel identifiant.
        auteurs = {str(deja.agent.uuid) if deja.agent else "", (deja.donnees.get("agent_origine") or {}).get("uuid")}
        if str(deja.seance.uuid) != seance_uuid or not ({str(agent.uuid), origine_uuid} & (auteurs - {"", None})):
            raise EnvoiInvalide("identifiant")
        if deja.issue != Issue.REFUSE or deja.resolu_le is not None:
            return deja
        # Envoi refusé, pas encore réglé depuis « Écarts hors connexion » : « Réessayer » sur la tablette le traite
        # de nouveau (séance commencée depuis, droits donnés entre-temps…), sur la même ligne.
    seance = Seance.objects.select_related("activite").filter(uuid=seance_uuid).first()
    if seance is None:
        raise EnvoiInvalide("inconnue")
    if not droits.peut_pointer(seance):
        raise EnvoiInvalide("droits")
    if seance.anonymisee_le is not None:
        raise EnvoiInvalide("conservation")  # durée de conservation dépassée : rien n'est gardé
    collegue = origine_uuid is not None and origine_uuid != str(agent.uuid)
    if jeton is not None and jeton["a"] != (origine_uuid if collegue else str(agent.uuid)):
        raise EnvoiInvalide("jeton")
    # Jeton d'un autre jour (séance d'un jour passé pointée sur l'écran habituel, réseau qui ne répond pas) : sa
    # limite ne vaut pas pour cette séance ; il sert seulement à reconnaître la session.
    jeton_du_jour = jeton is not None and jeton["j"] == seance.date.isoformat()
    origine = None
    if collegue:
        # Pointage d'un collègue envoyé par l'agent connecté : seulement avec le jeton du collègue, de ce jour, donné
        # à cette même tablette.
        if not jeton_du_jour or not appareil or jeton["d"] != appareil:
            raise EnvoiInvalide("jeton")
        origine = Agent.objects.filter(uuid=origine_uuid).first()
        if origine is None:
            raise EnvoiInvalide("jeton")
    presences = _par_identifiant(presences_uuid)
    maintenant = timeutils.now()
    valide_le = min(max(valide_le, seance.debut), maintenant)
    donnees = {"presences": presences_uuid, "valide_sur_appareil_le": valide_le.isoformat()}
    if appareil:
        donnees["appareil"] = appareil
    if origine is not None:
        donnees["agent_origine"] = {"uuid": str(origine.uuid), "nom": origine.nom_complet}
    # Même session que celle qui a donné le jeton : elle ne s'est jamais terminée, la limite ne joue pas.
    meme_session = (not collegue and jeton is not None and requete is not None
                    and jeton["s"] == empreinte_session(requete))
    hors_delai = False
    if not meme_session:
        limite = seance.fin + marge_hors_reseau()
        if jeton_du_jour:
            limite = min(limite, dt.datetime.fromtimestamp(jeton["l"], tz=dt.UTC))
        donnees["limite"] = limite.isoformat()
        hors_delai = valide_le > limite
        if hors_delai:
            donnees["motif"] = APRES_FIN_DE_SESSION
    try:
        with transaction.atomic():
            if deja is not None:
                # Nouvel essai d'un envoi refusé : ligne verrouillée AVANT tout pointage (même ordre de verrous que
                # appliquer_refuse). Réglée entre-temps depuis l'écran des écarts : rien n'est écrit.
                existant = EnvoiHorsConnexion.objects.select_for_update().get(pk=deja.pk)
                if existant.issue != Issue.REFUSE or existant.resolu_le is not None:
                    return existant
            feuille = pointage.feuille_de(seance)
            issue = None
            if hors_delai:
                issue = Issue.REFUSE
            elif feuille is None:
                if not pointage.ouvert(seance):
                    issue = Issue.REFUSE
                    donnees["motif"] = motif_ferme(seance)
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
                            donnees["motif"] = motif_ferme(seance)
            if issue is None:
                differences = _ecart(feuille, presences)
                issue = Issue.CONFLIT if differences else Issue.IDENTIQUE
                donnees["ecart"] = [[p, a, b] for p, a, b in differences]
            if deja is not None:
                envoi = existant
                envoi.agent, envoi.valide_sur_appareil_le, envoi.donnees, envoi.issue = agent, valide_le, donnees, issue
                envoi.save(update_fields=["agent", "valide_sur_appareil_le", "donnees", "issue"])
            else:
                envoi = EnvoiHorsConnexion.objects.create(
                    identifiant_client=identifiant, seance=seance, agent=agent, valide_sur_appareil_le=valide_le,
                    donnees=donnees, issue=issue,
                )
    except IntegrityError:  # même envoi reçu deux fois en même temps
        return EnvoiHorsConnexion.objects.get(identifiant_client=identifiant)
    acteur = requete if requete is not None else agent
    _noter_reception(acteur, envoi, origine, appareil)
    if donnees.get("a_verifier"):
        journal.noter(acteur, C.POINTAGE, "pointage_hors_connexion_a_verifier",
                      f"Pointage hors connexion : liste des inscrits changée après le chargement de l’appareil, "
                      f"pointage à vérifier — {libelle_seance(seance)}", seance=seance, details=donnees["a_verifier"])
    if issue == Issue.CONFLIT:
        journal.noter(acteur, C.POINTAGE, "pointage_hors_connexion_ecart",
                      f"Pointage hors connexion différent du pointage déjà validé — {libelle_seance(seance)}",
                      seance=seance, details=donnees)
    elif issue == Issue.IDENTIQUE:
        journal.noter(acteur, C.POINTAGE, "pointage_hors_connexion_identique",
                      f"Pointage hors connexion identique au pointage validé — {libelle_seance(seance)}", seance=seance)
    return envoi


def motif_ferme(seance):
    """Pourquoi le pointage de la séance n'est pas ouvert (message propre à chaque cause sur la tablette)."""
    if seance.annulee:
        return MOTIF_ANNULEE
    if not seance.est_commencee():
        return MOTIF_PAS_COMMENCEE
    return MOTIF_FERME


def _noter_reception(acteur, envoi, origine, appareil):
    """Chaque envoi reçu est noté au journal : adresse IP (celle de la requête), identifiant de l'appareil, agent qui
    a pointé sur la tablette s'il n'est pas celui qui envoie."""
    seance = envoi.seance
    details = {"issue": envoi.issue, "appareil": appareil or "inconnu",
               "valide_sur_appareil_le": envoi.valide_sur_appareil_le.isoformat()}
    if origine is not None:
        details["agent_origine"] = origine.nom_complet
    if envoi.donnees.get("motif") == APRES_FIN_DE_SESSION:
        details["limite"] = envoi.donnees.get("limite")
        journal.noter(acteur, C.POINTAGE, "pointage_hors_connexion_apres_fin",
                      f"Pointage hors connexion fait sur la tablette après la fin de la session : non enregistré — "
                      f"{libelle_seance(seance)}", seance=seance, details=details)
        return
    if origine is not None:
        resume = (f"Pointage hors connexion laissé sur la tablette au nom de {origine.nom_complet}, envoyé par un "
                  f"collègue depuis cette tablette — {libelle_seance(seance)}")
    else:
        resume = f"Pointage hors connexion reçu — {libelle_seance(seance)}"
    journal.noter(acteur, C.POINTAGE, "pointage_hors_connexion_recu", resume, seance=seance, details=details)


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


def _verrouiller_refuse(envoi):
    envoi = EnvoiHorsConnexion.objects.select_for_update().select_related("seance__activite").get(pk=envoi.pk)
    if envoi.issue != Issue.REFUSE or envoi.resolu_le is not None:
        raise pointage.ErreurPointage("deja_regle", "Cet envoi refusé a déjà été réglé.")
    return envoi


@transaction.atomic
def appliquer_refuse(agent, envoi):
    """MET-02 : un agent qui peut pointer la séance applique au pointage les présences d'un envoi refusé (séance pas
    encore commencée à l'envoi, date limite dépassée…). Sans pointage validé, elles deviennent le pointage ; sinon,
    elles le corrigent (corrections tracées).
    Le pointage doit être ouvert (séance commencée, ni annulée, ni effacée)."""
    envoi = _verrouiller_refuse(envoi)
    seance = envoi.seance
    if not pointage.ouvert(seance):
        raise pointage.ErreurPointage("ferme", {
            MOTIF_ANNULEE: "La séance est annulée : ce pointage ne peut pas être appliqué.",
            MOTIF_PAS_COMMENCEE: "La séance n’a pas encore commencé : ce pointage ne peut pas encore être appliqué.",
        }.get(motif_ferme(seance), "Le pointage de cette séance n’est pas ouvert."))
    presences = _par_identifiant(envoi.donnees.get("presences") or {})
    feuille = pointage.feuille_de(seance)
    if feuille is None:
        feuille = pointage.valider(agent, seance, presences, source=FeuillePointage.Source.HORS_CONNEXION,
                                   valide_le=envoi.valide_sur_appareil_le)
        a_verifier = _a_verifier(feuille, presences)
        if a_verifier:
            envoi.donnees["a_verifier"] = a_verifier
    else:
        pointage.corriger(agent, seance, presences)
    envoi.issue = Issue.REPRIS
    envoi.resolu_le = timeutils.now()
    envoi.resolu_par = agent
    envoi.save()
    journal.noter(agent, C.POINTAGE, "envoi_refuse_applique",
                  f"Pointage hors connexion refusé, appliqué au pointage — {libelle_seance(seance)}", seance=seance,
                  details={"envoye_par": envoi.agent.nom_complet if envoi.agent else "",
                           "motif": envoi.donnees.get("motif", "")})
    return envoi


@transaction.atomic
def laisser_refuse(agent, envoi):
    """L'agent laisse de côté un envoi refusé : il reste gardé (journal), sans changer le pointage."""
    envoi = _verrouiller_refuse(envoi)
    envoi.resolu_le = timeutils.now()
    envoi.resolu_par = agent
    envoi.save(update_fields=["resolu_le", "resolu_par"])
    journal.noter(agent, C.POINTAGE, "envoi_refuse_laisse",
                  f"Pointage hors connexion refusé, laissé de côté — {libelle_seance(envoi.seance)}",
                  seance=envoi.seance)
    return envoi
