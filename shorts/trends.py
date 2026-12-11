"""🔥 Trend-Check: Wie „heiß“ ist ein Thema gerade? Nur kostenlose, offizielle Schnittstellen:

- YouTube Data API: Aufrufe pro Stunde der erfolgreichsten Videos der letzten 7 Tage zum Thema (100 Einheiten/Suche)
- Hacker News (Algolia-API): Punkte/Kommentare der Diskussionen der letzten 3 Tage
- News-Feeds: Wie viele andere Quellen berichten gerade über dasselbe?
- Wikipedia-Aufrufzahlen: Wird der passende Artikel gerade häufiger aufgerufen als sonst?

Ergebnis: Score 0–100 plus kurze Begründung.
"""
import re
import time
from urllib.parse import quote

import requests

UA = {"User-Agent": "ShortsAutopilot/2.7 (self-hosted; trend check)"}
STOP = {"the", "a", "an", "and", "or", "for", "with", "how", "what", "why", "this", "that", "from", "into", "now",
        "new", "its", "it's", "are", "was", "will", "can", "says", "say", "just", "about", "after", "over", "more",
        "your", "you", "our", "their", "they", "has", "have", "had", "not", "but", "out", "get", "gets", "is", "of",
        "to", "in", "on", "at", "by", "as", "be", "we", "us", "do", "does", "der", "die", "das", "und", "ist", "ein",
        "eine", "mit", "für", "auf", "jetzt", "dieser", "diese", "wie", "was", "nicht", "von", "zu", "im", "den"}
ENTITIES = ["openai", "chatgpt", "gpt-5", "gpt-4", "claude", "anthropic", "gemini", "google", "deepmind", "nvidia",
            "tesla", "optimus", "boston dynamics", "atlas", "figure", "meta", "llama", "microsoft", "copilot", "apple",
            "amazon", "xai", "grok", "unitree", "mistral", "perplexity", "deepseek", "samsung", "intel", "amd",
            "humanoid", "robot", "robotaxi", "waymo", "agi", "agent", "agents"]


def sat(x):
    """weich auf 0…1 begrenzen"""
    return max(0.0, min(1.0, x))


def keywords(title, n=4):
    t = title.lower()
    ents = [e for e in ENTITIES if re.search(rf"\b{re.escape(e)}\b", t)]
    words = [w for w in re.findall(r"[a-zA-Z0-9äöüß][\w\-.]+", title) if w.lower() not in STOP and len(w) > 2]
    caps = [w for w in words if w[0].isupper() or any(c.isdigit() for c in w)]
    out = []
    for w in ents + caps + words:
        if w.lower() not in [o.lower() for o in out]:
            out.append(w)
    return out[:n]


