"""Findet beliebte, wiederverwendbare (Creative Commons) Videos und lädt sie herunter.

Rechtlicher Rahmen: Es werden nur Videos verarbeitet, die
  a) unter CC-BY stehen (YouTube-Filter videoLicense=creativeCommon) oder
  b) explizit als eigene/lizenzierte Inhalte markiert werden (--own).
Fremde, urheberrechtlich geschützte Videos ohne Erlaubnis erneut hochzuladen
führt zu Copyright-Strikes und Kanalsperren.
"""
from pathlib import Path

import os

import yt_dlp

# Optional: Cookies-Datei, falls YouTube den Server als „Bot“ blockiert (in der App hochladbar)
COOKIES_PATH = None  # wird von der Pipeline auf <work_dir>/tokens/youtube_cookies.txt gesetzt
DEBUG = False        # ausführliches Protokoll (Einstellungen → Diagnose)


def cookies_file():
    for p in (os.environ.get("YTDLP_COOKIES"), COOKIES_PATH, "data/youtube_cookies.txt"):
        if p and os.path.exists(p):
            return str(p)
    return None


def _opts(**kw):
    o = {"quiet": True, "no_warnings": not DEBUG, **kw}
    ck = cookies_file()
    if ck:
        o["cookiefile"] = ck
    return o

CC_MARKERS = ("creative commons",)


def _search(query, n, sort="relevance"):
    from urllib.parse import quote_plus
    opts = _opts(extract_flat=True, skip_download=True)
    # YouTube-Suchfilter „Creative Commons“: EgIwAQ== (passendste zuerst) bzw. CAMSAjAB (meiste Aufrufe)
    sp = "CAMSAjAB" if sort == "views" else "EgIwAQ%3D%3D"
    url = f"https://www.youtube.com/results?search_query={quote_plus(query)}&sp={sp}"
    with yt_dlp.YoutubeDL(opts) as ydl:
        res = ydl.extract_info(url, download=False)
    return [e for e in (res.get("entries") or [])[: n * 5] if e.get("id")]


def info(url):
    with yt_dlp.YoutubeDL(_opts(skip_download=True)) as ydl:
        return ydl.extract_info(url, download=False)


def is_reusable(inf):
    lic = (inf.get("license") or "").lower()
    return any(m in lic for m in CC_MARKERS)


def channel_videos(url, n):
    """Beliebteste Videos eines Kanals (Eingang „Kanal“)."""
    url = url.rstrip("/")
    if not url.endswith("/videos"):
        url += "/videos"
    opts = _opts(extract_flat=True, skip_download=True, playlistend=60)
    with yt_dlp.YoutubeDL(opts) as ydl:
        res = ydl.extract_info(url, download=False)
    ents = [e for e in (res.get("entries") or []) if e.get("id")]
    ents.sort(key=lambda e: -(e.get("view_count") or 0))
    return [f"https://www.youtube.com/watch?v={e['id']}" for e in ents[: n * 3]]


def discover(cfg, db, queries, topic=None):
    d = cfg["discovery"]
    found = []
    for q in queries:
        try:
            results = _search(q, d["max_videos_per_run"], d.get("sort", "relevance"))
        except Exception as ex:  # noqa: BLE001
            print(f"  ✗ Suche „{q}“ fehlgeschlagen: {str(ex)[:150]}")
            continue
        for e in results:
            if db.source_done(e["id"], topic) or any(f["id"] == e["id"] for f in found):
                continue
            if db.recently_failed(e["id"]):  # Download kürzlich gescheitert → eine Woche Pause
                continue
            try:
                inf = info(f"https://www.youtube.com/watch?v={e['id']}")
            except Exception as ex:  # noqa: BLE001
                print(f"  übersprungen {e['id']}: {ex}")
                continue
            if not is_reusable(inf):
                continue
            if (inf.get("view_count") or 0) < d["min_views"]:
                continue
            if (inf.get("duration") or 0) > d["max_duration_min"] * 60:
                continue
            found.append(inf)
            print(f"  ✓ {inf['title']} ({inf.get('view_count'):,} Aufrufe, CC-BY)")
            if len(found) >= d["max_videos_per_run"]:
                return found
    return found


# YouTube sperrt Videodateien je nach „Client“ unterschiedlich (v. a. bei Cloud-Servern).
# Reihenfolge der Versuche; der zuletzt erfolgreiche wird gemerkt und zuerst probiert.
CLIENTS = ["default", "tv_simply", "tv", "mweb", "web_safari", "android_vr", "ios"]
STATE_FILE = None  # <work_dir>/tokens/yt_client.txt (von der Pipeline gesetzt)


def _client_opts(client, **kw):
    o = _opts(**kw)
    if client != "default":
        o["extractor_args"] = {"youtube": {"player_client": [client]}}
    return o


def _good_client():
    try:
        c = Path(STATE_FILE).read_text().strip() if STATE_FILE else ""
        return c if c in CLIENTS else None
    except OSError:
        return None


def _remember(client):
    if STATE_FILE:
        try:
            Path(STATE_FILE).parent.mkdir(parents=True, exist_ok=True)
            Path(STATE_FILE).write_text(client)
        except OSError:
            pass


def _blocked(msg):
    return any(k in msg for k in ("403", "Forbidden", "empty", "Sign in to confirm", "not a bot",
                                  "Requested format", "unavailable", "PO Token", "po_token"))


def _cleanup_partial(out_dir, vid):
    for f in Path(out_dir).glob(f"{vid}*"):
        if f.suffix in (".part", ".ytdl") or ".part" in f.name or f.name.endswith((".f137.mp4", ".f140.m4a")):
            f.unlink(missing_ok=True)


def download(url, out_dir: Path, clients=None, fmt=None):
    """Lädt ein Video; probiert bei Sperren automatisch andere YouTube-Clients durch."""
    out_dir.mkdir(parents=True, exist_ok=True)
    order = list(clients or CLIENTS)
    good = _good_client()
    if good and not clients:
        order.remove(good)
        order.insert(0, good)
    errors = []
    for client in order:
        opts = _client_opts(client, **{
            "format": fmt or "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]/b",
            "merge_output_format": "mp4",
            "outtmpl": str(out_dir / "%(id)s.%(ext)s"),
        })
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                inf = ydl.extract_info(url, download=True)
            path = out_dir / f"{inf['id']}.mp4"
            if not path.exists():  # z. B. .webm/.mkv bei manchen Clients
                cand = [f for f in out_dir.glob(f"{inf['id']}.*") if f.suffix in (".mp4", ".mkv", ".webm")]
                path = cand[0] if cand else path
            if path.exists() and path.stat().st_size > 10_000:
                if client != good and not clients:
                    print(f"    (Download klappt mit YouTube-Client „{client}“ – wird gemerkt)")
                    _remember(client)
                return inf, path
            errors.append(f"{client}: Datei leer")
        except Exception as ex:  # noqa: BLE001
            msg = str(ex)
            errors.append(f"{client}: {msg[:160]}")
            if not _blocked(msg):
                raise
        vid = url.rsplit("=", 1)[-1][:11]
        _cleanup_partial(out_dir, vid)
        if DEBUG:
            print(f"    · Client „{client}“ gesperrt: {errors[-1][len(client) + 2:][:120]}")
    raise RuntimeError(
        "YouTube blockiert den Download vom Server (alle Varianten probiert). Lösung: Cookies eines "
        "Zweit-Google-Kontos hochladen (Einstellungen → 🍪 YouTube-Downloads)."
        + ("\n    Details:\n    " + "\n    ".join(errors) if DEBUG else ""))
