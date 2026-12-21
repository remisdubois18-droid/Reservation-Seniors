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
    # Nom du compte visé, recopié à la suppression du compte (core/services/conservation.py) : le journal dit
    # toujours de quel compte il s'agit.
    cible_libelle = models.CharField(max_length=150, blank=True, default="", db_default="")
    details = models.JSONField(default=dict, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-le", "-id"]
        verbose_name = "événement du journal"
        indexes = [models.Index(fields=["categorie", "le"]), models.Index(fields=["agent", "le"])]

    def __str__(self):
        return f"{self.le:%d/%m/%Y %H:%M} {self.action}"


class Consultation(models.Model):
    """Journal des consultations : QUI a ouvert la fiche (ou la liste) des participants, QUAND et OÙ.

    Une ligne par affichage, écrite par core/consultations.py. On n'y écrit JAMAIS la donnée elle-même (ni nom, ni
    coordonnées) : seulement l'agent, le type d'écran, la personne concernée (relation, retirée à l'anonymisation
    de sa fiche) et le nombre de fiches montrées. Supprimé après Parametres.conservation_consultations_mois, si la
    durée est réglée (core/services/conservation.py).
    """

    class Type(models.TextChoices):
        FICHE = "fiche", "Fiche d’un participant"
        MODIFICATION = "modification", "Modification d’une fiche"
        LISTE = "liste", "Liste des participants"
        A_CONTACTER = "a_contacter", "Personnes à contacter"
        ABSENCES = "absences", "Absences d’une personne"
        RENOUVELLEMENT = "renouvellement", "Préparation du renouvellement"
        RGPD_RECHERCHE = "rgpd_recherche", "Recherche d’une personne (données personnelles)"
        RGPD_FICHE = "rgpd_fiche", "Fiche « données personnelles »"
        EXPORT = "export", "Export des données d’une personne"

    le = models.DateTimeField(auto_now_add=True, db_index=True)
    agent = models.ForeignKey("core.Agent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # Nom de l'agent au moment de la consultation (le compte peut être renommé ou supprimé ensuite).
    agent_libelle = models.CharField(max_length=150, blank=True)
    type = models.CharField("écran", max_length=16, choices=Type.choices)
    participant = models.ForeignKey(
        "core.Participant", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    nombre = models.PositiveIntegerField("nombre de fiches montrées", default=1)

    class Meta:
        ordering = ["-le", "-id"]
        verbose_name = "consultation de fiches"
        indexes = [models.Index(fields=["agent", "le"]), models.Index(fields=["participant", "le"])]

    def __str__(self):
        return f"{self.le:%d/%m/%Y %H:%M} {self.type}"
