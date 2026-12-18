"""Salvataggio della trascrizione in Markdown (testo semplice) e HTML (da leggere e stampare).

L'HTML si apre nel browser: si possono dare i nomi alle voci (si aggiornano in
tutto il testo), copiare tutto e stampare. Funziona anche senza internet.
Il JSON conserva i dati strutturati: serve per i nomi delle voci e per il verbale.
"""
from __future__ import annotations

import datetime
import html
import json
from pathlib import Path
from typing import NamedTuple


class Blocco(NamedTuple):
    inizio: float      # secondi
    fine: float
    voce: int | None   # numero interno della voce (None = sconosciuta)
    testo: str


# Colori delle voci: leggibili sia su sfondo chiaro sia su sfondo scuro
COLORI = ["#2b7bd6", "#e07020", "#2f9a48", "#8a4fc4", "#d0353b", "#b08a00", "#8a5a36", "#5f6b7a"]
SEGNI = ["🔵", "🟠", "🟢", "🟣", "🔴", "🟡", "🟤", "⚫"]


def _ts(sec: float) -> str:
    sec = int(sec)
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _durata_voce(sec: float) -> str:
    return "meno di 1 min" if sec < 60 else f"circa {round(sec / 60)} min"


def _percorso_libero(cartella: Path, base: str) -> Path:
    """«nome - trascrizione.md», oppure «(2)», «(3)»…: non sovrascrive mai."""
    out, n = cartella / f"{base} - trascrizione.md", 2
    while out.exists() or out.with_suffix(".html").exists():
        out, n = cartella / f"{base} - trascrizione ({n}).md", n + 1
    return out


def salva_trascrizione(audio: Path, durata: float, blocchi: list[Blocco],
                       dettagli: dict[str, str]) -> tuple[Path, Path]:
    """Salva la trascrizione in tre file accanto all'audio: .md, .html e .json
    (il .json contiene i dati strutturati, usati per i nomi delle voci e per il verbale)."""
    # Le voci si numerano 1, 2, 3… nell'ordine in cui parlano la prima volta
    numero: dict[int, int] = {}
    for b in blocchi:
        if b.voce is not None:
            numero.setdefault(b.voce, len(numero) + 1)
    dati = {
        "versione": 1,
        "titolo": audio.stem,
        "info": {"File": audio.name, "Durata": _ts(durata),
                 "Trascritto il": f"{datetime.datetime.now():%d/%m/%Y %H:%M}", **dettagli},
        "durata": durata,
        "nomi": {},  # {"1": "Anna", …}: si riempie con rinomina()
        "blocchi": [{"inizio": round(b.inizio, 2), "fine": round(b.fine, 2),
                     "voce": numero.get(b.voce) if b.voce is not None else None, "testo": b.testo}
                    for b in blocchi],
    }
    md = _percorso_libero(audio.parent, audio.stem)
    scrivi(md, dati)
    return md, md.with_suffix(".html")


def carica(trascrizione: Path) -> dict:
    """I dati strutturati di una trascrizione (dal .json accanto al .md o all'.html)."""
    return json.loads(Path(trascrizione).with_suffix(".json").read_text(encoding="utf-8"))


def rinomina(trascrizione: Path, nomi: dict[int, str]) -> None:
    """Dà un nome alle voci e riscrive .md, .html e .json con i nomi al posto di «Voce N»."""
    dati = carica(trascrizione)
    dati["nomi"] = {str(k): v.strip() for k, v in nomi.items() if v and v.strip()}
    scrivi(Path(trascrizione).with_suffix(".md"), dati)


def etichetta(dati: dict, voce: int | None) -> str:
    return "" if voce is None else dati["nomi"].get(str(voce)) or f"Voce {voce}"


def _scrivi_sicuro(p: Path, testo: str) -> None:
    tmp = p.with_name(p.name + ".parziale")
    tmp.write_text(testo, encoding="utf-8")
    tmp.replace(p)


