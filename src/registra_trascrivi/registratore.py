"""Registrazione di microfono e audio del computer, con salvataggio sicuro.

Ogni sorgente viene scritta subito su disco in un WAV a parte (cartella
«tracce in corso»): se il programma o il computer si bloccano, l'audio non va
perso e al riavvio si può recuperare. Quando si ferma, le tracce vengono
livellate, unite e salvate in un unico MP3 (o FLAC se l'MP3 non è disponibile).

L'audio del computer («loopback») funziona su Windows (WASAPI) e su Linux
(PulseAudio/PipeWire). Su macOS serve il dispositivo virtuale gratuito BlackHole:
se è installato viene usato in automatico (vedi docs/guida/Guida-Mac.pdf).
"""
from __future__ import annotations

import datetime
import logging
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

from .percorsi import SISTEMA

SR = 16000          # 16 kHz mono: il formato che usa la trascrizione
BLOCCO = SR // 10   # si legge un decimo di secondo alla volta
SORGENTI = {"mic": "Microfono", "sis": "Audio del computer"}
log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Dispositivi
# ---------------------------------------------------------------------------
def _com_init() -> None:
    """Su Windows ogni thread che usa l'audio deve inizializzare COM."""
    if SISTEMA == "windows":
        try:
            import ctypes
            ctypes.windll.ole32.CoInitializeEx(None, 0)
        except Exception:
            pass


def elenco_microfoni() -> list[str]:
    """Nomi dei microfoni veri (senza i loopback), per il menu a tendina."""
    import soundcard as sc
    try:
        return [m.name for m in sc.all_microphones(include_loopback=False)]
    except Exception as e:
        log.warning("elenco microfoni: %r", e)
        return []


def _blackhole():
    """Su macOS l'audio del computer si registra tramite BlackHole (dispositivo virtuale)."""
    import soundcard as sc
    try:
        return next((m for m in sc.all_microphones() if "blackhole" in m.name.lower()), None)
    except Exception:
        return None


def audio_computer_disponibile() -> bool:
    return SISTEMA in ("windows", "linux") or _blackhole() is not None


def _microfono(nome: str):
    import soundcard as sc
    if nome:
        for m in sc.all_microphones(include_loopback=False):
            if m.name == nome:
                return m
        log.warning("microfono «%s» non trovato, uso quello predefinito", nome)
    return sc.default_microphone()


def _loopback():
    """Il «microfono» che ascolta l'uscita audio predefinita."""
    import soundcard as sc
    if SISTEMA == "mac":
        bh = _blackhole()
        if bh is None:
            raise RuntimeError("BlackHole non è installato (vedi la guida per Mac)")
        return bh
    casse = sc.default_speaker()
    loop = [m for m in sc.all_microphones(include_loopback=True) if m.isloopback]
    for m in loop:  # su Linux l'id è «<uscita>.monitor», su Windows il nome coincide
        if casse.id in m.id or casse.name in m.name:
            return m
    if loop:
        return loop[0]
    raise RuntimeError("non trovo l'audio del computer da registrare")


