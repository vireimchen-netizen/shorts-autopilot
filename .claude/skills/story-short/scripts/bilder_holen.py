"""Freie Bilder (Wikimedia Commons, NASA) je Thema holen -> data/agent/bilder/frei/<thema>/ + bilder.json
Aufruf: python3 -I bilder_holen.py ZIELORDNER   (Themen/Suchwörter in THEMEN unten anpassen)"""
import json, re, urllib.error, sys, time, urllib.parse, urllib.request
from pathlib import Path

OUT = Path(sys.argv[1])
UA = {"User-Agent": "ShortsImageLibrary/1.0 (personal, non-commercial research tool)"}
OK_LIC = re.compile(r"^(public domain|pd|cc0|cc by(-sa)? \d)", re.I)

THEMEN = {
    "humanoide-roboter": [("commons", q) for q in ["Tesla Optimus robot", "Atlas robot Boston Dynamics", "Unitree humanoid robot",
                          "Figure AI humanoid", "XPeng humanoid robot", "Ameca robot", "humanoid robot exhibition", "ASIMO robot",
                          "UBTech Walker robot", "UBTECH humanoid", "Unitree H1", "Unitree Go2 robot dog", "Tesla Optimus Gen 2"]],
    "ki-koepfe": [("commons", q) for q in ["Sam Altman", "Elon Musk 2023", "Jensen Huang", "Demis Hassabis", "Dario Amodei",
                  "Sundar Pichai", "Satya Nadella", "Mark Zuckerberg 2023", "Geoffrey Hinton", "Yann LeCun"]],
    "chips-rechenzentren": [("commons", q) for q in ["data center server racks", "Nvidia GPU", "silicon wafer", "semiconductor fab cleanroom",
                            "supercomputer", "server room",
                            "ASML EUV lithography machine", "ASML Veldhoven", "Intel fab", "Intel processor die", "Intel headquarters Santa Clara",
                            "Nvidia DGX", "Nvidia H100", "Nvidia headquarters", "Nvidia GeForce RTX"]],
    "roboter-alltag": [("commons", q) for q in ["industrial robot arm factory", "sidewalk delivery robot", "Waymo self-driving car",
                       "surgical robot da Vinci", "warehouse robot", "Kuka robot",
                       "Tesla Gigafactory", "Tesla Cybercab", "Tesla robotaxi", "Tesla factory robots"]],
    "raumfahrt": [("nasa", q) for q in ["Robonaut", "Valkyrie robot", "astronaut robot arm", "Curiosity rover selfie", "Canadarm2", "Astrobee robot"]],
}
PER_QUERY = 3


def fetch(u, tries=5):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code != 429 or i == tries - 1:
                raise
            time.sleep(int(e.headers.get("Retry-After") or 0) or 15 * (i + 1))


def get(url, params):
    for i in range(6):
        time.sleep(3 + 20 * i)
        d = json.loads(fetch(url + "?" + urllib.parse.urlencode(params)))
        if "error" not in d:
            return d
        print("  … Commons beschäftigt, warte", d["error"].get("code"), flush=True)
    return {}


def strip(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html or "")).strip()


def commons(q):
    d = get("https://commons.wikimedia.org/w/api.php", {
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": 15,
        "gsrsearch": f"{q} filetype:bitmap", "prop": "imageinfo", "iiprop": "url|size|extmetadata|mime", "iiurlwidth": 1920})
    pages = sorted((d.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
    for p in pages:
        ii = (p.get("imageinfo") or [{}])[0]
        md = ii.get("extmetadata", {})
        lic = strip(md.get("LicenseShortName", {}).get("value"))
        if ii.get("mime") not in ("image/jpeg", "image/png") or not OK_LIC.match(lic):
            continue
        if max(ii.get("width", 0), ii.get("height", 0)) < 1200:
            continue
        yield {"url": ii.get("thumburl") or ii["url"], "seite": ii.get("descriptionurl"), "titel": p["title"][5:],
               "beschreibung": strip(md.get("ImageDescription", {}).get("value"))[:300],
               "urheber": strip(md.get("Artist", {}).get("value"))[:150], "lizenz": lic,
               "lizenz_url": strip(md.get("LicenseUrl", {}).get("value")), "quelle": "Wikimedia Commons"}


def nasa(q):
    d = get("https://images-api.nasa.gov/search", {"q": q, "media_type": "image"})
    for it in d["collection"]["items"][:15]:
        m = it["data"][0]
        nid = m["nasa_id"]
        yield {"url": f"https://images-assets.nasa.gov/image/{urllib.parse.quote(nid)}/{urllib.parse.quote(nid)}~large.jpg",
               "seite": f"https://images.nasa.gov/details/{urllib.parse.quote(nid)}", "titel": m.get("title", nid),
               "beschreibung": strip(m.get("description"))[:300], "urheber": m.get("photographer") or m.get("center") or "NASA",
               "lizenz": "Public domain (NASA)", "lizenz_url": "https://www.nasa.gov/nasa-brand-center/images-and-media/",
               "quelle": "NASA Image Library"}


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


for thema, queries in THEMEN.items():
    d = OUT / thema
    d.mkdir(parents=True, exist_ok=True)
    lst = json.loads((d / "bilder.json").read_text()) if (d / "bilder.json").exists() else []
    lst = list({x["datei"]: x for x in lst if (d / x["datei"]).exists()}.values())
    have = {x["seite"] for x in lst}
    for src, q in queries:
        n = 0
        if any(x.get("stichworte") == q for x in lst):
            print(f"{thema}: {q} -> schon da", flush=True)
            continue
        try:
            for it in (commons(q) if src == "commons" else nasa(q)):
                if n >= PER_QUERY or it["seite"] in have:
                    continue
                fn = f"{slug(q)}-{n + 1}.jpg"
                try:
                    data = fetch(it["url"])
                except Exception as e:
                    print("  ! Download", it["url"][:80], e)
                    continue
                if len(data) < 30000:
                    continue
                (d / fn).write_bytes(data)
                it.update({"datei": fn, "stichworte": q})
                lst.append(it)
                have.add(it["seite"])
                n += 1
                (d / "bilder.json").write_text(json.dumps(lst, indent=1, ensure_ascii=False))
                time.sleep(3)
        except Exception as e:
            print("  ! Suche", q, e)
        print(f"{thema}: {q} -> {n}", flush=True)
    (d / "bilder.json").write_text(json.dumps(lst, indent=1, ensure_ascii=False))
