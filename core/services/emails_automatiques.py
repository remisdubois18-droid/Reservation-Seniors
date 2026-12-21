"""E-mails créés par l'administration (Administration → Régler les e-mails → Créer un e-mail).

- « À l'inscription » : quand une personne devient inscrite à une séance (inscription, inscription chaque semaine —
  un seul e-mail pour toute la série —, confirmation d'une inscription « à confirmer », passage depuis la liste
  d'attente). Jamais pour une séance déjà commencée.
- « Avant la séance » : un délai (heures ou jours) avant le début de chaque séance où la personne est inscrite. Une
  personne inscrite après ce moment le reçoit aussitôt, tant que la séance n'a pas commencé.
- « Après la séance » : un délai après la fin de la séance, aux inscrits, aux personnes pointées présentes ou aux
  personnes pointées absentes. Sans pointage validé, l'e-mail attend le pointage, au plus RETARD_MAX après l'heure
  prévue. Jamais pour une séance dont l'heure d'envoi précède la mise en service de l'e-mail : le créer ne l'envoie
  pas pour tout l'historique.

Chaque envoi est noté (EnvoiAutomatique) : un même e-mail ne part jamais deux fois pour une personne et une séance.
Comme les autres, ces e-mails ne partent qu'aux personnes actives qui ont une adresse, passent par la file d'envoi
(nouvelles tentatives, suivi) et ne remplacent pas un appel : rien n'est ajouté à « À contacter ».
"""

import datetime as dt

from django.db import transaction
from django.db.models import Exists, OuterRef, Q

from core import journal, timeutils
from core.journal import C
from core.models import (
    EmailAutomatique,
    EmailEnFile,
    EnvoiAutomatique,
    Inscription,
    LignePointage,
    Parametres,
    Seance,
)
from core.models.parametres import PREFIXE_AUTOMATIQUE
from core.services import emails, textes_emails

Moment = EmailAutomatique.Moment
Unite = EmailAutomatique.Unite
Destinataires = EmailAutomatique.Destinataires
Portee = EmailAutomatique.Portee

# Après la séance : l'e-mail attend le pointage au plus une semaine ; au-delà, il n'a plus de sens.
RETARD_MAX = dt.timedelta(days=7)
DELAI_MAX = {Unite.HEURES: 168, Unite.JOURS: 60}

REPERES = (
    "prenom", "nom", "activite", "date", "heure", "heure_fin", "lieu", "service", "telephone_service", "seances",
    "annulation",
)
AIDE_REPERES = {
    **emails.AIDE_REPERES,
    "date": "date de la séance (à l’inscription chaque semaine : la première)",
    "seances": "séances concernées, une ligne par séance (à l’inscription chaque semaine : toutes celles de la "
    "série)",
}
DESTINATAIRES_PHRASE = {
    Destinataires.INSCRITS: "à toutes les personnes inscrites",
    Destinataires.PRESENTS: "aux personnes venues (pointées présentes)",
    Destinataires.ABSENTS: "aux personnes inscrites qui ne sont pas venues (pointées absentes)",
}


def reperes(moment):
    """Repères utilisables : le lien d'annulation n'a plus de sens après la séance."""
    return tuple(r for r in REPERES if not (moment == Moment.APRES and r == "annulation"))


def est_automatique(code):
    return bool(code) and code.startswith(PREFIXE_AUTOMATIQUE)


def pk_du_code(code):
    if not est_automatique(code):
        return None
    try:
        return int(code.removeprefix(PREFIXE_AUTOMATIQUE))
    except ValueError:
        return None


def email_du_code(code):
    pk = pk_du_code(code)
    return EmailAutomatique.objects.filter(pk=pk).first() if pk else None


def libelles():
    """Libellé de chaque code d'e-mail pour le suivi : e-mails prévus, lien de pointage et e-mails créés."""
    crees = {f"{PREFIXE_AUTOMATIQUE}{pk}": nom for pk, nom in EmailAutomatique.objects.values_list("pk", "nom")}
    return {**emails.LIBELLES_CODE, **crees}


