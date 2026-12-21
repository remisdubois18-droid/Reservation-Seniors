"""Activation de la double authentification par un lien reçu par e-mail (AUT-01) : la preuve gardée dans la session
du navigateur. L'état de l'activation, son ouverture et le lien sont dans core/services/activation.py (constat COD-06),
repris ici ; la règle complète y est décrite."""

from django.utils.crypto import constant_time_compare, salted_hmac

from core.services.activation import (  # noqa: F401
    DUREE,
    JetonActivation,
    agent_du_lien,
    etat,
    jeton_activation,
    lien,
    limite,
    ouverte,
    ouvrir,
)

SESSION_PREUVE = "preuve_boite_email"


def _empreinte(agent):
    return salted_hmac("seniors.activation.preuve", etat(agent), algorithm="sha256").hexdigest()


def noter_preuve(request, agent):
    """Ce navigateur a ouvert un lien reçu par l'agent : il pourra activer la double authentification, tant que
    l'activation est ouverte."""
    if ouverte(agent) and not agent.a_double_authentification:
        request.session[SESSION_PREUVE] = {"pk": agent.pk, "etat": _empreinte(agent)}


def preuve_valable(request, agent):
    preuve = request.session.get(SESSION_PREUVE)
    return (isinstance(preuve, dict) and preuve.get("pk") == agent.pk and ouverte(agent)
            and constant_time_compare(str(preuve.get("etat", "")), _empreinte(agent)))


def effacer_preuve(request):
    request.session.pop(SESSION_PREUVE, None)
