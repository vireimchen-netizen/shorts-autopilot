#!/usr/bin/env bash
# Hält die YouTube-Download-Werkzeuge aktuell (YouTube ändert sich ständig).
# Wird von install.sh, update.sh, dem Update-Knopf und nachts automatisch aufgerufen.
set -uo pipefail
cd "$(dirname "$0")/.."
PY="${PY:-.venv/bin/python}"
[ -x "$PY" ] || PY=python3

# Eigene globale Skills nach ~/.claude/skills/ übernehmen (Liste: global-skills/auto-sync.txt)
"$PY" deploy/sync_skills.py || true

# Deno: JavaScript-Laufzeit, die yt-dlp für YouTube braucht
if ! command -v deno >/dev/null 2>&1 && [ ! -x /usr/local/bin/deno ]; then
  echo "==> Installiere Deno (für YouTube-Downloads)"
  command -v unzip >/dev/null 2>&1 || sudo -n apt-get install -y -qq unzip >/dev/null 2>&1 || true
  if curl -fsSL https://deno.land/install.sh | sudo -n env DENO_INSTALL=/usr/local sh -s -- -y >/dev/null 2>&1; then
    echo "    Deno installiert: $(/usr/local/bin/deno --version | head -1)"
  else
    echo "    ⚠ Deno konnte nicht automatisch installiert werden. Auf dem Server einmal ausführen:"
    echo "      curl -fsSL https://deno.land/install.sh | sudo DENO_INSTALL=/usr/local sh -s -- -y"
  fi
fi

echo "==> Aktualisiere yt-dlp"
"$PY" -m pip install -q -U "yt-dlp[default]" && "$PY" -m yt_dlp --version | sed 's/^/    yt-dlp /'