def scrivi(md: Path, dati: dict) -> None:
    """Scrive i tre file della trascrizione a partire dai dati strutturati."""
    blocchi = dati["blocchi"]
    tempo: dict[int, float] = {}
    for b in blocchi:
        if b["voce"] is not None:
            tempo[b["voce"]] = tempo.get(b["voce"], 0) + (b["fine"] - b["inizio"])
    voci = sorted(tempo)
    info = dati["info"]

    def stile(v: int) -> tuple[str, str]:
        return SEGNI[(v - 1) % len(SEGNI)], COLORI[(v - 1) % len(COLORI)]

    # --- Markdown -------------------------------------------------------
    righe = [f"# Trascrizione: {dati['titolo']}", ""]
    righe += [f"- **{k}:** {v}" for k, v in info.items()]
    righe += ["- **Nota:** trascrizione automatica, da verificare nei punti importanti", ""]
    if voci:
        righe += ["## Voci", ""]
        for v in voci:
            righe.append(f"- {stile(v)[0]} **{etichetta(dati, v)}** · parla per {_durata_voce(tempo[v])}")
        if not dati["nomi"]:
            righe += ["", "> Per dare un nome alle voci usa «Nomi delle voci» nel programma, oppure cerca "
                          "e sostituisci «Voce 1» con il nome della persona, e così via."]
        righe.append("")
    righe += ["---", ""]
    for b in blocchi:
        if b["voce"] is None:
            righe += [f"`{_ts(b['inizio'])}`  ", b["testo"], ""]
        else:
            righe += [f"{stile(b['voce'])[0]} **{etichetta(dati, b['voce'])}** · `{_ts(b['inizio'])}`  ",
                      b["testo"], ""]
    _scrivi_sicuro(md, "\n".join(righe))

    # --- HTML -----------------------------------------------------------
    e = html.escape
    voci_html = "".join(
        f'<li style="--c:{stile(v)[1]}"><span class="pallino"></span>'
        f'<input data-voce="{v}" value="{e(etichetta(dati, v))}" aria-label="Nome della voce {v}">'
        f'<span class="tempo">parla per {e(_durata_voce(tempo[v]))}</span></li>'
        for v in voci)
    corpo = []
    for b in blocchi:
        if b["voce"] is None:
            chi, colore = "", "var(--testo)"
        else:
            colore = stile(b["voce"])[1]
            chi = f'<span class="chi" data-voce="{b["voce"]}">{e(etichetta(dati, b["voce"]))}</span>'
        corpo.append(f'<p class="blocco" style="--c:{colore}">{chi}<span class="ora">{_ts(b["inizio"])}</span>'
                     f'<span class="testo">{e(b["testo"])}</span></p>')
    dati_html = "".join(f"<dt>{e(k)}</dt><dd>{e(str(v))}</dd>" for k, v in info.items())
    sezione_voci = (f'<section class="voci"><h2>Voci</h2><ul>{voci_html}</ul>'
                    '<p class="aiuto">Scrivi i nomi qui sopra: si aggiornano in tutto il testo.</p></section>'
                    if voci else "")
    _scrivi_sicuro(md.with_suffix(".html"), _MODELLO_HTML.format(
        titolo=e(dati["titolo"]), dati=dati_html, voci=sezione_voci, corpo="\n".join(corpo)))
    _scrivi_sicuro(md.with_suffix(".json"), json.dumps(dati, ensure_ascii=False, indent=1))


