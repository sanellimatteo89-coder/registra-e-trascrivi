"""Bozza di verbale dalla trascrizione, con un modello di intelligenza artificiale locale.

Tre passaggi, pensati per modelli piccoli e riunioni lunghe:
1. SCHEMA: dal verbale d'esempio dell'utente si ricava una volta sola uno schema
   (struttura e formule fisse, con segnaposto al posto dei dati). Viene salvato e
   si può correggere a mano. Senza esempio si usa uno schema generico.
2. APPUNTI: la trascrizione viene divisa in parti di circa un quarto d'ora; da
   ognuna si estraggono argomenti, decisioni, compiti e dati, con il minuto.
3. VERBALE: lo schema viene compilato usando solo gli appunti e le informazioni
   date dall'utente. Ciò che manca diventa [da completare].

Il risultato è una bozza da rileggere: accanto a decisioni e votazioni c'è il
minuto della registrazione, per controllare.
"""
from __future__ import annotations

import hashlib
import re
import time
from pathlib import Path
from typing import Callable

from . import documenti
from .formati import FORMATI, salva as salva_formati
from .esporta import carica, etichetta
from .motore import Motore
from .percorsi import cartella_config, carica_impostazioni
from .computer import CATALOGO, consiglia, modello_per_id

Avanza = Callable[[str, float, str], None]
PAROLE_PER_PARTE = 1800   # circa 12-15 minuti di riunione
LIMITE_APPUNTI = 6000     # parole (circa 8.500 token): oltre, gli appunti vengono condensati

SISTEMA = ("Sei un segretario verbalizzante preciso e scrupoloso. Scrivi in italiano corretto e formale. "
           "Riporti solo fatti presenti nei testi che ti vengono dati: non inventi mai nomi, date, numeri, "
           "esiti di votazioni o decisioni. Se un'informazione manca, scrivi [da completare].")

# Schema predefinito: la forma tipica dei verbali di consigli, commissioni e gruppi di lavoro
# (intestazione con i dati della seduta, ordine del giorno, un resoconto discorsivo per
# ogni punto, chiusura e firme). Senza dati di nessuna riunione reale.
SCHEMA_GENERICO = """# Verbale della riunione di [nome dell'organo o del gruppo] del [data]

**Data:** [data] · **Ora di inizio:** [ora di inizio] · **Modalità:** [in presenza (luogo) oppure telematica (piattaforma)]

**Presiede:** [nome] · **Segretario verbalizzante:** [nome]

**Presenti:** [elenco dei presenti]

**Assenti:** [elenco degli assenti, indicando i giustificati]

**Ordine del giorno**

1. [primo punto]
2. [secondo punto]

La riunione ha inizio alle ore [ora di inizio].

<!-- ripetere per ogni punto -->
## [numero]. [titolo del punto]

[Resoconto in prosa, in terza persona e al presente: chi interviene e che cosa dice, le proposte, le posizioni diverse, le informazioni date.]

**Decisione:** [che cosa si decide, con l'esito dell'eventuale votazione: favorevoli, contrari, astenuti. Se non si decide nulla, togliere questa riga.]
<!-- fine della parte da ripetere -->

La riunione si chiude alle ore [ora di fine].

Il presidente
[nome]

Il segretario verbalizzante
[nome]
"""

