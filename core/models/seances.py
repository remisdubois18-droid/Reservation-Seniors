"""Séances d'une activité (date, horaire, lieu, intervenant, capacité fixe)."""

import datetime as dt
import uuid

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q

from core import timeutils


class Seance(models.Model):
    class Statut(models.TextChoices):
        PREVUE = "prevue", "Prévue"
        ANNULEE = "annulee", "Annulée"

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    activite = models.ForeignKey("core.Activite", on_delete=models.PROTECT, related_name="seances")
    date = models.DateField("date")
    heure_debut = models.TimeField("heure de début")
    heure_fin = models.TimeField("heure de fin")
    lieu = models.ForeignKey("core.Lieu", null=True, blank=True, on_delete=models.PROTECT, related_name="seances")
    intervenant = models.ForeignKey(
        "core.Intervenant", null=True, blank=True, on_delete=models.SET_NULL, related_name="seances"
    )
    capacite = models.PositiveSmallIntegerField(
        "capacité", validators=[MinValueValidator(1), MaxValueValidator(500)]
    )
    statut = models.CharField("statut", max_length=8, choices=Statut.choices, default=Statut.PREVUE)
    motif_annulation = models.CharField("motif d'annulation", max_length=250, blank=True)
    cree_par = models.ForeignKey("core.Agent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)
    # Durée de conservation dépassée (core/services/conservation.py) : plus aucune personne n'est reliée à la
    # séance ; seuls restent ces nombres, pour les statistiques.
    anonymisee_le = models.DateTimeField("noms effacés le", null=True, blank=True)
    inscrits_anonymes = models.PositiveIntegerField(null=True, blank=True)
    presents_anonymes = models.PositiveIntegerField(null=True, blank=True)
    absents_anonymes = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["date", "heure_debut"]
        verbose_name = "séance"
        constraints = [
            models.CheckConstraint(condition=Q(heure_fin__gt=F("heure_debut")), name="seance_fin_apres_debut"),
        ]
        indexes = [models.Index(fields=["date", "heure_debut"])]

    def __str__(self):
        return f"{self.activite} — {self.date:%d/%m/%Y} {self.heure_debut:%H:%M}"

    @property
    def debut(self):
        return timeutils.aware(dt.datetime.combine(self.date, self.heure_debut))

    @property
    def fin(self):
        return timeutils.aware(dt.datetime.combine(self.date, self.heure_fin))

    @property
    def annulee(self):
        return self.statut == self.Statut.ANNULEE

    @property
    def lieu_complet(self):
        """Lieu indiqué aux participants (e-mails, page d'annulation) : la salle, le site de l'activité et son
        adresse — « Salle 2 – Maison des Aînés, 12 rue des Lilas »."""
        site = self.activite.ensemble
        if self.lieu and not self.lieu.sites.filter(pk=site.pk).exists():
            # Salle d'un autre site (activité changée de site…) : l'adresse est celle de la salle.
            site = self.lieu.sites.order_by("ordre", "nom").first() or site
        site_texte = f"{site}, {site.adresse}" if site.adresse else str(site)
        return f"{self.lieu} – {site_texte}" if self.lieu else f"{site_texte} (salle à confirmer)"

    def est_commencee(self, maintenant=None):
        return (maintenant or timeutils.now()) >= self.debut

    def est_passee(self, maintenant=None):
        return (maintenant or timeutils.now()) >= self.fin

    def chevauche(self, autre):
        return self.date == autre.date and self.heure_debut < autre.heure_fin and autre.heure_debut < self.heure_fin
