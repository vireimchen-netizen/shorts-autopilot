"""Ablauf: Eingänge verarbeiten → Clips → an alle aktiven Ausgänge hochladen → tracken."""
import json
import re
import time
from contextlib import contextmanager
from pathlib import Path

from . import config as C
from . import learn


NO_LICENSE = -1  # Rückgabewert: Video hat keine CC-Lizenz


def _is_youtube(url):
    return bool(re.search(r"(youtube\.com|youtu\.be)/", str(url)))


def _fetch_item(cfg, db, item, topic, quiet_skip):
    """Treffer aus Internet Archive / Commons / NASA herunterladen. → (inf, video, license) oder Code"""
    from . import providers
    if item.get("licensed") is False:
        print(f"✗ {item['title'][:80]}: Lizenz „{item.get('license') or 'unbekannt'}“ erlaubt keine Bearbeitung "
              "– übersprungen.")
        return NO_LICENSE
    if db.source_done(item["id"], topic):
        if not quiet_skip:
            print(f"• {item['title']}: schon verarbeitet")
        return 0
    url = providers.resolve(item)
    if not url:
        raise RuntimeError("keine passende Videodatei gefunden")
    ext = Path(url.split("?")[0]).suffix.lower()
    ext = ext if ext in (".mp4", ".webm", ".mkv", ".mov", ".ogv") else ".mp4"
    video = C.work_dir(cfg) / "sources" / f"{item['id']}{ext}"
    print(f"⬇ {item['title'][:80]} ({providers.PROVIDERS[item['provider']]}, {item['license']})")
    try:
        providers.download_file(url, video)
    except Exception as ex:
        db.add_failed(item["id"], ex)
        raise
    inf = {"id": item["id"], "title": item["title"], "channel": item.get("author"),
           "webpage_url": item.get("page"), "view_count": item.get("views")}
    return inf, video, f"{item['license']} – via {providers.PROVIDERS[item['provider']]}"


def process(cfg, db, src, license_, topic=None, quiet_skip=False):
    from . import highlights, render, sources
    wd = C.work_dir(cfg)
    sources.COOKIES_PATH = str(wd / "tokens" / "youtube_cookies.txt")
    sources.STATE_FILE = str(wd / "tokens" / "yt_client.txt")
    sources.DEBUG = bool(cfg.get("debug"))
    if isinstance(src, str) and src.startswith("http") and not _is_youtube(src):
        from . import providers
        item = providers.item_from_link(src)
        if item:
            src = item
        elif license_ != "own":
            raise RuntimeError("Bei direkten Datei-Links kann die Lizenz nicht geprüft werden – "
                               "nur mit „eigen/lizenziert“ möglich (wenn du die Rechte hast).")
        else:
            import hashlib
            vid_id = "url_" + hashlib.sha1(src.encode()).hexdigest()[:12]
            if db.source_done(vid_id, topic):
                print(f"• {src}: schon verarbeitet")
                return 0
            ext = Path(src.split("?")[0]).suffix.lower()
            video = wd / "sources" / f"{vid_id}{ext if ext in ('.mp4', '.webm', '.mkv', '.mov') else '.mp4'}"
            print(f"⬇ Lade {src[:90]}")
            providers.download_file(src, video)
            src = {"_direct": True, "inf": {"id": vid_id, "title": Path(src.split("?")[0]).stem or vid_id,
                                            "channel": "", "webpage_url": src}, "video": video}
    if isinstance(src, dict):
        if src.get("_direct"):
            inf, video, license_ = src["inf"], src["video"], src.get("license", "own")
        else:
            r = _fetch_item(cfg, db, src, topic, quiet_skip)
            if not isinstance(r, tuple):
                return r
            inf, video, license_ = r
    elif Path(src).exists():
        video = Path(src)
        inf = {"id": video.stem, "title": video.stem, "channel": "", "webpage_url": str(video)}
        license_ = "own"
    else:
        if license_ != "own":  # Lizenz vor dem Download prüfen
            pre = sources.info(src)
            if not sources.is_reusable(pre):
                if quiet_skip:
                    print(f"  · ohne CC: {pre.get('title', '')[:70]}")
                else:
                    print(f"✗ {pre.get('title')}: keine Creative-Commons-Lizenz – übersprungen "
                          "(„eigen/lizenziert“ nur für Videos, an denen du die Rechte hast).")
                return NO_LICENSE
            license_ = "CC BY (YouTube Creative Commons)"
        try:
            inf, video = sources.download(src, wd / "sources")
        except Exception as ex:
            vid = re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", src)
            if vid:
                db.add_failed(vid.group(1), ex)
            raise
    if db.source_done(inf["id"], topic):
        print(f"• {inf['title']}: schon verarbeitet")
        return 0
    print(f"▶ {inf['title']}\n  transkribiere …")
    cache = wd / "transcripts" / f"{inf['id']}.json"
    if cache.exists():
        d = json.loads(cache.read_text())
        words, lang = d["words"], d["lang"]
    else:
        words, lang = highlights.transcribe(video, cfg["clips"]["whisper_model"])
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"words": words, "lang": lang}))
    weights, pref = learn.learned_weights(db, topic)
    clips = highlights.find_clips(words, lang, video, cfg["clips"], weights, pref)
    db.add_source(inf, license_, video)
    if not cfg["clips"].get("hook_overlay", True):
        for c in clips:
            c["hook"] = None
    for n, c in enumerate(clips, 1):
        out = wd / "clips" / re.sub(r"[^\w-]+", "_", topic or "_") / f"{inf['id']}_{n}.mp4"
        print(f"  ✂ Clip {n}: {c['start']:.0f}-{c['end']:.0f}s  Score {c['score']:.1f}  „{c['title']}“")
        render.render_clip(video, words, c, out, cfg["clips"]["subtitle_style"],
                           cfg["clips"].get("hook_seconds", 3))
        db.add_clip(inf["id"], out, c, topic)
    return len(clips)


