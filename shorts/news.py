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
    "The Verge – AI": "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
    "TechCrunch – AI": "https://techcrunch.com/category/artificial-intelligence/feed/",
    "TechCrunch – Robotics": "https://techcrunch.com/category/robotics/feed/",
    "IEEE Spectrum – Robotics": "https://spectrum.ieee.org/feeds/topic/robotics.rss",
    "MIT Technology Review – AI": "https://www.technologyreview.com/topic/artificial-intelligence/feed",
    "The Robot Report": "https://www.therobotreport.com/feed/",
    "🇩🇪 heise – KI": "https://www.heise.de/thema/Kuenstliche-Intelligenz.xml",
    "🇩🇪 t3n – KI": "https://t3n.de/tag/kuenstliche-intelligenz/rss.xml",
    "🇩🇪 golem – KI": "https://rss.golem.de/rss.php?tp=ki&feed=RSS2.0",
}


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
