"""BEISPIEL (Tesla-Schlaf, Dez. 2026) – je Story kopieren, Koordinaten/Orte/Texte anpassen. Braucht Pillow (auf dem Server:
/home/ubuntu/T-Shirts/.venv/bin/python) und osm.json aus der Overpass-API (Abfrage: motorway/primary/…, river, place, landuse).
Animierte Karte A70 Viereth -> Hallstadt aus OpenStreetMap-Daten (osm.json). Aufruf: .venv/bin/python karte.py SEKUNDEN AUS.mp4 de|en WECHSEL"""
import json, math, heapq, subprocess, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter
D = Path(__file__).resolve().parent; DAUER, OUT, L, WO = float(sys.argv[1]), sys.argv[2], sys.argv[3], float(sys.argv[4])
FO = D.parents[3] / "shorts/assets/fonts"
fn = {p.stem: str(p) for p in FO.iterdir()}
def F(n, s): return ImageFont.truetype(next(v for k, v in fn.items() if n in k), s)
el = json.load(open(D / "osm.json"))["elements"]
LAT0, LON0, MPX, SS = 49.9235, 10.829, 9.2, 2       # Mitte, Meter/Pixel im Vollbild, Überabtastung
MX, MY = 111320 * math.cos(math.radians(LAT0)), 111320
def P(lat, lon): return ((lon - LON0) * MX / MPX + 540, (LAT0 - lat) * MY / MPX + 760)
def pts(e): return [tuple(SS * c for c in P(g["lat"], g["lon"])) for g in e["geometry"]]
im = Image.new("RGB", (1080 * SS, 1920 * SS), "#12161c"); d = ImageDraw.Draw(im)
def typ(e, k, v): return e["type"] == "way" and e.get("tags", {}).get(k) == v
for e in el:
    if typ(e, "landuse", "forest") and len(e["geometry"]) > 3: d.polygon(pts(e), fill="#16211c")
for e in el:
    if typ(e, "landuse", "residential") and len(e["geometry"]) > 3: d.polygon(pts(e), fill="#262c36")
