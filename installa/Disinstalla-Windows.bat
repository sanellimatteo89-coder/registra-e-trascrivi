@echo off
rem Doppio clic per disinstallare "Registra e trascrivi". Le registrazioni restano.
powershell -NoProfile -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/sanellimatteo89-coder/registra-e-trascrivi/main/installa/disinstalla.ps1 | iex"
