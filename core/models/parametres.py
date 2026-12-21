"""Paramètres modifiables par l'administration, modèles d'e-mails, file d'envoi et liste « À contacter »."""

import contextlib
import contextvars
import copy
import re
import unicodedata
import uuid

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, validate_email
from django.db import models

# Mention d'information des participants, rédigée par le délégué à la protection des données de la collectivité.
# Une ligne qui finit par « ? » devient un titre (core/views.py, confidentialite).
MENTION_INFORMATION = """Qui est responsable de vos données ?
La Ville de Montluçon est le responsable du traitement.

Pourquoi vos données sont-elles utilisées ?
Ces traitements sont nécessaires pour organiser et gérer les inscriptions aux activités proposées par la structure. \
La base légale est l’intérêt légitime du responsable de traitement.

Quelles données ?
Nom et prénom de la personne concernée, date et horaire de l’activité.

Qui y a accès ?
Les agents habilités de la maison des aînés.

Combien de temps ?
Les données d’inscription aux activités sont conservées 24 mois après la date.

Quels sont vos droits ?
Pour toute question : contactez la maison des aînés. Vous pouvez aussi contacter le délégué à la protection des \
données de la collectivité : dpo@mairie-montlucon.fr
Vous pouvez demander l’accès à vos données, leur rectification, leur effacement, la limitation de leur utilisation, \
ou vous opposer à leur traitement, en contactant la maison des aînés. Si vous estimez que vos droits ne sont pas \
respectés, vous pouvez saisir la CNIL (www.cnil.fr). Aucune décision automatisée n’est prise à partir de vos données."""


# Paramètres gardés en mémoire le temps d'une requête (ou d'une étape des tâches planifiées), au lieu d'être relus en
# base à chaque règle appliquée. Rien n'est gardé d'une requête à l'autre : un réglage enregistré par un autre agent
# (autre processus du serveur) vaut dès la requête suivante.
_en_memoire = contextvars.ContextVar("parametres_en_memoire", default=None)


@contextlib.contextmanager
def parametres_en_memoire():
    """Pendant ce bloc, Parametres.charger() ne lit la base qu'une fois (vidé à chaque enregistrement des
    paramètres). Sans effet si un bloc englobant est déjà ouvert."""
    if _en_memoire.get() is not None:
        yield
        return
    jeton = _en_memoire.set({})
    try:
        yield
    finally:
        _en_memoire.reset(jeton)


def valider_une_ligne(valeur):
    """Une seule ligne : ni caractère de contrôle, ni séparateur de ligne (U+0085, U+2028, U+2029)."""
    if any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in valeur):
        raise ValidationError("Une seule ligne, sans caractère spécial.")


_SEPARATEURS = re.compile(r"[\s,;]+")


def liste_adresses(texte):
    """Adresses e-mail d'un champ qui en accepte plusieurs (séparées par des virgules, des points-virgules, des
    espaces ou des retours à la ligne), sans doublon, dans l'ordre."""
    vues = []
    for adresse in _SEPARATEURS.split(texte or ""):
        if adresse and adresse.lower() not in (a.lower() for a in vues):
            vues.append(adresse)
    return vues


def valider_adresses(texte):
    adresses = liste_adresses(texte)
    for adresse in adresses:
        try:
            validate_email(adresse)
        except ValidationError:
            raise ValidationError(f"« {adresse} » n’est pas une adresse e-mail valide.") from None
    if len(adresses) > 10:
        raise ValidationError("10 adresses au plus.")


