"""Vorbild-Analyse: Was machen die erfolgreichsten Shorts der Nische gut – und was übernehmen wir?

Holt über die offizielle YouTube-API (nur Metadaten: Titel, Beschreibung, Länge, Zahlen – kein Download) die
meistgesehenen Shorts der letzten Wochen zu den Suchbegriffen des Themas, vergleicht sie mit den eigenen Shorts
und lässt die lokale KI daraus konkrete Regeln ableiten. Die Regeln fließen (abschaltbar) ins Skripten und in
die Prüfinstanz ein. Kosten: ca. 100 YouTube-Einheiten pro Suchbegriff (max. 3) – einmal pro Woche automatisch.
"""
from __future__ import annotations

import json
import re
import statistics as stx
import time
from collections import Counter
from pathlib import Path

from . import config as C

MAX_AGE_DAYS = 7      # automatisch neu analysieren, wenn älter
WINDOW_DAYS = 30      # nur Shorts der letzten 30 Tage
MAX_SECONDS = 180     # YouTube-Shorts sind bis 3 Min. lang
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")


def path(cfg, topic) -> Path:
    safe = re.sub(r"[^\w-]+", "_", topic)[:40] or "topic"
    return C.work_dir(cfg) / "benchmark" / f"{safe}.json"


def load(cfg, topic):
    p = path(cfg, topic)
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return None


def save(cfg, topic, data):
    p = path(cfg, topic)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1))


def _secs(iso):
    m = re.match(r"P(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$", iso or "")
    if not m:
        return 0
    h, mi, s = (int(x or 0) for x in m.groups())
    return h * 3600 + mi * 60 + s


def queries(t):
    qs = [re.sub(r"\bKI\b", "AI", q).strip() for q in t["inputs"].get("search_queries", []) if q.strip()]
    if not qs:
        qs = [re.sub(r"\bKI\b", "AI", t["name"])]
    return qs


def fetch_top(cfg, t, max_queries=3, log=print):
    """Meistgesehene Shorts der letzten WINDOW_DAYS Tage zu den Suchbegriffen (EN, bei Deutsch zusätzlich DE)."""
    from . import animated
    yt = animated._yt(cfg)
    after = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - WINDOW_DAYS * 86400))
    plan = [(q, "en") for q in queries(t)[:2]]
    if "de" in animated.topic_langs(t):
        plan.append((queries(t)[0], "de"))
    plan = plan[:max_queries]
    ids, lang_of = [], {}
    for q, lang in plan:
        log(f"  🔎 YouTube: meistgesehene Shorts zu „{q}“ ({lang.upper()}) …")
        r = yt.search().list(part="id", q=q + " #shorts", type="video", order="viewCount", videoDuration="short",
                             publishedAfter=after, relevanceLanguage=lang, maxResults=25).execute()
        for i in r.get("items", []):
            vid = (i.get("id") or {}).get("videoId")
            if vid and vid not in lang_of:
                ids.append(vid)
                lang_of[vid] = lang
    kws = animated._keywords(t)
    out = []
    for k in range(0, len(ids), 50):
        r = yt.videos().list(part="snippet,statistics,contentDetails", id=",".join(ids[k:k + 50])).execute()
        for v in r.get("items", []):
            sn, st = v["snippet"], v.get("statistics", {})
            sec = _secs(v.get("contentDetails", {}).get("duration"))
            if not sec or sec > MAX_SECONDS:
                continue
            idea = {"title": sn.get("title", ""), "tags": sn.get("tags", []) or [],
                    "description": sn.get("description") or ""}
            if not animated._relevant(idea, kws):
                continue
            pub = animated._ts(sn.get("publishedAt", ""))
            hours = max((time.time() - pub) / 3600, 1)
            views = int(st.get("viewCount", 0))
            likes, comments = int(st.get("likeCount", 0)), int(st.get("commentCount", 0))
            out.append({"id": v["id"], "url": f"https://www.youtube.com/shorts/{v['id']}",
                        "title": idea["title"], "channel": sn.get("channelTitle", ""), "lang": lang_of[v["id"]],
                        "description": idea["description"][:400], "seconds": sec,
                        "hashtags": re.findall(r"#\w+", idea["title"] + " " + idea["description"])[:12],
                        "views": views, "likes": likes, "comments": comments,
                        "views_h": round(views / hours, 1),
                        "like_rate": round(100 * likes / max(views, 1), 2),
                        "comment_rate": round(100 * comments / max(views, 1), 3),
                        "published": pub, "hour": time.localtime(pub).tm_hour})
    out.sort(key=lambda x: -x["views_h"])
    return out[:30]


