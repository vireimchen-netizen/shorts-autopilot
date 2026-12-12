"""Tech-News per RSS/Atom als Ideenquelle für animierte Shorts.

Es werden nur Schlagzeile, Kurzbeschreibung und Link aus dem Feed gelesen (dafür sind Feeds da);
die KI erzählt die Fakten in eigenen Worten neu und die Quelle wird in der Beschreibung genannt.
"""
import email.utils
import hashlib
import html
import re
import time
import xml.etree.ElementTree as ET

import requests

UA = {"User-Agent": "ShortsAutopilot/2.3 (self-hosted; RSS reader)"}

SUGGESTED = {
    # harte Tech-News (Englisch)
    "The Verge – AI": "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
    "TechCrunch – AI": "https://techcrunch.com/category/artificial-intelligence/feed/",
    "TechCrunch – Robotics": "https://techcrunch.com/category/robotics/feed/",
    "The Decoder (EN)": "https://the-decoder.com/feed/",
    "Ars Technica – AI": "https://arstechnica.com/ai/feed/",
    "VentureBeat – AI": "https://venturebeat.com/category/ai/feed/",
    "IEEE Spectrum – Robotics": "https://spectrum.ieee.org/feeds/topic/robotics.rss",
    "The Robot Report": "https://www.therobotreport.com/feed/",
    "New Atlas – Robotics": "https://newatlas.com/robotics/index.rss",
    "MIT Technology Review – AI": "https://www.technologyreview.com/topic/artificial-intelligence/feed",
    # direkt von den Firmen (Ankündigungen = echte News)
    "OpenAI News": "https://openai.com/news/rss.xml",
    "Google DeepMind Blog": "https://deepmind.google/blog/rss.xml",
    "NVIDIA Blog": "https://blogs.nvidia.com/feed/",
    # was die Tech-Szene gerade diskutiert
    "Hacker News – KI (100+ Punkte)": "https://hnrss.org/newest?q=AI+OR+LLM+OR+robot&points=100",
    # Deutsch
    "🇩🇪 The Decoder": "https://the-decoder.de/feed/",
    "🇩🇪 heise – KI": "https://www.heise.de/thema/Kuenstliche-Intelligenz.xml",
    "🇩🇪 t3n – KI": "https://t3n.de/tag/kuenstliche-intelligenz/rss.xml",
    "🇩🇪 golem – KI": "https://rss.golem.de/rss.php?tp=ki&feed=RSS2.0",
}


def google_news_url(query, lang="en"):
    """Google-News-Suche als Feed (nur Meldungen der letzten 2 Tage)."""
    from urllib.parse import quote_plus
    q = quote_plus(f"{query} when:2d")
    if lang == "de":
        return f"https://news.google.com/rss/search?q={q}&hl=de&gl=DE&ceid=DE:de"
    return f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"


def check(url, timeout=12):
    """Quelle testen: erreichbar? wie viele Meldungen, wie viele aus den letzten 48 h, neueste wann?"""
    try:
        items = fetch(url, timeout=timeout)
    except Exception as ex:  # noqa: BLE001
        return {"ok": False, "error": str(ex)[:120], "items": 0, "fresh": 0, "newest_h": None}
    now = time.time()
    pubs = [i["published"] for i in items if i["published"]]
    fresh = sum(1 for p in pubs if now - p < 48 * 3600)
    return {"ok": bool(items), "error": "" if items else "keine Meldungen im Feed", "items": len(items),
            "fresh": fresh, "newest_h": round((now - max(pubs)) / 3600, 1) if pubs else None,
            "sample": items[0]["title"] if items else ""}


