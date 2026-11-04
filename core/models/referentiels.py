"""Référentiels administrables : ensembles, formules, lieux, intervenants, activités."""

import uuid

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from core.charte import COULEUR_CHOICES, PICTOGRAMMES


class Ensemble(models.Model):
    """Maison des Aînés, Université du Temps de Vivre… (liste administrable)."""

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    nom = models.CharField("nom", max_length=80, unique=True)
    ordre = models.PositiveSmallIntegerField("ordre", default=0)
    actif = models.BooleanField("actif", default=True)

    class Meta:
        ordering = ["ordre", "nom"]

    def __str__(self):
        return self.nom


class Formule(models.Model):
    """Formule d'adhésion (« Formule 1 », « Formule 2 », « UTV »…), liste administrable."""

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    nom = models.CharField("nom", max_length=60, unique=True)
    ordre = models.PositiveSmallIntegerField("ordre", default=0)
    actif = models.BooleanField("active", default=True)

    class Meta:
        ordering = ["ordre", "nom"]

    def __str__(self):
        return self.nom


class Lieu(models.Model):
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    nom = models.CharField("nom", max_length=120, unique=True)
    actif = models.BooleanField("actif", default=True)

    class Meta:
        ordering = ["nom"]
        verbose_name = "lieu"

    def __str__(self):
        return self.nom


class Intervenant(models.Model):
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    nom = models.CharField("nom", max_length=120)
    exterieur = models.BooleanField("intervenant extérieur", default=False)
    compte = models.OneToOneField(
        "core.Agent",
        verbose_name="compte associé",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="intervenant",
    )
    actif = models.BooleanField("actif", default=True)

    class Meta:
        ordering = ["nom"]

    def __str__(self):
        return self.nom


class Activite(models.Model):
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    nom = models.CharField("nom", max_length=120)
    ensemble = models.ForeignKey(Ensemble, on_delete=models.PROTECT, related_name="activites")
    description = models.CharField("description courte", max_length=250, blank=True)
    lieu_defaut = models.ForeignKey(
        Lieu, verbose_name="lieu par défaut", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    intervenant_defaut = models.ForeignKey(
        Intervenant,
        verbose_name="intervenant par défaut",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    capacite_defaut = models.PositiveSmallIntegerField(
        "capacité par défaut", default=15, validators=[MinValueValidator(1), MaxValueValidator(500)]
    )
    pictogramme = models.CharField("pictogramme", max_length=20, choices=PICTOGRAMMES, default="a_gym")
    couleur = models.CharField("couleur", max_length=12, choices=COULEUR_CHOICES, default="vert")
    actif = models.BooleanField("active", default=True)
    formules = models.ManyToManyField(Formule, verbose_name="formules autorisées", related_name="activites")

    class Meta:
        ordering = ["nom"]
        verbose_name = "activité"

    def __str__(self):
        return self.nom