def _share(items, fn):
    return round(100 * sum(1 for x in items if fn(x)) / max(len(items), 1))


def features(items):
    """Messbare Muster der Titel und Formate."""
    if not items:
        return {}
    tags = Counter(h.lower() for x in items for h in x["hashtags"] if h.lower() not in ("#shorts", "#short"))
    hours = Counter(x["hour"] for x in items)
    return {"n": len(items),
            "median_seconds": int(stx.median(x["seconds"] for x in items)),
            "median_views_h": round(stx.median(x["views_h"] for x in items), 1),
            "median_like_rate": round(stx.median(x["like_rate"] for x in items), 2),
            "title_words": round(stx.median(len(x["title"].split()) for x in items), 1),
            "title_number": _share(items, lambda x: re.search(r"\d", x["title"])),
            "title_question": _share(items, lambda x: "?" in x["title"]),
            "title_emoji": _share(items, lambda x: EMOJI.search(x["title"])),
            "title_caps_word": _share(items, lambda x: re.search(r"\b[A-Z]{3,}\b", x["title"])),
            "title_exclaim": _share(items, lambda x: "!" in x["title"]),
            "top_hashtags": [h for h, _ in tags.most_common(8)],
            "top_hours": [h for h, _ in hours.most_common(3)]}


def own_shorts(db, topic, n=8):
    """Eigene Shorts des Themas mit Leistung (Views/Stunde) – beste und schwächste."""
    from . import learn
    rows = [r for r in learn.latest(db, topic) if r["views"] is not None]
    rows.sort(key=learn._perf, reverse=True)
    pick = rows[:n] + (rows[-3:] if len(rows) > n else [])
    out = []
    for r in pick:
        f = json.loads(r["features"] or "{}")
        out.append({"title": r["title"], "views": r["views"] or 0, "likes": r["likes"] or 0,
                    "perf": round(learn._perf(r), 1), "seconds": round(f.get("duration") or 0),
                    "hook": f.get("hook", "")})
    return out


PROMPT = """You analyse YouTube Shorts for the channel "{name}" (animated AI & robotics news shorts with a robot presenter,
English and German). Below are the MOST SUCCESSFUL shorts in this niche from the last 30 days (sorted by views per hour)
and our own shorts. Only titles, descriptions and numbers are known – not the videos themselves.

MEASURED PATTERNS OF THE TOP SHORTS: {feat}

TOP SHORTS:
{top}

OUR OWN SHORTS (best first, last ones are the weakest):
{own}

Find what the top shorts do well that we can copy in OUR format (one news story per short, robot presenter, own words,
facts only). Be concrete and practical, no generic advice like "be engaging". Do not suggest copying their content,
clickbait we cannot deliver, or misleading claims.

Answer as JSON:
{{"strengths": ["what the top shorts do well, 4-6 points, each with an example title"],
"rules": ["5-7 concrete rules for OUR scripts and titles, imperative, max 20 words each"],
"title_formulas": ["3-5 title templates with placeholders, e.g. 'This robot just did X – and nobody expected Y'"],
"hook_examples": ["3 example first sentences in our style"],
"avoid": ["2-4 things that do not work (from weak shorts or your judgement)"],
"ideal_seconds": 40,
"summary_de": "2-3 Sätze auf Deutsch: Was machen die Top-Shorts anders als wir?"}}"""


def _line(x):
    return (f"- \"{x['title']}\" | {x['channel']} | {x['views']:,} views, {x['views_h']}/h, {x['seconds']}s, "
            f"likes {x['like_rate']}%, comments {x['comment_rate']}% | {' '.join(x['hashtags'][:5])}")


