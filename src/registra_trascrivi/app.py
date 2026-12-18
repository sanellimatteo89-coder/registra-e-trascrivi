"""La finestra del programma: schede «Registra», «Trascrivi» e «Verbale».

Trascrizione e verbale girano in un processo separato (lo stesso programma
lanciato da riga di comando), così la finestra resta reattiva e si possono
annullare in ogni momento. Un solo lavoro pesante alla volta.
"""
from __future__ import annotations

import logging
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import traceback
from importlib import resources
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk

from . import NOME, __version__
from .percorsi import (SISTEMA, apri, cartella_dati, cartella_registrazioni, carica_impostazioni,
                       file_glossario, salva_impostazioni)

log = logging.getLogger("registra_trascrivi")

LINGUE = {"Italiano": "it", "English": "en", "Español": "es", "Français": "fr",
          "Deutsch": "de", "Português": "pt", "Automatica": ""}
VOCI = ["Non lo so"] + [str(n) for n in range(1, 16)]
MIC_PREDEFINITO = "Predefinito di sistema"

# Colori
SFONDO, CARTA, TESTO, TENUE, BORDO = "#f5f5f3", "#ffffff", "#1f2328", "#6a737d", "#dcdcd8"
ROSSO, ROSSO_SCURO, BLU, BLU_SCURO, VERDE = "#d0353b", "#a8262b", "#2b6cb0", "#225a94", "#2f9a48"


