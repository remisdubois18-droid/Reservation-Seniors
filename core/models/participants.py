"""Fiches des participants et adhésions annuelles.

Minimisation (RGPD) : nom, prénom, e-mail et téléphone facultatifs, note interne facultative. Tout autre champ
doit d'abord être validé avec le délégué à la protection des données.
"""

import secrets
import uuid

from django.db import models


def nouveau_jeton():
    """Ancien jeton gardé en clair : seulement pour les migrations qui l'ont créé (core 0010). Les liens sont
    maintenant fabriqués par core/jetons.py."""
    return secrets.token_urlsafe(32)


CHAMPS_DU_LIEN = (
    "lien_sel", "lien_empreinte", "lien_derniere_seance", "lien_ancienne_empreinte", "lien_ancienne_derniere_seance",
)
# Champs jamais écrits par un enregistrement complet de la fiche : le lien personnel (core/services/lien_personnel.py)
# et la limitation de l'utilisation des données (core/services/limitation.py).
CHAMPS_ECRITS_A_PART = (*CHAMPS_DU_LIEN, "limitee_le")


class Participant(models.Model):
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    nom = models.CharField("nom", max_length=100)
    prenom = models.CharField("prénom", max_length=100)
    email = models.EmailField("e-mail", blank=True)
    telephone = models.CharField("téléphone", max_length=30, blank=True)
    note = models.TextField("note interne", blank=True, max_length=1000)
    actif = models.BooleanField("fiche active", default=True)
    desactive_le = models.DateTimeField("désactivée le", null=True, blank=True)
    anonymise_le = models.DateTimeField("anonymisée le", null=True, blank=True)
    # Utilisation des données limitée (droit à la limitation, RGP-13) : la fiche reste en lecture seule, aucun
    # e-mail ne part et la personne n'est plus inscrite, jusqu'à ce que le DPO ou un administrateur lève la limitation.
    # Écrit seulement par core/services/limitation.py.
    limitee_le = models.DateTimeField("utilisation limitée le", null=True, blank=True)
    # Lien personnel des e-mails (annuler sa venue, « Mes données ») : la base ne garde que le sel et l'empreinte du
    # jeton, jamais le jeton (core/jetons.py ; audit du 21 décembre 2026, PUB-05). Créé au premier e-mail qui le
    # contient, remplacé s'il est révoqué ou expiré, effacé à l'anonymisation. Écrit seulement par
    # core/services/lien_personnel.py.
    lien_sel = models.CharField(max_length=32, null=True, blank=True, editable=False)
    lien_empreinte = models.CharField(max_length=64, unique=True, null=True, blank=True, editable=False)
    # Dernière séance citée dans un e-mail contenant le lien : il fonctionne jusqu'à ce jour plus la durée réglée
    # (Parametres.lien_personnel_jours). Vide : aucun e-mail n'a encore porté ce lien, il ne fonctionne pas.
    lien_derniere_seance = models.DateField(null=True, blank=True, editable=False)
    # Lien envoyé quand le jeton était encore gardé en clair (remplacé par un nouveau lien à la mise à jour) : son
    # empreinte, acceptée jusqu'à la fin de sa validité, sans jamais être prolongée (date de dernière séance figée).
    lien_ancienne_empreinte = models.CharField(max_length=64, null=True, blank=True, editable=False, db_index=True)
    lien_ancienne_derniere_seance = models.DateField(null=True, blank=True, editable=False)
    cree_par = models.ForeignKey("core.Agent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nom", "prenom"]
        indexes = [models.Index(fields=["nom", "prenom"])]

    def __str__(self):
        return self.nom_affiche

    def save(self, *args, **kwargs):
        # Les champs du lien personnel et de la limitation ne s'écrivent que par leurs services (requêtes ciblées) :
        # une fiche chargée avant un changement du lien (nouveau jeton, validité prolongée) ou une limitation ne le
        # défait jamais.
        if not self._state.adding and kwargs.get("update_fields") is None and not kwargs.get("force_insert"):
            kwargs["update_fields"] = [
                f.name for f in self._meta.concrete_fields
                if not f.primary_key and f.name not in CHAMPS_ECRITS_A_PART
            ]
        super().save(*args, **kwargs)

    @property
    def nom_affiche(self):
        return f"{self.prenom} {self.nom}".strip()

    @property
    def nom_inverse(self):
        return f"{self.nom} {self.prenom}".strip()

    @property
    def initiales(self):
        return ((self.prenom[:1] or "") + (self.nom[:1] or "")).upper() or "?"


