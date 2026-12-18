<p align="center"><img src="src/registra_trascrivi/risorse/icona.png" width="96" alt=""></p>

<h1 align="center">Registra e trascrivi</h1>

<p align="center">
Registra le riunioni (in presenza o online) e trasformale in testo, con il nome di chi parla.<br>
<b>Tutto resta sul tuo computer:</b> niente abbonamenti, niente account, nessun file inviato su internet.<br>
Windows · Linux · macOS
</p>

<p align="center"><img src="docs/img/registra.png" width="420" alt="La finestra del programma, scheda Registra">
<img src="docs/img/trascrivi-fatto.png" width="420" alt="La finestra del programma, scheda Trascrivi"></p>

---

## Cosa fa

- 🎙️ **Registra** il microfono e, insieme, l'audio del computer (Meet, Zoom, Teams…), con le barre del volume per vedere che tutto funziona.
- 🛟 **Non perde nulla**: l'audio viene scritto su disco mentre registri. Se il computer si spegne, alla riapertura il programma propone di recuperare la registrazione.
- 📝 **Trascrive** in italiano (o in altre lingue) con [Whisper](https://github.com/openai/whisper), uno dei migliori modelli di riconoscimento vocale.
- 🗣️ **Riconosce chi parla** e colora ogni voce in modo diverso. Nella trascrizione puoi scrivere i nomi delle persone e si aggiornano in tutto il testo.
- 📚 **Glossario**: scrivi una volta nomi, cognomi e sigle che usi spesso e verranno scritti giusti.
- 📄 Salva la trascrizione accanto all'audio in due formati: una **pagina da leggere, copiare e stampare** (si apre nel browser) e un **file di testo** (Markdown).

<p align="center"><img src="docs/img/risultato.png" width="640" alt="Esempio di trascrizione con le voci colorate"></p>

## Installazione

Ci vogliono circa 10 minuti, quasi tutti per scaricare i modelli (circa 1,7 GB, solo la prima volta).
Non servono permessi di amministratore.

### Windows 10 e 11

1. Scarica **[Installa-Windows.bat](https://github.com/sanellimatteo89-coder/registra-e-trascrivi/releases/latest/download/Installa-Windows.bat)**.
2. Fai doppio clic sul file. Se compare «Windows ha protetto il PC», clicca **Ulteriori informazioni** e poi **Esegui comunque**.
3. Alla fine trovi l'icona **Registra e trascrivi** sul desktop e nel menu Start.

### Linux e macOS

Apri il terminale e incolla:

```bash
curl -LsSf https://raw.githubusercontent.com/sanellimatteo89-coder/registra-e-trascrivi/main/installa/installa.sh | sh
```

Su Linux trovi poi il programma nel menu delle applicazioni e sul desktop; su macOS nella cartella **Applicazioni** della tua cartella utente.
Su Linux, per un aspetto più nitido, conviene avere installato il pacchetto `python3-tk` (Debian/Ubuntu) o `tk` (Arch, Fedora): l'installazione lo usa se c'è.

> 📖 **Guida passo passo con le immagini:** [Guida-Registra-e-trascrivi.pdf](https://github.com/sanellimatteo89-coder/registra-e-trascrivi/releases/latest/download/Guida-Registra-e-trascrivi.pdf)  
> 🍎 **Su Mac:** [Guida-Mac.pdf](https://github.com/sanellimatteo89-coder/registra-e-trascrivi/releases/latest/download/Guida-Mac.pdf) (installazione, permesso del microfono, audio delle riunioni online con BlackHole)

## Come si usa

1. **Registra**: spunta *Microfono* e, per le riunioni online, *Audio del computer*. Premi **● Registra**. Alla fine premi **■ Ferma e salva**.
2. **Trascrivi**: premi *Trascrivi questa registrazione* (oppure apri la scheda **Trascrivi** e scegli un file qualsiasi: mp3, wav, m4a, video…). Indica quante persone parlano, se lo sai: aiuta molto.
3. Quando ha finito, la trascrizione si apre da sola. Scrivi i nomi al posto di «Voce 1», «Voce 2»…

Quanto ci mette? Su un portatile recente, più o meno quanto dura la registrazione (un'ora di riunione ≈ un'ora di trascrizione). Puoi continuare a usare il computer nel frattempo.

## Domande frequenti

<details><summary><b>Il microfono non registra niente (Windows)</b></summary>

Impostazioni › Privacy e sicurezza › Microfono › attiva «Consenti alle app desktop di accedere al microfono».
</details>

<details><summary><b>Su macOS non registra l'audio del computer</b></summary>

macOS non permette di registrare direttamente l'audio del computer. Installa il dispositivo gratuito [BlackHole 2ch](https://existential.audio/blackhole/) e crea un'uscita multipla (altoparlanti + BlackHole) in *Configurazione MIDI Audio*: il programma riconosce BlackHole da solo. Tutti i passaggi sono nella [guida per Mac](https://github.com/sanellimatteo89-coder/registra-e-trascrivi/releases/latest/download/Guida-Mac.pdf).
</details>

<details><summary><b>Le voci sono sbagliate o troppe</b></summary>

Indica il numero esatto di persone prima di trascrivere: è il fattore che conta di più. Funziona meglio con un microfono buono, vicino a chi parla, e quando le persone non parlano una sopra l'altra.
</details>

<details><summary><b>Dove sono i file?</b></summary>

Le registrazioni e le trascrizioni sono in **Documenti/Registrazioni** (puoi cambiare cartella dal fondo della finestra). Impostazioni, glossario e modelli: dal terminale, `registra-trascrivi cartelle`.
</details>

<details><summary><b>Come lo disinstallo?</b></summary>

- Windows: scarica ed esegui [Disinstalla-Windows.bat](https://github.com/sanellimatteo89-coder/registra-e-trascrivi/releases/latest/download/Disinstalla-Windows.bat).
- Linux e macOS: `curl -LsSf https://raw.githubusercontent.com/sanellimatteo89-coder/registra-e-trascrivi/main/installa/disinstalla.sh | sh`

Le registrazioni e le trascrizioni non vengono mai cancellate.
</details>

<details><summary><b>Come lo aggiorno?</b></summary>

Rilancia l'installazione: installa l'ultima versione e lascia al loro posto impostazioni, glossario e modelli.
</details>

## Privacy

L'audio viene elaborato solo sul tuo computer. Il programma si collega a internet soltanto per scaricare i modelli la prima volta (da Hugging Face e da GitHub). Ricordati comunque di **avvisare le persone** prima di registrarle.

## Per chi usa il terminale

```bash
registra-trascrivi                                   # apre la finestra
registra-trascrivi trascrivi riunione.mp3 --voci 4   # trascrive da riga di comando
registra-trascrivi trascrivi intervista.m4a --lingua en
registra-trascrivi prepara                           # scarica subito i modelli
registra-trascrivi cartelle                          # mostra dove sono i file del programma
```

Nel file `impostazioni.json` (cartella di configurazione) si possono cambiare il modello di Whisper (`modello_whisper`), il modello delle voci (`modello_voci`: `3dspeaker`, `titanet`, `wespeaker`) e il dispositivo (`dispositivo`: `cpu` oppure `cuda` con scheda NVIDIA).

**Come funziona:** l'audio viene letto con [PyAV](https://github.com/PyAV-Org/PyAV); [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) capisce *chi parla quando*; [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (modello *large-v3-turbo*) trascrive con il tempo di ogni parola, e ogni parola viene assegnata alla voce che stava parlando. La registrazione usa [SoundCard](https://github.com/bastibe/SoundCard). L'installazione usa [uv](https://docs.astral.sh/uv/), che scarica Python 3.12 in un ambiente separato senza toccare il resto del sistema.

Struttura del codice (`src/registra_trascrivi/`):

| File | Cosa fa |
|---|---|
| `app.py` | la finestra (schede Registra e Trascrivi) |
| `registratore.py` | registrazione, unione delle tracce, recupero dopo un blocco |
| `trascrittore.py` | riconoscimento delle voci e trascrizione |
| `esporta.py` | salvataggio in Markdown e HTML |
| `audio.py` | lettura dei file audio e video |
| `percorsi.py` | cartelle e impostazioni sui tre sistemi |
| `collegamenti.py` | icone nel menu e sul desktop |

## Chi l'ha fatto

Non sono un programmatore. Avevo bisogno di registrare e trascrivere le riunioni senza mandare l'audio a servizi esterni, e ho descritto quello che mi serviva a **Claude** (l'intelligenza artificiale di Anthropic): **il codice è stato scritto interamente da Claude**, su mie indicazioni, e lo uso per le mie riunioni.

Segnalazioni e miglioramenti sono benvenuti: apri una [issue](https://github.com/sanellimatteo89-coder/registra-e-trascrivi/issues) o proponi un push.

## Licenza

**Dominio pubblico** ([The Unlicense](LICENSE)): puoi usare, copiare, modificare, vendere e ridistribuire questo programma come vuoi, senza chiedere il permesso e senza obbligo di citazione.

I modelli che il programma scarica hanno le proprie licenze, tutte libere: Whisper (MIT), pyannote segmentation 3.0 (MIT), 3D-Speaker (Apache 2.0).
