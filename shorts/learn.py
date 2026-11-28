"""Auswertung: Was läuft gut? Lernt Gewichte für die Highlight-Erkennung aus echten Zahlen."""
import json
import time

import numpy as np

from .highlights import DEFAULT_WEIGHTS


def latest(db, topic=None):
    rows = db.q("""
      SELECT u.id, u.platform, u.remote_id, u.uploaded_at, c.title, c.features, c.source_id, c.topic,
             s.views, s.likes, s.comments, s.shares, s.saves
      FROM uploads u JOIN clips c ON c.id=u.clip_id
      LEFT JOIN stats s ON s.upload_id=u.id
        AND s.fetched_at=(SELECT MAX(fetched_at) FROM stats WHERE upload_id=u.id)""")
    return [r for r in rows if topic is None or r["topic"] == topic]


def _perf(r):
    """Performance = Views pro Stunde (seit Upload, max. 7 Tage) + Engagement-Bonus."""
    hours = min(max((time.time() - r["uploaded_at"]) / 3600, 1), 168)
    v = r["views"] or 0
    eng = ((r["likes"] or 0) + 3 * (r["comments"] or 0) + 4 * (r["shares"] or 0)
           + 4 * (r["saves"] or 0)) / max(v, 1)
    return v / hours * (1 + 5 * eng)


def learned_weights(db, topic=None, min_samples=8):
    """Lernt je Thema; bei zu wenig Daten im Thema aus allen Themen zusammen."""
    rows = [r for r in latest(db, topic) if r["views"] is not None]
    if len(rows) < min_samples and topic is not None:
        return learned_weights(db, None, min_samples)
    if len(rows) < min_samples:
        return DEFAULT_WEIGHTS, None
    feats = [json.loads(r["features"]) for r in rows]
    y = np.log1p([_perf(r) for r in rows])
    w = dict(DEFAULT_WEIGHTS)
    for k in DEFAULT_WEIGHTS:  # Korrelation Feature ↔ Erfolg verschiebt das Gewicht
        x = np.array([f.get(k, 0) for f in feats], dtype=float)
        if x.std() > 0 and y.std() > 0:
            corr = float(np.corrcoef(x, y)[0, 1])
            w[k] = max(0.0, DEFAULT_WEIGHTS[k] * (1 + 1.5 * corr))
    durs = np.array([f["duration"] for f in feats])
    top = durs[np.argsort(-y)][: max(3, len(durs) // 4)]
    return w, float(top.mean())


def report(db, topic=None):
    rows = [r for r in latest(db, topic) if r["views"] is not None]
    if not rows:
        return "Noch keine Statistiken. Erst `upload`, dann `track` ausführen."
    rows.sort(key=_perf, reverse=True)
    out = ["\n🏆 Top-Clips (Views/Stunde, gewichtet mit Engagement)"]
    for r in rows[:10]:
        out.append(f"  {_perf(r):8.1f}  {r['platform']:9} {r['views'] or 0:>8} Views "
                   f"{r['likes'] or 0:>5} ♥  {r['title'][:55]}")
    out.append("\n📉 Schwächste Clips")
    for r in rows[-3:]:
        out.append(f"  {_perf(r):8.1f}  {r['platform']:9} {r['views'] or 0:>8} Views  {r['title'][:55]}")

    feats = [json.loads(r["features"]) for r in rows]
    y = np.array([_perf(r) for r in rows])
    out.append("\n🔍 Was kommt an? (Vergleich Clips mit/ohne Merkmal)")
    for k, label in [("hook_start", "Hook in den ersten Sekunden"),
                     ("question_start", "Startet mit einer Frage")]:
        m = np.array([f.get(k, 0) > 0 for f in feats])
        if m.any() and (~m).any():
            out.append(f"  {label:32} mit: {y[m].mean():7.1f}   ohne: {y[~m].mean():7.1f}")
    durs = np.array([f["duration"] for f in feats])
    for lo, hi in [(0, 30), (30, 45), (45, 61)]:
        m = (durs >= lo) & (durs < hi)
        if m.any():
            out.append(f"  Länge {lo:>2}-{hi:<2}s{'':22} Ø {y[m].mean():7.1f}  ({m.sum()} Clips)")
    hours = np.array([time.localtime(r["uploaded_at"]).tm_hour for r in rows])
    best_h = max(set(hours), key=lambda h: y[hours == h].mean())
    out.append(f"  Beste Upload-Stunde bisher: {best_h}:00 Uhr")
    by_src = {}
    for r, v in zip(rows, y):
        by_src.setdefault(r["source_id"], []).append(v)
    best = sorted(by_src.items(), key=lambda kv: -np.mean(kv[1]))[:3]
    out.append("  Beste Quellvideos: " + ", ".join(f"{k} (Ø {np.mean(v):.0f})" for k, v in best))
    w, d = learned_weights(db, topic)
    if d:
        out.append(f"\n🧠 Gelernt: bevorzugte Länge ≈ {d:.0f}s, Gewichte "
                   + ", ".join(f"{k}={v:.2f}" for k, v in w.items()))
    return "\n".join(out)
