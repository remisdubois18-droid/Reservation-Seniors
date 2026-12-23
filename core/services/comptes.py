"""Comptes des agents et droits (section 9) : création, réglage des droits, garde-fous, journal.

Garde-fou : il reste toujours au moins un compte actif qui peut gérer les comptes et les droits (sinon plus
personne ne pourrait corriger une erreur de réglage sans passer par le serveur).
"""

from django.db import transaction

from core import journal, timeutils
from core.journal import C
from core.models import CHAMPS_DROITS, Agent, DroitSecteur, ModeConnexion, ModeleDroits, Niveau
from core.permissions import (
    _rang,
    est_administrateur,
    peut_donner_droits,
    peut_gerer_compte,
    peut_modifier_profil,
    peut_regler_profils,
    refus_gestion,
)
from core.services import activation
from core.services.emails_agents import (
    avertir_compte,
    envoyer_bienvenue_externe,
    envoyer_lien_activation,
    envoyer_lien_mot_de_passe,
)
from core.services.sessions import fermer_toutes_les_sessions


class ErreurCompte(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


# Garde-fous « qui règle qui » (core/permissions.py, version 1.4.2), revérifiés ici quelle que soit la page. `par`
# vaut None pour une commande lancée sur le serveur (createadmin…) : pas de contrôle.
REFUS_DROITS = ("Vous ne pouvez pas donner ces droits : seul l’administrateur donne des droits que vous n’avez pas, "
                "la gestion des comptes avec le journal (Responsable), les paramètres et textes des e-mails, ou les "
                "données personnelles (DPO).")
REFUS_PROFIL = ("Seul l’administrateur modifie ce profil : il donne des droits que vous n’avez pas, la gestion des "
                "comptes avec le journal (Responsable), les paramètres et textes des e-mails, ou les données "
                "personnelles (DPO).")
REFUS_REGLER_PROFILS = ("Les profils sont communs à tout le service : seuls l’administrateur et les responsables les "
                        "créent, les modifient ou les suppriment.")
REFUS_EMAIL = ("Seul l’administrateur change l’adresse e-mail d’un compte, son mode de connexion ou le compte de "
               "l’annuaire ou de Microsoft qui lui est rattaché.")


def _acteur(par):
    return par if isinstance(par, Agent) else None


DERNIER_ADMINISTRATEUR = ("Il doit rester au moins un administrateur (tous les droits) : lui seul crée les comptes DPO "
                          "et règle les comptes administrateurs.")


def _administrateurs_restants(sauf):
    """Vrai s'il reste un autre compte actif administrateur (verrouillé jusqu'à la fin de la transaction)."""
    autres = Agent.objects.select_for_update().filter(is_active=True, comptes=True).exclude(pk=sauf.pk).order_by("pk")
    return any(est_administrateur(a) for a in autres)


def _verifier_compte(par, agent):
    acteur = _acteur(par)
    if acteur is not None and not peut_gerer_compte(acteur, agent):
        raise ErreurCompte(refus_gestion(acteur, agent))


def _verifier_droits(par, droits, secteurs=None):
    acteur = _acteur(par)
    if acteur is not None and not peut_donner_droits(acteur, droits, secteurs):
        raise ErreurCompte(REFUS_DROITS)


def _verifier_profil(par, modele=None):
    """`modele` : profil à modifier ou à supprimer ; None pour un nouveau profil."""
    acteur = _acteur(par)
    if acteur is None:
        return
    if not peut_regler_profils(acteur):
        raise ErreurCompte(REFUS_REGLER_PROFILS)
    if modele is not None and not peut_modifier_profil(acteur, modele):
        raise ErreurCompte(REFUS_PROFIL)


def _gestionnaires_restants(sauf):
    """Vrai s'il reste un autre compte actif capable de gérer les comptes. Verrouille ces comptes jusqu'à la fin de
    la transaction : deux retraits de droits simultanés ne peuvent pas laisser zéro gestionnaire."""
    autres = list(
        Agent.objects.select_for_update()
        .filter(is_active=True, comptes=True)
        .exclude(pk=sauf.pk)
        .order_by("pk")
        .values_list("pk", flat=True)
    )
    return bool(autres)


def _verifier_identifiant(mode, identifiant, sauf=None):
    """Un compte de l'annuaire ou de Microsoft n'est rattaché qu'à un seul compte de l'application."""
    if mode != ModeConnexion.LOCAL and Agent.objects.filter(
            mode_connexion=mode, identifiant_externe=identifiant).exclude(pk=sauf).exists():
        raise ErreurCompte("Ce compte de l’annuaire ou de Microsoft est déjà rattaché à un autre compte.")


@transaction.atomic
def creer(par, email, nom_complet, modele, mode=ModeConnexion.LOCAL, identifiant_externe=""):
    _verifier_droits(par, modele)
    email = email.strip().lower()
    if Agent.objects.filter(email__iexact=email).exists():
        raise ErreurCompte("Un compte existe déjà avec cette adresse e-mail.")
    if mode != ModeConnexion.LOCAL and not identifiant_externe:
        raise ErreurCompte("L’identifiant dans l’annuaire ou chez Microsoft est obligatoire pour ce mode de connexion.")
    _verifier_identifiant(mode, identifiant_externe)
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
    """Met en file l'e-mail d'accès (il part dans la minute) ; renvoie l'EmailEnFile. Si la double authentification
    n'est pas encore activée, l'activation est ouverte pour 72 heures (core/services/activation.py) : invitation à
    choisir son mot de passe, lien d'activation seul si le mot de passe est déjà choisi, ou accès par l'annuaire ou
    Microsoft avec le lien d'activation."""
    if not agent.a_double_authentification:
        activation.ouvrir(agent)
    if agent.mode_connexion == ModeConnexion.LOCAL:
        if agent.has_usable_password() and not agent.a_double_authentification:
            return envoyer_lien_activation(agent)
        return envoyer_lien_mot_de_passe(agent, invitation=True)
    return envoyer_bienvenue_externe(agent)


@transaction.atomic
def renvoyer_acces(par, agent):
    """« Renvoyer le lien d'accès » depuis la fiche du collègue : envoyer_acces, noté au journal dans la même
    transaction. Renvoie l'EmailEnFile."""
    message = envoyer_acces(agent)
    journal.noter(par, C.COMPTE, "acces_renvoye", "Lien d’accès renvoyé", cible_agent=agent)
    return message


def perd_des_droits(avant, apres):
    """Vrai si un droit au moins baisse (droits « sensibles » : leur perte ferme les sessions ouvertes)."""
    return any(_rang(champ, apres[champ]) < _rang(champ, avant[champ]) for champ in CHAMPS_DROITS)


@transaction.atomic
def regler_droits(par, agent, droits, secteurs):
    """`droits` : valeurs des CHAMPS_DROITS ; `secteurs` : {("ensemble"|"activite", id): niveau ou None}."""
    agent = Agent.objects.select_for_update().get(pk=agent.pk)
    _verifier_compte(par, agent)
    if _acteur(par) is not None:
        # Droits et exceptions par secteur tels qu'ils seront après l'enregistrement.
        voulus = {**agent.droits_dict(), **{c: droits[c] for c in CHAMPS_DROITS if c in droits}}
        exceptions = {(("ensemble", d.ensemble_id) if d.ensemble_id else ("activite", d.activite_id)): d.niveau
                      for d in agent.droits_secteurs.all()}
        exceptions.update(secteurs)
        _verifier_droits(par, voulus, exceptions)
    return _enregistrer_droits(par, agent, droits, secteurs)


def _enregistrer_droits(par, agent, droits, secteurs, modele=None, secteurs_retires=False):
    """Suite de regler_droits et d'appliquer_modele : `agent` est verrouillé, et `par` a le droit de le faire (vérifié
    avant). `secteurs_retires` : des exceptions par secteur plus hautes que le nouveau niveau ont été effacées juste
    avant (appliquer_modele) : c'est une perte de droits."""
    avant = agent.droits_dict()
    for champ in CHAMPS_DROITS:
        if champ in droits:
            setattr(agent, champ, droits[champ])
    perd_gestion = avant["comptes"] and not agent.comptes
    if perd_gestion and not _gestionnaires_restants(agent):
        raise ErreurCompte("Il doit rester au moins une personne qui peut gérer les comptes et les droits.")
    if agent.is_active and est_administrateur(avant) and not est_administrateur(agent) \
            and not _administrateurs_restants(agent):
        raise ErreurCompte(DERNIER_ADMINISTRATEUR)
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
    baisse_secteur = False
    for (genre, pk), niveau in secteurs.items():
        if anciens.get((genre, pk)) == niveau:
            continue
        # Niveau réel sur ce secteur avant et après (sans exception : le niveau général).
        reel_avant = anciens.get((genre, pk)) or avant["niveau_general"]
        reel_apres = niveau if niveau in Niveau.values else agent.niveau_general
        baisse_secteur |= _rang("niveau_general", reel_apres) < _rang("niveau_general", reel_avant)
        DroitSecteur.objects.filter(agent=agent, **{f"{genre}_id": pk}).delete()
        if niveau in Niveau.values:
            DroitSecteur.objects.create(agent=agent, niveau=niveau, **{f"{genre}_id": pk})
        changements[f"secteur {genre} {pk}"] = {"avant": anciens.get((genre, pk)), "apres": niveau}
    if changements:
        journal.noter(par, C.COMPTE, "droits_modifies", "Droits modifiés", cible_agent=agent, details=changements)
    if perd_des_droits(avant, agent.droits_dict()) or baisse_secteur or secteurs_retires:
        fermer_toutes_les_sessions(agent, par, "droits retirés")
    return changements


@transaction.atomic
def appliquer_modele(par, agent, modele):
    """Applique un profil préréglé : remplace tous les réglages ET efface les exceptions par secteur."""
    agent = Agent.objects.select_for_update().get(pk=agent.pk)
    # Vérifié avant d'effacer les exceptions : sans elles, le compte paraîtrait avoir plus de droits qu'il n'en a.
    _verifier_compte(par, agent)
    _verifier_droits(par, modele)
    droits = modele.droits_dict()
    nouveau = _rang("niveau_general", droits["niveau_general"])
    retires = any(_rang("niveau_general", niveau) > nouveau
                  for niveau in agent.droits_secteurs.values_list("niveau", flat=True))
    agent.droits_secteurs.all().delete()
    return _enregistrer_droits(par, agent, droits, {}, modele=modele, secteurs_retires=retires)


@transaction.atomic
def activer(par, agent, actif):
    _verifier_compte(par, agent)
    if not actif:
        if agent.pk == getattr(par, "pk", None):
            raise ErreurCompte("Vous ne pouvez pas désactiver votre propre compte.")
        if agent.comptes and not _gestionnaires_restants(agent):
            raise ErreurCompte("Il doit rester au moins une personne qui peut gérer les comptes et les droits.")
        if est_administrateur(agent) and not _administrateurs_restants(agent):
            raise ErreurCompte(DERNIER_ADMINISTRATEUR)
    if agent.is_active != actif:
        # Point de départ de la durée de conservation des comptes désactivés (core/services/conservation.py).
        agent.desactive_le = None if actif else timeutils.now()
    agent.is_active = actif
    agent.save(update_fields=["is_active", "desactive_le"])
    journal.noter(par, C.COMPTE, "compte_active" if actif else "compte_desactive",
                  "Compte réactivé" if actif else "Compte désactivé", cible_agent=agent)
    if not actif:
        # Une réactivation ne doit pas rouvrir les sessions d'avant (DRO-04).
        fermer_toutes_les_sessions(agent, par, "compte désactivé")


@transaction.atomic
def changer_mot_de_passe(agent, mot_de_passe, par=None, garder=None):
    """Nouveau mot de passe d'un compte local, noté au journal dans la même transaction.

    - `garder` (requête de l'agent qui change son propre mot de passe) : les autres sessions du compte sont fermées,
      celle-ci reste ouverte ;
    - sans `garder` (mot de passe choisi par le lien reçu par e-mail : invitation ou mot de passe oublié) : toutes
      les sessions sont fermées et le compte est débloqué (échecs remis à zéro).

    Le mot de passe a été vérifié avant (formulaire : règles de mot de passe, ancien mot de passe)."""
    agent.set_password(mot_de_passe)
    agent.mot_de_passe_change_le = timeutils.now()
    champs = ["password", "mot_de_passe_change_le"]
    if garder is None:
        agent.echecs_connexion = 0
        agent.verrouille_jusqua = None
        champs += ["echecs_connexion", "verrouille_jusqua"]
    agent.save(update_fields=champs)
    if garder is None:
        journal.noter(par, C.COMPTE, "mot_de_passe_choisi", "Mot de passe choisi par lien", cible_agent=agent)
        # Nouveau mot de passe : les sessions ouvertes avec l'ancien sont fermées partout (DRO-04).
        fermer_toutes_les_sessions(agent, par, "mot de passe choisi par lien")
    else:
        # Les autres sessions du compte sont fermées ; celle-ci reste ouverte.
        fermer_toutes_les_sessions(agent, par, "mot de passe changé", garder=garder)
        journal.noter(par, C.COMPTE, "mot_de_passe_change", "Mot de passe changé", cible_agent=agent)


def peut_changer_email(par):
    """Seul l'administrateur change l'adresse e-mail d'un compte, son mode de connexion et le compte de l'annuaire ou
    de Microsoft qui lui est rattaché (audit du 21 décembre 2026, DRO-02) : sinon une personne qui gère les comptes
    pourrait prendre la place d'un collègue (nouvelle adresse puis lien d'accès, ou son propre « ID d'objet »
    Microsoft). `par` vaut None pour une commande lancée sur le serveur."""
    acteur = _acteur(par)
    return acteur is None or est_administrateur(acteur)


@transaction.atomic
def modifier_identite(par, agent, nom_complet, email, mode, identifiant_externe):
    _verifier_compte(par, agent)
    email = email.strip().lower()
    identifiant = identifiant_externe if mode != ModeConnexion.LOCAL else ""
    if not peut_changer_email(par) and (email != agent.email.strip().lower() or mode != agent.mode_connexion
                                        or identifiant != agent.identifiant_externe):
        raise ErreurCompte(REFUS_EMAIL)
    if Agent.objects.filter(email__iexact=email).exclude(pk=agent.pk).exists():
        raise ErreurCompte("Un autre compte utilise déjà cette adresse e-mail.")
    if mode != ModeConnexion.LOCAL and not identifiant_externe:
        raise ErreurCompte("L’identifiant dans l’annuaire ou chez Microsoft est obligatoire pour ce mode de connexion.")
    if (mode, identifiant) != (agent.mode_connexion, agent.identifiant_externe):
        _verifier_identifiant(mode, identifiant, sauf=agent.pk)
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
    _avertir_identite(par, agent, changements)
    if {"email", "mode_connexion", "identifiant_externe"} & set(changements):
        fermer_toutes_les_sessions(agent, par, "adresse ou mode de connexion modifié")
    return changements


def _avertir_identite(par, agent, changements):
    """Avis à l'ancienne adresse (par la file d'envoi) d'un changement d'adresse ou de mode de connexion."""
    phrases = []
    if "email" in changements:
        phrases.append(f"l'adresse e-mail de votre compte a été remplacée par {changements['email']['apres']} : les "
                       "prochains e-mails de l'application partiront à cette nouvelle adresse.")
    if "mode_connexion" in changements:
        phrases.append("le mode de connexion de votre compte a changé : "
                       f"{agent.get_mode_connexion_display()}. L'ancien mot de passe ne fonctionne plus.")
    elif "identifiant_externe" in changements:
        phrases.append("le compte de l'annuaire ou de Microsoft rattaché à votre compte a changé.")
    if phrases:
        ancienne = changements["email"]["avant"] if "email" in changements else agent.email
        avertir_compte(agent, phrases, par=par, adresse=ancienne)


PROFILS_PROTEGES = {"administrateur"}  # le premier compte est créé avec ce profil (createadmin)


@transaction.atomic
def modifier_modele(par, modele, droits, nom=None, description=None, double_authentification=None):
    def etat():
        return {**modele.droits_dict(), "nom": modele.nom, "description": modele.description,
                "double_authentification": modele.double_authentification}

    _verifier_profil(par, modele)
    _verifier_droits(par, droits)
    avant = etat()
    for champ in CHAMPS_DROITS:
        setattr(modele, champ, droits[champ])
    if nom is not None:
        modele.nom = nom.strip()
    if description is not None:
        modele.description = description.strip()
    if double_authentification is not None:
        modele.double_authentification = double_authentification
    modele.save()
    apres = etat()
    changements = {c: {"avant": avant[c], "apres": apres[c]} for c in apres if avant[c] != apres[c]}
    if changements:
        journal.noter(par, C.COMPTE, "modele_droits_modifie", f"Profil préréglé « {modele.nom} » modifié",
                      details=changements)
    return changements


def _code_libre(nom):
    from django.utils.text import slugify

    base = (slugify(nom) or "profil")[:24]
    if base in ("creer",):
        base = f"profil-{base}"
    code, n = base, 2
    while ModeleDroits.objects.filter(code=code).exists():
        code, n = f"{base}-{n}", n + 1
    return code


@transaction.atomic
def creer_modele(par, nom, description, droits, double_authentification=True):
    """Nouveau profil préréglé (rôle), proposé ensuite à « Ajouter un collègue »."""
    _verifier_profil(par)
    _verifier_droits(par, droits)
    dernier = ModeleDroits.objects.order_by("-ordre").first()
    modele = ModeleDroits(code=_code_libre(nom), nom=nom.strip(), description=description.strip(),
                          ordre=(dernier.ordre + 1) if dernier else 1, double_authentification=double_authentification)
    for champ in CHAMPS_DROITS:
        setattr(modele, champ, droits[champ])
    modele.save()
    journal.noter(par, C.COMPTE, "modele_droits_cree", f"Profil préréglé « {modele.nom} » créé",
                  details={**modele.droits_dict(), "double_authentification": modele.double_authentification})
    return modele


def peut_supprimer_modele(modele):
    return modele.code not in PROFILS_PROTEGES


@transaction.atomic
def supprimer_modele(par, modele):
    """Supprime un profil. Les comptes qui l'avaient gardent exactement leurs droits (« droits personnalisés »)."""
    if not peut_supprimer_modele(modele):
        raise ValueError("Ce profil ne peut pas être supprimé.")
    _verifier_profil(par, modele)
    comptes = list(Agent.objects.filter(profil=modele).values_list("nom_complet", flat=True))
    nom = modele.nom
    modele.delete()  # Agent.profil : SET_NULL, les droits du compte ne changent pas
    journal.noter(par, C.COMPTE, "modele_droits_supprime", f"Profil préréglé « {nom} » supprimé",
                  details={"comptes_concernes": comptes})
    return len(comptes)