def libelle(code, table):
    if code in table:
        return table[code]
    return "E-mail créé par l’administration (supprimé depuis)" if est_automatique(code) else "E-mail"


# --- Réglages lisibles -----------------------------------------------------------------------------------------


def duree(email):
    if not email.delai or email.moment == Moment.INSCRIPTION:
        return dt.timedelta(0)
    return dt.timedelta(days=email.delai) if email.unite == Unite.JOURS else dt.timedelta(hours=email.delai)


def texte_delai(email):
    if email.unite == Unite.JOURS:
        return f"{email.delai} jour" + ("s" if email.delai > 1 else "")
    return f"{email.delai} heure" + ("s" if email.delai > 1 else "")


def quand(email):
    if email.moment == Moment.INSCRIPTION:
        return ("Quand la personne est inscrite à une séance (un seul e-mail pour une inscription chaque semaine), "
                "y compris depuis la liste d’attente.")
    if email.moment == Moment.AVANT:
        return f"{texte_delai(email)} avant le début de chaque séance, à toutes les personnes inscrites."
    return f"{texte_delai(email)} après la fin de chaque séance, {DESTINATAIRES_PHRASE[email.destinataires]}."


def _liste(noms, maximum=4):
    noms = list(noms)
    if len(noms) <= maximum:
        return ", ".join(noms)
    return f"{', '.join(noms[:maximum])} et {len(noms) - maximum} autre(s)"


def activites_concernees(email):
    if email.portee == Portee.SITES:
        noms = [s.nom for s in email.sites.all()]
        return f"Activités du site : {_liste(noms)}" if noms else "Aucun site choisi : rien n’est envoyé"
    if email.portee == Portee.ACTIVITES:
        noms = [a.nom for a in email.activites.all()]
        return f"Activités : {_liste(noms)}" if noms else "Aucune activité choisie : rien n’est envoyé"
    return "Toutes les activités"


# --- Activités concernées ----------------------------------------------------------------------------------------


def concerne(email, activite):
    if email.portee == Portee.SITES:
        return activite.ensemble_id in {s.pk for s in email.sites.all()}
    if email.portee == Portee.ACTIVITES:
        return activite.pk in {a.pk for a in email.activites.all()}
    return True


def _filtre(email, chemin):
    """Filtre des activités concernées ; `chemin` mène à l'activité (« seance__activite »…)."""
    if email.portee == Portee.SITES:
        return Q(**{f"{chemin}__ensemble__in": [s.pk for s in email.sites.all()]})
    if email.portee == Portee.ACTIVITES:
        return Q(**{f"{chemin}__in": [a.pk for a in email.activites.all()]})
    return Q()


def actifs(moment):
    return EmailAutomatique.objects.filter(actif=True, moment=moment).prefetch_related("sites", "activites")


def _reserver(email, participant, seance, maintenant):
    """Note l'envoi avant de le mettre en file ; False s'il a déjà été fait."""
    _, cree = EnvoiAutomatique.objects.get_or_create(
        email=email, participant=participant, seance=seance, defaults={"le": maintenant}
    )
    return cree


def _utc(instant):
    return instant.astimezone(dt.UTC)


# --- À l'inscription ---------------------------------------------------------------------------------------------


def a_l_inscription(participant, inscriptions):
    """Inscriptions devenues effectives (une seule, ou toute une série) : un e-mail par e-mail créé concerné."""
    inscrites = [
        i for i in inscriptions if i.statut == Inscription.Statut.INSCRIT and not i.seance.est_commencee()
    ]
    if not inscrites or not participant.email or not participant.actif:
        return []
    maintenant = timeutils.now()
    envoyes = []
    for email in actifs(Moment.INSCRIPTION):
        concernees = sorted(
            (i for i in inscrites if concerne(email, i.seance.activite)),
            key=lambda i: (i.seance.date, i.seance.heure_debut),
        )
        nouvelles = [i for i in concernees if _reserver(email, participant, i.seance, maintenant)]
        if not nouvelles:
            continue
        message = emails.mettre_en_file(
            participant, nouvelles[0].seance, email.code, modele=email, derniere_seance=nouvelles[-1].seance.date,
            seances="\n".join(emails.ligne_seance(i.seance) for i in nouvelles),
        )
        if message is not None:
            envoyes.append(message)
    return envoyes