def _configura_registro() -> Path:
    file_log = cartella_dati() / "registro.log"
    logging.basicConfig(filename=file_log, level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if sys.stderr is None:  # avviato senza console (Windows): gli errori vanno nel registro
        sys.stderr = open(file_log, "a", encoding="utf-8", buffering=1)  # noqa: SIM115
    return file_log


def _python_con_console() -> str:
    """L'interprete per il processo di trascrizione (python.exe, non pythonw.exe)."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").exists():
        return str(exe.parent / "python.exe")
    return str(exe)


class Livello(tk.Canvas):
    """Barra del volume in tempo reale (scala in decibel)."""

    def __init__(self, padre, **kw):
        super().__init__(padre, width=200, height=6, bg=BORDO, highlightthickness=0, **kw)
        self._r = self.create_rectangle(0, 0, 0, 6, fill=VERDE, width=0)

    def imposta(self, rms: float) -> None:
        import math
        frazione = max(0.0, min(1.0, (20 * math.log10(rms + 1e-9) + 60) / 60))  # -60 dB … 0 dB
        self.coords(self._r, 0, 0, int(self.winfo_width() * frazione), 6)
        self.itemconfigure(self._r, fill=ROSSO if frazione > 0.95 else VERDE)


class Pannello:
    """Pulsante principale, avanzamento e pulsanti finali di una scheda che avvia un lavoro."""

    def __init__(self, f: ttk.Frame, riga: int, testo: str, comando, cosa: str, riga_finale: int) -> None:
        self.testo, self.cosa, self.riga_finale = testo, cosa, riga_finale
        self.bottone = ttk.Button(f, text=testo, style="Blu.TButton", command=comando)
        self.bottone.grid(row=riga, column=0, columnspan=3, pady=(20, 12))
        self.v_fase = tk.StringVar(value="")
        ttk.Label(f, textvariable=self.v_fase, style="Carta.TLabel", wraplength=500
                  ).grid(row=riga + 1, column=0, columnspan=3, sticky="w")
        self.barra = ttk.Progressbar(f, maximum=100)
        self.barra.grid(row=riga + 2, column=0, columnspan=3, sticky="ew", pady=(4, 8))
        self.riga_fatto = ttk.Frame(f, style="Carta.TFrame")  # compare a lavoro finito

    def inizia(self) -> None:
        self.riga_fatto.grid_forget()
        self.bottone.configure(text="Annulla")
        self.barra.configure(value=0)
        self.v_fase.set("Avvio…")


class App:
    def __init__(self) -> None:
        self.file_log = _configura_registro()
        self.imp = carica_impostazioni()
        self.root = tk.Tk()
        self.root.title(NOME)
        self.root.configure(bg=SFONDO)
        self.root.minsize(560, 0)
        self.root.report_callback_exception = self._errore_imprevisto
        self._icona()
        self._stile()

        self.reg = None              # registratore attivo
        self.salvataggio = None      # thread che unisce le tracce
        self.proc = None             # processo di trascrizione o verbale in corso
        self.lavoro = None           # pannello del lavoro in corso (vedi Pannello)
        self.coda: queue.Queue = queue.Queue()
        self.risultato: tuple[Path, Path] | None = None          # ultima trascrizione
        self.risultato_verbale: tuple[Path, Path] | None = None
        self.in_chiusura = False
        self.annullata = False

        self._intestazione()
        self.schede = ttk.Notebook(self.root)
        self.schede.pack(fill="both", expand=True, padx=16, pady=(4, 0))
        self._scheda_registra()
        self._scheda_trascrivi()
        self._scheda_verbale()
        self._piede()

        self.root.protocol("WM_DELETE_WINDOW", self.chiudi)
        self.root.after(400, self._recupera_interrotte)
        self.root.after(100, self._leggi_coda)

    # ------------------------------------------------------------------
    # Aspetto
    # ------------------------------------------------------------------
    def _icona(self) -> None:
        try:
            dati = resources.files(__package__).joinpath("risorse/icona.png").read_bytes()
            self._img_icona = tk.PhotoImage(data=dati)
            self.root.iconphoto(True, self._img_icona)
        except Exception as e:
            log.info("icona: %r", e)

    def _stile(self) -> None:
        famiglie = set(tkfont.families())
        famiglia = next((f for f in ("Segoe UI", "SF Pro Text", "Noto Sans", "Cantarell", "Ubuntu",
                                     "DejaVu Sans") if f in famiglie), None)
        for nome in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
            f = tkfont.nametofont(nome)
            if famiglia:
                f.configure(family=famiglia)
            f.configure(size=10)
        base = tkfont.nametofont("TkDefaultFont").actual()
        self.f_titolo = (base["family"], 15, "bold")
        self.f_grande = (base["family"], 13, "bold")
        self.f_orologio = (base["family"], 26)
        self.f_piccolo = (base["family"], 9)

        s = ttk.Style(self.root)
        s.theme_use("clam")
        s.configure(".", background=SFONDO, foreground=TESTO, bordercolor=BORDO,
                    lightcolor=SFONDO, darkcolor=SFONDO, troughcolor=BORDO, focuscolor=BLU)
        s.configure("TNotebook", background=SFONDO, borderwidth=0, tabmargins=(0, 0, 0, 0))
        s.configure("TNotebook.Tab", padding=(18, 8), background=SFONDO, borderwidth=0)
        s.map("TNotebook.Tab", background=[("selected", CARTA)], foreground=[("!selected", TENUE)])
        s.configure("Carta.TFrame", background=CARTA)
        s.configure("Carta.TLabel", background=CARTA)
        s.configure("Tenue.TLabel", background=CARTA, foreground=TENUE, font=self.f_piccolo)
        s.configure("Piede.TLabel", background=SFONDO, foreground=TENUE, font=self.f_piccolo)
        s.configure("Carta.TCheckbutton", background=CARTA, indicatorbackground=CARTA,
                    indicatorforeground=BLU)
        s.map("Carta.TCheckbutton", background=[("active", CARTA)])
        s.configure("TButton", padding=(12, 6), background="#eef2f7", bordercolor="#c9d3df",
                    relief="solid", borderwidth=1)
        s.map("TButton", background=[("active", "#dde6f0"), ("disabled", SFONDO)])
        s.configure("TCheckbutton", indicatorbackground=CARTA, indicatorforeground=BLU)
        s.map("TCombobox", fieldbackground=[("readonly", CARTA)], background=[("readonly", CARTA)])
        s.configure("TEntry", fieldbackground=CARTA, padding=4)
        s.configure("Link.TButton", padding=(6, 2), background=SFONDO, borderwidth=0, relief="flat",
                    foreground=BLU, font=self.f_piccolo)
        s.map("Link.TButton", background=[("active", SFONDO)], foreground=[("active", BLU_SCURO)])
        s.configure("Blu.TButton", background=BLU, foreground="white", font=self.f_grande,
                    padding=(20, 9), borderwidth=0)
        s.map("Blu.TButton", background=[("disabled", "#9db7d6"), ("active", BLU_SCURO)])
        s.configure("TCombobox", padding=4, arrowsize=14)
        s.configure("Horizontal.TProgressbar", background=BLU, troughcolor=BORDO, thickness=8,
                    borderwidth=0)

    def _intestazione(self) -> None:
        f = tk.Frame(self.root, bg=SFONDO)
        f.pack(fill="x", padx=18, pady=(14, 6))
        tk.Label(f, text=NOME, font=self.f_titolo, bg=SFONDO, fg=TESTO).pack(anchor="w")
        tk.Label(f, text="Registra le riunioni e trascrivile riconoscendo chi parla. "
                         "Tutto resta sul tuo computer.",
                 font=self.f_piccolo, bg=SFONDO, fg=TENUE).pack(anchor="w")

    def _piede(self) -> None:
        f = ttk.Frame(self.root)
        f.pack(fill="x", padx=16, pady=(6, 10))
        self.l_cartella = ttk.Label(f, style="Piede.TLabel")
        self.l_cartella.pack(side="left")
        ttk.Button(f, text="Cambia", style="Link.TButton", command=self.cambia_cartella).pack(side="left")
        ttk.Button(f, text="Apri", style="Link.TButton",
                   command=lambda: apri(cartella_registrazioni(self.imp))).pack(side="left")
        ttk.Label(f, text=f"v{__version__}", style="Piede.TLabel").pack(side="right")
        ttk.Button(f, text="Glossario", style="Link.TButton", command=self.glossario).pack(side="right")
        self._aggiorna_cartella()

    def _aggiorna_cartella(self) -> None:
        p = str(cartella_registrazioni(self.imp))
        p = p.replace(str(Path.home()), "~", 1) if p.startswith(str(Path.home())) else p
        self.l_cartella.configure(text=f"Registrazioni in {p if len(p) < 45 else '…' + p[-44:]}")

    # ------------------------------------------------------------------
    # Scheda «Registra»
    # ------------------------------------------------------------------
    def _scheda_registra(self) -> None:
        from .registratore import audio_computer_disponibile, elenco_microfoni
        f = ttk.Frame(self.schede, style="Carta.TFrame", padding=20)
        self.schede.add(f, text="  Registra  ")

        self.v_mic = tk.BooleanVar(value=self.imp["usa_microfono"])
        self.v_sis = tk.BooleanVar(value=self.imp["usa_audio_computer"] and audio_computer_disponibile())
        self.livelli: dict[str, Livello] = {}

        ttk.Checkbutton(f, text="Microfono", variable=self.v_mic, style="Carta.TCheckbutton",
                        command=self._salva_sorgenti).grid(row=0, column=0, sticky="w")
        microfoni = [MIC_PREDEFINITO] + [m for m in elenco_microfoni() if "blackhole" not in m.lower()]
        self.c_mic = ttk.Combobox(f, values=microfoni, state="readonly", width=34)
        self.c_mic.set(self.imp["microfono"] if self.imp["microfono"] in microfoni else MIC_PREDEFINITO)
        self.c_mic.bind("<<ComboboxSelected>>", lambda _: self._salva_sorgenti())
        self.c_mic.grid(row=0, column=1, sticky="ew", padx=(12, 0))
        self.livelli["mic"] = Livello(f)
        self.livelli["mic"].grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 14))

        c = ttk.Checkbutton(f, text="Audio del computer (riunioni online: Meet, Zoom, Teams…)",
                            variable=self.v_sis, style="Carta.TCheckbutton", command=self._salva_sorgenti)
        c.grid(row=2, column=0, columnspan=2, sticky="w")
        if not audio_computer_disponibile():
            c.state(["disabled"])
            ttk.Label(f, text="Su Mac serve il programma gratuito BlackHole: vedi la guida per Mac.",
                      style="Tenue.TLabel").grid(row=3, column=0, columnspan=2, sticky="w")
        self.livelli["sis"] = Livello(f)
        self.livelli["sis"].grid(row=4, column=0, columnspan=2, sticky="ew", pady=(6, 18))
        f.columnconfigure(1, weight=1)

        centro = ttk.Frame(f, style="Carta.TFrame")
        centro.grid(row=5, column=0, columnspan=2)
        self.orologio = ttk.Label(centro, text="0:00:00", font=self.f_orologio, style="Carta.TLabel")
        self.orologio.pack()
        # tk.Button e non ttk: su tutti i sistemi accetta il colore di sfondo
        self.b_registra = tk.Button(centro, text="●  Registra", font=self.f_grande, fg="white", bg=ROSSO,
                                    activebackground=ROSSO_SCURO, activeforeground="white", relief="flat",
                                    bd=0, padx=28, pady=10, cursor="hand2", command=self.premuto)
        self.b_registra.pack(pady=(6, 10))
        self.stato_reg = ttk.Label(centro, text="Pronto.", style="Carta.TLabel")
        self.stato_reg.pack()

        self.riga_ultima = ttk.Frame(centro, style="Carta.TFrame")
        self.b_trascrivi_ultima = ttk.Button(self.riga_ultima, text="Trascrivi questa registrazione",
                                             command=self._vai_a_trascrivi)
        self.b_trascrivi_ultima.pack(side="left", padx=4)
        ttk.Button(self.riga_ultima, text="Apri cartella",
                   command=lambda: apri(cartella_registrazioni(self.imp))).pack(side="left", padx=4)
        self.ultima: Path | None = None

    def _salva_sorgenti(self) -> None:
        self.imp["usa_microfono"] = self.v_mic.get()
        self.imp["usa_audio_computer"] = self.v_sis.get()
        mic = self.c_mic.get()
        self.imp["microfono"] = "" if mic == MIC_PREDEFINITO else mic
        salva_impostazioni(self.imp)

    def _cartella_tracce(self) -> Path:
        return cartella_registrazioni(self.imp) / "tracce in corso"

    def premuto(self) -> None:
        if self.salvataggio:
            return
        if self.reg and self.reg.attivo:
            self.ferma()
        else:
            self.avvia()

    def avvia(self) -> None:
        from .registratore import Registratore
        sorgenti = [s for s, v in (("mic", self.v_mic), ("sis", self.v_sis)) if v.get()]
        if not sorgenti:
            messagebox.showwarning(NOME, "Scegli almeno una sorgente: microfono o audio del computer.")
            return
        self.reg = Registratore(sorgenti, self._cartella_tracce(), self.imp["microfono"])
        self.reg.avvia()
        self.inizio = time.time()
        self.b_registra.configure(text="■  Ferma e salva", bg=TESTO, activebackground="#000")
        self.riga_ultima.pack_forget()
        self._aggiorna_registrazione()

    def _aggiorna_registrazione(self) -> None:
        if self.reg and self.reg.attivo:
            s = int(time.time() - self.inizio)
            self.orologio.configure(text=f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}")
            lampeggio = "●" if s % 2 == 0 else "○"
            self.stato_reg.configure(text=f"{lampeggio} Sto registrando… puoi ridurre a icona la finestra.")
            for k, barra in self.livelli.items():
                barra.imposta(self.reg.livello.get(k, 0.0))
            self.root.after(150, self._aggiorna_registrazione)
        elif self.reg and self.reg.errore and not self.salvataggio:
            errore = self.reg.errore
            self.ferma()  # salva quello che è già stato registrato
            messagebox.showerror(NOME, f"La registrazione si è interrotta:\n{errore}\n\n"
                                       "Quello che era già registrato viene salvato.")

    def ferma(self) -> None:
        self.reg.ferma()
        for barra in self.livelli.values():
            barra.imposta(0)
        self.b_registra.configure(text="●  Registra", bg=ROSSO, activebackground=ROSSO_SCURO)
        self._salva_in_background(self.reg.file, self.reg.nome)

    def _salva_in_background(self, tracce: dict[str, Path], nome: str) -> None:
        from .registratore import unisci_e_salva
        self.stato_reg.configure(text="Salvo la registrazione…")
        self.b_registra.configure(state="disabled")
        risultato: dict = {}
        cartella = cartella_registrazioni(self.imp)

        def lavoro():
            try:
                risultato["path"], risultato["mute"] = unisci_e_salva(tracce, cartella, nome)
            except Exception as e:
                log.exception("salvataggio")
                risultato["errore"] = e

        self.salvataggio = threading.Thread(target=lavoro, daemon=True)
        self.salvataggio.start()
        self._attendi_salvataggio(tracce, risultato)

    def _attendi_salvataggio(self, tracce: dict[str, Path], risultato: dict) -> None:
        from .registratore import SORGENTI
        if self.salvataggio.is_alive():
            self.root.after(300, self._attendi_salvataggio, tracce, risultato)
            return
        self.salvataggio = None
        self.b_registra.configure(state="normal")
        if "errore" in risultato:
            self.stato_reg.configure(text="Errore nel salvataggio.")
            messagebox.showerror(NOME, f"Non riesco a salvare la registrazione:\n{risultato['errore']}\n\n"
                                       f"Le tracce originali restano in:\n{self._cartella_tracce()}")
            return
        for p in tracce.values():  # salvato (o vuoto): le tracce temporanee non servono più
            p.unlink(missing_ok=True)
        path, mute = risultato.get("path"), risultato.get("mute", [])
        if path:
            self.ultima = path
            self.stato_reg.configure(text=f"Salvata: {path.name}")
            self.riga_ultima.pack(pady=(14, 0))
        else:
            self.stato_reg.configure(text="Registrazione troppo breve o vuota: non salvata.")
        if mute:
            consiglio = ""
            if "mic" in mute and SISTEMA == "windows":
                consiglio = ("\n\nSe il microfono resta muto: Impostazioni › Privacy e sicurezza › Microfono › "
                             "attiva «Consenti alle app desktop di accedere al microfono».")
            elif "mic" in mute and SISTEMA == "mac":
                consiglio = ("\n\nSe il microfono resta muto: Impostazioni di Sistema › Privacy e sicurezza › "
                             "Microfono › consenti l'accesso al Terminale.")
            messagebox.showwarning(NOME, "Questa sorgente non ha registrato alcun suono: "
                                   + ", ".join(SORGENTI[s] for s in mute) + "." + consiglio)

    def _recupera_interrotte(self) -> None:
        """Se il programma si era chiuso durante una registrazione, propone di recuperarla."""
        from .registratore import tracce_da_recuperare
        cartella = self._cartella_tracce()
        if not cartella.exists():
            return
        for nome, tracce in tracce_da_recuperare(cartella).items():
            if messagebox.askyesno(NOME, f"Ho trovato una registrazione non salvata ({nome}).\n"
                                         "Vuoi recuperarla adesso?"):
                self._salva_in_background(tracce, nome)
                return  # una alla volta: le altre alla prossima apertura

    def _vai_a_trascrivi(self) -> None:
        if self.ultima:
            self.v_file.set(str(self.ultima))
        self.schede.select(1)

    # ------------------------------------------------------------------
    # Scheda «Trascrivi»
    # ------------------------------------------------------------------
    def _scheda_trascrivi(self) -> None:
        f = ttk.Frame(self.schede, style="Carta.TFrame", padding=20)
        self.schede.add(f, text="  Trascrivi  ")
        f.columnconfigure(1, weight=1)

        ttk.Label(f, text="Registrazione", style="Carta.TLabel").grid(row=0, column=0, sticky="w")
        self.v_file = tk.StringVar()
        e = ttk.Entry(f, textvariable=self.v_file)
        e.grid(row=0, column=1, sticky="ew", padx=10)
        # mostra la fine del percorso, cioè il nome del file
        self.v_file.trace_add("write", lambda *_: e.after_idle(lambda: e.xview_moveto(1)))
        ttk.Button(f, text="Scegli…", command=self.scegli_file).grid(row=0, column=2)

        ttk.Label(f, text="Persone che parlano", style="Carta.TLabel").grid(row=1, column=0, sticky="w",
                                                                              pady=(12, 0))
        self.c_voci = ttk.Combobox(f, values=VOCI, width=10)
        self.c_voci.set(VOCI[0])
        self.c_voci.grid(row=1, column=1, sticky="w", padx=10, pady=(12, 0))
        ttk.Label(f, text="Indicarlo migliora molto il riconoscimento delle voci.",
                  style="Tenue.TLabel").grid(row=2, column=1, columnspan=2, sticky="w", padx=10)

        ttk.Label(f, text="Lingua", style="Carta.TLabel").grid(row=3, column=0, sticky="w", pady=(12, 0))
        self.c_lingua = ttk.Combobox(f, values=list(LINGUE), state="readonly", width=12)
        self.c_lingua.set(next((k for k, v in LINGUE.items() if v == self.imp["lingua"]), "Italiano"))
        self.c_lingua.grid(row=3, column=1, sticky="w", padx=10, pady=(12, 0))

        self.p_trascrivi = Pannello(f, 4, "Trascrivi", self.trascrivi, "La trascrizione", riga_finale=8)

        # anteprima del testo mentre viene trascritto
        self.anteprima = tk.Text(f, height=9, wrap="word", relief="flat", bg=SFONDO, fg=TESTO,
                                 font=self.f_piccolo, padx=8, pady=6, state="disabled",
                                 highlightthickness=1, highlightbackground=BORDO, highlightcolor=BORDO)
        self.anteprima.grid(row=7, column=0, columnspan=3, sticky="nsew")
        f.rowconfigure(7, weight=1)

        r = self.p_trascrivi.riga_fatto
        ttk.Button(r, text="Apri trascrizione",
                   command=lambda: self.risultato and apri(self.risultato[1])).pack(side="left", padx=4)
        ttk.Button(r, text="Nomi delle voci…",
                   command=lambda: self.risultato and self.nomi_voci(self.risultato[0])).pack(side="left", padx=4)
        ttk.Button(r, text="Scrivi il verbale…", command=self._vai_a_verbale).pack(side="left", padx=4)

    def scegli_file(self) -> None:
        from .audio import ESTENSIONI
        p = filedialog.askopenfilename(
            parent=self.root, title="Scegli la registrazione da trascrivere",
            initialdir=str(cartella_registrazioni(self.imp)),
            filetypes=[("Audio e video", ESTENSIONI), ("Tutti i file", "*")])
        if p:
            self.v_file.set(p)

    def _scrivi_anteprima(self, testo: str, svuota: bool = False) -> None:
        self.anteprima.configure(state="normal")
        if svuota:
            self.anteprima.delete("1.0", "end")
        self.anteprima.insert("end", testo + "\n")
        self.anteprima.see("end")
        self.anteprima.configure(state="disabled")

    def trascrivi(self) -> None:
        if self._annulla_se_in_corso(self.p_trascrivi):
            return
        percorso = self.v_file.get().strip()
        if not percorso or not Path(percorso).is_file():
            messagebox.showwarning(NOME, "Scegli prima il file da trascrivere.")
            return
        voci = self.c_voci.get().strip()
        voci = voci if voci.isdigit() else "0"
        lingua = LINGUE.get(self.c_lingua.get(), "it")
        self.imp["lingua"] = lingua
        salva_impostazioni(self.imp)
        self.risultato = None
        self._avvia_lavoro(self.p_trascrivi, ["trascrivi", percorso, "--voci", voci,
                                              "--lingua", lingua or "auto"])
        self._scrivi_anteprima(f"{Path(percorso).name}\n", svuota=True)

    # ------------------------------------------------------------------
    # Lavori in un processo separato (trascrizione e verbale)
    # ------------------------------------------------------------------
    def _annulla_se_in_corso(self, pannello: "Pannello") -> bool:
        """Se c'è già un lavoro: dal suo pulsante chiede se annullarlo, altrimenti avvisa.
        Restituisce True se il nuovo lavoro non deve partire."""
        if not self.proc:
            return False
        if self.lavoro is pannello:  # il pulsante in quel momento è «Annulla»
            if messagebox.askyesno(NOME, f"Vuoi annullare {pannello.cosa.lower()} in corso?"):
                self.annullata = True
                self.proc.terminate()
        else:
            messagebox.showinfo(NOME, f"Aspetta che finisca {self.lavoro.cosa.lower()} in corso.")
        return True

    def _avvia_lavoro(self, pannello: "Pannello", argomenti: list[str]) -> None:
        cmd = [_python_con_console(), "-m", "registra_trascrivi", *argomenti, "--macchina"]
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        flag = 0x08000000 if SISTEMA == "windows" else 0  # CREATE_NO_WINDOW: niente console nera
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     encoding="utf-8", errors="replace", env=env, creationflags=flag)
        threading.Thread(target=self._leggi_processo, args=(self.proc,), daemon=True).start()
        self.lavoro = pannello
        self.annullata = False
        pannello.inizia()

    def _leggi_processo(self, proc: subprocess.Popen) -> None:
        """Thread: passa alla finestra le righe del processo."""
        ultime: list[str] = []
        for riga in proc.stdout:
            riga = riga.rstrip("\n")
            if riga.startswith("@@"):
                self.coda.put(("avanza", riga[2:].split("\t", 3)))
            elif riga.strip():
                ultime = (ultime + [riga])[-30:]  # per mostrare l'errore se qualcosa va storto
        self.coda.put(("fine", (proc.wait(), ultime)))

    def _leggi_coda(self) -> None:
        try:
            while True:
                tipo, dati = self.coda.get_nowait()
                p = self.lavoro
                if tipo == "avanza" and dati[0] == "file":
                    file = (Path(dati[1]), Path(dati[2]))
                    if p is self.p_trascrivi:
                        self.risultato = file
                    else:
                        self.risultato_verbale = file
                elif tipo == "avanza":
                    fase, pct, msg = dati[0], float(dati[1]), dati[2]
                    p.barra.configure(value=pct)
                    if fase == "testo":
                        p.v_fase.set(f"Trascrivo… {pct:.0f}%")
                        self._scrivi_anteprima(msg)
                    else:
                        p.v_fase.set(msg)
                        if p is self.p_trascrivi and (fase in ("audio", "fatto") or "non riuscit" in msg):
                            self._scrivi_anteprima(msg)
                else:
                    self._lavoro_finito(*dati)
        except queue.Empty:
            pass
        self.root.after(100, self._leggi_coda)

    def _lavoro_finito(self, codice: int, ultime: list[str]) -> None:
        p, self.proc, self.lavoro = self.lavoro, None, None
        file = self.risultato if p is self.p_trascrivi else self.risultato_verbale
        p.bottone.configure(text=p.testo)
        if codice == 0 and file:
            p.barra.configure(value=100)
            p.v_fase.set(f"Fatto: {file[1].name}")
            p.riga_fatto.grid(row=p.riga_finale, column=0, columnspan=3, pady=(12, 0))
            if p is self.p_trascrivi:
                self.v_trascrizione.set(str(file[0]))
            apri(file[1])
        elif self.in_chiusura:
            return
        elif self.annullata:
            p.v_fase.set("Annullato.")
            p.barra.configure(value=0)
        else:
            p.v_fase.set(f"{p.cosa} non è riuscit{'a' if p.cosa.startswith('La') else 'o'}.")
            log.error("%s fallito (%s):\n%s", p.cosa, codice, "\n".join(ultime))
            messagebox.showerror(NOME, p.v_fase.get() + "\n\n" + "\n".join(ultime[-6:])
                                 + f"\n\nDettagli in: {self.file_log}")

    # ------------------------------------------------------------------
    # Nomi delle voci
    # ------------------------------------------------------------------
    def nomi_voci(self, trascrizione: Path) -> None:
        """Finestra per dare un nome a ogni voce; riscrive la trascrizione con i nomi."""
        from .esporta import carica, rinomina
        try:
            dati = carica(trascrizione)
        except (OSError, ValueError):
            messagebox.showwarning(NOME, "Questa trascrizione è stata fatta con una versione precedente "
                                         "del programma: per dare i nomi alle voci va rifatta.")
            return
        voci = sorted({b["voce"] for b in dati["blocchi"] if b["voce"] is not None})
        if not voci:
            messagebox.showinfo(NOME, "In questa trascrizione non sono state distinte le voci.")
            return
        finestra = tk.Toplevel(self.root, bg=CARTA)
        finestra.title("Nomi delle voci")
        finestra.transient(self.root)
        tk.Label(finestra, text="Scrivi chi è ogni voce. Sotto c'è una sua frase, per riconoscerla.\n"
                                "Lascia vuoto se non lo sai.", bg=CARTA, fg=TENUE, justify="left"
                 ).pack(anchor="w", padx=16, pady=(14, 8))
        # con molte voci l'elenco scorre
        tela = tk.Canvas(finestra, bg=CARTA, highlightthickness=0, width=560)
        w = tk.Frame(tela, bg=CARTA)
        tela.create_window((0, 0), window=w, anchor="nw")
        w.bind("<Configure>", lambda e: tela.configure(scrollregion=tela.bbox("all")))
        tela.pack(fill="both", expand=True)
        # dimensioni: si decidono a fine funzione, quando le righe ci sono tutte
        campi: dict[int, tk.StringVar] = {}
        for n, v in enumerate(voci):
            frase = next((b for b in dati["blocchi"] if b["voce"] == v and len(b["testo"].split()) >= 8),
                         next(b for b in dati["blocchi"] if b["voce"] == v))
            esempio = frase["testo"] if len(frase["testo"]) < 110 else frase["testo"][:107] + "…"
            minuto = f"{int(frase['inizio']) // 60}:{int(frase['inizio']) % 60:02d}"
            tk.Label(w, text=f"Voce {v}", bg=CARTA, fg=TESTO).grid(row=1 + 2 * n, column=0, sticky="nw",
                                                                    padx=(16, 8), pady=(6, 0))
            campi[v] = tk.StringVar(value=dati["nomi"].get(str(v), ""))
            ttk.Entry(w, textvariable=campi[v], width=30).grid(row=1 + 2 * n, column=1, sticky="ew",
                                                                padx=(0, 16), pady=(6, 0))
            tk.Label(w, text=f"{minuto}  «{esempio}»", bg=CARTA, fg=TENUE, font=self.f_piccolo,
                     wraplength=420, justify="left").grid(row=2 + 2 * n, column=1, sticky="w", padx=(0, 16))

        w.update_idletasks()
        tela.configure(height=min(w.winfo_reqheight(), 460), width=w.winfo_reqwidth())
        if w.winfo_reqheight() > 460:
            barra = ttk.Scrollbar(finestra, orient="vertical", command=tela.yview)
            tela.configure(yscrollcommand=barra.set)
            barra.pack(side="right", fill="y", padx=(0, 6), before=tela)
            for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                finestra.bind_all(ev, lambda e: tela.yview_scroll(
                    -1 if getattr(e, "num", 0) == 4 or getattr(e, "delta", 0) > 0 else 1, "units"))

        def chiudi():
            finestra.unbind_all("<MouseWheel>")
            finestra.unbind_all("<Button-4>")
            finestra.unbind_all("<Button-5>")
            finestra.destroy()

        def salva():
            rinomina(trascrizione, {v: c.get() for v, c in campi.items()})
            chiudi()
            apri(Path(trascrizione).with_suffix(".html"))

        finestra.protocol("WM_DELETE_WINDOW", chiudi)
        riga = tk.Frame(finestra, bg=CARTA)
        riga.pack(side="bottom", anchor="e", padx=16, pady=12, before=tela)
        ttk.Button(riga, text="Annulla", command=chiudi).pack(side="left", padx=8)
        ttk.Button(riga, text="Salva", command=salva).pack(side="left")

    # ------------------------------------------------------------------
    # Scheda «Verbale»
    # ------------------------------------------------------------------
    def _vai_a_verbale(self) -> None:
        if self.risultato:
            self.v_trascrizione.set(str(self.risultato[0]))
        self.schede.select(2)

    def _scheda_verbale(self) -> None:
        from .computer import CATALOGO, consiglia, gia_scaricato, modello_per_id
        f = ttk.Frame(self.schede, style="Carta.TFrame", padding=20)
        self.schede.add(f, text="  Verbale  ")
        f.columnconfigure(1, weight=1)

        def riga_file(r: int, etichetta: str, var: tk.StringVar, scegli) -> None:
            ttk.Label(f, text=etichetta, style="Carta.TLabel").grid(row=r, column=0, sticky="w", pady=(0, 10))
            e = ttk.Entry(f, textvariable=var)
            e.grid(row=r, column=1, sticky="ew", padx=10, pady=(0, 10))
            var.trace_add("write", lambda *_: e.after_idle(lambda: e.xview_moveto(1)))
            ttk.Button(f, text="Scegli…", command=scegli).grid(row=r, column=2, pady=(0, 10))

        self.v_trascrizione = tk.StringVar()
        riga_file(0, "Trascrizione", self.v_trascrizione, self._scegli_trascrizione)
        self.v_esempio = tk.StringVar(value=self.imp.get("esempio_verbale", ""))
        riga_file(1, "Verbale d'esempio", self.v_esempio, self._scegli_esempio)
        ttk.Label(f, text="Un verbale già scritto (Word, LibreOffice, PDF o testo): il nuovo seguirà la "
                          "stessa forma. Facoltativo.", style="Tenue.TLabel", wraplength=440
                  ).grid(row=2, column=1, columnspan=2, sticky="w", padx=10, pady=(0, 10))

        ttk.Label(f, text="Da aggiungere", style="Carta.TLabel").grid(row=3, column=0, sticky="nw")
        self.t_info = tk.Text(f, height=4, wrap="word", relief="flat", bg=SFONDO, fg=TESTO, padx=8, pady=6,
                              font="TkTextFont", highlightthickness=1, highlightbackground=BORDO,
                              highlightcolor=BLU, undo=True)
        self.t_info.grid(row=3, column=1, columnspan=2, sticky="ew", padx=(10, 0))
        ttk.Label(f, text="Facoltativo: data, luogo, presenti e assenti, ordine del giorno, numero del "
                          "verbale… Quello che non scrivi resta [da completare].", style="Tenue.TLabel",
                  wraplength=440).grid(row=4, column=1, columnspan=2, sticky="w", padx=10)

        # modello di intelligenza artificiale: consigliato in base al computer
        consigliato, perche = consiglia()
        self.modelli = {m.nome: m.id for m in CATALOGO}
        self.modelli["Un mio file GGUF…"] = "gguf"
        ttk.Label(f, text="Intelligenza artificiale", style="Carta.TLabel").grid(row=5, column=0, sticky="w",
                                                                                 pady=(12, 0))
        self.c_modello = ttk.Combobox(f, values=list(self.modelli), state="readonly", width=32)
        scelta = self.imp.get("modello_verbale", "")
        if scelta.endswith(".gguf"):
            self.modelli[Path(scelta).name] = scelta
            self.c_modello.configure(values=list(self.modelli))
            self.c_modello.set(Path(scelta).name)
        else:
            m = modello_per_id(scelta) if scelta else (consigliato or CATALOGO[0])
            self.c_modello.set(m.nome)
        self.c_modello.grid(row=5, column=1, sticky="w", padx=10, pady=(12, 0))
        self.l_modello = ttk.Label(f, style="Tenue.TLabel", wraplength=440)
        self.l_modello.grid(row=6, column=1, columnspan=2, sticky="w", padx=10)

        def mostra_modello(evento=None):
            id_ = self.modelli.get(self.c_modello.get(), "")
            if id_ == "gguf":
                p = filedialog.askopenfilename(parent=self.root, title="Scegli un modello GGUF",
                                               filetypes=[("Modelli GGUF", "*.gguf")])
                if not p:
                    self.c_modello.set((consigliato or CATALOGO[0]).nome)
                    return mostra_modello(evento)
                self.modelli[Path(p).name] = p
                self.c_modello.configure(values=list(self.modelli))
                self.c_modello.set(Path(p).name)
                id_ = p
            if evento is not None:  # scelta fatta dall'utente: la si ricorda
                self.imp["modello_verbale"] = id_
                salva_impostazioni(self.imp)
            if id_.endswith(".gguf"):
                self.l_modello.configure(text="Modello scelto da te.")
                return
            m = modello_per_id(id_)
            testo = perche if consigliato and m.id == consigliato.id else \
                f"{m.descrizione.capitalize()}. Consigliato: {consigliato.nome if consigliato else 'nessuno'}."
            if consigliato is None or m.ram_minima > consigliato.ram_minima:
                testo += " Attenzione: per questo computer potrebbe essere troppo pesante."
            if not gia_scaricato(m):
                testo += f" Al primo uso scarica {m.dimensione / 1e9:.1f} GB.".replace(".", ",", 1)
            self.l_modello.configure(text=testo)

        self.c_modello.bind("<<ComboboxSelected>>", mostra_modello)
        mostra_modello()

        # formati in cui salvare il verbale (il .md di testo c'è sempre)
        from .formati import FORMATI
        ttk.Label(f, text="Salva in", style="Carta.TLabel").grid(row=7, column=0, sticky="w", pady=(12, 0))
        riga_f = ttk.Frame(f, style="Carta.TFrame")
        riga_f.grid(row=7, column=1, columnspan=2, sticky="w", padx=6, pady=(12, 0))
        scelti = self.imp.get("formati_verbale", ["docx"])
        self.v_formati = {k: tk.BooleanVar(value=k in scelti) for k in FORMATI}
        for k, nome in FORMATI.items():
            ttk.Checkbutton(riga_f, text=nome, variable=self.v_formati[k], style="Carta.TCheckbutton"
                            ).pack(side="left", padx=(4, 12))

        self.p_verbale = Pannello(f, 8, "Scrivi il verbale", self.scrivi_verbale, "Il verbale", riga_finale=11)
        r = self.p_verbale.riga_fatto
        ttk.Button(r, text="Apri verbale",
                   command=lambda: self.risultato_verbale and apri(self.risultato_verbale[1])
                   ).pack(side="left", padx=4)
        ttk.Button(r, text="Apri cartella",
                   command=lambda: self.risultato_verbale and apri(self.risultato_verbale[0].parent)
                   ).pack(side="left", padx=4)
        ttk.Button(r, text="Testo (.md)",
                   command=lambda: self.risultato_verbale and apri(self.risultato_verbale[0])
                   ).pack(side="left", padx=4)
        ttk.Button(r, text="Correggi lo schema", command=self._apri_schema).pack(side="left", padx=4)
        ttk.Label(f, text="Il verbale è una bozza: rileggilo sempre. Tutto resta sul tuo computer.",
                  style="Tenue.TLabel").grid(row=12, column=0, columnspan=3, sticky="w", pady=(10, 0))

    def _scegli_trascrizione(self) -> None:
        p = filedialog.askopenfilename(
            parent=self.root, title="Scegli la trascrizione", initialdir=str(cartella_registrazioni(self.imp)),
            filetypes=[("Trascrizioni", "*trascrizione*.md *trascrizione*.html"), ("Tutti i file", "*")])
        if p:
            self.v_trascrizione.set(p)

    def _scegli_esempio(self) -> None:
        from .documenti import ESTENSIONI
        p = filedialog.askopenfilename(parent=self.root, title="Scegli un verbale d'esempio",
                                       filetypes=[("Documenti", ESTENSIONI), ("Tutti i file", "*")])
        if p:
            self.v_esempio.set(p)

    def _apri_schema(self) -> None:
        """Apre lo schema ricavato dal verbale d'esempio, per correggerlo a mano."""
        from .verbale import file_schema
        esempio = self.v_esempio.get().strip()
        if esempio and Path(esempio).is_file() and file_schema(Path(esempio)).exists():
            apri(file_schema(Path(esempio)))
            messagebox.showinfo(NOME, "Puoi correggere lo schema e salvarlo: "
                                      "i prossimi verbali lo useranno così.", parent=self.root)
        else:
            messagebox.showinfo(NOME, "Senza verbale d'esempio si usa uno schema generico.")

    def scrivi_verbale(self) -> None:
        if self._annulla_se_in_corso(self.p_verbale):
            return
        t = self.v_trascrizione.get().strip()
        if not t or not Path(t).with_suffix(".json").is_file():
            messagebox.showwarning(NOME, "Scegli una trascrizione fatta con questa versione del programma "
                                         "(accanto al file .md deve esserci il file .json).")
            return
        esempio = self.v_esempio.get().strip()
        if esempio and not Path(esempio).is_file():
            messagebox.showwarning(NOME, "Il verbale d'esempio non si trova più: sceglilo di nuovo.")
            return
        self.imp["esempio_verbale"] = esempio
        self.imp["formati_verbale"] = [k for k, v in self.v_formati.items() if v.get()]
        salva_impostazioni(self.imp)
        argomenti = ["verbale", t, "--info", self.t_info.get("1.0", "end").strip(),
                     "--formati", ",".join(self.imp["formati_verbale"]) or "md"]
        if esempio:
            argomenti += ["--esempio", esempio]
        self.risultato_verbale = None
        self._avvia_lavoro(self.p_verbale, argomenti)

    # ------------------------------------------------------------------
    # Glossario e cartella
    # ------------------------------------------------------------------
    def glossario(self) -> None:
        p = file_glossario()
        w = tk.Toplevel(self.root, bg=CARTA)
        w.title("Glossario")
        w.transient(self.root)
        tk.Label(w, text="Nomi, cognomi e sigle che compaiono spesso: uno per riga.\n"
                         "Aiutano la trascrizione a scriverli giusti.",
                 bg=CARTA, fg=TENUE, justify="left").pack(anchor="w", padx=16, pady=(14, 6))
        t = tk.Text(w, width=50, height=16, wrap="word", relief="flat", bg=SFONDO, padx=8, pady=6,
                    font="TkTextFont", highlightthickness=1, highlightbackground=BORDO,
                    highlightcolor=BLU, undo=True)
        t.pack(fill="both", expand=True, padx=16)
        t.insert("1.0", p.read_text(encoding="utf-8"))
        t.focus_set()

        def salva():
            p.write_text(t.get("1.0", "end").rstrip() + "\n", encoding="utf-8")
            w.destroy()

        riga = tk.Frame(w, bg=CARTA)
        riga.pack(fill="x", padx=16, pady=12)
        ttk.Button(riga, text="Salva", command=salva).pack(side="right")
        ttk.Button(riga, text="Annulla", command=w.destroy).pack(side="right", padx=8)

    def cambia_cartella(self) -> None:
        if self.reg and self.reg.attivo:
            messagebox.showinfo(NOME, "Ferma prima la registrazione.")
            return
        p = filedialog.askdirectory(parent=self.root, title="Dove salvare le registrazioni?",
                                    initialdir=str(cartella_registrazioni(self.imp)))
        if p:
            self.imp["cartella"] = p
            salva_impostazioni(self.imp)
            self._aggiorna_cartella()

    # ------------------------------------------------------------------
    # Chiusura ed errori
    # ------------------------------------------------------------------
    def _errore_imprevisto(self, *args) -> None:
        log.error("".join(traceback.format_exception(*args)))
        messagebox.showerror(NOME, f"Errore imprevisto:\n{args[1]}\n\nDettagli in:\n{self.file_log}")

    def chiudi(self) -> None:
        if self.salvataggio:  # chiude da solo appena ha finito di salvare
            self.stato_reg.configure(text="Salvo la registrazione, poi chiudo…")
            self.root.after(300, self.chiudi)
            return
        if self.reg and self.reg.attivo:
            if not messagebox.askyesno(NOME, "Stai registrando. Vuoi fermare, salvare e uscire?"):
                return
            self.ferma()
            self.root.after(300, self.chiudi)
            return
        if self.proc:
            if not messagebox.askyesno(NOME, f"{self.lavoro.cosa} è in corso. Vuoi annullare e uscire?"):
                return
            self.in_chiusura = True
            self.proc.terminate()
        self.root.destroy()


def avvia() -> None:
    """Punto d'ingresso della finestra (comando «registra-trascrivi-app»)."""
    if SISTEMA == "windows":
        try:  # testo nitido sugli schermi con ridimensionamento al 125-150%
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    App().root.mainloop()


if __name__ == "__main__":
    avvia()
