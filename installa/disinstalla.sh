#!/bin/sh
# Disinstalla «Registra e trascrivi» (Linux e macOS).
# Le registrazioni e le trascrizioni NON vengono toccate.
set -u
UV="$(command -v uv 2>/dev/null || echo "$HOME/.local/bin/uv")"
BIN="$("$UV" tool dir --bin 2>/dev/null)"
if [ -x "$BIN/registra-trascrivi" ]; then
  DATI="$("$BIN/registra-trascrivi" cartelle | sed -n 's/^Modelli e registro: *//p')"
  CONF="$("$BIN/registra-trascrivi" cartelle | sed -n 's/^Impostazioni e glossario: *//p')"
  "$BIN/registra-trascrivi" collegamenti --rimuovi
fi
"$UV" tool uninstall registra-trascrivi
if [ -n "${DATI:-}" ] && [ -d "$DATI" ]; then
  PESO="$(du -sh "$DATI" 2>/dev/null | cut -f1)"
  printf "Cancello anche i modelli scaricati (%s) in %s? [s/N] " "${PESO:-?}" "$DATI"
  read -r r </dev/tty || r=n
  case "$r" in s|S|si|sì) rm -rf -- "$DATI"; echo "Modelli cancellati." ;; esac
fi
[ -n "${CONF:-}" ] && echo "Impostazioni e glossario restano in $CONF (cancellali a mano se non servono)."
echo "Disinstallato. Le registrazioni sono rimaste al loro posto."