# --- Avant et après la séance (commande envoyer_emails, chaque minute) -----------------------------------------


def preparer(limite=500):
    """Met en file les e-mails « avant » et « après la séance » dus ; renvoie leur nombre."""
    maintenant = _utc(timeutils.now())
    nombre = _preparer_avant(maintenant, limite)
    return nombre + _preparer_apres(maintenant, max(limite - nombre, 0))


def _deja_envoye(email, chemin_seance):
    return Exists(EnvoiAutomatique.objects.filter(
        email=email, participant=OuterRef("participant"), seance=OuterRef(chemin_seance)
    ))


def _preparer_avant(maintenant, limite):
    nombre = 0
    local = maintenant.astimezone(timeutils.PARIS)
    for email in actifs(Moment.AVANT):
        if nombre >= limite:
            break
        horizon = maintenant + duree(email)
        candidates = (
            Inscription.objects.filter(
                statut=Inscription.Statut.INSCRIT,
                participant__actif=True,
                seance__statut=Seance.Statut.PREVUE,
                seance__date__lte=horizon.astimezone(timeutils.PARIS).date(),
            )
            .filter(
                Q(seance__date__gt=local.date()) | Q(seance__date=local.date(), seance__heure_debut__gt=local.time())
            )
            .filter(_filtre(email, "seance__activite"))
            .exclude(participant__email="")
            .exclude(_deja_envoye(email, "seance"))
            .select_related("participant", "seance")
            .order_by("seance__date", "seance__heure_debut")
        )
        for inscription in candidates[: limite - nombre]:
            if not maintenant < inscription.seance.debut <= horizon:
                continue
            with transaction.atomic():
                # Séance relue sous verrou, comme pour le rappel : l'e-mail porte l'horaire et le lieu à jour.
                seance = (
                    Seance.objects.select_for_update(of=("self",)).select_related("activite", "lieu")
                    .filter(pk=inscription.seance_id).first()
                )
                if seance is None or seance.statut != Seance.Statut.PREVUE or not maintenant < seance.debut <= horizon:
                    continue
                if not Inscription.objects.filter(pk=inscription.pk, statut=Inscription.Statut.INSCRIT).exists():
                    continue
                if inscription.participant.limitee_le is not None:
                    continue  # utilisation limitée (RGP-13) : rien de réservé, l'e-mail part si elle est levée à temps
                if not _reserver(email, inscription.participant, seance, maintenant):
                    continue
                if emails.mettre_en_file(inscription.participant, seance, email.code, modele=email):
                    nombre += 1
    return nombre


def _preparer_apres(maintenant, limite):
    nombre = 0
    for email in actifs(Moment.APRES):
        if nombre >= limite or email.actif_depuis is None:
            continue
        delai = duree(email)
        depuis = max(_utc(email.actif_depuis), maintenant - RETARD_MAX)
        # Séances dont l'heure d'envoi (fin + délai) tombe entre « depuis » et maintenant.
        premier_jour = (depuis - delai).astimezone(timeutils.PARIS).date()
        dernier_jour = (maintenant - delai).astimezone(timeutils.PARIS).date()
        if dernier_jour < premier_jour:
            continue
        if email.destinataires == Destinataires.INSCRITS:
            chemin, base = "seance", Inscription.objects.filter(statut=Inscription.Statut.INSCRIT)
        else:
            chemin = "feuille__seance"
            base = LignePointage.objects.filter(present=email.destinataires == Destinataires.PRESENTS)
        lignes = (
            base.filter(**{
                f"{chemin}__statut": Seance.Statut.PREVUE,
                f"{chemin}__date__gte": premier_jour,
                f"{chemin}__date__lte": dernier_jour,
            }, participant__actif=True)
            .filter(_filtre(email, f"{chemin}__activite"))
            .exclude(participant__email="")
            .exclude(_deja_envoye(email, chemin))
            .select_related("participant", f"{chemin}__activite", f"{chemin}__lieu")
            .order_by(f"{chemin}__date", f"{chemin}__heure_fin")
        )
        for ligne in lignes[: limite - nombre]:
            seance = ligne.seance if chemin == "seance" else ligne.feuille.seance
            if not depuis <= _utc(seance.fin) + delai <= maintenant:
                continue
            if ligne.participant.limitee_le is not None:
                continue  # utilisation limitée (RGP-13) : rien de réservé
            with transaction.atomic():
                if not _reserver(email, ligne.participant, seance, maintenant):
                    continue
                if emails.mettre_en_file(ligne.participant, seance, email.code, modele=email):
                    nombre += 1
    return nombre


