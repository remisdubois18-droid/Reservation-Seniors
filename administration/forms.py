"""Formulaires de l'administration (comptes, droits, paramètres, e-mails, journal)."""

import datetime as dt

from django import forms
from django.db.models import Q

from accounts import directory, oidc
from core import liens, saisie, timeutils
from core.models import (
    Activite,
    Agent,
    EmailAutomatique,
    Ensemble,
    Evenement,
    ModeConnexion,
    ModeleDroits,
    ModeleEmail,
    Niveau,
    Parametres,
)
from core.models.parametres import liste_adresses
from core.permissions import acces_pointage_seul
from core.services import emails, emails_automatiques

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

    def __init__(self, *args, actuel=None, email_modifiable=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.email_modifiable = email_modifiable
        self.fields["mode_connexion"].choices = modes_disponibles(actuel)
        self.fields["mode_connexion"].initial = ModeConnexion.LOCAL
        if len(self.fields["mode_connexion"].choices) == 1:
            self.fields["mode_connexion"].widget = forms.HiddenInput()
        if not oidc.est_active() and actuel != ModeConnexion.OIDC:
            del self.fields["identifiant_microsoft"]
        if not email_modifiable:  # audit du 21 décembre 2026 (DRO-02) : le nom seulement
            for champ in ("email", "mode_connexion", "identifiant_microsoft"):
                if champ in self.fields:
                    self.fields[champ].disabled = True
            self.fields["email"].help_text = ("Seul l’administrateur change l’adresse e-mail, le mode de connexion et "
                                              "le compte rattaché.")
        self.identifiant_externe = ""

    def clean(self):
        donnees = super().clean()
        if not self.email_modifiable:
            return donnees  # adresse, mode et compte rattaché inchangés : rien à revérifier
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

    def __init__(self, *args, profils=None, **kwargs):
        super().__init__(*args, **kwargs)
        if profils is not None:  # profils que la personne connectée peut donner (core/permissions.py)
            self.fields["profil"].queryset = profils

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
                  "voit alors que le nom et le prénom des inscrits, et se connecte avec son seul mot de passe, "
                  "seulement depuis le réseau de la collectivité ou une tablette reconnue.",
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
        choices=[(v, "Celles de ses sites ou activités" if v == "secteurs" else e)
                 for v, e in Agent._meta.get_field("acces_coordonnees").choices],
        widget=forms.RadioSelect,
    )
    participants = forms.ChoiceField(label="Fiches des participants", choices=Niveau.choices, widget=forms.RadioSelect)
    peut_pointer = forms.BooleanField(label="Faire le pointage", required=False)
    statistiques = forms.BooleanField(label="Voir les statistiques et les exporter", required=False)
    referentiels = forms.BooleanField(label="Créer et modifier les activités, formules, sites, lieux et intervenants",
                                      required=False,
                                      help_text="Une formule est l’offre choisie à l’adhésion (par exemple "
                                                "Formule 1 ou Université du Temps de Vivre).")
    parametres = forms.BooleanField(label="Régler les paramètres et les e-mails", required=False)
    journal = forms.BooleanField(label="Voir qui a modifié quoi (journal)", required=False,
                             help_text="Le journal garde la trace des actions faites dans l’application.")
    comptes = forms.BooleanField(
        label="Gérer les comptes et les droits des collègues, et les liens de pointage des intervenants extérieurs",
        required=False,
    )
    donnees_personnelles = forms.BooleanField(
        label="Données personnelles : exporter ou anonymiser une fiche, régler la conservation, voir les consultations",
        required=False,
        help_text="Anonymiser : effacer pour toujours le nom et les coordonnées d’une personne, sans pouvoir revenir "
                  "en arrière.",
    )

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


def verifier_liens(form, champs, domaines=None, administrateur=False):
    """Refuse les adresses de sites hors des domaines autorisés (audit du 21 décembre 2026, DRO-03) dans les champs
    de texte nommés, avec un message sous chaque champ concerné."""
    liens.verifier_champs(form, champs, domaines, administrateur)


