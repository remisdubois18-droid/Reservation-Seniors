"""Comptes des agents et droits (section 9) : création, réglage des droits, garde-fous, journal.

Garde-fou : il reste toujours au moins un compte actif qui peut gérer les comptes et les droits (sinon plus
personne ne pourrait corriger une erreur de réglage sans passer par le serveur).
"""

from django.db import transaction

from accounts.mails import envoyer_bienvenue_externe, envoyer_lien_mot_de_passe
from core import journal
from core.journal import C
from core.models import CHAMPS_DROITS, Agent, DroitSecteur, Intervenant, ModeConnexion, ModeleDroits, Niveau


class ErreurCompte(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


def _gestionnaires_restants(sauf):
    """Vrai s'il reste un autre compte actif capable de gérer les comptes. Verrouille ces comptes jusqu'à la fin de
    la transaction : deux retraits de droits simultanés ne peuvent pas laisser zéro gestionnaire."""
    autres = list(
        Agent.objects.select_for_update()
        .filter(is_active=True, comptes=True, seulement_ses_seances=False)
        .exclude(pk=sauf.pk)
        .order_by("pk")
        .values_list("pk", flat=True)
    )
    return bool(autres)


@transaction.atomic
def creer(par, email, nom_complet, modele, mode=ModeConnexion.LOCAL, identifiant_externe=""):
    email = email.strip().lower()
    if Agent.objects.filter(email__iexact=email).exists():
        raise ErreurCompte("Un compte existe déjà avec cette adresse e-mail.")
    if mode != ModeConnexion.LOCAL and not identifiant_externe:
        raise ErreurCompte("L’identifiant dans l’annuaire ou chez Microsoft est obligatoire pour ce mode de connexion.")
    agent = Agent(email=email, nom_complet=nom_complet.strip(), mode_connexion=mode,
                  identifiant_externe=identifiant_externe if mode != ModeConnexion.LOCAL else "")
    agent.appliquer_modele(modele)
    agent.set_unusable_password()
    agent.save()
    mode_libelle = agent.get_mode_connexion_display()
    journal.noter(par, C.COMPTE, "compte_cree", f"Compte créé (profil {modele.nom}, {mode_libelle})",
                  cible_agent=agent)
    return agent


def envoyer_acces(agent):
    if agent.mode_connexion == ModeConnexion.LOCAL:
        envoyer_lien_mot_de_passe(agent, invitation=True)
    else:
        envoyer_bienvenue_externe(agent)


@transaction.atomic
def creer_acces_intervenant(par, intervenant, email):
    """« Donner un accès pointage seul à un intervenant » : compte au profil intervenant, relié à l'intervenant."""
    if intervenant.compte_id:
        raise ErreurCompte("Cet intervenant a déjà un compte.")
    agent = creer(par, email, intervenant.nom, ModeleDroits.objects.get(code="intervenant"))
    intervenant.compte = agent
    intervenant.save(update_fields=["compte"])
    journal.noter(par, C.COMPTE, "acces_intervenant",
                  f"Accès « pointage seul » donné à l’intervenant {intervenant.nom}", cible_agent=agent)
    return agent


@transaction.atomic
def regler_droits(par, agent, droits, secteurs, modele=None):
    """`droits` : valeurs des CHAMPS_DROITS ; `secteurs` : {("ensemble"|"activite", id): niveau ou None}."""
    agent = Agent.objects.select_for_update().get(pk=agent.pk)
    avant = agent.droits_dict()
    for champ in CHAMPS_DROITS:
        if champ in droits:
            setattr(agent, champ, droits[champ])
    perd_gestion = avant["comptes"] and (not agent.comptes or agent.seulement_ses_seances)
    if perd_gestion and not _gestionnaires_restants(agent):
        raise ErreurCompte("Il doit rester au moins une personne qui peut gérer les comptes et les droits.")
    if modele is not None:
        agent.profil = modele
        agent.profil_ajuste = agent.droits_dict() != modele.droits_dict()
    elif agent.profil is not None:
        agent.profil_ajuste = agent.droits_dict() != agent.profil.droits_dict()
    agent.save()
    changements = {c: {"avant": avant[c], "apres": getattr(agent, c)} for c in CHAMPS_DROITS
                   if avant[c] != getattr(agent, c)}
    anciens = {(("ensemble", d.ensemble_id) if d.ensemble_id else ("activite", d.activite_id)): d.niveau
               for d in agent.droits_secteurs.all()}
    for (genre, pk), niveau in secteurs.items():
        if anciens.get((genre, pk)) == niveau:
            continue
        DroitSecteur.objects.filter(agent=agent, **{f"{genre}_id": pk}).delete()
        if niveau in Niveau.values:
            DroitSecteur.objects.create(agent=agent, niveau=niveau, **{f"{genre}_id": pk})
        changements[f"secteur {genre} {pk}"] = {"avant": anciens.get((genre, pk)), "apres": niveau}
    if changements:
        journal.noter(par, C.COMPTE, "droits_modifies", "Droits modifiés", cible_agent=agent, details=changements)
    return changements


@transaction.atomic
def appliquer_modele(par, agent, modele):
    """Applique un profil préréglé : remplace tous les réglages ET efface les exceptions par secteur."""
    droits = modele.droits_dict()
    agent.droits_secteurs.all().delete()
    return regler_droits(par, agent, droits, {}, modele=modele)


@transaction.atomic
def activer(par, agent, actif):
    if not actif:
        if agent.pk == getattr(par, "pk", None):
            raise ErreurCompte("Vous ne pouvez pas désactiver votre propre compte.")
        if agent.comptes and not agent.seulement_ses_seances and not _gestionnaires_restants(agent):
            raise ErreurCompte("Il doit rester au moins une personne qui peut gérer les comptes et les droits.")
    agent.is_active = actif
    agent.save(update_fields=["is_active"])
    journal.noter(par, C.COMPTE, "compte_active" if actif else "compte_desactive",
                  "Compte réactivé" if actif else "Compte désactivé", cible_agent=agent)


@transaction.atomic
def modifier_identite(par, agent, nom_complet, email, mode, identifiant_externe):
    email = email.strip().lower()
    if Agent.objects.filter(email__iexact=email).exclude(pk=agent.pk).exists():
        raise ErreurCompte("Un autre compte utilise déjà cette adresse e-mail.")
    if mode != ModeConnexion.LOCAL and not identifiant_externe:
        raise ErreurCompte("L’identifiant dans l’annuaire ou chez Microsoft est obligatoire pour ce mode de connexion.")
    changements = {}
    for champ, valeur in (("nom_complet", nom_complet.strip()), ("email", email), ("mode_connexion", mode),
                          ("identifiant_externe", identifiant_externe if mode != ModeConnexion.LOCAL else "")):
        if getattr(agent, champ) != valeur:
            changements[champ] = {"avant": getattr(agent, champ), "apres": valeur}
            setattr(agent, champ, valeur)
    if "mode_connexion" in changements:
        agent.set_unusable_password()
    agent.save()
    if changements:
        journal.noter(par, C.COMPTE, "compte_modifie", "Identité ou mode de connexion modifié", cible_agent=agent,
                      details=changements)
    return changements


@transaction.atomic
def modifier_modele(par, modele, droits):
    avant = modele.droits_dict()
    for champ in CHAMPS_DROITS:
        setattr(modele, champ, droits[champ])
    modele.save()
    changements = {c: {"avant": avant[c], "apres": droits[c]} for c in CHAMPS_DROITS if avant[c] != droits[c]}
    if changements:
        journal.noter(par, C.COMPTE, "modele_droits_modifie", f"Profil préréglé « {modele.nom} » modifié",
                      details=changements)
    return changements


def intervenants_sans_compte():
    return Intervenant.objects.filter(actif=True, compte__isnull=True)
