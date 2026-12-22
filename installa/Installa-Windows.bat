@echo off
rem Doppio clic per installare "Registra e trascrivi". Non servono permessi di amministratore.
rem Il file contiene anche lo script PowerShell (dopo la riga INIZIO-POWERSHELL): non viene
rem scaricato ed eseguito nessuno script da internet. Se qualcosa va storto la finestra resta
rem aperta e sul Desktop compare "Registra-e-trascrivi-installazione.txt" con i dettagli.
setlocal
title Registra e trascrivi - installazione
set "RT_BAT=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText($env:RT_BAT); $i=$t.IndexOf('##'+'INIZIO-POWERSHELL'); if ($i -lt 0) { exit 4 }; & ([scriptblock]::Create($t.Substring($i)))"
set "RT_ESITO=%errorlevel%"
if "%RT_ESITO%"=="0" goto fine
if "%RT_ESITO%"=="3" goto fine

rem PowerShell non e' partito o si e' fermato da solo: registro minimo scritto da qui.
set "RT_LOG=%USERPROFILE%\Desktop\Registra-e-trascrivi-installazione.txt"
if not exist "%USERPROFILE%\Desktop\" set "RT_LOG=%USERPROFILE%\Registra-e-trascrivi-installazione.txt"
> "%RT_LOG%" echo Registra e trascrivi - installazione interrotta prima di cominciare
>> "%RT_LOG%" echo Data: %date% %time%
>> "%RT_LOG%" echo Codice di uscita di PowerShell: %RT_ESITO%
>> "%RT_LOG%" ver
>> "%RT_LOG%" 2>&1 powershell -NoProfile -Command "'PowerShell ' + $PSVersionTable.PSVersion + ', modalita: ' + $ExecutionContext.SessionState.LanguageMode"
echo.
echo L'installazione si e' interrotta prima di cominciare.
echo I dettagli sono nel file: %RT_LOG%
echo Manda quel file a chi ti ha dato il programma: contiene solo informazioni tecniche.

:fine
if not defined RT_SENZA_PAUSA (
  echo.
  pause
)
exit /b %RT_ESITO%

##INIZIO-POWERSHELL
# Da qui in giu' e' PowerShell (Windows PowerShell 5.1 oppure PowerShell 7).
# Usa uv (https://docs.astral.sh/uv/) per scaricare Python 3.12 e i componenti in un
# ambiente separato, solo per l'utente.
# Per le prove: RT_VERSIONE (es. v1.1.0), RT_WHEEL (file o indirizzo della wheel),
# RT_SENZA_MODELLI=1 (non scarica i modelli), RT_SENZA_PAUSA=1 (non aspetta un tasto).
# Esce con 0 se tutto e' andato bene, con 3 se ha scritto il registro dell'errore.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$PSNativeCommandUseErrorActionPreference = $false
$Repo = 'sanellimatteo89-coder/registra-e-trascrivi'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}

# Registro: sul Desktop (anche quando e' dentro OneDrive), cancellato se tutto va bene.
$Log = $null
foreach ($c in @([Environment]::GetFolderPath('Desktop'), $env:USERPROFILE, $env:TEMP)) {
    if (-not $c) { continue }
    $prova = Join-Path $c 'Registra-e-trascrivi-installazione.txt'
    try { Set-Content -LiteralPath $prova -Value 'Registra e trascrivi - registro dell''installazione' -Encoding UTF8; $Log = $prova; break } catch {}
}

