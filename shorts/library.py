"""Clip-Bibliothek: schon erzeugte (bezahlte) Higgsfield-Szenen, Musik und Effekte wiederverwenden.

Alles liegt in data/library/ (Dateien + index.json). Neue Story-Szenen kommen bei `agent story-ready`
automatisch dazu; ältere Erzeugungen stehen in library_seed.json im Repo und werden mit
`agent library-sync` geladen (Higgsfield-Links des eigenen Kontos, kostenlos).
"""
import hashlib
import json
import shutil
import time
import urllib.request
from pathlib import Path

from . import config as C

SEED = Path(__file__).parent.parent / "library_seed.json"
KINDS = ("video", "music", "sfx", "image")


def root(cfg):
    d = C.work_dir(cfg) / "library"
    d.mkdir(parents=True, exist_ok=True)
    return d


def load(cfg):
    f = root(cfg) / "index.json"
    try:
        return json.loads(f.read_text())
    except (OSError, ValueError):
        return []


def save(cfg, items):
    f = root(cfg) / "index.json"
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1))
    tmp.replace(f)


def _md5(p):
    h = hashlib.md5()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "ShortsAutopilot (self-hosted video tool)"})
    with urllib.request.urlopen(req, timeout=300) as r, open(dest, "wb") as fh:
        got = 0
        while chunk := r.read(1 << 20):
            got += len(chunk)
            if got > 300 << 20:
                raise ValueError("Datei zu groß")
            fh.write(chunk)


def add(cfg, entry, src=None):
    """entry: {kind, desc, tags, prompt, model, url, story_id, note}; src: lokale Datei (sonst entry.url laden).
    Gibt (eintrag, neu) zurück; doppelte Dateien (gleiche Prüfsumme/URL) werden nicht doppelt abgelegt."""
    items = load(cfg)
    kind = entry.get("kind") if entry.get("kind") in KINDS else "video"
    url = entry.get("url") or ""
    for it in items:
        if url and it.get("url") == url:
            return it, False
    d = root(cfg) / kind
    d.mkdir(exist_ok=True)
    nid = (max([int(i["id"]) for i in items] or [0]) + 1)
    if src:
        src = Path(src)
        ext = src.suffix.lower() or ".mp4"
        md5 = _md5(src)
        for it in items:
            if it.get("md5") == md5:
                return it, False
        dest = d / f"{nid:04d}{ext}"
        shutil.copyfile(src, dest)
    elif url.startswith("https://"):
        ext = Path(url.split("?")[0]).suffix.lower() or ".mp4"
        dest = d / f"{nid:04d}{ext}"
        try:
            _download(url, dest)
        except Exception:
            dest.unlink(missing_ok=True)
            raise
        md5 = _md5(dest)
        for it in items:
            if it.get("md5") == md5:
                dest.unlink(missing_ok=True)
                return it, False
    else:
        raise ValueError("Datei oder https-Link nötig")
    it = {"id": nid, "kind": kind, "file": str(dest.relative_to(C.work_dir(cfg))), "md5": md5,
          "desc": str(entry.get("desc", ""))[:500], "tags": [str(t).lower() for t in entry.get("tags", [])][:20],
          "prompt": str(entry.get("prompt", ""))[:2000], "model": entry.get("model", ""), "url": url,
          "seconds": entry.get("seconds"), "story_id": entry.get("story_id"), "note": entry.get("note", ""),
          "used_in": entry.get("used_in", []), "added": time.time()}
    items.append(it)
    save(cfg, items)
    return it, True


def search(cfg, query="", kind=None):
    words = [w.lower().rstrip("s") if len(w) > 3 else w.lower() for w in (query or "").split() if w.strip()]
    out = []
    for it in load(cfg):
        if kind and it["kind"] != kind:
            continue
        hay = " ".join([it.get("desc", ""), " ".join(it.get("tags", [])), it.get("prompt", ""), it.get("note", "")]).lower()
        score = sum(w in hay for w in words)
        if words and not score:
            continue
        out.append((score, it))
    out.sort(key=lambda x: (-x[0], -x[1]["id"]))
    return [it for _, it in out]


def sync_seed(cfg, log=print):
    """Einträge aus library_seed.json laden, die noch fehlen."""
    if not SEED.exists():
        return {"added": 0, "known": 0, "errors": []}
    seed = json.loads(SEED.read_text())
    added, known, errors = 0, 0, []
    for e in seed:
        try:
            _, new = add(cfg, e)
            added += new
            known += not new
        except Exception as ex:  # noqa: BLE001
            errors.append(f"{e.get('desc', '')[:40]}: {ex}")
    return {"added": added, "known": known, "errors": errors}


def mark_used(cfg, lib_id, story_id):
    items = load(cfg)
    for it in items:
        if it["id"] == lib_id and story_id not in it.setdefault("used_in", []):
            it["used_in"].append(story_id)
    save(cfg, items)
