"""🧭 Nischen-Finder: Welche Themen gehen gerade bei YouTube Shorts viral – und wo hat ein NEUER Kanal Chancen?

Holt über die offizielle YouTube-API (nur Metadaten, kein Download) zu ca. 30 Themen die meistgesehenen Shorts der
letzten 30 Tage samt Kanal-Größe und wertet aus:
  • Reichweite   – wie viele Aufrufe die Top-Shorts holen (Median)
  • Durchbrüche  – Anteil der Treffer von KLEINEN Kanälen (< 20.000 Abos, ≥ 300.000 Aufrufe): das stärkste Zeichen,
                   dass YouTube dort das Format belohnt und nicht die Bekanntheit
  • Neue Kanäle  – Anteil der Treffer von Kanälen, die jünger als 1 Jahr sind
  • Konkurrenz   – wie stark wenige Kanäle das Thema beherrschen
  • Kinder       – Anteil „für Kinder“ markierter Videos (wenig Geld pro Aufruf, keine Kommentare)
  • Machbar      – ob die App so etwas automatisch produzieren kann
Daraus entsteht eine Chancen-Punktzahl (0–100) und für die besten Themen eine KI-Einschätzung des Formats.
Kosten: ca. 100 YouTube-Einheiten pro Thema (≈ 3.100 von 10.000 am Tag) – kostenlos, aber nicht täglich laufen lassen.
"""
from __future__ import annotations

import json
import math
import re
import statistics as stx
import time
from collections import Counter
from pathlib import Path

from . import config as C
from .benchmark import EMOJI, MAX_SECONDS, WINDOW_DAYS, _secs

# (Kennung, Name, Suchbegriff (EN), machbar: voll|teilweise|nein, Hinweis)
NICHES = [
    ("ball_sim", "Kugel-/Physik-Simulationen", "satisfying ball simulation", "voll", "Kugeln, Kreise, Kettenreaktionen"),
    ("ball_music", "Kugeln spielen Musik", "bouncing ball music", "voll", "Kugel trifft Töne → Melodie"),
    ("marble", "Murmelbahn-Rennen", "marble race", "voll", "animierte Rennen, Länder/Farben treten an"),
    ("satisfying3d", "Satisfying 3D-Animation", "satisfying 3d animation", "voll", "Loops, Formen, Farben"),
    ("science", "Wissenschaft erklärt", "science explained", "voll", "Erklär-Animation mit Sprecher"),
    ("space", "Weltraum-Fakten", "space facts", "voll", ""),
    ("history", "Geschichte", "history facts", "voll", ""),
    ("didyouknow", "Erstaunliche Fakten", "did you know facts", "voll", ""),
    ("psychology", "Psychologie-Fakten", "psychology facts", "voll", ""),
    ("riddle", "Rätsel & Quiz", "riddle quiz", "voll", "Mitraten-Format"),
    ("math", "Mathe-Tricks", "math trick", "voll", "Animierte Rechenwege"),
    ("illusion", "Optische Täuschungen", "optical illusion", "voll", ""),
    ("whatif", "Was wäre wenn …", "what if scenario", "voll", ""),
    ("size", "Größenvergleiche", "size comparison", "voll", "3D-Vergleiche, Zoom"),
    ("ranking", "Daten-Rankings", "ranking comparison data", "voll", "animierte Balken/Karten"),
    ("geography", "Länder & Karten", "geography map facts", "voll", "Karten-Animationen"),
    ("money", "Geld-Fakten", "money facts", "voll", ""),
    ("motivation", "Motivation & Zitate", "motivation quotes", "voll", ""),
    ("scary", "Gruselgeschichten", "scary story", "voll", "animiert erzählt"),
    ("ai_news", "KI-News", "AI news", "voll", "aktueller Kanal"),
    ("robots", "Roboter", "robot", "teilweise", "echte Roboter-Videos gehören anderen"),
    ("tech_tips", "Tech-Tipps", "tech tips", "teilweise", "Bildschirmaufnahmen nötig"),
    ("animals", "Tier-Fakten", "animal facts", "teilweise", "nur mit freien Bildern"),
    ("funny_anim", "Lustige Animationen", "funny animation", "teilweise", "Figuren & Gags"),
    ("kids_learn", "Lernvideos für Kinder", "learn colors for kids", "voll", "Kinderinhalte"),
    ("lifehacks", "Lifehacks", "life hacks", "nein", "echte Aufnahmen nötig"),
    ("cooking", "Kochen & Rezepte", "easy recipe", "nein", "echte Aufnahmen nötig"),
    ("football", "Fußball-Momente", "football skills", "nein", "fremde Aufnahmen"),
    ("gaming", "Gaming/Minecraft", "minecraft", "nein", "Spielaufnahmen"),
    ("asmr", "Satisfying (echt)", "oddly satisfying", "nein", "echte Aufnahmen nötig"),
]
FEASIBLE = {"voll": 1.0, "teilweise": 0.5, "nein": 0.0}
SMALL_SUBS = 20_000
HIT_VIEWS = 300_000


