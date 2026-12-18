"""Version 1.4.3 : le profil « Agent » n'a plus « Données personnelles » (choix du propriétaire, 18/12/2026).

Mêmes règles que dans l'outil du conservatoire : un agent gère les comptes de ses collègues en autonomie, mais ne crée
ni ne règle un compte administrateur ou DPO. Avec tous les droits, il comptait comme administrateur ; sans
« Données personnelles », il ne l'est plus (core/permissions.py).

- Profil « Agent » : « Données personnelles » retiré s'il avait encore tous les droits de départ ; description mise à
  jour si elle n'a pas été changée dans l'administration.
- Comptes qui ont ce profil sans ajustement et tous les droits : « Données personnelles » retiré aussi, SEULEMENT s'il
  reste au moins un autre compte actif avec tous les droits (l'administrateur) ; sinon rien ne change pour les comptes
  (personne ne pourrait plus créer de compte DPO), et l'administrateur règle lui-même ces comptes.

Réversible : le retour rend « Données personnelles » au profil et aux comptes « Agent » non ajustés qui ont exactement
les droits du profil après cette migration. L'ancienne version fonctionne avec.
"""

from django.db import migrations

TOUT = {
    "niveau_general": "modification", "acces_coordonnees": "toutes", "participants": "modification",
    "peut_pointer": True, "statistiques": True, "referentiels": True, "parametres": True, "journal": True,
    "comptes": True, "donnees_personnelles": True,
}
AGENT = {**TOUT, "donnees_personnelles": False}
ANCIENNE = "Pour les agents du Service Seniors. Au départ, mêmes droits que l’administrateur."
NOUVELLE = ("Pour les agents du Service Seniors. Tout, sauf les données personnelles (DPO). Crée et règle les comptes "
            "des collègues, sauf les comptes administrateurs et DPO.")


def retirer(apps, schema_editor):
    ModeleDroits = apps.get_model("core", "ModeleDroits")
    Agent = apps.get_model("core", "Agent")
    ModeleDroits.objects.filter(code="agent", description=ANCIENNE).update(description=NOUVELLE)
    profil = ModeleDroits.objects.filter(code="agent", **TOUT).first()
    if profil is None:
        return
    ModeleDroits.objects.filter(pk=profil.pk).update(donnees_personnelles=False)
    agents = Agent.objects.filter(profil=profil, profil_ajuste=False, **TOUT)
    administrateurs = Agent.objects.filter(is_active=True, **TOUT).exclude(pk__in=agents.values("pk"))
    if administrateurs.exists():
        agents.update(donnees_personnelles=False)
    else:
        # Les comptes « Agent » gardent leurs droits : désormais ajustés par rapport au profil.
        agents.update(profil_ajuste=True)


def rendre(apps, schema_editor):
    ModeleDroits = apps.get_model("core", "ModeleDroits")
    Agent = apps.get_model("core", "Agent")
    ModeleDroits.objects.filter(code="agent", description=NOUVELLE).update(description=ANCIENNE)
    profil = ModeleDroits.objects.filter(code="agent", **AGENT).first()
    if profil is None:
        return
    Agent.objects.filter(profil=profil, profil_ajuste=False, **AGENT).update(donnees_personnelles=True)
    Agent.objects.filter(profil=profil, profil_ajuste=True, **TOUT).update(profil_ajuste=False)
    ModeleDroits.objects.filter(pk=profil.pk).update(donnees_personnelles=True)


class Migration(migrations.Migration):
    dependencies = [("core", "0027_profil_dpo_et_demandes")]
    operations = [migrations.RunPython(retirer, rendre)]
