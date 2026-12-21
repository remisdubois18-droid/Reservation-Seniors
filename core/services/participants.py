"""Fiches des participants et adhésions annuelles (RG-24, RG-25), avec journal."""

import calendar
import datetime as dt

from django.db import transaction

from core import journal, timeutils
from core.journal import C
from core.models import AContacter, Adhesion, EmailEnFile, Parametres, Participant
from core.services import inscriptions as regles
from core.services import lien_personnel

# RG-25 : « à partir de mi-décembre », les agents préparent le renouvellement de l'année suivante. La date exacte
# (15 décembre par défaut) se règle dans les paramètres.

CHAMPS_FICHE = ("nom", "prenom", "email", "telephone", "note")


def annee_courante():
    return timeutils.today().year


def date_ouverture_renouvellement(annee=None):
    annee = annee or annee_courante()
    p = Parametres.charger()
    jour = min(p.renouvellement_jour, calendar.monthrange(annee, p.renouvellement_mois)[1])  # 31 juin → 30 juin
    return dt.date(annee, p.renouvellement_mois, jour)


def renouvellement_ouvert(jour=None):
    jour = jour or timeutils.today()
    return jour >= date_ouverture_renouvellement(jour.year)


def adhesion(participant, annee=None):
    return (
        Adhesion.objects.filter(participant=participant, annee=annee or annee_courante())
        .prefetch_related("formules")
        .first()
    )


def homonymes(nom, prenom, sauf=None):
    qs = Participant.objects.filter(nom__iexact=nom.strip(), prenom__iexact=prenom.strip(), anonymise_le__isnull=True)
    if sauf is not None:
        qs = qs.exclude(pk=sauf.pk)
    return qs


@transaction.atomic
def creer(agent, donnees, formules):
    participant = Participant.objects.create(cree_par=agent, **{c: donnees.get(c, "") for c in CHAMPS_FICHE})
    nouvelle = Adhesion.objects.create(participant=participant, annee=annee_courante())
    nouvelle.formules.set(formules)
    journal.noter(agent, C.FICHE, "fiche_creee",
                  f"Fiche créée, adhésion {nouvelle.annee} ({', '.join(f.nom for f in formules)})",
                  participant=participant)
    return participant


def _e_mails_en_file_vers_la_nouvelle_adresse(participant):
    """E-mails pas encore partis : vers la nouvelle adresse (le nouveau lien y est déjà) ; adresse retirée : plus
    envoyés, et la personne passe à « À contacter » pour les messages d'information."""
    from core.services import emails

    for message in EmailEnFile.objects.select_for_update().filter(
        participant=participant, est_copie=False, statut=EmailEnFile.Statut.A_ENVOYER
    ):
        if participant.email:
            message.destinataire = participant.email
            message.save(update_fields=["destinataire"])
            continue
        message.statut = EmailEnFile.Statut.INUTILE
        message.save(update_fields=["statut"])
        if message.code in emails.INFORMATION:
            AContacter.objects.create(participant=participant, seance=message.seance,
                                      raison=emails.RAISON_DU_CODE[message.code], detail="Adresse e-mail retirée")


def _refuser_si_limitee(participant):
    """Utilisation des données limitée (RGP-13) : fiche en lecture seule. Relu en base après le verrou de la fiche :
    une limitation posée pendant que l'écran était ouvert compte."""
    if Participant.objects.filter(pk=participant.pk, limitee_le__isnull=False).exists():
        raise ValueError("Utilisation des données limitée : fiche en lecture seule.")


@transaction.atomic
def modifier(agent, participant, donnees, formules=None):
    """Modifie la fiche (et les formules de l'adhésion de l'année) ; journalise avant / après."""
    regles.verrouiller_personnes([participant.pk], attentes=True)  # avant relancer_attentes (ordre des verrous)
    if not participant.actif:
        raise ValueError("Fiche désactivée : lecture seule.")
    _refuser_si_limitee(participant)
    avant_apres = {}
    for champ in CHAMPS_FICHE:
        if champ not in donnees:  # champ non présenté à l'agent (coordonnées masquées) : inchangé
            continue
        nouveau = donnees[champ]
        if getattr(participant, champ) != nouveau:
            # Le journal garde QUELS champs ont changé, pas leur contenu (données personnelles).
            avant_apres[champ] = "modifié"
            setattr(participant, champ, nouveau)
    if "email" in avant_apres:
        # Adresse corrigée ou retirée : le lien envoyé à l'ancienne adresse (peut-être celle de quelqu'un d'autre)
        # ne fonctionne plus ; un nouveau part avec le prochain e-mail. La fiche est verrouillée d'abord : un e-mail
        # préparé en même temps est mis en file soit avant (et il est redirigé ci-dessous), soit après, avec la
        # nouvelle adresse (lien_personnel.pour_un_email revérifie le jeton en l'écrivant).
        # Les e-mails en échec, adressés à l'ancienne adresse, gardent l'ancien lien, inutilisable.
        lien_personnel.rendre_inutilisable(participant, renvoyables=False)
        avant_apres["lien_annulation"] = "renouvelé"
        _e_mails_en_file_vers_la_nouvelle_adresse(participant)
    participant.save()
    if formules is not None:
        adh = adhesion(participant)
        if adh is None:
            adh = Adhesion.objects.create(participant=participant, annee=annee_courante())
        anciennes = sorted(f.nom for f in adh.formules.all())
        nouvelles = sorted(f.nom for f in formules)
        if anciennes != nouvelles:
            adh.formules.set(formules)
            avant_apres["formules"] = {"avant": anciennes, "apres": nouvelles}
    if avant_apres:
        journal.noter(agent, C.FICHE, "fiche_modifiee", "Fiche modifiée", participant=participant, details=avant_apres)
    if "formules" in avant_apres:
        regles.relancer_attentes(participant, agent)
    return avant_apres


