"""Kugel-Duell-Liga: zwei Kämpfer-Kugeln mit Waffe und Lebensbalken, echte Physik, offener Ausgang.

Idee (Recherche 12/2026): Was in Simulations-Shorts gerade läuft, hat im ersten Bild ein Ziel und zwei Seiten
(„Wer gewinnt?“), einen wirklich offenen Ausgang und alle paar Sekunden eine Wendung.
- Jeder Kämpfer hat eine Fähigkeit, die mit jedem Treffer wächst (Klinge länger, Bohrer schneller, …).
- Die Arena ändert die Regeln (schrumpft, schneller, Sudden Death).
- Viele Durchläufe werden vorab gerechnet, genommen wird ein knapper mit Führungswechseln – das Ergebnis wird nicht
  gesteuert, nur ausgewählt.
- Liga: Der Sieger bleibt („Wer stoppt Mochi?“), die Tabelle und das nächste Duell stehen am Ende.
- Jeder Treffer spielt den nächsten Ton eines Lieds (unser Markenzeichen).
"""
from __future__ import annotations

import json
import math
import random
import subprocess
from pathlib import Path

import cv2
import numpy as np

from .ballmusic import FPS, H, SR, W, _write_wav, synth
from .escape import _add, _bass, _kick, _noise, _pad, _snare, glass

CX, CY = W // 2, 1010
R0 = 430.0          # Arena-Radius
BR = 66.0           # Kugel-Radius
GRAV = 1100.0
DT = 1 / 240
MAX_T = 50.0
VENOM = 0.75        # Gift-Schaden pro Stapel und Sekunde
EVENTS = [(12.0, "shrink", "ARENA SHRINKS!"), (22.0, "speed", "SPEED UP!"), (32.0, "sudden", "SUDDEN DEATH!")]

# Schlüssel: Name, Art, Farbe (BGR), Fähigkeit, Waffe
FIGHTERS = {
    "mochi": ("MOCHI", "cat", (40, 140, 255), "blade", "KATANA"),
    "drillbot": ("DRILL BOT", "robot", (235, 190, 40), "spin", "DRILL"),
    "hamster": ("HAMMER HAMSTER", "hamster", (70, 160, 225), "power", "HAMMER"),
    "panda": ("SHURIKEN PANDA", "panda", (225, 225, 230), "multi", "SHURIKEN"),
    "vacbot": ("VACUUM BOT", "robot", (225, 90, 200), "dash", "DASH"),
    "frog": ("VENOM FROG", "frog", (80, 215, 110), "venom", "VENOM"),
}
ABILITY_TEXT = {"blade": "BLADE GROWS EVERY HIT", "spin": "SPINS FASTER EVERY HIT", "power": "HITS HARDER EVERY HIT",
                "multi": "+1 BLADE EVERY HIT", "dash": "GETS FASTER EVERY HIT", "venom": "POISON STACKS EVERY HIT"}
TITLES = ["{a} vs {b} – who wins?", "Episode {n}: {a} vs {b}", "Only one survives: {a} vs {b}",
          "Can {b} stop {a}?"]
HASHTAGS = "#shorts #simulation #satisfying #ballbattle #whowins #cat #robot"


# ------------------------------------------------------------------ Liga
def league(db, topic):
    """Tabelle, Folge und nächstes Duell aus den bisherigen Duell-Shorts dieses Themas."""
    rows = []
    for r in db.q("SELECT features, created_at FROM clips WHERE topic=? AND COALESCE(status, '') != 'rejected' "
                  "ORDER BY created_at", (topic,)):
        try:
            f = json.loads(r["features"] or "{}")
        except ValueError:
            continue
        if f.get("format") == "duel" and f.get("winner"):
            rows.append(f)
    table = {k: [0, 0] for k in FIGHTERS}
    for f in rows:
        for k in (f["a"], f["b"]):
            if k in table:
                table[k][1 if k != f["winner"] else 0] += 1
    nxt = rows[-1].get("next") if rows else None
    if not nxt or any(k not in FIGHTERS for k in nxt):
        nxt = ["mochi", "drillbot"]
    streak = 0
    if rows:
        champ = rows[-1]["winner"]
        for f in reversed(rows):
            if f["winner"] != champ:
                break
            streak += 1
    return {"episode": len(rows) + 1, "table": table, "next": nxt, "streak": streak,
            "champ": rows[-1]["winner"] if rows else None,
            "last": [(f["a"], f["b"]) for f in rows]}


def next_pair(winner, a, b, lg):
    """Sieger bleibt; Herausforderer ist, wer am längsten nicht gekämpft hat."""
    wait = {k: 10 ** 6 for k in FIGHTERS}
    for i, (x, y) in enumerate(lg["last"] + [(a, b)]):
        wait[x] = wait[y] = -i
    cands = [k for k in FIGHTERS if k not in (a, b)] or [k for k in FIGHTERS if k != winner]
    return [winner, max(cands, key=lambda k: (wait[k], random.random()))]


# ------------------------------------------------------------------ Physik
def _seg_point(px, py, ax, ay, bx, by):
    abx, aby = bx - ax, by - ay
    t = ((px - ax) * abx + (py - ay) * aby) / max(abx * abx + aby * aby, 1e-9)
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    return math.hypot(px - ax - abx * t, py - ay - aby * t)


def _seg_seg(s1, s2):
    (ax, ay, bx, by), (cx, cy, dx, dy) = s1, s2

    def ccw(px, py, qx, qy, rx, ry):
        return (ry - py) * (qx - px) > (qy - py) * (rx - px)
    if ccw(ax, ay, cx, cy, dx, dy) != ccw(bx, by, cx, cy, dx, dy) and \
            ccw(ax, ay, bx, by, cx, cy) != ccw(ax, ay, bx, by, dx, dy):
        return 0.0
    return min(_seg_point(ax, ay, cx, cy, dx, dy), _seg_point(bx, by, cx, cy, dx, dy),
               _seg_point(cx, cy, ax, ay, bx, by), _seg_point(dx, dy, ax, ay, bx, by))