PROMPT_SCHEMA = """Qui sotto c'è un VERBALE DI ESEMPIO. Trasformalo in uno SCHEMA riutilizzabile per i verbali futuri dello stesso tipo.

Regole:
1. Ricopia il verbale dall'inizio alla fine NELLO STESSO ORDINE, con gli stessi titoli e le stesse formule fisse (per esempio «si è riunito», «IL CONSIGLIO», «VISTO», «CONSIDERATO», «DELIBERA», «all'unanimità»), fino alla chiusura e alle firme. Non aggiungere titoli o sezioni che nell'esempio non ci sono.
2. Sostituisci OGNI dato specifico di quella riunione con un segnaposto tra parentesi quadre che dice cosa inserire, per esempio [data], [ora di inizio], [elenco numerato dei punti all'ordine del giorno], [tabella dei presenti e degli assenti], [numero del verbale], [numero della delibera], [testo della decisione], [riferimenti normativi citati].
3. IMPORTANTE: i punti all'ordine del giorno NON vanno ricopiati uno per uno. Scrivi UN SOLO punto come modello, con i segnaposto [numero del punto] e [titolo del punto], racchiuso tra la riga <!-- ripetere per ogni punto --> e la riga <!-- fine della parte da ripetere -->. Se nell'esempio alcuni punti hanno una delibera e altri no, nel modello metti la delibera e scrivi prima della delibera [solo se c'è una decisione]. Anche l'elenco dell'ordine del giorno diventa un solo segnaposto: [elenco numerato dei punti all'ordine del giorno].
4. Nello schema non deve restare nessun nome di persona, numero, data o contenuto delle decisioni dell'esempio. I dati fissi dell'ente (nome, indirizzo, contatti dell'intestazione) lasciali come sono.
5. Il testo dell'esempio può avere parole spezzate o lettere mancanti: scrivi le parole corrette.
6. Non togliere le righe delle firme e non aggiungere un titolo come «Schema»: la prima riga dello schema è la prima riga del verbale.
7. Rispondi solo con lo schema in Markdown, senza commenti.

VERBALE DI ESEMPIO:
---
{esempio}
---"""

PROMPT_APPUNTI = """Questa è la trascrizione automatica (può contenere errori di riconoscimento) di una parte di una riunione, dal minuto {da} al minuto {a}. Ogni riga ha il minuto e chi parla.

Estrai APPUNTI fedeli per scrivere il verbale, esattamente in questo formato:

## Argomenti trattati
- [mm:ss] argomento: sintesi di ciò che è stato detto e da chi

## Proposte, votazioni e decisioni
- [mm:ss] cosa è stato proposto o deciso, da chi, esito e numeri dell'eventuale votazione

## Compiti
- chi – cosa – entro quando

## Dati citati
- date, orari, importi, numeri, nomi di documenti, leggi o enti

Regole: riporta solo ciò che è detto davvero, senza interpretazioni; se una sezione è vuota scrivi «- nessuno»; ignora le chiacchiere non legate alla riunione (saluti, problemi tecnici, battute). Non scrivere altro oltre agli appunti.

TRASCRIZIONE:
{testo}"""

PROMPT_CONDENSA = """Questi sono gli appunti di una riunione, presi parte per parte. Riuniscili in un'unica versione più breve, con le stesse quattro sezioni (Argomenti trattati; Proposte, votazioni e decisioni; Compiti; Dati citati). Unisci i doppioni, ma non togliere nessuna decisione, votazione, compito o dato, e mantieni i minuti [mm:ss]. Rispondi solo con gli appunti.

APPUNTI:
{testo}"""

# Le richieste dell'ultimo passaggio iniziano tutte con gli appunti e le informazioni: così
# llama.cpp riusa la parte già letta e ogni richiesta successiva è più rapida.
CONTESTO = """APPUNTI DELLA RIUNIONE (in ordine di tempo; [mm:ss] è il minuto della registrazione):
---
{appunti}
---

INFORMAZIONI DATE DALL'UTENTE (hanno la precedenza sugli appunti):
---
{info}
---

"""

PROMPT_ODG = CONTESTO + """COMPITO: scrivi l'ordine del giorno della riunione.
- Se nelle informazioni date dall'utente c'è l'ordine del giorno, riportalo identico, punto per punto.
- Altrimenti ricavalo dagli argomenti principali degli appunti: da 2 a 7 punti, ognuno con un titolo breve (al massimo 10 parole), raggruppando gli argomenti simili e lasciando fuori saluti, problemi tecnici e chiacchiere. Se ci sono «varie ed eventuali», mettile come ultimo punto.
Rispondi solo con l'elenco numerato, un punto per riga, senza altro testo."""

