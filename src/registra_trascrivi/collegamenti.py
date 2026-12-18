"""Icone per avviare il programma: menu Start e desktop (Windows), menu delle
applicazioni e desktop (Linux), cartella Applicazioni (macOS)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from importlib import resources
from pathlib import Path

from . import NOME
from .percorsi import SISTEMA, cartella_dati

ID = "registra-trascrivi"


def _avviatore() -> Path:
    """Il comando che apre la finestra, nello stesso ambiente Python di questo programma."""
    cartella = Path(sys.executable).parent
    for nome in ("registra-trascrivi-app.exe", "registra-trascrivi-app"):
        if (cartella / nome).exists():
            return cartella / nome
    trovato = shutil.which("registra-trascrivi-app")
    if not trovato:
        raise RuntimeError("non trovo il comando registra-trascrivi-app: il programma è installato?")
    return Path(trovato)


def _icona(est: str) -> Path:
    """Copia l'icona in una cartella stabile (serve un file vero per i collegamenti)."""
    dest = cartella_dati() / f"icona.{est}"
    dest.write_bytes(resources.files(__package__).joinpath(f"risorse/icona.{est}").read_bytes())
    return dest


def _desktop() -> Path:
    if SISTEMA == "linux":
        try:
            out = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True,
                                 timeout=3).stdout.strip()
            if out and Path(out) != Path.home():
                return Path(out)
        except Exception:
            pass
    if SISTEMA == "windows":
        try:  # anche se il desktop è spostato su OneDrive
            out = subprocess.run(["powershell", "-NoProfile", "-Command",
                                  "[Environment]::GetFolderPath('Desktop')"],
                                 capture_output=True, text=True, timeout=20).stdout.strip()
            if out:
                return Path(out)
        except Exception:
            pass
    return Path.home() / "Desktop"


def _percorsi() -> list[Path]:
    """Tutti i collegamenti che il programma crea (per crearli e per toglierli)."""
    if SISTEMA == "windows":
        start = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        return [start / f"{NOME}.lnk", _desktop() / f"{NOME}.lnk"]
    if SISTEMA == "mac":
        return [Path.home() / "Applications" / f"{NOME}.app"]
    dati = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return [dati / "applications" / f"{ID}.desktop", _desktop() / f"{ID}.desktop"]


def crea() -> list[Path]:
    avviatore = _avviatore()
    fatti = []
    if SISTEMA == "windows":
        icona = _icona("ico")
        for lnk in _percorsi():
            lnk.parent.mkdir(parents=True, exist_ok=True)
            # PowerShell crea il collegamento .lnk tramite l'oggetto WScript.Shell
            script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:RT_LNK);"
                      "$s.TargetPath=$env:RT_EXE;$s.IconLocation=$env:RT_ICO;"
                      "$s.Description='Registra le riunioni e trascrivile';$s.Save()")
            env = dict(os.environ, RT_LNK=str(lnk), RT_EXE=str(avviatore), RT_ICO=str(icona))
            subprocess.run(["powershell", "-NoProfile", "-Command", script], env=env, check=True,
                           creationflags=0x08000000)
            fatti.append(lnk)
    elif SISTEMA == "mac":
        app = _percorsi()[0]
        (app / "Contents" / "MacOS").mkdir(parents=True, exist_ok=True)
        (app / "Contents" / "Info.plist").write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>{NOME}</string>
<key>CFBundleIdentifier</key><string>io.github.{ID}</string>
<key>CFBundleExecutable</key><string>avvia</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>NSMicrophoneUsageDescription</key><string>Serve per registrare le riunioni.</string>
</dict></plist>
""", encoding="utf-8")
        avvia = app / "Contents" / "MacOS" / "avvia"
        avvia.write_text(f'#!/bin/sh\nexec "{avviatore}"\n', encoding="utf-8")
        avvia.chmod(0o755)
        fatti.append(app)
    else:
        icona = _icona("png")
        voce = (f"[Desktop Entry]\nType=Application\nName={NOME}\n"
                "Comment=Registra le riunioni e trascrivile riconoscendo chi parla\n"
                f'Exec="{avviatore}"\nIcon={icona}\nTerminal=false\n'
                "Categories=AudioVideo;Audio;Recorder;Utility;\n"
                "Keywords=registra;trascrivi;riunione;whisper;\n")
        for p in _percorsi():
            if not p.parent.exists() and p.parent.name != "applications":
                continue  # nessuna cartella Desktop: basta il menu
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(voce, encoding="utf-8")
            p.chmod(0o755)  # KDE e GNOME avviano solo i .desktop eseguibili
            if shutil.which("gio"):  # GNOME: segna l'icona del desktop come «fidata»
                subprocess.run(["gio", "set", str(p), "metadata::trusted", "true"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            fatti.append(p)
    return fatti


def rimuovi() -> list[Path]:
    tolti = []
    for p in _percorsi():
        if p.is_dir():
            shutil.rmtree(p)
            tolti.append(p)
        elif p.exists():
            p.unlink()
            tolti.append(p)
    return tolti
