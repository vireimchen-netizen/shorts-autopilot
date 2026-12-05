#!/usr/bin/env bash
# KI-Werkzeuge für animierte Shorts einrichten: Ollama (Skript-KI), Piper (Stimme) + Stimmdatei.
# Aufruf: bash deploy/ai_tools.sh <ollama-modell> <stimme> <arbeitsordner>
set -uo pipefail
cd "$(dirname "$0")/.."
MODEL="${1:-qwen2.5:7b}"
VOICE="${2:-en_US-ryan-high}"
WORK="${3:-./data}"
PY="${PY:-.venv/bin/python}"
[ -x "$PY" ] || PY=python3

echo "==> Ollama (lokale KI für die Skripte)"
if ! command -v ollama >/dev/null 2>&1; then
  if curl -fsSL https://ollama.com/install.sh | sudo -n sh >/tmp/ollama_install.log 2>&1; then
    echo "    installiert"
  else
    echo "    ⚠ Installation fehlgeschlagen (Details: /tmp/ollama_install.log). Auf dem Server einmal ausführen:"
    echo "      curl -fsSL https://ollama.com/install.sh | sh"
  fi
fi
if command -v ollama >/dev/null 2>&1; then
  systemctl is-active --quiet ollama || sudo -n systemctl enable --now ollama >/dev/null 2>&1 || true
  for i in $(seq 1 20); do curl -fs http://127.0.0.1:11434/api/tags >/dev/null && break; sleep 2; done
  echo "==> Lade KI-Modell $MODEL (einmalig einige GB, dauert ein paar Minuten)"
  if ollama pull "$MODEL" 2>&1 | grep -vE "pulling [0-9a-f]+|^\s*$" | tail -3; then
    echo "    Modell bereit"
  fi
fi

echo "==> Piper (Stimme)"
"$PY" -m pip install -q -U piper-tts && echo "    piper-tts $("$PY" -m pip show piper-tts | awk '/^Version:/{print $2}')"

echo "==> Kokoro (natürlichere Stimmen)"
"$PY" -m pip install -q -U kokoro-onnx && echo "    kokoro-onnx $("$PY" -m pip show kokoro-onnx | awk '/^Version:/{print $2}')" \
  || echo "    ⚠ kokoro-onnx konnte nicht installiert werden – Piper-Stimmen gehen weiterhin"
mkdir -p "$WORK/voices/kokoro"
KBASE="https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
for F in kokoro-v1.0.int8.onnx voices-v1.0.bin; do
  if [ ! -s "$WORK/voices/kokoro/$F" ]; then
    curl -fsSL -o "$WORK/voices/kokoro/$F.part" "$KBASE/$F" && mv "$WORK/voices/kokoro/$F.part" "$WORK/voices/kokoro/$F" \
      && echo "    $F heruntergeladen" || { echo "    ⚠ $F: Download fehlgeschlagen"; rm -f "$WORK/voices/kokoro/$F.part"; }
  else
    echo "    $F vorhanden"
  fi
done

# Piper-Stimme (auch als Ersatz, falls Kokoro nicht läuft)
case "$VOICE" in kokoro:*) VOICE="en_US-ryan-high";; esac
echo "==> Stimme $VOICE"
mkdir -p "$WORK/voices"
LOC="${VOICE%%-*}"; REST="${VOICE#*-}"; NAME="${REST%-*}"; Q="${REST##*-}"; LANG="${LOC%%_*}"
BASE="https://huggingface.co/rhasspy/piper-voices/resolve/main/$LANG/$LOC/$NAME/$Q/$VOICE"
if [ ! -s "$WORK/voices/$VOICE.onnx" ]; then
  curl -fsSL -o "$WORK/voices/$VOICE.onnx" "$BASE.onnx" && curl -fsSL -o "$WORK/voices/$VOICE.onnx.json" "$BASE.onnx.json" \
    && echo "    heruntergeladen" || { echo "    ⚠ Download fehlgeschlagen"; rm -f "$WORK/voices/$VOICE.onnx"; }
else
  echo "    vorhanden"
fi
echo "==> Fertig. Jetzt unter Einstellungen → Diagnose prüfen."
