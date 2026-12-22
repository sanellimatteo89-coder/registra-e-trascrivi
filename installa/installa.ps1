# Windows: scarica Installa-Windows.bat dell'ultima versione pubblicata e lo avvia.
# Lo scaricano anche i file Installa-Windows.bat delle versioni 1.0.0-1.1.0.
#   powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/sanellimatteo89-coder/registra-e-trascrivi/main/installa/installa.ps1 | iex"
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try {
    try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch {}
    try { $wp = [Net.WebRequest]::GetSystemWebProxy(); $wp.Credentials = [Net.CredentialCache]::DefaultNetworkCredentials; [Net.WebRequest]::DefaultWebProxy = $wp } catch {}
    $bat = Join-Path $env:TEMP 'Installa-Windows.bat'
    Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/sanellimatteo89-coder/registra-e-trascrivi/releases/latest/download/Installa-Windows.bat' -OutFile $bat
    & $env:ComSpec /c $bat
    exit $LASTEXITCODE
} catch {
    Write-Host "Non riesco a scaricare Installa-Windows.bat : $($_.Exception.Message)" -ForegroundColor Red
    Write-Host 'Scaricalo a mano dalla pagina https://github.com/sanellimatteo89-coder/registra-e-trascrivi/releases/latest'
    Read-Host 'Premi Invio per chiudere'
    exit 1
}
