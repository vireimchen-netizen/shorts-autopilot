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

    p("\n── Freigegebenes Material ──")
    key = (cfg.get("google") or {}).get("api_key", "")
    p(f"Google-API-Schlüssel: {'✓ hinterlegt' if key else '– keiner (nur für Drive-Ordner nötig)'}")
    any_m = False
    for t in cfg["topics"]:
        for m in t["inputs"].get("material", []):
            any_m = True
            from . import providers as pv
            try:
                if pv.drive_ids(m["url"])[0]:
                    files = pv.drive_list(m["url"], key)
                    done = sum(1 for f in files if db.source_done("gd_" + f["id"], t["name"]))
                    p(f"{(m.get('label') or m['url'])[:40]:40} ✓ {len(files)} Videos, {done} schon verarbeitet")
                else:
                    p(f"{(m.get('label') or m['url'])[:40]:40} ✓ Datei-Link")
            except Exception as ex:  # noqa: BLE001
                p(f"{(m.get('label') or m['url'])[:40]:40} ❌ {str(ex)[:120]}")
    if not any_m:
        p("– keine Material-Quellen eingetragen")

    p("\n── Freie Videoquellen ──")
    from . import providers
    for key, label in providers.PROVIDERS.items():
        try:
            items = providers.search(key, "robot", n=2)
            ex_ = f" – z. B. „{items[0]['title'][:50]}“ ({items[0]['license']})" if items else ""
            p(f"{label:18} ✓ erreichbar, {len(items)} Treffer{ex_}")
        except Exception as ex:  # noqa: BLE001
            p(f"{label:18} ❌ {str(ex)[:120]}")

    p("\n── Animierte Shorts ──")
    from . import animated
    st = animated.settings(cfg)
    try:
        import requests as rq
        tags = rq.get(f"{animated.OLLAMA}/api/tags", timeout=5).json().get("models", [])
        names = [m.get("name", "") for m in tags]
        has = any(n == st["model"] or n.startswith(st["model"] + ":") or n.split(":")[0] == st["model"] for n in names)
        p(f"Ollama (KI):     ✓ läuft · Modelle: {', '.join(names) or '–'}"
          + ("" if has else f"  ❌ „{st['model']}“ fehlt → KI-Werkzeuge installieren"))
    except Exception:  # noqa: BLE001
        p("Ollama (KI):     ❌ nicht erreichbar → Einstellungen → „KI-Werkzeuge installieren“")
    p(f"Piper (Stimme):  {_pkg('piper-tts')}")
    p(f"Kokoro:          {_pkg('kokoro-onnx')} · Modelldateien: "
      + ("✓" if all((animated.kokoro_dir(cfg) / f).exists() for f in animated.KOKORO_FILES.values()) else "❌ fehlen"))
    p(f"Gewählte Stimme: {animated.VOICES.get(st['voice'], st['voice'])} → "
      + ("✓ bereit" if animated.tts_ready(cfg) else "❌ fehlt → KI-Werkzeuge installieren"))
    p(f"Bilder-Modus:    {'KI-Bilder pro Szene' if st['visual_mode'] == 'ai' else 'Stock-Videos'}")
    try:
        import requests as rq
        r = rq.get("https://image.pollinations.ai/prompt/futuristic%20robot?width=64&height=64&nologo=true&seed=1",
                   timeout=90, headers={"User-Agent": "ShortsAutopilot"})
        okimg = r.ok and r.content[:3] in (b"\xff\xd8\xff", b"\x89PN")
        p(f"Pollinations:    {'✓ Testbild erzeugt' if okimg else '❌ HTTP ' + str(r.status_code)}")
    except Exception as ex:  # noqa: BLE001
        p(f"Pollinations:    ❌ {str(ex)[:80]}")
    a_ = cfg.get("animated") or {}
    if a_.get("cf_token"):
        try:
            import requests as rq
            r = rq.get("https://api.cloudflare.com/client/v4/user/tokens/verify",
                       headers={"Authorization": f"Bearer {a_['cf_token']}"}, timeout=15).json()
            p(f"Cloudflare:      {'✓ Token gültig' if r.get('success') else '❌ ' + str(r.get('errors'))[:80]}")
            import tempfile
            from . import imagegen
            with tempfile.TemporaryDirectory() as tmp:
                try:
                    imagegen.cloudflare("a friendly futuristic robot, studio light", Path(tmp) / "t.jpg", 1,
                                        a_.get("cf_account", ""), a_["cf_token"])
                    p("Cloudflare-Bild:  ✓ Testbild erzeugt")
                except Exception as ex:  # noqa: BLE001
                    p(f"Cloudflare-Bild:  ❌ {str(ex)[:200]}")
        except Exception as ex:  # noqa: BLE001
            p(f"Cloudflare:      ❌ {str(ex)[:80]}")
    else:
        p("Cloudflare:      – nicht eingerichtet (optional)")
    mus = [f for f in animated.music_dir(cfg).glob('*')] if animated.music_dir(cfg).exists() else []
    p(f"Musik:           {len(mus)} Stück(e) · Lautstärke {round(st['music_volume'] * 100)} % · Schnitt alle {st['cut_seconds']} s")
    from . import news
    for t in cfg["topics"]:
        for fd in t["inputs"].get("feeds", []):
            try:
                items = news.fetch(fd["url"])
                p(f"Feed {(fd.get('label') or fd['url'])[:34]:34} ✓ {len(items)} Meldungen – neueste: „{items[0]['title'][:40]}“" if items
                  else f"Feed {(fd.get('label') or fd['url'])[:34]:34} ⚠ leer")
            except Exception as ex:  # noqa: BLE001
                p(f"Feed {(fd.get('label') or fd['url'])[:34]:34} ❌ {str(ex)[:80]}")
    if st["pexels_key"]:
        try:
            import requests as rq
            r = rq.get("https://api.pexels.com/videos/search", headers={"Authorization": st["pexels_key"]},
                       params={"query": "robot", "per_page": 1}, timeout=15)
            p(f"Pexels:          {'✓ Schlüssel gültig' if r.ok else '❌ HTTP ' + str(r.status_code)}")
        except Exception as ex:  # noqa: BLE001
            p(f"Pexels:          ❌ {str(ex)[:80]}")
    else:
        p("Pexels:          – kein Schlüssel")
    if st["pixabay_key"]:
        try:
            import requests as rq
            r = rq.get("https://pixabay.com/api/videos/", params={"key": st["pixabay_key"], "q": "robot", "per_page": 3},
                       timeout=15)
            p(f"Pixabay:         {'✓ Schlüssel gültig, ' + str(r.json().get('totalHits', 0)) + ' Treffer für „robot“' if r.ok else '❌ HTTP ' + str(r.status_code) + ' ' + r.text[:60]}")
        except Exception as ex:  # noqa: BLE001
            p(f"Pixabay:         ❌ {str(ex)[:80]}")
    else:
        p("Pixabay:         – kein Schlüssel")
    if not st["pexels_key"] and not st["pixabay_key"]:
        p("                 → ohne Schlüssel gibt es animierte Farbverläufe statt Videobildern")
    try:
        yt = animated._yt(cfg)
        r = yt.videos().list(part="id", id="jNQXAC9IVRw").execute()
        p(f"YouTube-API:     {'✓ Ideensuche möglich' if r.get('items') else '⚠ leere Antwort'}")
    except Exception as ex:  # noqa: BLE001
        p(f"YouTube-API:     ❌ {str(ex)[:120]}")
    try:
        import requests as rq
        r = rq.get("https://en.wikipedia.org/w/api.php", params={"action": "query", "format": "json", "meta": "siteinfo"},
                   headers=animated.UA, timeout=10)
        p(f"Wikipedia:       {'✓ erreichbar' if r.ok else '❌ HTTP ' + str(r.status_code)}")
    except Exception as ex:  # noqa: BLE001
        p(f"Wikipedia:       ❌ {str(ex)[:80]}")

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
