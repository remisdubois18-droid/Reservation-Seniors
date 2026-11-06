"""Assemble les écrans capturés (pages.json) en un seul fichier HTML navigable, sans serveur.

    python3 construire.py pages.json DEPOT SORTIE.html
"""

import base64
import gzip
import json
import re
import sys
from pathlib import Path

source, depot, sortie = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
donnees = json.loads(Path(source).read_text(encoding="utf-8"))
gabarit = (Path(__file__).parent / "gabarit.html").read_text(encoding="utf-8")


def lire(chemin):
    return (depot / chemin).read_text(encoding="utf-8")


icone = "data:image/svg+xml;base64," + base64.b64encode((depot / "core/static/core/icone.svg").read_bytes()).decode()
actifs = {
    "css": lire("core/static/core/seniors.css"),
    "seniors": lire("core/static/core/seniors.js"),
    "pointage": lire("accueil/static/accueil/pointage.js"),
    "icone": icone,
}

RETIRER = [
    r'<link rel="manifest"[^>]*>\s*',
    r'<link rel="icon"[^>]*>\s*',
    r'<link rel="apple-touch-icon"[^>]*>\s*',
    r'<script src="/static/accueil/hors-connexion\.js"[^>]*></script>\s*',
]


def transformer(html):
    for motif in RETIRER:
        html = re.sub(motif, "", html)
    html, n = re.subn(r'<link rel="stylesheet" href="/static/core/seniors\.css">', "<!--APERCU:CSS-->", html)
    assert n == 1, f"feuille de style introuvable : {html[:300]}"
    scripts = []
    for nom, motif in (("seniors", r'<script src="/static/core/seniors\.js"[^>]*></script>\s*'),
                       ("pointage", r'<script src="/static/accueil/pointage\.js"[^>]*></script>\s*')):
        html, n = re.subn(motif, "", html)
        if n:
            scripts.append(nom)
    html = re.sub(r' data-agent="[^"]*"', "", html)
    html = re.sub(r' data-sw="[^"]*"', "", html)
    html = html.replace("/static/core/icone.svg", "__APERCU_ICONE__")
    # Le mode hors connexion a besoin du serveur et de la tablette : il n'est pas simulé.
    html = html.replace('<p class="lead">Chargement des séances gardées sur la tablette…</p>',
                        '<p class="lead">Aperçu : sur la tablette, cet écran liste les séances du jour gardées pour '
                        'pointer sans réseau (ou indique qu’aucune n’est gardée). Ce mode n’est pas simulé ici.</p>')
    marques = "".join(f"<!--APERCU:JS:{nom}-->" for nom in scripts)
    html = html.replace("</body>", marques + "</body>", 1)
    reste = re.findall(r'(?:src|href)="(/static/[^"]+)"', html)
    assert not reste, reste
    return html


paquet = {"capture_le": donnees["capture_le"], "actifs": actifs, "profils": []}
for profil in donnees["profils"]:
    pages = {}
    for chemin, page in profil["pages"].items():
        entree = {"s": page["statut"]}
        if "html" in page:
            entree["h"] = transformer(page["html"])
            entree["t"] = page.get("titre", "")
        if page.get("redirection"):
            entree["r"] = page["redirection"]
        if "fichier" in page:
            entree["f"] = page["fichier"]
        for cle, court in (("etat", "e"), ("post", "p"), ("confirme", "c"), ("champs", "k")):
            if page.get(cle) not in (None, "", []):
                entree[court] = page[cle]
        if "html" in page and chemin.startswith("/accueil/pointage/"):
            # Précision pour la liste des écrans : date, heure et lieu de la séance pointée.
            m = re.search(r'<div class="sub">(.*?)</div>', page["html"], re.S)
            if m:
                entree["d"] = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", m.group(1))).strip()
        pages[chemin] = entree
    paquet["profils"].append({"code": profil["code"], "libelle": profil["libelle"], "pages": pages})

brut = json.dumps(paquet, ensure_ascii=False, separators=(",", ":")).encode()
compresse = base64.b64encode(gzip.compress(brut, 9)).decode()
html = gabarit.replace("__APERCU_DONNEES__", compresse)
sortie.write_text(html, encoding="utf-8")
print(f"{len(brut) / 1e6:.1f} Mo de pages, fichier de {len(html) / 1e6:.2f} Mo : {sortie}")
