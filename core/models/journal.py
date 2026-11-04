"""Journal : qui a fait quoi et quand, sur toute donnée sensible (section 12)."""

from django.db import models


class Evenement(models.Model):
    class Categorie(models.TextChoices):
        INSCRIPTION = "inscription", "Inscriptions"
        POINTAGE = "pointage", "Pointages"
        SEANCE = "seance", "Séances"
        FICHE = "fiche", "Fiches participants"
        COMPTE = "compte", "Comptes et droits"
        PARAMETRES = "parametres", "Paramètres et référentiels"
        CONNEXION = "connexion", "Connexions"
        EMAIL = "email", "E-mails et contacts"
        SYSTEME = "systeme", "Tâches automatiques"
        RGPD = "rgpd", "Données personnelles"

    le = models.DateTimeField(auto_now_add=True, db_index=True)
    agent = models.ForeignKey("core.Agent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # Nom de l'agent au moment de l'action (le compte peut être renommé ou supprimé ensuite).
    agent_libelle = models.CharField(max_length=150, blank=True)
    categorie = models.CharField(max_length=12, choices=Categorie.choices)
    action = models.CharField(max_length=60)
    # Texte lisible, SANS nom de participant : le nom est affiché par la relation (anonymisation possible).
    resume = models.CharField(max_length=400)
    participant = models.ForeignKey(
        "core.Participant", null=True, blank=True, on_delete=models.SET_NULL, related_name="evenements"
    )
    seance = models.ForeignKey("core.Seance", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    cible_agent = models.ForeignKey(
        "core.Agent", null=True, blank=True, on_delete=models.SET_NULL, related_name="evenements_cible"
    )
    details = models.JSONField(default=dict, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-le", "-id"]
        verbose_name = "événement du journal"
        indexes = [models.Index(fields=["categorie", "le"]), models.Index(fields=["agent", "le"])]

    def __str__(self):
        return f"{self.le:%d/%m/%Y %H:%M} {self.action}"
