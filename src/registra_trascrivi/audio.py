"""Lettura dei file audio e video, senza bisogno di installare ffmpeg."""
from __future__ import annotations

from pathlib import Path

import numpy as np

SR = 16000  # Whisper e i modelli delle voci lavorano a 16 kHz mono

ESTENSIONI = ("*.mp3 *.wav *.m4a *.ogg *.opus *.flac *.aac *.wma *.webm *.mp4 *.mkv *.mov")


def carica_audio(percorso: Path | str) -> np.ndarray:
    """Legge mp3, wav, m4a, ogg, flac, mp4… con PyAV (che include ffmpeg) e restituisce
    l'audio mono a 16 kHz in float32. Non usa decode_audio di faster-whisper, che con
    PyAV 19 si rompe."""
    import av
    res = av.AudioResampler(format="s16", layout="mono", rate=SR)
    pezzi = []
    with av.open(str(percorso)) as c:
        if not c.streams.audio:
            raise RuntimeError("il file non contiene audio")
        for frame in c.decode(c.streams.audio[0]):
            for f in res.resample(frame):
                pezzi.append(f.to_ndarray().reshape(-1))
        for f in res.resample(None):  # svuota il ricampionatore
            pezzi.append(f.to_ndarray().reshape(-1))
    if not pezzi:
        raise RuntimeError("il file non contiene audio leggibile")
    return np.concatenate(pezzi).astype(np.float32) / 32768.0
