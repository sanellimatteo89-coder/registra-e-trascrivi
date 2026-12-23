"""Motore di intelligenza artificiale locale: llama.cpp (`llama-server`).

- Se `llama-server` è già installato sul computer lo usa; altrimenti scarica una
  volta la versione ufficiale per il sistema (controllandone l'integrità).
- Scarica il modello GGUF scelto (si può riprendere se il download si interrompe).
- Avvia il server solo durante il lavoro, raggiungibile solo da questo computer
  (127.0.0.1), e lo chiude alla fine.
- In alternativa usa un server già attivo compatibile con l'API OpenAI
  (llama-server, Ollama, LM Studio…), indicato nelle impostazioni.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import stat
import subprocess
import tarfile
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from .percorsi import SISTEMA, cartella_dati
from .computer import ModelloIA

# Versione di llama.cpp provata con il programma (release ufficiali ggml-org)
LLAMA_VERSIONE = "b12974"
_BASE = f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA_VERSIONE}/"
PACCHETTI = {  # sistema → (file, sha256)
    "windows": (f"llama-{LLAMA_VERSIONE}-bin-win-cpu-x64.zip",
                "d9b2812c0f8e92608e7658ad890aab0025e7265457950c8d04452b3610c9b044"),
    "mac": (f"llama-{LLAMA_VERSIONE}-bin-macos-arm64.tar.gz",
            "b266784179d9528b05762fa2b1721fddd9d928eddca3c4a8e6b10b6ead57dbdc"),
    "linux": (f"llama-{LLAMA_VERSIONE}-bin-ubuntu-x64.tar.gz",
              "18cf2a2d5769be73dda409fb557be9ed1c5c206392534f2560081aea6324ddf9"),
}

Avanza = Callable[[str, float, str], None]  # (fase, percentuale 0-100, messaggio)


def _nessun_avanzamento(fase: str, pct: float, msg: str) -> None:
    pass


def cartella_motore() -> Path:
    p = cartella_dati() / "llama.cpp"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _scarica(url: str, dest: Path, avanza: Avanza, etichetta: str) -> None:
    """Scarica un file mostrando l'avanzamento; riprende da dove si era interrotto."""
    tmp = dest.with_name(dest.name + ".parziale")
    gia = tmp.stat().st_size if tmp.exists() else 0
    req = urllib.request.Request(url, headers={"Range": f"bytes={gia}-"} if gia else {})
    with urllib.request.urlopen(req, timeout=60) as r:
        if gia and r.status != 206:  # il server non riprende: si ricomincia
            gia = 0
        totale = gia + int(r.headers.get("Content-Length") or 0)
        with open(tmp, "ab" if gia else "wb") as f:
            fatti, ultimo = gia, 0.0
            while blocco := r.read(1 << 20):
                f.write(blocco)
                fatti += len(blocco)
                if time.time() - ultimo > 0.5 and totale:
                    ultimo = time.time()
                    avanza("scarico", 100 * fatti / totale,
                           f"Scarico {etichetta}: {fatti / 1e9:.1f} di {totale / 1e9:.1f} GB")
    tmp.replace(dest)


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def trova_llama_server(avanza: Avanza = _nessun_avanzamento) -> Path:
    """Il comando llama-server: quello del sistema se c'è, altrimenti quello scaricato."""
    nome = "llama-server.exe" if SISTEMA == "windows" else "llama-server"
    if p := shutil.which("llama-server"):
        return Path(p)
    for p in cartella_motore().rglob(nome):
        return p
    file, sha = PACCHETTI[SISTEMA]
    arch = cartella_motore() / file
    _scarica(_BASE + file, arch, avanza, "llama.cpp")
    if _sha256(arch) != sha:
        arch.unlink()
        raise RuntimeError("il file di llama.cpp scaricato è rovinato: riprova")
    if file.endswith(".zip"):
        with zipfile.ZipFile(arch) as z:
            z.extractall(cartella_motore())
    else:
        with tarfile.open(arch) as t:
            t.extractall(cartella_motore(), filter="data")
    arch.unlink()
    for p in cartella_motore().rglob(nome):
        p.chmod(p.stat().st_mode | stat.S_IXUSR)
        return p
    raise RuntimeError("llama-server non trovato nel pacchetto scaricato")


def percorso_modello(m: ModelloIA, avanza: Avanza = _nessun_avanzamento) -> Path:
    """Il file del modello, scaricato se serve (solo la prima volta)."""
    cartella = cartella_dati() / "modelli" / "verbale"
    cartella.mkdir(parents=True, exist_ok=True)
    dest = cartella / m.file
    if not dest.exists():
        _scarica(m.url, dest, avanza, f"il modello {m.nome} (solo la prima volta)")
    return dest


