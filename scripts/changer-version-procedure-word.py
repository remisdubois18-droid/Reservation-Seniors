#!/usr/bin/env python3
"""Activités Seniors — met la procédure d'exploitation en Word au numéro d'une nouvelle version.

    python3 scripts/changer-version-procedure-word.py 1.5.0 1.5.1

Remplace l'ancien numéro par le nouveau dans le texte du document Word (docs/exploitation/PRJ-RESSE-Procedure-
Exploitation-v1.0.docx) sans toucher à sa mise en forme (charte de la DSI). scripts/build_release.sh refuse de
construire un kit dont la procédure ne cite pas le numéro de VERSION. Aucun accès réseau, aucun autre fichier modifié.
"""

import os
import re
import sys
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DOCUMENT = RACINE / "docs" / "exploitation" / "PRJ-RESSE-Procedure-Exploitation-v1.0.docx"
NUMERO = re.compile(r"^\d+(\.\d+){1,2}$")


def numero_entier(numero):
    """Motif du numéro de version seul : ni précédé ni suivi d'un chiffre ou d'un point suivi d'un chiffre."""
    return re.compile(r"(?<![\d.])" + re.escape(numero) + r"(?!\d|\.\d)")


def main(argv):
    if len(argv) != 3 or not all(NUMERO.match(a) for a in argv[1:]):
        sys.stderr.write("Usage : python3 scripts/changer-version-procedure-word.py <ancien numéro> <nouveau numéro>\n")
        return 1
    ancien, nouveau = argv[1], argv[2]
    remplacements = 0
    temporaire = DOCUMENT.with_suffix(".docx.tmp")
    with zipfile.ZipFile(DOCUMENT) as source, zipfile.ZipFile(temporaire, "w") as cible:
        for entree in source.infolist():
            contenu = source.read(entree.filename)
            if entree.filename.endswith(".xml"):
                # Numéro entier seulement : jamais un morceau d'une adresse IP (« 10.1.10.154 » contient « 1.10.1 »).
                texte, nombre = numero_entier(ancien).subn(nouveau, contenu.decode("utf-8"))
                remplacements += nombre
                contenu = texte.encode("utf-8")
            cible.writestr(entree, contenu, compress_type=entree.compress_type)
    if not remplacements:
        temporaire.unlink()
        sys.stderr.write(f"Le numéro {ancien} n'apparaît pas dans {DOCUMENT.name} : rien n'a été changé.\n")
        return 1
    os.replace(temporaire, DOCUMENT)
    sys.stdout.write(f"{remplacements} remplacements ({ancien} -> {nouveau}) dans {DOCUMENT.name}.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