# --- Au moment d'envoyer, et quand une séance change -----------------------------------------------------------


def encore_utile(message):
    """Un e-mail resté en file ne part plus si l'e-mail a été supprimé ou suspendu ; « avant la séance », ni si la
    séance a commencé ou est annulée, ni si la personne n'y est plus inscrite."""
    email = email_du_code(message.code)
    if email is None or not email.actif:
        return False
    if email.moment == Moment.AVANT:
        return emails.rappel_encore_utile(message)
    return True


def apres_la_seance(code):
    email = email_du_code(code)
    return email is not None and email.moment == Moment.APRES


def oublier_avant(seance):
    """Séance modifiée : un e-mail « avant la séance » encore en file (ancien horaire, ancien lieu) ne part plus ; il
    est refait à la passe suivante avec la séance à jour."""
    codes = {e.code: e.pk for e in EmailAutomatique.objects.filter(moment=Moment.AVANT)}
    if not codes:
        return
    en_file = EmailEnFile.objects.filter(code__in=codes, seance=seance, statut=EmailEnFile.Statut.A_ENVOYER)
    for code, participant_id in set(en_file.values_list("code", "participant_id")):
        EnvoiAutomatique.objects.filter(email_id=codes[code], participant_id=participant_id, seance=seance).delete()
    en_file.update(statut=EmailEnFile.Statut.INUTILE)


def retirer_de_la_file(email):
    """E-mail supprimé ou suspendu : ce qui attend encore dans la file ne part pas."""
    return EmailEnFile.objects.filter(code=email.code, statut=EmailEnFile.Statut.A_ENVOYER).update(
        statut=EmailEnFile.Statut.INUTILE
    )


# --- Création, réglages, suppression (Régler les e-mails → Créer un e-mail) -------------------------------------

REGLAGES = ("nom", "moment", "delai", "unite", "destinataires", "portee", "actif", "copie_service")


def etat(email):
    """Réglages lisibles de l'e-mail tel qu'il est en base, relevés AVANT la modification pour noter au journal ce
    qui change (None pour un nouvel e-mail)."""
    if email is None or email.pk is None:
        return None
    lisible = {champ: getattr(email, champ) for champ in REGLAGES}
    for champ in ("moment", "unite", "destinataires", "portee"):
        lisible[champ] = getattr(email, f"get_{champ}_display")()
    lisible["sites"] = ", ".join(sorted(s.nom for s in email.sites.all()))
    lisible["activites"] = ", ".join(sorted(a.nom for a in email.activites.all()))
    lisible["texte"] = (email.sujet, email.corps)
    return lisible


