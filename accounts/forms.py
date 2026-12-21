from django import forms
from django.contrib.auth import password_validation


class ConnexionForm(forms.Form):
    email = forms.EmailField(
        label="Adresse e-mail",
        widget=forms.EmailInput(attrs={"autocomplete": "username", "autofocus": True, "inputmode": "email"}),
    )
    mot_de_passe = forms.CharField(
        label="Mot de passe", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "current-password"})
    )


class CodeForm(forms.Form):
    code = forms.CharField(
        label="Code",
        max_length=20,
        widget=forms.TextInput(
            attrs={"autocomplete": "one-time-code", "inputmode": "text", "autofocus": True, "autocapitalize": "off"}
        ),
        help_text="Les 6 chiffres affichés par votre application, ou un code de secours.",
    )


class ActivationForm(forms.Form):
    code = forms.CharField(
        label="Code à 6 chiffres affiché par l'application",
        max_length=10,
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code", "inputmode": "numeric", "autofocus": True}),
    )


class EmailForm(forms.Form):
    email = forms.EmailField(label="Adresse e-mail", widget=forms.EmailInput(attrs={"autocomplete": "username"}))


class NouveauMotDePasseForm(forms.Form):
    mot_de_passe = forms.CharField(
        label="Nouveau mot de passe",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text=password_validation.password_validators_help_text_html,
    )
    confirmation = forms.CharField(
        label="Le même, encore une fois",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, *args, agent=None, **kwargs):
        self.agent = agent
        super().__init__(*args, **kwargs)
        self.fields["mot_de_passe"].help_text = (
            "Au moins 12 caractères, avec au moins trois sortes : minuscules, majuscules, chiffres, signes. Pas de "
            "mot de passe courant, ni de mots faciles à deviner ici (Seniors, Montluçon, mairie, l’année…) : une "
            "phrase de plusieurs mots à vous est le plus sûr."
        )

    def clean(self):
        donnees = super().clean()
        mdp, conf = donnees.get("mot_de_passe"), donnees.get("confirmation")
        if mdp and conf and mdp != conf:
            self.add_error("confirmation", "Les deux mots de passe ne sont pas identiques.")
        if mdp:
            try:
                password_validation.validate_password(mdp, self.agent)
            except forms.ValidationError as erreur:
                self.add_error("mot_de_passe", erreur)
        return donnees


class ChangerMotDePasseForm(NouveauMotDePasseForm):
    actuel = forms.CharField(
        label="Mot de passe actuel", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "current-password"})
    )
    field_order = ["actuel", "mot_de_passe", "confirmation"]

    def clean_actuel(self):
        valeur = self.cleaned_data["actuel"]
        if not self.agent.check_password(valeur):
            raise forms.ValidationError("Ce n'est pas votre mot de passe actuel.")
        return valeur