def recut(cfg, db, clip_id, start, end, hook):
    """Clip mit neuem Start/Ende und/oder Hook-Text neu rendern (Clip-Editor)."""
    from . import render
    row = db.q("SELECT c.*, s.local_path FROM clips c JOIN sources s ON s.video_id=c.source_id "
               "WHERE c.id=?", (clip_id,))
    if not row:
        raise RuntimeError("Clip nicht gefunden.")
    r = row[0]
    src = Path(r["local_path"] or "")
    if not r["local_path"] or not src.exists():
        raise RuntimeError("Das Originalvideo wurde schon aufgeräumt – Nachschneiden nicht mehr möglich. "
                           "(Einstellungen → Speicher: Originale länger behalten)")
    cache = C.work_dir(cfg) / "transcripts" / f"{r['source_id']}.json"
    words = json.loads(cache.read_text())["words"]
    start, end = max(0.0, float(start)), float(end)
    if end - start < 3:
        raise RuntimeError("Clip muss mindestens 3 Sekunden lang sein.")
    if end - start > 180:
        raise RuntimeError("Clip darf höchstens 180 Sekunden lang sein.")
    text = " ".join(w["word"].strip() for w in words if w["start"] >= start and w["end"] <= end)
    clip = {"start": start, "end": end, "hook": hook}
    print(f"✂ Schneide Clip neu: {start:.1f}–{end:.1f}s" + (f", Hook „{hook}“" if hook else ""))
    render.render_clip(src, words, clip, Path(r["path"]), cfg["clips"]["subtitle_style"],
                       cfg["clips"].get("hook_seconds", 3))
    feats = json.loads(r["features"] or "{}")
    feats["duration"] = round(end - start, 1)
    db.exec("UPDATE clips SET start=?, end=?, text=?, hook=?, features=? WHERE id=?",
            (start, end, text, hook, json.dumps(feats), clip_id))
    print("✅ Neu geschnitten.")


