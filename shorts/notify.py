"""Push-Benachrichtigung aufs Handy über ntfy.sh – kostenlos, ohne Konto.
App „ntfy“ (Android/iOS) installieren und das gleiche Thema abonnieren."""
import requests


def push(cfg, title, message, tags="movie_camera"):
    n = cfg.get("notify") or {}
    topic = (n.get("ntfy_topic") or "").strip()
    if not topic:
        return
    headers = {"Title": title.encode("utf-8"), "Tags": tags}
    if n.get("app_url"):
        headers["Click"] = n["app_url"].rstrip("/") + "/?tab=clips"
    try:
        requests.post(f"https://ntfy.sh/{topic}", data=message.encode("utf-8"),
                      headers=headers, timeout=15)
    except Exception as ex:  # noqa: BLE001
        print(f"  (Push fehlgeschlagen: {ex})")
