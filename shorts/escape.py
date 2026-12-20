"""🔓 Escape the Rings / 🔵🔴 Team-Battle – Physik-Simulation als Short.

Eine (oder zwei) Kugeln springen in 8–11 sich drehenden Ringen um Mochi herum. Jeder Ring hat eine Lücke; fliegt
eine Kugel hindurch, zerspringt der Ring. Jeder Aufprall ist ein Miau (nächste Note einer Melodie), jeder
zerspringende Ring klirrt. Battle: Blau gegen Rot – wer mehr Ringe sprengt, gewinnt.

Ablauf: erst komplett simulieren (Dauer prüfen, ggf. mit anderen Lücken neu), dann rendern – so passen Ton,
Maul und Bild exakt zusammen, und das Video endet in einer nahtlosen Schleife.
"""
from __future__ import annotations

import math
import random
import subprocess
from pathlib import Path

import cv2
import numpy as np

from . import meow
from .ballmusic import FPS, H, PALETTES, SR, W, _glow, _hsv, _over, _write_wav, text_layer
from .catface import Cat

TEAMS = [("BLUE", (255, 200, 110)), ("RED", (95, 95, 255))]  # BGR
TITLES = {
    "escape": ["Can the ball escape all {k} rings?", "Will it escape? Guess the bounces!",
               "{n} bets it can't escape all {k} rings", "Only 1% wait until the last ring…"],
    "battle": ["Blue vs Red – who breaks more rings?", "Pick a team before it starts!",
               "Blue or Red? Comment your team!", "Who escapes first: Blue or Red?"],
}
HASHTAGS = {"escape": "#shorts #satisfying #simulation #physics #escape #cat",
            "battle": "#shorts #satisfying #simulation #bluevsred #battle #cat"}
SUB = 10


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