def _dbg(cfg):
    """Bei aktivem „ausführlichem Protokoll“ den kompletten Fehler-Verlauf ausgeben."""
    if cfg.get("debug"):
        import traceback
        print("    ── Details ──\n    " + traceback.format_exc().strip().replace("\n", "\n    "))


def _push_err(cfg, msg):
    from .notify import push_error
    push_error(cfg, msg)


def run_inputs(cfg, db, only_topic=None, phase="all", take_pool=False):
    """Alle Quellen aller Themen abarbeiten. phase: "research" = nur Skript-Liste füllen,
    "produce" = nur Shorts aus der Skript-Liste produzieren, "all" = beides."""
    from .notify import push
    before = db.q("SELECT COALESCE(MAX(id),0) n FROM clips")[0]["n"]
    for t in cfg["topics"]:
        if only_topic and t["name"] != only_topic:
            continue
        if phase == "research" and t.get("mode") != "animated":
            continue
        print(f"\n━━ Thema: {t['name']} ━━")
        _run_topic(cfg, db, t, phase, take_pool)
    if phase == "research":
        return
    new = db.q("SELECT topic, COUNT(*) n FROM clips WHERE id > ? GROUP BY topic", (before,))
    hint = post_hint(cfg)
    if not new and phase == "produce":
        push(cfg, "Heute kein neuer Short", "In der Skript-Liste war nichts Passendes – im Reiter „Skripte“ "
             "nachsehen oder selbst eins freigeben.", path="/?tab=scripts")
    if new:
        total = sum(r["n"] for r in new)
        detail = ", ".join(f"{r['topic']}: {r['n']}" for r in new)
        need = cfg["upload"].get("require_approval", True)
        best = db.q("SELECT id, title FROM clips WHERE id > ? ORDER BY score DESC LIMIT 1", (before,))
        if best and need:  # Tipp auf die Nachricht → Seite mit genau diesem Short und „Posten“-Knopf
            push(cfg, f"🎬 {best[0]['title'][:80]}",
                 f"{total} neue Short{'s' if total > 1 else ''} ({detail}) – tippen zum Ansehen & Freigeben{hint}",
                 path=f"/review/{best[0]['id']}")
        else:
            push(cfg, f"{total} neue Shorts" + (" warten auf Freigabe" if need else " erstellt"), detail)


def _run_topic(cfg, db, t, phase="all", take_pool=False):
    from . import sources
    inp, name = t["inputs"], t["name"]
    if t.get("mode") == "animated":
        from . import animated
        return animated.run_topic(cfg, db, t, _push_err, phase, take_pool)
    if t.get("mode") == "ballmusic":
        from . import ballmusic
        try:
            return ballmusic.run_topic(cfg, db, t, phase)
        except Exception as e:  # noqa: BLE001
            print(f"  ⚠ Kugel-Musik fehlgeschlagen: {e}")
            _push_err(cfg, f"Kugel-Musik „{name}“: {e}")
            return 0
    for v in inp["videos"]:
        if not v.get("done"):
            try:
                process(cfg, db, v["url"], v.get("license", "cc"), name)
                v["done"] = True
                C.save(cfg)
            except Exception as ex:  # noqa: BLE001
                print(f"✗ {v['url']}: {ex}")
                _dbg(cfg)
                _push_err(cfg, f"Video „{v['url'][-60:]}“ konnte nicht verarbeitet werden: {str(ex)[:150]}")
    for ch in inp["channels"]:
        print(f"📺 Kanal {ch['url']}")
        made, no_cc = 0, 0
        try:
            for url in sources.channel_videos(ch["url"], ch.get("max_videos", 2)):
                vid = url.rsplit("=", 1)[-1]
                if db.source_done(vid, name):
                    continue
                r = process(cfg, db, url, ch.get("license", "cc"), name, quiet_skip=True)
                if r == NO_LICENSE:
                    no_cc += 1
                    if no_cc >= 5 and not made:
                        print("✗ Dieser Kanal veröffentlicht offenbar keine Creative-Commons-Videos – "
                              "übersprungen. Tipp: Kanal entfernen oder nur mit Erlaubnis auf "
                              "„eigen/lizenziert“ stellen.")
                        break
                    continue
                no_cc = 0
                made += 1 if r and r > 0 else 0
                if made >= ch.get("max_videos", 2):
                    break
        except Exception as ex:  # noqa: BLE001
            print(f"✗ Kanal {ch['url']}: {ex}")
            _dbg(cfg)
            _push_err(cfg, f"Kanal {ch['url']} konnte nicht gelesen werden: {str(ex)[:150]}")
    for m in inp.get("material", []):
        _run_material(cfg, db, name, m)
    provs = inp.get("providers") or []
    if inp["search_queries"] and any(p != "youtube" for p in provs):
        _search_providers(cfg, db, t)
    if inp["search_queries"] and "youtube" in provs:
        sources.COOKIES_PATH = str(C.work_dir(cfg) / "tokens" / "youtube_cookies.txt")
        print("🔎 Suche Creative-Commons-Videos auf YouTube …")
        for inf in sources.discover(cfg, db, inp["search_queries"], name):
            try:
                process(cfg, db, inf["webpage_url"], "cc", name)
            except Exception as ex:  # noqa: BLE001
                print(f"✗ {inf.get('title')}: {ex}")
                _dbg(cfg)


