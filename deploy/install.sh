#!/usr/bin/env bash
# Shorts Autopilot – Installation auf einem Ubuntu-Server (z. B. Oracle Cloud Always Free)
# Aufruf im Projektordner:  bash deploy/install.sh
set -euo pipefail
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${PORT:-8080}"
TZ_NAME="${TZ_NAME:-Europe/Berlin}"
USER_NAME="$(whoami)"
cd "$APP_DIR"

echo "==> Zeitzone $TZ_NAME"
sudo timedatectl set-timezone "$TZ_NAME" || true

echo "==> Pakete (ffmpeg, Python)"
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq ffmpeg python3-venv python3-pip git curl

if ! swapon --show | grep -q .; then
  echo "==> 4 GB Swap anlegen"
  sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile
  sudo mkswap /swapfile >/dev/null && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "==> Python-Umgebung"
python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

bash deploy/tools.sh

echo "==> Whisper-Modell vorab laden (einmalig, ein paar Minuten)"
.venv/bin/python -c "from faster_whisper import WhisperModel; WhisperModel('small', compute_type='int8')" || true

echo "==> Dienst einrichten (startet automatisch, auch nach Neustart)"
sudo tee /etc/systemd/system/shorts-autopilot.service >/dev/null <<UNIT
[Unit]
Description=Shorts Autopilot
After=network-online.target
Wants=network-online.target

[Service]
User=$USER_NAME
WorkingDirectory=$APP_DIR
Environment=PYTHONUNBUFFERED=1
Environment=PORT=$PORT
ExecStart=$APP_DIR/.venv/bin/python app.py --lan
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now shorts-autopilot

echo "==> Tailscale (private Verbindung Handy ↔ Server)"
if ! command -v tailscale >/dev/null; then
  curl -fsSL https://tailscale.com/install.sh | sh
fi
# App nur über Tailscale erreichbar machen (öffentlich bleibt der Port zu)
sudo iptables -C INPUT -i tailscale0 -p tcp --dport "$PORT" -j ACCEPT 2>/dev/null \
  || sudo iptables -I INPUT -i tailscale0 -p tcp --dport "$PORT" -j ACCEPT
command -v netfilter-persistent >/dev/null && sudo netfilter-persistent save >/dev/null 2>&1 || true
if ! tailscale ip -4 >/dev/null 2>&1; then
  echo
  echo ">>> Jetzt den folgenden Link öffnen und mit deinem Tailscale-Konto anmelden:"
  sudo tailscale up
fi

sleep 3
TS_IP="$(tailscale ip -4 2>/dev/null | head -1)"
PW="$(.venv/bin/python -c "from shorts import config as C; print(C.load()['web']['password'])")"
echo
echo "════════════════════════════════════════════════════════"
echo "  ✅ Shorts Autopilot läuft."
echo "  📱 Am Handy (Tailscale-App an):  http://$TS_IP:$PORT"
echo "  🔑 Passwort: $PW"
echo "  Logs ansehen:  journalctl -u shorts-autopilot -f"
echo "  Update:        bash deploy/update.sh"
echo "════════════════════════════════════════════════════════"
