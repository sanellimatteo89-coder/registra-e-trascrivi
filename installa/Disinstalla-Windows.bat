@echo off
rem Doppio clic per disinstallare "Registra e trascrivi". Le registrazioni restano.
rem Il file contiene anche lo script PowerShell (dopo la riga INIZIO-POWERSHELL).
setlocal
title Registra e trascrivi - disinstallazione
set "RT_BAT=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t=[IO.File]::ReadAllText($env:RT_BAT); $i=$t.IndexOf('##'+'INIZIO-POWERSHELL'); if ($i -lt 0) { exit 4 }; & ([scriptblock]::Create($t.Substring($i)))"
set "RT_ESITO=%errorlevel%"
if not "%RT_ESITO%"=="0" (
  echo.
  echo La disinstallazione non e' riuscita, codice %RT_ESITO%.
)
if not defined RT_SENZA_PAUSA (
  echo.
  pause
)
exit /b %RT_ESITO%

##INIZIO-POWERSHELL
# Disinstalla "Registra e trascrivi" da Windows. Registrazioni e trascrizioni NON vengono toccate.
$PSNativeCommandUseErrorActionPreference = $false
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
$uv = (Get-Command uv.exe -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if (-not $uv) { $uv = Join-Path $HOME '.local\bin\uv.exe' }
if (-not (Test-Path -LiteralPath $uv)) {
    Write-Host "Non trovo uv ($uv): il programma sembra gia' disinstallato." -ForegroundColor Yellow
    exit 0
}
$rt = Join-Path (((& $uv tool dir --bin) | Select-Object -First 1).Trim()) 'registra-trascrivi.exe'
$dati = $null
if (Test-Path -LiteralPath $rt) {
    $dati = ((& $rt cartelle) -match '^Modelli' -replace '^Modelli e registro:\s*', '')
    & $rt collegamenti --rimuovi
}
& $uv tool uninstall registra-trascrivi
$esito = $LASTEXITCODE
if ($dati -and (Test-Path -LiteralPath $dati)) {
    $gb = [math]::Round(((Get-ChildItem -Recurse -File -LiteralPath $dati | Measure-Object -Sum Length).Sum) / 1GB, 1)
    $r = if ($env:RT_SENZA_PAUSA) { 'n' } else { Read-Host "Cancello anche i modelli scaricati ($gb GB) in $dati ? [s/N]" }
    if ($r -match '^(s|si)$') { Remove-Item -Recurse -Force -LiteralPath $dati; Write-Host 'Modelli cancellati.' }
}
Write-Host "Impostazioni e glossario restano in $env:APPDATA\RegistraTrascrivi (cancellali a mano se non servono)."
if ($esito -eq 0) { Write-Host 'Disinstallato. Le registrazioni sono rimaste al loro posto.' -ForegroundColor Green }
exit $esito
