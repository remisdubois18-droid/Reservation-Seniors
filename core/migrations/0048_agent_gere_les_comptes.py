"""Version 1.27.1 (choix du propriétaire, 23/12/2026) : le profil « Agent » gère de nouveau les comptes de ses
collègues, sans les paramètres et textes des e-mails, sans le journal ni les données personnelles.

- Profil « Agent » : « Comptes et droits » ajouté, sauf si l'administrateur lui a donné le journal (comptes et journal
  ensemble : ce serait un profil « Responsable », que seul l'administrateur donne) ; description mise à jour si elle
  n'a pas été changée dans l'administration.
- Comptes qui ont exactement les droits du profil « Agent » : « Comptes et droits » ajouté, sauf si l'administrateur le
  leur avait retiré. Un ancien « Responsable » (ou administrateur) repassé « Agent » le reçoit : le journal montre que
  « Journal » lui a été retiré en même temps.
- Comptes « Agent » aux droits ajustés : « Comptes et droits » rendu seulement si c'est la mise à jour précédente
  (0036) qui l'avait retiré et que personne n'a changé leurs droits depuis (le journal le dit).
- Chaque ajout est noté au journal.

Réversible : le retour retire ce droit au profil et aux comptes qui l'ont reçu ici ou avec ce profil depuis (noté au
journal). Le gardent : un compte à qui l'administrateur l'avait donné avant cette mise à jour, et un compte dont les
droits ont été changés depuis et ne sont plus ceux du profil.
"""

from django.db import connection, migrations
from django.db.migrations.recorder import MigrationRecorder

CHAMPS = ("niveau_general", "acces_coordonnees", "participants", "peut_pointer", "statistiques", "referentiels",
          "parametres", "journal", "comptes", "donnees_personnelles")
ANCIENNE = ("Pour les agents du Service Seniors : séances, inscriptions, fiches, statistiques, activités et listes. "
            "Ne règle ni les comptes, ni les paramètres et textes des e-mails, ni les données personnelles.")
NOUVELLE = ("Pour les agents du Service Seniors : séances, inscriptions, fiches, statistiques, activités, et comptes "
            "des collègues (sauf administrateurs, DPO et responsables). Ne règle ni les paramètres, ni les textes des "
            "e-mails.")
RESUME_0036 = "Droits retirés par la mise à jour (profil « Agent » sans comptes, paramètres ni journal)"
RESUME = "Droit ajouté par la mise à jour (profil « Agent » : comptes des collègues)"
RESUME_RETOUR = "Droit retiré par le retour à la version précédente (profil « Agent » : comptes des collègues)"
RETRAITS_AUTOMATIQUES = (RESUME_0036, RESUME_RETOUR)


def _droits(objet):
    return {champ: getattr(objet, champ) for champ in CHAMPS}


def _derniers_droits_modifies(Evenement, agent):
    return Evenement.objects.filter(action="droits_modifies", cible_agent_id=agent.pk).order_by("-pk").first()


def _retire_par_une_mise_a_jour(Evenement, agent):
    dernier = _derniers_droits_modifies(Evenement, agent)
    return dernier is not None and dernier.resume in RETRAITS_AUTOMATIQUES and "comptes" in (dernier.details or {})


def _dernier_changement_de_comptes(Evenement, agent):
    return Evenement.objects.filter(action="droits_modifies", cible_agent_id=agent.pk,
                                    details__has_key="comptes").order_by("-pk").first()


def _date_migration(nom):
    return MigrationRecorder(connection).migration_qs.filter(
        app="core", name=nom).values_list("applied", flat=True).first()


def _retire_par_l_administrateur(Evenement, agent, date_0036):
    """Droit retiré à la main : choix de l'administrateur, gardé. Après 0036, « Comptes » et « Journal » retirés
    ensemble sont un ancien responsable qui a simplement reçu le profil « Agent » tel qu'il était."""
    dernier = _dernier_changement_de_comptes(Evenement, agent)
    if dernier is None or dernier.resume in RETRAITS_AUTOMATIQUES or dernier.details["comptes"].get("apres"):
        return False
    return "journal" not in dernier.details or (date_0036 is not None and dernier.le < date_0036)


def _donne_avant_cette_mise_a_jour(Evenement, agent, date_0048):
    dernier = _dernier_changement_de_comptes(Evenement, agent)
    return (dernier is not None and dernier.resume != RESUME and bool(dernier.details["comptes"].get("apres"))
            and date_0048 is not None and dernier.le < date_0048)


def _noter(Evenement, agent, resume, avant, apres):
    Evenement.objects.create(
        agent_libelle="Mise à jour de l’application", categorie="compte", action="droits_modifies", resume=resume,
        cible_agent_id=agent.pk, details={"comptes": {"avant": avant, "apres": apres}},
    )


def ajouter(apps, schema_editor):
    ModeleDroits = apps.get_model("core", "ModeleDroits")
    Agent = apps.get_model("core", "Agent")
    Evenement = apps.get_model("core", "Evenement")
    ModeleDroits.objects.filter(code="agent", description=ANCIENNE).update(description=NOUVELLE)
    profil = ModeleDroits.objects.filter(code="agent", comptes=False, journal=False).first()
    if profil is None:
        return
    avant = _droits(profil)
    ModeleDroits.objects.filter(pk=profil.pk).update(comptes=True)
    apres = {**avant, "comptes": True}
    date_0036 = _date_migration("0036_droits_resserres")
    for agent in Agent.objects.filter(profil=profil):
        droits = _droits(agent)
        if not agent.comptes and not agent.journal and (
                _retire_par_une_mise_a_jour(Evenement, agent)
                or droits == avant and not _retire_par_l_administrateur(Evenement, agent, date_0036)):
            droits["comptes"] = True
            _noter(Evenement, agent, RESUME, False, True)
        Agent.objects.filter(pk=agent.pk).update(comptes=droits["comptes"], profil_ajuste=droits != apres)


def retirer(apps, schema_editor):
    ModeleDroits = apps.get_model("core", "ModeleDroits")
    Agent = apps.get_model("core", "Agent")
    Evenement = apps.get_model("core", "Evenement")
    ModeleDroits.objects.filter(code="agent", description=NOUVELLE).update(description=ANCIENNE)
    profil = ModeleDroits.objects.filter(code="agent", comptes=True, journal=False).first()
    if profil is None:
        return
    avant = _droits(profil)
    ModeleDroits.objects.filter(pk=profil.pk).update(comptes=False)
    apres = {**avant, "comptes": False}
    date_0048 = _date_migration("0048_agent_gere_les_comptes")
    for agent in Agent.objects.filter(profil=profil):
        droits = _droits(agent)
        dernier = _derniers_droits_modifies(Evenement, agent)
        if agent.comptes and not _donne_avant_cette_mise_a_jour(Evenement, agent, date_0048) and (
                droits == avant or (dernier is not None and dernier.resume == RESUME)):
            droits["comptes"] = False
            _noter(Evenement, agent, RESUME_RETOUR, True, False)
        Agent.objects.filter(pk=agent.pk).update(comptes=droits["comptes"], profil_ajuste=droits != apres)


class Migration(migrations.Migration):
    dependencies = [("core", "0047_envoi_refuse_repris")]
    operations = [migrations.RunPython(ajouter, retirer)]