# ------------------------------------------------------------------ Simulation
def simulate(rnd, mode, n_rings, gap0, HR, max_t=60.0):
    cx, cy = W / 2, H * 0.52
    c = np.array([cx, cy])
    r_in, r_out = HR + 92, 500.0
    radii = [r_in + (r_out - r_in) * i / (n_rings - 1) for i in range(n_rings)]
    rings = [{"R": R, "a0": rnd.uniform(0, 2 * math.pi), "w": rnd.choice([-1, 1]) * rnd.uniform(0.7, 1.5)
              * (1 if i % 2 else -1), "alive": True, "t_break": None, "by": None, "since": 0.0,
              "gap": gap0 * (1 + 0.7 * (1 - i / (n_rings - 1)))}  # innen weiter (sonst dauert Ring 1 zu lange)
             for i, R in enumerate(radii)]
    nb = 2 if mode == "battle" else 1
    balls = []
    for k in range(nb):
        ang = rnd.uniform(-2.4, -0.7)
        rr = (HR + radii[0]) / 2
        p = c + np.array([math.cos(ang), math.sin(ang)]) * rr + (np.array([60, 0]) * (1 if k else -1) if nb == 2
                                                                 else 0)
        v = np.array([rnd.uniform(-1, 1), rnd.uniform(-1, -0.3)])
        balls.append({"p": p, "v": v / np.linalg.norm(v) * 950, "r": 15.0 if nb == 2 else 17.0, "team": k,
                      "out": False})
    g = np.array([0, 1050.0])
    dt = 1 / FPS / SUB
    frames, events = [], []
    score = [0, 0]
    cur = 0  # innerster noch stehender Ring
    t, end_t = 0.0, None
    while True:
        for _ in range(SUB):
            t += dt
            ring = rings[cur] if cur < n_rings else None
            if ring:
                ring["since"] += dt
            for b in balls:
                if b["out"]:
                    b["v"] += g * dt
                    b["p"] += b["v"] * dt
                    continue
                b["v"] += g * dt
                b["p"] += b["v"] * dt
                d = b["p"] - c
                dist = float(np.linalg.norm(d))
                n = d / max(dist, 1e-6)
                if dist - b["r"] <= HR:  # Mochis Kopf
                    b["p"] = c + n * (HR + b["r"] + 0.5)
                    vn = b["v"] @ n
                    if vn < 0:
                        b["v"] -= 2 * vn * n
                        events.append((t, "head", b["team"], b["p"].copy()))
                if ring is None:
                    continue
                R = ring["R"]
                if dist + b["r"] >= R - 3.5:
                    ang = math.atan2(d[1], d[0])
                    gap_c = ring["a0"] + ring["w"] * t
                    assist = 1 + 0.22 * max(0.0, ring["since"] - 2.8)  # zu lange im Ring → Lücke wächst langsam
                    half = min(ring["gap"] * assist, 1.5) / 2
                    if abs(_wrap(ang - gap_c)) < half - b["r"] / R:
                        if dist - b["r"] > R + 4:  # ganz durch → Ring zerspringt
                            ring["alive"], ring["t_break"], ring["by"] = False, t, b["team"]
                            score[b["team"]] += 1
                            events.append((t, "break", b["team"], cur))
                            cur += 1
                            ring = rings[cur] if cur < n_rings else None
                            for o in balls:
                                o["r"] = min(o["r"] + 1.2, 30)
                    else:
                        b["p"] = c + n * (R - 3.5 - b["r"] - 0.5)
                        vn = b["v"] @ n
                        if vn > 0:
                            b["v"] -= 2 * vn * n
                            rot = math.radians(rnd.uniform(-5, 5))  # kleine Streuung gegen Endlos-Muster
                            cs, sn = math.cos(rot), math.sin(rot)
                            b["v"] = np.array([cs * b["v"][0] - sn * b["v"][1], sn * b["v"][0] + cs * b["v"][1]])
                            sp = float(np.linalg.norm(b["v"]))
                            target = np.clip(sp, 880, 1500)
                            b["v"] *= target / sp
                            events.append((t, "ring", b["team"], b["p"].copy()))
            if nb == 2 and not balls[0]["out"] and not balls[1]["out"]:  # Kugeln stoßen sich ab
                a, b = balls
                d = b["p"] - a["p"]
                dist = float(np.linalg.norm(d))
                if 0 < dist < a["r"] + b["r"]:
                    n = d / dist
                    rel = (a["v"] - b["v"]) @ n
                    if rel > 0:
                        a["v"] -= rel * n
                        b["v"] += rel * n
                        events.append((t, "clack", -1, (a["p"] + b["p"]) / 2))
                    overlap = a["r"] + b["r"] - dist
                    a["p"] -= n * overlap / 2
                    b["p"] += n * overlap / 2
            if cur >= n_rings and end_t is None:
                end_t = t
                for b in balls:
                    b["out"] = True
        frames.append({"t": t, "balls": [(b["p"].copy(), b["r"]) for b in balls], "cur": cur,
                       "score": tuple(score)})
        if end_t is not None and t > end_t + 0.6:
            break
        if t > max_t:
            return None  # zu lang → mit größerer Lücke neu
    return {"frames": frames, "events": events, "rings": rings, "end_t": end_t, "score": score, "c": c,
            "radii": radii, "gap": gap0}


def plan(rnd, mode, HR):
    """Simulation mit passender Länge (ca. 18–45 s) finden."""
    n_rings = rnd.choice([9, 11] if mode == "battle" else [8, 9, 10, 11])
    gap = rnd.uniform(0.5, 0.62)
    best = None
    for _ in range(14):
        sim = simulate(random.Random(rnd.random()), mode, n_rings, gap, HR)
        if sim is None:
            gap *= 1.25
            continue
        L = sim["end_t"]
        if mode == "battle" and sim["score"][0] == sim["score"][1]:
            continue
        first = next(e[0] for e in sim["events"] if e[1] == "break")
        if 18 <= L <= 45 and 0.8 <= first <= 3.5:  # erster Ring nach 1–3 s: Spannung, aber schneller Einstieg
            return sim, n_rings
        best = best or sim
        gap *= 0.85 if L < 18 else 1.2
    if best is None:
        raise RuntimeError("Simulation fand keine passende Länge")
    return best, n_rings


