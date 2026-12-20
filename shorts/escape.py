"""🔓 Escape the Rings / 🔵🔴 Team-Battle – Ring-Simulation im Takt einer Melodie.

Escape: Eine Kugel springt in 5–10 sich drehenden Ringen um Mochi. Jeder Aufprall ist GENAU ein Ton der Melodie
(im Rhythmus des Lieds, wie bei der Kugel-Musik) – so ist das Lied klar zu erkennen. Zwischen zwei Tönen fliegt die
Kugel ab und zu durch die Lücke des Rings: der Ring zerspringt. Am Ende: „ESCAPED!“ und welches Lied es war.
Battle: Zwei Ringsysteme nebeneinander, Blau und Rot spielen abwechselnd die Töne – wer zuerst draußen ist, gewinnt.

Ablauf: Die Flugbahnen werden vorab so berechnet, dass jeder Aufprall auf einen Ton fällt (Wurfparabeln unter
Schwerkraft). Für jeden Ausbruch wird die Drehung des Rings so gewählt, dass die Lücke genau dann an der richtigen
Stelle ist – und an keinem früheren Aufprallpunkt. Dann wird gerendert (nahtlose Schleife am Ende).
"""
from __future__ import annotations

import math
import random
import subprocess
from pathlib import Path

import cv2
import numpy as np

from . import meow
from .ballmusic import FPS, H, PALETTES, SR, W, _glow, _hsv, _over, _write_wav, note_times, synth, text_layer
from .catface import Cat

TEAMS = [("BLUE", (255, 200, 110)), ("RED", (95, 95, 255))]  # BGR
TITLES = {
    "escape": ["Can it escape all {k} rings?", "Every bounce is a note – can it escape?",
               "{n} bets it can't escape all {k} rings", "Escape all {k} rings – and guess the song!"],
    "battle": ["Blue vs Red – who escapes first?", "Pick a team before it starts!",
               "Blue or Red – which team wins?"],
}
SUBS = {"escape": "Guess the song!", "battle": "Comment your team & the song!"}
HASHTAGS = {"escape": "#shorts #satisfying #simulation #guessthesong #music #cat",
            "battle": "#shorts #satisfying #simulation #bluevsred #guessthesong #music"}
DEBUG = False
TIMBRES = ("piano", "bell", "marimba")


def _wrap(a):
    return (a + np.pi) % (2 * np.pi) - np.pi


class PlanError(Exception):
    pass