def path(cfg) -> Path:
    return C.work_dir(cfg) / "niches" / "report.json"


def load(cfg):
    try:
        return json.loads(path(cfg).read_text())
    except (OSError, ValueError):
        return None


def _save(cfg, data):
    p = path(cfg)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1))


def _clip(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def fetch(cfg, query, after, log=print):
    """Top-Shorts (≤ 3 Min.) zu einem Suchbegriff mit Kanal-Daten."""
    from . import animated
    yt = animated._yt(cfg)
    r = yt.search().list(part="id", q=query + " #shorts", type="video", order="viewCount", videoDuration="short",
                         publishedAfter=after, relevanceLanguage="en", maxResults=25).execute()
    ids = [(i.get("id") or {}).get("videoId") for i in r.get("items", [])]
    ids = [i for i in ids if i]
    if not ids:
        return []
    r = yt.videos().list(part="snippet,statistics,contentDetails,status", id=",".join(ids)).execute()
    vids = []
    for v in r.get("items", []):
        sec = _secs(v.get("contentDetails", {}).get("duration"))
        if not sec or sec > MAX_SECONDS:
            continue
        sn, st = v["snippet"], v.get("statistics", {})
        pub = animated._ts(sn.get("publishedAt", ""))
        views = int(st.get("viewCount", 0))
        vids.append({"id": v["id"], "url": f"https://www.youtube.com/shorts/{v['id']}", "title": sn.get("title", ""),
                     "channel": sn.get("channelTitle", ""), "channel_id": sn.get("channelId", ""), "seconds": sec,
                     "views": views, "likes": int(st.get("likeCount", 0)), "comments": int(st.get("commentCount", 0)),
                     "views_day": round(views / max((time.time() - pub) / 86400, 1)),
                     "kids": bool((v.get("status") or {}).get("madeForKids")),
                     "lang": (sn.get("defaultAudioLanguage") or sn.get("defaultLanguage") or "")[:2]})
    chans = list({v["channel_id"] for v in vids if v["channel_id"]})
    info = {}
    for k in range(0, len(chans), 50):
        r = yt.channels().list(part="snippet,statistics", id=",".join(chans[k:k + 50])).execute()
        for ch in r.get("items", []):
            st = ch.get("statistics", {})
            info[ch["id"]] = {"subs": None if st.get("hiddenSubscriberCount") else int(st.get("subscriberCount", 0)),
                              "videos": int(st.get("videoCount", 0)),
                              "age_days": int((time.time() - animated._ts(ch["snippet"].get("publishedAt", ""))) / 86400)}
    for v in vids:
        v.update(info.get(v["channel_id"], {"subs": None, "videos": None, "age_days": None}))
    vids.sort(key=lambda x: -x["views"])
    return vids


def score(vids, feasible):
    """Kennzahlen + Chancen-Punktzahl (0–100) eines Themas."""
    if not vids:
        return {"n": 0, "score": 0}
    views = [v["views"] for v in vids]
    hits = [v for v in vids if v["views"] >= HIT_VIEWS]
    small = [v for v in hits if v.get("subs") is not None and v["subs"] < SMALL_SUBS]
    new = [v for v in hits if v.get("age_days") is not None and v["age_days"] < 365]
    top_ch = Counter(v["channel_id"] for v in vids).most_common(1)[0][1] / len(vids)
    kids = sum(v["kids"] for v in vids) / len(vids)
    med = stx.median(views)
    m = {"n": len(vids), "median_views": int(med), "top_views": max(views), "hits": len(hits),
         "small_share": round(len(small) / max(len(hits), 1), 2), "small_hits": len(small),
         "new_share": round(len(new) / max(len(hits), 1), 2), "concentration": round(top_ch, 2),
         "channels": len({v["channel_id"] for v in vids}), "kids_share": round(kids, 2),
         "median_seconds": int(stx.median(v["seconds"] for v in vids)),
         "emoji_titles": round(sum(1 for v in vids if EMOJI.search(v["title"])) / len(vids), 2)}
    s = (30 * _clip((math.log10(max(med, 1)) - 5) / 2.5)        # 100.000 → 0, 30 Mio. → voll
         + 30 * _clip(m["small_share"] / 0.4)                    # Durchbrüche kleiner Kanäle
         + 15 * _clip(m["new_share"] / 0.4)                      # neue Kanäle schaffen es
         + 10 * (1 - _clip((top_ch - 0.12) / 0.5))               # nicht von 1–2 Kanälen beherrscht
         + 15 * feasible                                         # App kann es produzieren
         - 25 * kids)                                            # Kinderinhalte: wenig Geld, keine Kommentare
    m["score"] = int(round(_clip(s, 0, 100)))
    return m


PROMPT = """You are a YouTube Shorts strategist. Below are the most viewed Shorts of the last 30 days for the niche
"{name}" (search: "{query}"). Only titles, channel sizes and numbers are known, not the videos.

{lines}

Our app produces fully automated ANIMATED shorts (code-generated motion graphics, physics simulations, 3D renders with
Blender, AI images, text-to-speech voice, music). It cannot film real footage and must not reuse other people's videos.

Answer as JSON:
{{"format_de": "1-2 Sätze: Wie sehen die erfolgreichen Shorts vermutlich aus (Format, Länge, Ton, Sprache ja/nein)?",
"why_de": "1-2 Sätze: Warum gehen sie viral (Mechanik: Spannung, Mitraten, Loop, Befriedigung …)?",
"our_idea_de": "1-2 Sätze: Konkretes eigenes Format, das unsere App automatisch und täglich produzieren könnte",
"series_de": ["3 konkrete Ideen für die ersten Shorts"],
"effort": "leicht|mittel|schwer"}}"""


def assess(cfg, n, vids):
    from . import animated
    s = animated.settings(cfg)
    lines = "\n".join(f"- \"{v['title'][:100]}\" | {v['channel']} ({v['subs'] if v['subs'] is not None else '?'} subs, "
                      f"channel {v['age_days'] if v['age_days'] is not None else '?'} days old) | {v['views']:,} views | "
                      f"{v['seconds']}s" for v in vids[:15])
    raw = animated._ask(s, PROMPT.format(name=n["name"], query=n["query"], lines=lines), schema=False)
    m = re.search(r"\{.*\}", raw, re.S)
    j = json.loads(m.group(0) if m else raw)
    j = {str(k).lower(): v for k, v in j.items()}
    ser = j.get("series_de") or []
    return {"format_de": str(j.get("format_de") or "")[:400], "why_de": str(j.get("why_de") or "")[:400],
            "our_idea_de": str(j.get("our_idea_de") or "")[:400],
            "series_de": [str(x)[:200] for x in (ser if isinstance(ser, list) else [ser])][:3],
            "effort": str(j.get("effort") or "")[:12]}


def run(cfg, only=None, assess_top=5, log=print):
    """Alle (oder ausgewählte) Themen auswerten, Rangliste speichern und zurückgeben."""
    after = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - WINDOW_DAYS * 86400))
    todo = [x for x in NICHES if not only or x[0] in only]
    log(f"🧭 Nischen-Finder: {len(todo)} Themen, meistgesehene Shorts der letzten {WINDOW_DAYS} Tage "
        f"(ca. {len(todo) * 102} YouTube-Einheiten) …")
    rows = []
    for key, name, query, feas, note in todo:
        try:
            vids = fetch(cfg, query, after)
        except Exception as ex:  # noqa: BLE001
            msg = str(ex)
            if "quota" in msg.lower():
                log("❌ YouTube-Tageskontingent aufgebraucht – morgen ab 9 Uhr erneut versuchen.")
                break
            log(f"  ⚠ {name}: {msg[:140]}")
            continue
        m = score(vids, FEASIBLE[feas])
        rows.append({"key": key, "name": name, "query": query, "feasible": feas, "note": note, **m,
                     "examples": [{k: v[k] for k in ("title", "url", "channel", "subs", "age_days", "views",
                                                     "seconds", "kids")} for v in vids[:6]],
                     "_vids": vids})
        log(f"  {m.get('score', 0):>3} Pkt · {name}: Median {m.get('median_views', 0):,} Aufrufe · "
            f"Durchbrüche kleiner Kanäle {int(100 * m.get('small_share', 0))} % · Kinder {int(100 * m.get('kids_share', 0))} %")
    rows.sort(key=lambda r: -r.get("score", 0))
    for r in rows[:assess_top]:
        if r.get("n"):
            try:
                log(f"  🧠 KI-Einschätzung: {r['name']} …")
                r["ai"] = assess(cfg, r, r["_vids"])
            except Exception as ex:  # noqa: BLE001
                log(f"  (KI-Einschätzung übersprungen: {str(ex)[:120]})")
    for r in rows:
        r.pop("_vids", None)
    data = {"at": time.time(), "window_days": WINDOW_DAYS, "rows": rows}
    if rows:
        _save(cfg, data)
        log("🏁 Top 3: " + " · ".join(f"{r['name']} ({r['score']})" for r in rows[:3]))
    return data