class F:
    def __init__(self, key, name):
        self.key = key
        n, self.species, self.col, self.ab, self.weapon = FIGHTERS[key]
        self.name = name.upper() if key == "mochi" else n
        self.hp = 100.0
        self.L = {"blade": 78, "spin": 66, "power": 64, "multi": 55, "dash": 56, "venom": 66}[self.ab]
        self.dmg = {"blade": 9, "spin": 9, "power": 6, "multi": 4, "dash": 10, "venom": 3}[self.ab]
        self.omega = 3.8 if self.ab == "spin" else 3.0
        self.blades = 1
        self.speed = 1.0
        self.poison = 0          # Gift-Stapel AUF dem Gegner
        self.cool = 0.0
        self.hits = 0

    def stat(self):
        return {"blade": f"BLADE {self.L:.0f}", "spin": f"SPIN {self.omega:.1f}", "power": f"DAMAGE {self.dmg:.0f}",
                "multi": f"BLADES {self.blades}", "dash": f"SPEED x{self.speed:.2f}",
                "venom": f"POISON x{self.poison}"}[self.ab]

    def level_up(self):
        if self.ab == "blade":
            self.L = min(250, self.L + 14)
        elif self.ab == "spin":
            self.omega = min(16, self.omega + 1.1)
        elif self.ab == "power":
            self.dmg = min(26, self.dmg + 2)
        elif self.ab == "multi":
            self.blades = min(4, 1 + self.hits // 2)
        elif self.ab == "dash":
            self.speed = min(2.2, self.speed + 0.15)
            self.omega = 3.0 * self.speed
        elif self.ab == "venom":
            self.poison += 1

    def segments(self, x, y, th):
        out = []
        for k in range(self.blades):
            a = th + k * 2 * math.pi / self.blades
            c, s = math.cos(a), math.sin(a)
            out.append((x + c * (BR - 4), y + s * (BR - 4), x + c * (BR + self.L), y + s * (BR + self.L)))
        return out




def simulate(ka, kb, name, rnd):
    """Ein Kampf (reine Python-Zahlen, schnell). Ergebnis: Abtastwerte (120 Hz), Ereignisse, Verlierer oder None."""
    fs = [F(ka, name), F(kb, name)]
    px = [CX - 170.0, CX + 170.0]
    py = [CY + rnd.uniform(-60, 60), CY + rnd.uniform(-60, 60)]
    vx = [rnd.uniform(300, 650), -rnd.uniform(300, 650)]
    vy = [rnd.uniform(-700, -300), rnd.uniform(-700, -300)]
    th = [rnd.uniform(0, 6.3), rnd.uniform(0, 6.3)]
    sp = [1 if rnd.random() < .5 else -1, 1 if rnd.random() < .5 else -1]
    vmin = rnd.uniform(620, 720)
    R, mult, dmul = R0, 1.0, 1.0
    samples, events = [], []
    t, step, ko, ev_i = 0.0, 0, None, 0
    wall_cool = [0.0, 0.0]
    while t < MAX_T:
        if ev_i < len(EVENTS) and t >= EVENTS[ev_i][0]:
            kind = EVENTS[ev_i][1]
            events.append((t, "event", ev_i))
            if kind == "speed":
                mult = 1.3
                vx = [x * 1.3 for x in vx]
                vy = [x * 1.3 for x in vy]
            elif kind == "sudden":
                dmul = 2.0
            ev_i += 1
        if t >= EVENTS[0][0]:
            R = R0 - 100 * min(1.0, (t - EVENTS[0][0]) / 1.5)
        for i in (0, 1):
            f = fs[i]
            vy[i] += GRAV * DT
            px[i] += vx[i] * DT
            py[i] += vy[i] * DT
            th[i] += sp[i] * f.omega * DT
            dx, dy = px[i] - CX, py[i] - CY
            dist = math.hypot(dx, dy)
            if dist > R - BR:
                nx, ny = dx / dist, dy / dist
                px[i], py[i] = CX + nx * (R - BR), CY + ny * (R - BR)
                vn = vx[i] * nx + vy[i] * ny
                if vn > 0:
                    vx[i] -= 2 * vn * nx
                    vy[i] -= 2 * vn * ny
                s = math.hypot(vx[i], vy[i])
                want = vmin * mult * f.speed
                if s < want:
                    vx[i] *= want / max(s, 1e-6)
                    vy[i] *= want / max(s, 1e-6)
                if t > wall_cool[i]:
                    events.append((t, "wall", i))
                    wall_cool[i] = t + 0.09
            f.cool = max(0.0, f.cool - DT)
        dx, dy = px[1] - px[0], py[1] - py[0]
        dist = math.hypot(dx, dy)
        if dist < 2 * BR:  # Kugel gegen Kugel
            nx, ny = dx / max(dist, 1e-6), dy / max(dist, 1e-6)
            rel = (vx[0] - vx[1]) * nx + (vy[0] - vy[1]) * ny
            if rel > 0:
                vx[0] -= rel * nx
                vy[0] -= rel * ny
                vx[1] += rel * nx
                vy[1] += rel * ny
                events.append((t, "bump", 0))
            ov = (2 * BR - dist) / 2
            px[0] -= nx * ov
            py[0] -= ny * ov
            px[1] += nx * ov
            py[1] += ny * ov
        segs = [fs[0].segments(px[0], py[0], th[0]), fs[1].segments(px[1], py[1], th[1])]
        if fs[0].cool <= 0 and fs[1].cool <= 0:
            done = False
            for s0 in segs[0]:
                for s1 in segs[1]:
                    if _seg_seg(s0, s1) < 9:
                        sp = [-sp[0], -sp[1]]
                        fs[0].cool = fs[1].cool = 0.2
                        events.append((t, "parry", ((s0[0] + s0[2]) / 2, (s0[1] + s0[3]) / 2)))
                        done = True
                        break
                if done:
                    break
        for i in (0, 1):
            f, o, j = fs[i], fs[1 - i], 1 - i
            if f.cool > 0:
                continue
            for ax, ay, bx, by in segs[i]:
                if _seg_point(px[j], py[j], ax, ay, bx, by) < BR:
                    dmg = f.dmg * dmul
                    o.hp -= dmg
                    f.hits += 1
                    f.level_up()
                    f.cool = 0.32
                    dx, dy = px[j] - px[i], py[j] - py[i]
                    d = max(math.hypot(dx, dy), 1e-6)
                    vx[j] += dx / d * 260
                    vy[j] += dy / d * 260
                    events.append((t, "hit", (i, round(dmg), px[j], py[j])))
                    break
        for i in (0, 1):  # Gift
            if fs[i].poison:
                fs[1 - i].hp -= fs[i].poison * VENOM * dmul * DT
        if step % 2 == 0 or fs[0].hp <= 0 or fs[1].hp <= 0:
            samples.append((t, (px[0], py[0]), (px[1], py[1]), th[0], th[1], max(0.0, fs[0].hp),
                            max(0.0, fs[1].hp), R, fs[0].stat(), fs[1].stat(), fs[0].L, fs[1].L,
                            fs[0].blades, fs[1].blades, fs[0].dmg, fs[1].dmg))
        if fs[0].hp <= 0 or fs[1].hp <= 0:
            ko = 0 if fs[0].hp <= 0 else 1
            break
        t += DT
        step += 1
    return {"samples": samples, "events": events, "loser": ko, "t": t, "fs": fs}


def excitement(res):
    """Wie spannend war der Kampf? None = nicht brauchbar."""
    if res["loser"] is None or not 19 <= res["t"] <= 44:
        return None
    hp = np.array([(s[5], s[6]) for s in res["samples"]])
    diff = hp[:, 0] - hp[:, 1]
    lead, changes = 0, 0
    for d in diff:
        s = 1 if d > 6 else (-1 if d < -6 else 0)
        if s and lead and s != lead:
            changes += 1
        if s:
            lead = s
    win = 1 - res["loser"]
    win_hp = hp[-1, win]
    hits = [f.hits for f in res["fs"]]
    if changes < 2 or min(hits) < 4 or win_hp > 55:
        return None
    return changes * 2.0 + (55 - win_hp) / 8 + min(hits) * 0.2


def pick_fight(ka, kb, name, seed, log=print, tries=80):
    rnd = random.Random(seed)
    best, best_s = None, -1
    for _ in range(tries):
        res = simulate(ka, kb, name, random.Random(rnd.random()))
        s = excitement(res)
        if s is not None and s + rnd.random() > best_s:
            best, best_s = res, s + rnd.random()
            if best_s > 9:
                break
    if best is None:  # Notfall: irgendein Kampf mit K.o.
        for _ in range(60):
            res = simulate(ka, kb, name, random.Random(rnd.random()))
            if res["loser"] is not None and 12 <= res["t"] <= 48:
                return res
        raise RuntimeError("Kein brauchbarer Kampf gefunden")
    return best


# ------------------------------------------------------------------ Zeichnen
_FONTS = {}


def font(size, bold=True):
    from PIL import ImageFont
    k = (size, bold)
    if k not in _FONTS:
        base = Path(__file__).parent / "assets" / "fonts"
        for p in ((base / "Inter-ExtraBold.otf") if bold else (base / "Inter-SemiBold.otf"),
                  Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")):
            if p.exists():
                _FONTS[k] = ImageFont.truetype(str(p), size)
                break
        else:
            _FONTS[k] = ImageFont.load_default()
    return _FONTS[k]


_TXT = {}


def txt_patch(s, size, col, bold=True, maxw=None):
    """Text als kleines RGBA-Bild (gecacht), mit weichem Schatten statt dicker Kontur."""
    from PIL import Image, ImageDraw, ImageFilter
    k = (s, size, col, bold, maxw)
    if k not in _TXT:
        f = font(size, bold)
        d0 = ImageDraw.Draw(Image.new("L", (1, 1)))
        while maxw and d0.textlength(s, font=f) > maxw and size > 20:
            size -= 2
            f = font(size, bold)
        w = int(d0.textlength(s, font=f)) + 24
        h = int(size * 1.35) + 24
        sh = Image.new("L", (w, h), 0)
        ImageDraw.Draw(sh).text((12, 14), s, font=f, fill=200)
        sh = sh.filter(ImageFilter.GaussianBlur(5))
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        im.putalpha(sh)
        im = Image.composite(Image.new("RGBA", (w, h), (0, 0, 0, 255)), im, sh)
        im.putalpha(sh)
        ImageDraw.Draw(im).text((12, 10), s, font=f, fill=(col[2], col[1], col[0], 255))
        a = np.array(im)
        _TXT[k] = (a[..., [2, 1, 0]].astype(np.float32), a[..., 3:4].astype(np.float32) / 255)
    return _TXT[k]


def put(img, s, x, y, size, col=(255, 255, 255), anchor="c", alpha=1.0, bold=True, maxw=None, scale=1.0):
    rgb, a = txt_patch(s, size, col, bold, maxw)
    if scale != 1.0:
        rgb = cv2.resize(rgb, None, fx=scale, fy=scale)
        a = cv2.resize(a, None, fx=scale, fy=scale)[..., None]
    h, w = a.shape[:2]
    x0 = int(x - (w / 2 if anchor == "c" else (w - 12 if anchor == "r" else 12)))
    y0 = int(y - h / 2)
    xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
    if xa >= xb or ya >= yb:
        return
    sub_a = a[ya - y0:yb - y0, xa - x0:xb - x0] * alpha
    roi = img[ya:yb, xa:xb].astype(np.float32)
    img[ya:yb, xa:xb] = (rgb[ya - y0:yb - y0, xa - x0:xb - x0] * sub_a + roi * (1 - sub_a)).astype(np.uint8)


def background(seed):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    top, bot = np.array([34, 14, 18], np.float32), np.array([12, 6, 8], np.float32)
    k = (yy / H)[..., None]
    img = top * (1 - k) + bot * k
    r = np.sqrt((xx - CX) ** 2 + (yy - CY) ** 2)
    glow = np.exp(-(r / 620) ** 2)[..., None]
    img += glow * np.array([40, 26, 30], np.float32)
    # Arena-Boden: dezentes Raster
    floor = np.zeros((H, W), np.float32)
    for g in range(-12, 13):
        cv2.line(floor, (0, CY + g * 60), (W, CY + g * 60), 1.0, 1, cv2.LINE_AA)
        cv2.line(floor, (CX + g * 60, 0), (CX + g * 60, H), 1.0, 1, cv2.LINE_AA)
    floor *= np.clip(1 - r / R0, 0, 1) ** 0.6
    img += floor[..., None] * 10
    # Bokeh
    for _ in range(22):
        x, y, rad = rng.uniform(0, W), rng.uniform(0, H), rng.uniform(20, 70)
        m = np.zeros((H, W), np.float32)
        cv2.circle(m, (int(x), int(y)), int(rad), 1.0, -1, cv2.LINE_AA)
        img += cv2.GaussianBlur(m, (0, 0), rad * 0.4)[..., None] * np.array(rng.uniform(6, 16, 3), np.float32)
    vig = np.clip(1.15 - ((xx - CX) ** 2 / (W * 0.75) ** 2 + (yy - CY) ** 2 / (H * 0.6) ** 2), 0.35, 1)[..., None]
    img = img * vig + rng.normal(0, 2.0, (H, W, 1))
    return np.clip(img, 0, 255).astype(np.uint8)


def body_sprite(species, col, r=int(BR)):
    """Kugel-Körper mit Schattierung und Merkmalen der Art (2x gerechnet, dann verkleinert = weiche Kanten)."""
    S = 2
    n = int(r * 2.9) * S
    c = n // 2
    rr = r * S
    img = np.zeros((n, n, 3), np.float32)
    a = np.zeros((n, n), np.float32)
    col = np.array(col, np.float32)

    def disk(x, y, rad, color, alpha=1.0):
        m = np.zeros((n, n), np.float32)
        cv2.circle(m, (int(x), int(y)), int(rad), 1.0, -1, cv2.LINE_AA)
        img[:] = img * (1 - m[..., None] * alpha) + np.array(color, np.float32) * m[..., None] * alpha
        a[:] = np.maximum(a, m * alpha)

    def poly(pts, color):
        m = np.zeros((n, n), np.float32)
        cv2.fillPoly(m, [np.array(pts, np.int32)], 1.0, cv2.LINE_AA)
        img[:] = img * (1 - m[..., None]) + np.array(color, np.float32) * m[..., None]
        a[:] = np.maximum(a, m)

    if species == "cat":
        for sx in (-1, 1):
            poly([(c + sx * rr * 0.95, c - rr * 0.35), (c + sx * rr * 0.75, c - rr * 1.35), (c + sx * rr * 0.2, c - rr * 0.9)], col)
            poly([(c + sx * rr * 0.82, c - rr * 0.55), (c + sx * rr * 0.72, c - rr * 1.12), (c + sx * rr * 0.38, c - rr * 0.88)], (150, 140, 235))
    elif species in ("hamster", "panda"):
        ec = (30, 30, 34) if species == "panda" else col * 0.8
        for sx in (-1, 1):
            disk(c + sx * rr * 0.7, c - rr * 0.78, rr * 0.36, ec)
    elif species == "frog":
        for sx in (-1, 1):
            disk(c + sx * rr * 0.45, c - rr * 0.85, rr * 0.38, col)
    elif species == "robot":
        cv2.line(img, (c, c - rr), (c, int(c - rr * 1.35)), (200, 200, 210), 3 * S, cv2.LINE_AA)
        cv2.line(a, (c, c - rr), (c, int(c - rr * 1.35)), 1.0, 3 * S, cv2.LINE_AA)
        disk(c, c - rr * 1.38, rr * 0.13, (80, 80, 255))
    disk(c, c, rr, col)
    if species == "panda":
        for sx in (-1, 1):
            m = np.zeros((n, n), np.float32)
            cv2.ellipse(m, (int(c + sx * rr * 0.38), int(c - rr * 0.08)), (int(rr * 0.26), int(rr * 0.34)), sx * 30, 0, 360, 1.0, -1, cv2.LINE_AA)
            img[:] = img * (1 - m[..., None]) + np.array((30, 30, 34), np.float32) * m[..., None]
    if species == "robot":
        m = np.zeros((n, n), np.float32)
        cv2.rectangle(m, (int(c - rr * 0.72), int(c - rr * 0.42)), (int(c + rr * 0.72), int(c + rr * 0.22)), 1.0, -1, cv2.LINE_AA)
        m = cv2.GaussianBlur(m, (0, 0), 3)
        img[:] = img * (1 - m[..., None]) + np.array((40, 24, 20), np.float32) * m[..., None]
    # Licht: Kugel-Schattierung + Glanzpunkt
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    X, Y = (xx - c) / rr, (yy - c) / rr
    d = np.sqrt(X ** 2 + Y ** 2)
    nz = np.sqrt(np.clip(1 - d ** 2, 0, 1))
    shade = np.clip(0.55 + 0.6 * (-0.4 * X - 0.5 * Y + 0.77 * nz), 0.35, 1.25)
    inside = (d < 1.0).astype(np.float32)
    img = img * (shade * inside + (1 - inside) * 0.95)[..., None]
    spec = np.exp(-(((X + 0.38) ** 2 + (Y + 0.42) ** 2) / 0.03)) * inside
    img += spec[..., None] * 120
    img = cv2.resize(np.clip(img, 0, 255), (n // S, n // S), interpolation=cv2.INTER_AREA)
    a = cv2.resize(a, (n // S, n // S), interpolation=cv2.INTER_AREA)
    return img.astype(np.float32), a[..., None]


def blit(img, sprite, x, y, tint=0.0):
    rgb, a = sprite
    h, w = a.shape[:2]
    x0, y0 = int(x - w / 2), int(y - h / 2)
    xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
    if xa >= xb or ya >= yb:
        return
    s_rgb = rgb[ya - y0:yb - y0, xa - x0:xb - x0]
    if tint:
        s_rgb = s_rgb * (1 - tint) + 255 * tint
    s_a = a[ya - y0:yb - y0, xa - x0:xb - x0]
    roi = img[ya:yb, xa:xb].astype(np.float32)
    img[ya:yb, xa:xb] = (s_rgb * s_a + roi * (1 - s_a)).astype(np.uint8)


def face(img, f, x, y, look, mood):
    """Augen und Mund: mood = normal | hurt | ko | win | scared."""
    robot = f.species == "robot"
    for sx in (-1, 1):
        ex, ey = int(x + sx * BR * 0.36), int(y - BR * 0.12)
        if mood == "ko":
            for dx in (-1, 1):
                cv2.line(img, (ex - 10, ey - 10 * dx), (ex + 10, ey + 10 * dx), (20, 20, 30), 5, cv2.LINE_AA)
        elif mood == "hurt":  # > <
            tip = (ex + 9 * -sx, ey)
            cv2.line(img, (ex + 9 * sx, ey - 9), tip, (20, 20, 30), 5, cv2.LINE_AA)
            cv2.line(img, (ex + 9 * sx, ey + 9), tip, (20, 20, 30), 5, cv2.LINE_AA)
        elif mood == "win":
            cv2.ellipse(img, (ex, ey + 4), (11, 9), 0, 180, 360, (20, 20, 30), 5, cv2.LINE_AA)
        elif robot:
            c = (255, 255, 120) if f.col[0] > 150 else (120, 255, 255)
            cv2.circle(img, (ex + int(look[0] * 5), ey + int(look[1] * 4)), 10, c, -1, cv2.LINE_AA)
        else:
            cv2.circle(img, (ex, ey), 14, (250, 250, 250), -1, cv2.LINE_AA)
            px, py = ex + int(look[0] * 6), ey + int(look[1] * 5)
            cv2.circle(img, (px, py), 8 if mood != "scared" else 5, (25, 20, 30), -1, cv2.LINE_AA)
            cv2.circle(img, (px - 3, py - 3), 3, (255, 255, 255), -1, cv2.LINE_AA)
    my = int(y + BR * 0.32)
    if mood in ("win",):
        cv2.ellipse(img, (int(x), my - 4), (16, 13), 0, 0, 180, (30, 20, 40), -1, cv2.LINE_AA)
    elif mood in ("hurt", "ko", "scared"):
        cv2.ellipse(img, (int(x), my + 4), (11, 8), 0, 180, 360, (30, 20, 40), 4, cv2.LINE_AA)
    elif not robot:
        cv2.ellipse(img, (int(x) - 7, my), (7, 6), 0, 0, 180, (30, 20, 40), 3, cv2.LINE_AA)
        cv2.ellipse(img, (int(x) + 7, my), (7, 6), 0, 0, 180, (30, 20, 40), 3, cv2.LINE_AA)
    else:
        cv2.line(img, (int(x) - 14, my), (int(x) + 14, my), (120, 255, 255), 3, cv2.LINE_AA)


def weapon(img, glow, f, p, th, L, blades, dmg, t):
    col = tuple(int(c) for c in f.col)
    bright = tuple(int(min(255, c * 0.5 + 140)) for c in f.col)
    for k in range(blades):
        a = th + k * 2 * math.pi / blades
        d = np.array([math.cos(a), math.sin(a)])
        nrm = np.array([-d[1], d[0]])
        a0, b0 = p + d * (BR - 4), p + d * (BR + L)
        P = lambda v: (int(v[0]), int(v[1]))  # noqa: E731
        if f.ab in ("blade", "dash", "venom", "multi"):
            w = {"blade": 13, "dash": 11, "venom": 10, "multi": 12}[f.ab]
            tip = b0 + d * 22
            pts = np.array([P(a0 + nrm * w / 2), P(b0 + nrm * w / 2), P(tip), P(b0 - nrm * w / 2), P(a0 - nrm * w / 2)])
            cv2.fillPoly(img, [pts], (235, 235, 245), cv2.LINE_AA)
            cv2.line(img, P(a0), P(tip), col, 3, cv2.LINE_AA)
            cv2.fillPoly(glow, [pts], bright, cv2.LINE_AA)
            cv2.line(img, P(a0 - nrm * 16), P(a0 + nrm * 16), (60, 60, 70), 7, cv2.LINE_AA)  # Parierstange
        elif f.ab == "spin":
            base = p + d * (BR - 2)
            for s in range(5):  # Bohrer-Kegel mit wandernden Rillen
                k0 = s / 5
                q = base + d * L * k0
                wdt = 22 * (1 - k0)
                ph = (t * f.omega * 3 + s) % 1
                cv2.line(img, P(q + nrm * wdt), P(q - nrm * wdt), (90, 90, 100) if ph < .5 else (170, 170, 180), 5, cv2.LINE_AA)
            cone = np.array([P(base + nrm * 22), P(base + d * (L + 18)), P(base - nrm * 22)])
            cv2.polylines(img, [cone], True, col, 4, cv2.LINE_AA)
            cv2.fillPoly(glow, [cone], bright, cv2.LINE_AA)
        elif f.ab == "power":
            cv2.line(img, P(a0), P(b0), (70, 90, 120), 9, cv2.LINE_AA)
            hs = 18 + dmg * 1.1
            c0 = b0 + d * hs * 0.5
            box = np.array([P(c0 + nrm * hs + d * hs * 0.55), P(c0 + nrm * hs - d * hs * 0.55),
                            P(c0 - nrm * hs - d * hs * 0.55), P(c0 - nrm * hs + d * hs * 0.55)])
            cv2.fillPoly(img, [box], (150, 150, 160), cv2.LINE_AA)
            cv2.polylines(img, [box], True, col, 4, cv2.LINE_AA)
            cv2.fillPoly(glow, [box], bright, cv2.LINE_AA)


def hp_bar(img, x, y, w, hp, ghost, col, right):
    h = 30
    cv2.rectangle(img, (x, y), (x + w, y + h), (30, 26, 30), -1, cv2.LINE_AA)
    g = int(w * max(0, ghost) / 100)
    v = int(w * max(0, hp) / 100)
    if right:
        cv2.rectangle(img, (x + w - g, y), (x + w, y + h), (70, 70, 235), -1)
        cv2.rectangle(img, (x + w - v, y), (x + w, y + h), col, -1)
    else:
        cv2.rectangle(img, (x, y), (x + g, y + h), (70, 70, 235), -1)
        cv2.rectangle(img, (x, y), (x + v, y + h), col, -1)
    cv2.rectangle(img, (x, y), (x + w, y + h), (255, 255, 255), 2, cv2.LINE_AA)


def _bloom(img, glow):
    small = cv2.resize(glow, (W // 4, H // 4), interpolation=cv2.INTER_AREA).astype(np.float32)
    b = cv2.GaussianBlur(small, (0, 0), 3) * 0.9 + cv2.GaussianBlur(small, (0, 0), 10) * 0.8
    out = img.astype(np.float32) + cv2.resize(b, (W, H))
    return np.clip(out, 0, 255).astype(np.uint8)


# ------------------------------------------------------------------ Ton
def _key_of(notes):
    tonic = notes[-1][0] % 12
    pcs = [m % 12 for m, _ in notes]
    minor = pcs.count((tonic + 3) % 12) > pcs.count((tonic + 4) % 12)
    return tonic, minor


def _clang(seed):
    rng = np.random.default_rng(seed)
    n = int(0.7 * SR)
    t = np.arange(n) / SR
    f0 = rng.uniform(700, 1000)
    x = sum(np.sin(2 * np.pi * f0 * r * t) * np.exp(-t * dcy) * g
            for r, dcy, g in ((1, 7, 1), (2.76, 10, .6), (5.4, 16, .4), (8.9, 24, .25)))
    x += rng.normal(0, 1, n) * np.exp(-t * 60) * 0.4
    return (x / np.abs(x).max()).astype(np.float32)


def _thump(seed):
    n = int(0.25 * SR)
    t = np.arange(n) / SR
    ph = 2 * np.pi * np.cumsum(60 + 140 * np.exp(-t * 40)) / SR
    x = np.sin(ph) * np.exp(-t * 14) + _noise(0.25, 30, 1, seed)[:n] * 0.5
    return x.astype(np.float32)


def build_audio(total, s2v, events, notes, beat, stage_v, slow_v, ko_v, post_v, seed):
    buf = np.zeros(int(total * SR) + SR, np.float32)
    tonic, minor = _key_of(notes)
    root = 45 + (tonic - 45) % 12  # Bass-Lage
    prog = [0, 8, 3, 10] if minor else [0, 7, 9, 5]
    chord = [(0, 3, 7), (0, 4, 7), (0, 4, 7), (0, 4, 7)] if minor else [(0, 4, 7), (0, 4, 7), (0, 3, 7), (0, 4, 7)]
    kick, snare = _kick(), _snare()
    hat = _noise(0.05, 70, 3, seed)
    open_hat = _noise(0.2, 16, 3, seed + 1)
    bar = beat * 4
    t, i = 0.0, 0
    while t < slow_v:  # bis zur Zeitlupe treibt die Musik
        stage = sum(1 for sv in stage_v if t >= sv)
        ci = (i // 4) % 4
        if i % 4 == 0:
            r = root + prog[ci]
            for k in range(8):
                _add(buf, _bass(r if k % 2 == 0 else r + 12 * (stage >= 2), beat * 0.5), t + k * beat / 2, 0.30)
            if stage >= 1:
                _add(buf, _pad([r + 12 + x for x in chord[ci]], bar), t, 0.09)
        _add(buf, kick, t, 0.75)
        _add(buf, hat, t + beat / 2, 0.16)
        if stage >= 1 and i % 2 == 1:
            _add(buf, snare, t, 0.45)
        if stage >= 2:
            _add(buf, hat, t + beat / 4, 0.09)
            _add(buf, hat, t + 3 * beat / 4, 0.09)
        if stage >= 3:
            _add(buf, open_hat, t + beat / 2, 0.10)
            if i % 4 == 3:
                for k in range(4):
                    _add(buf, snare, t + k * beat / 4, 0.18 + 0.06 * k)
        t += beat
        i += 1
    # Ausklang ab dem K.o. ist leise (Zeitlupe), dann Sieger-Groove
    t = post_v
    i = 0
    while t < total - 0.3:
        ci = (i // 4) % 4
        if i % 4 == 0:
            r = root + prog[ci]
            for k in range(8):
                _add(buf, _bass(r + (12 if k % 2 else 0), beat * 0.5), t + k * beat / 2, 0.32)
            _add(buf, _pad([r + 12 + x for x in chord[ci]], bar), t, 0.12)
        _add(buf, kick, t, 0.8)
        _add(buf, open_hat, t + beat / 2, 0.12)
        if i % 2:
            _add(buf, snare, t, 0.5)
        t += beat
        i += 1
    # Treffer = nächster Ton des Lieds, Paraden = Klirren, Wand = leises Ticken
    hits, ni = [], 0
    for ts, kind, data in events:
        v = s2v(ts)
        if v is None:
            continue
        if kind == "hit":
            m = notes[ni % len(notes)][0]
            while m < 60:
                m += 12
            while m > 84:
                m -= 12
            hits.append((v, m))
            ni += 1
            _add(buf, _thump(ni), v, 0.5)
        elif kind == "parry":
            _add(buf, _clang(int(ts * 1000)), v, 0.32)
        elif kind == "wall":
            _add(buf, hat, v, 0.05)
    mel = synth(hits, total + 1, "piano")
    buf[:len(mel)] += mel[:len(buf)] * 1.0
    # Sieger-Melodie: der Anfang des Lieds über dem Groove
    win_hits, t = [], post_v + beat * 4
    for m, b in notes[:16]:
        while m < 64:
            m += 12
        win_hits.append((t, m))
        t += max(0.18, b * beat * 0.5)
        if t > total - 0.5:
            break
    wm = synth(win_hits, total + 1, "bell")
    buf[:len(wm)] += wm[:len(buf)] * 0.8
    # Riser vor dem K.o., Knall beim K.o.
    rs = _noise(2.0, 0.0001, 2, seed + 3) * np.linspace(0, 1, int(2.0 * SR)) ** 2
    _add(buf, rs, max(0, slow_v - 1.0), 0.18)
    hb = _kick()  # Herzschlag in der Zeitlupe
    t = slow_v
    while t < ko_v - 0.1:
        _add(buf, hb, t, 0.6)
        _add(buf, hb, t + 0.22, 0.4)
        t += 0.8
    boom = _kick()
    boom = np.concatenate([boom, np.zeros(int(0.5 * SR), np.float32)])
    _add(buf, boom, ko_v, 1.0)
    _add(buf, glass(seed), ko_v, 0.45)
    _add(buf, _noise(1.5, 3, 0, seed + 4), ko_v, 0.25)
    return np.tanh(buf[:int(total * SR)] * 1.1) * 0.9


# ------------------------------------------------------------------ Video
def render(out: Path, ka, kb, notes, song_title="", beat=0.45, name="Mochi", seed=None, lg=None, log=print):
    lg = lg or {"episode": 1, "table": {k: [0, 0] for k in FIGHTERS}, "streak": 0, "last": []}
    rnd = random.Random(seed)
    res = pick_fight(ka, kb, name, rnd.random(), log)
    fs, S, E = res["fs"], res["samples"], res["events"]
    loser = res["loser"]
    winner = 1 - loser
    t_ko = S[-1][0]
    slow_a, SLOW = max(0.0, t_ko - 0.8), 0.25
    fight_v = slow_a + (t_ko - slow_a) / SLOW
    POST = 6.0
    total = fight_v + POST
    beat = min(0.5, max(0.42, beat))

    def v2s(v):
        if v < slow_a:
            return v
        if v < fight_v:
            return slow_a + (v - slow_a) * SLOW
        return t_ko

    def s2v(s):
        if s > t_ko + 1e-6:
            return None
        return s if s < slow_a else slow_a + (s - slow_a) / SLOW

    st = np.array([s[0] for s in S])
    nxt = next_pair(fs[winner].key, ka, kb, lg)
    table = {k: list(v) for k, v in lg["table"].items()}
    table[fs[winner].key][0] += 1
    table[fs[loser].key][1] += 1
    ep = lg["episode"]
    streak = lg["streak"] + 1 if lg.get("champ") == fs[winner].key else 1
    stage_v = [s2v(e[0]) for e in EVENTS if e[0] < t_ko]
    title = rnd.choice(TITLES).format(a=fs[0].name.title(), b=fs[1].name.title(), n=ep)

    bg = background(rnd.randrange(1 << 30))
    sprites = [body_sprite(f.species, f.col) for f in fs]
    ev_by = sorted(E, key=lambda e: e[0])
    tmp = out.with_suffix(".tmp.mp4")
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                            "-pix_fmt", "yuv420p", str(tmp)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    n_frames = int(total * FPS)
    sparks, nums, trails = [], [], [[], []]
    ghost = [100.0, 100.0]
    shake = 0.0
    last_hit = [-9.0, -9.0]
    ei = 0
    flash = 0.0
    banner = None
    ko_parts = []
    rng = np.random.default_rng(rnd.randrange(1 << 30))
    try:
        for fr in range(n_frames):
            v = fr / FPS
            s = v2s(v)
            k = min(len(S) - 1, int(np.searchsorted(st, s)))
            smp = S[k]
            # Ereignisse bis jetzt
            while ei < len(ev_by) and ev_by[ei][0] <= s and v < fight_v + 0.02:
                ts, kind, data = ev_by[ei]
                if kind == "hit":
                    i, dmg, hx, hy = data
                    last_hit[1 - i] = s
                    shake = max(shake, 10 + dmg * 0.8)
                    flash = max(flash, 0.12)
                    col = fs[i].col
                    for _ in range(16):
                        a = rng.uniform(0, 6.28)
                        sp = rng.uniform(250, 900)
                        sparks.append([hx, hy, math.cos(a) * sp, math.sin(a) * sp, 0.0, rng.uniform(.25, .5), col])
                    nums.append([hx + rng.uniform(-20, 20), hy - 40, f"-{dmg}", 0.0, col])
                elif kind == "parry":
                    hx, hy = data
                    for _ in range(10):
                        a = rng.uniform(0, 6.28)
                        sp = rng.uniform(300, 1000)
                        sparks.append([hx, hy, math.cos(a) * sp, math.sin(a) * sp, 0.0, .3, (120, 230, 255)])
                    nums.append([hx, hy - 30, "PARRY!", 0.0, (120, 230, 255)])
                elif kind == "event":
                    banner = [EVENTS[data][2], v]
                    flash = max(flash, 0.25)
                    shake = max(shake, 14)
                ei += 1
            img = bg.copy()
            glow = np.zeros_like(img)
            R = smp[7]
            ko_phase = v >= fight_v
            wall_col = (90, 70, 255) if s >= EVENTS[2][0] else (230, 200, 255)
            cv2.circle(img, (CX, CY), int(R), (250, 245, 255), 3, cv2.LINE_AA)
            cv2.circle(glow, (CX, CY), int(R), wall_col, 10, cv2.LINE_AA)
            P = [np.array(smp[1]), np.array(smp[2])]
            for i in (0, 1):
                if ko_phase and i == loser:
                    continue
                trails[i].append(P[i].copy())
                trails[i] = trails[i][-10:]
                for j in range(1, len(trails[i])):
                    a = j / len(trails[i])
                    c = tuple(int(x * a * 0.6) for x in fs[i].col)
                    cv2.line(glow, tuple(int(x) for x in trails[i][j - 1]), tuple(int(x) for x in trails[i][j]), c,
                             int(BR * 1.2 * a), cv2.LINE_AA)
            for i in (0, 1):
                if ko_phase and i == loser:
                    continue
                th = smp[3 + i]
                weapon(img, glow, fs[i], P[i], th, smp[10 + i], smp[12 + i], smp[14 + i], s)
            for i in (0, 1):
                if ko_phase and i == loser:
                    continue
                x, y = P[i]
                if ko_phase:  # Sieger hüpft in die Mitte
                    kq = min(1.0, (v - fight_v) / 0.8)
                    x = x + (CX - x) * kq
                    y = (y + (CY - 40 - y) * kq) - abs(math.sin((v - fight_v) * 7)) * 40 * kq
                o = P[1 - i]
                d = np.array(o) - (x, y)
                look = d / max(np.linalg.norm(d), 1)
                since = s - last_hit[i]
                hp = smp[5 + i]
                mood = "win" if ko_phase else ("hurt" if since < 0.25 else ("scared" if hp < 25 else "normal"))
                if not ko_phase and i == loser and v > slow_a and s >= t_ko - 0.02:
                    mood = "ko"
                cv2.circle(glow, (int(x), int(y)), int(BR * 1.1), tuple(int(c * 0.35) for c in fs[i].col), -1, cv2.LINE_AA)
                blit(img, sprites[i], x, y, tint=0.6 if since < 0.08 else 0.0)
                face(img, fs[i], x, y, look, mood)
            # K.o.: Kugel zerspringt
            if ko_phase and not ko_parts:
                x, y = P[loser]
                for _ in range(46):
                    a = rng.uniform(0, 6.28)
                    sp = rng.uniform(200, 1100)
                    ko_parts.append([x, y, math.cos(a) * sp, math.sin(a) * sp, rng.uniform(6, 18), fs[loser].col])
                flash, shake = 0.6, 30
            dtf = 1 / FPS * (SLOW if slow_a <= v < fight_v else 1)
            for pr in ko_parts:
                pr[0] += pr[2] / FPS
                pr[1] += pr[3] / FPS
                pr[3] += 1400 / FPS
                pr[2] *= 0.985
                pr[4] *= 0.985
                cv2.circle(img, (int(pr[0]), int(pr[1])), int(pr[4]), pr[5], -1, cv2.LINE_AA)
                cv2.circle(glow, (int(pr[0]), int(pr[1])), int(pr[4] * 1.5), pr[5], -1, cv2.LINE_AA)
            for sp in sparks:
                sp[4] += dtf
                a = max(0.0, 1 - sp[4] / sp[5])
                x0, y0 = sp[0], sp[1]
                sp[0] += sp[2] * dtf
                sp[1] += sp[3] * dtf
                sp[2] *= 0.94
                sp[3] *= 0.94
                c = tuple(int(min(255, x * 0.4 + 160) * a) for x in sp[6])
                cv2.line(glow, (int(x0), int(y0)), (int(sp[0]), int(sp[1])), c, 4, cv2.LINE_AA)
                cv2.line(img, (int(x0), int(y0)), (int(sp[0]), int(sp[1])), (255, 255, 255), 2, cv2.LINE_AA)
            sparks = [sp for sp in sparks if sp[4] < sp[5]]
            img = _bloom(img, glow)
            for nm in nums:
                nm[3] += dtf
                a = max(0.0, 1 - nm[3] / 0.8)
                put(img, nm[2], nm[0], nm[1] - nm[3] * 90, 54 if nm[2][0] == "-" else 44, nm[4], alpha=a,
                    scale=1.0 + 0.4 * max(0, 0.12 - nm[3]) / 0.12)
            nums = [nm for nm in nums if nm[3] < 0.8]
            # Kamera: Wackeln
            if shake > 0.5:
                dx, dy = rng.uniform(-shake, shake), rng.uniform(-shake, shake)
                M = np.float32([[1, 0, dx], [0, 1, dy]])
                img = cv2.warpAffine(img, M, (W, H), borderMode=cv2.BORDER_REFLECT)
            shake *= 0.86 if not (slow_a <= v < fight_v) else 0.96
            # Oberfläche
            for i in (0, 1):
                hp = smp[5 + i]
                ghost[i] = max(hp, ghost[i] - 40 / FPS) if ghost[i] > hp else hp
                bx = 60 if i == 0 else W - 60 - 440
                hp_bar(img, bx, 395, 440, hp, ghost[i], fs[i].col, i == 1)
                put(img, fs[i].name, bx + (0 if i == 0 else 440), 360, 40, fs[i].col, anchor="l" if i == 0 else "r",
                    maxw=430)
                sub = ABILITY_TEXT[fs[i].ab] if v < 3.5 else smp[8 + i]
                put(img, sub, bx + (0 if i == 0 else 440), 455, 26, (225, 225, 235), anchor="l" if i == 0 else "r",
                    bold=False, maxw=430)
            put(img, "VS", CX, 410, 44, (255, 255, 255))
            if v < fight_v:
                put(img, f"EPISODE {ep}", CX, 205, 32, (190, 190, 210), bold=False)
                put(img, "WHO WINS?" if v < 6 else ("SUDDEN DEATH" if s >= EVENTS[2][0] else "WHO WINS?"), CX, 265,
                    72, (255, 255, 255) if s < EVENTS[2][0] else (90, 90, 255))
            if v < 4.5:
                put(img, "EVERY HIT PLAYS THE NEXT NOTE OF A SONG", CX, 1488, 28, (200, 200, 215),
                    alpha=min(1, (4.5 - v) / 0.5), bold=False)
            if banner and v - banner[1] < 1.4:
                q = v - banner[1]
                sc = 1.3 - 0.3 * min(1, q / 0.15)
                a = min(1, q / 0.1) * min(1, (1.4 - q) / 0.3)
                put(img, banner[0], CX, CY - 30, 84, (90, 210, 255), alpha=a, scale=sc)
            if ko_phase:
                q = v - fight_v
                if q > 0.3:
                    a = min(1, (q - 0.3) / 0.25)
                    put(img, "K.O.!", CX, CY - 260, 120, (80, 80, 255), alpha=a, scale=1 + 0.5 * max(0, 0.55 - q))
                if q > 0.9:
                    a = min(1, (q - 0.9) / 0.25)
                    put(img, f"{fs[winner].name} WINS!", CX, 230, 74, fs[winner].col, alpha=a, maxw=W - 80)
                    if streak >= 2:
                        put(img, f"WIN STREAK: {streak}", CX, 300, 36, (255, 255, 255), alpha=a, bold=False)
                if q > 1.9:  # Tabelle + nächstes Duell
                    a = min(1, (q - 1.9) / 0.3)
                    ov = img.copy()
                    cv2.rectangle(ov, (90, 1130), (W - 90, 1470), (18, 12, 16), -1)
                    img = cv2.addWeighted(ov, 0.78 * a, img, 1 - 0.78 * a, 0)
                    put(img, "LEAGUE TABLE", CX, 1165, 34, (200, 200, 220), alpha=a, bold=False)
                    top = sorted(table.items(), key=lambda kv: (-kv[1][0], kv[1][1]))[:4]
                    for j, (kk, (w_, l_)) in enumerate(top):
                        nm_ = name.upper() if kk == "mochi" else FIGHTERS[kk][0]
                        yy = 1212 + j * 42
                        put(img, f"{j + 1}. {nm_}", 140, yy, 32, FIGHTERS[kk][2], anchor="l", alpha=a, maxw=600)
                        put(img, f"{w_}W  {l_}L", W - 140, yy, 32, (235, 235, 240), anchor="r", alpha=a)
                    n0 = name.upper() if nxt[0] == "mochi" else FIGHTERS[nxt[0]][0]
                    n1 = name.upper() if nxt[1] == "mochi" else FIGHTERS[nxt[1]][0]
                    put(img, f"NEXT: {n0} vs {n1}", CX, 1400, 36, (90, 210, 255), alpha=a, maxw=W - 200)
                    if song_title:
                        put(img, f"Song: {song_title}", CX, 1445, 26, (200, 200, 215), alpha=a, bold=False)
                if q > 3.2:
                    a = min(1, (q - 3.2) / 0.3)
                    put(img, "Who should fight next? Comment!", CX, 1500, 34, (255, 255, 255), alpha=a,
                        bold=False)
            if flash > 0.01:
                img = cv2.addWeighted(img, 1 - flash, np.full_like(img, 255), flash, 0)
                flash *= 0.8
            enc.stdin.write(img.tobytes())
            if fr % (FPS * 10) == 0:
                log(f"    … {v:.0f}/{total:.0f} s")
        enc.stdin.close()
    except BrokenPipeError:
        pass
    if enc.wait() != 0:
        raise RuntimeError("Video fehlgeschlagen: " + enc.stderr.read().decode(errors="ignore")[-300:])
    secs = n_frames / FPS
    audio = build_audio(secs, s2v, E, notes, beat, stage_v, slow_a, fight_v, fight_v + 0.9, rnd.randrange(1 << 30))
    wav = out.with_suffix(".wav")
    _write_wav(wav, audio)
    p = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(tmp), "-i", str(wav), "-c:v", "copy", "-c:a", "aac",
                        "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out)], capture_output=True,
                       text=True)
    tmp.unlink(missing_ok=True)
    wav.unlink(missing_ok=True)
    if p.returncode != 0:
        raise RuntimeError("Ton fehlgeschlagen: " + p.stderr[-300:])
    return {"seconds": secs, "winner": fs[winner].key, "loser": fs[loser].key, "a": ka, "b": kb, "next": nxt,
            "episode": ep, "fight_s": t_ko, "hits": [f.hits for f in fs], "title": title, "hashtags": HASHTAGS,
            "song": song_title}