# ------------------------------------------------------------------ Flugbahn-Planung
def plan_system(times, c, radii, HR, r, gs, rnd, start, esc_after, final_escape, omegas):
    """Bahn einer Kugel in einem Ringsystem. times: Aufprall-Zeitpunkte (= Töne); esc_after: nach diesen Tönen
    fliegt die Kugel durch die Lücke in den nächsten Ring. final_escape: nach dem letzten Ton raus.
    gs: Schwerkraft je Ring (innen schwächer, damit auch lange Töne als Bogen in den kleinen Ring passen).
    Rückgabe: arcs [(t0, p0, v0, g)], a0 je Ring (Lückenstellung), Ausbrüche [(t, ring)], Aufpralle [(t, pos)]."""
    c = np.asarray(c, float)
    angles = np.radians(np.arange(0, 360, 2))
    dirs = np.stack([np.cos(angles), np.sin(angles)], 1)
    S = 64
    ss = np.linspace(0.015, 0.985, S)[:, None, None]
    halfs = [2.4 * r / R for R in radii]  # halbe Lücke (Winkel) – Lücke ≈ 4,8 Kugelradien breit
    a0 = [None] * len(radii)
    on_ring = [[] for _ in radii]  # Aufpralle je Ring: (t, Winkel)
    arcs, breaks, hits = [], [], []
    p, t0, v_in, k = np.asarray(start, float), 0.0, None, 0

    def arcs_to(Q, T):
        g = gs[k]
        V = (Q - p) / T - 0.5 * g * T
        P = p + V[None] * (ss * T) + 0.5 * g * (ss * T) ** 2
        return V, P, np.linalg.norm(P - c, axis=2)

    def base_cost(V, T):
        sp = np.linalg.norm(V, axis=1)
        cost = np.abs(sp - 1150) / 1150 * 0.5 + np.array([rnd.uniform(0, 0.15) for _ in range(len(V))])
        if v_in is not None:
            pn = (p - c) / max(np.linalg.norm(p - c), 1e-6)
            v_ref = v_in - 2 * (v_in @ pn) * pn  # so würde die Kugel physikalisch abprallen
            cost = cost + np.linalg.norm(V - v_ref, axis=1) / max(np.linalg.norm(v_ref), 300) * 1.4
        return cost

    def escape(Q, T, ring, outer_limit):
        """Kandidaten, die genau einmal (nach außen) durch Ring `ring` fliegen; passende Lückenstellung prüfen."""
        V, P, D = arcs_to(Q, T)
        R = radii[ring]
        inside = D < R
        flips = (inside[1:] != inside[:-1]).sum(0)
        ok = inside[0] & ~inside[-1] & (flips == 1)
        if HR:
            ok &= (D >= HR + r + 2).all(0)
        if outer_limit is not None:
            ok &= (D <= outer_limit + 1).all(0)
        cost = base_cost(V, T)
        best = None
        A = np.arctan2(P[:, :, 1] - c[1], P[:, :, 0] - c[0])
        tt = t0 + ss[:, 0, 0] * T
        for j in np.argsort(cost):
            if not ok[j]:
                continue
            m = int(np.argmax(~inside[:, j]))  # erster Punkt außerhalb
            d0, d1 = D[m - 1, j], D[m, j]
            fr = (R - d0) / max(d1 - d0, 1e-6)
            sc = float(ss[m - 1, 0, 0] + fr * (ss[m, 0, 0] - ss[m - 1, 0, 0]))
            pc = P[m - 1, j] + fr * (P[m, j] - P[m - 1, j])
            tc = t0 + sc * T
            ac = math.atan2(pc[1] - c[1], pc[0] - c[0])
            a = ac - omegas[ring] * tc
            near = np.abs(D[:, j] - R) < r + 2  # solange die Kugel den Ring berührt, muss sie ganz in der Lücke sein
            rel = np.abs(_wrap(A[near, j] - (a + omegas[ring] * tt[near])))
            if len(rel) and rel.max() + 0.9 * r / R > halfs[ring]:
                continue
            clear = all(abs(_wrap(ab - (a + omegas[ring] * tb))) > halfs[ring] + r / R + 0.1
                        for tb, ab in on_ring[ring])
            if clear:
                best = (j, V[j], a, tc)
                break
        return best

    for i, t1 in enumerate(times):
        T = max(1e-3, t1 - t0)
        if i > 0 and (i - 1) in esc_after:  # Ausbruch von Ring k nach Ring k+1, Landung bei Ton i
            Rn = radii[k + 1]
            res = escape(c + dirs * (Rn - r), T, k, Rn - r)
            if res is None:
                raise PlanError(f"kein Ausbruch bei Ton {i}")
            j, v, a, tc = res
            q = c + dirs[j] * (Rn - r)
            a0[k] = a
            breaks.append((tc, k))
            k += 1
        else:
            R = radii[k]
            Q = c + dirs * (R - r)
            V, P, D = arcs_to(Q, T)
            margin = np.minimum(10.0, 80.0 * np.minimum(ss, 1 - ss))[:, :, 0] * min(1.0, T / 0.3)
            bad = np.clip(D - (R - r) + margin, 0, None).sum(0)
            if HR:
                bad += np.clip(HR + r + 2 - D, 0, None).sum(0)
            n = (Q - c) / np.linalg.norm(Q - c, axis=1, keepdims=True)
            bad += np.where(((V + gs[k] * T) * n).sum(1) > 0, 0, 1e4)
            cost = bad * 50 + base_cost(V, T)
            j = int(np.argmin(cost))
            if bad[j] > 2:
                raise PlanError(f"kein Aufprall bei Ton {i}")
            v, q = V[j], Q[j]
        arcs.append((t0, p.copy(), v.copy(), gs[k if not (i > 0 and (i - 1) in esc_after) else k - 1]))
        v_in = v + arcs[-1][3] * T
        p, t0 = q, t1
        on_ring[k].append((t1, math.atan2(q[1] - c[1], q[0] - c[0])))
        hits.append((t1, q.copy()))
    if final_escape:  # nach dem letzten Ton durch die Lücke des äußersten Rings ins Freie
        res = escape(c + dirs * (radii[-1] + 700), 1.1, k, None)
        if res is None:
            raise PlanError("kein letzter Ausbruch")
        j, v, a, tc = res
        a0[k] = a
        breaks.append((tc, k))
        arcs.append((t0, p.copy(), v.copy(), gs[k]))
    else:  # Verlierer: fliegt nach dem letzten Ton normal weiter (wird am Ende ausgeblendet)
        arcs.append((t0, p.copy(), np.zeros(2), 0.0))
    for i in range(len(a0)):
        if a0[i] is None:
            a0[i] = rnd.uniform(0, 2 * math.pi)
    return {"arcs": arcs, "a0": a0, "breaks": breaks, "hits": hits, "halfs": halfs, "c": c, "radii": radii,
            "omegas": omegas, "r": r, "HR": HR}


