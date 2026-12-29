"""Freie Videos (Wikimedia Commons, NASA) je Thema holen -> data/agent/bilder/videos/<thema>/ + videos.json
Je Clip: NAME.mp4 (Original-Format, H.264, max. 1080p, max. 30 s, ohne Ton), NAME_hoch.mp4 (1080x1920:
Original mittig, unscharfer Hintergrund), NAME.jpg (Vorschaubild).
Aufruf: python3 -I videos_holen.py ZIELORDNER ROHORDNER"""
import json, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

OUT, RAW = Path(sys.argv[1]), Path(sys.argv[2])
RAW.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "ShortsVideoLibrary/1.0 (personal, non-commercial research tool)"}
OK_LIC = re.compile(r"^(public domain|pd|cc0|cc by(-sa)? \d)", re.I)
MAX_MB = 250
MAX_S = 30

THEMEN = {
    "humanoide-roboter": [("commons", q) for q in ["humanoid robot", "robot walking", "Boston Dynamics Atlas", "ASIMO",
                          "Unitree robot", "robot dog", "Ameca robot", "robot hand"]],
    "industrie-roboter": [("commons", q) for q in ["industrial robot", "robot arm", "Kuka robot", "assembly line robots",
                          "car factory robots", "warehouse robot"]],
    "chips-rechenzentren": [("commons", q) for q in ["semiconductor", "silicon wafer", "data center", "supercomputer",
                            "server room", "microchip", "cleanroom", "circuit board"]],
    "roboter-alltag": [("commons", q) for q in ["self-driving car", "autonomous vehicle", "delivery robot", "drone flight",
                       "surgical robot", "robot vacuum"]],
    "raumfahrt": [("nasa", q) for q in ["Robonaut", "Valkyrie robot", "Astrobee", "robotic arm space station",
                  "Mars rover animation", "Ingenuity helicopter flight"]],
}
PER_QUERY = 3


def fetch(u, tries=5, timeout=120):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code != 429 or i == tries - 1:
                raise
            time.sleep(int(e.headers.get("Retry-After") or 0) or 15 * (i + 1))


def download(u, ziel):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=300) as r, open(ziel, "wb") as f:
        n = 0
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            n += len(b)
            if n > MAX_MB << 20:
                raise ValueError("zu groß")
            f.write(b)


def get(url, params):
    for i in range(6):
        time.sleep(3 + 20 * i)
        d = json.loads(fetch(url + "?" + urllib.parse.urlencode(params)))
        if "error" not in d:
            return d
        print("  … API beschäftigt, warte", d["error"].get("code"), flush=True)
    return {}


def strip(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html or "")).strip()


def commons(q):
    d = get("https://commons.wikimedia.org/w/api.php", {
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": 20,
        "gsrsearch": f"{q} filetype:video", "prop": "imageinfo", "iiprop": "url|size|extmetadata|mime|mediatype"})
    pages = sorted((d.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
    for p in pages:
        ii = (p.get("imageinfo") or [{}])[0]
        md = ii.get("extmetadata", {})
        lic = strip(md.get("LicenseShortName", {}).get("value"))
        if not str(ii.get("mime", "")).startswith("video/") or not OK_LIC.match(lic):
            continue
        if min(ii.get("width", 0), ii.get("height", 0)) < 480 or ii.get("size", 0) > MAX_MB << 20:
            continue
        yield {"url": ii["url"], "seite": ii.get("descriptionurl"), "titel": p["title"][5:],
               "beschreibung": strip(md.get("ImageDescription", {}).get("value"))[:300],
               "urheber": strip(md.get("Artist", {}).get("value"))[:150], "lizenz": lic,
               "lizenz_url": strip(md.get("LicenseUrl", {}).get("value")), "quelle": "Wikimedia Commons"}


def nasa(q):
    d = get("https://images-api.nasa.gov/search", {"q": q, "media_type": "video"})
    for it in d.get("collection", {}).get("items", [])[:15]:
        m = it["data"][0]
        nid = m["nasa_id"]
        try:
            hrefs = [x["href"] for x in json.loads(fetch(f"https://images-api.nasa.gov/asset/{urllib.parse.quote(nid)}"))
                     ["collection"]["items"]]
        except Exception:
            continue
        mp4 = next((h for k in ("~large.mp4", "~medium.mp4", "~orig.mp4", "~mobile.mp4") for h in hrefs if h.endswith(k)), None)
        if not mp4:
            continue
        yield {"url": mp4.replace("http://", "https://"), "seite": f"https://images.nasa.gov/details/{urllib.parse.quote(nid)}",
               "titel": m.get("title", nid), "beschreibung": strip(m.get("description"))[:300],
               "urheber": m.get("photographer") or m.get("center") or "NASA", "lizenz": "Public domain (NASA)",
               "lizenz_url": "https://www.nasa.gov/nasa-brand-center/images-and-media/", "quelle": "NASA Image Library"}


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


def ff(*args):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *args], check=True, stdin=subprocess.DEVNULL)