class Adhesion(models.Model):
    """Adhésion d'une année civile (RG-24 : du 1er janvier au 31 décembre)."""

    class Statut(models.TextChoices):
        ACTIVE = "active", "Active"
        RENOUVELEE = "renouvelee", "Renouvelée pour l'année suivante"
        DESACTIVEE = "desactivee", "Désactivée"

    participant = models.ForeignKey(Participant, on_delete=models.CASCADE, related_name="adhesions")
    annee = models.PositiveSmallIntegerField("année")
    formules = models.ManyToManyField("core.Formule", verbose_name="formules", related_name="adhesions")
    statut = models.CharField("statut", max_length=12, choices=Statut.choices, default=Statut.ACTIVE)
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)
    renouvelee_le = models.DateTimeField(null=True, blank=True)
    renouvelee_par = models.ForeignKey(
        "core.Agent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["-annee"]
        verbose_name = "adhésion"
        constraints = [models.UniqueConstraint(fields=["participant", "annee"], name="adhesion_unique_par_annee")]

    def __str__(self):
        return f"Adhésion {self.annee}"

    @property
    def valide(self):
        return self.statut != self.Statut.DESACTIVEE


class DemandeDonnees(models.Model):
    """Demande d'une personne sur ses données personnelles, envoyée depuis son lien personnel (version 1.4.2).

    Comme dans l'outil du conservatoire : la personne ouvre le lien de ses e-mails et demande une copie de ses
    données, la correction d'une information, leur effacement, la limitation de leur utilisation ou s'oppose à leur
    utilisation, avec des précisions (obligatoires pour une correction). Les comptes qui ont « Données personnelles »
    (profil DPO, administrateur) la voient dans « Répondre à une demande sur les données personnelles » et en sont
    prévenus par un e-mail sans nom ni coordonnée (core/services/demandes_donnees.py).

    Les précisions sont un texte libre de la personne : effacées dès que la demande est traitée. La demande disparaît
    avec la fiche (anonymisation, suppression) et au bout de la durée de conservation des données des participants.
    """

    class Type(models.TextChoices):
        COPIE = "copie", "Copie de ses données"
        CORRECTION = "correction", "Correction d’une information"
        EFFACEMENT = "effacement", "Effacement de ses données"
        LIMITATION = "limitation", "Limitation de l’utilisation de ses données"
        OPPOSITION = "opposition", "Opposition à l’utilisation de ses données"

    PRECISIONS_MAX = 1000

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    participant = models.ForeignKey(Participant, on_delete=models.CASCADE, related_name="demandes_donnees")
    type = models.CharField("demande", max_length=12, choices=Type.choices)
    precisions = models.TextField("précisions de la personne", blank=True, max_length=PRECISIONS_MAX)
    recue_le = models.DateTimeField("reçue le", db_index=True)
    traitee_le = models.DateTimeField("traitée le", null=True, blank=True)
    traitee_par = models.ForeignKey("core.Agent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # Nom de l'agent au traitement : la ligne dit toujours qui l'a traitée, même après la suppression du compte.
    traitee_par_nom = models.CharField("traitée par", max_length=150, blank=True)

    class Meta:
        ordering = ["-recue_le", "-id"]
        verbose_name = "demande sur les données personnelles"
        indexes = [models.Index(fields=["traitee_le", "recue_le"], name="demande_donnees_a_traiter")]

    def __str__(self):
        return self.get_type_display()
