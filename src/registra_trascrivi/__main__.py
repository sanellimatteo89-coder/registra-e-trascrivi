"""Riga di comando.

    registra-trascrivi                       apre la finestra
    registra-trascrivi trascrivi FILE [--voci N] [--lingua it|en|…|auto]
    registra-trascrivi verbale TRASCRIZIONE [--esempio VERBALE] [--info "…"] [--formati docx,odt,pdf]
    registra-trascrivi risorse               mostra il computer e il modello consigliato per i verbali
    registra-trascrivi prepara               scarica subito i modelli (circa 1,7 GB)
    registra-trascrivi collegamenti          crea le icone nel menu e sul desktop
    registra-trascrivi collegamenti --rimuovi
    registra-trascrivi cartelle              mostra dove sono impostazioni, modelli e registrazioni
"""
from __future__ import annotations

import argparse
import signal
import sys

from . import NOME, __version__


def _avanza_macchina(fase: str, pct: float, msg: str) -> None:
    """Formato letto dalla finestra: @@fase<TAB>percentuale<TAB>messaggio."""
    print(f"@@{fase}\t{pct:.1f}\t{msg.replace(chr(10), ' ')}", flush=True)


def main(argv: list[str] | None = None) -> int:
    # Su Windows, con l'uscita rediretta (file, installatore) la codifica è cp1252:
    # caratteri come «→» o «…» non devono far fermare il programma.
    for flusso in (sys.stdout, sys.stderr):
        try:
            flusso.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    # La finestra annulla un lavoro con SIGTERM (Linux e macOS): si esce in modo ordinato,
    # così il codice di chiusura (per esempio quello che spegne llama-server) fa in tempo a girare.
    if hasattr(signal, "SIGTERM") and sys.platform != "win32":
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    p = argparse.ArgumentParser(prog="registra-trascrivi", description=f"{NOME} {__version__}")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="comando")
    t = sub.add_parser("trascrivi", help="trascrive un file audio o video")
    t.add_argument("file")
    t.add_argument("--voci", type=int, default=0, help="quante persone parlano (0 = automatico)")
    t.add_argument("--lingua", default=None, help="it, en, es, fr, de… oppure auto")
    t.add_argument("--macchina", action="store_true", help=argparse.SUPPRESS)  # usato dalla finestra
    v = sub.add_parser("verbale", help="scrive la bozza di verbale da una trascrizione")
    v.add_argument("trascrizione", help="il file «… - trascrizione.md» (o .html, .json)")
    v.add_argument("--esempio", default=None, help="un verbale d'esempio (.docx, .pdf, .md, .txt)")
    v.add_argument("--info", default="", help="informazioni da aggiungere (data, presenti, ordine del giorno…)")
    v.add_argument("--formati", default=None, help="docx, odt, pdf separati da virgole (oltre al .md)")
    v.add_argument("--macchina", action="store_true", help=argparse.SUPPRESS)
    sub.add_parser("risorse", help="mostra il computer e il modello consigliato per i verbali")
    sub.add_parser("prepara", help="scarica subito i modelli")
    c = sub.add_parser("collegamenti", help="crea (o toglie) le icone del programma")
    c.add_argument("--rimuovi", action="store_true")
    sub.add_parser("cartelle", help="mostra le cartelle usate dal programma")
    a = p.parse_args(argv)

    if a.comando is None:
        from .app import avvia
        avvia()
        return 0

    if a.comando == "trascrivi":
        from .trascrittore import _avanza_stampa, trascrivi
        lingua = None if a.lingua is None else ("" if a.lingua == "auto" else a.lingua)
        md, html = trascrivi(a.file, a.voci, lingua,
                             avanza=_avanza_macchina if a.macchina else _avanza_stampa)
        if a.macchina:
            print(f"@@file\t{md}\t{html}", flush=True)
        else:
            print(f"\nTrascrizione salvata:\n  {html}\n  {md}")
    elif a.comando == "verbale":
        from .verbale import crea_verbale
        formati = None if a.formati is None else [x.strip() for x in a.formati.split(",") if x.strip()]
        md, html = crea_verbale(a.trascrizione, a.esempio, a.info,
                                avanza=_avanza_macchina if a.macchina else None, formati=formati)
        if a.macchina:
            print(f"@@file\t{md}\t{html}", flush=True)
        else:
            print(f"\nVerbale salvato:\n  {html}\n  {md}")
    elif a.comando == "risorse":
        from .computer import CATALOGO, consiglia, rileva
        r = rileva()
        m, perche = consiglia(r)
        print(f"Computer: {r.descrizione()}\n{perche}")
        for x in CATALOGO:
            segno = "→" if m and x.id == m.id else " "
            print(f" {segno} {x.nome}: {x.descrizione} ({x.dimensione / 1e9:.1f} GB, "
                  f"consigliati {x.ram_minima} GB di memoria)")
    elif a.comando == "prepara":
        from .trascrittore import prepara
        prepara()
    elif a.comando == "collegamenti":
        from . import collegamenti
        for x in (collegamenti.rimuovi() if a.rimuovi else collegamenti.crea()):
            print(("Tolto: " if a.rimuovi else "Creato: ") + str(x))
    elif a.comando == "cartelle":
        from .percorsi import cartella_config, cartella_dati, cartella_registrazioni
        print(f"Impostazioni e glossario: {cartella_config()}")
        print(f"Modelli e registro:       {cartella_dati()}")
        print(f"Registrazioni:            {cartella_registrazioni()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
