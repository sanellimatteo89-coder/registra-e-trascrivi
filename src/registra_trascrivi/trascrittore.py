"""Trascrizione di un file audio con riconoscimento di chi parla.

Passaggi:
1. decodifica dell'audio (qualsiasi formato) in mono a 16 kHz;
2. «chi parla quando» (diarization) con sherpa-onnx;
3. trascrizione con Whisper (faster-whisper), con i tempi di ogni parola;
4. ogni parola va alla voce che parlava in quel momento; le parole vengono
   raggruppate in paragrafi e salvate in Markdown e HTML accanto all'audio.

Tutto gira in locale sulla CPU. I modelli si scaricano solo la prima volta.
"""
from __future__ import annotations

import os
import tarfile
import time
import urllib.request
from pathlib import Path
from typing import Callable

import numpy as np

from .audio import SR, carica_audio
from .esporta import Blocco, salva_trascrizione
from .percorsi import cartella_dati, carica_impostazioni, file_glossario

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")  # avviso innocuo su Windows

# Modelli per le voci (progetto sherpa-onnx)
_REL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
URL_SEGMENTAZIONE = _REL + "speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2"
MODELLI_VOCI = {
    "3dspeaker": _REL + "speaker-recongition-models/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx",
    "titanet": _REL + "speaker-recongition-models/nemo_en_titanet_large.onnx",
    "wespeaker": _REL + "speaker-recongition-models/wespeaker_en_voxceleb_resnet34.onnx",
}
SOGLIA = 0.5        # in automatico: più alta = meno voci, più bassa = più voci
MIN_SEC_VOCE = 20   # in automatico, le voci che parlano meno di così vengono unite alla più simile

# Frase già punteggiata: Whisper tende a imitarne lo stile e rimette la punteggiatura
PROMPT = {
    "it": "Buongiorno a tutti. Iniziamo la riunione: oggi parliamo di vari punti, uno alla volta, "
          "e poi decidiamo insieme.",
    "en": "Good morning, everyone. Let's start the meeting: today we'll go through a few points, "
          "one at a time, and then decide together.",
}

# Avanzamento: avanza(fase, percentuale_totale, messaggio)
Avanza = Callable[[str, float, str], None]


def _avanza_stampa(fase: str, pct: float, msg: str) -> None:
    print(f"[{pct:3.0f}%] {msg}", flush=True)


def ts(sec: float) -> str:
    """Secondi → «mm:ss» oppure «h:mm:ss»."""
    sec = int(sec)
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


# ---------------------------------------------------------------------------
# Modelli
# ---------------------------------------------------------------------------
def cartella_modelli() -> Path:
    p = cartella_dati() / "modelli"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _scarica(url: str, dest: Path, avanza: Avanza, pct: float) -> None:
    if dest.exists():
        return
    avanza("modelli", pct, f"Scarico {dest.name} (solo la prima volta)…")
    tmp = dest.with_name(dest.name + ".tmp")
    urllib.request.urlretrieve(url, tmp)
    tmp.replace(dest)


def modelli_voci(nome: str, avanza: Avanza = _avanza_stampa, pct: float = 0) -> tuple[Path, Path]:
    """Scarica (se serve) i modelli per le voci; restituisce (segmentazione, impronte)."""
    cartella = cartella_modelli()
    seg = cartella / "sherpa-onnx-pyannote-segmentation-3-0" / "model.onnx"
    if not seg.exists():
        arch = cartella / "segmentazione.tar.bz2"
        _scarica(URL_SEGMENTAZIONE, arch, avanza, pct)
        with tarfile.open(arch) as t:
            t.extractall(cartella, filter="data")
        arch.unlink()
    url = MODELLI_VOCI.get(nome, MODELLI_VOCI["3dspeaker"])
    emb = cartella / url.rsplit("/", 1)[1]
    _scarica(url, emb, avanza, pct)
    return seg, emb


def modello_whisper(imp: dict):
    from faster_whisper import WhisperModel
    dispositivo = imp.get("dispositivo", "cpu")
    # download_root: tutti i modelli in un'unica cartella, facile da cancellare
    return WhisperModel(imp["modello_whisper"], device=dispositivo,
                        compute_type="int8" if dispositivo == "cpu" else "default",
                        download_root=str(cartella_modelli() / "whisper"))


def prepara(imp: dict | None = None) -> None:
    """Scarica subito tutti i modelli (circa 1,7 GB), così la prima trascrizione non aspetta."""
    imp = imp or carica_impostazioni()
    print("Scarico i modelli (circa 1,7 GB, solo la prima volta)…", flush=True)
    modelli_voci(imp["modello_voci"])
    modello_whisper(imp)
    print("Modelli pronti.", flush=True)


# ---------------------------------------------------------------------------
# Chi parla quando
# ---------------------------------------------------------------------------
Turno = tuple[float, float, int]  # (inizio, fine, voce)


