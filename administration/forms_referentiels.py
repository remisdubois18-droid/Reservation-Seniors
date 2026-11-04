"""Formulaires des référentiels administrables (activités, formules, lieux, ensembles, intervenants)."""

from django import forms

from core.models import Activite, Agent, Ensemble, Formule, Intervenant, Lieu


class ActiviteForm(forms.ModelForm):
    class Meta:
        model = Activite
        fields = [
            "nom", "ensemble", "description", "lieu_defaut", "intervenant_defaut", "capacite_defaut", "pictogramme",
            "couleur", "formules", "actif",
        ]
        widgets = {
            "ensemble": forms.RadioSelect,
            "lieu_defaut": forms.RadioSelect,
            "intervenant_defaut": forms.RadioSelect,
            "pictogramme": forms.RadioSelect,
            "couleur": forms.RadioSelect,
            "formules": forms.CheckboxSelectMultiple,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["ensemble"].queryset = Ensemble.objects.filter(actif=True)
        self.fields["ensemble"].empty_label = None
        self.fields["lieu_defaut"].queryset = Lieu.objects.filter(actif=True)
        self.fields["lieu_defaut"].empty_label = "Aucun"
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


class FormuleForm(forms.ModelForm):
    class Meta:
        model = Formule
        fields = ["nom", "ordre", "actif"]


class LieuForm(forms.ModelForm):
    class Meta:
        model = Lieu
        fields = ["nom", "actif"]


class EnsembleForm(forms.ModelForm):
    class Meta:
        model = Ensemble
        fields = ["nom", "ordre", "actif"]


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