def lessons(cfg, t, top, own):
    from . import animated
    s = animated.settings(cfg)
    feat = features(top)
    prompt = PROMPT.format(
        name=t["name"], feat=json.dumps(feat, ensure_ascii=False),
        top="\n".join(_line(x) for x in top[:20]) or "(none)",
        own="\n".join(f"- \"{o['title']}\" | {o['views']} views | {o['perf']}/h | {o['seconds']}s"
                      + (f" | hook: {o['hook'][:80]}" if o.get("hook") else "") for o in own) or "(no data yet)")
    raw = animated._ask(s, prompt, schema=False)
    m = re.search(r"\{.*\}", raw, re.S)
    j = json.loads(m.group(0) if m else raw)
    j = {str(k).lower(): v for k, v in j.items()}

    def lst(k, n):
        v = j.get(k) or []
        v = v if isinstance(v, list) else [v]
        return [re.sub(r"\s+", " ", str(x)).strip()[:220] for x in v if str(x).strip()][:n]
    try:
        ideal = int(float(j.get("ideal_seconds") or feat.get("median_seconds") or 40))
    except (TypeError, ValueError):
        ideal = feat.get("median_seconds") or 40
    return {"strengths": lst("strengths", 6), "rules": lst("rules", 7), "title_formulas": lst("title_formulas", 5),
            "hook_examples": lst("hook_examples", 3), "avoid": lst("avoid", 4),
            "ideal_seconds": max(15, min(90, ideal)), "summary_de": str(j.get("summary_de") or "")[:600]}


def analyze(cfg, db, t, log=print):
    """Komplette Analyse für ein Thema; Ergebnis wird gespeichert und zurückgegeben."""
    log(f"🏆 Vorbild-Analyse für „{t['name']}“")
    top = fetch_top(cfg, t, log=log)
    if not top:
        raise RuntimeError("Keine passenden Top-Shorts gefunden – Suchbegriffe unter „Quellen“ prüfen.")
    feat = features(top)
    log(f"  {feat['n']} Top-Shorts · Ø Länge {feat['median_seconds']} s · Titel mit Zahl {feat['title_number']} % · "
        f"Frage {feat['title_question']} %")
    own = own_shorts(db, t["name"])
    log("  🧠 KI wertet aus, was die Top-Shorts besser machen …")
    les = lessons(cfg, t, top, own)
    prev = load(cfg, t["name"]) or {}
    data = {"at": time.time(), "topic": t["name"], "features": feat, "top": top, "own": own, "lessons": les,
            "claude": prev.get("claude")}
    save(cfg, t["name"], data)
    for r in les["rules"]:
        log(f"   ✓ {r}")
    return data


def prompt_block(cfg, t):
    """Text für Skript-KI und Prüfinstanz (leer, wenn ausgeschaltet oder noch keine Analyse)."""
    if not t.get("benchmark_use", True):
        return ""
    b = load(cfg, t["name"])
    if not b:
        return ""
    les, cl = b.get("lessons") or {}, b.get("claude") or {}
    rules = (cl.get("rules") or []) + (les.get("rules") or [])
    if not rules:
        return ""
    out = "PROVEN PATTERNS FROM THE MOST SUCCESSFUL SHORTS IN THIS NICHE (apply them):\n"
    out += "\n".join(f"- {r}" for r in rules[:9])
    if les.get("title_formulas"):
        out += "\nTitle templates that work: " + " | ".join(les["title_formulas"][:4])
    if les.get("avoid"):
        out += "\nAvoid: " + "; ".join(les["avoid"][:3])
    return out[:1400]


def maybe_refresh(cfg, db, t):
    """Einmal pro Woche automatisch neu analysieren (still, Fehler brechen den Lauf nicht ab)."""
    if not t.get("benchmark_use", True):
        return
    b = load(cfg, t["name"])
    if b and time.time() - b.get("at", 0) < MAX_AGE_DAYS * 86400:
        return
    try:
        analyze(cfg, db, t)
    except Exception as ex:  # noqa: BLE001
        print(f"  (Vorbild-Analyse übersprungen: {str(ex)[:140]})")