@transaction.atomic
def renouveler(agent, participant, formules, annee_suivante=None):
    """RG-25 : marque la fiche « renouvelée pour l'année suivante » ; l'adhésion en cours reste active."""
    regles.verrouiller_personnes([participant.pk], attentes=True)  # avant relancer_attentes (ordre des verrous)
    annee_suivante = annee_suivante or annee_courante() + 1
    _refuser_si_limitee(participant)
    if not participant.actif:
        raise ValueError("Fiche désactivée.")
    suivante, _ = Adhesion.objects.get_or_create(participant=participant, annee=annee_suivante)
    suivante.statut = Adhesion.Statut.ACTIVE
    suivante.save()
    suivante.formules.set(formules)
    actuelle = Adhesion.objects.filter(participant=participant, annee=annee_suivante - 1).first()
    if actuelle is not None and actuelle.statut == Adhesion.Statut.ACTIVE:
        actuelle.statut = Adhesion.Statut.RENOUVELEE
        actuelle.renouvelee_le = timeutils.now()
        actuelle.renouvelee_par = agent
        actuelle.save()
    journal.noter(agent, C.FICHE, "adhesion_renouvelee",
                  f"Renouvelée pour {annee_suivante} ({', '.join(f.nom for f in formules)})", participant=participant)
    regles.relancer_attentes(participant, agent)
    return suivante


@transaction.atomic
def annuler_renouvellement(agent, participant, annee_suivante=None):
    annee_suivante = annee_suivante or annee_courante() + 1
    Adhesion.objects.filter(participant=participant, annee=annee_suivante).delete()
    Adhesion.objects.filter(
        participant=participant, annee=annee_suivante - 1, statut=Adhesion.Statut.RENOUVELEE
    ).update(statut=Adhesion.Statut.ACTIVE, renouvelee_le=None, renouvelee_par=None)
    journal.noter(agent, C.FICHE, "renouvellement_annule", f"Renouvellement pour {annee_suivante} annulé",
                  participant=participant)


@transaction.atomic
def reactiver(agent, participant, formules):
    """Une fiche désactivée redevient active avec une adhésion pour l'année en cours (si le réglage le permet)."""
    regles.verrouiller_personnes([participant.pk], attentes=True)  # avant relancer_attentes (ordre des verrous)
    if participant.anonymise_le:
        raise ValueError("Fiche anonymisée.")
    _refuser_si_limitee(participant)
    participant.actif = True
    participant.desactive_le = None
    participant.save()
    adh, _ = Adhesion.objects.get_or_create(participant=participant, annee=annee_courante())
    adh.statut = Adhesion.Statut.ACTIVE
    adh.save()
    adh.formules.set(formules)
    journal.noter(agent, C.FICHE, "fiche_reactivee", f"Fiche réactivée, adhésion {adh.annee}", participant=participant)
    regles.relancer_attentes(participant, agent)
    return participant


@transaction.atomic
def marquer_prevenu(agent, ligne):
    """Ligne « À contacter » : la personne a été prévenue (par téléphone…). Notée au journal dans la même
    transaction ; une ligne déjà marquée (par un collègue au même moment) ne l'est pas deux fois. Renvoie False dans
    ce cas."""
    ligne = AContacter.objects.select_for_update(of=("self",)).select_related("participant", "seance").get(pk=ligne.pk)
    if ligne.prevenu_le is not None:
        return False
    ligne.prevenu_le = timeutils.now()
    ligne.prevenu_par = getattr(agent, "user", agent)
    ligne.save(update_fields=["prevenu_le", "prevenu_par"])
    journal.noter(agent, C.EMAIL, "prevenu", f"Prévenu(e) : {ligne.get_raison_display()}",
                  participant=ligne.participant, seance=ligne.seance)
    return True
