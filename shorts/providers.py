"""Video-Quellen, die das Herunterladen ausdrücklich erlauben (offizielle Schnittstellen):

- Internet Archive (archive.org): nur Videos mit CC-BY / CC-BY-SA / Public-Domain-Lizenz
- Wikimedia Commons: nur Videos mit CC-BY / CC-BY-SA / Public Domain / CC0
- NASA Image and Video Library: gemeinfreie NASA-Videos

Lizenzen mit „NC“ (nicht kommerziell) oder „ND“ (keine Bearbeitung) werden ausgeschlossen,
weil Shorts Bearbeitungen sind und Kanäle monetarisiert werden können.
"""
import re
import time
from pathlib import Path

import requests

UA = {"User-Agent": "ShortsAutopilot/1.9 (self-hosted video clipping tool)"}
PROVIDERS = {
    "archive": "Internet Archive",
    "commons": "Wikimedia Commons",
    "nasa": "NASA",
}
DEFAULT_PROVIDERS = ["archive", "commons", "nasa"]
MAX_BYTES = 2 * 1024 ** 3  # größere Dateien werden übersprungen


def _get(url, params=None, timeout=30):
    r = requests.get(url, params=params, headers=UA, timeout=timeout)
    r.raise_for_status()
    return r.json()


def license_ok(text):
    """CC-BY, CC-BY-SA, CC0 und Public Domain erlaubt – NC und ND nicht."""
    t = (text or "").lower().replace("_", "-")
    if not t:
        return False
    if re.search(r"\bnc\b|-nc\b|noncommercial|non-commercial|\bnd\b|-nd\b|noderiv", t):
        return False
    return any(k in t for k in ("publicdomain", "public domain", "cc0", "pd-", "pdm",
                                "licenses/by/", "licenses/by-sa/", "cc by", "cc-by", "cc by-sa", "cc-by-sa"))


def license_label(text):
    t = (text or "").lower()
    if "publicdomain" in t or "public domain" in t or "cc0" in t or t.startswith("pd"):
        return "Public Domain"
    m = re.search(r"licenses/(by(?:-sa)?)/([\d.]+)", t)
    if m:
        return f"CC {m.group(1).upper()} {m.group(2)}"
    return text.strip()[:60] if text else "?"


