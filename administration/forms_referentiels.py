"""Formulaires des référentiels administrables (activités, formules, sites, lieux, intervenants)."""

from django import forms
from django.db.models import Q

from core import timeutils
from core.models import Activite, Agent, Ensemble, Formule, Intervenant, Lieu, Niveau
from core.services.seances import seances_a_venir


class LieuxAvecSites(forms.RadioSelect):
    """Boutons des lieux portant les sites de chaque lieu (data-sites) : seuls ceux du site choisi s'affichent
    (core/static/core/seniors.js). Le serveur vérifie de toute façon que le lieu appartient au site."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        cle = getattr(value, "value", value)
        if cle not in ("", None):
            option["attrs"]["data-sites"] = " ".join(str(pk) for pk in getattr(self, "sites_par_lieu", {}).get(cle, []))
        return option


def sites_par_lieu(lieux):
    resultat = {}
    for lieu in lieux.prefetch_related("sites"):
        resultat[lieu.pk] = [site.pk for site in lieu.sites.all()]
    return resultat


class ActiviteForm(forms.ModelForm):
    class Meta:
        model = Activite
        fields = [
            "nom", "ensemble", "description", "lieu_defaut", "intervenant_defaut", "capacite_defaut", "pictogramme",
            "couleur", "formules", "animateurs", "actif",
        ]
        widgets = {
            "ensemble": forms.RadioSelect,
            "lieu_defaut": LieuxAvecSites,
            "intervenant_defaut": forms.RadioSelect,
            "pictogramme": forms.RadioSelect,
            "couleur": forms.RadioSelect,
            "formules": forms.CheckboxSelectMultiple,
            "animateurs": forms.CheckboxSelectMultiple,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["ensemble"].queryset = Ensemble.objects.filter(actif=True)
        self.fields["ensemble"].empty_label = None
        self.fields["ensemble"].label = "Site"
        lieux = Lieu.objects.filter(actif=True).prefetch_related("sites")
        libelles = Lieu.libelles(lieux)
        self.fields["lieu_defaut"].queryset = lieux
        self.fields["lieu_defaut"].label_from_instance = lambda lieu: libelles.get(lieu.pk, lieu.nom)
        self.fields["lieu_defaut"].empty_label = "Aucun"
        self.fields["lieu_defaut"].help_text = "Seuls les lieux du site choisi sont proposés (Sites et lieux)."
        self.fields["lieu_defaut"].widget.sites_par_lieu = sites_par_lieu(lieux)
        self.fields["intervenant_defaut"].queryset = Intervenant.objects.filter(actif=True)
        self.fields["intervenant_defaut"].empty_label = "Aucun"
        self.fields["intervenant_defaut"].label = "Intervenant extérieur par défaut (sans compte)"
        self.fields["intervenant_defaut"].help_text = (
            "Prestataire, association… Pour un collègue qui a un compte, cochez-le plutôt dans « Animateurs »."
        )
        self.fields["formules"].queryset = Formule.objects.filter(actif=True)
        self.fields["formules"].required = False  # message plus clair dans clean_formules
        self.fields["formules"].help_text = "Seules les personnes ayant l’une de ces formules pourront s’inscrire."
        # Un compte DPO (données personnelles, sans séance ni fiche) ne devient jamais animateur : il verrait alors
        # des séances et des fiches (version 1.4.2). Les animateurs déjà choisis restent proposés.
        dpo = Q(donnees_personnelles=True, niveau_general=Niveau.AUCUN, participants=Niveau.AUCUN)
        deja = Q(pk__in=self.instance.animateurs.values("pk")) if self.instance.pk else Q(pk__in=[])
        self.fields["animateurs"].queryset = (Agent.objects.filter(is_active=True).filter(~dpo | deja)
                                              .order_by("nom_complet"))
        self.fields["animateurs"].label = "Animateurs (collègues qui ont un compte)"
        self.fields["animateurs"].help_text = (
            "Tout compte actif peut être choisi, quel que soit son rôle. Les animateurs s’affichent sur chaque séance, "
            "en voient les inscrits, font le pointage et peuvent ajouter une personne arrivée sur place, sur cette "
            "activité seulement."
        )

    def clean_formules(self):
        formules = self.cleaned_data["formules"]
        if not formules:
            raise forms.ValidationError("Cochez au moins une formule.")
        return formules

    def clean_actif(self):
        actif = self.cleaned_data["actif"]
        if self.instance.pk and self.instance.actif and not actif:
            a_venir = seances_a_venir(self.instance)
            if a_venir:
                raise forms.ValidationError(
                    f"{len(a_venir)} séance(s) à venir : annulez-les d’abord (les inscrits seront prévenus)."
                )
        return actif

    def clean(self):
        donnees = super().clean()
        site, lieu = donnees.get("ensemble"), donnees.get("lieu_defaut")
        inchange = self.instance.pk and self.instance.lieu_defaut_id == getattr(lieu, "pk", None) \
            and self.instance.ensemble_id == getattr(site, "pk", None)
        if site and lieu and not inchange and not lieu.sites.filter(pk=site.pk).exists():
            self.add_error("lieu_defaut", f"Ce lieu n’est pas rattaché au site « {site} » : choisissez un lieu de ce "
                                          "site, ou rattachez-le dans Sites et lieux.")
        return donnees


class FormuleForm(forms.ModelForm):
    class Meta:
        model = Formule
        fields = ["nom", "ordre", "actif"]


class LieuForm(forms.ModelForm):
    class Meta:
        model = Lieu
        fields = ["nom", "sites", "actif"]
        widgets = {"sites": forms.CheckboxSelectMultiple}
        labels = {"nom": "Nom du lieu"}
        help_texts = {
            "nom": "Salle, parc, gymnase… Un site ne peut pas avoir deux lieux du même nom.",
            "sites": "Cochez plusieurs sites pour une même salle qui leur sert à tous (lieu partagé). Deux sites "
                     "peuvent aussi avoir chacun un lieu du même nom : ce sont alors deux lieux distincts.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        actifs = Ensemble.objects.filter(actif=True)
        if self.instance.pk:  # un site désactivé déjà coché reste visible
            actifs = actifs | Ensemble.objects.filter(pk__in=self.instance.sites.values("pk"))
        self.fields["sites"].queryset = actifs.distinct()
        self.fields["sites"].error_messages["required"] = "Cochez au moins un site."

    def clean_nom(self):
        return self.cleaned_data["nom"].strip()

    def clean(self):
        """Un seul lieu de ce nom par site (majuscules et minuscules confondues) ; d'un site à l'autre, le même nom
        désigne deux lieux distincts, sauf lieu partagé (un seul lieu, plusieurs sites cochés)."""
        donnees = super().clean()
        nom, sites = donnees.get("nom"), donnees.get("sites")
        if not nom or not sites:
            return donnees
        homonymes = Lieu.objects.filter(nom__iexact=nom).exclude(pk=self.instance.pk)
        for site in sites:
            autre = homonymes.filter(sites=site).first()
            if autre is None:
                continue
            if autre.actif:
                self.add_error("nom", f"Le site « {site} » a déjà un lieu « {autre.nom} » : donnez un autre nom à "
                                      "celui-ci, ou modifiez le lieu existant dans Sites et lieux.")
            else:
                self.add_error("nom", f"Le site « {site} » a déjà un lieu « {autre.nom} » (désactivé) : "
                                      "réactivez-le dans Sites et lieux, ou donnez un autre nom à celui-ci.")
        return donnees


class EnsembleForm(forms.ModelForm):
    class Meta:
        model = Ensemble
        fields = ["nom", "adresse", "ordre", "actif"]
        help_texts = {"ordre": "Les sites s’affichent du plus petit au plus grand nombre."}


class IntervenantForm(forms.ModelForm):
    """Intervenant extérieur, sans compte (les collègues sont des comptes, choisis comme animateurs de l'activité) :
    nom (droit « activités et listes ») ; lien de pointage : e-mail, activités qu'il pointe, date de fin (droit
    « comptes et droits », car le lien donne accès aux noms des inscrits)."""

    CHAMPS_BASE = ("nom", "actif")
    CHAMPS_LIEN = ("email", "activites_pointees", "lien_valable_jusqu_au")

    class Meta:
        model = Intervenant
        fields = ["nom", "actif", "email", "activites_pointees", "lien_valable_jusqu_au"]
        widgets = {
            "activites_pointees": forms.CheckboxSelectMultiple,
            "lien_valable_jusqu_au": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }
        labels = {"email": "Son adresse e-mail"}
        help_texts = {
            "email": "Le lien de pointage lui est envoyé à cette adresse.",
            "activites_pointees": "Le lien ouvre le pointage des séances du jour de ces activités, et rien d’autre.",
            "lien_valable_jusqu_au": "Après cette date, le lien ne fonctionne plus.",
        }

    def __init__(self, *args, base=True, lien=True, **kwargs):
        super().__init__(*args, **kwargs)
        for champ in (() if base else self.CHAMPS_BASE) + (() if lien else self.CHAMPS_LIEN):
            del self.fields[champ]
        if "activites_pointees" in self.fields:
            actives = Activite.objects.filter(actif=True)
            if self.instance.pk:
                actives = actives | Activite.objects.filter(pk__in=self.instance.activites_pointees.values("pk"))
            self.fields["activites_pointees"].queryset = actives.distinct().order_by("nom")
        if "lien_valable_jusqu_au" in self.fields and not self.initial.get("lien_valable_jusqu_au"):
            # Date de fin proposée : le 31 décembre (les adhésions vont du 1er janvier au 31 décembre).
            self.initial["lien_valable_jusqu_au"] = timeutils.fin_annee(timeutils.today().year)

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()