class SvegliaAttiva:
    """Impedisce al computer di andare in sospensione mentre si registra."""

    def __init__(self) -> None:
        self._proc = None

    def __enter__(self):
        try:
            if SISTEMA == "windows":
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)
            elif SISTEMA == "mac":
                self._proc = subprocess.Popen(["caffeinate", "-i"])
            else:
                self._proc = subprocess.Popen(
                    ["systemd-inhibit", "--what=sleep:idle", "--who=Registra e trascrivi",
                     "--why=Registrazione in corso", "sleep", "infinity"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:  # non indispensabile: si registra comunque
            log.info("blocco della sospensione non disponibile: %r", e)
        return self

    def __exit__(self, *_):
        if SISTEMA == "windows":
            try:
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
            except Exception:
                pass
        if self._proc:
            self._proc.terminate()


# ---------------------------------------------------------------------------
# Registrazione
# ---------------------------------------------------------------------------
class Registratore:
    """Registra ogni sorgente nel proprio thread, scrivendo subito su un file WAV."""

    def __init__(self, sorgenti: list[str], cartella_tracce: Path, microfono: str = "") -> None:
        import soundcard  # noqa: F401  (va importato nel thread principale)
        cartella_tracce.mkdir(parents=True, exist_ok=True)
        self.sorgenti = sorgenti
        self.microfono = microfono
        self.nome = datetime.datetime.now().strftime("riunione_%Y-%m-%d_%H-%M-%S")
        self.file = {s: cartella_tracce / f"{self.nome}_{s}.wav" for s in sorgenti}
        self.livello = {s: 0.0 for s in sorgenti}  # volume istantaneo, per le barre
        self.attivo = False
        self.errore: str | None = None
        self._thread: list[threading.Thread] = []
        self._sveglia = SvegliaAttiva()

    def avvia(self) -> None:
        self.attivo = True
        self._sveglia.__enter__()
        for s in self.sorgenti:
            t = threading.Thread(target=self._registra, args=(s,), daemon=True)
            t.start()
            self._thread.append(t)
        if "sis" in self.sorgenti and SISTEMA == "windows":
            threading.Thread(target=self._silenzio, daemon=True).start()

    def ferma(self) -> None:
        self.attivo = False
        for t in self._thread:
            t.join(timeout=5)
        self._sveglia.__exit__()

    def _silenzio(self) -> None:
        """Su Windows il loopback non dà audio finché nulla suona: si «suona» silenzio."""
        _com_init()
        import soundcard as sc
        try:
            with sc.default_speaker().player(samplerate=SR, channels=1) as p:
                zeri = np.zeros((BLOCCO, 1), dtype=np.float32)
                while self.attivo:
                    p.play(zeri)
        except Exception as e:
            log.warning("silenzio: %r", e)

    def _registra(self, s: str) -> None:
        _com_init()
        import soundfile as sf
        try:
            dev = _microfono(self.microfono) if s == "mic" else _loopback()
            log.info("%s: %s", s, dev.name)
            with sf.SoundFile(self.file[s], "w", SR, 1, "PCM_16") as f, \
                    dev.recorder(samplerate=SR, channels=1) as rec:
                ultimo_flush = time.time()
                while self.attivo:
                    x = rec.record(numframes=BLOCCO)[:, 0]
                    f.write(x)
                    self.livello[s] = float(np.sqrt(np.mean(x * x))) if len(x) else 0.0
                    if time.time() - ultimo_flush > 10:  # scrive davvero su disco ogni 10 s
                        f.flush()
                        ultimo_flush = time.time()
        except Exception as e:
            log.exception("registrazione %s", s)
            self.errore = f"{SORGENTI[s]}: {e}"
            self.attivo = False


# ---------------------------------------------------------------------------
# Unione delle tracce
# ---------------------------------------------------------------------------
def _guadagno(path: Path) -> float | None:
    """Quanto amplificare una traccia per portarla a un livello comune (None se è muta)."""
    import soundfile as sf
    campioni = []
    with sf.SoundFile(path) as f:
        for blocco in f.blocks(blocksize=SR * 30, dtype="float32"):
            campioni.append(np.abs(blocco[::8]))
    if not campioni:
        return None
    livello = float(np.percentile(np.concatenate(campioni), 99.5))
    if livello < 3e-4:  # praticamente silenzio
        return None
    return min(0.3 / livello, 30.0)


def _limita(x: np.ndarray) -> np.ndarray:
    """Limitatore morbido: lascia intatto sotto 0,7 e arrotonda i picchi (niente distorsione)."""
    a = np.abs(x)
    sopra = a > 0.7
    x = x.copy()
    x[sopra] = np.sign(x[sopra]) * (0.7 + 0.3 * np.tanh((a[sopra] - 0.7) / 0.3))
    return x


def unisci_e_salva(tracce: dict[str, Path], cartella: Path, nome: str) -> tuple[Path | None, list[str]]:
    """Unisce le tracce in un unico file. Restituisce (file salvato, sorgenti rimaste mute)."""
    import soundfile as sf
    tracce = {s: p for s, p in tracce.items() if p.exists() and p.stat().st_size > 1000}
    if not tracce:
        return None, []
    guad = {s: _guadagno(p) for s, p in tracce.items()}
    mute = [s for s, g in guad.items() if g is None]
    usate = {s: p for s, p in tracce.items() if guad[s] is not None} or tracce
    durata = max(sf.info(str(p)).frames for p in usate.values())
    if durata < SR:  # meno di un secondo: non vale la pena salvarla
        return None, mute
    for formato, est in (("MP3", ".mp3"), ("FLAC", ".flac")):
        dest = cartella / (nome + est)
        file_in = {s: sf.SoundFile(p) for s, p in usate.items()}
        try:
            with sf.SoundFile(dest, "w", SR, 1, format=formato) as out:
                for inizio in range(0, durata, SR * 30):  # 30 secondi alla volta: poca memoria
                    n = min(SR * 30, durata - inizio)
                    mix = np.zeros(n, dtype=np.float32)
                    for s, f in file_in.items():
                        x = f.read(n, dtype="float32")
                        mix[:len(x)] += x * (guad[s] or 1.0)
                    out.write(_limita(mix))
            return dest, mute
        except Exception as e:  # libsndfile senza MP3: si ripiega su FLAC
            log.warning("salvataggio %s: %r", formato, e)
            dest.unlink(missing_ok=True)
            if formato == "FLAC":
                raise
        finally:
            for f in file_in.values():
                f.close()
    return None, mute


def tracce_da_recuperare(cartella_tracce: Path) -> dict[str, dict[str, Path]]:
    """Registrazioni interrotte (programma chiuso male): {nome: {sorgente: wav}}."""
    gruppi: dict[str, dict[str, Path]] = {}
    for p in cartella_tracce.glob("*_*.wav"):
        base, _, s = p.stem.rpartition("_")
        if s in SORGENTI and base:
            gruppi.setdefault(base, {})[s] = p
    return dict(sorted(gruppi.items()))
