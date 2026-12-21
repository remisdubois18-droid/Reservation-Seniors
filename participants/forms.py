import re

from django import forms
from django.urls import reverse

from core.models import DemandeDonnees, Formule, Participant


class FormulesField(forms.ModelMultipleChoiceField):
    def __init__(self, **kwargs):
        super().__init__(
            queryset=Formule.objects.filter(actif=True),
            widget=forms.CheckboxSelectMultiple,
            required=True,  # RG-01 : une adhésion porte au moins une formule
            error_messages={"required": "Cochez au moins une formule."},
            **kwargs,
        )


def controler_telephone(valeur):
    """Téléphone : 10 chiffres (espaces, points et tirets permis), ou format international (+33 6 12 34 56 78).
    Vide permis. Renvoie la valeur nettoyée."""
    valeur = (valeur or "").strip()
    if not valeur:
        return ""
    chiffres = re.sub(r"[ .\-()]", "", valeur)
    if re.fullmatch(r"\d{10}", chiffres) or re.fullmatch(r"\+\d{8,15}", chiffres):
        return valeur
    raise forms.ValidationError(
        "Ce numéro n’est pas valide : tapez 10 chiffres (par exemple 04 70 00 00 00) ou un numéro international "
        "qui commence par + (par exemple +33 4 70 00 00 00)."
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

    def __init__(self, *args, annee=None, homonymes=None, avec_coordonnees=True, peut_voir_fiche=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.homonymes = homonymes
        self.annee = annee
        self.peut_voir_fiche = peut_voir_fiche
        self.doublons = []  # fiches déjà existantes, pour l'avertissement (nom, formules, lien si l'agent peut la voir)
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

    def clean_telephone(self):
        return controler_telephone(self.cleaned_data.get("telephone", ""))

    def _decrire_doublons(self, fiches):
        self.doublons = []
        for fiche in fiches:
            formules = ""
            visible = self.peut_voir_fiche is not None and self.peut_voir_fiche(fiche)
            if visible and self.annee:
                adhesion = fiche.adhesions.filter(annee=self.annee).first()
                if adhesion:
                    formules = ", ".join(f.nom for f in adhesion.formules.all())
            self.doublons.append({
                "nom": f"{fiche.prenom} {fiche.nom}",
                "formules": formules,
                "url": reverse("participants:fiche", args=[fiche.uuid]) if visible else "",
            })

    def clean(self):
        donnees = super().clean()
        if self.homonymes is not None and donnees.get("nom") and donnees.get("prenom"):
            fiches = list(self.homonymes(donnees["nom"], donnees["prenom"])[:5])
            if fiches:
                self._decrire_doublons(fiches)
            if fiches and not donnees.get("homonyme_confirme"):
                self.add_error(
                    "homonyme_confirme",
                    "Une fiche existe déjà avec ce nom et ce prénom. Vérifiez qu’il ne s’agit pas de la même "
                    "personne, puis cochez la case pour continuer.",
                )
        return donnees


class FormulesForm(forms.Form):
    formules = FormulesField(label="Formule(s)")


class DemandeDonneesForm(forms.Form):
    """Demande d'une personne sur ses données (lien personnel) : copie, correction, effacement, limitation ou
    opposition."""

    type = forms.ChoiceField(
        label="Que souhaitez-vous ?",
        choices=[
            (DemandeDonnees.Type.COPIE, "Recevoir une copie de mes données"),
            (DemandeDonnees.Type.CORRECTION, "Faire corriger une information"),
            (DemandeDonnees.Type.EFFACEMENT, "Faire effacer mes données"),
            (DemandeDonnees.Type.LIMITATION, "Limiter l’utilisation de mes données"),
            (DemandeDonnees.Type.OPPOSITION, "M’opposer à l’utilisation de mes données"),
        ],
        widget=forms.RadioSelect,
        error_messages={"required": "Choisissez votre demande.", "invalid_choice": "Choisissez votre demande."},
    )
    precisions = forms.CharField(
        label="Précisions",
        required=False,
        max_length=DemandeDonnees.PRECISIONS_MAX,
        widget=forms.Textarea(attrs={"rows": 4, "maxlength": DemandeDonnees.PRECISIONS_MAX}),
        help_text="Obligatoire pour une correction : indiquez ce qu’il faut corriger. Inutile de redonner vos "
                  "coordonnées, le service les a déjà.",
        error_messages={"max_length": "Les précisions sont trop longues : %(limit_value)d caractères au plus."},
    )

    def clean_precisions(self):
        # Caractères de contrôle (sauf retour à la ligne et tabulation) remplacés : le texte est affiché aux agents.
        texte = self.cleaned_data["precisions"].replace("\r\n", "\n")
        return "".join(c if c in "\n\t" or c.isprintable() else " " for c in texte).strip()

    def clean(self):
        donnees = super().clean()
        if donnees.get("type") == DemandeDonnees.Type.CORRECTION and not donnees.get("precisions"):
            self.add_error("precisions", "Indiquez ce qu’il faut corriger.")
        return donnees