function Registro([string]$testo) {
    if ($Log) { try { Add-Content -LiteralPath $Log -Value $testo -Encoding UTF8 } catch {} }
}
function Scrivi([string]$testo, [string]$colore = '') {
    if ($colore) { Write-Host $testo -ForegroundColor $colore } else { Write-Host $testo }
    Registro $testo
}
# Avvia un programma e copia nel registro tutto quello che scrive (anche gli errori).
function Esegui([string]$exe, [string[]]$argomenti) {
    Registro "> $exe $($argomenti -join ' ')"
    $prima = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { & $exe @argomenti 2>&1 | ForEach-Object { Scrivi "      $_" } }
    finally { $ErrorActionPreference = $prima }
    Registro "  (codice di uscita: $LASTEXITCODE)"
    return $LASTEXITCODE
}
function Scarica([string]$url, [string]$file) {
    Registro "Scarico $url"
    Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $file
}
function UltimaVersione {
    # La pagina "latest" rimanda a .../tag/vX.Y.Z: non consuma il limite dell'API di GitHub,
    # che nelle reti di Ateneo (un solo indirizzo per tutti) si esaurisce presto.
    try {
        $r = Invoke-WebRequest -UseBasicParsing -Method Head -Uri "https://github.com/$Repo/releases/latest"
        $u = $r.BaseResponse.ResponseUri
        if (-not $u) { $u = $r.BaseResponse.RequestMessage.RequestUri }
        $tag = ($u.AbsoluteUri.TrimEnd('/') -split '/')[-1]
        if ($tag -match '^v\d') { return $tag }
    } catch { Registro "Pagina delle versioni non raggiungibile: $($_.Exception.Message)" }
    return (Invoke-RestMethod -Uri "https://api.github.com/repos/$Repo/releases/latest").tag_name
}

