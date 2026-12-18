#!/bin/sh
# Installa «Registra e trascrivi» su Linux o macOS.
#   curl -LsSf https://raw.githubusercontent.com/sanellimatteo89-coder/registra-e-trascrivi/main/installa/installa.sh | sh
# Usa uv (https://docs.astral.sh/uv/) per scaricare Python 3.12 e i componenti
# in un ambiente separato: non tocca il Python di sistema.
set -eu

REPO="sanellimatteo89-coder/registra-e-trascrivi"

echo "== Registra e trascrivi: installazione =="

# 1. uv
if ! command -v uv >/dev/null 2>&1 && [ ! -x "$HOME/.local/bin/uv" ]; then
  echo "[1/4] Installo uv (gestore di Python)..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
else
  echo "[1/4] uv è già installato."
fi
UV="$(command -v uv 2>/dev/null || echo "$HOME/.local/bin/uv")"

# 2. ultima versione pubblicata (oppure quella indicata in RT_VERSIONE, es. v1.0.0)
TAG="${RT_VERSIONE:-}"
if [ -z "$TAG" ]; then
  TAG="$(curl -fsSL "https://api.github.com/repos/$REPO/releases/latest" \
        | sed -n 's/.*"tag_name": *"\([^"]*\)".*/\1/p' | head -n1)"
fi
[ -n "$TAG" ] || { echo "Non riesco a sapere qual è l'ultima versione. Riprova più tardi."; exit 1; }
WHEEL="https://github.com/$REPO/releases/download/$TAG/registra_trascrivi-${TAG#v}-py3-none-any.whl"

# Su Linux si preferisce il Python di sistema: il suo Tk disegna i caratteri in modo
# nitido, quello scaricato da uv no. Serve una versione tra 3.10 e 3.14 con tkinter.
PY="3.12"
if [ "$(uname)" = "Linux" ] && command -v python3 >/dev/null 2>&1 && python3 -c \
   "import sys, tkinter; sys.exit(not (3, 10) <= sys.version_info[:2] <= (3, 14))" 2>/dev/null; then
  PY="$(command -v python3)"
elif [ "$(uname)" = "Linux" ]; then
  echo "Nota: per un aspetto migliore installa il pacchetto python3-tk (o tk) e rilancia."
fi

echo "[2/4] Installo la versione $TAG (qualche minuto)..."
"$UV" tool install --force --python "$PY" "$WHEEL"
BIN="$("$UV" tool dir --bin)"

echo "[3/4] Creo le icone..."
"$BIN/registra-trascrivi" collegamenti

echo "[4/4] Scarico i modelli per la trascrizione (circa 1,7 GB)..."
"$BIN/registra-trascrivi" prepara || echo "Non riuscito: verranno scaricati alla prima trascrizione."

echo
echo "FATTO. Apri «Registra e trascrivi» dal menu delle applicazioni o dal desktop."
