"""Fiches des participants et adhésions annuelles.

Minimisation (RGPD) : nom, prénom, e-mail et téléphone facultatifs, note interne facultative. Tout autre champ
doit d'abord être validé avec le délégué à la protection des données (docs/points-ouverts.md).
"""

import secrets
import uuid

from django.db import models


def nouveau_jeton():
    """Jeton du lien personnel d'annulation : 256 bits aléatoires (43 caractères)."""
    return secrets.token_urlsafe(32)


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
    # Lien personnel d'annulation (e-mails de confirmation et de rappel) : créé avec la fiche (jamais vide, pour
    # qu'un enregistrement de la fiche ne l'efface pas), remplacé s'il est révoqué, effacé à l'anonymisation. Il ne
    # sert qu'à annuler sa venue aux séances à venir, sans compte.
    jeton_annulation = models.CharField(
        max_length=64, unique=True, null=True, blank=True, editable=False, default=nouveau_jeton
    )
    cree_par = models.ForeignKey("core.Agent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nom", "prenom"]
        indexes = [models.Index(fields=["nom", "prenom"])]

    def __str__(self):
        return self.nom_affiche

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