class ParametresForm(forms.ModelForm):
    class Meta:
        model = Parametres
        fields = [
            "nom_service", "adresse_service", "adresses_alertes", "contact_technique", "suppleant_technique",
            "telephone_service", "horaires_service", "adresse_postale_service",
            "accessibilite_etat", "accessibilite_date", "accessibilite_resultats", "accessibilite_contact",
            "accessibilite_schema_url", "accessibilite_plan_url", "delai_retrait_heures", "seuil_absences",
            "periode_absences",
            "a_confirmer_reserve_place", "creation_rapide_pointage", "lien_pointage_mois_max", "inactivite_minutes",
            "marge_hors_reseau_heures",
            "attente_valable_apres_seuil", "renouvellement_jour",
            "renouvellement_mois", "rappel_renouvellement_jour", "rappel_renouvellement_mois",
            "rappel_renouvellement_destinataires", "reactivation_fiches",
            "securite_contact", "securite_delai_reponse", "securite_expiration", "domaines_autorises",
        ]
        widgets = {"periode_absences": forms.RadioSelect, "rappel_renouvellement_destinataires": forms.RadioSelect,
                   "telephone_service": forms.TextInput(attrs={"inputmode": "tel", "autocomplete": "off"}),
                   "adresse_postale_service": forms.Textarea(attrs={"rows": 3}),
                   "accessibilite_etat": forms.RadioSelect,
                   "accessibilite_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                   "accessibilite_resultats": forms.Textarea(attrs={"rows": 6}),
                   "securite_expiration": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                   "domaines_autorises": forms.Textarea(attrs={"rows": 4})}
        help_texts = {
            "contact_technique": (
                "La personne à appeler quand l’application ne marche plus ou qu’une mise à jour de sécurité est "
                "urgente (nom, téléphone, adresse e-mail)."
            ),
            "suppleant_technique": "La personne qui la remplace en son absence (nom, téléphone, adresse e-mail).",
            "adresse_service": (
                "Mise en copie des e-mails choisis dans « E-mails aux participants ». Reçoit aussi un e-mail quand un "
                "pointage fait avec le lien d’un intervenant extérieur compte plus de la moitié d’absents."
            ),
            "telephone_service": (
                "Affiché en gros sur les pages ouvertes aux participants et en bas de leurs e-mails (repère "
                "{telephone_service}). Vide : rien n’est affiché."
            ),
            "horaires_service": "Par exemple : du lundi au vendredi, de 9 h à 12 h et de 14 h à 17 h.",
            "adresse_postale_service": "Adresse où recevoir les personnes. Vide : rien n’est affiché.",
            "accessibilite_etat": (
                "Tant qu’aucun audit d’accessibilité n’a été fait, l’état est « non conforme ». Changez-le après "
                "l’audit, avec sa date et ses résultats."
            ),
            "accessibilite_date": "Date de la déclaration (en général, celle de l’audit). Vide : non affichée.",
            "accessibilite_resultats": (
                "Après un audit : taux de conformité, contenus non accessibles et dérogations. Vide : la page dit "
                "que les résultats seront publiés après l’audit."
            ),
            "accessibilite_contact": (
                "Adresse à laquelle une personne signale un défaut d’accessibilité. Vide : la page renvoie au "
                "téléphone du service."
            ),
            "accessibilite_schema_url": (
                "Page du site de la collectivité où est publié son schéma pluriannuel de mise en accessibilité."
            ),
            "accessibilite_plan_url": "Page du plan d’action de l’année, s’il est publié à part.",
            "adresses_alertes": (
                "Reçoivent un e-mail quand le site, la sauvegarde de la nuit, l’envoi des e-mails ou les tâches de la "
                "nuit tombent en panne, ou quand un contrôle de la nuit trouve un problème (sauvegarde trop "
                "ancienne, copie hors du serveur de plus de 8 jours, e-mails bloqués, disque presque plein, "
                "certificat bientôt expiré). Par exemple la boîte de la personne qui gère le serveur et celle de la "
                "DSI. Plusieurs adresses : séparées par des virgules."
            ),
            "delai_retrait_heures": (
                "Un retrait fait au moins ce nombre d’heures avant la séance est justifié d’office."
            ),
            "seuil_absences": "Nombre d’absences injustifiées à partir duquel les inscriptions sont « à confirmer ».",
            "a_confirmer_reserve_place": (
                "Oui : la place est gardée, s’il en reste, en attendant la confirmation. Non : la place n’est prise "
                "qu’à la confirmation. Par défaut : non."
            ),
            "creation_rapide_pointage": "Créer une fiche (nom, prénom) depuis l’écran de pointage.",
            "marge_hors_reseau_heures": (
                "Sans réseau, la tablette garde les noms des inscrits et permet de pointer jusqu’à la fin de la "
                "dernière séance du jour plus ce nombre d’heures (de 0 à 10), et jamais plus de 10 heures après la "
                "connexion de l’agent. Passé ce délai, la tablette n’affiche plus les noms, et un pointage fait plus "
                "tard n’est pas enregistré. Par défaut : 2 heures."
            ),
            "lien_pointage_mois_max": (
                "Le lien de pointage d’un intervenant extérieur fonctionne au plus ce nombre de mois après son envoi, "
                "y compris les liens déjà envoyés (de 1 à 12). Par défaut : 4 mois ; 2 mois sont proposés pour un "
                "nouveau lien. Réglage réservé à l’administrateur."
            ),
            "attente_valable_apres_seuil": (
                "Par défaut : oui. Si non, la personne passe « à confirmer » quand une place se libère."
            ),
            "renouvellement_jour": "Par défaut : le 15.",
            "renouvellement_mois": "Par défaut : 12 (décembre).",
            "rappel_renouvellement_jour": "Par défaut : le 20. L’e-mail part la nuit qui suit, une fois par an.",
            "rappel_renouvellement_mois": "Par défaut : 12 (décembre). Entre l’ouverture et le 31 décembre.",
            "rappel_renouvellement_destinataires": (
                "L’e-mail donne le nombre de fiches à renouveler et le lien pour le faire. Par défaut : les collègues "
                "qui peuvent préparer le renouvellement."
            ),
            "reactivation_fiches": "Par défaut : non (la fiche désactivée reste en lecture seule ; pour un retour, "
            "créer une nouvelle fiche).",
            "securite_contact": (
                "Adresse donnée par le RSSI de la collectivité, publiée pour qui veut signaler une faille de sécurité."
            ),
            "securite_delai_reponse": "Tel que le RSSI l’a fixé. Vide : non indiqué.",
            "securite_expiration": (
                "Date fixée avec le RSSI, dans moins d’un an : à repousser chaque année, après avoir vérifié que "
                "l’adresse est toujours la bonne."
            ),
            "domaines_autorises": (
                "Un domaine par ligne, par exemple celui de la mairie. Seuls les sites de ces domaines (et de leurs "
                "sous-domaines) peuvent être cités dans les e-mails aux participants et dans la page « Vos données "
                "personnelles ». Toujours acceptés : cnil.fr et l’adresse de l’application. Réglage réservé à "
                "l’administrateur."
            ),
        }

    # Textes repris dans les e-mails aux participants ou sur les pages publiques : seules les adresses de sites des
    # domaines autorisés y sont acceptées (audit du 21 décembre 2026, DRO-03).
    CHAMPS_PUBLICS = ("nom_service", "telephone_service", "horaires_service", "adresse_postale_service",
                      "securite_delai_reponse",
                      "accessibilite_resultats", "accessibilite_contact", "accessibilite_schema_url",
                      "accessibilite_plan_url")

    def __init__(self, *args, administrateur=False, **kwargs):
        super().__init__(*args, **kwargs)
        # Sans choix envoyé, l'état reste celui sans audit : « non conforme ».
        self.fields["accessibilite_etat"].required = False
        self.administrateur = administrateur
        if not administrateur:  # audit du 21 décembre 2026 (DRO-03, PUB-04) : réglés par l'administrateur seulement
            del self.fields["domaines_autorises"]
            del self.fields["lien_pointage_mois_max"]
        else:
            self.fields["lien_pointage_mois_max"].required = False  # vide : la durée actuelle est gardée

    def clean_lien_pointage_mois_max(self):
        return self.cleaned_data.get("lien_pointage_mois_max") or self.instance.lien_pointage_mois_max

    def clean_accessibilite_etat(self):
        return self.cleaned_data.get("accessibilite_etat") or Parametres.EtatAccessibilite.NON
    def clean_adresses_alertes(self):
        texte = ", ".join(liste_adresses(self.cleaned_data.get("adresses_alertes", "")))
        if len(texte) > Parametres._meta.get_field("adresses_alertes").max_length:
            raise forms.ValidationError("Trop long : 500 caractères au plus, virgules comprises.")
        return texte

    def clean_domaines_autorises(self):
        lignes = [ligne.strip() for ligne in self.cleaned_data["domaines_autorises"].splitlines() if ligne.strip()]
        invalides = [ligne for ligne in lignes if not liens.normaliser_domaine(ligne)]
        if invalides:
            raise forms.ValidationError(
                f"Ce n’est pas un nom de domaine : {', '.join(invalides[:3])}. Écrivez par exemple « mairie.fr », "
                "un par ligne (sans « * » ni adresse IP)."
            )
        return "\n".join(liens.domaines_regles("\n".join(lignes)))

    def clean_nom_service(self):
        nom = self.cleaned_data["nom_service"]
        if saisie.a_des_controles(nom):
            raise forms.ValidationError("Le nom du service doit tenir sur une seule ligne.")
        return nom

    def clean(self):
        donnees = super().clean()
        verifier_liens(self, [champ for champ in self.CHAMPS_PUBLICS if champ in self.fields],
                       liens.domaines_autorises(regles=donnees.get("domaines_autorises",
                                                                   self.instance.domaines_autorises)),
                       administrateur=self.administrateur)
        ouverture = (donnees.get("renouvellement_mois"), donnees.get("renouvellement_jour"))
        rappel = (donnees.get("rappel_renouvellement_mois"), donnees.get("rappel_renouvellement_jour"))
        if None not in ouverture and None not in rappel and rappel < ouverture:
            self.add_error("rappel_renouvellement_jour",
                           "Le rappel doit partir le jour de l’ouverture du renouvellement ou après.")
        choix = donnees.get("rappel_renouvellement_destinataires")
        if choix == Parametres.DestinatairesRappel.SERVICE and not donnees.get("adresse_service"):
            self.add_error("rappel_renouvellement_destinataires",
                           "Renseignez d’abord l’adresse générique du service, ou choisissez les collègues.")
        expiration = donnees.get("securite_expiration")
        if expiration and "securite_expiration" in self.changed_data:
            aujourd_hui = timeutils.today()
            if expiration <= aujourd_hui:
                self.add_error("securite_expiration", "Choisissez une date à venir.")
            elif expiration > aujourd_hui + dt.timedelta(days=365):
                self.add_error("securite_expiration", "Choisissez une date dans moins d’un an (règle de la norme).")
        if donnees.get("securite_contact") and not expiration:
            self.add_error("securite_expiration",
                           "Indiquez jusqu’à quand ce contact est valable : sans cette date, il n’est pas publié.")
        return donnees