def info(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:format=duration", "-of", "json", str(f)], capture_output=True, text=True)
    j = json.loads(r.stdout or "{}")
    s = (j.get("streams") or [{}])[0]
    return s.get("width", 0), s.get("height", 0), float((j.get("format") or {}).get("duration") or 0)


for thema, queries in THEMEN.items():
    d = OUT / thema
    d.mkdir(parents=True, exist_ok=True)
    jf = d / "videos.json"
    lst = json.loads(jf.read_text()) if jf.exists() else []
    lst = [x for x in lst if (d / x["datei"]).exists()]
    have = {x["seite"] for x in lst}
    for src, q in queries:
        if any(x.get("stichworte") == q for x in lst):
            print(f"{thema}: {q} -> schon da", flush=True)
            continue
        n = 0
        try:
            for it in (commons(q) if src == "commons" else nasa(q)):
                if n >= PER_QUERY:
                    break
                if it["seite"] in have:
                    continue
                name = f"{slug(q)}-{n + 1}"
                raw = RAW / f"{thema}_{name}{Path(urllib.parse.urlparse(it['url']).path).suffix or '.bin'}"
                try:
                    download(it["url"], raw)
                    w, h, dur = info(raw)
                    if min(w, h) < 480 or dur < 3:
                        print("  - übersprungen (klein/kurz)", it["titel"][:60])
                        continue
                    t = min(dur, MAX_S)
                    ff("-i", str(raw), "-t", f"{t:.2f}", "-an", "-vf",
                       "scale='min(1920,iw)':-2,fps=30,format=yuv420p", "-c:v", "libx264", "-crf", "20",
                       "-preset", "medium", str(d / f"{name}.mp4"))
                    ff("-i", str(d / f"{name}.mp4"), "-filter_complex",
                       "[0:v]split[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
                       "boxblur=30:3,eq=brightness=-0.15[bg];[b]scale=1080:-2[fg];[bg][fg]overlay=0:(H-h)/2,format=yuv420p",
                       "-c:v", "libx264", "-crf", "20", "-preset", "medium", str(d / f"{name}_hoch.mp4"))
                    ff("-ss", f"{t / 2:.2f}", "-i", str(d / f"{name}.mp4"), "-frames:v", "1", "-vf", "scale=480:-2",
                       str(d / f"{name}.jpg"))
                except Exception as e:
                    print("  ! ", it["titel"][:60], e)
                    continue
                it.update({"datei": f"{name}.mp4", "hochformat": f"{name}_hoch.mp4", "vorschau": f"{name}.jpg",
                           "sekunden": round(t, 1), "original_aufloesung": f"{w}x{h}", "stichworte": q})
                lst.append(it)
                have.add(it["seite"])
                n += 1
                jf.write_text(json.dumps(lst, indent=1, ensure_ascii=False))
                time.sleep(3)
        except Exception as e:
            print("  ! Suche", q, e)
        print(f"{thema}: {q} -> {n}", flush=True)
    jf.write_text(json.dumps(lst, indent=1, ensure_ascii=False))
print("fertig")