class Parametres(models.Model):
    """Paramètres du service (une seule ligne, pk = 1)."""

    class Periode(models.TextChoices):
        ANNEE_CIVILE = "annee_civile", "Année civile (1er janvier – 31 décembre)"
        DOUZE_MOIS = "douze_mois", "Les 12 derniers mois"

    class AnnulationTardive(models.TextChoices):
        A_QUALIFIER = "a_qualifier", "À qualifier par un agent (justifiée ou non)"
        JUSTIFIEE = "justifiee", "Justifiée d’office"
        NON_JUSTIFIEE = "non_justifiee", "Non justifiée d’office (compte comme une absence)"

    class EtatAccessibilite(models.TextChoices):
        NON = "non", "non conforme"
        PARTIEL = "partiel", "partiellement conforme"
        TOTAL = "total", "totalement conforme"

    class DestinatairesRappel(models.TextChoices):
        COMPTES = "comptes", "Les collègues qui peuvent préparer le renouvellement"
        SERVICE = "service", "L’adresse générique du service"
        LES_DEUX = "les_deux", "Les deux"
        AUCUN = "aucun", "Personne (pas d’e-mail de rappel)"

    nom_service = models.CharField("nom du service", max_length=120, default="Service Seniors")
    delai_retrait_heures = models.PositiveSmallIntegerField(
        "délai de retrait justifié (heures)", default=24, validators=[MaxValueValidator(720)]
    )
    seuil_absences = models.PositiveSmallIntegerField(
        "seuil d'absences répétées", default=3, validators=[MinValueValidator(1), MaxValueValidator(50)]
    )
    periode_absences = models.CharField(
        "période de calcul des absences", max_length=12, choices=Periode.choices, default=Periode.ANNEE_CIVILE
    )
    adresse_service = models.EmailField("adresse générique du service (copie des e-mails)", blank=True)
    # Coordonnées données aux participants (pages publiques, e-mails) : un élément vide n'est pas affiché.
    telephone_service = models.CharField("téléphone du service", max_length=30, blank=True, db_default="")
    horaires_service = models.CharField("horaires d'ouverture du service", max_length=200, blank=True, db_default="")
    adresse_postale_service = models.TextField(
        "adresse postale du service", max_length=300, blank=True, db_default=""
    )
    # Déclaration d'accessibilité (page publique « Accessibilité » et pied de chaque page). Sans audit, l'état est
    # « non conforme » : l'administrateur le change après un audit, avec sa date et ses résultats.
    accessibilite_etat = models.CharField(
        "état de conformité au référentiel d'accessibilité (RGAA)", max_length=8,
        choices=EtatAccessibilite.choices, default=EtatAccessibilite.NON, db_default=EtatAccessibilite.NON,
    )
    accessibilite_date = models.DateField("date de la déclaration d'accessibilité", null=True, blank=True)
    accessibilite_resultats = models.TextField(
        "résultats de l'audit et contenus non accessibles", max_length=20000, blank=True, db_default=""
    )
    accessibilite_contact = models.EmailField("adresse e-mail du contact accessibilité", blank=True, db_default="")
    accessibilite_schema_url = models.URLField(
        "adresse du schéma pluriannuel de mise en accessibilité", max_length=500, blank=True, db_default=""
    )
    accessibilite_plan_url = models.URLField(
        "adresse du plan d'action de l'année", max_length=500, blank=True, db_default=""
    )
    contact_technique = models.CharField("contact technique", max_length=200, blank=True, db_default="")
    suppleant_technique = models.CharField(
        "suppléant du contact technique", max_length=200, blank=True, db_default=""
    )
    # EXP-01 : alerte par e-mail quand le site, la copie de la nuit, les e-mails ou les tâches de la nuit tombent en
    # panne (unité systemd seniors-alerte@, commande alerter_panne). Vide : l'alerte n'est écrite que dans le journal
    # du système. db_default : une version antérieure remise en service écrit sans ce champ.
    adresses_alertes = models.CharField(
        "adresses qui reçoivent les alertes de panne", max_length=500, blank=True, default="", db_default="",
        validators=[valider_adresses],
    )
    creation_rapide_pointage = models.BooleanField(
        "création rapide d'une fiche depuis le pointage", default=False
    )
    a_confirmer_reserve_place = models.BooleanField(
        "une inscription « à confirmer » réserve une place", default=False
    )
    # Choix qui complètent le cahier des charges (docs/exigences.md, section 5) : valeur par défaut = choix retenu.
    attente_valable_apres_seuil = models.BooleanField(
        "une place en liste d'attente prise avant le seuil d'absences reste valable", default=True
    )
    renouvellement_jour = models.PositiveSmallIntegerField(
        "ouverture du renouvellement : jour", default=15, validators=[MinValueValidator(1), MaxValueValidator(31)]
    )
    renouvellement_mois = models.PositiveSmallIntegerField(
        "ouverture du renouvellement : mois", default=12, validators=[MinValueValidator(1), MaxValueValidator(12)]
    )
    # Rappel du renouvellement (UTI-01) : un e-mail par an, avant la bascule du 1er janvier, vers les destinataires
    # choisis ; envoyé par la file d'envoi (tâches de la nuit), jamais pendant une requête.
    rappel_renouvellement_jour = models.PositiveSmallIntegerField(
        "rappel du renouvellement : jour", default=20, db_default=20,
        validators=[MinValueValidator(1), MaxValueValidator(31)],
    )
    rappel_renouvellement_mois = models.PositiveSmallIntegerField(
        "rappel du renouvellement : mois", default=12, db_default=12,
        validators=[MinValueValidator(1), MaxValueValidator(12)],
    )
    rappel_renouvellement_destinataires = models.CharField(
        "rappel du renouvellement : destinataires", max_length=10, choices=DestinatairesRappel.choices,
        default=DestinatairesRappel.COMPTES, db_default=DestinatairesRappel.COMPTES,
    )
    dernier_rappel_renouvellement = models.PositiveSmallIntegerField(null=True, blank=True, editable=False)
    reactivation_fiches = models.BooleanField("permettre de réactiver une fiche désactivée", default=False)
    # Lien personnel d'annulation envoyé dans les e-mails (confirmation, rappel) : la personne annule sa venue sans
    # compte. Une annulation après le délai de retrait est par défaut « à qualifier » par un agent (RG-09).
    annulation_par_lien = models.BooleanField(
        "les participants peuvent annuler leur venue avec le lien personnel de leurs e-mails", default=True
    )
    annulation_tardive_lien = models.CharField(
        "annulation avec le lien après le délai de retrait", max_length=14, choices=AnnulationTardive.choices,
        default=AnnulationTardive.A_QUALIFIER,
    )
    # Validité du lien personnel des e-mails (annuler sa venue, « Mes données ») : ce nombre de jours après la
    # dernière séance citée dans un e-mail qui contient le lien (core/services/lien_personnel.py). Réglé par le
    # délégué à la protection des données ou l'administrateur (écran « Données personnelles »).
    lien_personnel_jours = models.PositiveSmallIntegerField(
        "validité du lien personnel des e-mails (jours après la dernière séance citée)", default=30, db_default=30,
        validators=[MinValueValidator(1), MaxValueValidator(365)],
    )
    # Audit du 21 décembre 2026 (PUB-04) : date de fin du lien de pointage d'un intervenant extérieur au plus ce
    # nombre de mois après son envoi. Réglé par l'administrateur seulement. db_default : une version antérieure remise
    # en service écrit sans ce champ.
    lien_pointage_mois_max = models.PositiveSmallIntegerField(
        "durée maximale du lien de pointage (mois)", default=4, db_default=4,
        validators=[MinValueValidator(1), MaxValueValidator(12)],
    )
    inactivite_minutes = models.PositiveSmallIntegerField(
        "déconnexion après inactivité (minutes)",
        default=60,
        validators=[MinValueValidator(5), MaxValueValidator(480)],
    )
    # Audit du 21 décembre 2026 (DRO-08) : sans réseau, la tablette garde les noms des inscrits et permet de pointer
    # jusqu'à la fin de la dernière séance du jour plus cette marge, jamais après la fin de la session de l'agent
    # (core/services/hors_connexion.py). Réglé par l'administrateur (« Régler les paramètres »).
    marge_hors_reseau_heures = models.PositiveSmallIntegerField(
        "pointage sans réseau : marge après la fin de la séance (heures)", default=2, db_default=2,
        validators=[MaxValueValidator(10)],
    )
    # RG-27 : durée fixée par le délégué à la protection des données (tableau de gestion des archives, DUA 841/16
    # « services aux personnes âgées, repas et animations diverses ») ; appliquée chaque nuit par
    # core/services/conservation.py. db_default : une version antérieure remise en service écrit sans ce champ.
    conservation_participants_mois = models.PositiveSmallIntegerField(
        "conservation des données des participants (mois)", default=24, db_default=24,
        validators=[MinValueValidator(1), MaxValueValidator(120)],
    )
    # Durées renseignées par le délégué à la protection des données (écran « Régler la conservation des données »,
    # droit « Données personnelles ») : aucune valeur par défaut. Vide = rien n'est supprimé, et un rappel s'affiche
    # aux comptes qui ont ce droit (core/services/conservation.py, reglages_manquants).
    # Plus petite durée de conservation des participants acceptée (garde-fou contre une faute de frappe).
    conservation_participants_minimum_mois = models.PositiveSmallIntegerField(
        "durée de conservation des participants : minimum accepté (mois)", null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(120)],
    )
    # Journal des actions (agents et système).
    conservation_journal_mois = models.PositiveSmallIntegerField(
        "conservation du journal des actions (mois)", null=True, blank=True, validators=[MinValueValidator(1)]
    )
    # Journal des consultations des fiches (core/consultations.py).
    conservation_consultations_mois = models.PositiveSmallIntegerField(
        "conservation du journal des consultations (mois)", null=True, blank=True, validators=[MinValueValidator(1)]
    )
    # Comptes des collègues désactivés, et intervenants extérieurs désactivés : supprimés après cette durée.
    conservation_comptes_desactives_mois = models.PositiveSmallIntegerField(
        "conservation des comptes désactivés (mois)", null=True, blank=True, validators=[MinValueValidator(1)]
    )
    conservation_intervenants_inactifs_mois = models.PositiveSmallIntegerField(
        "conservation des intervenants désactivés (mois)", null=True, blank=True, validators=[MinValueValidator(1)]
    )
    # Texte de la page publique « Vos données personnelles » (lien en bas des e-mails et de la page d'annulation).
    mention_information = models.TextField(
        "texte « Vos données personnelles »", max_length=6000, default=MENTION_INFORMATION,
        db_default=MENTION_INFORMATION,
    )
    # Audit du 21 décembre 2026 (DRO-06) : reçoit, avec les administrateurs, un avis à chaque changement d'un texte
    # d'e-mail, création d'un e-mail ou changement de la page « Vos données personnelles ». Réglée par le DPO ou
    # l'administrateur (droit « Données personnelles »). Vide : seuls les administrateurs sont prévenus.
    adresse_dpo = models.EmailField(
        "adresse e-mail du délégué à la protection des données", blank=True, default="", db_default=""
    )
    # Signalement des failles de sécurité (RFC 9116) : /.well-known/security.txt n'est publié que si le contact et la
    # date de fin de validité sont renseignés (sinon 404, rien d'inventé). Valeurs fixées par le RSSI de la
    # collectivité, saisies par le service. db_default : une version antérieure remise en service écrit sans ces champs.
    securite_contact = models.EmailField(
        "contact de sécurité (adresse e-mail du RSSI)", blank=True, default="", db_default=""
    )
    securite_delai_reponse = models.CharField(
        "délai de première réponse annoncé", max_length=120, blank=True, default="", db_default="",
        validators=[valider_une_ligne],
    )
    securite_expiration = models.DateField("informations de sécurité valables jusqu’au", null=True, blank=True)
    # Audit du 21 décembre 2026 (DRO-03) : domaines des sites que l'on peut citer dans les e-mails aux participants et
    # dans la page « Vos données personnelles » (un par ligne, sous-domaines compris), en plus de cnil.fr et de
    # l'adresse de l'application (core/liens.py). Réglé par l'administrateur seulement. db_default : une version
    # antérieure remise en service écrit sans ce champ.
    domaines_autorises = models.TextField("domaines autorisés dans les liens", blank=True, default="", db_default="")
    # Sécurité des connexions, réglée par l'administrateur seul (administration, « Sécurité des connexions ») :
    # adresse qui reçoit les alertes d'essais en série (vide : tous les administrateurs) ; plages d'adresses du réseau
    # de la collectivité (CIDR, une par ligne), d'où un profil limité au pointage peut se connecter sans code.
    alerte_securite_email = models.EmailField(
        "adresse qui reçoit les alertes de sécurité", blank=True, default="", db_default="")
    reseau_collectivite = models.TextField(
        "plages d’adresses du réseau de la collectivité", blank=True, default="", db_default="", max_length=2000)
    # Politique de verrouillage de l'annuaire de la collectivité (à demander à la DSI), réglée par l'administrateur
    # seul : seuil (nombre de mots de passe faux avant que l'annuaire verrouille le compte Windows ; 0 = jamais) et
    # durée de sa fenêtre en minutes. L'application en tire son propre budget (accounts/services.py,
    # politique_annuaire). Vide : 3 essais, puis 30 minutes de suspension, et un rappel aux administrateurs.
    annuaire_seuil_verrouillage = models.PositiveSmallIntegerField(
        "seuil de verrouillage de l’annuaire", null=True, blank=True)
    annuaire_fenetre_verrouillage = models.PositiveSmallIntegerField(
        "durée du verrouillage de l’annuaire (minutes)", null=True, blank=True)
    donnees_demo = models.BooleanField("données de démonstration chargées", default=False, editable=False)
    derniere_bascule_annuelle = models.PositiveSmallIntegerField(null=True, blank=True, editable=False)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "paramètres"

    def save(self, *args, **kwargs):
        # La validité du lien personnel ne change que par core/services/lien_personnel.changer_duree, qui remplace
        # d'abord les liens expirés : un enregistrement des autres réglages ne la remet jamais à une valeur ancienne.
        if not self._state.adding and kwargs.get("update_fields") is None and not kwargs.get("force_insert"):
            kwargs["update_fields"] = [
                f.name for f in self._meta.concrete_fields if not f.primary_key and f.name != "lien_personnel_jours"
            ]
        super().save(*args, **kwargs)
        Parametres.oublier()

    @classmethod
    def charger(cls):
        """Les paramètres. Dans un bloc parametres_en_memoire() (chaque requête), lus en base une seule fois ; chaque
        appel renvoie une copie, qu'on peut modifier et enregistrer sans toucher à celle gardée en mémoire. Tous les
        champs sont gardés, quels qu'ils soient."""
        memoire = _en_memoire.get()
        if memoire is None:
            return cls.objects.get_or_create(pk=1)[0]
        if "parametres" not in memoire:
            memoire["parametres"] = cls.objects.get_or_create(pk=1)[0]
        return copy.copy(memoire["parametres"])

    @staticmethod
    def oublier():
        """Vide la copie en mémoire : la prochaine lecture repasse par la base."""
        memoire = _en_memoire.get()
        if memoire is not None:
            memoire.pop("parametres", None)

    @property
    def telephone_lien(self):
        """Numéro pour un lien « tel: » : chiffres seulement, avec le « + » international s'il y en a un."""
        numero = re.sub(r"[^\d+]", "", self.telephone_service)
        return numero[:1] + numero[1:].replace("+", "")

    @property
    def a_des_coordonnees(self):
        return bool(self.telephone_service or self.horaires_service or self.adresse_postale_service)


