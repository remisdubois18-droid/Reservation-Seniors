"""Écriture d'un classeur .xlsx (Office Open XML) avec la seule bibliothèque standard.

Pourquoi pas une bibliothèque : le besoin est petit (quelques feuilles de textes, nombres, dates et pourcentages) et
la politique du projet limite les dépendances d'exécution. Le fichier produit n'utilise que le cœur du format
(SpreadsheetML de 2007) : lisible par Excel 2019, ONLYOFFICE et LibreOffice. Aucune formule, aucune macro, aucune
fonction récente. Les tests relisent le fichier avec openpyxl (outil de développement seulement).
"""

import datetime as dt
import io
import re
import zipfile
from xml.sax.saxutils import escape

EPOQUE_EXCEL = dt.date(1899, 12, 30)
# Styles : 0 normal, 1 gras (en-têtes), 2 date jj/mm/aaaa, 3 pourcentage, 4 titre
GRAS, DATE, POURCENT, TITRE = 1, 2, 3, 4
_CARACTERES_INTERDITS = re.compile(r"[\[\]:*?/\\]")
_CONTROLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


class Cellule:
    def __init__(self, valeur, style=0):
        self.valeur = valeur
        self.style = style


def _nettoyer_nom(nom):
    # Excel refuse une apostrophe au début ou à la fin du nom d'un onglet.
    return nom.strip().strip("'").strip()


def nom_de_feuille(nom, deja):
    propre = _nettoyer_nom(_CARACTERES_INTERDITS.sub(" ", nom)[:31]) or "Feuille"
    if propre.lower() == "history":  # nom réservé par Excel
        deja.add("history")
    candidat, n = propre, 2
    while candidat.lower() in deja:
        suffixe = f" ({n})"
        candidat = _nettoyer_nom(propre[: 31 - len(suffixe)]) + suffixe
        n += 1
    deja.add(candidat.lower())
    return candidat


def _colonne(index):
    lettres = ""
    index += 1
    while index:
        index, reste = divmod(index - 1, 26)
        lettres = chr(65 + reste) + lettres
    return lettres


def _cellule_xml(ref, cellule):
    valeur, style = (cellule.valeur, cellule.style) if isinstance(cellule, Cellule) else (cellule, 0)
    attribut_style = f' s="{style}"' if style else ""
    if valeur is None or valeur == "":
        return f'<c r="{ref}"{attribut_style}/>' if style else ""
    if isinstance(valeur, bool):
        valeur = "oui" if valeur else "non"
    if isinstance(valeur, dt.datetime):
        valeur = valeur.date()
    if isinstance(valeur, dt.date):
        serie = (valeur - EPOQUE_EXCEL).days
        return f'<c r="{ref}" s="{style or DATE}"><v>{serie}</v></c>'
    if isinstance(valeur, int | float):
        return f'<c r="{ref}"{attribut_style}><v>{valeur!r}</v></c>'
    texte = escape(_CONTROLE.sub("", str(valeur)))
    # Une valeur commençant par = + - @ reste du texte (pas de formule), puisque le type est « inlineStr ».
    return f'<c r="{ref}" t="inlineStr"{attribut_style}><is><t xml:space="preserve">{texte}</t></is></c>'


def _feuille_xml(lignes, largeurs):
    cols = "".join(
        f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>' for i, w in enumerate(largeurs)
    )
    rangs = []
    for r, ligne in enumerate(lignes, start=1):
        cellules = "".join(_cellule_xml(f"{_colonne(c)}{r}", v) for c, v in enumerate(ligne))
        rangs.append(f'<row r="{r}">{cellules}</row>')
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'{"<cols>" + cols + "</cols>" if cols else ""}<sheetData>{"".join(rangs)}</sheetData></worksheet>'
    )


STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<numFmts count="1"><numFmt numFmtId="164" formatCode="dd/mm/yyyy"/></numFmts>'
    '<fonts count="3"><font><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="14"/><name val="Calibri"/></font></fonts>'
    '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
    "</fills>"
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="5">'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
    '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    '<xf numFmtId="9" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
    "</cellXfs>"
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
    "</styleSheet>"
)


def classeur(feuilles, titre="Statistiques"):
    """`feuilles` : liste de (nom, lignes, largeurs). Renvoie les octets du fichier .xlsx."""
    noms, deja = [], set()
    for nom, _lignes, _largeurs in feuilles:
        noms.append(nom_de_feuille(nom, deja))
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
        types = "".join(
            f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            for i in range(1, len(feuilles) + 1)
        )
        z.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            '<Override PartName="/docProps/core.xml" '
            'ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
            f"{types}</Types>",
        )
        z.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/>'
            '<Relationship Id="rId2" '
            'Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" '
            'Target="docProps/core.xml"/>'
            "</Relationships>",
        )
        z.writestr(
            "docProps/core.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f"<dc:title>{escape(titre)}</dc:title><dc:creator>Activités Seniors</dc:creator>"
            "</cp:coreProperties>",
        )
        z.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
            + "".join(
                f'<sheet name="{escape(nom, {chr(34): "&quot;"})}" sheetId="{i}" r:id="rId{i}"/>'
                for i, nom in enumerate(noms, start=1)
            )
            + "</sheets></workbook>",
        )
        z.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(
                f'<Relationship Id="rId{i}" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                f'Target="worksheets/sheet{i}.xml"/>'
                for i in range(1, len(feuilles) + 1)
            )
            + f'<Relationship Id="rId{len(feuilles) + 1}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
            'Target="styles.xml"/></Relationships>',
        )
        z.writestr("xl/styles.xml", STYLES)
        for i, (_nom, lignes, largeurs) in enumerate(feuilles, start=1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", _feuille_xml(lignes, largeurs))
    return tampon.getvalue()