def chi_parla(audio: np.ndarray, n_voci: int, nome_modello: str,
              avanza: Avanza, da: float, a: float) -> list[Turno] | None:
    """Turni di parola [(inizio, fine, voce)], oppure None se il riconoscimento non riesce
    (in quel caso la trascrizione va avanti senza distinguere le voci)."""
    try:
        import sherpa_onnx
        seg, emb = modelli_voci(nome_modello, avanza, da)
        thread = os.cpu_count() or 2
        config = sherpa_onnx.OfflineSpeakerDiarizationConfig(
            segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
                pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(seg)),
                num_threads=thread),
            embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(emb), num_threads=thread),
            clustering=sherpa_onnx.FastClusteringConfig(
                num_clusters=n_voci if n_voci > 0 else -1, threshold=SOGLIA),
            min_duration_on=0.3, min_duration_off=0.5)
        if not config.validate():
            raise RuntimeError("configurazione non valida")
        sd = sherpa_onnx.OfflineSpeakerDiarization(config)

        def callback(fatti: int, totali: int) -> int:
            avanza("voci", da + (a - da) * fatti / max(totali, 1), "Riconosco le voci…")
            return 0

        res = sd.process(audio, callback=callback).sort_by_start_time()
        turni = [(r.start, r.end, r.speaker) for r in res]
        if n_voci <= 0:
            try:
                turni = _unisci_voci_minori(audio, turni, emb)
            except Exception as e:  # non grave: si tengono le voci come sono
                avanza("voci", a, f"Unione delle voci minori non riuscita ({e}).")
        return turni
    except Exception as e:
        avanza("voci", a, f"Riconoscimento delle voci non riuscito ({e}): trascrivo senza voci.")
        return None


def _unisci_voci_minori(audio: np.ndarray, turni: list[Turno], emb_path: Path) -> list[Turno]:
    """Le «voci» che parlano pochissimo sono quasi sempre errori: le unisce alla voce
    principale più simile (impronta vocale), o in mancanza alla più vicina nel tempo."""
    import sherpa_onnx
    durata: dict[int, float] = {}
    for a, b, v in turni:
        durata[v] = durata.get(v, 0) + (b - a)
    grandi = [v for v, d in durata.items() if d >= MIN_SEC_VOCE]
    piccole = [v for v, d in durata.items() if d < MIN_SEC_VOCE]
    if not piccole or not grandi:
        return turni

    ext = sherpa_onnx.SpeakerEmbeddingExtractor(sherpa_onnx.SpeakerEmbeddingExtractorConfig(
        model=str(emb_path), num_threads=os.cpu_count() or 2))

    def impronta(v: int, max_sec: float = 60) -> np.ndarray | None:
        """Impronta vocale media dai turni più lunghi della voce (al massimo 60 s)."""
        pezzi, tot = [], 0.0
        for a, b, _ in sorted((t for t in turni if t[2] == v), key=lambda t: t[0] - t[1]):
            pezzi.append(audio[int(a * SR):int(b * SR)])
            tot += b - a
            if tot >= max_sec:
                break
        s = ext.create_stream()
        s.accept_waveform(SR, np.ascontiguousarray(np.concatenate(pezzi), dtype=np.float32))
        s.input_finished()
        if not ext.is_ready(s):
            return None
        e = np.array(ext.compute(s), dtype=np.float32)
        n = np.linalg.norm(e)
        return e / n if n else None

    imp = {v: e for v in grandi if (e := impronta(v)) is not None}
    turni_grandi = [t for t in turni if durata[t[2]] >= MIN_SEC_VOCE]
    mappa = {}
    for v in piccole:
        e = impronta(v)
        mappa[v] = max(imp, key=lambda g: float(e @ imp[g])) if (e is not None and imp) else None
    nuovi = []
    for a, b, v in turni:
        if v in mappa:
            nv = mappa[v]
            if nv is None:
                c = (a + b) / 2
                nv = min(turni_grandi, key=lambda t: min(abs(t[0] - c), abs(t[1] - c)))[2]
            v = nv
        nuovi.append((a, b, v))
    return nuovi


def voce_di(inizio: float, fine: float, turni: list[Turno] | None) -> int | None:
    """La voce che si sovrappone di più all'intervallo [inizio, fine]."""
    if not turni:
        return None
    sovr: dict[int, float] = {}
    for a, b, v in turni:
        if b <= inizio:
            continue
        if a >= fine:
            break  # i turni sono in ordine di tempo
        sovr[v] = sovr.get(v, 0) + min(b, fine) - max(a, inizio)
    if sovr:
        return max(sovr, key=sovr.get)
    centro = (inizio + fine) / 2  # nessuna sovrapposizione: il turno più vicino
    return min(turni, key=lambda t: min(abs(t[0] - centro), abs(t[1] - centro)))[2]


# ---------------------------------------------------------------------------
# Testo
# ---------------------------------------------------------------------------
Riga = tuple[float, float, "int | None", str]  # (inizio, fine, voce, testo)


