"""Salvataggio del verbale (scritto in Markdown) in Word (.docx), LibreOffice (.odt) e PDF.

Il Markdown viene prima diviso in blocchi semplici (titoli, paragrafi, elenchi,
tabelle, citazioni); poi ogni formato li scrive a modo suo. Word e LibreOffice
sono archivi zip con dentro XML: si scrivono direttamente, senza librerie.
Per il PDF si usa fpdf2.
"""
from __future__ import annotations

import html
import re
import zipfile
from pathlib import Path
from typing import NamedTuple

FORMATI = {"docx": "Word (.docx)", "odt": "LibreOffice (.odt)", "pdf": "PDF (.pdf)"}


class Blocco(NamedTuple):
    tipo: str            # titolo | paragrafo | punto | numero | tabella | citazione | riga
    testo: str = ""
    livello: int = 0     # per i titoli: 1-4
    righe: tuple = ()    # per le tabelle: tuple di tuple di celle


def blocchi(md: str) -> list[Blocco]:
    out: list[Blocco] = []
    tabella: list[tuple[str, ...]] = []
    paragrafo: list[str] = []

    def chiudi() -> None:
        if tabella:
            out.append(Blocco("tabella", righe=tuple(tabella)))
            tabella.clear()
        if paragrafo:
            out.append(Blocco("paragrafo", " ".join(paragrafo)))
            paragrafo.clear()

    for riga in md.splitlines():
        r = riga.rstrip()
        if r.startswith("|"):
            if paragrafo:
                chiudi()
            if not re.fullmatch(r"\|?[\s:|-]+\|?", r):  # salta la riga |---|---|
                tabella.append(tuple(c.strip() for c in r.strip().strip("|").split("|")))
            continue
        if tabella:
            chiudi()
        if m := re.match(r"^(#{1,4})\s+(.*)", r):
            chiudi()
            out.append(Blocco("titolo", m.group(2), len(m.group(1))))
        elif m := re.match(r"^\s*[-*•]\s+(.*)", r):
            chiudi()
            out.append(Blocco("punto", m.group(1)))
        elif m := re.match(r"^\s*(\d+[.)])\s+(.*)", r):
            chiudi()
            out.append(Blocco("numero", f"{m.group(1)} {m.group(2)}"))
        elif r.startswith(">"):
            chiudi()
            out.append(Blocco("citazione", r.lstrip("> ")))
        elif r.strip() in ("---", "***"):
            chiudi()
            out.append(Blocco("riga"))
        elif r.strip():
            if riga.endswith("  ") or r.endswith("\\"):  # a capo forzato: righe separate
                paragrafo.append(r.rstrip(" \\"))
                chiudi()
            else:
                paragrafo.append(r.strip())
        else:
            chiudi()
    chiudi()
    return out


def pezzi(testo: str) -> list[tuple[str, bool, bool]]:
    """Testo con **grassetto** e *corsivo* → [(pezzo, grassetto, corsivo), …]."""
    out = []
    for parte in re.split(r"(\*\*.+?\*\*|(?<![\w*])\*(?!\s).+?(?<!\s)\*(?!\w))", testo):
        if not parte:
            continue
        if parte.startswith("**") and parte.endswith("**") and len(parte) > 4:
            out.append((parte[2:-2], True, False))
        elif parte.startswith("*") and parte.endswith("*") and len(parte) > 2:
            out.append((parte[1:-1], False, True))
        else:
            out.append((parte, False, False))
    return out


def salva(md_testo: str, base: Path, formati: list[str]) -> list[Path]:
    """Salva il verbale nei formati richiesti accanto a `base` (senza estensione)."""
    bl = blocchi(md_testo)
    fatti = []
    for f in formati:
        p = base.with_name(base.name + "." + f)
        {"docx": _docx, "odt": _odt, "pdf": _pdf}[f](bl, p)
        fatti.append(p)
    return fatti


# ---------------------------------------------------------------------------
# Word (.docx)
# ---------------------------------------------------------------------------
def _x(t: str) -> str:
    return html.escape(t, quote=False)


def _docx_run(testo: str, grassetto=False, corsivo=False, evidenzia=False) -> str:
    pr = ("<w:b/>" if grassetto else "") + ("<w:i/>" if corsivo else "") + \
         ('<w:highlight w:val="yellow"/>' if evidenzia else "")
    return f'<w:r>{"<w:rPr>" + pr + "</w:rPr>" if pr else ""}<w:t xml:space="preserve">{_x(testo)}</w:t></w:r>'


def _docx_testo(testo: str, tutto_grassetto=False) -> str:
    out = []
    for p, g, c in pezzi(testo):
        for i, sotto in enumerate(re.split(r"(\[da completare\])", p)):
            if sotto:
                out.append(_docx_run(sotto, g or tutto_grassetto, c, evidenzia=i % 2 == 1))
    return "".join(out)


