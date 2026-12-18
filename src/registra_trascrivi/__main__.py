"""Riga di comando.

    registra-trascrivi                       apre la finestra
    registra-trascrivi trascrivi FILE [--voci N] [--lingua it|en|…|auto]
    registra-trascrivi prepara               scarica subito i modelli (circa 1,7 GB)
    registra-trascrivi collegamenti          crea le icone nel menu e sul desktop
    registra-trascrivi collegamenti --rimuovi
    registra-trascrivi cartelle              mostra dove sono impostazioni, modelli e registrazioni
"""
from __future__ import annotations

import argparse
import sys

from . import NOME, __version__


def _avanza_macchina(fase: str, pct: float, msg: str) -> None:
    """Formato letto dalla finestra: @@fase<TAB>percentuale<TAB>messaggio."""
    print(f"@@{fase}\t{pct:.1f}\t{msg.replace(chr(10), ' ')}", flush=True)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="registra-trascrivi", description=f"{NOME} {__version__}")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="comando")
    t = sub.add_parser("trascrivi", help="trascrive un file audio o video")
    t.add_argument("file")
    t.add_argument("--voci", type=int, default=0, help="quante persone parlano (0 = automatico)")
    t.add_argument("--lingua", default=None, help="it, en, es, fr, de… oppure auto")
    t.add_argument("--macchina", action="store_true", help=argparse.SUPPRESS)  # usato dalla finestra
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