def pos_at(arcs, t):
    k = 0
    while k + 1 < len(arcs) and arcs[k + 1][0] <= t:
        k += 1
    t0, p0, v0, g = arcs[k]
    dt = t - t0
    return p0 + v0 * dt + 0.5 * g * dt * dt


def _schedule(times, n_esc, rnd):
    """Nach welchen Tönen ausgebrochen wird: gleichmäßig verteilt, bevorzugt vor längeren Pausen."""
    N = len(times)
    out = []
    for m in range(1, n_esc + 1):
        ideal = round(m * N / (n_esc + 1)) - 1
        cands = [j for j in range(max(1, ideal - 2), min(N - 2, ideal + 2) + 1) if j not in out]
        if not cands:
            continue
        j = max(cands, key=lambda j: (times[j + 1] - times[j]) - 0.05 * abs(j - ideal) + rnd.uniform(0, 0.02))
        out.append(j)
    return sorted(out)


def _gravities(times, radii, inner, scale):
    """Schwerkraft je Ring: Der längste Ton soll als Bogen in den Ring passen (Scheitelhöhe ≈ Ringbreite)."""
    gaps = np.diff(times) if len(times) > 1 else np.array([0.5])
    tmax = max(0.25, float(np.max(gaps)))
    return [float(np.clip(8 * 0.9 * (R - inner) / tmax ** 2 * scale, 260, 1400)) for R in radii]


def repeat_melody(melody, beat, min_seconds=18.0):
    """Kurze Lieder wiederholen (max. 3×) – so ist das Video lang genug und das Lied noch besser zu erkennen."""
    one = sum(max(0.15, b * beat) for _, b in melody)
    reps = int(np.clip(math.ceil(min_seconds / max(one, 1e-3)), 1, 3))
    return list(melody) * reps