# ---------------------------------------------------------------- Signale
def youtube_heat(yt, query, days=7):
    """Median der Aufrufe/Stunde der 5 meistgesehenen Videos der letzten Tage (1 Suche = 100 Einheiten)."""
    after = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))
    r = yt.search().list(part="id", q=query, type="video", order="viewCount", publishedAfter=after,
                         maxResults=5, relevanceLanguage="en").execute()
    ids = [i["id"]["videoId"] for i in r.get("items", []) if i.get("id", {}).get("videoId")]
    if not ids:
        return 0.0, 0
    r = yt.videos().list(part="statistics,snippet", id=",".join(ids)).execute()
    vph = []
    for v in r.get("items", []):
        views = int(v.get("statistics", {}).get("viewCount", 0))
        pub = v["snippet"].get("publishedAt", "")
        try:
            age_h = max(1.0, (time.time() - time.mktime(time.strptime(pub[:19], "%Y-%m-%dT%H:%M:%S"))) / 3600)
        except ValueError:
            age_h = days * 24
        vph.append(views / age_h)
    vph.sort()
    return (vph[len(vph) // 2] if vph else 0.0), len(ids)


def hn_heat(query, days=3):
    r = requests.get("https://hn.algolia.com/api/v1/search", headers=UA, timeout=15, params={
        "query": query, "tags": "story", "numericFilters": f"created_at_i>{int(time.time() - days * 86400)}",
        "hitsPerPage": 10})
    r.raise_for_status()
    hits = r.json().get("hits", [])
    pts = sorted((h.get("points") or 0) + (h.get("num_comments") or 0) for h in hits)[-3:]
    return sum(pts), len(hits)


def wiki_trend(term):
    """Aufrufe des passenden Wikipedia-Artikels: letzte 3 Tage vs. 14 Tage davor (Faktor)."""
    s = requests.get("https://en.wikipedia.org/w/api.php", headers=UA, timeout=15, params={
        "action": "query", "list": "search", "srsearch": term, "srlimit": 1, "format": "json"}).json()
    hits = s.get("query", {}).get("search", [])
    if not hits:
        return None, 0, ""
    title = hits[0]["title"].replace(" ", "_")
    end = time.strftime("%Y%m%d", time.gmtime(time.time() - 86400))
    start = time.strftime("%Y%m%d", time.gmtime(time.time() - 18 * 86400))
    r = requests.get(f"https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/"
                     f"{quote(title, safe='')}/daily/{start}/{end}", headers=UA, timeout=15)
    if not r.ok:
        return None, 0, title
    views = [i["views"] for i in r.json().get("items", [])]
    if len(views) < 6:
        return None, 0, title
    recent, before = views[-3:], views[:-3]
    base = max(1.0, sum(before) / len(before))
    return (sum(recent) / 3) / base, int(sum(recent) / 3), title


def coverage(idea, all_items):
    """Wie viele andere Meldungen (andere Quellen) teilen mindestens 2 Schlüsselwörter mit der Idee?"""
    kws = {k.lower() for k in keywords(idea["title"], 5)}
    if len(kws) < 2:
        return 0
    sources = set()
    for it in all_items:
        if it.get("link") == idea.get("url"):
            continue
        t = it["title"].lower()
        if sum(1 for k in kws if re.search(rf"\b{re.escape(k)}\b", t)) >= 2:
            sources.add(it.get("feed") or it.get("link"))
    return len(sources)


# ---------------------------------------------------------------- Bewertung
def score(cfg, ideas, all_feed_items=(), yt=None, yt_checks=3):
    """Bewertet alle Ideen; teure YouTube-Suchen nur für die vielversprechendsten. Sortiert absteigend."""
    for idea in ideas:
        kw = keywords(idea["title"])
        q = " ".join(kw[:3])
        sig, why = {}, []
        if idea.get("kind") != "news" and idea.get("published"):  # Video-Idee: eigene Geschwindigkeit zählt
            age_h = max(1.0, (time.time() - idea["published"]) / 3600)
            sig["self_vph"] = idea.get("views", 0) / age_h
            why.append(f"Video {sig['self_vph']:,.0f} Aufrufe/h")
        if q:
            try:
                pts, n = hn_heat(q)
                sig["hn"] = pts
                if pts:
                    why.append(f"HN {pts}")
            except Exception:  # noqa: BLE001
                pass
        cov = coverage(idea, all_feed_items) if all_feed_items else 0
        sig["cov"] = cov
        if cov:
            why.append(f"{cov} weitere Quelle{'n' if cov > 1 else ''}")
        idea["_q"], idea["_sig"], idea["_why"] = q, sig, why
    # Wikipedia nur für die 6 vielversprechendsten (sonst „429 Too Many Requests“), mit Pausen
    pre = sorted(ideas, key=lambda i: -_combine(i["_sig"]))
    for idea in pre[:6]:
        kw = keywords(idea["title"])
        if not kw:
            continue
        try:
            ratio, avg, title = wiki_trend(" ".join(kw[:2]))
            if ratio:
                idea["_sig"]["wiki"] = ratio
                if ratio > 1.3:
                    idea["_why"].append(f"Wikipedia ×{ratio:.1f}")
        except Exception as ex:  # noqa: BLE001
            if "429" in str(ex):
                break  # Wikipedia bremst → für diesen Lauf aufhören
        time.sleep(1.0)
    # YouTube-Suche (100 Einheiten) nur für die besten Kandidaten nach den Gratis-Signalen
    pre = sorted(ideas, key=lambda i: -_combine(i["_sig"]))
    if yt is not None and yt_checks > 0:
        for idea in pre[:yt_checks]:
            if not idea["_q"]:
                continue
            try:
                vph, n = youtube_heat(yt, idea["_q"])
                idea["_sig"]["yt_vph"] = vph
                if vph:
                    idea["_why"].insert(0, f"YouTube {vph:,.0f} Aufrufe/h")
            except Exception as ex:  # noqa: BLE001
                if "quota" in str(ex).lower():
                    break
    for idea in ideas:
        idea["heat"] = round(_combine(idea["_sig"]))
        idea["heat_why"] = " · ".join(idea["_why"]) or "keine Trend-Signale gefunden"
    ideas.sort(key=lambda i: -i["heat"])
    return ideas


def _combine(sig):
    yt = max(sig.get("yt_vph", 0), sig.get("self_vph", 0))
    parts = [
        (35, sat((yt ** 0.5) / 100)),                     # ~10.000 Aufrufe/h → voll
        (25, sat(sig.get("hn", 0) / 400)),                 # ~400 Punkte+Kommentare → voll
        (25, sat(sig.get("cov", 0) / 3)),                  # 3 weitere Quellen → voll
        (15, sat((sig.get("wiki", 1.0) - 1.0) / 2.0)),     # Wikipedia-Aufrufe verdreifacht → voll
    ]
    return sum(w * v for w, v in parts)
