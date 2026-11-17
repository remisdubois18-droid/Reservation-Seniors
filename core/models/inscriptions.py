"""Inscriptions aux séances, listes d'attente et inscriptions répétées (section 8 des exigences)."""

import uuid

from django.db import models
from django.db.models import Q


class SerieInscriptions(models.Model):
    """« Inscrire chaque semaine » (RG-06) : relie les inscriptions créées ensemble, pour les retirer ensemble."""

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    participant = models.ForeignKey("core.Participant", on_delete=models.CASCADE, related_name="series")
    activite = models.ForeignKey("core.Activite", on_delete=models.CASCADE, related_name="+")
    date_fin = models.DateField("jusqu'au")
    cree_par = models.ForeignKey("core.Agent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    cree_le = models.DateTimeField(auto_now_add=True)


class Inscription(models.Model):
    class Statut(models.TextChoices):
        INSCRIT = "inscrit", "Inscrit"
        EN_ATTENTE = "en_attente", "En attente"
        A_CONFIRMER = "a_confirmer", "À confirmer"
        RETIRE = "retire", "Retiré"

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    participant = models.ForeignKey("core.Participant", on_delete=models.CASCADE, related_name="inscriptions")
    seance = models.ForeignKey("core.Seance", on_delete=models.CASCADE, related_name="inscriptions")
    statut = models.CharField("statut", max_length=12, choices=Statut.choices)
    # Position dans la liste d'attente (1 = prochaine personne), renumérotée à chaque changement.
    position = models.PositiveIntegerField("position en liste d'attente", null=True, blank=True)
    serie = models.ForeignKey(
        SerieInscriptions, null=True, blank=True, on_delete=models.SET_NULL, related_name="inscriptions"
    )
    ajoute_sur_place = models.BooleanField("ajouté sur place", default=False)
    # Ajout sur place alors que la séance était complète : l'agent qui a autorisé le dépassement des places.
    depassement_autorise_par = models.ForeignKey(
        "core.Agent", verbose_name="dépassement des places autorisé par", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    # PO-01 : avec le paramètre « une inscription à confirmer réserve une place », seule une inscription « à
    # confirmer » créée alors qu'il restait une place la réserve (jamais au-delà de la capacité).
    place_reservee = models.BooleanField("place réservée en attendant la confirmation", default=False)
    depuis_liste_attente = models.BooleanField("inscrit depuis la liste d'attente", default=False)
    cree_le = models.DateTimeField(auto_now_add=True)
    cree_par = models.ForeignKey("core.Agent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    attente_depuis = models.DateTimeField("en attente depuis", null=True, blank=True)
    confirme_le = models.DateTimeField(null=True, blank=True)
    confirme_par = models.ForeignKey(
        "core.Agent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    retire_le = models.DateTimeField("retiré le", null=True, blank=True)
    retire_par = models.ForeignKey("core.Agent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    motif_retrait = models.CharField("motif de retrait", max_length=250, blank=True)
    # RG-08 / RG-09 : un retrait fait au moins 24 h avant est justifié d'office ; plus tard, l'agent choisit.
    retrait_tardif = models.BooleanField("retrait à moins du délai", default=False)
    retrait_justifie = models.BooleanField("retrait justifié", null=True, blank=True)
    # Statut avant le retrait (inscrit, en attente, à confirmer) : seul un retrait d'inscrit peut compter
    # comme absence (RG-09).
    statut_avant_retrait = models.CharField(max_length=12, blank=True)
    # Retrait fait par la personne elle-même avec le lien de ses e-mails (sans agent).
    retire_par_la_personne = models.BooleanField("annulé par la personne (lien de l'e-mail)", default=False)
    # Rappel avant la séance envoyé (ou inutile : inscription faite après l'heure du rappel, déjà confirmée).
    rappel_le = models.DateTimeField("rappel traité le", null=True, blank=True)

    class Meta:
        ordering = ["cree_le", "id"]
        constraints = [
            # Une seule inscription en cours par personne et par séance.
            models.UniqueConstraint(
                fields=["participant", "seance"],
                condition=~Q(statut="retire"),
                name="inscription_unique_en_cours",
            ),
        ]
        indexes = [models.Index(fields=["seance", "statut"]), models.Index(fields=["participant", "statut"])]

    def __str__(self):
        return f"{self.participant} → {self.seance} ({self.get_statut_display()})"

    @property
    def a_qualifier(self):
        """Retrait tardif dont la justification reste à choisir par un agent (annulation avec le lien)."""
        return self.statut == self.Statut.RETIRE and self.retrait_tardif and self.retrait_justifie is None

    @property
    def compte_comme_absence(self):
        """RG-09 et RG-21 : seul le retrait tardif d'un inscrit marqué « Non justifié » compte."""
        return (
            self.statut == self.Statut.RETIRE
            and self.statut_avant_retrait == self.Statut.INSCRIT
            and self.retrait_tardif
            and self.retrait_justifie is False
        )
