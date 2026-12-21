"""Comptes des agents, modèles de droits (profils) et droits par secteur (section 9 des exigences).

Le métier veut au départ que tout le monde voie tout et ait les mêmes droits ; le système de droits existe
cependant et se règle dans l'administration sans nouveau développement. Toute décision « qui voit quoi »
passe par core/permissions.py.
"""

import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models
from django.db.models import Q

from core.chiffrement import ChampSecretChiffre


class Niveau(models.TextChoices):
    AUCUN = "aucun", "Aucun accès"
    LECTURE = "lecture", "Lecture"
    MODIFICATION = "modification", "Modification"


ORDRE_NIVEAU = {Niveau.AUCUN: 0, Niveau.LECTURE: 1, Niveau.MODIFICATION: 2}


class AccesCoordonnees(models.TextChoices):
    AUCUNE = "aucune", "Aucune"
    SECTEURS = "secteurs", "Celles de ses secteurs"
    TOUTES = "toutes", "Toutes"


class ModeConnexion(models.TextChoices):
    LOCAL = "local", "Compte local (mot de passe de l'application)"
    LDAP = "ldap", "Annuaire de la collectivité"
    OIDC = "oidc", "Compte Microsoft de la collectivité"


# Champs de droits communs aux modèles de droits et aux comptes : appliquer un modèle les recopie.
CHAMPS_DROITS = (
    "niveau_general",
    "acces_coordonnees",
    "participants",
    "peut_pointer",
    "statistiques",
    "referentiels",
    "parametres",
    "journal",
    "comptes",
    "donnees_personnelles",
)


class Droits(models.Model):
    """Droits d'un compte (ou d'un modèle de droits)."""

    niveau_general = models.CharField(
        "niveau sur les secteurs",
        max_length=12,
        choices=Niveau.choices,
        default=Niveau.MODIFICATION,
        help_text="S'applique à toutes les activités, sauf exception réglée secteur par secteur.",
    )
    acces_coordonnees = models.CharField(
        "accès aux coordonnées des participants",
        max_length=10,
        choices=AccesCoordonnees.choices,
        default=AccesCoordonnees.TOUTES,
    )
    participants = models.CharField(
        "fiches des participants", max_length=12, choices=Niveau.choices, default=Niveau.MODIFICATION
    )
    peut_pointer = models.BooleanField("faire le pointage", default=True)
    statistiques = models.BooleanField("statistiques et export", default=True)
    referentiels = models.BooleanField("activités, formules, sites, lieux et intervenants", default=True)
    parametres = models.BooleanField("paramètres et textes des e-mails", default=True)
    journal = models.BooleanField("journal (qui a modifié quoi)", default=True)
    comptes = models.BooleanField("comptes et droits des collègues, liens de pointage", default=True)
    donnees_personnelles = models.BooleanField(
        "données personnelles (export, anonymisation)", default=True
    )

    class Meta:
        abstract = True

    def droits_dict(self):
        return {champ: getattr(self, champ) for champ in CHAMPS_DROITS}


class ModeleDroits(Droits):
    """Profil préréglé : modèle de droits qu'on applique à un compte, puis qu'on ajuste."""

    code = models.SlugField("code", max_length=30, unique=True)
    nom = models.CharField("nom", max_length=60)
    description = models.CharField("description", max_length=250, blank=True)
    ordre = models.PositiveSmallIntegerField("ordre", default=0)
    # Facultative seulement pour un profil limité au pointage (core/permissions.py, acces_pointage_seul) ; vérifié
    # aussi à chaque connexion sur les droits réels du compte. Pas recopié dans les comptes : le profil décide.
    # db_default : une version antérieure (retour arrière) qui crée un profil sans cette colonne reste acceptée.
    double_authentification = models.BooleanField("double authentification obligatoire", default=True, db_default=True)

    class Meta:
        ordering = ["ordre", "nom"]
        verbose_name = "modèle de droits"

    def __str__(self):
        return self.nom


class AgentManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError("L'adresse e-mail est obligatoire.")
        agent = self.model(email=self.normalize_email(email).lower(), **extra)
        if password:
            agent.set_password(password)
        else:
            agent.set_unusable_password()
        agent.save(using=self._db)
        return agent

    def get_by_natural_key(self, username):
        return self.get(email__iexact=username)


