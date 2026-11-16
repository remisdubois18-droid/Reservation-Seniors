"""Formulaires des référentiels administrables (activités, formules, sites, lieux, intervenants)."""

from django import forms

from core.models import Activite, Agent, Ensemble, Formule, Intervenant, Lieu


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
            "couleur", "formules", "actif",
        ]
        widgets = {
            "ensemble": forms.RadioSelect,
            "lieu_defaut": LieuxAvecSites,
            "intervenant_defaut": forms.RadioSelect,
            "pictogramme": forms.RadioSelect,
            "couleur": forms.RadioSelect,
            "formules": forms.CheckboxSelectMultiple,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["ensemble"].queryset = Ensemble.objects.filter(actif=True)
        self.fields["ensemble"].empty_label = None
        self.fields["ensemble"].label = "Site"
        lieux = Lieu.objects.filter(actif=True)
        self.fields["lieu_defaut"].queryset = lieux
        self.fields["lieu_defaut"].empty_label = "Aucun"
        self.fields["lieu_defaut"].help_text = "Seuls les lieux du site choisi sont proposés (Sites et lieux)."
        self.fields["lieu_defaut"].widget.sites_par_lieu = sites_par_lieu(lieux)
        self.fields["intervenant_defaut"].queryset = Intervenant.objects.filter(actif=True)
        self.fields["intervenant_defaut"].empty_label = "Aucun"
        self.fields["formules"].queryset = Formule.objects.filter(actif=True)
        self.fields["formules"].required = False  # message plus clair dans clean_formules
        self.fields["formules"].help_text = "Seules les personnes ayant l’une de ces formules pourront s’inscrire."

    def clean_formules(self):
        formules = self.cleaned_data["formules"]
        if not formules:
            raise forms.ValidationError("Cochez au moins une formule.")
        return formules

    def clean(self):
        donnees = super().clean()
        site, lieu = donnees.get("ensemble"), donnees.get("lieu_defaut")
        if site and lieu and not lieu.sites.filter(pk=site.pk).exists():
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
        help_texts = {"nom": "Salle, parc, gymnase…", "sites": "Un lieu partagé peut servir à plusieurs sites."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        actifs = Ensemble.objects.filter(actif=True)
        if self.instance.pk:  # un site désactivé déjà coché reste visible
            actifs = actifs | Ensemble.objects.filter(pk__in=self.instance.sites.values("pk"))
        self.fields["sites"].queryset = actifs.distinct()
        self.fields["sites"].error_messages["required"] = "Cochez au moins un site."


class EnsembleForm(forms.ModelForm):
    class Meta:
        model = Ensemble
        fields = ["nom", "adresse", "ordre", "actif"]
        help_texts = {"ordre": "Les sites s’affichent du plus petit au plus grand nombre."}


class IntervenantForm(forms.ModelForm):
    class Meta:
        model = Intervenant
        fields = ["nom", "exterieur", "compte", "actif"]
        widgets = {"compte": forms.RadioSelect}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        libres = Agent.objects.filter(is_active=True, intervenant__isnull=True)
        if self.instance.pk and self.instance.compte_id:
            libres = libres | Agent.objects.filter(pk=self.instance.compte_id)
        self.fields["compte"].queryset = libres.order_by("nom_complet")
        self.fields["compte"].empty_label = "Aucun compte"
        self.fields["compte"].help_text = (
            "Compte qui pourra pointer les séances de cet intervenant (accès « pointage seul »)."
        )