def plan(rnd, mode, melody, beat, HR):
    times, end_t = note_times(melody, beat, start=0.35)
    cy = H * 0.52
    for attempt in range(48):
        r_ = random.Random(rnd.random())
        scale = 0.85 ** (attempt // 8)
        try:
            if mode == "escape":
                c = (W / 2, cy)
                n = int(np.clip(len(times) // 6, 5, 9))
                radii = list(np.linspace(HR + 90, 500, n))
                om = [r_.uniform(0.45, 0.95) * (1 if i % 2 else -1) * r_.choice([-1, 1]) for i in range(n)]
                start = np.array([c[0] + r_.uniform(-50, 50), c[1] - (HR + radii[0]) / 2 - 10])
                gs = _gravities(times, radii, HR, scale)
                s = plan_system(times, c, radii, HR, 14.0, gs, r_, start, set(_schedule(times, n - 1, r_)), True, om)
                return {"mode": mode, "systems": [s], "times": [times], "notes": melody[:len(times)],
                        "end": s["breaks"][-1][0], "winner": 0, "n": n, "all_times": times}
            # Battle: Töne abwechselnd Blau/Rot, zwei Ringsysteme nebeneinander
            winner = r_.randrange(2)
            n = int(np.clip(len(times) // 10, 3, 5))
            systems, tl = [], []
            for b in range(2):
                tb = times[b::2]
                c = (W / 2 + (-1 if b == 0 else 1) * 265, cy - 40)
                radii = list(np.linspace(130, 250, n))
                om = [r_.uniform(0.45, 0.95) * (1 if i % 2 else -1) * r_.choice([-1, 1]) for i in range(n)]
                start = np.array([c[0] + r_.uniform(-20, 20), c[1] - 50])
                gs = _gravities(tb, radii, radii[0] * 0.25, scale)
                n_esc = n - 1 if b == winner else max(1, n - 1 - r_.choice([1, 1, 2]))
                s = plan_system(tb, c, radii, 0.0, 12.0, gs, r_, start, set(_schedule(tb, n_esc, r_)),
                                b == winner, om)
                systems.append(s)
                tl.append(tb)
            return {"mode": mode, "systems": systems, "times": tl, "notes": melody[:len(times)],
                    "end": systems[winner]["breaks"][-1][0], "winner": winner, "n": n, "all_times": times}
        except PlanError as e:
            if DEBUG:
                print(mode, e)
            continue
    raise RuntimeError("Keine passende Flugbahn gefunden – anderes Lied versuchen.")


# ------------------------------------------------------------------ Ton
def glass(seed):
    """Klirren eines zerspringenden Rings."""
    rng = np.random.default_rng(seed)
    n = int(0.6 * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    for _ in range(14):
        f = rng.uniform(2500, 7500)
        out += np.sin(2 * np.pi * f * t + rng.uniform(0, 6)) * np.exp(-t * rng.uniform(9, 25)) * rng.uniform(.3, 1)
    out = out / 14 + rng.normal(0, 1, n) * np.exp(-t * 35) * 0.2
    return (out / np.abs(out).max()).astype(np.float32)


# ------------------------------------------------------------------ Video
def render(out: Path, mode, melody, song_title="", song_by="", beat=0.42, name="Mochi", character="cat", sound="auto",
           seed=None, log=print):
    rnd = random.Random(seed)
    top, bottom, hue0 = rnd.choice(PALETTES)
    if mode == "battle":  # dunkler Hintergrund, damit Blau und Rot leuchten
        top, bottom = (18, 6, 12), (34, 10, 22)
    HR = 105.0 if mode == "escape" else 0.0
    melody = repeat_melody([m if isinstance(m, tuple) else (m, 1.0) for m in melody], beat)
    P = plan(rnd, mode, melody, beat, HR)
    systems, end_t, winner = P["systems"], P["end"], P["winner"]
    all_times = P["all_times"][:sum(len(x) for x in P["times"])]
    notes = [m for m, _ in P["notes"]]
    durs = [min((all_times[i + 1] - all_times[i]) if i + 1 < len(all_times) else 9, melody[i][1] * beat)
            for i in range(len(all_times))]
    use_meow = sound == "meow"
    timbre = rnd.choice(TIMBRES)
    cat_s = HR if mode == "escape" else 92.0
    cat = Cat(cat_s, seed=7) if character == "cat" else None
    cat_xy = (W / 2, H * 0.52) if mode == "escape" else (W / 2, H * 0.52 + 330)
    tpl = rnd.choice(TITLES[mode] if character == "cat" else [x for x in TITLES[mode] if "{n}" not in x])
    title = tpl.format(n=name, k=P["n"])
    head = text_layer([(title, 190, 58, (255, 255, 255)), (SUBS[mode], 275, 42, (255, 229, 0))])
    if mode == "escape":
        big = [("ESCAPED!", 150, 92, (255, 229, 0))]
    else:
        tn, tc = TEAMS[winner]
        big = [(f"{tn} WINS!", 150, 92, tuple(int(x) for x in tc[::-1]))]
    end_layer = text_layer(big + [(f"Song: {song_title}"[:44], 265, 50, (255, 255, 255))]
                           + ([(song_by[:34], 330, 40, (220, 220, 235))] if song_by else []))
    hold, loop_fade = 2.6, 0.35
    total = int((end_t + hold) * FPS)
    bg = np.zeros((H, W, 3), np.uint8)
    for y in range(H):
        k = y / H
        bg[y] = tuple(int(a + (b - a) * k) for a, b in zip(top, bottom))
    all_breaks = sorted((tb, si, ring) for si, s in enumerate(systems) for tb, ring in s["breaks"])
    shards, trails = [], [[] for _ in systems]
    blinks = [rnd.uniform(1, 4) + 4.3 * i for i in range(16)]
    bi = 0
    flash = [0.0] * len(systems)
    first = None
    tmp = out.with_suffix(".video.mp4")
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                            "-pix_fmt", "yuv420p", str(tmp)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for f in range(total):
            t = f / FPS
            while bi < len(all_breaks) and all_breaks[bi][0] <= t:
                tb, si, ring = all_breaks[bi]
                s = systems[si]
                R, c = s["radii"][ring], s["c"]
                flash[si] = 1.0
                for _ in range(40 if mode == "escape" else 26):  # Splitter
                    a = rnd.uniform(0, 2 * math.pi)
                    shards.append([c + np.array([math.cos(a), math.sin(a)]) * R,
                                   np.array([math.cos(a), math.sin(a)]) * rnd.uniform(120, 420)
                                   + [0, -rnd.uniform(0, 220)], a, rnd.uniform(0.05, 0.14) * R, tb, ring,
                                   rnd.uniform(-6, 6)])
                bi += 1
            hue = (hue0 + t * 0.05) % 1
            img = bg.copy()
            balls = []
            for si, s in enumerate(systems):
                c = s["c"]
                broken = sum(1 for tb, _ in s["breaks"] if tb <= t)
                for ring, R in enumerate(s["radii"]):
                    if ring < broken:
                        continue
                    gc = math.degrees(s["a0"][ring] + s["omegas"][ring] * t)
                    half = math.degrees(s["halfs"][ring])
                    cur = ring == broken
                    if mode == "battle":  # Team-Farben: links Blau-Türkis, rechts Rot-Pink
                        h = (0.55, 0.96)[si] + 0.04 * math.sin(t * 0.8 + ring)
                        col = _hsv(h % 1, 0.75, 1.0 if cur else 0.5)
                    else:
                        col = _hsv(hue + ring * 0.07, 0.8, 1.0 if cur else 0.5)
                    cv2.ellipse(img, (int(c[0]), int(c[1])), (int(R), int(R)), 0, gc + half, gc + 360 - half, col,
                                8 if cur else 5, cv2.LINE_AA)
                p = pos_at(s["arcs"], t)
                rr = s["r"]
                if mode == "battle" and si != winner and t > end_t:  # Verlierer verschwindet
                    rr *= max(0.0, 1 - (t - end_t) / 0.35)
                balls.append((p, rr, si))
            for sh in shards:
                age = t - sh[4]
                if age > 1.1:
                    continue
                p = sh[0] + sh[1] * age + np.array([0, 700]) * age * age / 2
                ang = sh[2] + sh[6] * age
                q = p + np.array([math.cos(ang + 1.57), math.sin(ang + 1.57)]) * sh[3]
                cv2.line(img, (int(p[0]), int(p[1])), (int(q[0]), int(q[1])),
                         _hsv(hue + sh[5] * 0.07, 0.7, max(0.0, 1 - age / 1.1)), 4, cv2.LINE_AA)
            for p, rr, si in balls:
                trails[si].append((p.copy(), rr))
                trails[si] = trails[si][-18:]
                base = TEAMS[si][1] if mode == "battle" else _hsv(hue + 0.5, 0.75, 1.0)
                for j, (tp, tr) in enumerate(trails[si][:-1]):
                    if tr < 1:
                        continue
                    a = (j + 1) / len(trails[si])
                    cv2.circle(img, (int(tp[0]), int(tp[1])), max(2, int(tr * (0.4 + 0.5 * a))),
                               tuple(int(x * (0.3 + 0.5 * a)) for x in base), -1, cv2.LINE_AA)
                if rr >= 1:
                    cv2.circle(img, (int(p[0]), int(p[1])), int(rr), base, -1, cv2.LINE_AA)
                    cv2.circle(img, (int(p[0] - rr * .3), int(p[1] - rr * .3)), max(2, int(rr * .15)),
                               (240, 240, 240), -1, cv2.LINE_AA)
            fl = max(flash)
            if fl > 0.05:
                img = cv2.addWeighted(img, 1.0, np.full_like(img, 255), 0.06 * fl, 0)
            img = _glow(img)
            if cat:
                mouth = 0.0
                for j, ht in enumerate(all_times):  # Mochi singt mit (Maul im Takt der Töne)
                    x = (t - ht) / max(0.16, min(0.6, durs[j] * 0.9))
                    if 0 <= x <= 1:
                        mouth = max(mouth, float(meow.mouth_curve(x)) * (1.0 if use_meow else 0.6))
                if t > end_t and (t - end_t) < 0.9:
                    mouth = max(mouth, float(meow.mouth_curve((t - end_t) / 0.9)))
                bl = 1.0
                for b_ in blinks:
                    if abs(t - b_) < 0.09:
                        bl = 0.1 + abs(t - b_) / 0.09 * 0.9
                lead = max(balls, key=lambda b: np.linalg.norm(b[0] - systems[b[2]]["c"])
                           / systems[b[2]]["radii"][-1])[0]
                cat.draw(img, cat_xy[0], cat_xy[1], lead, mouth, 0.0, bl, rim=_hsv(hue, 0.85, 1.0))
            img = _over(img, end_layer if t >= end_t + 0.1 else head)
            if mode == "escape":
                left = P["n"] - sum(1 for tb, _ in systems[0]["breaks"] if tb <= t)
                cols = [((255, 255, 255), f"Rings left: {left}" if left else "FREE!")]
                ty = int(H * 0.52 + 500 + 130)
            else:
                left = [P["n"] - sum(1 for tb, _ in s["breaks"] if tb <= t) for s in systems]
                cols = [(TEAMS[0][1], f"BLUE {left[0]}"), ((255, 255, 255), "  rings left  "),
                        (TEAMS[1][1], f"{left[1]} RED")]
                ty = int(H * 0.52 + 560)
            full = "".join(s for _, s in cols)
            (tw, _), _ = cv2.getTextSize(full, cv2.FONT_HERSHEY_DUPLEX, 1.6, 4)
            x = (W - tw) // 2
            for col, s in cols:
                for cc, th in (((20, 10, 30), 11), (col, 4)):
                    cv2.putText(img, s, (x, ty), cv2.FONT_HERSHEY_DUPLEX, 1.6, cc, th, cv2.LINE_AA)
                x += cv2.getTextSize(s, cv2.FONT_HERSHEY_DUPLEX, 1.6, 4)[0][0]
            if first is None:
                first = img.copy()
            elif f >= total - int(loop_fade * FPS):
                k = (f - (total - int(loop_fade * FPS))) / (loop_fade * FPS)
                img = cv2.addWeighted(img, 1 - k, first, k, 0)
            enc.stdin.write(img.tobytes())
            flash = [x * 0.85 for x in flash]
        enc.stdin.close()
    except BrokenPipeError:
        pass
    if enc.wait() != 0:
        raise RuntimeError("Video fehlgeschlagen: " + enc.stderr.read().decode(errors="ignore")[-300:])
    secs = total / FPS
    hits = [(all_times[i], notes[i], durs[i]) for i in range(len(all_times))]
    if use_meow:
        audio = meow.sing(hits, secs, seed=rnd.randrange(1 << 30))
    else:
        audio = synth([(h[0], h[1]) for h in hits], secs, timbre)
    n = len(audio)
    for i, (tb, _, _) in enumerate(all_breaks):
        s = glass(i + 11)
        a = int(tb * SR)
        audio[a:a + len(s)] += s[: max(0, n - a)] * 0.16  # leise – die Melodie steht im Vordergrund
    audio = np.tanh(audio * 1.05) * 0.92
    wav = out.with_suffix(".wav")
    _write_wav(wav, audio)
    p = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(tmp), "-i", str(wav), "-c:v", "copy", "-c:a", "aac",
                        "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out)], capture_output=True,
                       text=True)
    tmp.unlink(missing_ok=True)
    wav.unlink(missing_ok=True)
    if p.returncode != 0:
        raise RuntimeError("Ton fehlgeschlagen: " + p.stderr[-300:])
    rings_left = [P["n"] - len(s["breaks"]) for s in systems]
    return {"seconds": secs, "bounces": len(all_times), "rings": P["n"], "score": rings_left, "winner": winner,
            "title": title, "hashtags": HASHTAGS[mode], "timbre": "meow" if use_meow else timbre}