try {
    Scrivi '== Registra e trascrivi: installazione ==' 'Cyan'
    Registro "Data: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
    Registro "Windows: $([Environment]::OSVersion.VersionString), $env:PROCESSOR_ARCHITECTURE"
    Registro "PowerShell: $($PSVersionTable.PSVersion), modalita: $($ExecutionContext.SessionState.LanguageMode)"
    $admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    Registro "Amministratore: $admin"

    # Rete: TLS 1.2 (necessario per GitHub su Windows 10 non aggiornati) e proxy di sistema
    # con le credenziali di Windows (reti di Ateneo e aziendali).
    try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch {}
    try {
        $wp = [Net.WebRequest]::GetSystemWebProxy()
        $wp.Credentials = [Net.CredentialCache]::DefaultNetworkCredentials
        [Net.WebRequest]::DefaultWebProxy = $wp
        $p = $wp.GetProxy([Uri]'https://github.com')
        if ($p -and $p.Host -ne 'github.com') {
            Registro "Proxy di sistema: $($p.AbsoluteUri)"
            if (-not $env:HTTPS_PROXY) { $env:HTTPS_PROXY = $p.AbsoluteUri; $env:HTTP_PROXY = $p.AbsoluteUri }
        } else { Registro 'Proxy di sistema: nessuno' }
    } catch { Registro "Proxy: non letto ($($_.Exception.Message))" }

    # 1. uv: scaricato direttamente da GitHub e controllato con la sua impronta sha256.
    Scrivi '[1/5] Gestore di Python (uv)...'
    $uv = (Get-Command uv.exe -ErrorAction SilentlyContinue | Select-Object -First 1).Source
    if (-not $uv) { $uv = Join-Path $HOME '.local\bin\uv.exe' }
    if (Test-Path -LiteralPath $uv) {
        Scrivi "      gia' presente: $uv"
    } else {
        $nome = 'uv-x86_64-pc-windows-msvc.zip'   # va anche su Windows ARM (emulazione)
        $base = "https://github.com/astral-sh/uv/releases/latest/download/$nome"
        $tmp = Join-Path $env:TEMP 'registra-trascrivi-uv'
        if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force }
        New-Item -ItemType Directory -Path $tmp | Out-Null
        $zip = Join-Path $tmp $nome
        Scarica $base $zip
        Scarica "$base.sha256" "$zip.sha256"
        $atteso = ((Get-Content -LiteralPath "$zip.sha256" -Raw).Trim() -split '\s+')[0]
        $trovato = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash
        if ($trovato -ne $atteso) { throw "il file di uv scaricato non e' integro (sha256 $trovato invece di $atteso)" }
        Expand-Archive -LiteralPath $zip -DestinationPath (Join-Path $tmp 'estratto') -Force
        $dir = Split-Path -Parent $uv
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
        Get-ChildItem -LiteralPath (Join-Path $tmp 'estratto') -Recurse -Filter '*.exe' | Copy-Item -Destination $dir -Force
        Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
        if (-not (Test-Path -LiteralPath $uv)) { throw "uv.exe non trovato dopo l'estrazione in $dir" }
        Scrivi "      installato in $dir"
    }
    Esegui $uv @('--version') | Out-Null

    # 2. librerie Microsoft Visual C++ (servono ai modelli)
    if (Test-Path "$env:SystemRoot\System32\msvcp140.dll") {
        Scrivi "[2/5] Microsoft Visual C++ gia' presente."
    } else {
        Scrivi '[2/5] Installo Microsoft Visual C++: se Windows chiede il permesso, rispondi Si.'
        $ok = $false
        try {
            if (Get-Command winget -ErrorAction SilentlyContinue) {
                $ok = ((Esegui 'winget' @('install', '-e', '--id', 'Microsoft.VCRedist.2015+.x64', '--accept-source-agreements', '--accept-package-agreements')) -eq 0)
            }
            if (-not $ok) {
                $vc = Join-Path $env:TEMP 'vc_redist.x64.exe'
                Scarica 'https://aka.ms/vs/17/release/vc_redist.x64.exe' $vc
                $pr = Start-Process -FilePath $vc -ArgumentList '/install', '/passive', '/norestart' -Wait -PassThru
                Registro "  vc_redist: codice $($pr.ExitCode)"
                $ok = (@(0, 1638, 3010) -contains $pr.ExitCode)
            }
        } catch { Registro "Visual C++: $($_.Exception.Message)" }
        if (-not $ok) { Scrivi '      Non riuscito: se la trascrizione non parte, installa "Microsoft Visual C++ Redistributable".' 'Yellow' }
    }

    # 3. il programma: ultima versione pubblicata (oppure RT_VERSIONE o RT_WHEEL)
    $wheel = $env:RT_WHEEL
    if ($wheel) { $tag = 'di prova' } else {
        $tag = $env:RT_VERSIONE
        if (-not $tag) { $tag = UltimaVersione }
        $wheel = "https://github.com/$Repo/releases/download/$tag/registra_trascrivi-$($tag.TrimStart('v'))-py3-none-any.whl"
    }
    Scrivi "[3/5] Installo la versione $tag (qualche minuto: la finestra puo' sembrare ferma)..."
    $c = Esegui $uv @('--no-progress', 'tool', 'install', '--force', '--python', '3.12', $wheel)
    if ($c -ne 0) { throw "installazione dei componenti non riuscita (uv ha risposto $c)" }
    Esegui $uv @('tool', 'update-shell') | Out-Null
    $bin = ((& $uv tool dir --bin) | Select-Object -First 1).Trim()
    $rt = Join-Path $bin 'registra-trascrivi.exe'
    if (-not (Test-Path -LiteralPath $rt)) { throw "programma non trovato in $bin" }

    Scrivi '[4/5] Creo le icone nel menu Start e sul desktop...'
    if ((Esegui $rt @('collegamenti')) -ne 0) { throw 'creazione delle icone non riuscita' }

    if ($env:RT_SENZA_MODELLI) {
        Scrivi '[5/5] Modelli non scaricati (RT_SENZA_MODELLI).'
    } else {
        # Senza passare dal registro: cosi' si vede l'avanzamento dello scaricamento.
        Scrivi '[5/5] Scarico i modelli per la trascrizione (circa 1,7 GB)...'
        $ErrorActionPreference = 'Continue'
        & $rt prepara
        $c = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'
        Registro "  prepara: codice $c"
        if ($c -ne 0) { Scrivi '      Non riuscito: verranno scaricati alla prima trascrizione.' 'Yellow' }
    }

    Write-Host ''
    Write-Host 'FATTO. Apri "Registra e trascrivi" dal desktop o dal menu Start.' -ForegroundColor Green
    if ($Log) { Remove-Item -LiteralPath $Log -Force -ErrorAction SilentlyContinue }
    exit 0
} catch {
    Write-Host ''
    Scrivi "Qualcosa non ha funzionato: $($_.Exception.Message)" 'Red'
    Registro ''
    Registro ($_ | Out-String)
    Registro $_.ScriptStackTrace
    if ($Log) {
        Write-Host ''
        Write-Host "I dettagli sono nel file: $Log" -ForegroundColor Yellow
        Write-Host 'Manda quel file a chi ti ha dato il programma: contiene solo informazioni tecniche.'
    }
    exit 3
}