def _run_material(cfg, db, topic, m):
    """Freigegebenes Material eines Clip-Programms: neue Videos aus Drive-Ordner / Dropbox- / Direkt-Link."""
    from . import providers
    url, credit = m["url"], (m.get("credit") or "").strip()
    lic = "Freigegeben" + (f": {credit}" if credit else "")
    key = (cfg.get("google") or {}).get("api_key", "")
    print(f"🤝 Material: {m.get('label') or url[:70]}")
    items = []
    try:
        kind, _ = providers.drive_ids(url)
        if kind:
            for f in providers.drive_list(url, key):
                items.append({"id": "gd_" + f["id"], "title": re.sub(r"\.\w+$", "", f.get("name", f["id"])),
                              "get": (lambda fid=f["id"]: lambda dst: providers.drive_download(fid, key, dst))(),
                              "ext": Path(f.get("name", "")).suffix.lower() or ".mp4"})
        else:
            direct = providers.dropbox_direct(url) or url
            import hashlib
            items.append({"id": "url_" + hashlib.sha1(url.encode()).hexdigest()[:12],
                          "title": Path(url.split("?")[0]).stem or "Video",
                          "get": (lambda u=direct: lambda dst: providers.download_file(u, dst))(),
                          "ext": Path(url.split("?")[0]).suffix.lower() or ".mp4"})
    except Exception as ex:  # noqa: BLE001
        print(f"  ✗ {str(ex)[:200]}")
        _dbg(cfg)
        _push_err(cfg, f"Material-Quelle „{m.get('label') or url[:50]}“: {str(ex)[:150]}")
        return
    want, made = int(m.get("per_run") or 2), 0
    new = [i for i in items if not db.source_done(i["id"], topic) and not db.recently_failed(i["id"])]
    print(f"  {len(items)} Videos gefunden, {len(new)} neu")
    for it in new[:want]:
        ext = it["ext"] if it["ext"] in (".mp4", ".mov", ".mkv", ".webm", ".m4v") else ".mp4"
        video = C.work_dir(cfg) / "sources" / f"{it['id']}{ext}"
        try:
            print(f"⬇ {it['title'][:80]}")
            it["get"](video)
            n = process(cfg, db, {"_direct": True, "license": lic, "video": video,
                                  "inf": {"id": it["id"], "title": it["title"], "channel": credit,
                                          "webpage_url": m.get("link") or ""}}, "own", topic)
            if n and m.get("hashtags"):
                db.exec("UPDATE clips SET hashtags=? WHERE source_id=? AND topic=?", (m["hashtags"], it["id"], topic))
            made += 1 if n else 0
        except Exception as ex:  # noqa: BLE001
            db.add_failed(it["id"], ex)
            print(f"  ✗ {it['title'][:60]}: {str(ex)[:150]}")
            _dbg(cfg)


