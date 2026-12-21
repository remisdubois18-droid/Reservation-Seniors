"""Référentiels administrables : sites, lieux, formules, intervenants, activités.

Deux niveaux pour savoir où se passent les activités :
- le **site** (modèle `Ensemble`, mot du cahier des charges, affiché « site ») : Maison des Aînés, Université du Temps
  de Vivre, ou un site extérieur, avec son adresse. Chaque activité appartient à un site ; les droits des collègues
  et les statistiques peuvent se régler par site ;
- le **lieu** : salle, parc, gymnase…, rattaché à un ou plusieurs sites (une salle partagée sert à plusieurs). Pour
  une activité, on ne choisit que parmi les lieux de son site. Le nom d'un lieu est propre à chaque site : deux
  sites peuvent avoir chacun leur « Salle 1 », qui sont deux lieux distincts (une séance dans l'une n'occupe pas
  l'autre). Un lieu partagé, lui, est un seul et même lieu pour tous ses sites.
"""

import uuid
from collections import Counter

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from core.charte import COULEUR_CHOICES, PICTOGRAMMES


class Ensemble(models.Model):
    """Site : Maison des Aînés, Université du Temps de Vivre, site extérieur… (liste administrable)."""

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    nom = models.CharField("nom du site", max_length=80, unique=True)
    adresse = models.CharField(
        "adresse", max_length=250, blank=True,
        help_text="Facultative. Indiquée aux participants dans les e-mails, avec le lieu de la séance.",
    )
    ordre = models.PositiveSmallIntegerField("ordre d’affichage", default=0)
    actif = models.BooleanField("actif", default=True)

    class Meta:
        ordering = ["ordre", "nom"]
        verbose_name = "site"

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
    """Salle, parc, gymnase… : rattaché à un ou plusieurs sites. Le nom est unique dans chaque site, pas d'un site à
    l'autre (administration/forms_referentiels.py, LieuForm)."""

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    nom = models.CharField("nom", max_length=120)
    sites = models.ManyToManyField(Ensemble, verbose_name="sites", related_name="lieux")
    actif = models.BooleanField("actif", default=True)

    class Meta:
        ordering = ["nom"]
        verbose_name = "lieu"

    def __str__(self):
        return self.nom

    def noms_des_sites(self):
        return ", ".join(site.nom for site in self.sites.all())

    @staticmethod
    def libelles(lieux):
        """{pk: libellé} pour une liste de choix : le nom, suivi des sites quand un autre lieu de la liste porte le
        même nom (« Salle 1 – Maison des Aînés »)."""
        lieux = list(lieux)
        doubles = Counter(lieu.nom.casefold() for lieu in lieux)
        return {
            lieu.pk: f"{lieu.nom} – {lieu.noms_des_sites() or 'sans site'}" if doubles[lieu.nom.casefold()] > 1
            else lieu.nom
            for lieu in lieux
        }


class Intervenant(models.Model):
    """Intervenant extérieur, sans compte (prestataire, association…), affiché sur la séance. Il peut recevoir un
    lien de pointage personnel : il ouvre seulement le pointage des séances du jour des activités cochées. Les
    collègues qui ont un compte sont, eux, les animateurs de l'activité (Activite.animateurs)."""

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    nom = models.CharField("nom", max_length=120)
    exterieur = models.BooleanField("intervenant extérieur", default=True)  # toujours vrai depuis 0020
    actif = models.BooleanField("actif", default=True)
    # Lien de pointage (intervenant extérieur seulement).
    email = models.EmailField("e-mail", blank=True)
    activites_pointees = models.ManyToManyField(
        "core.Activite", verbose_name="activités qu’il pointe", blank=True, related_name="intervenants_pointage"
    )
    # Seuls le sel et l'empreinte du jeton sont gardés (core/jetons.py ; audit du 21 décembre 2026, PUB-05) ; un
    # nouveau jeton à chaque envoi (PUB-04). Sel vide : lien envoyé quand le jeton était encore gardé en clair ; il
    # fonctionne jusqu'au prochain envoi.
    pointage_sel = models.CharField(max_length=32, null=True, blank=True, editable=False)
    pointage_empreinte = models.CharField(max_length=64, unique=True, null=True, blank=True, editable=False)
    # Date de fin choisie à l'envoi, au plus Parametres.lien_pointage_mois_max mois après l'envoi (PUB-04).
    lien_valable_jusqu_au = models.DateField("lien valable jusqu’au", null=True, blank=True)
    lien_envoye_le = models.DateTimeField("lien envoyé le", null=True, blank=True, editable=False)
    # Date de la désactivation : l'intervenant est supprimé après la durée réglée par le délégué à la protection des
    # données (Parametres.conservation_intervenants_inactifs_mois).
    desactive_le = models.DateTimeField(null=True, blank=True, editable=False)
    lien_utilise_le = models.DateTimeField("lien utilisé le", null=True, blank=True, editable=False)

    # Champs du lien écrits seulement par core/services/lien_pointage.py (envoi, révocation, utilisation).
    CHAMPS_DU_LIEN = ("pointage_sel", "pointage_empreinte", "lien_envoye_le", "lien_utilise_le")

    class Meta:
        ordering = ["nom"]

    def __str__(self):
        return self.nom

    def save(self, *args, **kwargs):
        # Une fiche lue avant un envoi du lien (nouveau jeton) ou une utilisation ne les défait jamais.
        if not self._state.adding and kwargs.get("update_fields") is None and not kwargs.get("force_insert"):
            kwargs["update_fields"] = [
                f.name for f in self._meta.concrete_fields if not f.primary_key and f.name not in self.CHAMPS_DU_LIEN
            ]
        super().save(*args, **kwargs)


class Activite(models.Model):
    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    nom = models.CharField("nom", max_length=120)
    ensemble = models.ForeignKey(Ensemble, verbose_name="site", on_delete=models.PROTECT, related_name="activites")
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
    # Animateurs (comptes du service) désignés pour l'activité : ils peuvent ajouter une personne au pointage de ses
    # séances, même sans accès aux fiches des participants.
    animateurs = models.ManyToManyField(
        "core.Agent", verbose_name="animateurs de l’activité", blank=True, related_name="activites_animees"
    )

    class Meta:
        ordering = ["nom"]
        verbose_name = "activité"

    def __str__(self):
        return self.nom
