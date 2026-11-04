from django import forms

from core.models import Formule, Participant


class FormulesField(forms.ModelMultipleChoiceField):
    def __init__(self, **kwargs):
        super().__init__(
            queryset=Formule.objects.filter(actif=True),
            widget=forms.CheckboxSelectMultiple,
            required=False,
            **kwargs,
        )


class FicheForm(forms.ModelForm):
    formules = FormulesField(label="Formule(s) de l’adhésion")
    homonyme_confirme = forms.BooleanField(
        required=False, label="C’est bien une autre personne : créer quand même la fiche"
    )

    class Meta:
        model = Participant
        fields = ["nom", "prenom", "email", "telephone", "note"]
        widgets = {
            "email": forms.EmailInput(attrs={"inputmode": "email", "autocomplete": "off"}),
            "telephone": forms.TextInput(attrs={"inputmode": "tel", "autocomplete": "off"}),
            "note": forms.Textarea(attrs={"rows": 3}),
        }
        help_texts = {"note": "Visible des seuls agents. N’y notez aucune information de santé."}

    def __init__(self, *args, annee=None, homonymes=None, avec_coordonnees=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.homonymes = homonymes
        if not avec_coordonnees:
            # Profil sans accès aux coordonnées de cette personne (section 9) : ni affichées, ni modifiables.
            for champ in ("email", "telephone", "note"):
                del self.fields[champ]
        if annee:
            self.fields["formules"].label = f"Formule(s) de l’adhésion {annee}"
        for champ in ("nom", "prenom"):
            self.fields[champ].widget.attrs["autocomplete"] = "off"

    def clean_nom(self):
        return self.cleaned_data["nom"].strip()

    def clean_prenom(self):
        return self.cleaned_data["prenom"].strip()

    def clean_formules(self):
        formules = self.cleaned_data["formules"]
        if not formules:
            raise forms.ValidationError("Cochez au moins une formule.")
        return formules

    def clean(self):
        donnees = super().clean()
        if self.homonymes is not None and donnees.get("nom") and donnees.get("prenom"):
            if self.homonymes(donnees["nom"], donnees["prenom"]).exists() and not donnees.get("homonyme_confirme"):
                self.add_error(
                    "homonyme_confirme",
                    "Une fiche existe déjà avec ce nom et ce prénom. Vérifiez qu’il ne s’agit pas de la même "
                    "personne, puis cochez la case pour continuer.",
                )
        return donnees


class FormulesForm(forms.Form):
    formules = FormulesField(label="Formule(s)")

    def clean_formules(self):
        formules = self.cleaned_data["formules"]
        if not formules:
            raise forms.ValidationError("Cochez au moins une formule.")
        return formules
