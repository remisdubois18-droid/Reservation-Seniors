"""Comptes de démonstration : plus aucun mot de passe connu d'avance (audit du 21 décembre 2026, constat CHA-07).

Jusqu'ici, seed_demo donnait à ses trois comptes (admin@exemple.fr, agent@exemple.fr, animateur@exemple.fr) un mot de
passe écrit dans le code source : sur une recette joignable, le premier venu devenait administrateur. Sur une base où
les données de démonstration ont été chargées, ces trois comptes perdent leur mot de passe (inutilisable, ce qui
ferme aussi leurs sessions) et leur double authentification. Pour en obtenir de nouveaux, tirés au hasard :
« seniors-manage seed_demo --nouveaux-mots-de-passe ».

Sans effet en production (les données de démonstration y sont refusées) ni sur un autre compte. Pas de retour
arrière : l'ancienne version fonctionne avec (les comptes restent simplement sans mot de passe utilisable).
"""

from django.contrib.auth.hashers import make_password
from django.db import migrations

EMAILS_DEMO = ["admin@exemple.fr", "agent@exemple.fr", "animateur@exemple.fr"]


def neutraliser(apps, schema_editor):
    Parametres = apps.get_model("core", "Parametres")
    Agent = apps.get_model("core", "Agent")
    CodeSecours = apps.get_model("core", "CodeSecours")
    if not Parametres.objects.filter(pk=1, donnees_demo=True).exists():
        return
    for agent in Agent.objects.filter(email__in=EMAILS_DEMO):
        agent.password = make_password(None)
        agent.totp_secret = ""
        agent.totp_confirme_le = None
        agent.totp_dernier_pas = 0
        agent.save(update_fields=["password", "totp_secret", "totp_confirme_le", "totp_dernier_pas"])
        CodeSecours.objects.filter(agent=agent).delete()


class Migration(migrations.Migration):
    dependencies = [("core", "0034_contact_securite")]

    operations = [migrations.RunPython(neutraliser, migrations.RunPython.noop)]
