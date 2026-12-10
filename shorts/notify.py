"""Push-Benachrichtigung aufs Handy über ntfy.sh – kostenlos, ohne Konto.
App „ntfy“ (Android/iOS) installieren und das gleiche Thema abonnieren."""
import time

import requests

_sent = {}  # Fehlermeldung → Zeitpunkt (gleiche Meldung höchstens alle 6 h)


def push(cfg, title, message, tags="movie_camera", priority=3, path="/?tab=clips"):
    n = cfg.get("notify") or {}
    topic = (n.get("ntfy_topic") or "").strip()
    if not topic:
        return
    body = {"topic": topic, "title": title, "message": message,
            "tags": [tags], "priority": priority}
    if n.get("app_url"):
        body["click"] = n["app_url"].rstrip("/") + path
    try:  # JSON-Variante: Umlaute & Emojis funktionieren zuverlässig
        requests.post("https://ntfy.sh/", json=body, timeout=15)
    except Exception as ex:  # noqa: BLE001
        print(f"  (Push fehlgeschlagen: {ex})")


def push_error(cfg, message):
    """Fehler melden – aber dieselbe Meldung nicht öfter als alle 6 Stunden."""
    key = message[:120]
    if time.time() - _sent.get(key, 0) < 6 * 3600:
        return
    _sent[key] = time.time()
    push(cfg, "⚠️ Shorts Autopilot braucht dich", message, "warning", priority=4)