class ModeleEmail(models.Model):
    """Texte d'un e-mail envoyé aux participants, modifiable dans l'administration."""

    class Code(models.TextChoices):
        INSCRIPTION_CONFIRMEE = "inscription_confirmee", "Confirmation d’inscription"
        RAPPEL_SEANCE = "rappel_seance", "Rappel avant la séance"
        INSCRIT_DEPUIS_ATTENTE = "inscrit_depuis_attente", "Inscription depuis la liste d’attente"
        SEANCE_MODIFIEE = "seance_modifiee", "Modification de séance"
        SEANCE_ANNULEE = "seance_annulee", "Annulation de séance"
        ANNULATION_PAR_LIEN = "annulation_par_lien", "Confirmation d’une annulation faite avec le lien"

    code = models.CharField(max_length=30, choices=Code.choices, unique=True)
    sujet = models.CharField("objet", max_length=200)
    corps = models.TextField("texte", max_length=4000)
    # Réglages (Administration → Régler les e-mails) : envoyé ou non, adresse du service en copie, délai du rappel.
    actif = models.BooleanField("envoyer cet e-mail", default=True)
    copie_service = models.BooleanField("mettre l’adresse générique du service en copie", default=True)
    delai_heures = models.PositiveSmallIntegerField(
        "envoyé combien d'heures avant le début de la séance", null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(168)],
    )
    modifie_le = models.DateTimeField(auto_now=True)
    modifie_par = models.ForeignKey("core.Agent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["code"]
        verbose_name = "modèle d'e-mail"


class EmailAutomatique(models.Model):
    """E-mail créé par l'administration : envoyé à l'inscription, avant ou après les séances des activités choisies
    (core/services/emails_automatiques.py). Les e-mails de ModeleEmail, eux, sont prévus par l'application."""

    class Moment(models.TextChoices):
        INSCRIPTION = "inscription", "À l’inscription"
        AVANT = "avant", "Avant la séance"
        APRES = "apres", "Après la séance"

    class Unite(models.TextChoices):
        HEURES = "heures", "heures"
        JOURS = "jours", "jours"

    class Destinataires(models.TextChoices):
        INSCRITS = "inscrits", "Toutes les personnes inscrites"
        PRESENTS = "presents", "Les personnes venues (pointées présentes)"
        ABSENTS = "absents", "Les personnes inscrites qui ne sont pas venues (pointées absentes)"

    class Portee(models.TextChoices):
        TOUTES = "toutes", "Toutes les activités"
        SITES = "sites", "Les activités de certains sites"
        ACTIVITES = "activites", "Certaines activités"

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    nom = models.CharField("nom de l’e-mail", max_length=80, unique=True)
    moment = models.CharField("moment de l’envoi", max_length=12, choices=Moment.choices, default=Moment.AVANT)
    delai = models.PositiveSmallIntegerField(
        "délai", null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(168)]
    )
    unite = models.CharField("unité du délai", max_length=6, choices=Unite.choices, default=Unite.JOURS)
    # Après la séance seulement : avant la séance et à l'inscription, l'e-mail va aux personnes inscrites.
    destinataires = models.CharField(
        "destinataires", max_length=10, choices=Destinataires.choices, default=Destinataires.INSCRITS
    )
    portee = models.CharField("activités concernées", max_length=10, choices=Portee.choices, default=Portee.TOUTES)
    sites = models.ManyToManyField("core.Ensemble", verbose_name="sites", blank=True, related_name="+")
    activites = models.ManyToManyField("core.Activite", verbose_name="activités", blank=True, related_name="+")
    sujet = models.CharField("objet", max_length=200)
    corps = models.TextField("texte", max_length=4000)
    actif = models.BooleanField("envoyer cet e-mail", default=True)
    # Dernière mise en service : un e-mail « après la séance » ne part jamais pour une séance dont l'heure d'envoi
    # est antérieure (sinon, créer l'e-mail l'enverrait pour tout l'historique).
    actif_depuis = models.DateTimeField(null=True, blank=True, editable=False)
    copie_service = models.BooleanField("mettre l’adresse générique du service en copie", default=False)
    cree_le = models.DateTimeField(auto_now_add=True)
    cree_par = models.ForeignKey("core.Agent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    modifie_le = models.DateTimeField(auto_now=True)
    modifie_par = models.ForeignKey("core.Agent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["nom"]
        verbose_name = "e-mail automatique"

    def __str__(self):
        return self.nom

    @property
    def code(self):
        """Code des messages en file (EmailEnFile.code) : « auto_12 »."""
        return f"{PREFIXE_AUTOMATIQUE}{self.pk}"


PREFIXE_AUTOMATIQUE = "auto_"


class EnvoiAutomatique(models.Model):
    """Un e-mail automatique traité pour une personne et une séance : il ne part jamais deux fois."""

    email = models.ForeignKey(EmailAutomatique, on_delete=models.CASCADE, related_name="envois")
    participant = models.ForeignKey("core.Participant", on_delete=models.CASCADE, related_name="+")
    seance = models.ForeignKey("core.Seance", on_delete=models.CASCADE, related_name="+")
    le = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["email", "participant", "seance"], name="envoi_automatique_unique"),
        ]


