"""Lettura del verbale d'esempio fornito dall'utente: .txt, .md, .docx, .odt o .pdf.

.docx e .odt si leggono direttamente (è un archivio zip con XML), senza librerie in più;
per il .pdf serve pypdf.
"""
from __future__ import annotations

import re
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree

ESTENSIONI = "*.txt *.md *.docx *.odt *.pdf"
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx(p: Path) -> str:
    """Testo di un documento Word: paragrafi e tabelle (una riga per riga di tabella)."""
    with zipfile.ZipFile(p) as z:
        radice = ElementTree.fromstring(z.read("word/document.xml"))

    def testo(el) -> str:
        return "".join(t.text or "" for t in el.iter(_W + "t"))

    righe: list[str] = []

    def visita(el) -> None:
        for figlio in el:
            if figlio.tag == _W + "p":
                righe.append(testo(figlio))
            elif figlio.tag == _W + "tbl":
                for riga in figlio.iter(_W + "tr"):
                    righe.append("| " + " | ".join(testo(c) for c in riga.iter(_W + "tc")) + " |")
            else:  # contenitori (sezioni, controlli di contenuto…)
                visita(figlio)

    visita(radice.find(_W + "body"))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(righe))


_O = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
_T = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"


def _odt(p: Path) -> str:
    """Testo di un documento LibreOffice: paragrafi, titoli e tabelle."""
    with zipfile.ZipFile(p) as z:
        radice = ElementTree.fromstring(z.read("content.xml"))
    righe: list[str] = []

    def visita(el) -> None:
        for figlio in el:
            if figlio.tag in (_O + "p", _O + "h"):
                righe.append("".join(figlio.itertext()))
            elif figlio.tag == _T + "table-row":
                righe.append("| " + " | ".join("".join(c.itertext()) for c in figlio
                                               if c.tag == _T + "table-cell") + " |")
            else:
                visita(figlio)

    visita(radice)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(righe))


def _pdf(p: Path) -> str:
    from pypdf import PdfReader
    return "\n\n".join((pag.extract_text() or "") for pag in PdfReader(str(p)).pages)


def leggi(p: Path | str) -> str:
    p = Path(p)
    est = p.suffix.lower()
    if est == ".docx":
        testo = _docx(p)
    elif est == ".odt":
        testo = _odt(p)
    elif est == ".pdf":
        testo = _pdf(p)
    else:
        testo = p.read_text(encoding="utf-8", errors="replace")
    # legature dei PDF: «ﬁ», «ﬂ»… (NFKC) e quelle del carattere Calibri: «Ɵ» = ti, «Ʃ» = tt, «ƫ» = tti
    testo = unicodedata.normalize("NFKC", testo)
    for legatura, lettere in {"Ɵ": "ti", "Ʃ": "tt", "ƫ": "tti", "\ufffd": ""}.items():
        testo = testo.replace(legatura, lettere)
    if len(testo.split()) < 20:
        raise RuntimeError(f"non riesco a leggere il testo di {p.name} (è una scansione?)")
    return testo.strip()
