"""Aide en ligne : les guides du dépôt (docs/utilisateur/*.md) affichés dans l'application.

Une seule source : les fichiers Markdown du dépôt. Rien n'est recopié ; chaque page de l'aide est assemblée à la
demande à partir d'un ou plusieurs fichiers (ou d'extraits, par titre de section). Le rendu est volontairement
réduit à ce que les guides emploient (titres, paragraphes, listes, tableaux, gras, code, liens vers un autre guide) ;
le texte est toujours échappé avant d'être mis en forme, donc un guide ne peut pas injecter de HTML.
"""

import html
import re
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from django.urls import reverse
from django.utils.safestring import mark_safe

DOSSIER = Path(settings.BASE_DIR) / "docs" / "utilisateur"


@dataclass(frozen=True)
class PageAide:
    slug: str
    titre: str
    pour: str  # une phrase : à qui s'adresse la page
    # (fichier, titres de sections à reprendre ; None = tout le fichier)
    sources: tuple
    imprimable: bool = False


PAGES = (
    PageAide(
        "agent", "Guide de l’agent",
        "Pour les agents et les gestionnaires : pointage, inscriptions, participants, statistiques, renouvellement.",
        (("guide-agent.md", None),),
    ),
    PageAide(
        "animateur", "Guide de l’animateur",
        "Pour les animateurs des activités : se connecter, faire le pointage, pointer sans réseau.",
        (("guide-animateur.md", None),
         ("guide-agent.md", ("1. Se connecter", "2. Faire le pointage", "3. Pointer sans réseau"))),
    ),
    PageAide(
        "administrateur", "Guide de l’administrateur",
        "Pour les administrateurs : comptes et droits, activités, paramètres, e-mails, renouvellement.",
        (("guide-administrateur.md", None),),
    ),
    PageAide(
        "dpo", "Guide du délégué à la protection des données",
        "Pour le DPO : répondre aux demandes des personnes, durée de conservation, texte d’information.",
        (("guide-dpo.md", None), ("guide-administrateur.md", ("Données personnelles",))),
    ),
    PageAide(
        "glossaire", "Petit glossaire",
        "Les mots employés dans l’application, expliqués simplement.",
        (("glossaire.md", None),),
    ),
    PageAide(
        "intervenant", "Fiche de l’intervenant extérieur",
        "Une page à remettre à un intervenant extérieur (sans compte) : faire le pointage avec son lien.",
        (("fiche-intervenant.md", None),),
        imprimable=True,
    ),
)
PAR_SLUG = {page.slug: page for page in PAGES}
_FICHIER_VERS_SLUG = {page.sources[0][0]: page.slug for page in PAGES}


class SectionIntrouvable(Exception):
    pass


def _lire(fichier):
    return (DOSSIER / fichier).read_text(encoding="utf-8")


def _sections(texte):
    """Découpe un guide en (titre de niveau 2 ou None pour l'introduction, lignes)."""
    blocs, titre, lignes = [], None, []
    for ligne in texte.splitlines():
        if ligne.startswith("# "):
            continue
        if ligne.startswith("## "):
            blocs.append((titre, lignes))
            titre, lignes = ligne[3:].strip(), [ligne]
        else:
            lignes.append(ligne)
    blocs.append((titre, lignes))
    return blocs


def markdown_de_la_page(page):
    """Texte Markdown assemblé d'une page ; SectionIntrouvable si un titre repris a disparu du guide."""
    morceaux = []
    for fichier, titres in page.sources:
        texte = _lire(fichier)
        if titres is None:
            morceaux.append("\n".join(ligne for ligne in texte.splitlines() if not ligne.startswith("# ")))
            continue
        blocs = _sections(texte)
        for titre in titres:
            trouve = [lignes for t, lignes in blocs if t and t.startswith(titre)]
            if not trouve:
                raise SectionIntrouvable(f"« {titre} » n'est plus dans {fichier}")
            morceaux.append("\n".join(trouve[0]))
    return "\n\n".join(morceaux)


# --- Rendu -------------------------------------------------------------------------------------------------------

_LIEN = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_GRAS = re.compile(r"\*\*(.+?)\*\*")
_CODE = re.compile(r"`([^`]+)`")
_PUCE = re.compile(r"^(\s*)([-*]|\d+\.)\s+(.*)$")


def _slug(texte):
    texte = re.sub(r"[^a-z0-9]+", "-", texte.lower().translate(str.maketrans("àâäçéèêëîïôöùûüœ", "aaaceeeeiioouuuo")))
    return texte.strip("-") or "section"


