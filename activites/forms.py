"""Formulaires des séances. Les listes de choix s'affichent en boutons (pas de menu déroulant)."""

import datetime as dt

from django import forms

from core import liens
from core.models import Intervenant, Lieu

ATTR_DATE = {"type": "date"}
ATTR_HEURE = {"type": "time", "step": 300}


class ChampDate(forms.DateField):
    widget = forms.DateInput(attrs=ATTR_DATE, format="%Y-%m-%d")


class ChampHeure(forms.TimeField):
    widget = forms.TimeInput(attrs=ATTR_HEURE, format="%H:%M")


class ChoixLieu(forms.ModelChoiceField):
    def __init__(self, **kwargs):
        super().__init__(
            queryset=Lieu.objects.filter(actif=True), widget=forms.RadioSelect, empty_label=None, label="Lieu", **kwargs
        )


class LieuxDuSiteMixin:
    """Le lieu se choisit parmi ceux du site de l'activité (et le lieu actuel de la séance, s'il n'en fait plus
    partie, reste proposé pour ne rien changer sans le vouloir)."""

    def __init__(self, *args, activite=None, lieu_actuel=None, **kwargs):
        super().__init__(*args, **kwargs)
        if activite is not None:
            lieux = Lieu.objects.filter(actif=True, sites=activite.ensemble_id)
            if lieu_actuel is not None:
                lieux = lieux | Lieu.objects.filter(pk=lieu_actuel.pk)
            lieux = lieux.distinct().order_by("nom").prefetch_related("sites")
            libelles = Lieu.libelles(lieux)
            self.fields["lieu"].queryset = lieux
            self.fields["lieu"].label_from_instance = lambda lieu: libelles.get(lieu.pk, lieu.nom)
            self.fields["lieu"].help_text = (
                f"Lieux du site « {activite.ensemble} » (Administration → Sites et lieux)." if lieux.exists()
                else f"Aucun lieu n’est rattaché au site « {activite.ensemble} » : ajoutez-en un dans Administration → "
                "Sites et lieux."
            )


class ChoixIntervenant(forms.ModelChoiceField):
    def __init__(self, **kwargs):
        super().__init__(
            queryset=Intervenant.objects.filter(actif=True),
            widget=forms.RadioSelect,
            required=False,
            blank=True,  # garde le choix « Personne » avec des boutons radio : on peut retirer l'intervenant
            empty_label="Personne",
            label="Intervenant extérieur (sans compte)",
            help_text="Les collègues animateurs de l’activité s’affichent d’office sur la séance.",
            **kwargs,
        )


class HorairesMixin:
    def clean(self):
        donnees = super().clean()
        debut, fin = donnees.get("heure_debut"), donnees.get("heure_fin")
        if debut and fin and fin <= debut:
            self.add_error("heure_fin", "L’heure de fin doit être après l’heure de début.")
        return donnees


class SeanceForm(LieuxDuSiteMixin, HorairesMixin, forms.Form):
    date = ChampDate(label="Date")
    heure_debut = ChampHeure(label="Heure de début")
    heure_fin = ChampHeure(label="Heure de fin")
    lieu = ChoixLieu()
    intervenant = ChoixIntervenant()
    capacite = forms.IntegerField(
        label="Nombre de places", min_value=1, max_value=500, widget=forms.NumberInput(attrs={"inputmode": "numeric"})
    )


class SeancesRepeteesForm(LieuxDuSiteMixin, HorairesMixin, forms.Form):
    premier_jour = ChampDate(label="Première séance le")
    dernier_jour = ChampDate(label="Jusqu’au")
    heure_debut = ChampHeure(label="Heure de début")
    heure_fin = ChampHeure(label="Heure de fin")
    lieu = ChoixLieu()
    intervenant = ChoixIntervenant()
    capacite = forms.IntegerField(label="Nombre de places", min_value=1, max_value=500)
    sauter_feries = forms.BooleanField(label="Ne pas créer de séance les jours fériés", required=False, initial=True)

    def clean(self):
        donnees = super().clean()
        premier, dernier = donnees.get("premier_jour"), donnees.get("dernier_jour")
        if premier and dernier:
            if dernier < premier:
                self.add_error("dernier_jour", "La date de fin doit être après la première séance.")
            elif dernier - premier > dt.timedelta(days=366):
                self.add_error("dernier_jour", "Une année au plus.")
        return donnees


class ModifierSeanceForm(LieuxDuSiteMixin, HorairesMixin, forms.Form):
    heure_debut = ChampHeure(label="Heure de début")
    heure_fin = ChampHeure(label="Heure de fin")
    lieu = ChoixLieu()
    intervenant = ChoixIntervenant()
    capacite = forms.IntegerField(label="Nombre de places", min_value=1, max_value=500)

    def __init__(self, *args, minimum=0, **kwargs):
        super().__init__(*args, **kwargs)
        self.minimum = minimum
        if minimum:
            self.fields["capacite"].help_text = f"Au moins {minimum} : c’est le nombre de personnes déjà inscrites."

    def clean_capacite(self):
        valeur = self.cleaned_data["capacite"]
        if valeur < self.minimum:
            raise forms.ValidationError(
                f"Il y a déjà {self.minimum} personnes inscrites : impossible de descendre en dessous."
            )
        return valeur


class AnnulerSeanceForm(forms.Form):
    motif = forms.CharField(
        label="Motif (il sera indiqué aux inscrits)", required=False, max_length=250,
        help_text="Ne notez jamais de raison médicale, même celle de l’intervenant. Par exemple : « Intervenant "
                  "indisponible ».",
    )

    def clean(self):
        donnees = super().clean()
        liens.verifier_champs(self, ["motif"])  # repris dans l'e-mail aux inscrits (audit du 21/12/2026, DRO-03)
        return donnees


class RechercheForm(forms.Form):
    q = forms.CharField(label="Nom ou prénom", max_length=100, required=False)


class InscriptionForm(forms.Form):
    chaque_semaine = forms.BooleanField(label="Inscrire chaque semaine", required=False)
    jusqu_au = ChampDate(label="Jusqu’au", required=False)


class RetraitForm(forms.Form):
    JUSTIF = [("oui", "Justifié"), ("non", "Non justifié")]
    justification = forms.ChoiceField(choices=JUSTIF, widget=forms.RadioSelect, required=False, label="Ce retrait est")
    # Texte libre : il appelle une raison de santé (« hospitalisée »…). Avertissement sous le champ (RGP-01) ; le
    # motif n'est montré qu'aux comptes qui voient les coordonnées et il est effacé avec la fiche.
    motif = forms.CharField(label="Motif", required=False, max_length=250,
                            help_text="Ne notez jamais de raison médicale.")
    toute_la_serie = forms.BooleanField(required=False, label="Retirer aussi toutes les séances suivantes de la série")

    def __init__(self, *args, justification_requise=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.justification_requise = justification_requise
        if justification_requise:
            self.fields["justification"].required = True
            self.fields["justification"].error_messages["required"] = "Choisissez « Justifié » ou « Non justifié »."

    def clean(self):
        donnees = super().clean()
        if self.justification_requise and donnees.get("justification") not in ("oui", "non", None):
            self.add_error("justification", "Choisissez « Justifié » ou « Non justifié ».")
        return donnees

    @property
    def justifie(self):
        valeur = self.cleaned_data.get("justification")
        return {"oui": True, "non": False}.get(valeur)