def carica_glossario(cartella_audio: Path) -> tuple[list[Path], list[str]]:
    """Unisce il glossario generale e un eventuale glossario.txt accanto all'audio."""
    usati, voci = [], []
    for p in (cartella_audio / "glossario.txt", file_glossario()):
        if p.exists():
            righe = [r.strip() for r in p.read_text(encoding="utf-8").splitlines()]
            nuove = [r for r in righe if r and not r.startswith("#") and r not in voci]
            if nuove:
                usati.append(p)
                voci += nuove
    return usati, voci


def _liscia(righe: list[Riga]) -> list[Riga]:
    """Se una o due parole finiscono a un'altra voce in mezzo allo stesso discorso,
    le riattacca a chi stava parlando (errore tipico ai cambi di turno)."""
    out: list[Riga] = []
    for r in righe:
        out.append(r)
        if len(out) >= 3:
            p, m, n = out[-3], out[-2], out[-1]
            if p[2] == n[2] != m[2] and len(m[3].split()) <= 2:
                out[-3:] = [(p[0], n[1], p[2], f"{p[3]} {m[3]} {n[3]}")]
    return out


def _paragrafi(righe: list[Riga]) -> list[Blocco]:
    """Raggruppa le righe in paragrafi: stessa voce, pause brevi, al massimo 90 secondi."""
    blocchi: list[Blocco] = []
    corrente: list[Riga] = []
    for r in righe:
        if corrente and (r[2] != corrente[-1][2] or r[0] - corrente[0][0] > 90
                         or r[0] - corrente[-1][1] > 3):
            blocchi.append(Blocco(corrente[0][0], corrente[-1][1], corrente[0][2], " ".join(x[3] for x in corrente)))
            corrente = []
        corrente.append(r)
    if corrente:
        blocchi.append(Blocco(corrente[0][0], corrente[-1][1], corrente[0][2], " ".join(x[3] for x in corrente)))
    return blocchi


def trascrivi(percorso: Path | str, n_voci: int = 0, lingua: str | None = None,
              imp: dict | None = None, avanza: Avanza = _avanza_stampa) -> tuple[Path, Path]:
    """Trascrive un file audio. Restituisce i percorsi della trascrizione (.md, .html)."""
    imp = imp or carica_impostazioni()
    lingua = imp["lingua"] if lingua is None else lingua
    percorso = Path(percorso).resolve()
    t0 = time.time()

    avanza("audio", 0, f"Leggo {percorso.name}…")
    audio = carica_audio(percorso)
    durata = len(audio) / SR
    avanza("audio", 2, f"Durata: {ts(durata)}")

    turni = chi_parla(audio, n_voci, imp["modello_voci"], avanza, 2, 30)

    avanza("modello", 30, "Carico il modello di trascrizione…")
    modello = modello_whisper(imp)
    glossari, glossario = carica_glossario(percorso.parent)
    prompt = PROMPT.get(lingua, "")
    if glossario:
        prompt += " " + ", ".join(glossario) + "."
    segmenti, info = modello.transcribe(
        audio, language=lingua or None, vad_filter=True, word_timestamps=True,
        initial_prompt=prompt[-800:].strip() or None)  # Whisper usa solo una parte del prompt

    righe: list[Riga] = []
    for s in segmenti:
        testo = s.text.strip()
        if not testo:
            continue
        parole = [w for w in (s.words or []) if w.word.strip()]
        if turni and parole:
            # voce assegnata parola per parola: i cambi di turno cadono nel punto giusto
            for w in parole:
                v = voce_di(w.start, w.end, turni)
                t = w.word.strip()
                if righe and righe[-1][2] == v and w.start - righe[-1][1] <= 3:
                    a, _, _, prec = righe[-1]
                    # Whisper mette uno spazio davanti alle parole nuove: senza spazio
                    # è il seguito della stessa parola («c'» + «è» → «c'è»)
                    sep = " " if w.word[:1].isspace() else ""
                    righe[-1] = (a, w.end, v, f"{prec}{sep}{t}")
                else:
                    righe.append((w.start, w.end, v, t))
        else:
            righe.append((s.start, s.end, voce_di(s.start, s.end, turni), testo))
        pct = 33 + 66 * min(1.0, s.end / durata) if durata else 99
        avanza("testo", pct, f"[{ts(s.start)}] {testo}")

    avanza("salvo", 99, "Salvo la trascrizione…")
    md, html = salva_trascrizione(
        percorso, durata, _paragrafi(_liscia(righe)),
        dettagli={
            "Lingua": lingua or f"automatica ({info.language})",
            "Voci": (f"indicate: {n_voci}" if n_voci > 0 else "automatico")
                    + ("" if turni is not None else " (riconoscimento non riuscito)"),
            "Glossario": ", ".join(p.name for p in glossari) or "nessuno",
        })
    minuti = round((time.time() - t0) / 60)
    avanza("fatto", 100, "Fatto in " + ("meno di un minuto." if minuti < 1 else
                                         "1 minuto." if minuti == 1 else f"{minuti} minuti."))
    return md, html
