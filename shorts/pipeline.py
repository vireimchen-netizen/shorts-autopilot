"""Ablauf: Eingänge verarbeiten → Clips → an alle aktiven Ausgänge hochladen → tracken."""
import json
import re
from pathlib import Path

from . import config as C
from . import learn


def process(cfg, db, src, license_, topic=None):
    from . import highlights, render, sources
    wd = C.work_dir(cfg)
    if Path(src).exists():
        video = Path(src)
        inf = {"id": video.stem, "title": video.stem, "channel": "", "webpage_url": str(video)}
        license_ = "own"
    else:
        if license_ != "own":  # Lizenz vor dem Download prüfen
            pre = sources.info(src)
            if not sources.is_reusable(pre):
                print(f"✗ {pre.get('title')}: keine Creative-Commons-Lizenz – übersprungen "
                      "(„eigen/lizenziert“ nur für Videos, an denen du die Rechte hast).")
                return 0
            license_ = "CC BY (YouTube Creative Commons)"
        inf, video = sources.download(src, wd / "sources")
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
    db.add_source(inf, license_)
    for n, c in enumerate(clips, 1):
        out = wd / "clips" / re.sub(r"[^\w-]+", "_", topic or "_") / f"{inf['id']}_{n}.mp4"
        print(f"  ✂ Clip {n}: {c['start']:.0f}-{c['end']:.0f}s  Score {c['score']:.1f}  „{c['title']}“")
        render.render_clip(video, words, c, out, cfg["clips"]["subtitle_style"])
        db.add_clip(inf["id"], out, c, topic)
    return len(clips)


def run_inputs(cfg, db, only_topic=None):
    """Alle Eingänge aller Themen abarbeiten: Einzelvideos, Kanäle, Suchbegriffe."""
    from .notify import push
    before = db.q("SELECT COUNT(*) n FROM clips")[0]["n"]
    for t in cfg["topics"]:
        if only_topic and t["name"] != only_topic:
            continue
        print(f"\n━━ Thema: {t['name']} ━━")
        _run_topic(cfg, db, t)
    new = db.q("SELECT topic, COUNT(*) n FROM clips WHERE rowid > ? GROUP BY topic", (before,))
    if new:
        total = sum(r["n"] for r in new)
        detail = ", ".join(f"{r['topic']}: {r['n']}" for r in new)
        need = cfg["upload"].get("require_approval", True)
        push(cfg, f"{total} neue Shorts" + (" warten auf Freigabe" if need else " erstellt"), detail)


def _run_topic(cfg, db, t):
    from . import sources
    inp, name = t["inputs"], t["name"]
    for v in inp["videos"]:
        if not v.get("done"):
            try:
                process(cfg, db, v["url"], v.get("license", "cc"), name)
                v["done"] = True
                C.save(cfg)
            except Exception as ex:  # noqa: BLE001
                print(f"✗ {v['url']}: {ex}")
    for ch in inp["channels"]:
        print(f"📺 Kanal {ch['url']}")
        made = 0
        try:
            for url in sources.channel_videos(ch["url"], ch.get("max_videos", 2)):
                vid = url.rsplit("=", 1)[-1]
                if db.source_done(vid, name):
                    continue
                made += 1 if process(cfg, db, url, ch.get("license", "cc"), name) else 0
                if made >= ch.get("max_videos", 2):
                    break
        except Exception as ex:  # noqa: BLE001
            print(f"✗ Kanal {ch['url']}: {ex}")
    if inp["search_queries"]:
        print("🔎 Suche beliebte Creative-Commons-Videos …")
        for inf in sources.discover(cfg, db, inp["search_queries"], name):
            try:
                process(cfg, db, inf["webpage_url"], "cc", name)
            except Exception as ex:  # noqa: BLE001
                print(f"✗ {inf.get('title')}: {ex}")


def upload(cfg, db, only=None, clip_ids=None):
    from . import upload as up
    u, wd = cfg["upload"], C.work_dir(cfg)
    total = 0
    for o in cfg["outputs"]:
        if not o.get("enabled", True) or (only and o["name"] != only):
            continue
        key = f"{o['type']}:{o['name']}"
        tags = o.get("hashtags") or u["hashtags"]
        try:
            pending = db.pending_clips(key, u.get("require_approval", True), o.get("topic"))
            if clip_ids:
                pending = [c for c in pending if c["id"] in clip_ids]
            pending = pending[: u["max_uploads_per_run"]]
            if not pending:
                continue
            yt = up.youtube_client(wd, o["name"], interactive=False) if o["type"] == "youtube" else None
            for c in pending:
                if o["type"] == "youtube":
                    rid = up.upload_youtube(yt, dict(c), o.get("privacy") or u["privacy"], tags)
                    print(f"  ⬆ {o['name']}: https://youtube.com/shorts/{rid}")
                else:
                    rid = up.upload_instagram(o, dict(c), tags)
                    print(f"  ⬆ {o['name']} (Instagram): {rid}")
                db.add_upload(c["id"], key, rid)
                total += 1
        except Exception as ex:  # noqa: BLE001
            print(f"✗ Ausgang {o['name']}: {ex}")
    if not total and u.get("require_approval", True):
        n = db.q("SELECT COUNT(*) n FROM clips WHERE status='suggested'")[0]["n"]
        if n:
            print(f"ℹ {n} Vorschläge warten auf deine Freigabe (Reiter „Vorschläge“).")
    print(f"{total} Uploads.")
    if total:
        from .notify import push
        push(cfg, f"{total} Shorts gepostet", "Details in der App unter „Vorschläge → Gepostet“.", "rocket")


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
    print(f"Statistiken für {len(rows)} Uploads aktualisiert.")