PROMPT_PUNTO = CONTESTO + """ORDINE DEL GIORNO:
{odg}

COMPITO: compila il modello qui sotto per il punto {n}, «{titolo}», usando solo ciò che negli appunti riguarda questo punto.
Regole:
- Sostituisci ogni segnaposto [tra parentesi quadre] con il contenuto giusto; il numero del punto è {n} e il titolo è «{titolo}».
- Il resoconto è in prosa chiara e scorrevole, in terza persona: chi interviene, che cosa propone o riferisce, le posizioni diverse. Niente ripetizioni, niente elenchi di frasi; al massimo 250 parole.
- Non riportare ciò che appartiene agli altri punti dell'ordine del giorno: ogni argomento va in un solo punto.
- Accanto a ogni decisione o votazione scrivi tra parentesi il minuto, per esempio (⏱ 12:30).
- Se manca un dato (un nome, un numero, l'esito di un voto) scrivi [da completare]. Non inventare nulla.
- La decisione o la delibera (con le sue premesse) si scrive SOLO se negli appunti c'è una decisione o una votazione su questo punto; altrimenti togli tutta quella parte, senza scrivere che non si è deciso nulla.
- Le formule sull'esito del voto (per esempio «all'unanimità») vanno adattate all'esito reale; se l'esito non è negli appunti, scrivi [da completare].
Rispondi solo con il testo compilato, senza commenti.

MODELLO DEL PUNTO:
---
{blocco}
---"""

PROMPT_CORNICE = CONTESTO + """ORDINE DEL GIORNO:
{odg}

COMPITO: compila questa parte del verbale ({parte}), sostituendo ogni segnaposto [tra parentesi quadre] con il dato giusto preso dalle informazioni o dagli appunti.
Regole:
- Dove serve l'ordine del giorno, riporta esattamente l'elenco qui sopra.
- Se un dato non c'è (nome dell'organo, nomi, data, ora, numero), scrivi [da completare]. Non inventare nulla e non scrivere ipotesi tra parentesi.
- Mantieni tutto il resto (formule fisse, intestazione, firme) esattamente com'è.
Rispondi solo con il testo compilato, senza commenti.

TESTO DA COMPILARE:
---
{testo}
---"""

PROMPT_VERBALE = CONTESTO + """COMPITO: compila lo SCHEMA di verbale qui sotto usando solo gli appunti e le informazioni.
Regole:
1. Segui lo schema: stessi titoli, stesso ordine, stesse formule fisse. Sostituisci ogni segnaposto [tra parentesi quadre] con il dato giusto.
2. Ordine del giorno: usa quello dell'utente; se non c'è, al massimo 7 punti, raggruppando gli argomenti simili.
3. Se un dato non c'è, scrivi [da completare]. Non inventare nulla.
4. Accanto a ogni decisione o votazione scrivi il minuto, per esempio (⏱ 12:30).
5. Resoconti in prosa chiara, in terza persona, senza ripetizioni.
Rispondi solo con il verbale in Markdown, senza commenti.

SCHEMA:
---
{schema}
---"""


def _ts(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60:02d}:{sec % 60:02d}"


# ---------------------------------------------------------------------------
# Passaggio 1: schema
# ---------------------------------------------------------------------------
def cartella_schemi() -> Path:
    p = cartella_config() / "schemi-verbale"
    p.mkdir(parents=True, exist_ok=True)
    return p


def file_schema(esempio: Path) -> Path:
    """Dove si salva lo schema ricavato da un esempio (cambia se l'esempio cambia)."""
    impronta = hashlib.sha1(Path(esempio).read_bytes()).hexdigest()[:8]
    return cartella_schemi() / f"{Path(esempio).stem} - schema {impronta}.md"


def schema(motore: Motore, esempio: Path | None, avanza: Avanza) -> str:
    if not esempio:
        return SCHEMA_GENERICO
    dest = file_schema(esempio)
    if dest.exists():  # già ricavato (ed eventualmente corretto a mano dall'utente)
        return dest.read_text(encoding="utf-8")
    avanza("schema", 2, f"Studio il verbale d'esempio «{Path(esempio).name}» (solo la prima volta)…")
    testo = documenti.leggi(esempio)
    risposta = motore.chiedi(SISTEMA, PROMPT_SCHEMA.format(esempio=testo), max_token=4096,
                             progresso=lambda n: avanza("schema", min(9, 2 + n / 300), "Ricavo lo schema…"))
    risposta = _pulisci_schema(_togli_recinto(risposta))
    dest.write_text(risposta + "\n", encoding="utf-8")
    return risposta