for e in el:
    if typ(e, "natural", "water") and len(e["geometry"]) > 3: d.polygon(pts(e), fill="#1d4461")
    if typ(e, "waterway", "river"): d.line(pts(e), fill="#1d4461", width=9 * SS // 2, joint="curve")
for h, c, w in (("tertiary", "#343c48", 2), ("secondary", "#3f4857", 3), ("primary", "#505b6c", 4), ("trunk", "#6b7486", 5), ("motorway", "#7f8ba0", 6)):
    for e in el:
        if typ(e, "highway", h): d.line(pts(e), fill=c, width=w * SS, joint="curve")
from PIL import ImageEnhance
im = ImageEnhance.Brightness(im).enhance(1.45)
# Route: kürzester Weg auf der A 70
G = {}
for e in el:
    if typ(e, "highway", "motorway") and "70" in e["tags"].get("ref", ""):
        g = [(round(q["lat"], 6), round(q["lon"], 6)) for q in e["geometry"]]
        for a, b in zip(g, g[1:]):
            m = math.hypot((a[0] - b[0]) * MY, (a[1] - b[1]) * MX); G.setdefault(a, []).append((b, m)); G.setdefault(b, [])
def nah(lat, lon): return sorted(G, key=lambda n: (n[0] - lat) ** 2 + (n[1] - lon) ** 2)
RG = {}
for u in G:
    for v, m in G[u]: RG.setdefault(v, []).append((u, m))
best = None                                         # rückwärts ab AS 15 Hallstadt: Startpunkt genau 8 km davor ("ab Viereth ... mindestens 8 km")
for z in nah(49.9210, 10.8756)[:12]:
    dist, nach, q = {z: 0}, {}, [(0, z)]
    while q:
        m, n = heapq.heappop(q)
        if m > dist[n]: continue
        for b, w in RG.get(n, []):
            if m + w < dist.get(b, 1e9): dist[b] = m + w; nach[b] = n; heapq.heappush(q, (m + w, b))
    for s, m in dist.items():
        if s[1] < 10.79 and (best is None or abs(m - 8000) < abs(best[0] - 8000)):
            w, n = [s], s
            while n != z: n = nach[n]; w.append(n)
            best = (m, w)
assert best, "keine Route"
print("Start", best[1][0], "Route km", round(best[0] / 1000, 2), "Punkte", len(best[1]))
R = [tuple(SS * c for c in P(*n)) for n in best[1]]
cum = [0.]
for a, b in zip(R, R[1:]): cum.append(cum[-1] + math.hypot(a[0] - b[0], a[1] - b[1]))
def bis(f):
    z = f * cum[-1]; o = [R[0]]
    for i in range(1, len(R)):
        if cum[i] <= z: o.append(R[i])
        else:
            k = (z - cum[i - 1]) / (cum[i] - cum[i - 1]); o.append(tuple(R[i - 1][j] + k * (R[i][j] - R[i - 1][j]) for j in (0, 1))); break
    return o
ORTE = [("Viereth", 49.9219, 10.7746, 0, 42, 40), ("Hallstadt", 49.9288, 10.8755, 0, -44, 40), ("Bamberg", 49.8916, 10.8868, 0, 10, 50), ("Bischberg", 49.9112, 10.8304, 0, 34, 30), ("Oberhaid", 49.9330, 10.8169, 0, -40, 30)]
fahrt, N = min(2.0, WO - .1), int(DAUER * 30)
def ease(x): x = max(0, min(1, x)); return x * x * (3 - 2 * x)
def text(dr, xy, s, f, fill, an="mm", stroke=4): dr.text(xy, s, font=f, fill=fill, anchor=an, stroke_width=stroke, stroke_fill="#0b0e12")
p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1080x1920", "-r", "30", "-i", "-", "-c:v", "libx264", "-crf", "17", "-preset", "medium", "-pix_fmt", "yuv420p", OUT], stdin=subprocess.PIPE)
for i in range(N):
    t = i / 30; f = ease((t - .15) / fahrt); w = bis(f); kopf = w[-1]
    z = 1.9 - .9 * ease(t / (fahrt + .3))           # Kamera: nah am Auto -> ganze Strecke
    cx, cy = [kopf[j] * (z - 1) / .9 + (540, 960)[j] * SS * (1 - (z - 1) / .9) for j in (0, 1)]
    if z > 1: cy += 200 * SS / z * (z - 1) / .9
    z = max(z, 1.0); bw, bh = 1080 * SS / z, 1920 * SS / z
    x0, y0 = min(max(cx - bw / 2, 0), 1080 * SS - bw), min(max(cy - bh / 2, 0), 1920 * SS - bh)
    fr = im.resize((1080, 1920), Image.BILINEAR, box=(x0, y0, x0 + bw, y0 + bh))
    S = lambda q: ((q[0] - x0) * 1080 / bw, (q[1] - y0) * 1080 / bw)
    pl = [S(q) for q in w]
    if len(pl) > 1:
        gl = Image.new("RGB", (540, 960)); ImageDraw.Draw(gl).line([(a / 2, b / 2) for a, b in pl], fill="#c08a10", width=16, joint="curve")
        from PIL import ImageChops
        fr = ImageChops.add(fr, gl.filter(ImageFilter.GaussianBlur(10)).resize((1080, 1920)))
    dr = ImageDraw.Draw(fr)
    if len(pl) > 1: dr.line(pl, fill="#ffd23f", width=13, joint="curve")
    for n, la, lo, dx, dy, s in ORTE:
        x, y = S(tuple(SS * c for c in P(la, lo))); b = F("ExtraBold", s).getlength(n) / 2 + 24; x = min(x + dx, 1080 - b) - dx if 0 < x < 1080 else x; text(dr, (x + dx, y + dy), n, F("ExtraBold" if s >= 40 else "SemiBold", s), "#ffffff" if s >= 40 else "#b9c2cf")
    for q in (R[0],) + ((R[-1],) if f > .97 else ()):
        x, y = S(q); dr.ellipse((x - 15, y - 15, x + 15, y + 15), fill="#ffd23f", outline="#12161c", width=5)
    x, y = S(kopf); dr.ellipse((x - 24, y - 24, x + 24, y + 24), fill="#ffffff", outline="#ffd23f", width=9)
    x, y = S(bis(.42)[-1])
    if f > .45: dr.rounded_rectangle((x - 58, y + 26, x + 58, y + 84), 12, fill="#1452a8", outline="#ffffff", width=4); dr.text((x, y + 55), "A 70", font=F("ExtraBold", 36), fill="#ffffff", anchor="mm")
    # Zähler oben, danach Geldbuße
    ov = Image.new("RGBA", (1080, 1920)); od = ImageDraw.Draw(ov)
    od.rounded_rectangle((250, 290, 830, 500), 34, fill=(16, 18, 24, 235))
    km = "8+ km" if f >= 1 else f"{8*f:.1f} km".replace(".", "," if L == "de" else ".")
    od.text((540, 352), "IM SCHLAF" if L == "de" else "ASLEEP FOR", font=F("SemiBold", 40), fill="#c4c4c8", anchor="mm"); od.text((540, 432), km, font=F("ExtraBold", 104), fill="#ffffff", anchor="mm")
    if t > WO:
        k = min(1, (t - WO) / .2); s = int(150 * (.75 + .25 * ease(k))); a = int(255 * k)
        od.rounded_rectangle((210, 950, 870, 1195), 34, fill=(16, 18, 24, int(240 * k)))
        od.text((540, 1002), "GELDBUSSE" if L == "de" else "FINE", font=F("SemiBold", 42), fill=(196, 196, 200, a), anchor="mm"); od.text((540, 1105), "250 €", font=F("ExtraBold", s), fill=(255, 210, 63, a), anchor="mm")
    od.text((540, 1440), "Karte: © OpenStreetMap-Mitwirkende" if L == "de" else "Map: © OpenStreetMap contributors", font=F("SemiBold", 28), fill=(200, 205, 214, 235), anchor="mm", stroke_width=3, stroke_fill="#0b0e12")
    od.text((540, 1400), "Damals im Einsatz: Tesla „Autopilot“" if L == "de" else "System back then: Tesla “Autopilot”", font=F("SemiBold", 32), fill=(220, 224, 230, 240), anchor="mm", stroke_width=3, stroke_fill="#0b0e12")
    fr.paste(ov, (0, 0), ov); p.stdin.write(fr.tobytes())
p.stdin.close(); assert p.wait() == 0
