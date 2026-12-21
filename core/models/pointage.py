"""Pointage des présences (section 8.4), corrections tracées et envois hors connexion (section 10)."""

import uuid

from django.db import models


class FeuillePointage(models.Model):
    """Pointage validé d'une séance (une seule feuille par séance, corrigeable sans limite de durée)."""

    class Source(models.TextChoices):
        EN_LIGNE = "en_ligne", "En ligne"
        HORS_CONNEXION = "hors_connexion", "Hors connexion"
        LIEN = "lien", "Lien de pointage (intervenant extérieur)"

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    seance = models.OneToOneField("core.Seance", on_delete=models.CASCADE, related_name="feuille")
    valide_le = models.DateTimeField("validé le")
    valide_par = models.ForeignKey("core.Agent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # Pointage fait par un intervenant extérieur avec son lien (sans compte).
    valide_par_intervenant = models.ForeignKey(
        "core.Intervenant", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    source = models.CharField(max_length=16, choices=Source.choices, default=Source.EN_LIGNE)
    version = models.PositiveIntegerField(default=1)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "feuille de pointage"

    @property
    def valide_par_libelle(self):
        if self.valide_par_id:
            return str(self.valide_par)
        if self.valide_par_intervenant_id:
            return f"{self.valide_par_intervenant.nom} (intervenant extérieur, lien de pointage)"
        if self.source == self.Source.LIEN:  # intervenant supprimé depuis (durée de conservation)
            return "Intervenant extérieur (lien de pointage)"
        return ""


class LignePointage(models.Model):
    feuille = models.ForeignKey(FeuillePointage, on_delete=models.CASCADE, related_name="lignes")
    participant = models.ForeignKey("core.Participant", on_delete=models.CASCADE, related_name="pointages")
    inscription = models.ForeignKey(
        "core.Inscription", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    present = models.BooleanField("présent")
    ajoute_sur_place = models.BooleanField("ajouté sur place", default=False)
    ordre = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["ordre", "id"]
        constraints = [models.UniqueConstraint(fields=["feuille", "participant"], name="pointage_unique")]


class CorrectionPointage(models.Model):
    """Correction après validation (RG-16) : avant / après, qui, quand."""

    feuille = models.ForeignKey(FeuillePointage, on_delete=models.CASCADE, related_name="corrections")
    participant = models.ForeignKey("core.Participant", on_delete=models.CASCADE, related_name="+")
    avant = models.BooleanField("présent avant", null=True)  # None : la personne n'était pas sur la feuille
    apres = models.BooleanField("présent après", null=True)  # None : retirée de la feuille
    par = models.ForeignKey("core.Agent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-le"]


class OuverturePointage(models.Model):
    """Ouverture du pointage d'une séance sur un appareil : sert à l'avertissement d'ouverture simultanée."""

    seance = models.ForeignKey("core.Seance", on_delete=models.CASCADE, related_name="+")
    agent = models.ForeignKey("core.Agent", on_delete=models.CASCADE, related_name="+")
    appareil = models.CharField(max_length=64)
    le = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["seance", "appareil"], name="ouverture_unique")]


class EnvoiHorsConnexion(models.Model):
    """Pointage validé hors connexion puis envoyé : gardé tel quel, avec l'issue de son traitement."""

    class Issue(models.TextChoices):
        APPLIQUE = "applique", "Enregistré"
        IDENTIQUE = "identique", "Identique au pointage déjà validé"
        CONFLIT = "conflit", "Écart avec un pointage validé sur un autre appareil"
        RETENU = "retenu", "Écart : version de cet appareil retenue"
        ECARTE = "ecarte", "Écart : version déjà validée conservée"
        REFUSE = "refuse", "Refusé"
        REPRIS = "repris", "Refusé, puis appliqué au pointage"

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    identifiant_client = models.CharField(max_length=64, unique=True)  # rend l'envoi idempotent
    seance = models.ForeignKey("core.Seance", on_delete=models.CASCADE, related_name="+")
    agent = models.ForeignKey("core.Agent", null=True, on_delete=models.SET_NULL, related_name="+")
    valide_sur_appareil_le = models.DateTimeField()
    recu_le = models.DateTimeField(auto_now_add=True)
    donnees = models.JSONField(default=dict)
    issue = models.CharField(max_length=10, choices=Issue.choices)
    resolu_le = models.DateTimeField(null=True, blank=True)
    resolu_par = models.ForeignKey("core.Agent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-recu_le"]