def _secs(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if ":" in s:
        parts = [float(x) for x in s.split(":") if x.replace(".", "", 1).isdigit()]
        sec = 0.0
        for p in parts:
            sec = sec * 60 + p
        return sec
    try:
        return float(s)
    except ValueError:
        return None


def _safe_id(prefix, raw):
    return f"{prefix}_" + re.sub(r"[^\w-]+", "_", str(raw))[:80]


# ---------------------------------------------------------------- Internet Archive
def search_archive(query, n=5):
    q = (f"({query}) AND mediatype:movies AND "
         "(licenseurl:*creativecommons.org/licenses/by/* OR licenseurl:*creativecommons.org/licenses/by-sa/* "
         "OR licenseurl:*creativecommons.org/publicdomain*)")
    data = _get("https://archive.org/advancedsearch.php", {
        "q": q, "fl[]": ["identifier", "title", "licenseurl", "downloads", "runtime", "creator"],
        "sort[]": "downloads desc", "rows": n * 3, "output": "json"})
    out = []
    for d in data.get("response", {}).get("docs", []):
        lic = d.get("licenseurl") or ""
        if not license_ok(lic):
            continue
        creator = d.get("creator")
        out.append({
            "provider": "archive", "id": _safe_id("ia", d["identifier"]), "ref": d["identifier"],
            "title": d.get("title") or d["identifier"],
            "author": ", ".join(creator) if isinstance(creator, list) else (creator or "Internet Archive"),
            "page": f"https://archive.org/details/{d['identifier']}",
            "license": license_label(lic), "license_url": lic,
            "views": int(d.get("downloads") or 0), "duration": _secs(d.get("runtime")),
        })
    return out


def _archive_file(identifier):
    meta = _get(f"https://archive.org/metadata/{identifier}")
    files = [f for f in meta.get("files", []) if str(f.get("name", "")).lower().endswith((".mp4", ".webm", ".mkv", ".mov"))]
    if not files:
        return None, meta

    def rank(f):  # bevorzugt gute Qualität, aber nicht riesig
        fmt = (f.get("format") or "").lower()
        size = int(f.get("size") or 0)
        q = 0 if "h.264" in fmt and "512kb" not in fmt else 1 if "mpeg4" in fmt and "512kb" not in fmt else 2
        return (size > MAX_BYTES, q, -min(size, MAX_BYTES))
    best = sorted(files, key=rank)[0]
    if int(best.get("size") or 0) > MAX_BYTES:
        return None, meta
    return f"https://archive.org/download/{identifier}/{requests.utils.quote(best['name'])}", meta


# ---------------------------------------------------------------- Wikimedia Commons
def search_commons(query, n=5):
    data = _get("https://commons.wikimedia.org/w/api.php", {
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
        "gsrsearch": f"{query} filetype:video", "gsrlimit": n * 3,
        "prop": "imageinfo", "iiprop": "url|size|extmetadata|mediatype"})
    out = []
    for page in (data.get("query", {}).get("pages") or {}).values():
        ii = (page.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata") or {}
        lic = (meta.get("LicenseShortName") or {}).get("value", "") or (meta.get("License") or {}).get("value", "")
        if not license_ok(lic) or not ii.get("url") or int(ii.get("size") or 0) > MAX_BYTES:
            continue
        artist = re.sub(r"<[^>]+>", "", (meta.get("Artist") or {}).get("value", "")).strip() or "Wikimedia Commons"
        title = re.sub(r"^File:|\.\w+$", "", page.get("title", ""))
        out.append({
            "provider": "commons", "id": _safe_id("wc", page.get("pageid")), "ref": page.get("title"),
            "title": title, "author": artist[:120], "page": ii.get("descriptionurl") or ii["url"],
            "license": lic, "license_url": (meta.get("LicenseUrl") or {}).get("value", ""),
            "views": 0, "duration": _secs(ii.get("duration")), "download": ii["url"],
        })
    return out


# ---------------------------------------------------------------- NASA
def search_nasa(query, n=5):
    data = _get("https://images-api.nasa.gov/search", {"q": query, "media_type": "video"})
    out = []
    for item in (data.get("collection", {}).get("items") or [])[: n * 3]:
        d = (item.get("data") or [{}])[0]
        nid = d.get("nasa_id")
        if not nid:
            continue
        out.append({
            "provider": "nasa", "id": _safe_id("nasa", nid), "ref": nid,
            "title": d.get("title") or nid, "author": d.get("center") and f"NASA {d['center']}" or "NASA",
            "page": f"https://images.nasa.gov/details/{requests.utils.quote(nid)}",
            "license": "Public Domain (NASA)", "license_url": "https://www.nasa.gov/nasa-brand-center/images-and-media/",
            "views": 0, "duration": None,
        })
    return out


def _nasa_file(nid):
    data = _get(f"https://images-api.nasa.gov/asset/{requests.utils.quote(nid)}")
    hrefs = [i.get("href", "") for i in data.get("collection", {}).get("items", [])]
    mp4 = [h for h in hrefs if h.lower().endswith(".mp4")]
    for pref in ("~large.mp4", "~medium.mp4", "~orig.mp4", "~mobile.mp4", ".mp4"):
        for h in mp4:
            if h.lower().endswith(pref):
                return h.replace("http://", "https://")
    return None


SEARCH = {"archive": search_archive, "commons": search_commons, "nasa": search_nasa}


def search(provider, query, n=5):
    return SEARCH[provider](query, n)


# ---------------------------------------------------------------- Download
def resolve(item):
    """Ermittelt die direkte Datei-URL eines Suchtreffers."""
    if item.get("download"):
        return item["download"]
    if item["provider"] == "archive":
        url, _ = _archive_file(item["ref"])
        return url
    if item["provider"] == "nasa":
        return _nasa_file(item["ref"])
    return None


def download_file(url, out: Path, max_bytes=MAX_BYTES):
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".part")
    with requests.get(url, headers=UA, stream=True, timeout=60, allow_redirects=True) as r:
        r.raise_for_status()
        size = int(r.headers.get("content-length") or 0)
        if size > max_bytes:
            raise RuntimeError(f"Datei zu groß ({size // 1024 ** 2} MB)")
        got, last = 0, time.time()
        with open(tmp, "wb") as fh:
            for chunk in r.iter_content(1024 * 1024):
                fh.write(chunk)
                got += len(chunk)
                if got > max_bytes:
                    raise RuntimeError("Datei zu groß")
                if time.time() - last > 15:
                    print(f"    … {got // 1024 ** 2} MB geladen")
                    last = time.time()
    if got < 10_000:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("Download leer")
    tmp.replace(out)
    return out


def item_from_link(url):
    """Links auf archive.org/details/… oder Commons-Dateiseiten in prüfbare Treffer umwandeln."""
    m = re.search(r"archive\.org/(?:details|download)/([^/?#]+)", url)
    if m:
        ident = m.group(1)
        dl, meta = _archive_file(ident)
        md = meta.get("metadata", {})
        lic = md.get("licenseurl") or ""
        creator = md.get("creator")
        return {"provider": "archive", "id": _safe_id("ia", ident), "ref": ident,
                "title": md.get("title") or ident,
                "author": ", ".join(creator) if isinstance(creator, list) else (creator or "Internet Archive"),
                "page": f"https://archive.org/details/{ident}", "license": license_label(lic),
                "license_url": lic, "licensed": license_ok(lic), "download": dl, "views": 0, "duration": None}
    m = re.search(r"commons\.wikimedia\.org/wiki/(File:[^?#]+)", url)
    if m:
        title = requests.utils.unquote(m.group(1)).replace("_", " ")
        data = _get("https://commons.wikimedia.org/w/api.php", {
            "action": "query", "format": "json", "titles": title, "prop": "imageinfo",
            "iiprop": "url|size|extmetadata"})
        page = next(iter((data.get("query", {}).get("pages") or {}).values()), {})
        ii = (page.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata") or {}
        lic = (meta.get("LicenseShortName") or {}).get("value", "")
        artist = re.sub(r"<[^>]+>", "", (meta.get("Artist") or {}).get("value", "")).strip()
        return {"provider": "commons", "id": _safe_id("wc", page.get("pageid", title)), "ref": title,
                "title": re.sub(r"^File:|\.\w+$", "", title), "author": artist or "Wikimedia Commons",
                "page": url, "license": lic, "licensed": license_ok(lic), "download": ii.get("url"),
                "views": 0, "duration": None}
    return None
