"""Audit du 21 décembre 2026 (DRO-02 et DRO-03) : profil « Agent » sans la gestion des comptes, sans les paramètres et
textes des e-mails, sans le journal ; nouveau profil « Responsable » ; domaines autorisés dans les liens.

- Profil « Agent » : « Comptes et droits », « Paramètres et textes des e-mails » et « Journal » retirés s'il avait
  encore les droits de la version 1.4.3 ; description mise à jour si elle n'a pas été changée dans l'administration.
- Comptes qui ont ce profil sans ajustement et ces droits : les mêmes droits retirés, SEULEMENT s'il reste au moins un
  autre compte actif avec tous les droits (l'administrateur) ; sinon rien ne change pour ces comptes (ils sont
  affichés « ajustés »), pour que quelqu'un puisse encore gérer les comptes. Un compte ajusté à la main garde ses
  droits : l'administrateur les règle lui-même.
- Profil « Responsable » ajouté s'il n'existe pas : les droits d'un agent, plus la gestion des comptes des collègues
  et le journal. Il n'est donné que par l'administrateur (core/permissions.py).
- Paramètres : liste des domaines autorisés dans les liens, vide au départ (valeur en base : l'ancienne version
  fonctionne avec).

Réversible : le retour rend les trois droits au profil « Agent » et aux comptes « Agent » non ajustés qui ont
exactement les droits du profil après cette migration ; le profil « Responsable » est supprimé s'il n'est donné à
aucun compte.
"""

from django.db import migrations, models

TOUT = {
    "niveau_general": "modification", "acces_coordonnees": "toutes", "participants": "modification",
    "peut_pointer": True, "statistiques": True, "referentiels": True, "parametres": True, "journal": True,
    "comptes": True, "donnees_personnelles": True,
}
AGENT_AVANT = {**TOUT, "donnees_personnelles": False}
RETIRES = {"comptes": False, "parametres": False, "journal": False}
AGENT_APRES = {**AGENT_AVANT, **RETIRES}
RESPONSABLE = {**AGENT_APRES, "comptes": True, "journal": True}

ANCIENNE = ("Pour les agents du Service Seniors. Tout, sauf les données personnelles (DPO). Crée et règle les comptes "
            "des collègues, sauf les comptes administrateurs et DPO.")
NOUVELLE = ("Pour les agents du Service Seniors : séances, inscriptions, fiches, statistiques, activités et listes. "
            "Ne règle ni les comptes, ni les paramètres et textes des e-mails, ni les données personnelles.")
RESPONSABLE_NOM = "Responsable"
RESPONSABLE_DESCRIPTION = ("Pour la personne que l’administrateur choisit pour l’épauler : comme un agent, plus les "
                           "comptes des collègues (sauf administrateurs, DPO et responsables) et le journal.")


def resserrer(apps, schema_editor):
    ModeleDroits = apps.get_model("core", "ModeleDroits")
    Agent = apps.get_model("core", "Agent")
    ModeleDroits.objects.filter(code="agent", description=ANCIENNE).update(description=NOUVELLE)
    if not ModeleDroits.objects.filter(code="responsable").exists():
        dernier = ModeleDroits.objects.order_by("-ordre").first()
        ModeleDroits.objects.create(code="responsable", nom=RESPONSABLE_NOM, description=RESPONSABLE_DESCRIPTION,
                                    ordre=(dernier.ordre + 1) if dernier else 1, double_authentification=True,
                                    **RESPONSABLE)
    profil = ModeleDroits.objects.filter(code="agent", **AGENT_AVANT).first()
    if profil is None:
        return  # profil déjà modifié dans l'administration : le choix de la collectivité est gardé
    ModeleDroits.objects.filter(pk=profil.pk).update(**RETIRES)
    agents = Agent.objects.filter(profil=profil, profil_ajuste=False, **AGENT_AVANT)
    administrateurs = Agent.objects.filter(is_active=True, **TOUT).exclude(pk__in=agents.values("pk"))
    if administrateurs.exists():
        agents.update(**RETIRES)
    else:
        # Personne d'autre ne gère les comptes : ces comptes gardent leurs droits, désormais ajustés.
        agents.update(profil_ajuste=True)


def rendre(apps, schema_editor):
    ModeleDroits = apps.get_model("core", "ModeleDroits")
    Agent = apps.get_model("core", "Agent")
    ModeleDroits.objects.filter(code="agent", description=NOUVELLE).update(description=ANCIENNE)
    responsable = ModeleDroits.objects.filter(code="responsable", nom=RESPONSABLE_NOM, **RESPONSABLE).first()
    if responsable is not None and not Agent.objects.filter(profil=responsable).exists():
        responsable.delete()
    profil = ModeleDroits.objects.filter(code="agent", **AGENT_APRES).first()
    if profil is None:
        return
    Agent.objects.filter(profil=profil, profil_ajuste=False, **AGENT_APRES).update(
        **dict.fromkeys(RETIRES, True))
    Agent.objects.filter(profil=profil, profil_ajuste=True, **AGENT_AVANT).update(profil_ajuste=False)
    ModeleDroits.objects.filter(pk=profil.pk).update(**dict.fromkeys(RETIRES, True))


class Migration(migrations.Migration):
    dependencies = [("core", "0029_rappel_renouvellement")]
    operations = [
        migrations.AddField(
            model_name="parametres",
            name="domaines_autorises",
            field=models.TextField(blank=True, db_default="", default="",
                                   verbose_name="domaines autorisés dans les liens"),
        ),
        migrations.RunPython(resserrer, rendre),
    ]