# ------------------------------------------------------------------ Ton
def glass(seed):
    """Klirren eines zerspringenden Rings."""
    rng = np.random.default_rng(seed)
    n = int(0.7 * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    for _ in range(14):
        f = rng.uniform(2200, 7500)
        out += np.sin(2 * np.pi * f * t + rng.uniform(0, 6)) * np.exp(-t * rng.uniform(7, 22)) * rng.uniform(.3, 1)
    noise = rng.normal(0, 1, n) * np.exp(-t * 30)
    out = out / 14 * 0.9 + noise * 0.25 + np.sin(2 * np.pi * 85 * t) * np.exp(-t * 14) * 0.5
    return (out / np.abs(out).max()).astype(np.float32)


def clack(seed):
    rng = np.random.default_rng(seed)
    n = int(0.08 * SR)
    t = np.arange(n) / SR
    out = np.sin(2 * np.pi * 1700 * t) * np.exp(-t * 70) + rng.normal(0, 1, n) * np.exp(-t * 120) * 0.4
    return (out / np.abs(out).max()).astype(np.float32)


# ------------------------------------------------------------------ Video
def render(out: Path, mode, melody, name="Mochi", character="cat", seed=None, log=print):
    rnd = random.Random(seed)
    top, bottom, hue0 = rnd.choice(PALETTES)
    if mode == "battle":  # dunkler Hintergrund, damit Blau und Rot leuchten
        top, bottom = (18, 6, 12), (34, 10, 22)
    HR = 120.0 if character == "cat" else 70.0
    cat = Cat(HR, seed=7) if character == "cat" else None
    sim, n_rings = plan(rnd, mode, HR)
    frames, events, rings, c = sim["frames"], sim["events"], sim["rings"], sim["c"]
    cx, cy = c
    notes = [m for m, _ in melody] or [60, 64, 67, 72]
    bounces = [e for e in events if e[1] in ("ring", "head")]
    btimes = [e[0] for e in bounces]
    meow_len = [float(np.clip((btimes[i + 1] - btimes[i]) * 0.95 if i + 1 < len(btimes) else 0.4, 0.14, 0.45))
                for i in range(len(btimes))]
    breaks = [e for e in events if e[1] == "break"]
    tpl = rnd.choice(TITLES[mode] if character == "cat" else [x for x in TITLES[mode] if "{n}" not in x])
    title = tpl.format(n=name, k=n_rings)
    head = text_layer([(title, 190, 58, (255, 255, 255))]
                      + ([("Guess how many bounces!", 275, 42, (255, 229, 0))] if mode == "escape" else
                         [("Who breaks more rings?" if "team" in title.lower() else "Comment your team!", 275, 42,
                           (255, 229, 0))]))
    end_t = sim["end_t"]
    if mode == "escape":
        end_txt = [("ESCAPED!", 170, 96, (255, 229, 0)), (f"{len(bounces)} bounces", 290, 52, (255, 255, 255))]
    else:
        w = 0 if sim["score"][0] > sim["score"][1] else 1
        tn, tc = TEAMS[w]
        end_txt = [(f"{tn} WINS!", 170, 96, tuple(int(x) for x in tc[::-1])),
                   (f"{sim['score'][0]} : {sim['score'][1]}", 290, 56, (255, 255, 255))]
    end_layer = text_layer(end_txt)
    hold, loop_fade = 2.4, 0.35
    total = int((end_t + hold) * FPS)
    bg = np.zeros((H, W, 3), np.uint8)
    for y in range(H):
        k = y / H
        bg[y] = tuple(int(a + (b - a) * k) for a, b in zip(top, bottom))
    shards = []
    trails = [[] for _ in frames[0]["balls"]]
    blinks = [rnd.uniform(1, 4) + 4.3 * i for i in range(16)]
    ei = bi = 0
    flash = ouch = 0.0
    last_ouch = -9.0
    first = None
    tmp = out.with_suffix(".video.mp4")
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                            "-pix_fmt", "yuv420p", str(tmp)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for f in range(total):
            t = f / FPS
            st = frames[min(f, len(frames) - 1)]
            while ei < len(events) and events[ei][0] <= t:
                e = events[ei]
                if e[1] == "break":
                    R = rings[e[3]]["R"]
                    flash = 1.0
                    for k in range(46):  # Splitter
                        a = rnd.uniform(0, 2 * math.pi)
                        p = c + np.array([math.cos(a), math.sin(a)]) * R
                        v = np.array([math.cos(a), math.sin(a)]) * rnd.uniform(150, 520) + [0, -rnd.uniform(0, 250)]
                        shards.append([p, v, a, rnd.uniform(0.06, 0.16), t, e[3], rnd.uniform(-6, 6)])
                elif e[1] == "head" and t - last_ouch > 1.5:  # nicht bei jedem Treffer zukneifen
                    ouch, last_ouch = 1.0, t
                ei += 1
            while bi < len(btimes) and btimes[bi] <= t:
                bi += 1
            hue = (hue0 + t * 0.05) % 1
            img = bg.copy()
            alive = [i for i, r in enumerate(rings) if r["t_break"] is None or r["t_break"] > t]
            for i in alive:
                r = rings[i]
                gap_c = math.degrees(r["a0"] + r["w"] * t)
                assist = 1 + 0.22 * max(0.0, (t - (rings[i - 1]["t_break"] if i and rings[i - 1]["t_break"] else 0))
                                        - 2.8) if i == st["cur"] else 1
                half = math.degrees(min(r["gap"] * assist, 1.5) / 2)
                col = _hsv(hue + i * 0.07, 0.8, 1.0 if i == st["cur"] else 0.55)
                cv2.ellipse(img, (int(cx), int(cy)), (int(r["R"]), int(r["R"])), 0, gap_c + half,
                            gap_c + 360 - half, col, 9 if i == st["cur"] else 6, cv2.LINE_AA)
            for s in shards:
                age = t - s[4]
                if age > 1.2:
                    continue
                p = s[0] + s[1] * age + np.array([0, 700]) * age * age / 2
                R = rings[s[5]]["R"]
                ang = s[2] + s[6] * age
                L = s[3] * R
                q = p + np.array([math.cos(ang + 1.57), math.sin(ang + 1.57)]) * L
                col = _hsv(hue + s[5] * 0.07, 0.7, max(0.0, 1 - age / 1.2))
                cv2.line(img, (int(p[0]), int(p[1])), (int(q[0]), int(q[1])), col, 5, cv2.LINE_AA)
            for k, (p, r) in enumerate(st["balls"]):
                trails[k].append((p.copy(), r))
                trails[k] = trails[k][-18:]
                base = TEAMS[k][1] if mode == "battle" else _hsv(hue + 0.5, 0.75, 1.0)
                for j, (tp, tr) in enumerate(trails[k][:-1]):
                    a = (j + 1) / len(trails[k])
                    cv2.circle(img, (int(tp[0]), int(tp[1])), max(2, int(tr * (0.4 + 0.5 * a))),
                               tuple(int(x * (0.3 + 0.5 * a)) for x in base), -1, cv2.LINE_AA)
                cv2.circle(img, (int(p[0]), int(p[1])), int(r), base, -1, cv2.LINE_AA)
                cv2.circle(img, (int(p[0] - r * .3), int(p[1] - r * .3)), max(2, int(r * .15)), (240, 240, 240), -1,
                           cv2.LINE_AA)
            if flash > 0.05:
                img = cv2.addWeighted(img, 1.0, np.full_like(img, 255), 0.07 * flash, 0)
            img = _glow(img)
            if cat:
                mouth = 0.0
                for j in range(max(0, bi - 3), bi):
                    x = (t - btimes[j]) / meow_len[j]
                    if 0 <= x <= 1:
                        mouth = max(mouth, float(meow.mouth_curve(x)))
                if t > end_t:  # Jubel-Miau am Ende
                    x = (t - end_t) / 0.9
                    if x <= 1:
                        mouth = max(mouth, float(meow.mouth_curve(x)))
                bl = 1.0
                for b_ in blinks:
                    if abs(t - b_) < 0.09:
                        bl = 0.1 + abs(t - b_) / 0.09 * 0.9
                target = st["balls"][0][0]
                if len(st["balls"]) > 1:  # schaut auf die Kugel, die gerade näher am Ausgang ist
                    target = max(st["balls"], key=lambda b: np.linalg.norm(b[0] - c))[0]
                cat.draw(img, cx, cy, target, mouth, ouch, bl,
                         rim=_hsv(hue, 0.85, 1.0))
            img = _over(img, end_layer if t >= end_t + 0.15 else head)
            if mode == "escape":
                left = n_rings - st["cur"]
                cnt = f"Rings left: {left}" if left else "FREE!"
                cols = [((255, 255, 255), cnt)]
            else:
                cols = [(TEAMS[0][1], f"BLUE {st['score'][0]}"), ((255, 255, 255), " : "),
                        (TEAMS[1][1], f"{st['score'][1]} RED")]
            full = "".join(s for _, s in cols)
            (tw, _), _ = cv2.getTextSize(full, cv2.FONT_HERSHEY_DUPLEX, 2.0, 5)
            x = (W - tw) // 2
            for col, s in cols:
                for cc, th in (((20, 10, 30), 12), (col, 5)):
                    cv2.putText(img, s, (x, int(cy + 500 + 130)), cv2.FONT_HERSHEY_DUPLEX, 2.0, cc, th, cv2.LINE_AA)
                x += cv2.getTextSize(s, cv2.FONT_HERSHEY_DUPLEX, 2.0, 5)[0][0]
            if first is None:
                first = img.copy()
            elif f >= total - int(loop_fade * FPS):
                k = (f - (total - int(loop_fade * FPS))) / (loop_fade * FPS)
                img = cv2.addWeighted(img, 1 - k, first, k, 0)
            enc.stdin.write(img.tobytes())
            flash *= 0.85
            ouch *= 0.9
        enc.stdin.close()
    except BrokenPipeError:
        pass
    if enc.wait() != 0:
        raise RuntimeError("Video fehlgeschlagen: " + enc.stderr.read().decode(errors="ignore")[-300:])
    secs = total / FPS
    hits = [(bt, notes[i % len(notes)], ml / 0.92) for i, (bt, ml) in enumerate(zip(btimes, meow_len))]
    hits.append((end_t, notes[0] + 12, 0.9 / 0.92))  # Jubel
    audio = meow.sing(hits, secs, seed=rnd.randrange(1 << 30)) if cat else _bell(hits, secs)
    n = len(audio)
    for i, e in enumerate(breaks):
        s = glass(i + 11)
        a = int(e[0] * SR)
        audio[a:a + len(s)] += s[: max(0, n - a)] * 0.35
    for i, e in enumerate([e for e in events if e[1] == "clack"]):
        s = clack(i)
        a = int(e[0] * SR)
        audio[a:a + len(s)] += s[: max(0, n - a)] * 0.25
    audio = np.tanh(audio * 1.1) * 0.92
    wav = out.with_suffix(".wav")
    _write_wav(wav, audio)
    p = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(tmp), "-i", str(wav), "-c:v", "copy", "-c:a", "aac",
                        "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out)], capture_output=True,
                       text=True)
    tmp.unlink(missing_ok=True)
    wav.unlink(missing_ok=True)
    if p.returncode != 0:
        raise RuntimeError("Ton fehlgeschlagen: " + p.stderr[-300:])
    return {"seconds": secs, "bounces": len(bounces), "rings": n_rings, "score": sim["score"], "title": title,
            "hashtags": HASHTAGS[mode]}


def _bell(hits, secs):
    from .ballmusic import synth
    return synth([(h[0], h[1]) for h in hits], secs, "bell")