def _search_providers(cfg, db, t):
    """Suchbegriffe in Internet Archive / Commons / NASA – abwechselnd, bis genug Videos verarbeitet sind."""
    from . import providers
    inp, name, d = t["inputs"], t["name"], cfg["discovery"]
    provs = [p for p in inp.get("providers", []) if p in providers.PROVIDERS]
    want = int(d.get("max_videos_per_run", 2))
    max_sec = float(d.get("max_duration_min", 90)) * 60
    print("🔎 Suche in: " + ", ".join(providers.PROVIDERS[p] for p in provs))
    made, seen = 0, set()
    for q in inp["search_queries"]:
        for p in provs:
            if made >= want:
                return
            try:
                items = providers.search(p, q, n=5)
            except Exception as ex:  # noqa: BLE001
                print(f"  ✗ {providers.PROVIDERS[p]} – Suche „{q}“ fehlgeschlagen: {str(ex)[:120]}")
                _dbg(cfg)
                continue
            for it in items:
                if it["id"] in seen or db.source_done(it["id"], name) or db.recently_failed(it["id"]):
                    continue
                seen.add(it["id"])
                dur = it.get("duration")
                if dur and (dur < 60 or dur > max_sec):
                    continue
                try:
                    if process(cfg, db, it, "cc", name, quiet_skip=True) > 0:
                        made += 1
                        break  # nächste Quelle/Suchbegriff → mehr Abwechslung
                except Exception as ex:  # noqa: BLE001
                    print(f"  ✗ {it['title'][:70]}: {str(ex)[:150]}")
                    _dbg(cfg)
    if not made:
        print("  Keine neuen passenden Videos gefunden – andere/weitere Suchbegriffe probieren.")


def youtube_today(db):
    """YouTube-Uploads seit Mitternacht (alle Kanäle teilen sich ein Google-Kontingent)."""
    midnight = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
    return db.q("SELECT COUNT(*) n FROM uploads WHERE platform LIKE 'youtube:%' AND uploaded_at>=?",
                (midnight,))[0]["n"]


def in_window(cfg):
    m = re.match(r"(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})", cfg["upload"].get("window") or "")
    if not m:
        return True
    a, b = int(m[1]) * 60 + int(m[2]), int(m[3]) * 60 + int(m[4])
    t = time.localtime()
    now = t.tm_hour * 60 + t.tm_min
    return a <= now < b if a <= b else (now >= a or now < b)


def _err_text(o, ex):
    txt = str(ex)
    if "invalid_grant" in txt or "RefreshError" in type(ex).__name__ or "nicht verbunden" in txt:
        return (f"YouTube-Login für „{o['name']}“ ist abgelaufen oder fehlt – in der App unter "
                "Konten auf „Neu verbinden“ tippen.")
    if o["type"] == "instagram" and ("OAuth" in txt or "token" in txt.lower()):
        return f"Instagram-Token für „{o['name']}“ ist ungültig oder abgelaufen – im Reiter „Konten“ erneuern."
    if "quotaExceeded" in txt:
        return "YouTube-Tageskontingent ist aufgebraucht – morgen geht es automatisch weiter."
    return f"Upload zu „{o['name']}“ fehlgeschlagen: {txt[:200]}"