def _docx(bl: list[Blocco], dest: Path) -> None:
    corpo = []
    for b in bl:
        if b.tipo == "titolo":
            corpo.append(f'<w:p><w:pPr><w:pStyle w:val="Heading{b.livello}"/></w:pPr>{_docx_testo(b.testo)}</w:p>')
        elif b.tipo in ("punto", "numero"):
            testo = ("• " if b.tipo == "punto" else "") + b.testo
            corpo.append(f'<w:p><w:pPr><w:ind w:left="567" w:hanging="283"/></w:pPr>{_docx_testo(testo)}</w:p>')
        elif b.tipo == "citazione":
            corpo.append(f'<w:p><w:pPr><w:pStyle w:val="Quote"/></w:pPr>{_docx_testo(b.testo)}</w:p>')
        elif b.tipo == "riga":
            corpo.append('<w:p><w:pPr><w:pBdr><w:bottom w:val="single" w:sz="4" w:space="1" w:color="999999"/>'
                         '</w:pBdr></w:pPr></w:p>')
        elif b.tipo == "tabella":
            n = max(len(r) for r in b.righe)
            righe = "".join(
                "<w:tr>" + "".join(f"<w:tc><w:p>{_docx_testo(c, tutto_grassetto=i == 0)}</w:p></w:tc>"
                                   for c in r + ("",) * (n - len(r))) + "</w:tr>"
                for i, r in enumerate(b.righe))
            corpo.append('<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/><w:tblW w:w="5000" w:type="pct"/>'
                         '</w:tblPr>' + righe + "</w:tbl><w:p/>")
        else:
            corpo.append(f"<w:p>{_docx_testo(b.testo)}</w:p>")
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    documento = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {W}><w:body>'
                 + "".join(corpo) +
                 '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1418" w:right="1418" '
                 'w:bottom="1418" w:left="1418" w:header="709" w:footer="709" w:gutter="0"/></w:sectPr>'
                 "</w:body></w:document>")

    def titolo(n: int, pt: int) -> str:
        return (f'<w:style w:type="paragraph" w:styleId="Heading{n}"><w:name w:val="heading {n}"/>'
                f'<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:pPr><w:keepNext/>'
                f'<w:spacing w:before="240" w:after="120"/><w:jc w:val="left"/><w:outlineLvl w:val="{n - 1}"/></w:pPr>'
                f'<w:rPr><w:b/><w:sz w:val="{pt * 2}"/></w:rPr></w:style>')

    stili = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles {W}>'
             '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" '
             'w:cs="Calibri"/><w:sz w:val="22"/><w:lang w:val="it-IT"/></w:rPr></w:rPrDefault>'
             '<w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="276" w:lineRule="auto"/><w:jc w:val="both"/>'
             '</w:pPr></w:pPrDefault></w:docDefaults>'
             '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
             + titolo(1, 15) + titolo(2, 13) + titolo(3, 12) + titolo(4, 11) +
             '<w:style w:type="paragraph" w:styleId="Quote"><w:name w:val="Quote"/><w:basedOn w:val="Normal"/>'
             '<w:pPr><w:ind w:left="567"/></w:pPr><w:rPr><w:i/><w:color w:val="555555"/><w:sz w:val="19"/></w:rPr>'
             '</w:style><w:style w:type="table" w:styleId="TableGrid"><w:name w:val="Table Grid"/><w:tblPr>'
             '<w:tblBorders><w:top w:val="single" w:sz="4" w:color="999999"/><w:left w:val="single" w:sz="4" '
             'w:color="999999"/><w:bottom w:val="single" w:sz="4" w:color="999999"/><w:right w:val="single" '
             'w:sz="4" w:color="999999"/><w:insideH w:val="single" w:sz="4" w:color="999999"/><w:insideV '
             'w:val="single" w:sz="4" w:color="999999"/></w:tblBorders><w:tblCellMar><w:left w:w="80" '
             'w:type="dxa"/><w:right w:w="80" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style></w:styles>')
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.'
                   'openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="'
                   'application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" '
                   'ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="'
                   'application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                   '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-'
                   'officedocument.wordprocessingml.styles+xml"/></Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://'
                   'schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="'
                   'http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
                   'Target="word/document.xml"/></Relationships>')
        z.writestr("word/_rels/document.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://'
                   'schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="'
                   'http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
                   'Target="styles.xml"/></Relationships>')
        z.writestr("word/document.xml", documento)
        z.writestr("word/styles.xml", stili)