_INIZIO_RIPETI = re.compile(r"<!--\s*ripetere[^>]*-->", re.I)
_FINE_RIPETI = re.compile(r"<!--\s*fine[^>]*-->", re.I)
_CONTATTI = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\+?\d[\d .]{7,}\d")
_SPUNTA = re.compile(r"\[X\]|\|\s*X\s*\||\bX\s*\|?\s*$")   # presenze spuntate
_SEGNAPOSTO = re.compile(r"\[[^\]]{2,}\]")                     # [qualcosa], ma non [X] o [ ]


def _compatta_ripetizioni(righe: list[str]) -> list[str]:
    """Se lo schema ripete identico lo stesso blocco più volte di seguito (succede quando il
    modello ricopia un punto per ogni punto dell'esempio), lo riduce a un solo blocco
    racchiuso tra i segni di ripetizione."""
    if any(_INIZIO_RIPETI.search(r) for r in righe):
        return righe
    n = len(righe)
    for i in range(n):
        if not righe[i].strip():
            continue
        for j in range(i + 1, n):
            if righe[j] != righe[i]:
                continue
            blocco = righe[i:j]
            k = j
            while righe[k:k + len(blocco)] == blocco:
                k += len(blocco)
            if k > j and len(blocco) >= 2:
                return (righe[:i] + ["<!-- ripetere per ogni punto -->"] + blocco
                        + ["<!-- fine della parte da ripetere -->"] + righe[k:])
            break
    return righe


def _pulisci_schema(t: str) -> str:
    """Toglie dallo schema ciò che i modelli piccoli a volte lasciano: un titolo «Schema…»,
    righe con indirizzi email o telefoni e righe di presenze spuntate (nomi di persone)."""
    righe = t.strip().splitlines()
    while righe and (re.search(r"\bschema\b", righe[0], re.I) or righe[0].strip() in ("", "---")):
        righe.pop(0)
    tenute = []
    for r in righe:
        if not _SEGNAPOSTO.search(r) and (_CONTATTI.search(r) or _SPUNTA.search(r)):
            continue
        tenute.append(r)
    while tenute and tenute[-1].strip() in ("", "---"):
        tenute.pop()
    return "\n".join(_compatta_ripetizioni(tenute))


# ---------------------------------------------------------------------------
# Passaggio 2: appunti
# ---------------------------------------------------------------------------
def parti(dati: dict) -> list[tuple[float, float, str]]:
    """La trascrizione divisa in parti di circa PAROLE_PER_PARTE parole: (inizio, fine, testo)."""
    out, righe, parole, inizio = [], [], 0, None
    for b in dati["blocchi"]:
        chi = etichetta(dati, b["voce"])
        righe.append(f"[{_ts(b['inizio'])}] {chi + ': ' if chi else ''}{b['testo']}")
        parole += len(b["testo"].split())
        inizio = b["inizio"] if inizio is None else inizio
        if parole >= PAROLE_PER_PARTE:
            out.append((inizio, b["fine"], "\n".join(righe)))
            righe, parole, inizio = [], 0, None
    if righe:
        out.append((inizio, dati["blocchi"][-1]["fine"], "\n".join(righe)))
    return out


def appunti(motore: Motore, dati: dict, avanza: Avanza, da: float = 10, a: float = 75) -> str:
    pezzi = parti(dati)
    risultati = []
    for i, (inizio, fine, testo) in enumerate(pezzi):
        base = da + (a - da) * i / len(pezzi)
        passo = (a - da) / len(pezzi)
        msg = f"Prendo appunti: parte {i + 1} di {len(pezzi)} (minuti {_ts(inizio)}–{_ts(fine)})"
        avanza("appunti", base, msg)
        r = motore.chiedi(SISTEMA, PROMPT_APPUNTI.format(da=_ts(inizio), a=_ts(fine), testo=testo),
                          max_token=1600, progresso=lambda n: avanza("appunti", base + passo * min(1, n / 700), msg))
        risultati.append(f"### Minuti {_ts(inizio)}–{_ts(fine)}\n{_togli_recinto(r)}")
    testo = "\n\n".join(risultati)
    # riunioni molto lunghe: si condensano gli appunti finché stanno nel modello
    while len(testo.split()) > LIMITE_APPUNTI and len(risultati) > 1:
        avanza("appunti", a, "Riunisco gli appunti…")
        coppie = ["\n\n".join(risultati[i:i + 2]) for i in range(0, len(risultati), 2)]
        risultati = [_togli_recinto(motore.chiedi(SISTEMA, PROMPT_CONDENSA.format(testo=c), max_token=2500))
                     for c in coppie]
        testo = "\n\n".join(risultati)
    return testo


