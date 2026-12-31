"""Fertig geschnittene Videos (z. B. Story-Shorts von Claude + Higgsfield) als Vorschlag übernehmen.

Genutzt von der Web-App („⬆ Fertiges Video hochladen“) und von `main.py agent add-video`.
"""
import json
import re
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

from . import config as C

EXTS = (".mp4", ".mov", ".m4v", ".webm")


def _probe(path):
    pr = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                         "stream=width,height:format=duration", "-of", "json", str(path)],
                        capture_output=True, text=True, timeout=60)
    info = json.loads(pr.stdout or "{}")
    return info["streams"][0]["width"], info["streams"][0]["height"], float(info["format"]["duration"])


def target(cfg, topic, ext):
    """Zielpfad im Arbeitsordner: clips/<thema>/uploads/upload_<zeit><ext>."""
    vid = "upload_" + time.strftime("%Y%m%d-%H%M%S")
    d = C.work_dir(cfg) / "clips" / re.sub(r"[^\w-]+", "_", topic) / "uploads"
    d.mkdir(parents=True, exist_ok=True)
    base, n = vid, 1
    while list(d.glob(f"{vid}.*")):  # zwei Videos in derselben Sekunde: nicht überschreiben
        n += 1
        vid = f"{base}-{n}"
    (d / f"{vid}{ext}").touch()  # Namen sofort belegen
    return vid, d / f"{vid}{ext}"


def fetch(cfg, topic, src):
    """Lokale Datei kopieren oder https-Link herunterladen → (vid, pfad)."""
    src = str(src).strip()
    if src.startswith("https://"):
        ext = Path(src.split("?")[0]).suffix.lower()
        vid, raw = target(cfg, topic, ext if ext in EXTS else ".mp4")
        req = urllib.request.Request(src, headers={"User-Agent": "ShortsAutopilot (self-hosted video tool)"})
        with urllib.request.urlopen(req, timeout=300) as r, open(raw, "wb") as fh:
            got = 0
            while chunk := r.read(1 << 20):
                got += len(chunk)
                if got > 500 << 20:  # höchstens 500 MB
                    fh.close()
                    raw.unlink(missing_ok=True)
                    raise ValueError("Video ist zu groß (über 500 MB).")
                fh.write(chunk)
        return vid, raw
    base = C.work_dir(cfg).resolve()
    p = (base / src).resolve()
    if base not in p.parents:  # nur Dateien im Datenordner
        raise ValueError("Video muss im Datenordner liegen (Pfad relativ zu data/).")
    if not p.exists():
        raise ValueError(f"Datei nicht gefunden: {src}")
    if p.suffix.lower() not in EXTS:
        raise ValueError("Bitte ein Video als MP4, MOV oder WEBM.")
    vid, raw = target(cfg, topic, p.suffix.lower())
    shutil.copyfile(p, raw)
    return vid, raw


def check_image(cfg, src):
    """Vorschaubild im Datenordner prüfen (JPG/PNG) → Pfad."""
    base = C.work_dir(cfg).resolve()
    p = (base / str(src)).resolve()
    if base not in p.parents or not p.is_file() or p.suffix.lower() not in (".jpg", ".jpeg", ".png"):
        raise ValueError(f"Vorschaubild muss als JPG/PNG im Datenordner liegen (Pfad relativ zu data/): {src}")
    return p


def add(cfg, db, vid, raw, topic, title, description="", hashtags="", lang=None, synthetic=True, pinned="",
        yt_tags="", thumbnail=""):
    """Gespeicherte Videodatei prüfen, ggf. nach MP4 wandeln und als Vorschlag anlegen.

    Gibt (clip_id, warnung) zurück; bei unbrauchbarem Video ValueError (Datei wird entfernt)."""
    raw = Path(raw)
    if not any(t["name"] == topic for t in cfg["topics"]):
        raw.unlink(missing_ok=True)
        raise ValueError(f"Unbekanntes Thema: {topic}")
    if thumbnail:
        try:
            check_image(cfg, thumbnail)
        except ValueError:
            raw.unlink(missing_ok=True)
            raise
    title = (title or "").strip()[:95]
    if not title:
        raw.unlink(missing_ok=True)
        raise ValueError("Bitte einen Titel angeben.")
    try:
        w, h, dur = _probe(raw)
    except Exception:  # noqa: BLE001
        raw.unlink(missing_ok=True)
        raise ValueError("Die Datei ist kein lesbares Video.") from None
    if dur > 180:
        raw.unlink(missing_ok=True)
        raise ValueError(f"Das Video ist {dur:.0f} s lang – Shorts dürfen höchstens 3 Minuten dauern.")
    path = raw
    if raw.suffix.lower() != ".mp4":  # für YouTube/Instagram einheitlich als MP4
        path = raw.with_suffix(".mp4")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(raw), "-c:v", "libx264", "-crf", "19",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(path)],
                       check=False, timeout=1800)
        raw.unlink(missing_ok=True)
        if not path.exists():
            raise ValueError("Das Video konnte nicht umgewandelt werden.")
    tags = " ".join((t if t.startswith("#") else "#" + t)
                    for t in re.findall(r"#?[\w-]+", hashtags or ""))[:300]
    desc = (description or "").strip()[:4500]
    lang = lang if lang in ("en", "de") else None
    feats = {"format": "upload", "description": desc, "synthetic": bool(synthetic),
             "pinned_comment": (pinned or "").strip()[:1000],
             "tags": yt_tags if isinstance(yt_tags, str) else ",".join(yt_tags or []),
             "thumbnail": thumbnail or "", "width": w, "height": h}
    db.add_source({"id": vid, "title": title, "channel": "Eigenes Video", "webpage_url": "", "view_count": 0},
                  "Eigenes Video (fertig hochgeladen)", None)
    cid = db.add_clip(vid, path, {"start": 0.0, "end": dur, "title": title, "text": desc, "score": 10.0,
                                  "features": feats}, topic=topic, lang=lang)
    if tags:
        db.exec("UPDATE clips SET hashtags=? WHERE id=?", (tags, cid))
    warn = "Achtung: Das Video ist nicht im Hochformat – YouTube behandelt es dann nicht als Short." if w >= h else ""
    return cid, warn