def _en_ligne(texte):
    """Gras, code et liens vers un autre guide, sur un texte échappé."""
    codes = []

    def garder_code(m):
        codes.append(f"<code>{html.escape(m.group(1), quote=False)}</code>")
        return f"\x00{len(codes) - 1}\x00"

    texte = _CODE.sub(garder_code, texte)
    texte = html.escape(texte, quote=False)

    def lien(m):
        slug = _FICHIER_VERS_SLUG.get(m.group(2))
        if slug is None:
            return m.group(1)  # seul un lien vers un autre guide est gardé
        return f'<a href="{reverse("core:aide_page", args=[slug])}">{m.group(1)}</a>'

    texte = _LIEN.sub(lien, texte)
    texte = _GRAS.sub(r"<strong>\1</strong>", texte)
    return re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], texte)


def _cellules(ligne):
    return [c.strip() for c in ligne.strip().strip("|").split("|")]


def rendre(markdown):
    """Renvoie (html sûr, sommaire) ; le sommaire est la liste des (ancre, titre) des titres de niveau 2."""
    sortie, sommaire = [], []
    lignes = markdown.splitlines()
    i = 0
    paragraphe = []

    def fermer_paragraphe():
        if paragraphe:
            sortie.append("<p>" + _en_ligne(" ".join(paragraphe)) + "</p>")
            paragraphe.clear()

    while i < len(lignes):
        ligne = lignes[i]
        if not ligne.strip():
            fermer_paragraphe()
            i += 1
        elif ligne.startswith(("## ", "### ")):
            fermer_paragraphe()
            niveau = 2 if ligne.startswith("## ") else 3
            titre = ligne[niveau + 1:].strip()
            ancre = _slug(titre)
            if niveau == 2:
                sommaire.append((ancre, titre))
            sortie.append(f'<h{niveau} id="{ancre}">{_en_ligne(titre)}</h{niveau}>')
            i += 1
        elif ligne.lstrip().startswith("|"):
            fermer_paragraphe()
            tableau = []
            while i < len(lignes) and lignes[i].lstrip().startswith("|"):
                tableau.append(lignes[i])
                i += 1
            entete = _cellules(tableau[0])
            corps = [_cellules(t) for t in tableau[2:]]
            sortie.append('<div class="aide-tableau"><table><thead><tr>'
                          + "".join(f'<th scope="col">{_en_ligne(c)}</th>' for c in entete)
                          + "</tr></thead><tbody>"
                          + "".join("<tr>" + "".join(f"<td>{_en_ligne(c)}</td>" for c in rang) + "</tr>"
                                    for rang in corps)
                          + "</tbody></table></div>")
        elif _PUCE.match(ligne):
            fermer_paragraphe()
            bloc = []
            while i < len(lignes) and lignes[i].strip() and (_PUCE.match(lignes[i]) or lignes[i].startswith(" ")):
                bloc.append(lignes[i])
                i += 1
            sortie.append(_liste(bloc))
        else:
            paragraphe.append(ligne.strip())
            i += 1
    fermer_paragraphe()
    return mark_safe("\n".join(sortie)), sommaire  # noqa: S308 — tout le texte est échappé par _en_ligne


def _liste(lignes):
    """Liste à puces ou numérotée, avec sous-listes (retrait de 2 espaces ou plus) et lignes de suite."""
    elements = []  # (retrait, ordonnee, [lignes de texte])
    for ligne in lignes:
        m = _PUCE.match(ligne)
        if m:
            elements.append((len(m.group(1)), m.group(2)[0].isdigit(), [m.group(3).strip()]))
        elif elements:
            elements[-1][2].append(ligne.strip())

    def construire(debut, retrait):
        """Rend les éléments à partir de `debut` ayant ce retrait ; renvoie (html, indice suivant)."""
        ordonnee = elements[debut][1]
        balise = "ol" if ordonnee else "ul"
        morceaux, j = [f"<{balise}>"], debut
        while j < len(elements) and elements[j][0] >= retrait:
            if elements[j][0] > retrait:  # ne devrait pas arriver sans parent : traité comme sous-liste
                interne, j = construire(j, elements[j][0])
                morceaux.append(interne)
                continue
            texte = _en_ligne(" ".join(elements[j][2]))
            j += 1
            sous = ""
            if j < len(elements) and elements[j][0] > retrait:
                sous, j = construire(j, elements[j][0])
            morceaux.append(f"<li>{texte}{sous}</li>")
        morceaux.append(f"</{balise}>")
        return "".join(morceaux), j

    html_liste, _ = construire(0, elements[0][0])
    return html_liste