@transaction.atomic
def enregistrer(par, email, avant, enregistrer_liens=None):
    """Enregistre l'e-mail créé ou modifié (`email` pas encore enregistré, `avant` = etat() relevé avant la
    modification, None pour une création), et note au journal, dans la même transaction, la création ou ce qui
    change. `enregistrer_liens` : enregistre les sites et activités choisis, une fois l'e-mail enregistré.

    Mise en service (création, réactivation, nouveau moment) : « après la séance » ne part que pour les séances dont
    l'heure d'envoi vient ensuite. Nouveau moment : l'historique des envois repart de zéro. Suspendu : ce qui attend
    dans la file ne part pas."""
    agent = getattr(par, "user", par)
    if avant is None:
        email.cree_par = agent
    email.modifie_par = agent
    moment_change = avant is not None and avant["moment"] != email.get_moment_display()
    if email.actif and (avant is None or not avant["actif"] or moment_change):
        email.actif_depuis = timeutils.now()
    email.save()
    if enregistrer_liens is not None:
        enregistrer_liens()
    if moment_change:
        EnvoiAutomatique.objects.filter(email=email).delete()
    if not email.actif:
        retirer_de_la_file(email)
    if avant is None:
        # DRO-06 : objet et texte au journal ; avis aux administrateurs et au DPO.
        journal.noter(par, C.PARAMETRES, "email_automatique_cree", f"E-mail « {email.nom} » créé",
                      details={"quand": quand(email), "activites": activites_concernees(email), "envoye": email.actif,
                               **textes_emails.details_texte(None, None, email.sujet, email.corps)})
        textes_emails.prevenir(par, f"E-mail « {email.nom} » créé", sujet_apres=email.sujet,
                               texte_apres=email.corps, ou="Administration, Régler les e-mails")
        return email
    apres = etat(email)
    changes = {champ: [avant[champ], apres[champ]] for champ in apres
               if champ != "texte" and avant[champ] != apres[champ]}
    if changes:
        journal.noter(par, C.PARAMETRES, "email_automatique_modifie",
                      f"Réglages de l’e-mail « {email.nom} » modifiés", details=changes)
    if avant["texte"] != apres["texte"]:
        (sujet_avant, corps_avant), (sujet_apres, corps_apres) = avant["texte"], apres["texte"]
        resume = f"Texte de l’e-mail « {email.nom} » modifié"
        journal.noter(par, C.PARAMETRES, "texte_email_modifie", resume,
                      details=textes_emails.details_texte(sujet_avant, corps_avant, sujet_apres, corps_apres))
        textes_emails.prevenir(par, resume, sujet_avant=sujet_avant, texte_avant=corps_avant,
                               sujet_apres=sujet_apres, texte_apres=corps_apres,
                               ou="Administration, Régler les e-mails")
    return email


@transaction.atomic
def supprimer(par, email):
    """Supprime l'e-mail : ce qui attend dans la file ne part pas ; ceux déjà partis restent dans le suivi."""
    retirer_de_la_file(email)
    journal.noter(par, C.PARAMETRES, "email_automatique_supprime", f"E-mail « {email.nom} » supprimé",
                  details={"quand": quand(email), "activites": activites_concernees(email),
                           **textes_emails.details_texte(email.sujet, email.corps, None, None)})
    textes_emails.prevenir(par, f"E-mail « {email.nom} » supprimé", sujet_avant=email.sujet,
                           texte_avant=email.corps, ou="Administration, Régler les e-mails")
    email.delete()


# --- Aperçu dans l'administration ------------------------------------------------------------------------------


def apercu(email):
    """Objet et texte avec des valeurs d'exemple (personne fictive, séance dans deux jours à 10 h)."""
    jour = timeutils.today() + dt.timedelta(days=2)
    activite = None
    if email.portee == Portee.ACTIVITES:
        activite = email.activites.first()
    debut, fin = timeutils.heure_courte(dt.time(10, 0)), timeutils.heure_courte(dt.time(11, 0))
    parametres = Parametres.charger()
    valeurs = {
        "prenom": "Jeanne",
        "nom": "Exemple",
        "activite": activite.nom if activite else "Gym douce",
        "date": timeutils.date_longue(jour),
        "heure": debut,
        "heure_fin": fin,
        "lieu": "Salle 1 – Maison des Aînés, 12 rue des Lilas",
        "service": parametres.nom_service,
        "telephone_service": parametres.telephone_service,
        "seances": f"- {timeutils.date_longue(jour)} de {debut} à {fin}, Salle 1 – Maison des Aînés, 12 rue des Lilas",
        "annulation": "Vous ne pourrez pas venir ? Prévenez-nous avec votre lien personnel, sans compte ni mot de "
        "passe :\n[lien personnel de la personne]\nVotre place pourra être proposée à une autre personne.",
    }
    return emails.objet(email.sujet, valeurs), emails.remplacer(email.corps, valeurs) + emails.pied_donnees()
