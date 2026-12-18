# Disinstalla "Registra e trascrivi" da Windows. Registrazioni e trascrizioni NON vengono toccate.
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $uv) { $uv = Join-Path $HOME '.local\bin\uv.exe' }
$rt = Join-Path ((& $uv tool dir --bin).Trim()) 'registra-trascrivi.exe'
$dati = $null
if (Test-Path $rt) {
    $dati = ((& $rt cartelle) -match '^Modelli' -replace '^Modelli e registro:\s*', '')
    & $rt collegamenti --rimuovi
}
& $uv tool uninstall registra-trascrivi
if ($dati -and (Test-Path $dati)) {
    $gb = [math]::Round(((Get-ChildItem -Recurse -File $dati | Measure-Object -Sum Length).Sum) / 1GB, 1)
    $r = Read-Host "Cancello anche i modelli scaricati ($gb GB) in $dati ? [s/N]"
    if ($r -match '^(s|si)$') { Remove-Item -Recurse -Force $dati; Write-Host 'Modelli cancellati.' }
}
Write-Host "Impostazioni e glossario restano in $env:APPDATA\RegistraTrascrivi (cancellali a mano se non servono)."
Write-Host 'Disinstallato. Le registrazioni sono rimaste al loro posto.'
Read-Host 'Premi Invio per chiudere'
