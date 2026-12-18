"""Risorse del computer (memoria, processori, scheda video, spazio libero) e
modello di intelligenza artificiale consigliato per scrivere i verbali.

Il rilevamento usa solo la libreria standard: nessuna dipendenza in più.
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .percorsi import SISTEMA, cartella_dati

GB = 1024 ** 3


@dataclass(frozen=True)
class ModelloIA:
    """Un modello GGUF scaricabile da Hugging Face."""
    id: str
    nome: str             # nome da mostrare
    descrizione: str
    repo: str             # repository su Hugging Face
    file: str             # file .gguf
    dimensione: int       # byte
    ram_minima: int       # GB di memoria totale consigliati
    ragiona: bool = False  # modello che «pensa» prima di rispondere (va spento)

    @property
    def url(self) -> str:
        return f"https://huggingface.co/{self.repo}/resolve/main/{self.file}"


# Dal più leggero al più capace. Tutti con licenza Apache 2.0.
CATALOGO = [
    ModelloIA("leggero", "Leggero · Qwen3 4B", "veloce, va bene su quasi tutti i computer",
              "unsloth/Qwen3-4B-Instruct-2507-GGUF", "Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
              2_497_281_120, 8),
    ModelloIA("equilibrato", "Equilibrato · Qwen3.5 9B", "più preciso, chiede più memoria e tempo",
              "unsloth/Qwen3.5-9B-GGUF", "Qwen3.5-9B-Q4_K_M.gguf",
              5_680_522_464, 16, ragiona=True),
    ModelloIA("migliore", "Il migliore · Qwen3.6 35B-A3B", "il più accurato, per computer con molta memoria",
              "unsloth/Qwen3.6-35B-A3B-GGUF", "Qwen3.6-35B-A3B-UD-Q4_K_M.gguf",
              22_134_528_992, 32, ragiona=True),
]


def modello_per_id(id_: str) -> ModelloIA:
    return next((m for m in CATALOGO if m.id == id_), CATALOGO[0])


# ---------------------------------------------------------------------------
# Rilevamento
# ---------------------------------------------------------------------------
def _ram_totale() -> int:
    """Memoria RAM totale in byte (0 se non si riesce a leggerla)."""
    try:
        if SISTEMA == "windows":
            import ctypes

            class Stato(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            s = Stato()
            s.dwLength = ctypes.sizeof(Stato)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
            return int(s.ullTotalPhys)
        if SISTEMA == "mac":
            return int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True,
                                      text=True, timeout=5).stdout.strip())
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except Exception:
        return 0


def _scheda_nvidia() -> tuple[str, int] | None:
    """(nome, memoria in byte) della scheda NVIDIA, se c'è."""
    if not shutil.which("nvidia-smi"):
        return None
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout.strip().splitlines()
        nome, mib = out[0].rsplit(",", 1)
        return nome.strip(), int(float(mib)) * 1024 ** 2
    except Exception:
        return None


@dataclass
class Risorse:
    ram: int                 # byte
    processori: int
    chip_apple: bool         # Mac con chip Apple: la memoria è condivisa con la grafica
    nvidia: tuple[str, int] | None
    spazio_libero: int       # byte, nella cartella dei modelli

    def descrizione(self) -> str:
        parti = [f"{round(self.ram / GB)} GB di memoria", f"{self.processori} processori"]
        if self.chip_apple:
            parti.append("chip Apple")
        if self.nvidia:
            parti.append(f"scheda {self.nvidia[0]} ({round(self.nvidia[1] / GB)} GB)")
        parti.append(f"{round(self.spazio_libero / GB)} GB liberi su disco")
        return ", ".join(parti)


def rileva() -> Risorse:
    return Risorse(
        ram=_ram_totale(),
        processori=os.cpu_count() or 1,
        chip_apple=SISTEMA == "mac" and platform.machine() == "arm64",
        nvidia=_scheda_nvidia(),
        spazio_libero=shutil.disk_usage(cartella_dati()).free,
    )


def consiglia(r: Risorse | None = None) -> tuple[ModelloIA | None, str]:
    """Il modello più capace che il computer regge, con una spiegazione.
    Restituisce (None, motivo) se il computer non ha abbastanza risorse."""
    r = r or rileva()
    ram_gb = r.ram / GB
    # un computer «da 16 GB» ne mostra di solito 14-15 (parte va alla grafica): si tollera il 15% in meno
    adatti = [m for m in CATALOGO if ram_gb >= m.ram_minima * 0.85
              and r.spazio_libero > m.dimensione + 2 * GB]
    if not adatti:
        if ram_gb < CATALOGO[0].ram_minima * 0.85:
            return None, (f"Il computer ha {round(ram_gb)} GB di memoria: per i verbali ne servono "
                          f"almeno {CATALOGO[0].ram_minima}.")
        return None, "Non c'è abbastanza spazio libero su disco per scaricare il modello."
    m = adatti[-1]
    return m, f"Consigliato per il tuo computer ({r.descrizione()})."


def gia_scaricato(m: ModelloIA) -> Path | None:
    p = cartella_dati() / "modelli" / "verbale" / m.file
    return p if p.exists() else None