def source_report(db, t):
    """Pro Quelle des Themas: Erreichbarkeit + was daraus wurde (Skripte, Ø Note, freigegeben, produziert)."""
    import json as _json
    from concurrent.futures import ThreadPoolExecutor
    feeds = t["inputs"].get("feeds", [])
    with ThreadPoolExecutor(8) as ex:
        checks = list(ex.map(lambda f: check(f["url"]), feeds))
    stats = {}
    for r in db.q("SELECT idea, status, score FROM scripts WHERE topic=?", (t["name"],)):
        try:
            ch = _json.loads(r["idea"]).get("channel", "")
        except ValueError:
            continue
        s = stats.setdefault(ch, {"scripts": 0, "scores": [], "good": 0, "produced": 0, "rejected": 0})
        s["scripts"] += 1
        if r["score"] is not None:
            s["scores"].append(r["score"])
        s["good"] += r["status"] in ("approved", "produced")
        s["produced"] += r["status"] == "produced"
        s["rejected"] += r["status"] == "rejected"
    out = []
    for f, c in zip(feeds, checks):
        s = stats.get(f.get("label") or "", None) or stats.get(f["url"], None) or \
            next((v for k, v in stats.items() if k and (k in (f.get("label") or "") or (f.get("label") or "") in k)), None) \
            or {"scripts": 0, "scores": [], "good": 0, "produced": 0, "rejected": 0}
        avg = round(sum(s["scores"]) / len(s["scores"]), 1) if s["scores"] else None
        verdict = ("❌ nicht erreichbar" if not c["ok"] else "💤 kaum frische Meldungen" if c["fresh"] == 0
                   else "👍 liefert gute Storys" if avg and avg >= 7 else "👎 Storys meist schwach" if avg and avg < 6
                   else "🆗")
        out.append({"label": f.get("label") or f["url"], "url": f["url"], **c, "scripts": s["scripts"],
                    "avg": avg, "good": s["good"], "produced": s["produced"], "rejected": s["rejected"],
                    "verdict": verdict})
    return out


def _text(el):
    return (el.text or "").strip() if el is not None else ""


def _clean(s, n=1200):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"(The post .* appeared first on .*|Continue reading.*|Read more.*)$", "", s).strip()
    return s[:n]


def _date(s):
    if not s:
        return 0.0
    try:
        return email.utils.parsedate_to_datetime(s).timestamp()
    except (TypeError, ValueError):
        pass
    try:
        return time.mktime(time.strptime(s[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return 0.0


def fetch(url, timeout=20):
    """RSS 2.0 und Atom lesen → [{title, link, summary, published, feed}]"""
    r = requests.get(url, headers=UA, timeout=timeout)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    strip = lambda tag: tag.split("}", 1)[-1]  # noqa: E731  Namensräume ignorieren
    feed_title, items = "", []
    for el in root.iter():
        tag = strip(el.tag)
        if tag == "title" and not feed_title:
            feed_title = _text(el)
        if tag not in ("item", "entry"):
            continue
        d = {strip(c.tag): c for c in el}
        link = _text(d.get("link"))
        if not link and d.get("link") is not None:
            link = d["link"].get("href", "")
        summary = _text(d.get("description")) or _text(d.get("summary")) or _text(d.get("encoded")) \
            or _text(d.get("content"))
        items.append({"title": _clean(_text(d.get("title")), 200), "link": link.strip(),
                      "summary": _clean(summary),
                      "published": _date(_text(d.get("pubDate")) or _text(d.get("published"))
                                         or _text(d.get("updated")) or _text(d.get("date")))})
    for it in items:
        it["feed"] = feed_title or url
    return items


ALL_ITEMS = []  # alle frischen Meldungen des letzten Abrufs (für den Trend-Check: Wer berichtet noch darüber?)


def ideas(db, t, max_age_days=4, limit=10):
    """Frische, noch nicht verarbeitete Meldungen aller Feeds eines Themas, neueste zuerst."""
    out = []
    now = time.time()
    ALL_ITEMS.clear()
    for f in t["inputs"].get("feeds", []):
        try:
            items = fetch(f["url"])
        except Exception as ex:  # noqa: BLE001
            print(f"  ✗ Feed {f.get('label') or f['url'][:60]}: {str(ex)[:100]}")
            continue
        for it in items:
            if not it["title"] or not it["link"]:
                continue
            if it["published"] and now - it["published"] > max_age_days * 86400:
                continue
            ALL_ITEMS.append({**it, "feed": f.get("label") or it["feed"]})
            iid = "rss_" + hashlib.sha1(it["link"].encode()).hexdigest()[:12]
            if db.source_done(iid, t["name"]) or db.recently_failed(iid):
                continue
            out.append({"id": iid, "title": it["title"], "channel": f.get("label") or it["feed"],
                        "description": it["summary"], "tags": [], "views": 0, "url": it["link"],
                        "from_channel": False, "kind": "news", "published": it["published"]})
    out.sort(key=lambda i: -(i["published"] or 0))
    seen, uniq = set(), []
    for i in out:  # dieselbe Meldung aus mehreren Feeds nur einmal
        key = re.sub(r"\W+", "", i["title"].lower())[:60]
        if key not in seen:
            seen.add(key)
            uniq.append(i)
    return uniq[:limit]