@contextmanager
def _upload_lock(cfg):
    """Immer nur ein Upload-Lauf gleichzeitig (Posten-Knopf, `agent post`, verteiltes Posten) – sonst sehen zwei Läufe
    denselben freigegebenen Clip und er landet doppelt auf dem Kanal."""
    try:
        import fcntl
    except ImportError:  # Windows: ohne Dateisperre
        yield
        return
    with open(C.work_dir(cfg) / "upload.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def upload(cfg, db, only=None, clip_ids=None, limit=None, quiet=False):
    """Freigegebene Clips hochladen. limit = max. Clips je Konto (Standard: max_uploads_per_run)."""
    with _upload_lock(cfg):  # offene Clips erst NACH dem Warten lesen: was der andere Lauf gepostet hat, fällt weg
        return _upload(cfg, db, only, clip_ids, limit, quiet)


def _upload(cfg, db, only, clip_ids, limit, quiet):
    from . import upload as up
    from .notify import push, push_error
    u, wd = cfg["upload"], C.work_dir(cfg)
    yt_limit = int(u.get("youtube_daily_limit", 6))
    total = 0
    for o in cfg["outputs"]:
        if not o.get("enabled", True) or (only and o["name"] != only):
            continue
        key = f"{o['type']}:{o['name']}"
        tags = o.get("hashtags") or u["hashtags"]
        try:
            pending = db.pending_clips(key, u.get("require_approval", True), o.get("topic"),
                                  o.get("language"))
            if clip_ids:
                pending = [c for c in pending if c["id"] in clip_ids]
            pending = pending[: (limit or u["max_uploads_per_run"])]
            if not pending:
                continue
            yt = up.youtube_client(wd, o["name"], interactive=False) if o["type"] == "youtube" else None
            for c in pending:
                if o["type"] == "youtube":
                    if youtube_today(db) >= yt_limit:
                        print(f"⏸ YouTube-Tageslimit erreicht ({yt_limit}) – Rest folgt morgen.")
                        break
                    rid = up.upload_youtube(yt, dict(c), o.get("privacy") or u["privacy"], tags)
                    print(f"  ⬆ {o['name']}: https://youtube.com/shorts/{rid}")
                else:
                    rid = up.upload_instagram(o, dict(c), tags)
                    print(f"  ⬆ {o['name']} (Instagram): {rid}")
                db.add_upload(c["id"], key, rid)
                total += 1
                thumb = up._features(dict(c)).get("thumbnail")
                if thumb and o["type"] == "youtube":
                    try:  # Upload ist schon durch – ein Fehler hier darf ihn nicht als gescheitert melden
                        up.set_thumbnail(yt, rid, wd / thumb)
                        print("  🖼 Vorschaubild gesetzt")
                    except Exception as ex:  # noqa: BLE001
                        print(f"  ⚠ Vorschaubild nicht gesetzt: {str(ex)[:200]} – nachholen: "
                              f"agent thumbnail {rid} --to {o['name']} --file {thumb}")
        except Exception as ex:  # noqa: BLE001
            msg = _err_text(o, ex)
            print(f"✗ {msg}")
            _dbg(cfg)
            push_error(cfg, msg)
    if not quiet:
        if not total and u.get("require_approval", True):
            n = db.q("SELECT COUNT(*) n FROM clips WHERE status='suggested'")[0]["n"]
            if n:
                print(f"ℹ {n} Vorschläge warten auf deine Freigabe (Reiter „Vorschläge“).")
        print(f"{total} Uploads.")
    if total and not quiet:  # verteiltes Posten (quiet) soll nicht bei jedem Clip pingen
        push(cfg, f"{total} Short{'s' if total > 1 else ''} gepostet",
             "Details in der App unter „Vorschläge → Gepostet“.", "rocket")
    return total


def routine(cfg):
    """Tagesablauf (deutsche Zeit): research = Themen + Skripte, produce = Shorts bauen, post = Posten, stats."""
    sc = cfg.get("schedule") or {}
    if sc.get("mode") != "routine":
        return None
    return {"enabled": bool(sc.get("enabled")), "tz": sc.get("tz") or "Europe/Berlin",
            "research": sc.get("research") or [], "produce": sc.get("produce") or [],
            "post": sc.get("post") or [], "take_pool": bool(sc.get("take_pool", True))}


def local_now(cfg):
    """Uhrzeit HH:MM und Datum in der Zeitzone des Tagesablaufs (Standard: deutsche Zeit)."""
    from datetime import datetime
    tz = (routine(cfg) or {}).get("tz") or "Europe/Berlin"
    try:
        from zoneinfo import ZoneInfo
        now = datetime.now(ZoneInfo(tz))
    except Exception:  # noqa: BLE001
        now = datetime.now()
    return now.strftime("%H:%M"), now.strftime("%Y-%m-%d")


def post_hint(cfg):
    r = routine(cfg)
    if r and r["enabled"] and r["post"]:
        return " · gepostet wird um " + " / ".join(r["post"]) + " Uhr"
    return ""


def post_round(cfg, db):
    """Feste Post-Zeit: je aktivem Konto genau einen freigegebenen Short posten (bester zuerst)."""
    from .notify import push
    n = 0
    for o in cfg["outputs"]:
        if not o.get("enabled", True):
            continue
        key = f"{o['type']}:{o['name']}"
        if db.pending_clips(key, cfg["upload"].get("require_approval", True), o.get("topic"), o.get("language")):
            n += upload(cfg, db, only=o["name"], limit=1, quiet=True) or 0
    if n:
        push(cfg, f"{n} Short{'s' if n > 1 else ''} gepostet", "Details in der App unter „Vorschläge → Gepostet“.",
             "rocket")
    else:
        waiting = db.q("SELECT COUNT(*) n FROM clips WHERE status='suggested' AND id NOT IN "
                       "(SELECT clip_id FROM uploads)")[0]["n"]
        print("📤 Post-Zeit: nichts Freigegebenes" + (f" – {waiting} Short(s) warten auf deine Freigabe." if waiting else "."))
        if waiting:
            push(cfg, "Post-Zeit: nichts freigegeben", f"{waiting} Short(s) warten auf dich – tippen zum Ansehen.",
                 path="/?tab=clips")
    return n


def due_outputs(cfg, db):
    """Konten, bei denen jetzt (laut Abstand, Zeitfenster, Limit) ein Post fällig ist."""
    u = cfg["upload"]
    if not in_window(cfg):
        return []
    gap = float(u.get("gap_hours", 3)) * 3600
    out = []
    for o in cfg["outputs"]:
        if not o.get("enabled", True):
            continue
        key = f"{o['type']}:{o['name']}"
        if o["type"] == "youtube" and youtube_today(db) >= int(u.get("youtube_daily_limit", 6)):
            continue
        last = db.q("SELECT MAX(uploaded_at) t FROM uploads WHERE platform=?", (key,))[0]["t"] or 0
        if time.time() - last < gap:
            continue
        if db.pending_clips(key, u.get("require_approval", True), o.get("topic"),
                                  o.get("language")):
            out.append(o["name"])
    return out


def post_due(cfg, db):
    """Je fälligem Konto genau einen Clip posten (über den Tag verteilt)."""
    names = due_outputs(cfg, db)
    for name in names:
        upload(cfg, db, only=name, limit=1, quiet=True)
    return len(names)


def track(cfg, db):
    from . import upload as up
    rows = db.q("SELECT * FROM uploads")
    by_out = {}
    for r in rows:
        by_out.setdefault(r["platform"], []).append(r)
    for key, rs in by_out.items():
        typ, name = key.split(":", 1)
        o = C.output(cfg, name)
        if not o:
            continue
        try:
            if typ == "youtube":
                yt = up.youtube_client(C.work_dir(cfg), name, interactive=False)
                stats = up.youtube_stats(yt, [r["remote_id"] for r in rs])
                for r in rs:
                    if r["remote_id"] in stats:
                        db.add_stats(r["id"], stats[r["remote_id"]])
            else:
                for r in rs:
                    db.add_stats(r["id"], up.instagram_stats(o, r["remote_id"]))
        except Exception as ex:  # noqa: BLE001
            print(f"✗ Statistik {name}: {ex}")
            o2 = C.output(cfg, name)
            if o2:
                _push_err(cfg, _err_text(o2, ex))
    print(f"Statistiken für {len(rows)} Uploads aktualisiert.")