def _porta_libera() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Motore:
    """Un server llama.cpp locale (o esterno) a cui chiedere testi."""

    def __init__(self, modello: ModelloIA | None = None, file_modello: Path | None = None,
                 url_esterno: str = "", nome_esterno: str = "", contesto: int = 16384,
                 avanza: Avanza = _nessun_avanzamento):
        self.modello = modello
        self.file_modello = file_modello
        self.url = url_esterno.rstrip("/")
        self.contesto = contesto
        self.avanza = avanza
        self.proc: subprocess.Popen | None = None
        self.nome_modello = nome_esterno or "locale"
        self._job = None  # solo Windows: vedi _lega_al_programma

    # --- avvio e chiusura ---------------------------------------------------
    def __enter__(self) -> "Motore":
        if self.url:  # server esterno già attivo: il modello indicato, o il primo che espone
            try:
                with urllib.request.urlopen(self.url + "/v1/models", timeout=10) as r:
                    nomi = [m["id"] for m in json.load(r)["data"]]
                if self.nome_modello == "locale":
                    self.nome_modello = nomi[0]
            except Exception as e:
                raise RuntimeError(f"il server {self.url} non risponde ({e})") from e
            return self
        server = trova_llama_server(self.avanza)
        modello = self.file_modello or percorso_modello(self.modello, self.avanza)
        porta = _porta_libera()
        self.url = f"http://127.0.0.1:{porta}"
        cmd = [str(server), "-m", str(modello), "--host", "127.0.0.1", "--port", str(porta),
               "-c", str(self.contesto), "-np", "1", "--threads", str(max(1, (os.cpu_count() or 2) // 2))]
        if SISTEMA != "mac":  # su Windows e Linux solo processore: più affidabile ovunque
            cmd += ["-ngl", "0"]
        self.avanza("avvio", 0, "Avvio il modello di intelligenza artificiale…")
        # i messaggi del server vanno in un file (una pipe mai letta si riempirebbe e lo bloccherebbe)
        self.registro = cartella_dati() / "llama-server.log"
        with open(self.registro, "wb") as reg:
            self.proc = subprocess.Popen(cmd, stdout=reg, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                         creationflags=0x08000000 if SISTEMA == "windows" else 0,
                                         preexec_fn=_muori_con_il_padre if SISTEMA == "linux" else None)
        if SISTEMA == "windows":
            self._job = _lega_al_programma(self.proc)
        try:
            self._aspetta_avvio()
        except BaseException:  # errore o annullamento durante l'avvio: il server non deve restare acceso
            self.__exit__()
            raise
        return self

    def _aspetta_avvio(self) -> None:
        inizio = time.time()
        while time.time() - inizio < 600:  # caricare un modello grande può richiedere minuti
            if self.proc.poll() is not None:
                errore = self.registro.read_text(encoding="utf-8", errors="replace")[-800:]
                raise RuntimeError(f"llama-server si è chiuso subito:\n{errore}")
            try:
                with urllib.request.urlopen(self.url + "/health", timeout=5) as r:
                    if r.status == 200:
                        return
            except Exception:
                pass
            time.sleep(1)
        raise RuntimeError("il modello non si è avviato entro 10 minuti")

    def __exit__(self, *_):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    # --- richieste -------------------------------------------------------------
    def chiedi(self, sistema: str, utente: str, max_token: int = 2048,
               progresso: Callable[[int], None] | None = None) -> str:
        """Manda una richiesta e restituisce il testo della risposta.
        `progresso` riceve il numero di token scritti finora (per la barra)."""
        corpo = {
            "model": self.nome_modello,
            "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": utente}],
            "temperature": 0.2,      # poca fantasia: deve riportare, non inventare
            "top_p": 0.9,
            "max_tokens": max_token,
            "stream": True,
            # spegne il «ragionamento» dei modelli che lo fanno: qui non serve e rallenta
            "chat_template_kwargs": {"enable_thinking": False},
            "reasoning_effort": "none",
        }
        req = urllib.request.Request(self.url + "/v1/chat/completions", data=json.dumps(corpo).encode(),
                                     headers={"Content-Type": "application/json"})
        testo, n = [], 0
        with urllib.request.urlopen(req, timeout=3600) as r:
            for riga in r:
                riga = riga.decode("utf-8", "replace").strip()
                if not riga.startswith("data:") or riga == "data: [DONE]":
                    continue
                try:
                    delta = json.loads(riga[5:])["choices"][0]["delta"]
                except (ValueError, KeyError, IndexError):
                    continue
                if pezzo := delta.get("content"):
                    testo.append(pezzo)
                    n += 1
                    if progresso and n % 20 == 0:
                        progresso(n)
        return _togli_ragionamento("".join(testo)).strip()


# ---------------------------------------------------------------------------
# Il server non deve sopravvivere al programma (annullamento, finestra chiusa)
# ---------------------------------------------------------------------------
def _muori_con_il_padre() -> None:
    """Linux: il server riceve SIGTERM quando muore il processo che l'ha avviato,
    anche se viene ucciso di colpo. Gira nel processo figlio, prima di avviare il server."""
    import ctypes
    import signal
    try:
        ctypes.CDLL(None).prctl(1, int(signal.SIGTERM))  # 1 = PR_SET_PDEATHSIG
    except Exception:
        pass


def _lega_al_programma(proc: subprocess.Popen):
    """Windows: mette il server in un «Job Object» che Windows chiude, con tutti i suoi
    processi, quando finisce questo programma (anche se viene terminato dalla finestra).
    Restituisce il job, da tenere in vita finché serve; None se non riesce."""
    import ctypes
    from ctypes import wintypes

    class Base(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class Estesa(ctypes.Structure):
        _fields_ = [("Base", Base), ("IoInfo", ctypes.c_uint64 * 6),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        job = k32.CreateJobObjectW(None, None)
        info = Estesa()
        info.Base.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if (job and k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))  # 9 = limiti estesi
                and k32.AssignProcessToJobObject(job, int(proc._handle))):
            return job
    except Exception:
        pass
    return None


def _togli_ragionamento(t: str) -> str:
    """Alcuni modelli scrivono comunque il ragionamento tra <think> e </think>."""
    if "</think>" in t:
        t = t.split("</think>", 1)[1]
    return t