class Agent(AbstractBaseUser, Droits):
    """Compte d'un agent du service. (Un intervenant extérieur n'a pas de compte : il pointe avec un lien
    personnel, voir core/services/lien_pointage.py.)"""

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    email = models.EmailField("e-mail", unique=True)
    nom_complet = models.CharField("nom complet", max_length=150)
    is_active = models.BooleanField("actif", default=True)
    profil = models.ForeignKey(
        ModeleDroits,
        verbose_name="profil appliqué",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    profil_ajuste = models.BooleanField("droits ajustés après application du profil", default=False)
    mode_connexion = models.CharField(
        "mode de connexion", max_length=8, choices=ModeConnexion.choices, default=ModeConnexion.LOCAL
    )
    # Identifiant épinglé dans l'annuaire (objectGUID / entryUUID) ou chez Microsoft (« oid »).
    identifiant_externe = models.CharField("identifiant externe", max_length=200, blank=True)

    totp_secret = ChampSecretChiffre(max_length=300, blank=True, editable=False)
    totp_confirme_le = models.DateTimeField(null=True, blank=True, editable=False)
    totp_dernier_pas = models.BigIntegerField(default=0, editable=False)
    echecs_connexion = models.PositiveIntegerField(default=0, editable=False)
    verrouille_jusqua = models.DateTimeField(null=True, blank=True, editable=False)
    # Mot de passe de l'annuaire (comme Rendevo) : compteur propre, compté AVANT l'envoi du mot de passe ; bail de
    # quelques secondes pendant l'échange (un seul essai à la fois), ou suspension posée d'avance au N-ième mot de
    # passe (accounts/services.py, verifier_mot_de_passe). db_default : une version antérieure écrit sans ces champs.
    echecs_annuaire = models.PositiveIntegerField(default=0, db_default=0, editable=False)
    annuaire_bloque_jusqua = models.DateTimeField(null=True, blank=True, editable=False)
    mot_de_passe_change_le = models.DateTimeField(null=True, blank=True, editable=False)
    # Numéro de version des sessions (DRO-04) : augmenté par core.services.sessions.fermer_toutes_les_sessions
    # (désactivation, réinitialisation, changement d'e-mail, de mode ou perte de droits, « Fermer toutes les
    # sessions »). Une session ouverte avec un autre numéro est fermée à la requête suivante (core.middleware).
    version_session = models.PositiveIntegerField(default=0, db_default=0, editable=False)
    # Activation de la double authentification (AUT-01) : ouverte à la création du compte, à la réinitialisation ou
    # au renvoi du lien, pour 72 heures (accounts/activation.py). Il faut aussi avoir ouvert un lien reçu par e-mail.
    activation_ouverte_le = models.DateTimeField(null=True, blank=True, editable=False)
    # Date de la désactivation : le compte est supprimé après la durée réglée par le délégué à la protection des
    # données (Parametres.conservation_comptes_desactives_mois) ; son nom reste dans le journal.
    desactive_le = models.DateTimeField(null=True, blank=True, editable=False)
    cree_le = models.DateTimeField(auto_now_add=True)

    objects = AgentManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["nom_complet"]

    class Meta:
        ordering = ["nom_complet"]
        verbose_name = "agent"
        constraints = [
            models.CheckConstraint(
                condition=Q(mode_connexion="local") | ~Q(identifiant_externe=""),
                name="agent_externe_identifiant",
            )
        ]

    def __str__(self):
        return self.nom_complet or self.email

    def save(self, *args, **kwargs):
        """Un enregistrement complet d'un compte existant ne réécrit jamais le numéro de version des sessions : une
        copie lue avant « Fermer toutes les sessions » ne peut pas le faire reculer (et rouvrir les sessions).
        Seul core.services.sessions.fermer_toutes_les_sessions le change, en base directement."""
        if not self._state.adding and self.pk and kwargs.get("update_fields") is None:
            kwargs["update_fields"] = [f.name for f in self._meta.concrete_fields
                                       if not f.primary_key and f.name != "version_session"]
        super().save(*args, **kwargs)

    @property
    def a_double_authentification(self):
        return bool(self.totp_secret) and self.totp_confirme_le is not None

    @property
    def initiales(self):
        parties = [p for p in self.nom_complet.replace("-", " ").split() if p]
        return "".join(p[0] for p in parties[:2]).upper() or "?"

    def appliquer_modele(self, modele):
        for champ, valeur in modele.droits_dict().items():
            setattr(self, champ, valeur)
        self.profil = modele
        self.profil_ajuste = False

    @property
    def libelle_profil(self):
        if self.profil is None:
            return "Droits personnalisés"
        return f"{self.profil.nom} (ajusté)" if self.profil_ajuste else self.profil.nom


class DroitSecteur(models.Model):
    """Exception au niveau général d'un compte, pour un ensemble ou une activité.

    Ordre de priorité : droit sur l'activité, sinon droit sur son ensemble, sinon niveau général du compte.
    """

    agent = models.ForeignKey(Agent, on_delete=models.CASCADE, related_name="droits_secteurs")
    ensemble = models.ForeignKey("core.Ensemble", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    activite = models.ForeignKey("core.Activite", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    niveau = models.CharField("niveau", max_length=12, choices=Niveau.choices)

    class Meta:
        verbose_name = "droit par secteur"
        constraints = [
            models.CheckConstraint(
                condition=(Q(ensemble__isnull=False) & Q(activite__isnull=True))
                | (Q(ensemble__isnull=True) & Q(activite__isnull=False)),
                name="droit_secteur_un_seul",
            ),
            models.UniqueConstraint(fields=["agent", "ensemble"], name="droit_secteur_ensemble_unique"),
            models.UniqueConstraint(fields=["agent", "activite"], name="droit_secteur_activite_unique"),
        ]

    @property
    def secteur(self):
        return self.activite or self.ensemble


class CodeSecours(models.Model):
    """Code de secours de la double authentification (seule son empreinte est en base)."""

    agent = models.ForeignKey(Agent, on_delete=models.CASCADE, related_name="codes_secours")
    empreinte = models.CharField(max_length=64)
    utilise_le = models.DateTimeField(null=True, blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)


class TentativeConnexion(models.Model):
    """Essais par adresse IP, pour les limiter : échecs de connexion des agents (en plus du verrouillage du compte),
    liens d'annulation ou de pointage faux, demandes « mot de passe oublié » (toutes), comptés séparément."""

    class Objet(models.TextChoices):
        CONNEXION = "connexion", "Connexion"
        ANNULATION = "annulation", "Lien d'annulation"
        POINTAGE = "pointage", "Lien de pointage"
        MOT_DE_PASSE = "mot_de_passe", "Mot de passe oublié"
        MICROSOFT = "microsoft", "Connexion Microsoft"

    ip = models.GenericIPAddressField()
    objet = models.CharField(max_length=12, choices=Objet.choices, default=Objet.CONNEXION)
    le = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        # Recherche des essais récents d'une adresse pour un objet (core/security.py).
        indexes = [models.Index(fields=["ip", "objet", "le"], name="core_tentat_ip_objet_le")]


class SessionAgent(models.Model):
    """Session ouverte par un agent (DRO-10) : ce que montre « Collègues » (date, dernière activité, adresse IP,
    appareil) et ce que ferme « Fermer toutes les sessions ». La session elle-même est fermée par le numéro de
    version du compte (Agent.version_session) ; cette ligne n'en est que le reflet, effacée à la déconnexion et à
    l'expiration. L'adresse IP et l'appareil ne sont gardés que le temps de la session."""

    agent = models.ForeignKey(Agent, on_delete=models.CASCADE, related_name="sessions_ouvertes")
    cle = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    version = models.PositiveIntegerField(default=0)
    ouverte_le = models.DateTimeField()
    derniere_activite = models.DateTimeField()
    ip = models.GenericIPAddressField(null=True, blank=True)
    appareil = models.CharField(max_length=80, blank=True)
    sans_code = models.BooleanField(default=False)

    class Meta:
        ordering = ["-derniere_activite"]


class EssaiAppareil(models.Model):
    """Essai de connexion d'un appareil reconnu (accounts/appareils.py), compté avant toute vérification : un appareil
    reconnu échappe au verrouillage du compte, mais pas à son propre plafond d'essais."""

    appareil = models.CharField(max_length=32, db_index=True)
    le = models.DateTimeField(db_index=True)


class FreinConnexion(models.Model):
    """Frein global aux échecs de connexion, tous comptes et toutes adresses confondus (INT-01) : une seule ligne
    (pk = 1). `derniere_alerte` : dernière alerte envoyée aux administrateurs (core/security.py)."""

    derniere_alerte = models.DateTimeField(null=True, blank=True)


class FreinReseau(models.Model):
    """Frein global, réseau par réseau (/24 en IPv4, /48 en IPv6) : dernier essai de mot de passe accepté depuis ce
    réseau pendant que le frein agit. Chaque réseau a sa part : un attaquant ne peut pas prendre celle des autres."""

    reseau = models.CharField(max_length=64, unique=True)
    dernier_essai = models.DateTimeField()


class DemandeMotDePasse(models.Model):
    """« Mot de passe oublié » en attente : seulement l'empreinte (HMAC) de l'adresse tapée, jamais l'adresse. La page
    enregistre une ligne pour toute demande, que l'adresse soit celle d'un compte ou non ; la minuterie d'envoi cherche
    le compte, applique les limites, met l'e-mail en file et efface la ligne (core/services/emails_agents.py)."""

    empreinte = models.CharField(max_length=64)
    demandee_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]
