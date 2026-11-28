"""Diagnose: sammelt alles, was zur Fehlersuche gebraucht wird – ohne Geheimnisse (keine Tokens/Passwörter)."""
import os
import platform
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

from . import config as C
from . import storage

APP_DIR = Path(__file__).resolve().parent.parent


def _cmd(*args, timeout=30):
    try:
        r = subprocess.run(list(args), capture_output=True, text=True, timeout=timeout)
        return (r.stdout or r.stderr).strip().splitlines()[0] if (r.stdout or r.stderr) else f"(Exit {r.returncode})"
    except FileNotFoundError:
        return "❌ nicht installiert"
    except Exception as ex:  # noqa: BLE001
        return f"❌ {ex}"


def _pkg(name):
    try:
        from importlib.metadata import version
        return version(name)
    except Exception:  # noqa: BLE001
        return "❌ nicht installiert"


def _mem():
    try:
        info = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
        total = int(info["MemTotal"].split()[0]) * 1024
        avail = int(info["MemAvailable"].split()[0]) * 1024
        return f"{storage.fmt(avail)} frei von {storage.fmt(total)}"
    except Exception:  # noqa: BLE001
        return "?"


def run(cfg, db):
    wd = C.work_dir(cfg)
    p = print
    p("🩺 DIAGNOSE – bitte komplett kopieren und an Claude schicken")
    p("=" * 60)
    p(f"Zeit:            {time.strftime('%d.%m.%Y %H:%M:%S %Z')}")
    try:
        ver = (APP_DIR / "VERSION").read_text().strip()
    except OSError:
        ver = "?"
    rev = _cmd("git", "-C", str(APP_DIR), "rev-parse", "--short", "HEAD")
    p(f"App-Version:     {ver} ({rev})")
    p(f"System:          {platform.platform()} · {platform.machine()}")
    p(f"CPU-Kerne:       {os.cpu_count()} · RAM: {_mem()}")
    u = storage.usage(cfg)
    p(f"Speicher:        {storage.fmt(u['free'])} frei von {storage.fmt(u['total'])} ({u['used_pct']} % belegt)")
    p(f"Python:          {sys.version.split()[0]} ({sys.executable})")

    p("\n── Werkzeuge ──")
    p(f"ffmpeg:          {_cmd('ffmpeg', '-version')}")
    deno = shutil.which("deno") or ("/usr/local/bin/deno" if Path("/usr/local/bin/deno").exists() else None)
    p(f"deno:            {_cmd(deno, '--version') if deno else '❌ nicht installiert (für YouTube-Downloads nötig)'}")
    p(f"yt-dlp:          {_pkg('yt-dlp')}")
    p(f"yt-dlp-ejs:      {_pkg('yt-dlp-ejs')}")
    p(f"faster-whisper:  {_pkg('faster-whisper')} · Modell: {cfg['clips']['whisper_model']}")
    p(f"opencv:          {_pkg('opencv-python-headless')}")

    p("\n── YouTube-Download-Test ──")
    from . import sources
    sources.COOKIES_PATH = str(wd / "tokens" / "youtube_cookies.txt")
    p(f"Cookies:         {'✓ vorhanden' if sources.cookies_file() else '– keine'}")
    test = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
    try:
        import yt_dlp
        with yt_dlp.YoutubeDL(sources._opts(skip_download=True)) as ydl:
            inf = ydl.extract_info(test, download=False)
        fmts = inf.get("formats") or []
        vids = [f for f in fmts if f.get("vcodec") not in (None, "none")]
        p(f"Info abrufen:    ✓ „{inf.get('title')}“")
        p(f"Formate:         {len(fmts)} gesamt, {len(vids)} mit Video"
          + ("  ✓" if vids else "  ❌ keine Video-Formate → Download würde scheitern"))
    except Exception as ex:  # noqa: BLE001
        msg = str(ex)
        p(f"Info abrufen:    ❌ {msg[:400]}")
        if "not a bot" in msg or "Sign in" in msg:
            p("                 → YouTube sperrt die Server-Adresse. Lösung: Cookies hochladen (Einstellungen).")

    p("\n── Echter Download-Test (kleines Testvideo, je YouTube-Client) ──")
    import tempfile
    sources.STATE_FILE = str(wd / "tokens" / "yt_client.txt")
    good = sources._good_client()
    p(f"Gemerkter Client: {good or '– noch keiner'}")
    working = []
    for client in sources.CLIENTS:
        with tempfile.TemporaryDirectory() as tmp:
            try:
                sources.download(test, Path(tmp), clients=[client], fmt="w/wv*+wa")
                working.append(client)
                p(f"  {client:11} ✓ Download klappt")
            except Exception as ex:  # noqa: BLE001
                m = str(ex)
                reason = "403 gesperrt" if "403" in m or "blockiert" in m else m.replace("\n", " ")[:90]
                p(f"  {client:11} ❌ {reason}")
    if working:
        if good not in working:
            sources._remember(working[0])
            p(f"→ Die App nutzt ab jetzt „{working[0]}“.")
        else:
            p(f"→ Alles gut, die App nutzt „{good}“.")
    else:
        p("→ Alle Varianten gesperrt. Lösung: Cookies eines Zweit-Google-Kontos hochladen (Einstellungen).")

    p("\n── Freie Videoquellen ──")
    from . import providers
    for key, label in providers.PROVIDERS.items():
        try:
            items = providers.search(key, "robot", n=2)
            ex_ = f" – z. B. „{items[0]['title'][:50]}“ ({items[0]['license']})" if items else ""
            p(f"{label:18} ✓ erreichbar, {len(items)} Treffer{ex_}")
        except Exception as ex:  # noqa: BLE001
            p(f"{label:18} ❌ {str(ex)[:120]}")

    p("\n── Letzte fehlgeschlagene Downloads ──")
    rows = db.q("SELECT video_id, failed_at, reason FROM failed ORDER BY failed_at DESC LIMIT 5")
    for r in rows:
        p(f"{time.strftime('%d.%m. %H:%M', time.localtime(r['failed_at']))}  {r['video_id']}: {r['reason'][:200]}")
    if not rows:
        p("– keine")

    p("\n── Themen & Konten ──")
    for t in cfg["topics"]:
        i = t["inputs"]
        p(f"Thema „{t['name']}“: {len(i['search_queries'])} Suchbegriffe, {len(i['channels'])} Kanäle, "
          f"{len(i['videos'])} Videos")
    from . import upload as up
    for o in cfg["outputs"]:
        if o["type"] == "youtube":
            ok = "✓ Token vorhanden" if up.token_path(wd, o["name"]).exists() else "❌ nicht verbunden"
        else:
            ok = "✓ Token eingetragen" if o.get("access_token") else "❌ kein Token"
        p(f"{o['type']:9} {o['name']}: {ok}, Thema={o.get('topic')}, aktiv={o.get('enabled', True)}")
    if not cfg["outputs"]:
        p("– keine Konten")

    p("\n── Einstellungen ──")
    up_ = cfg["upload"]
    p(f"Freigabe nötig: {up_.get('require_approval')} · verteilt: {up_.get('spread')} "
      f"(alle {up_.get('gap_hours')} h, {up_.get('window')}) · YouTube-Limit/Tag: {up_.get('youtube_daily_limit')}")
    sc = cfg.get("schedule") or {}
    p(f"Zeitplan: {'an' if sc.get('enabled') else 'aus'} {sc.get('times')} · "
      f"Push: {'an' if (cfg.get('notify') or {}).get('ntfy_topic') else 'aus'} · "
      f"Suche: {cfg['discovery'].get('sort')} · ausführliches Protokoll: {cfg.get('debug', False)}")
    n = {r["status"]: r["n"] for r in db.q("SELECT status, COUNT(*) n FROM clips GROUP BY status")}
    p(f"Clips: {n} · Uploads gesamt: {db.q('SELECT COUNT(*) n FROM uploads')[0]['n']}")
    p("=" * 60)


def format_exc():
    return traceback.format_exc()
