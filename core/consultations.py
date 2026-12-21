"""Journal des consultations : qui a ouvert la fiche ou la liste des participants, quand et où (RGP-08).

Repris du journal des consultations de Rendevo (core/access_log.py) : chaque écran qui MONTRE les fiches des
participants (fiche, liste, modification, personnes à contacter, écrans et export « Données personnelles ») appelle
`noter`, qui écrit UNE ligne Consultation (une insertion par affichage : aucun ralentissement visible).

Règles :
- on n'écrit jamais la donnée elle-même : seulement l'agent, la date, l'écran, la personne concernée (une seule
  fiche) ou le nombre de fiches montrées (liste) ;
- rien n'est écrit quand rien n'a été montré (liste vide, requête HEAD d'un outil de contrôle) ;
- pendant un aperçu « Voir comme », la ligne est au nom de l'agent réel (comme le journal des actions) ;
- la personne est retirée des lignes à l'anonymisation de sa fiche (core/services/rgpd.py) ;
- le journal est purgé après Parametres.conservation_consultations_mois, si le délégué à la protection des données
  a renseigné cette durée (core/services/conservation.py).

Pour tracer un NOUVEL écran qui montre des fiches : appeler `noter`, puis ajouter un test qui échoue sans cet appel.
"""

from core.journal import VOIR_COMME
from core.models import Consultation

Type = Consultation.Type


def noter(request, type_, participant=None, nombre=None):
    """Écrit une consultation de l'agent connecté. `nombre` : fiches montrées (1 par défaut pour une fiche)."""
    if getattr(request, "method", "") == "HEAD":
        return None
    apercu = VOIR_COMME.get()
    agent = apercu["agent_reel"] if apercu is not None else getattr(request, "user", None)
    if agent is None or not getattr(agent, "pk", None):
        return None
    total = (1 if participant is not None else 0) if nombre is None else nombre
    if total <= 0:
        return None
    return Consultation.objects.create(
        agent=agent, agent_libelle=agent.nom_complet, type=type_, participant=participant, nombre=total
    )
