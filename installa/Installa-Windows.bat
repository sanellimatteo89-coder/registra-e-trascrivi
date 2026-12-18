@echo off
rem Doppio clic per installare "Registra e trascrivi". Non servono permessi di amministratore.
powershell -NoProfile -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/sanellimatteo89-coder/registra-e-trascrivi/main/installa/installa.ps1 | iex"
