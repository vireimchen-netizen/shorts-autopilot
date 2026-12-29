"""Kleine Auswahl Stock-Videos von Pixabay je Thema -> data/agent/bilder/videos/<thema>/ + pixabay.json
Nutzt den Schlüssel animated.pixabay_key aus config.yaml (wird nie ausgegeben). Wenige Clips je Suchwort:
Pixabay verbietet Massen-Downloads. Neue Clips haben "geprueft": false, bis sie angesehen wurden.
Aufruf im App-Ordner: .venv/bin/python <dieses Skript> ZIELORDNER [THEMA=Suchwort ...]"""
import json, re, subprocess, sys, time
from pathlib import Path
import requests, yaml

OUT = Path(sys.argv[1])
KEY = (yaml.safe_load(open("config.yaml", encoding="utf-8")).get("animated") or {}).get("pixabay_key")
if not KEY:
    sys.exit("Kein Pixabay-Schlüssel in der App (Einstellungen → Animierte Shorts).")
STANDARD = ["humanoide-roboter=humanoid robot", "humanoide-roboter=robot hand", "humanoide-roboter=android robot",
            "industrie-roboter=industrial robot", "industrie-roboter=factory automation", "industrie-roboter=welding robot",
            "chips-rechenzentren=microchip", "chips-rechenzentren=circuit board", "chips-rechenzentren=server room",
            "chips-rechenzentren=data center", "chips-rechenzentren=processor", "ki-abstrakt=artificial intelligence",
            "ki-abstrakt=neural network", "ki-abstrakt=programming code", "ki-abstrakt=hacker",
            "roboter-alltag=drone", "roboter-alltag=self driving car", "roboter-alltag=dishwasher"]
N = 3


def ff(*a):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *a], check=True)


for eintrag in sys.argv[2:] or STANDARD:
    thema, q = eintrag.split("=", 1)
    d = OUT / thema
    d.mkdir(parents=True, exist_ok=True)
    jf, n = d / "pixabay.json", 0
    lst = json.loads(jf.read_text()) if jf.exists() else []
    have = {x["seite"] for x in lst}
    if any(x["stichworte"] == q and x["quelle"] == "Pixabay" for x in lst):
        print(f"{thema}: {q} -> schon da", flush=True)
        continue
    try:
        r = requests.get("https://pixabay.com/api/videos/", timeout=30,
                         params={"key": KEY, "q": q, "per_page": 15, "safesearch": "true", "order": "popular"})
    except requests.RequestException as e:
        print(f"{thema}: {q} -> Netzfehler {type(e).__name__}")  # nie die URL ausgeben (enthält den Schlüssel)
        continue
    if r.status_code != 200:
        print(f"{thema}: {q} -> HTTP {r.status_code}")
        continue
    for v in r.json().get("hits", []):
        if n >= N:
            break
        fs = [f for f in v["videos"].values() if f.get("url") and min(f["width"], f["height"]) >= 720]
        if v["pageURL"] in have or v["duration"] < 4 or not fs:
            continue
        f = min(fs, key=lambda x: abs(min(x["width"], x["height"]) - 1080))
        name = f"pixabay-{re.sub(r'[^a-z0-9]+', '-', q.lower())}-{v['id']}"
        ziel, roh = d / f"{name}.mp4", d / f"{name}.roh"
        try:
            with requests.get(f["url"], timeout=120, stream=True) as g:
                g.raise_for_status()
                with open(roh, "wb") as h:
                    for b in g.iter_content(1 << 20):
                        h.write(b)
            t = min(v["duration"], 20)
            ff("-i", str(roh), "-t", str(t), "-an", "-vf", "scale='min(1920,iw)':-2,fps=30,format=yuv420p",
               "-c:v", "libx264", "-crf", "20", "-preset", "fast", str(ziel))
            # Stock-Motive füllen das Bild: mittig auf 9:16 zuschneiden
            ff("-i", str(ziel), "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
               "-c:v", "libx264", "-crf", "20", "-preset", "fast", str(d / f"{name}_hoch.mp4"))
            ff("-ss", str(t / 2), "-i", str(d / f"{name}_hoch.mp4"), "-frames:v", "1", "-vf", "scale=270:480",
               str(d / f"{name}.jpg"))
        except Exception as e:
            print("  !", name, type(e).__name__)
            continue
        finally:
            roh.unlink(missing_ok=True)
        lst.append({"seite": v["pageURL"], "titel": v.get("tags", ""), "urheber": v.get("user", ""),
                    "lizenz": "Pixabay Content License", "lizenz_url": "https://pixabay.com/service/license-summary/",
                    "quelle": "Pixabay", "datei": ziel.name, "hochformat": f"{name}_hoch.mp4", "vorschau": f"{name}.jpg",
                    "sekunden": t, "original_aufloesung": f"{f['width']}x{f['height']}", "stichworte": q, "geprueft": False})
        have.add(v["pageURL"])
        jf.write_text(json.dumps(lst, indent=1, ensure_ascii=False))
        n += 1
        time.sleep(1)
    print(f"{thema}: {q} -> {n}", flush=True)
