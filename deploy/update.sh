#!/usr/bin/env bash
# Neue Version einspielen (nach git pull oder neuem ZIP) und Dienst neu starten
set -euo pipefail
cd "$(dirname "$0")/.."
[ -d .git ] && git pull --ff-only || true
.venv/bin/pip install -q -r requirements.txt
bash deploy/tools.sh
sudo systemctl restart shorts-autopilot
echo "✅ Aktualisiert und neu gestartet."
