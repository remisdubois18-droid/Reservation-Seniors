"""Formulaires de l'administration (comptes, droits, paramètres, e-mails, journal)."""

from django import forms

from accounts import directory, oidc
from core.models import (
    Activite,
    Agent,
    Ensemble,
    Evenement,
    ModeConnexion,
    ModeleDroits,
    ModeleEmail,
    Niveau,
    Parametres,
)
from core.permissions import acces_pointage_seul

CHOIX_SECTEUR = [("", "Comme le niveau général"), *Niveau.choices]
CHOIX_SECTEUR_ACTIVITE = [("", "Comme son site"), *Niveau.choices]


def modes_disponibles(actuel=None):
    modes = [(ModeConnexion.LOCAL, "Mot de passe de l’application")]
    if directory.est_active() or actuel == ModeConnexion.LDAP:
        modes.append((ModeConnexion.LDAP, "Annuaire de la collectivité (mot de passe Windows)"))
    if oidc.est_active() or actuel == ModeConnexion.OIDC:
        modes.append((ModeConnexion.OIDC, "Compte Microsoft de la collectivité"))
    return modes


class IdentiteForm(forms.Form):
    nom_complet = forms.CharField(label="Prénom et nom", max_length=150)
    email = forms.EmailField(label="Adresse e-mail professionnelle")
    mode_connexion = forms.ChoiceField(label="Comment se connectera-t-elle ?", widget=forms.RadioSelect)
    identifiant_microsoft = forms.CharField(
        label="« ID d’objet » du compte Microsoft", required=False, max_length=60,
        help_text="Visible dans le portail Entra ID (fiche de l’utilisateur). Seulement pour le compte Microsoft.",
    )

    def __init__(self, *args, actuel=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["mode_connexion"].choices = modes_disponibles(actuel)
        self.fields["mode_connexion"].initial = ModeConnexion.LOCAL
        if len(self.fields["mode_connexion"].choices) == 1:
            self.fields["mode_connexion"].widget = forms.HiddenInput()
        if not oidc.est_active() and actuel != ModeConnexion.OIDC:
            del self.fields["identifiant_microsoft"]
        self.identifiant_externe = ""

    def clean(self):
        donnees = super().clean()
        mode = donnees.get("mode_connexion")
        if mode == ModeConnexion.LDAP and donnees.get("email"):
            resultat = directory.rechercher(donnees["email"])
            if resultat.statut != directory.TROUVE:
                messages = {
                    directory.INTROUVABLE: "Cette adresse n’existe pas dans l’annuaire de la collectivité.",
                    directory.AMBIGU: "Plusieurs comptes de l’annuaire ont cette adresse : voyez avec la DSI.",
                }
                raise forms.ValidationError(messages.get(resultat.statut, "L’annuaire ne répond pas. Réessayez."))
            self.identifiant_externe = resultat.identifiant
        elif mode == ModeConnexion.OIDC:
            identifiant = oidc.identifiant_depuis_saisie(donnees.get("identifiant_microsoft", ""))
            if not identifiant:
                self.add_error("identifiant_microsoft", "Collez l’« ID d’objet » (format xxxxxxxx-xxxx-…).")
            self.identifiant_externe = identifiant
        return donnees


class NouveauCompteForm(IdentiteForm):
    profil = forms.ModelChoiceField(
        label="Quel est son rôle ?",
        queryset=ModeleDroits.objects.exclude(code="intervenant"),
        widget=forms.RadioSelect,
        empty_label=None,
    )

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if Agent.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Un compte existe déjà avec cette adresse.")
        return email


class ProfilForm(forms.Form):
    """Nom et description d'un profil préréglé (rôle)."""

    nom = forms.CharField(label="Nom du profil", max_length=60)
    description = forms.CharField(
        label="Pour qui ? (une phrase)", max_length=250, required=False,
        help_text="Affichée quand on choisit le rôle d’un nouveau collègue.",
    )
    double_authentification = forms.BooleanField(
        label="Double authentification obligatoire à la connexion", required=False, initial=True,
        help_text="Décochable seulement pour un profil limité au pointage : ni fiches, ni téléphone ni e-mail des "
                  "participants, ni modification des séances, ni statistiques, ni administration. La personne ne "
                  "voit alors que le nom et le prénom des inscrits, et se connecte avec son seul mot de passe.",
    )

    def __init__(self, *args, instance=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance = instance

    def verifier_double_authentification(self, droits):
        """À appeler quand les deux formulaires (nom du rôle, droits) sont valides : la double authentification
        ne peut être facultative que pour un profil limité au pointage."""
        if not self.cleaned_data.get("double_authentification", True) and not acces_pointage_seul(droits):
            self.add_error("double_authentification", "Ce profil a plus de droits que le pointage : la double "
                                                       "authentification reste obligatoire. Cochez la case, ou "
                                                       "limitez les droits au pointage.")
            return False
        return True

    def clean_nom(self):
        nom = self.cleaned_data["nom"].strip()
        autres = ModeleDroits.objects.filter(nom__iexact=nom)
        if self.instance is not None:
            autres = autres.exclude(pk=self.instance.pk)
        if autres.exists():
            raise forms.ValidationError("Un profil porte déjà ce nom.")
        return nom


class DroitsForm(forms.Form):
    niveau_general = forms.ChoiceField(
        label="Sur toutes les activités", choices=Niveau.choices, widget=forms.RadioSelect
    )
    acces_coordonnees = forms.ChoiceField(
        label="Peut voir le téléphone et l’e-mail des participants",
        choices=Agent._meta.get_field("acces_coordonnees").choices,
        widget=forms.RadioSelect,
    )
    participants = forms.ChoiceField(label="Fiches des participants", choices=Niveau.choices, widget=forms.RadioSelect)
    peut_pointer = forms.BooleanField(label="Faire le pointage", required=False)
    statistiques = forms.BooleanField(label="Voir les statistiques et les exporter", required=False)
    referentiels = forms.BooleanField(label="Créer et modifier les activités, formules, sites, lieux et intervenants",
                                      required=False)
    parametres = forms.BooleanField(label="Régler les paramètres et les e-mails", required=False)
    journal = forms.BooleanField(label="Voir qui a modifié quoi (journal)", required=False)
    comptes = forms.BooleanField(
        label="Gérer les comptes et les droits des collègues, et les liens de pointage des intervenants extérieurs",
        required=False,
    )
    donnees_personnelles = forms.BooleanField(label="Exporter ou anonymiser une fiche (données personnelles)",
                                              required=False)

    def __init__(self, *args, avec_secteurs=False, agent=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.ensembles = list(Ensemble.objects.filter(actif=True))
        self.activites = list(
            Activite.objects.filter(actif=True).select_related("ensemble").order_by("ensemble", "nom")
        )
        self.avec_secteurs = avec_secteurs
        if avec_secteurs:
            actuels = {}
            if agent is not None:
                for d in agent.droits_secteurs.all():
                    actuels[("ens", d.ensemble_id) if d.ensemble_id else ("act", d.activite_id)] = d.niveau
            for e in self.ensembles:
                self.fields[f"ens_{e.id}"] = forms.ChoiceField(
                    label=e.nom, choices=CHOIX_SECTEUR, required=False, widget=forms.RadioSelect,
                    initial=actuels.get(("ens", e.id), ""),
                )
            for a in self.activites:
                self.fields[f"act_{a.id}"] = forms.ChoiceField(
                    label=a.nom, choices=CHOIX_SECTEUR_ACTIVITE, required=False, widget=forms.RadioSelect,
                    initial=actuels.get(("act", a.id), ""),
                )

    def champs_droits(self):
        return {k: v for k, v in self.cleaned_data.items() if not k.startswith(("ens_", "act_"))}

    def secteurs(self):
        resultat = {}
        for e in self.ensembles:
            resultat[("ensemble", e.id)] = self.cleaned_data.get(f"ens_{e.id}") or None
        for a in self.activites:
            resultat[("activite", a.id)] = self.cleaned_data.get(f"act_{a.id}") or None
        return resultat

    def champs_ensembles(self):
        return [self[f"ens_{e.id}"] for e in self.ensembles]

    def champs_activites(self):
        return [(a, self[f"act_{a.id}"]) for a in self.activites]


class ParametresForm(forms.ModelForm):
    class Meta:
        model = Parametres
        fields = [
            "nom_service", "adresse_service", "delai_retrait_heures", "seuil_absences", "periode_absences",
            "a_confirmer_reserve_place", "creation_rapide_pointage", "inactivite_minutes",
            "conservation_fiches_mois", "conservation_journal_mois",
            "attente_valable_apres_seuil", "renouvellement_jour",
            "renouvellement_mois", "reactivation_fiches",
        ]
        widgets = {"periode_absences": forms.RadioSelect}
        help_texts = {
            "adresse_service": "Mise en copie des e-mails choisis dans « E-mails aux participants ».",
            "delai_retrait_heures": (
                "Un retrait fait au moins ce nombre d’heures avant la séance est justifié d’office."
            ),
            "seuil_absences": "Nombre d’absences injustifiées à partir duquel les inscriptions sont « à confirmer ».",
            "a_confirmer_reserve_place": (
                "Oui : la place est gardée, s’il en reste, en attendant la confirmation. Non : la place n’est prise "
                "qu’à la confirmation. Par défaut : non."
            ),
            "creation_rapide_pointage": "Créer une fiche (nom, prénom) depuis l’écran de pointage.",
            "conservation_fiches_mois": "Vide : rien n’est supprimé.",
            "conservation_journal_mois": "Vide : rien n’est supprimé.",
            "attente_valable_apres_seuil": (
                "Par défaut : oui. Si non, la personne passe « à confirmer » quand une place se libère."
            ),
            "renouvellement_jour": "Par défaut : le 15.",
            "renouvellement_mois": "Par défaut : 12 (décembre).",
            "reactivation_fiches": "Par défaut : non (la fiche désactivée reste en lecture seule ; pour un retour, "
            "créer une nouvelle fiche).",
        }


class ModeleEmailForm(forms.ModelForm):
    """Réglages d'un e-mail (envoyé ou non, copie au service, délai du rappel) et son texte."""

    class Meta:
        model = ModeleEmail
        fields = ["actif", "copie_service", "delai_heures", "sujet", "corps"]
        widgets = {"corps": forms.Textarea(attrs={"rows": 12})}

    def __init__(self, *args, information=False, adresse_service="", **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.code == ModeleEmail.Code.RAPPEL_SEANCE:
            champ = self.fields["delai_heures"]
            champ.required = True
            champ.label = "Envoyé combien d’heures avant le début de la séance ?"
            champ.help_text = (
                "Entre 1 et 168 heures (une semaine). Par défaut : 48 heures, pour qu’une annulation faite après le "
                "rappel reste avant le délai de retrait."
            )
        else:
            del self.fields["delai_heures"]
        self.fields["actif"].help_text = (
            "Si cet e-mail n’est pas envoyé, les personnes concernées sont ajoutées à la liste « À contacter » "
            "pour être prévenues par téléphone." if information else "Si cet e-mail n’est pas envoyé, rien ne le "
            "remplace."
        )
        self.fields["copie_service"].help_text = (
            f"Adresse du service : {adresse_service}." if adresse_service
            else "L’adresse générique du service n’est pas encore renseignée (Régler les paramètres) : pas de copie."
        )


class AnnulationParLienForm(forms.ModelForm):
    class Meta:
        model = Parametres
        fields = ["annulation_par_lien", "annulation_tardive_lien"]
        widgets = {"annulation_tardive_lien": forms.RadioSelect}
        help_texts = {
            "annulation_par_lien": "Le lien figure dans les e-mails de confirmation et de rappel. Désactivé, il "
            "affiche « Annulation en ligne indisponible » et les e-mails invitent à prévenir le service.",
            "annulation_tardive_lien": "Par défaut : à qualifier par un agent, qui choisit ensuite « Justifié » ou "
            "« Non justifié » (comme pour un retrait fait par un agent).",
        }


DATE = {"type": "date"}


class JournalFiltreForm(forms.Form):
    debut = forms.DateField(label="Du", required=False, widget=forms.DateInput(attrs=DATE, format="%Y-%m-%d"))
    fin = forms.DateField(label="Au", required=False, widget=forms.DateInput(attrs=DATE, format="%Y-%m-%d"))
    categorie = forms.ChoiceField(
        label="Type", required=False, choices=[("", "Tout"), *Evenement.Categorie.choices], widget=forms.RadioSelect
    )
    agent = forms.ChoiceField(label="Agent", required=False, widget=forms.RadioSelect)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["agent"].choices = [("", "Tout le monde")] + [
            (str(a.uuid), a.nom_complet) for a in Agent.objects.order_by("nom_complet")
        ]