# ---------------------------------------------------------------------------
# LibreOffice (.odt)
# ---------------------------------------------------------------------------
def _odt_testo(testo: str, tutto_grassetto=False) -> str:
    out = []
    for p, g, c in pezzi(testo):
        for i, sotto in enumerate(re.split(r"(\[da completare\])", p)):
            if not sotto:
                continue
            stile = "Evidenziato" if i % 2 else ("G" if g or tutto_grassetto else ("C" if c else ""))
            out.append(f'<text:span text:style-name="{stile}">{_x(sotto)}</text:span>' if stile else _x(sotto))
    return "".join(out)


def _odt(bl: list[Blocco], dest: Path) -> None:
    corpo = []
    for b in bl:
        if b.tipo == "titolo":
            corpo.append(f'<text:h text:style-name="Heading_20_{b.livello}" text:outline-level="{b.livello}">'
                         f"{_odt_testo(b.testo)}</text:h>")
        elif b.tipo in ("punto", "numero"):
            testo = ("• " if b.tipo == "punto" else "") + b.testo
            corpo.append(f'<text:p text:style-name="Elenco">{_odt_testo(testo)}</text:p>')
        elif b.tipo == "citazione":
            corpo.append(f'<text:p text:style-name="Citazione">{_odt_testo(b.testo)}</text:p>')
        elif b.tipo == "riga":
            corpo.append('<text:p text:style-name="Riga"/>')
        elif b.tipo == "tabella":
            n = max(len(r) for r in b.righe)
            righe = "".join(
                "<table:table-row>" + "".join(
                    f'<table:table-cell table:style-name="Cella" office:value-type="string"><text:p>'
                    f"{_odt_testo(c, tutto_grassetto=i == 0)}</text:p></table:table-cell>"
                    for c in r + ("",) * (n - len(r))) + "</table:table-row>"
                for i, r in enumerate(b.righe))
            corpo.append(f'<table:table table:style-name="Tabella"><table:table-column '
                         f'table:number-columns-repeated="{n}"/>{righe}</table:table>')
        else:
            corpo.append(f'<text:p text:style-name="Testo">{_odt_testo(b.testo)}</text:p>')
    NS = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
          'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
          'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
          'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
          'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" office:version="1.3"')
    titoli = "".join(
        f'<style:style style:name="Heading_20_{n}" style:display-name="Heading {n}" style:family="paragraph" '
        f'style:default-outline-level="{n}"><style:paragraph-properties fo:margin-top="0.4cm" '
        f'fo:margin-bottom="0.2cm" fo:keep-with-next="always"/><style:text-properties fo:font-size="{pt}pt" '
        f'fo:font-weight="bold"/></style:style>' for n, pt in ((1, 15), (2, 13), (3, 12), (4, 11)))
    stili = (f'<?xml version="1.0" encoding="UTF-8"?><office:document-styles {NS}><office:styles>'
             '<style:default-style style:family="paragraph"><style:text-properties style:font-name="Calibri" '
             'fo:font-family="Calibri, Carlito, sans-serif" fo:font-size="11pt" fo:language="it" fo:country="IT"/>'
             '</style:default-style>' + titoli + '</office:styles><office:automatic-styles>'
             '<style:page-layout style:name="Pagina"><style:page-layout-properties fo:page-width="21cm" '
             'fo:page-height="29.7cm" fo:margin-top="2.5cm" fo:margin-bottom="2.5cm" fo:margin-left="2.5cm" '
             'fo:margin-right="2.5cm"/></style:page-layout></office:automatic-styles><office:master-styles>'
             '<style:master-page style:name="Standard" style:page-layout-name="Pagina"/></office:master-styles>'
             '</office:document-styles>')
    automatici = (
        '<style:style style:name="Testo" style:family="paragraph"><style:paragraph-properties '
        'fo:margin-bottom="0.2cm" fo:text-align="justify" fo:line-height="115%"/></style:style>'
        '<style:style style:name="Elenco" style:family="paragraph"><style:paragraph-properties '
        'fo:margin-left="1cm" fo:text-indent="-0.5cm" fo:margin-bottom="0.1cm"/></style:style>'
        '<style:style style:name="Citazione" style:family="paragraph"><style:paragraph-properties '
        'fo:margin-left="1cm" fo:margin-bottom="0.3cm"/><style:text-properties fo:font-style="italic" '
        'fo:font-size="9.5pt" fo:color="#555555"/></style:style>'
        '<style:style style:name="Riga" style:family="paragraph"><style:paragraph-properties '
        'fo:border-bottom="0.5pt solid #999999" fo:margin-bottom="0.3cm"/></style:style>'
        '<style:style style:name="G" style:family="text"><style:text-properties fo:font-weight="bold"/></style:style>'
        '<style:style style:name="C" style:family="text"><style:text-properties fo:font-style="italic"/></style:style>'
        '<style:style style:name="Evidenziato" style:family="text"><style:text-properties '
        'fo:background-color="#ffe58a"/></style:style>'
        '<style:style style:name="Tabella" style:family="table"><style:table-properties style:width="16cm" '
        'table:align="left" fo:margin-bottom="0.3cm"/></style:style>'
        '<style:style style:name="Cella" style:family="table-cell"><style:table-cell-properties '
        'fo:border="0.5pt solid #999999" fo:padding="0.08cm"/></style:style>')
    contenuto = (f'<?xml version="1.0" encoding="UTF-8"?><office:document-content {NS}>'
                 f'<office:automatic-styles>{automatici}</office:automatic-styles>'
                 f'<office:body><office:text>{"".join(corpo)}</office:text></office:body></office:document-content>')
    with zipfile.ZipFile(dest, "w") as z:
        # il «mimetype» deve essere il primo file e non compresso
        z.writestr(zipfile.ZipInfo("mimetype"), "application/vnd.oasis.opendocument.text")
        z.writestr("META-INF/manifest.xml",
                   '<?xml version="1.0" encoding="UTF-8"?><manifest:manifest xmlns:manifest="urn:oasis:names:tc:'
                   'opendocument:xmlns:manifest:1.0" manifest:version="1.3"><manifest:file-entry manifest:full-path'
                   '="/" manifest:media-type="application/vnd.oasis.opendocument.text"/><manifest:file-entry '
                   'manifest:full-path="content.xml" manifest:media-type="text/xml"/><manifest:file-entry '
                   'manifest:full-path="styles.xml" manifest:media-type="text/xml"/></manifest:manifest>',
                   compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("content.xml", contenuto, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("styles.xml", stili, compress_type=zipfile.ZIP_DEFLATED)


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
# I caratteri standard del PDF (Helvetica) conoscono solo l'alfabeto latino di base:
# le virgolette tipografiche e pochi altri simboli si sostituiscono con equivalenti.
_SOSTITUZIONI = {"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "…": "...", "⏱": "min.",
                 "€": "EUR", "•": "-", " ": " "}


def _latino(t: str) -> str:
    for a, b in _SOSTITUZIONI.items():
        t = t.replace(a, b)
    return t.encode("latin-1", "replace").decode("latin-1")


def _pdf(bl: list[Blocco], dest: Path) -> None:
    from fpdf import FPDF
    from fpdf.fonts import FontFace

    pdf = FPDF(format="A4")
    pdf.set_margins(22, 22, 22)
    pdf.set_auto_page_break(True, 20)
    pdf.add_page()
    larghezza = pdf.w - pdf.l_margin - pdf.r_margin

    def scrivi(testo: str, dim: float = 11, stile: str = "", rientro: float = 0, colore=(0, 0, 0),
               allinea: str = "J") -> None:
        pdf.set_x(pdf.l_margin + rientro)
        pdf.set_text_color(*colore)
        pdf.set_font("Helvetica", stile, dim)
        md = _latino(testo).replace("[da completare]", "**[da completare]**")
        pdf.multi_cell(larghezza - rientro, dim * 0.5, md, markdown=True, align=allinea,
                       new_x="LMARGIN", new_y="NEXT")

    for b in bl:
        if b.tipo == "titolo":
            pdf.ln(3)
            scrivi(b.testo, {1: 15, 2: 13, 3: 12}.get(b.livello, 11), "B", allinea="L")
            pdf.ln(1)
        elif b.tipo in ("punto", "numero"):
            scrivi(("- " if b.tipo == "punto" else "") + b.testo, rientro=6, allinea="L")
            pdf.ln(0.5)
        elif b.tipo == "citazione":
            scrivi(b.testo, 9, "I", rientro=6, colore=(90, 90, 90))
            pdf.ln(2)
        elif b.tipo == "riga":
            pdf.set_draw_color(160, 160, 160)
            pdf.line(pdf.l_margin, pdf.get_y() + 1, pdf.w - pdf.r_margin, pdf.get_y() + 1)
            pdf.ln(4)
        elif b.tipo == "tabella":
            pdf.set_font("Helvetica", "", 9.5)
            pdf.set_text_color(0, 0, 0)
            n = max(len(r) for r in b.righe)
            with pdf.table(width=larghezza, line_height=5, markdown=True,
                           headings_style=FontFace(emphasis="BOLD")) as t:
                for r in b.righe:
                    riga = t.row()
                    for c in r + ("",) * (n - len(r)):
                        riga.cell(_latino(c))
            pdf.ln(3)
        else:
            scrivi(b.testo)
            pdf.ln(2)
    pdf.output(str(dest))