_MODELLO_HTML = """<!doctype html>
<html lang="it">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Trascrizione: {titolo}</title>
<style>
:root{{--sfondo:#fafaf8;--carta:#fff;--testo:#1f2328;--tenue:#6a737d;--bordo:#e3e3e0;color-scheme:light dark}}
@media (prefers-color-scheme:dark){{:root{{--sfondo:#16181c;--carta:#1e2126;--testo:#e6e6e6;--tenue:#9aa3ad;--bordo:#30343b}}}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--sfondo);color:var(--testo);
font:17px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}}
main{{max-width:46rem;margin:0 auto;padding:2rem 1.2rem 4rem}}
h1{{font-size:1.6rem;line-height:1.25;margin:0 0 1rem;overflow-wrap:anywhere}}
h2{{font-size:1rem;text-transform:uppercase;letter-spacing:.06em;color:var(--tenue);margin:0 0 .6rem}}
dl{{display:grid;grid-template-columns:max-content 1fr;gap:.2rem 1rem;margin:0 0 1.5rem;
font-size:.9rem;color:var(--tenue)}}
dt{{font-weight:600}} dd{{margin:0;overflow-wrap:anywhere}}
.barra{{display:flex;gap:.5rem;flex-wrap:wrap;margin:0 0 1.5rem}}
button{{font:inherit;font-size:.9rem;padding:.45rem .9rem;border-radius:8px;border:1px solid var(--bordo);
background:var(--carta);color:var(--testo);cursor:pointer}}
button:hover{{border-color:var(--tenue)}}
.voci{{background:var(--carta);border:1px solid var(--bordo);border-radius:12px;padding:1rem 1.2rem;margin:0 0 2rem}}
.voci ul{{list-style:none;margin:0;padding:0;display:grid;gap:.4rem}}
.voci li{{display:flex;align-items:center;gap:.6rem;flex-wrap:wrap}}
.pallino{{width:.8rem;height:.8rem;border-radius:50%;background:var(--c);flex:none}}
.voci input{{font:inherit;font-weight:600;color:var(--c);background:transparent;border:1px solid transparent;
border-bottom-color:var(--bordo);padding:.1rem .3rem;width:14rem;max-width:60vw}}
.voci input:focus{{outline:none;border-color:var(--c);border-radius:6px}}
.tempo,.aiuto{{color:var(--tenue);font-size:.85rem}} .aiuto{{margin:.8rem 0 0}}
.blocco{{margin:0 0 1.1rem;padding-left:.9rem;border-left:3px solid var(--c)}}
.chi{{font-weight:700;color:var(--c);margin-right:.5rem}}
.ora{{color:var(--tenue);font:.8rem ui-monospace,Consolas,monospace}}
.testo{{display:block}}
@media print{{body{{background:#fff;color:#000}} .barra,.aiuto{{display:none}}
.voci input{{border:none}} main{{padding:0}}}}
</style>
</head>
<body>
<main>
<h1>Trascrizione: {titolo}</h1>
<dl>{dati}<dt>Nota</dt><dd>trascrizione automatica, da verificare nei punti importanti</dd></dl>
<div class="barra">
<button id="copia" type="button">Copia tutto il testo</button>
<button onclick="print()" type="button">Stampa o salva in PDF</button>
</div>
{voci}
<article id="testo">
{corpo}
</article>
</main>
<script>
// Nomi delle voci: si aggiornano in tutto il testo e restano salvati in questo browser
const chiave = "nomi:" + location.pathname;
let nomi = {{}};
try {{ nomi = JSON.parse(localStorage.getItem(chiave) || "{{}}"); }} catch (e) {{}}  // file locali: può essere vietato
function aggiorna(n, nome) {{
  document.querySelectorAll('.chi[data-voce="' + n + '"]').forEach(el => el.textContent = nome || "Voce " + n);
}}
document.querySelectorAll(".voci input").forEach(inp => {{
  const n = inp.dataset.voce;
  if (nomi[n]) {{ inp.value = nomi[n]; aggiorna(n, nomi[n]); }}
  inp.addEventListener("input", () => {{
    nomi[n] = inp.value.trim(); aggiorna(n, nomi[n]);
    try {{ localStorage.setItem(chiave, JSON.stringify(nomi)); }} catch (e) {{}}
  }});
}});
// Copia come testo semplice: «Nome (mm:ss): testo»
document.getElementById("copia").addEventListener("click", async ev => {{
  const righe = [...document.querySelectorAll(".blocco")].map(b => {{
    const chi = b.querySelector(".chi");
    return (chi ? chi.textContent + " " : "") + "(" + b.querySelector(".ora").textContent + "): "
      + b.querySelector(".testo").textContent;
  }});
  try {{ await navigator.clipboard.writeText(righe.join("\\n\\n")); ev.target.textContent = "Copiato ✓"; }}
  catch (e) {{ ev.target.textContent = "Copia non riuscita"; }}
  setTimeout(() => ev.target.textContent = "Copia tutto il testo", 2000);
}});
</script>
</body>
</html>
"""