# ---------------------------------------------------------------------------
# Passaggio 3: verbale
# ---------------------------------------------------------------------------


def _dividi_schema(sch: str) -> tuple[str, str, str] | None:
    """(prima, parte da ripetere per ogni punto, dopo), se lo schema ha i segni di ripetizione."""
    a, b = _INIZIO_RIPETI.search(sch), _FINE_RIPETI.search(sch)
    if not a or not b or b.start() < a.end():
        return None
    resto = _INIZIO_RIPETI.sub("", sch[b.end():])  # eventuali altri blocchi ripetuti: si tolgono i segni
    resto = _FINE_RIPETI.sub("", resto)
    return sch[:a.start()].strip(), sch[a.end():b.start()].strip(), resto.strip()


def _odg(risposta: str) -> list[str]:
    punti = [m.group(1).strip() for m in re.finditer(r"^\s*\d+[.)]\s+(.+)$", risposta, re.M)]
    return [re.sub(r"\*\*", "", p) for p in punti][:12] or ["Argomenti trattati"]


def _info_automatiche(dati: dict) -> str:
    """Data e ora ricavate dal nome della registrazione (riunione_AAAA-MM-GG_hh-mm-ss)."""
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})_(\d{2})-(\d{2})", dati.get("titolo", ""))
    if not m:
        return ""
    a, me, g, h, mi = m.groups()
    fine = int(h) * 60 + int(mi) + round(dati.get("durata", 0) / 60)
    return (f"Data della registrazione: {int(g)}/{int(me)}/{a}. Registrazione iniziata alle {h}:{mi} "
            f"e finita verso le {fine // 60 % 24:02d}:{fine % 60:02d} (gli orari esatti di inizio e fine "
            "della riunione possono essere diversi).")


def scrivi_verbale(motore: Motore, sch: str, note: str, info: str, avanza: Avanza) -> str:
    """Compila lo schema a pezzi: ordine del giorno, un punto alla volta, poi inizio e fine.
    Richieste brevi: anche i modelli piccoli restano precisi e non si fermano a metà."""
    contesto = {"appunti": note, "info": info}
    parti = _dividi_schema(sch)
    if parti is None:  # schema senza parti ripetute: tutto in una richiesta
        avanza("verbale", 78, "Scrivo il verbale…")
        return motore.chiedi(SISTEMA, PROMPT_VERBALE.format(schema=sch, **contesto), max_token=6000,
                             progresso=lambda n: avanza("verbale", min(99, 78 + 21 * n / 3000),
                                                        "Scrivo il verbale…"))
    prima, blocco, dopo = parti
    avanza("verbale", 77, "Ricavo l'ordine del giorno…")
    punti = _odg(motore.chiedi(SISTEMA, PROMPT_ODG.format(**contesto), max_token=400))
    odg = "\n".join(f"{i}. {p}" for i, p in enumerate(punti, 1))
    # se lo schema ha già una sezione «varie ed eventuali» dopo i punti, non la si ripete
    if re.search(r"varie\s+ed\s+eventuali", dopo, re.I) and re.search(r"varie", punti[-1], re.I) \
            and len(punti) > 1:
        punti = punti[:-1]
    pezzi = []
    for i, titolo in enumerate(punti, 1):
        avanza("verbale", 78 + 17 * (i - 1) / len(punti), f"Scrivo il punto {i} di {len(punti)}: {titolo}")
        pezzo = _togli_recinto(motore.chiedi(
            SISTEMA, PROMPT_PUNTO.format(odg=odg, n=i, titolo=titolo, blocco=blocco, **contesto),
            max_token=1200))
        # dentro un punto, una riga con solo un segnaposto è un'istruzione non eseguita
        pezzi.append(re.sub(r"^\s*\[[^\]\n]+\]\s*$\n?", "", pezzo, flags=re.M))
    avanza("verbale", 95, "Scrivo l'inizio e la fine del verbale…")
    inizio = _togli_recinto(motore.chiedi(SISTEMA, PROMPT_CORNICE.format(
        odg=odg, parte="l'inizio", testo=prima, **contesto), max_token=1500)) if prima else ""
    fine = _togli_recinto(motore.chiedi(SISTEMA, PROMPT_CORNICE.format(
        odg=odg, parte="la fine", testo=dopo, **contesto), max_token=800)) if dopo else ""
    return "\n\n".join(x for x in (inizio, *pezzi, fine) if x)


