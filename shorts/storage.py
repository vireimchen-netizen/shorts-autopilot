"""Speicher im Blick behalten: Originale und alte Clips automatisch aufräumen."""
import shutil
import time
from pathlib import Path

from . import config as C


def _size(path: Path):
    if not path.exists():
        return 0
    if path.is_file():
        return path.stat().st_size
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def usage(cfg):
    wd = C.work_dir(cfg)
    wd.mkdir(parents=True, exist_ok=True)
    du = shutil.disk_usage(wd)
    return {"total": du.total, "free": du.free, "used_pct": round(100 * (1 - du.free / du.total)),
            "sources": _size(wd / "sources") + _size(wd / "uploads"), "clips": _size(wd / "clips")}


def fmt(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024


def _inside(path: Path, base: Path):
    try:
        path.resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def cleanup(cfg, db, verbose=True):
    """Löscht nur Dateien innerhalb des Arbeitsordners – nie Dateien woanders auf dem Rechner."""
    wd, st, now = C.work_dir(cfg), cfg["storage"], time.time()
    freed, n = 0, 0

    def rm(p):
        nonlocal freed, n
        p = Path(p)
        if p.exists() and _inside(p, wd):
            freed += p.stat().st_size
            p.unlink()
            n += 1

    # 1) Originalvideos: weg, sobald zu einer Quelle kein Vorschlag mehr offen ist
    for s in db.q("SELECT video_id, local_path, processed_at FROM sources WHERE local_path IS NOT NULL"):
        open_ = db.q("SELECT 1 FROM clips WHERE source_id=? AND status='suggested' AND id NOT IN "
                     "(SELECT clip_id FROM uploads)", (s["video_id"],))
        if (not st.get("keep_sources", True) or not open_) and now - (s["processed_at"] or 0) > 600:
            rm(s["local_path"])
            db.exec("UPDATE sources SET local_path=NULL WHERE video_id=?", (s["video_id"],))
    # 2) Gepostete Clips nach X Tagen (Statistiken bleiben erhalten)
    for c in db.q("SELECT c.id, c.path, MIN(u.uploaded_at) t FROM clips c JOIN uploads u ON u.clip_id=c.id "
                  "GROUP BY c.id"):
        if now - c["t"] > st.get("posted_days", 14) * 86400:
            rm(c["path"])
    # 3) Abgelehnte Clips nach X Tagen
    for c in db.q("SELECT id, path, created_at FROM clips WHERE status='rejected'"):
        if now - (c["created_at"] or 0) > st.get("rejected_days", 3) * 86400:
            rm(c["path"])
    # 4) Reste von abgebrochenen Renderings
    for p in (wd / "clips").rglob("*.tmp.mp4") if (wd / "clips").exists() else []:
        if now - p.stat().st_mtime > 3600:
            rm(p)
    # 5) Nicht mehr genutzte Modelle aus früheren Versionen (z. B. EDTalk-Test, ~270 MB)
    for name in ("edtalk_256.onnx", "edtalk_256.part"):
        rm(wd / "models" / name)
    if verbose:
        print(f"🧹 Aufgeräumt: {n} Dateien, {fmt(freed)} frei geworden.")
    u = usage(cfg)
    if u["used_pct"] >= 90:
        from .notify import push_error
        push_error(cfg, f"Speicher fast voll ({u['used_pct']} % belegt, {fmt(u['free'])} frei). "
                        "Unter Einstellungen → Speicher die Aufbewahrung verkürzen.")
    return freed
