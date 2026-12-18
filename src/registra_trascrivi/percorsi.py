"""Cartelle del programma e impostazioni salvate, uguali su Windows, macOS e Linux.

- impostazioni e glossario: cartella di configurazione dell'utente
- modelli e registro errori: cartella dei dati locali
- registrazioni: Documenti/Registrazioni (si può cambiare dalla finestra)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

SISTEMA = "windows" if os.name == "nt" else ("mac" if sys.platform == "darwin" else "linux")
CARTELLA_APP = "RegistraTrascrivi" if SISTEMA == "windows" else "registra-trascrivi"


def cartella_config() -> Path:
    """Dove stanno impostazioni.json e glossario.txt."""
    if SISTEMA == "windows":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif SISTEMA == "mac":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    p = base / CARTELLA_APP
    p.mkdir(parents=True, exist_ok=True)
    return p


def cartella_dati() -> Path:
    """Dove stanno i modelli scaricati e il registro degli errori."""
    if SISTEMA == "windows":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    elif SISTEMA == "mac":
        base = Path.home() / "Library" / "Caches"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    p = base / CARTELLA_APP
    p.mkdir(parents=True, exist_ok=True)
    return p


def cartella_documenti() -> Path:
    """La cartella Documenti dell'utente, anche se è spostata (OneDrive, lingua di sistema...)."""
    if SISTEMA == "windows":
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(260)
            ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf)  # 5 = Documenti
            if buf.value:
                return Path(buf.value)
        except Exception:
            pass
    elif SISTEMA == "linux":
        try:  # su Linux il nome dipende dalla lingua (Documenti, Documents...)
            out = subprocess.run(["xdg-user-dir", "DOCUMENTS"], capture_output=True,
                                 text=True, timeout=3).stdout.strip()
            if out and Path(out) != Path.home():
                return Path(out)
        except Exception:
            pass
    return Path.home() / "Documents"


# ---------------------------------------------------------------------------
# Impostazioni
# ---------------------------------------------------------------------------
PREDEFINITE = {
    "cartella": "",              # vuoto = Documenti/Registrazioni
    "microfono": "",             # vuoto = microfono predefinito di sistema
    "usa_microfono": True,
    "usa_audio_computer": True,
    "lingua": "it",              # "" = riconoscimento automatico
    "modello_whisper": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
    "modello_voci": "3dspeaker",  # 3dspeaker | titanet | wespeaker
    "dispositivo": "cpu",        # cpu | cuda (solo con scheda NVIDIA configurata)
}


def file_impostazioni() -> Path:
    return cartella_config() / "impostazioni.json"


def carica_impostazioni() -> dict:
    imp = dict(PREDEFINITE)
    try:
        imp.update(json.loads(file_impostazioni().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass  # primo avvio o file rovinato: valori predefiniti
    return imp


def salva_impostazioni(imp: dict) -> None:
    tmp = file_impostazioni().with_suffix(".tmp")
    tmp.write_text(json.dumps(imp, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(file_impostazioni())


def cartella_registrazioni(imp: dict | None = None) -> Path:
    imp = imp or carica_impostazioni()
    p = Path(imp["cartella"]).expanduser() if imp.get("cartella") else cartella_documenti() / "Registrazioni"
    p.mkdir(parents=True, exist_ok=True)
    return p


def file_glossario() -> Path:
    """Glossario generale; se manca lo crea con le istruzioni."""
    p = cartella_config() / "glossario.txt"
    if not p.exists():
        p.write_text(
            "# Nomi, cognomi e sigle che compaiono spesso nelle tue registrazioni: uno per riga.\n"
            "# Aiutano la trascrizione a scriverli giusti.\n"
            "# Le righe che iniziano con # vengono ignorate. Esempio:\n"
            "# Mario Rossi\n# CGIL\n", encoding="utf-8")
    return p


def apri(percorso: Path | str) -> None:
    """Apre un file o una cartella con il programma predefinito del sistema."""
    percorso = str(percorso)
    if SISTEMA == "windows":
        os.startfile(percorso)  # noqa: S606 (funzione solo di Windows)
    elif SISTEMA == "mac":
        subprocess.Popen(["open", percorso])
    else:
        subprocess.Popen(["xdg-open", percorso], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