def _rifinisci(testo: str) -> str:
    """Toglie commenti e segnaposto rimasti (diventano [da completare])."""
    testo = re.sub(r"<!--.*?-->\n?", "", _togli_recinto(testo), flags=re.S)
    testo = re.sub(r"^\s*\[[^\]\n]{40,}\]\s*$\n?", "", testo, flags=re.M)  # istruzioni non eseguite
    # «Decisione: [da completare]» quando non si è deciso nulla: la riga si toglie
    testo = re.sub(r"^\s*\**(Decisione|Delibera)\**:?\**\s*\[da completare\][^\n]*\n?", "", testo,
                   flags=re.M | re.I)
    testo = re.sub(r"\[(?!da completare\])(?!X\])[^\]\n]{3,}\]", "[da completare]", testo)
    return re.sub(r"\n{3,}", "\n\n", testo).strip()


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
def _togli_recinto(t: str) -> str:
    """Toglie l'eventuale ```markdown … ``` intorno alla risposta."""
    t = t.strip()
    m = re.match(r"^```[a-zA-Z]*\n(.*)\n```$", t, re.S)
    return m.group(1).strip() if m else t


def _percorso_libero(trascrizione: Path) -> Path:
    base = re.sub(r" - trascrizione( \(\d+\))?$", "", Path(trascrizione).with_suffix("").name)
    out, n = Path(trascrizione).parent / f"{base} - verbale.md", 2
    while out.exists():
        out, n = out.parent / f"{base} - verbale ({n}).md", n + 1
    return out


def crea_verbale(trascrizione: Path | str, esempio: Path | str | None = None, info: str = "",
                 imp: dict | None = None, avanza: Avanza | None = None,
                 formati: list[str] | None = None) -> tuple[Path, Path]:
    """Crea la bozza di verbale accanto alla trascrizione, in Markdown e nei `formati`
    scelti (docx, odt, pdf). Restituisce (.md, file da aprire)."""
    imp = imp or carica_impostazioni()
    avanza = avanza or (lambda f, p, m: print(f"[{p:3.0f}%] {m}", flush=True))
    trascrizione = Path(trascrizione)
    dati = carica(trascrizione)
    t0 = time.time()

    # quale modello: scelto nelle impostazioni, oppure quello consigliato per il computer
    scelta = imp.get("modello_verbale") or ""
    file_modello = Path(scelta) if scelta.endswith(".gguf") else None
    modello = None
    if not file_modello and not imp.get("server_verbale"):
        modello = modello_per_id(scelta) if scelta in {m.id for m in CATALOGO} else consiglia()[0]
        if modello is None:
            raise RuntimeError(consiglia()[1])
    with Motore(modello, file_modello, imp.get("server_verbale", ""), imp.get("modello_server", ""),
                avanza=avanza) as motore:
        sch = schema(motore, Path(esempio) if esempio else None, avanza)
        note = appunti(motore, dati, avanza)
        tutte = "\n".join(x for x in (info.strip(), _info_automatiche(dati)) if x) or "nessuna"
        testo = _rifinisci(scrivi_verbale(motore, sch, note, tutte, avanza))

    md = _percorso_libero(trascrizione)
    avviso = ("> **Bozza generata automaticamente** da una trascrizione automatica: va riletta e corretta. "
              "I minuti (⏱) rimandano alla registrazione; [da completare] indica i dati mancanti.\n\n")
    md.write_text(avviso + testo + "\n", encoding="utf-8")
    md.with_name(md.stem + " - appunti.md").write_text(note + "\n", encoding="utf-8")
    if formati is None:
        formati = imp.get("formati_verbale", ["docx"])
    altri = salva_formati(testo, md.with_suffix(""), [f for f in formati if f in FORMATI])
    minuti = round((time.time() - t0) / 60)
    avanza("fatto", 100, f"Verbale pronto in {minuti} minut{'o' if minuti == 1 else 'i'}.")
    return md, (altri[0] if altri else md)
