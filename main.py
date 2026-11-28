"""Shorts Autopilot – Clips aus Videos erstellen, hochladen, Erfolg tracken.

  python main.py discover               # beliebte CC-BY-Videos finden & verarbeiten
  python main.py process URL|DATEI --own  # eigenes/lizenziertes Video verarbeiten
  python main.py upload [--channel NAME]  # fertige Clips hochladen (YouTube/Instagram)
  python main.py track                  # Statistiken abrufen
  python main.py report                 # Auswertung: was läuft gut?
  python main.py auto                   # alles nacheinander (für Cron / GitHub Actions)
"""
import argparse
import json
import sys
from pathlib import Path

import yaml

from shorts.db import DB
from shorts import learn


def load_cfg(path):
    p = Path(path)
    if not p.exists():
        p = Path("config.example.yaml")
    cfg = yaml.safe_load(p.read_text())
    cfg["work_dir"] = Path(cfg["work_dir"])
    return cfg


def process(cfg, db, src, license_):
    from shorts import highlights, render, sources
    wd = cfg["work_dir"]
    if Path(src).exists():
        video = Path(src)
        inf = {"id": video.stem, "title": video.stem, "channel": "", "webpage_url": str(video)}
    else:
        inf, video = sources.download(src, wd / "sources")
        if license_ != "own":
            if not sources.is_reusable(inf):
                print(f"✗ {inf['title']}: keine Creative-Commons-Lizenz. Abbruch "
                      "(nutze --own nur für eigene/lizenzierte Videos).")
                return
            license_ = "CC BY (YouTube Creative Commons)"
    print(f"▶ {inf['title']}\n  transkribiere …")
    cache = wd / "transcripts" / f"{inf['id']}.json"
    if cache.exists():
        words, lang = json.loads(cache.read_text()).values()
    else:
        words, lang = highlights.transcribe(video, cfg["clips"]["whisper_model"])
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"words": words, "lang": lang}))
    weights, pref = learn.learned_weights(db)
    clips = highlights.find_clips(words, lang, video, cfg["clips"], weights, pref)
    db.add_source(inf, license_)
    for n, c in enumerate(clips, 1):
        out = wd / "clips" / f"{inf['id']}_{n}.mp4"
        print(f"  ✂ Clip {n}: {c['start']:.0f}-{c['end']:.0f}s  Score {c['score']:.1f}  „{c['title']}“")
        render.render_clip(video, words, c, out, cfg["clips"]["subtitle_style"])
        db.add_clip(inf["id"], out, c)


def upload(cfg, db, channel):
    from shorts import upload as up
    u, wd, done = cfg["upload"], cfg["work_dir"], 0
    if u["youtube"]:
        yt = up.youtube_client(wd, channel)
        for c in db.pending_clips(f"youtube:{channel}")[: u["max_uploads_per_run"]]:
            vid = up.upload_youtube(yt, dict(c), u["privacy"], u["hashtags"])
            db.add_upload(c["id"], f"youtube:{channel}", vid)
            print(f"  ⬆ YouTube: https://youtube.com/shorts/{vid}")
            done += 1
    if u["instagram"] and cfg["instagram"]["access_token"]:
        for c in db.pending_clips("instagram")[: u["max_uploads_per_run"]]:
            mid = up.upload_instagram(cfg["instagram"], dict(c), u["hashtags"])
            db.add_upload(c["id"], "instagram", mid)
            print(f"  ⬆ Instagram Reel: {mid}")
            done += 1
    print(f"{done} Uploads.")


def track(cfg, db):
    from shorts import upload as up
    rows = db.q("SELECT * FROM uploads")
    yt_rows = {}
    for r in rows:
        if r["platform"].startswith("youtube:"):
            yt_rows.setdefault(r["platform"].split(":", 1)[1], []).append(r)
        elif r["platform"] == "instagram":
            try:
                db.add_stats(r["id"], up.instagram_stats(cfg["instagram"], r["remote_id"]))
            except Exception as ex:  # noqa: BLE001
                print(f"  IG-Stats {r['remote_id']}: {ex}")
    for ch, rs in yt_rows.items():
        stats = up.youtube_stats(up.youtube_client(cfg["work_dir"], ch), [r["remote_id"] for r in rs])
        for r in rs:
            if r["remote_id"] in stats:
                db.add_stats(r["id"], stats[r["remote_id"]])
    print(f"Statistiken für {len(rows)} Uploads aktualisiert.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("cmd", choices=["discover", "process", "upload", "track", "report", "auto"])
    ap.add_argument("src", nargs="?")
    ap.add_argument("--own", action="store_true", help="Video gehört dir / du hast die Rechte")
    ap.add_argument("--channel", default="default", help="Name des Ziel-Kanals (eigenes Login je Kanal)")
    ap.add_argument("--config", default="config.yaml")
    a = ap.parse_args()
    cfg = load_cfg(a.config)
    db = DB(cfg["work_dir"] / "shorts.db")

    if a.cmd == "process":
        if not a.src:
            sys.exit("URL oder Datei angeben.")
        process(cfg, db, a.src, "own" if a.own else "check")
    if a.cmd in ("discover", "auto"):
        from shorts import sources
        print("🔎 Suche beliebte Creative-Commons-Videos …")
        for inf in sources.discover(cfg, db):
            process(cfg, db, inf["webpage_url"], "check")
    if a.cmd in ("upload", "auto"):
        upload(cfg, db, a.channel)
    if a.cmd in ("track", "auto"):
        track(cfg, db)
    if a.cmd in ("report", "auto"):
        print(learn.report(db))


if __name__ == "__main__":
    main()
