# Installa "Registra e trascrivi" su Windows 10/11.
#   powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/sanellimatteo89-coder/registra-e-trascrivi/main/installa/installa.ps1 | iex"
# Usa uv (https://docs.astral.sh/uv/) per scaricare Python 3.12 e i componenti in un
# ambiente separato, solo per l'utente: non servono permessi di amministratore.
$ErrorActionPreference = 'Stop'
$Repo = 'sanellimatteo89-coder/registra-e-trascrivi'
[Console]::OutputEncoding = [Text.Encoding]::UTF8

function Fine($codice) {
    Write-Host ''
    Read-Host 'Premi Invio per chiudere'
    exit $codice
}

try {
    Write-Host '== Registra e trascrivi: installazione ==' -ForegroundColor Cyan

    # 1. uv
    $uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
    if (-not $uv) { $uv = Join-Path $HOME '.local\bin\uv.exe' }
    if (-not (Test-Path $uv)) {
        Write-Host '[1/5] Installo uv (gestore di Python)...'
        powershell -NoProfile -ExecutionPolicy ByPass -c 'irm https://astral.sh/uv/install.ps1 | iex'
    } else { Write-Host '[1/5] uv e' gia' installato.' }

    # 2. librerie Microsoft Visual C++ (servono ai modelli)
    if (-not (Test-Path "$env:SystemRoot\System32\msvcp140.dll")) {
        Write-Host '[2/5] Installo Microsoft Visual C++: se Windows chiede il permesso, rispondi Si.'
        winget install -e --id Microsoft.VCRedist.2015+.x64 --accept-source-agreements --accept-package-agreements
    } else { Write-Host '[2/5] Microsoft Visual C++ gia' presente.' }

    # 3. ultima versione pubblicata (oppure quella in $env:RT_VERSIONE, es. v1.0.0)
    $tag = $env:RT_VERSIONE
    if (-not $tag) { $tag = (Invoke-RestMethod "https://api.github.com/repos/$Repo/releases/latest").tag_name }
    $wheel = "https://github.com/$Repo/releases/download/$tag/registra_trascrivi-$($tag.TrimStart('v'))-py3-none-any.whl"
    Write-Host "[3/5] Installo la versione $tag (qualche minuto)..."
    & $uv tool install --force --python 3.12 $wheel
    if ($LASTEXITCODE -ne 0) { throw 'installazione dei componenti non riuscita' }
    $bin = (& $uv tool dir --bin).Trim()
    $rt = Join-Path $bin 'registra-trascrivi.exe'

    Write-Host '[4/5] Creo le icone nel menu Start e sul desktop...'
    & $rt collegamenti
    if ($LASTEXITCODE -ne 0) { throw 'creazione delle icone non riuscita' }

    Write-Host '[5/5] Scarico i modelli per la trascrizione (circa 1,7 GB)...'
    & $rt prepara
    if ($LASTEXITCODE -ne 0) { Write-Host 'Non riuscito: verranno scaricati alla prima trascrizione.' }

    Write-Host ''
    Write-Host 'FATTO. Apri "Registra e trascrivi" dal desktop o dal menu Start.' -ForegroundColor Green
    Fine 0
} catch {
    Write-Host ''
    Write-Host "Qualcosa non ha funzionato: $_" -ForegroundColor Red
    Fine 1
}