class EmailEnFile(models.Model):
    """File d'envoi des e-mails, avec nouvelles tentatives (commande envoyer_emails, timer systemd)."""

    class Statut(models.TextChoices):
        A_ENVOYER = "a_envoyer", "À envoyer"
        ENVOYE = "envoye", "Envoyé"
        ECHEC = "echec", "Échec définitif"
        INUTILE = "inutile", "Plus utile (séance commencée, annulée ou venue annulée)"

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    code = models.CharField(max_length=30, blank=True)
    destinataire = models.EmailField()
    copie = models.EmailField(blank=True)
    sujet = models.CharField(max_length=250)
    corps = models.TextField()
    participant = models.ForeignKey(
        "core.Participant", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    # Rappel avant une séance : vérifié juste avant l'envoi (plus envoyé si la séance a commencé, est annulée ou si
    # la personne n'y est plus inscrite).
    seance = models.ForeignKey("core.Seance", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # Copie envoyée à part à l'adresse du service (texte sans le lien personnel) : ni comptée comme un envoi au
    # participant, ni signalée comme « prévenir la personne » si elle échoue.
    est_copie = models.BooleanField(default=False)
    # E-mail à un collègue (core/services/emails_agents.py) : le compte destinataire. Un lien personnel (choisir son
    # mot de passe) n'est jamais gardé ici : il est fabriqué au moment de l'envoi.
    agent = models.ForeignKey("core.Agent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # E-mail avec un lien personnel (participant, intervenant extérieur) : l'empreinte du jeton, jamais le jeton. Le
    # texte garde le repère « [lien personnel, masqué] » ; le lien y est mis au moment de l'envoi, seulement s'il est
    # toujours celui de la fiche (audit du 21 décembre 2026, PUB-05).
    lien_empreinte = models.CharField(max_length=64, blank=True, default="", db_default="", db_index=True)
    statut = models.CharField(max_length=10, choices=Statut.choices, default=Statut.A_ENVOYER)
    tentatives = models.PositiveSmallIntegerField(default=0)
    prochaine_tentative = models.DateTimeField(db_index=True)
    derniere_erreur = models.CharField(max_length=250, blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)
    envoye_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["cree_le"]


class AContacter(models.Model):
    """Personne à prévenir par téléphone ou de vive voix : sans e-mail (RG-20, section 11), ou dont l'e-mail n'a pas
    été remis (RG-32)."""

    class Raison(models.TextChoices):
        INSCRIT_DEPUIS_ATTENTE = "inscrit_depuis_attente", "Inscription depuis la liste d'attente"
        SEANCE_MODIFIEE = "seance_modifiee", "Séance modifiée"
        SEANCE_ANNULEE = "seance_annulee", "Séance annulée"
        EMAIL_NON_REMIS = "email_non_remis", "E-mail non remis"

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    participant = models.ForeignKey("core.Participant", on_delete=models.CASCADE, related_name="a_contacter")
    # E-mail en échec définitif, ou signalé « non reçu » : la ligne se ferme seule si un nouvel envoi réussit.
    email = models.ForeignKey("core.EmailEnFile", null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="a_contacter")
    seance = models.ForeignKey("core.Seance", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    raison = models.CharField(max_length=30, choices=Raison.choices)
    detail = models.CharField(max_length=250, blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)
    prevenu_le = models.DateTimeField(null=True, blank=True)
    prevenu_par = models.ForeignKey("core.Agent", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["cree_le"]
        verbose_name = "personne à contacter"