class TexteInformationForm(forms.ModelForm):
    """Texte de la page publique « Vos données personnelles » : réglé par le délégué à la protection des données
    (droit « Données personnelles »), pas dans « Régler les paramètres »."""

    class Meta:
        model = Parametres
        fields = ["mention_information", "adresse_dpo"]
        labels = {"mention_information": "Texte de la page",
                  "adresse_dpo": "Adresse e-mail du délégué à la protection des données"}
        widgets = {"mention_information": forms.Textarea(attrs={"rows": 20})}
        help_texts = {
            "mention_information": (
                "Une ligne qui finit par « ? » devient un titre. Dans la partie « Combien de temps ? », la durée de "
                "conservation des inscriptions écrite en chiffres (« conservées 24 mois ») suit d’elle-même la durée "
                "réglée dans « Régler la conservation des données »."
            ),
            "adresse_dpo": (
                "Reçoit, avec les administrateurs, un avis à chaque changement du texte d’un e-mail, à chaque e-mail "
                "créé et à chaque changement de cette page. Vide : seuls les administrateurs sont prévenus."
            ),
        }

    def __init__(self, *args, administrateur=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.administrateur = administrateur
        # Page ouverte avant la mise à jour (sans la case de l'adresse du DPO) : l'adresse réglée est gardée.
        if self.is_bound and "adresse_dpo" not in self.data:
            self.data = self.data.copy()
            self.data["adresse_dpo"] = self.instance.adresse_dpo

    def clean_mention_information(self):
        # Les navigateurs envoient les fins de ligne en « \r\n » : le texte est gardé avec des « \n » seulement.
        return self.cleaned_data["mention_information"].replace("\r\n", "\n")

    def clean_adresse_dpo(self):
        return (self.cleaned_data.get("adresse_dpo") or "").strip().lower()

    def clean(self):
        donnees = super().clean()
        # Page publique : seuls les sites des domaines autorisés (audit du 21 décembre 2026, DRO-03).
        verifier_liens(self, ["mention_information"], administrateur=self.administrateur)
        return donnees


class LienPersonnelForm(forms.ModelForm):
    """Durée de validité du lien personnel des e-mails : réglée par le DPO ou l'administrateur."""

    class Meta:
        model = Parametres
        fields = ["lien_personnel_jours"]
        labels = {"lien_personnel_jours": "Le lien fonctionne combien de jours après la dernière séance citée ?"}
        help_texts = {
            "lien_personnel_jours": (
                "Entre 1 et 365 jours. Par défaut : 30 jours. Chaque e-mail qui contient le lien le prolonge "
                "jusqu’à cette durée après la dernière séance qu’il cite. Un lien expiré ne fonctionne plus "
                "jamais : l’e-mail suivant en contient un nouveau. Une nouvelle durée vaut aussitôt pour les liens "
                "encore valables ; un lien déjà expiré le reste."
            ),
        }



# Durées de conservation : réservées au droit « Données personnelles » (DPO et administrateur), sur leur propre écran
# (RGP-07), comme le texte « Vos données personnelles » (TexteInformationForm). Aucune valeur par défaut pour les
# durées que le délégué à la protection des données doit fixer : vide, rien n'est supprimé.
DUREES_CONSERVATION = (
    "conservation_participants_mois", "conservation_journal_mois", "conservation_consultations_mois",
    "conservation_comptes_desactives_mois", "conservation_intervenants_inactifs_mois",
)


class ConservationForm(forms.ModelForm):
    class Meta:
        model = Parametres
        fields = [
            "conservation_participants_mois", "conservation_participants_minimum_mois", "conservation_journal_mois",
            "conservation_consultations_mois", "conservation_comptes_desactives_mois",
            "conservation_intervenants_inactifs_mois",
        ]
        labels = {
            "conservation_participants_mois": "Données des participants (mois)",
            "conservation_participants_minimum_mois": "Plus petite durée acceptée pour les participants (mois)",
            "conservation_journal_mois": "Journal des actions (mois)",
            "conservation_consultations_mois": "Journal des consultations des fiches (mois)",
            "conservation_comptes_desactives_mois": "Comptes des collègues désactivés (mois)",
            "conservation_intervenants_inactifs_mois": "Intervenants désactivés (mois)",
        }
        help_texts = {
            "conservation_participants_mois": (
                "Au-delà, chaque nuit, une séance ne garde que ses nombres d’inscrits, de présents et d’absents ; une "
                "fiche sans inscription ni adhésion depuis cette durée est supprimée. Cette durée est reprise "
                "d’elle-même dans la page « Vos données personnelles »."
            ),
            "conservation_participants_minimum_mois": (
                "Garde-fou : une durée plus courte est refusée (une faute de frappe effacerait des noms dès la nuit "
                "suivante). Vide : pas de minimum."
            ),
            "conservation_journal_mois": (
                "Qui a fait quoi : actions des agents et tâches automatiques, adresses IP. Vide : rien n’est "
                "supprimé. Une ligne qui concerne une personne ne la désigne plus après la durée des participants."
            ),
            "conservation_consultations_mois": "Qui a ouvert les fiches des participants. Vide : rien n’est supprimé.",
            "conservation_comptes_desactives_mois": (
                "Compté à partir de la désactivation. Le compte est ensuite supprimé ; son nom reste dans le "
                "journal. Vide : rien n’est supprimé."
            ),
            "conservation_intervenants_inactifs_mois": (
                "Compté à partir de la désactivation, si l’intervenant n’a plus de séance à venir. Vide : rien "
                "n’est supprimé."
            ),
        }

    def clean(self):
        donnees = super().clean()
        duree, minimum = donnees.get("conservation_participants_mois"), donnees.get(
            "conservation_participants_minimum_mois")
        ancienne_duree = self.initial.get("conservation_participants_mois")
        ancien_minimum = self.initial.get("conservation_participants_minimum_mois")
        if duree and minimum and duree < minimum:
            self.add_error("conservation_participants_mois",
                           f"La durée ne peut pas être plus courte que le minimum fixé ({minimum} mois).")
        elif (duree and ancienne_duree and duree < ancienne_duree and ancien_minimum
              and (not minimum or minimum < ancien_minimum)):
            # Le garde-fou ne se retire pas dans le même enregistrement que la baisse qu'il doit empêcher.
            self.add_error("conservation_participants_minimum_mois",
                           "Baissez d’abord le minimum et enregistrez, puis baissez la durée.")
        return donnees

# Le lien personnel n'est mis que dans le texte, au moment de l'envoi (audit du 21 décembre 2026, PUB-05).
SUJET_SANS_LIEN = "Le lien personnel ne peut pas figurer dans l’objet de l’e-mail : mettez {annulation} dans le texte."


class ModeleEmailForm(forms.ModelForm):
    """Réglages d'un e-mail (envoyé ou non, copie au service, délai du rappel) et son texte."""

    class Meta:
        model = ModeleEmail
        fields = ["actif", "copie_service", "delai_heures", "sujet", "corps"]
        widgets = {"corps": forms.Textarea(attrs={"rows": 12})}

    def __init__(self, *args, information=False, adresse_service="", administrateur=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.administrateur = administrateur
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
        if self.instance.code == ModeleEmail.Code.ANNULATION_PAR_LIEN:
            # Toujours envoyé : si l'annulation n'était pas le fait de la personne, elle l'apprend ainsi.
            del self.fields["actif"]
        if "actif" in self.fields:
            self.fields["actif"].help_text = (
                "Si cet e-mail n’est pas envoyé, les personnes concernées sont ajoutées à la liste « À contacter » "
                "pour être prévenues par téléphone." if information else "Si cet e-mail n’est pas envoyé, rien ne le "
                "remplace."
            )
        self.fields["copie_service"].help_text = (
            f"Adresse du service : {adresse_service}." if adresse_service
            else "L’adresse générique du service n’est pas encore renseignée (Régler les paramètres) : pas de copie."
        )

    def clean(self):
        donnees = super().clean()
        if "annulation" in emails.reperes_utilises(donnees.get("sujet")):
            self.add_error("sujet", SUJET_SANS_LIEN)
        verifier_liens(self, ["sujet", "corps"], administrateur=self.administrateur)
        return donnees


class ActivitesChoix(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.nom} – {obj.ensemble.nom}" + ("" if obj.actif else " (archivée)")


class EmailAutomatiqueForm(forms.ModelForm):
    """E-mail créé par l'administration : nom, moment, destinataires, activités concernées, envoi et texte."""

    activites = ActivitesChoix(
        label="Activités", queryset=Activite.objects.none(), required=False, widget=forms.CheckboxSelectMultiple
    )

    class Meta:
        model = EmailAutomatique
        fields = ["nom", "moment", "delai", "unite", "destinataires", "portee", "sites", "activites", "actif",
                  "copie_service", "sujet", "corps"]
        widgets = {
            "moment": forms.RadioSelect,
            "unite": forms.RadioSelect,
            "destinataires": forms.RadioSelect,
            "portee": forms.RadioSelect,
            "sites": forms.CheckboxSelectMultiple,
            "corps": forms.Textarea(attrs={"rows": 12}),
        }
        labels = {
            "nom": "Nom de l’e-mail",
            "moment": "Quand l’envoyer ?",
            "delai": "Combien de temps avant ou après la séance ?",
            "unite": "Compté en",
            "destinataires": "À qui l’envoyer après la séance ?",
            "portee": "Pour quelles activités ?",
            "sites": "Sites",
        }
        help_texts = {
            "nom": "Pour le retrouver dans la liste et dans le suivi des e-mails. Les participants ne le voient pas.",
            "moment": "À l’inscription : une seule fois, même pour une inscription chaque semaine. Avant la séance : "
            "une personne inscrite plus tard le reçoit aussitôt, tant que la séance n’a pas commencé.",
            "delai": "De 1 à 168 heures, ou de 1 à 60 jours.",
            "destinataires": "Présents et absents d’après le pointage : sans pointage validé, l’e-mail attend le "
            "pointage, au plus 7 jours.",
            "portee": "Choisir des sites concerne aussi les activités créées plus tard sur ces sites.",
            "actif": "Décochez pour suspendre l’envoi sans perdre le texte.",
        }

    def __init__(self, *args, adresse_service="", administrateur=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.administrateur = administrateur
        deja = self.instance.activites.all() if self.instance.pk else Activite.objects.none()
        self.fields["activites"].queryset = (
            Activite.objects.filter(Q(actif=True) | Q(pk__in=deja))
            .select_related("ensemble").order_by("ensemble__ordre", "ensemble__nom", "nom")
        )
        self.fields["sites"].queryset = Ensemble.objects.order_by("ordre", "nom")
        # Champs qui ne valent que pour certains choix : obligatoires seulement pour ces choix (à l'écran, ils ne
        # s'affichent que pour eux) ; sinon, la valeur par défaut (voir clean).
        moment = self.data.get("moment") if self.is_bound else None
        portee = self.data.get("portee") if self.is_bound else None
        M, P = EmailAutomatique.Moment, EmailAutomatique.Portee
        for champ, condition, message in (
            ("delai", moment in (M.AVANT, M.APRES), "Indiquez le délai."),
            ("unite", moment in (M.AVANT, M.APRES), "Choisissez heures ou jours."),
            ("destinataires", moment == M.APRES, "Choisissez à qui l’envoyer."),
            ("sites", portee == P.SITES, "Cochez au moins un site."),
            ("activites", portee == P.ACTIVITES, "Cochez au moins une activité."),
        ):
            self.fields[champ].required = condition or not self.is_bound
            self.fields[champ].error_messages["required"] = message
        self.fields["copie_service"].help_text = (
            f"Adresse du service : {adresse_service}. Une copie par personne : à éviter pour un e-mail envoyé à "
            "beaucoup de monde." if adresse_service
            else "L’adresse générique du service n’est pas encore renseignée (Régler les paramètres) : pas de copie."
        )

    def clean_nom(self):
        nom = " ".join(self.cleaned_data["nom"].split())
        autres = EmailAutomatique.objects.filter(nom__iexact=nom).exclude(pk=self.instance.pk)
        if autres.exists() or nom.casefold() in {libelle.casefold() for libelle in emails.LIBELLES_CODE.values()}:
            raise forms.ValidationError("Un e-mail porte déjà ce nom.")
        return nom

    def clean(self):
        donnees = super().clean()
        moment = donnees.get("moment")
        if moment == EmailAutomatique.Moment.INSCRIPTION:
            donnees["delai"] = None
        elif moment:
            unite = donnees["unite"] = donnees.get("unite") or EmailAutomatique.Unite.JOURS
            maximum = emails_automatiques.DELAI_MAX[unite]
            delai = donnees.get("delai")
            if delai is not None and not 1 <= delai <= maximum:
                self.add_error("delai", f"Entre 1 et {maximum} {EmailAutomatique.Unite(unite).label}.")
        if moment != EmailAutomatique.Moment.APRES or not donnees.get("destinataires"):
            donnees["destinataires"] = EmailAutomatique.Destinataires.INSCRITS
        if not donnees.get("unite"):
            donnees["unite"] = EmailAutomatique.Unite.JOURS
        portee = donnees.get("portee")
        if portee != EmailAutomatique.Portee.SITES:
            donnees["sites"] = Ensemble.objects.none()
        if portee != EmailAutomatique.Portee.ACTIVITES:
            donnees["activites"] = Activite.objects.none()
        if moment:
            permis = emails_automatiques.reperes(moment)
            if "annulation" in emails.reperes_utilises(donnees.get("sujet")) and "annulation" in permis:
                self.add_error("sujet", SUJET_SANS_LIEN)
            for champ in ("sujet", "corps"):
                inconnus = sorted(emails.reperes_utilises(donnees.get(champ)) - set(permis))
                if "annulation" in inconnus:
                    self.add_error(champ, "Le lien d’annulation n’a plus de sens après la séance : retirez "
                                          "{annulation}.")
                    inconnus.remove("annulation")
                if inconnus:
                    liste = ", ".join("{" + r + "}" for r in inconnus)
                    self.add_error(champ, f"Repère inconnu : {liste}. Vérifiez l’orthographe (liste ci-dessus).")
        verifier_liens(self, ["sujet", "corps"], administrateur=self.administrateur)
        return donnees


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


class DatesBornees:
    """Filtres « Du » et « Au » : dates entre 2000 et 2100 (une date extrême ne casse pas la page)."""

    def _jour_borne(self, nom):
        jour = self.cleaned_data.get(nom)
        if jour and not saisie.DATE_MIN <= jour <= saisie.DATE_MAX:
            raise forms.ValidationError("Indiquez une date entre 2000 et 2100.")
        return jour

    def clean_debut(self):
        return self._jour_borne("debut")

    def clean_fin(self):
        return self._jour_borne("fin")


class JournalFiltreForm(DatesBornees, forms.Form):
    debut = forms.DateField(label="Du", required=False, widget=forms.DateInput(attrs=DATE, format="%Y-%m-%d"))
    fin = forms.DateField(label="Au", required=False, widget=forms.DateInput(attrs=DATE, format="%Y-%m-%d"))
    categorie = forms.ChoiceField(
        label="Type", required=False, choices=[("", "Tout"), *Evenement.Categorie.choices], widget=forms.RadioSelect
    )
    agent = forms.ChoiceField(label="Agent", required=False, widget=forms.RadioSelect)

    def __init__(self, *args, seulement_rgpd=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["agent"].choices = [("", "Tout le monde")] + [
            (str(a.uuid), a.nom_complet) for a in Agent.objects.order_by("nom_complet")
        ]
        if seulement_rgpd:  # droit « Données personnelles » sans le droit « Journal » : cette catégorie seulement
            del self.fields["categorie"]


class ConsultationsFiltreForm(DatesBornees, forms.Form):
    debut = forms.DateField(label="Du", required=False, widget=forms.DateInput(attrs=DATE, format="%Y-%m-%d"))
    fin = forms.DateField(label="Au", required=False, widget=forms.DateInput(attrs=DATE, format="%Y-%m-%d"))
    agent = forms.ChoiceField(label="Agent", required=False, widget=forms.RadioSelect)
    # Fiche choisie depuis l'écran « Données personnelles » de la personne (identifiant, jamais le nom).
    personne = forms.UUIDField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["agent"].choices = [("", "Tout le monde")] + [
            (str(a.uuid), a.nom_complet) for a in Agent.objects.order_by("nom_complet")
        ]


class SecuriteConnexionsForm(forms.ModelForm):
    """Sécurité des connexions : réglée par l'administrateur seul (administration/views_securite.py)."""

    class Meta:
        model = Parametres
        fields = ["alerte_securite_email", "reseau_collectivite", "annuaire_seuil_verrouillage",
                  "annuaire_fenetre_verrouillage"]
        widgets = {"reseau_collectivite": forms.Textarea(attrs={"rows": 4, "spellcheck": "false"}),
                   "annuaire_seuil_verrouillage": forms.NumberInput(attrs={"min": 0, "max": 999}),
                   "annuaire_fenetre_verrouillage": forms.NumberInput(attrs={"min": 1, "max": 1440})}
        help_texts = {
            "annuaire_seuil_verrouillage": (
                "Nombre de mots de passe faux après lequel l’annuaire verrouille le compte Windows (à demander à la "
                "DSI) ; 0 si l’annuaire ne verrouille jamais. L’application s’arrête avant : au plus 3 essais, et "
                "2 de moins que ce seuil."
            ),
            "annuaire_fenetre_verrouillage": (
                "Durée, en minutes, pendant laquelle l’annuaire compte les mots de passe faux ou garde le compte "
                "verrouillé (à demander à la DSI). L’application suspend ensuite l’accès 5 minutes de plus, et au "
                "moins 30 minutes."
            ),
            "alerte_securite_email": (
                "Reçoit l’alerte quand beaucoup d’essais de connexion échouent (essais de mots de passe en série). "
                "Vide : tous les administrateurs la reçoivent."
            ),
            "reseau_collectivite": (
                "Une plage par ligne, par exemple 192.0.2.0/24 (adresses vues par l’application, à demander à la "
                "DSI). Un profil dont la double authentification est facultative ne se connecte sans code que depuis "
                "ces adresses ou depuis une tablette reconnue. Vide : seule la tablette reconnue le permet."
            ),
        }

    CHAMPS_ANNUAIRE = ("annuaire_seuil_verrouillage", "annuaire_fenetre_verrouillage")

    def __init__(self, *args, annuaire=True, **kwargs):
        super().__init__(*args, **kwargs)
        if not annuaire:
            # Sans connexion par l'annuaire, la règle n'est ni montrée ni effacée.
            for champ in self.CHAMPS_ANNUAIRE:
                del self.fields[champ]

    def clean_annuaire_seuil_verrouillage(self):
        seuil = self.cleaned_data["annuaire_seuil_verrouillage"]
        if seuil is not None and seuil > 999:
            raise forms.ValidationError("999 au plus.")
        if seuil in (1, 2):
            raise forms.ValidationError(
                "1 ou 2 : trop bas pour que l’application s’arrête avant l’annuaire. Voyez avec la DSI : il faut au "
                "moins 3 (ou 0 si l’annuaire ne verrouille jamais).")
        return seuil

    def clean_annuaire_fenetre_verrouillage(self):
        fenetre = self.cleaned_data["annuaire_fenetre_verrouillage"]
        if fenetre is not None and not 1 <= fenetre <= 1440:
            raise forms.ValidationError("Entre 1 et 1440 minutes.")
        return fenetre

    def clean(self):
        donnees = super().clean()
        seuil, fenetre = donnees.get("annuaire_seuil_verrouillage"), donnees.get("annuaire_fenetre_verrouillage")
        if seuil and not fenetre and "annuaire_fenetre_verrouillage" not in self.errors:
            self.add_error("annuaire_fenetre_verrouillage", "Indiquez aussi cette durée, donnée par la DSI.")
        return donnees

    def clean_reseau_collectivite(self):
        from core.security import lire_plages

        texte = self.cleaned_data["reseau_collectivite"].replace("\r\n", "\n").strip()
        try:
            plages = lire_plages(texte)
        except ValueError as erreur:
            raise forms.ValidationError(str(erreur)) from None
        return "\n".join(str(p) for p in plages)
