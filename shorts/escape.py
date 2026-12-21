"""🔓 Escape the Rings / 🔵🔴 Team-Battle – Ring-Simulation im Takt einer Melodie.

Sucht-Elemente: Liedtitel als Buchstaben-Rätsel (mit jedem Ring ein Buchstabe), Musik baut sich mit jedem Ring auf
(Bassdrum → Bass → Klatschen/Hi-Hats → Akkorde), letzter Ring mit kleiner Lücke und Beinahe-Treffern („SO CLOSE!“),
Zeitlupe + Riser vor dem Ausbruch, dann Drop mit Explosion. Funken, Wellen, Takt-Puls, Wackeln, Farbwechsel.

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
    "escape": ["Name this song. Drums only.", "Only the rhythm. Can you guess?", "{n} cracked it. Can you?",
               "Guess the song before the bass drops", "Free {n}! Name the song on the way"],
    "battle": ["Blue vs Red – who escapes first?", "Pick a team before it starts!",
               "Blue or Red – which team wins?"],
}
HASHTAGS = {"escape": "#shorts #guessthesong #satisfying #music #remix #cat",
            "battle": "#shorts #satisfying #simulation #bluevsred #guessthesong #music"}
DEBUG = False
CY = 990  # Mitte der Ringe – alles Wichtige zwischen y≈200 und y≈1500 (unten verdeckt die Shorts-Oberfläche)
TIMBRES = ("piano", "bell", "marimba")


def _wrap(a):
    return (a + np.pi) % (2 * np.pi) - np.pi


class PlanError(Exception):
    pass


# ------------------------------------------------------------------ Flugbahn-Planung
def plan_system(times, c, radii, HR, r, gs, rnd, start, esc_after, final_escape, omegas, drama=False):
    """Bahn einer Kugel in einem Ringsystem. times: Aufprall-Zeitpunkte (= Töne); esc_after: nach diesen Tönen
    fliegt die Kugel durch die Lücke in den nächsten Ring. final_escape: nach dem letzten Ton raus.
    gs: Schwerkraft je Ring (innen schwächer, damit auch lange Töne als Bogen in den kleinen Ring passen).
    drama: Der letzte Ring hat eine kleinere Lücke, und seine Drehung wird so gewählt, dass die Kugel mehrmals
    knapp neben der Lücke aufprallt („SO CLOSE!“), bevor sie entkommt.
    Rückgabe: arcs [(t0, p0, v0, g)], a0 je Ring (Lückenstellung), Ausbrüche [(t, ring)], Aufpralle [(t, pos)],
    close: Zeiten der Beinahe-Treffer im letzten Ring."""
    c = np.asarray(c, float)
    angles = np.radians(np.arange(0, 360, 2))
    dirs = np.stack([np.cos(angles), np.sin(angles)], 1)
    S = 64
    ss = np.linspace(0.015, 0.985, S)[:, None, None]
    halfs = [2.4 * r / R for R in radii]  # halbe Lücke (Winkel) – Lücke ≈ 4,8 Kugelradien breit
    last = len(radii) - 1
    if drama:
        halfs[last] = 2.05 * r / radii[last]
    close = []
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
        best, best_score, tried = None, -1e9, 0
        A = np.arctan2(P[:, :, 1] - c[1], P[:, :, 0] - c[0])
        tt = t0 + ss[:, 0, 0] * T
        dramatic = drama and ring == last
        sign = 1.0 if omegas[ring] >= 0 else -1.0
        wl = [sign * w for w in np.linspace(0.3, 1.6, 27)] if dramatic else [omegas[ring]]
        edge = halfs[ring] + r / R
        prev = np.array(on_ring[ring]) if on_ring[ring] else np.zeros((0, 2))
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
            near = np.abs(D[:, j] - R) < r + 2  # solange die Kugel den Ring berührt, muss sie ganz in der Lücke sein
            found = False
            for w in wl:
                a = ac - w * tc
                rel = np.abs(_wrap(A[near, j] - (a + w * tt[near])))
                if len(rel) and rel.max() + 0.9 * r / R > halfs[ring]:
                    continue
                rb = np.abs(_wrap(prev[:, 1] - (a + w * prev[:, 0]))) if len(prev) else np.zeros(0)
                if len(rb) and rb.min() <= edge + 0.06:
                    continue
                found = True
                nm = int(((rb > edge + 0.06) & (rb < edge + 0.3)).sum())
                score = (min(nm, 4) * 2.0 - cost[j]) if dramatic else -cost[j]
                if score > best_score:
                    best_score, best = score, (j, V[j], a, tc, w, rb)
            if found:
                tried += 1
                if not dramatic or tried >= 30:
                    break
        if best is None:
            return None
        j, v, a, tc, w, rb = best
        omegas[ring] = w
        if dramatic:
            close.extend(float(prev[i, 0]) for i in range(len(rb)) if rb[i] < edge + 0.3)
        return j, v, a, tc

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
            "omegas": omegas, "r": r, "HR": HR, "close": sorted(close)}


def pos_at(arcs, t):
    k = 0
    while k + 1 < len(arcs) and arcs[k + 1][0] <= t:
        k += 1
    t0, p0, v0, g = arcs[k]
    dt = t - t0
    return p0 + v0 * dt + 0.5 * g * dt * dt


def _schedule(times, n_esc, rnd, last_len=0):
    """Nach welchen Tönen ausgebrochen wird: gleichmäßig verteilt, bevorzugt vor längeren Pausen.
    last_len: so viele Töne bleiben für den letzten Ring (Finale mit Beinahe-Treffern)."""
    N = len(times)
    out = []
    if last_len and n_esc >= 1:
        jl = N - 1 - last_len
        out.append(jl)
        N, n_esc = jl, n_esc - 1
    for m in range(1, n_esc + 1):
        ideal = round(m * N / (n_esc + 1)) - 1
        cands = [j for j in range(max(1, ideal - 1), min(N - 1 if last_len else N - 2, ideal + 1) + 1)
                 if j not in out]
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
    times, end_t = note_times(melody, beat, start=0.3)
    cy = CY
    for attempt in range(48):
        r_ = random.Random(rnd.random())
        scale = 0.85 ** (attempt // 8)
        try:
            if mode == "escape":
                c = (W / 2, cy)
                last_len = int(np.clip(len(times) // 7, 5, 9))
                n = int(np.clip((len(times) - last_len) / 2.4 + 1, 8, 14))
                radii = list(np.linspace(HR + 82, 462, n))
                om = [r_.uniform(0.5, 1.1) * (1 if i % 2 else -1) for i in range(n)]
                start = np.array([c[0] + r_.uniform(-50, 50), c[1] - (HR + radii[0]) / 2 - 10])
                gs = _gravities(times, radii, HR, scale)
                s = plan_system(times, c, radii, HR, 13.0, gs, r_, start,
                                set(_schedule(times, n - 1, r_, last_len)), True, om, drama=True)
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
                ll = 4 if b == winner else 0
                s = plan_system(tb, c, radii, 0.0, 12.0, gs, r_, start, set(_schedule(tb, n_esc, r_, ll)),
                                b == winner, om, drama=b == winner)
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


def _env(n, attack, decay):
    t = np.arange(n) / SR
    return np.minimum(1, t / max(attack, 1e-4)) * np.exp(-t * decay)


def _noise(dur, decay, hp, seed):
    rng = np.random.default_rng(seed)
    x = rng.normal(0, 1, int(dur * SR))
    for _ in range(hp):  # Hochpass durch Ableiten
        x = np.diff(x, prepend=0.0)
    return (x / np.abs(x).max() * _env(len(x), 0.001, decay)).astype(np.float32)


def _kick():
    n = int(0.32 * SR)
    t = np.arange(n) / SR
    ph = 2 * np.pi * np.cumsum(46 + 110 * np.exp(-t * 32)) / SR
    return (np.sin(ph) * np.exp(-t * 8.5)).astype(np.float32)


def _bass(midi, dur):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 440 * 2 ** ((midi - 69) / 12)
    x = sum(np.sin(2 * np.pi * f * h * t) / h * math.exp(-0.35 * h) for h in range(1, 6))
    env = _env(n, 0.006, 2.5) * np.minimum(1, (n - np.arange(n)) / (0.03 * SR))
    return (x * env).astype(np.float32)


def _pad(midis, dur):
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = np.zeros(n)
    for m in midis:
        f = 440 * 2 ** ((m - 69) / 12)
        for d in (-0.003, 0.0, 0.003):  # leicht verstimmt → breit
            x += np.sin(2 * np.pi * f * (1 + d) * t) + 0.3 * np.sin(4 * np.pi * f * (1 + d) * t)
    env = np.minimum(1, t / 0.25) * np.minimum(1, (dur - t) / 0.4)
    return (x / (3 * len(midis)) * env).astype(np.float32)


def _add(buf, sig, t, gain):
    a = int(t * SR)
    if 0 <= a < len(buf):
        e = min(len(buf), a + len(sig))
        buf[a:e] += sig[: e - a] * gain


def _snare(seed=5):
    n = int(0.22 * SR)
    t = np.arange(n) / SR
    nz = np.diff(np.random.default_rng(seed).normal(0, 1, n), prepend=0.0)
    nz /= np.abs(nz).max()
    return (np.sin(2 * np.pi * 190 * t) * np.exp(-t * 30) * 0.6 + nz * np.exp(-t * 18) * 0.8).astype(np.float32)


REMIX_STYLES = ("house", "trap", "chip")
FINALES = ("disco", "clones", "mega", "spin", "fireworks", "rave")
FINALE_POP = {"disco": "PARTY MODE!", "clones": "MOCHI x16!", "mega": "MEGA MOCHI!", "spin": "SPIN MODE!",
              "fireworks": "FIREWORKS!", "rave": "RING RAVE!"}
STAGES = [("SNARE ONLY", 0.0), ("+ HI-HAT", 0.2), ("+ KICK", 0.4), ("+ BASS", 0.6), ("+ CHORDS", 0.8)]


def remix_plan(melody, beat, start):
    """Remix nach dem Ausbruch: Stotter-Intro mit dem ersten Ton („O-O-O-Ode…“), dann das Hauptmotiv im vollen Beat."""
    phrase, acc = [], 0.0
    for m, b in melody:
        if acc >= 12 or len(phrase) >= 14:
            break
        phrase.append((m, b))
        acc += b
    out, t = [], start
    for _ in range(4):
        out.append((t, phrase[0][0], beat * 0.45))
        t += beat / 2
    for m, b in phrase:
        d = max(0.15, b * beat)
        out.append((t, m, d))
        t += d
    return out, t


def layer_stages(M, times):
    """Schicht für Schicht: Snare → + Hi-Hat → + Bassdrum → + Bass → + Akkorde → Melodie ab Ton M."""
    out = [(0.0 if f == 0 else times[int(f * M)], lbl) for lbl, f in STAGES]
    out.append((times[M], "MELODY!"))
    return out


def _sq(midi, dur, duty=0.5):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 440 * 2 ** ((midi - 69) / 12)
    return (np.where((t * f) % 1 < duty, 1.0, -1.0) * _env(n, 0.002, 5)).astype(np.float32)


def _808(midi, dur):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 440 * 2 ** ((midi - 69) / 12)
    ph = 2 * np.pi * np.cumsum(f * (1 + 0.6 * np.exp(-t * 25))) / SR
    return (np.tanh(np.sin(ph) * 1.8) * np.exp(-t * 1.3)).astype(np.float32)


def build_music(notes, times, beat, n_rings, breaks, s0, v_break, total, timbre, use_meow, durs, seed,
                layered_from=None, remix=(), style="house", rbeat=None):
    """Ton zum Video.
    Schicht für Schicht (layered_from=M): Die Aufpralle spielen zuerst nur eine Snare (der Rhythmus des Lieds),
    dann kommen Hi-Hat, Bassdrum, Bass (die Tonhöhen tief) und Akkorde dazu – die Melodie erst ab Ton M.
    Ohne layered_from (Battle): Melodie von Anfang an, Begleitung wächst mit den zerbrochenen Ringen.
    Zeitlupe vor dem letzten Ausbruch: nur ein Riser. Danach Drop und Remix im Stil house / trap / chip."""
    n = int(total * SR)
    N = len(times)
    rb = rbeat or beat
    layered = layered_from is not None
    M = layered_from if layered else 0
    mel_idx = range(M, N)
    if use_meow:
        mel = meow.sing([(times[i], notes[i], durs[i]) for i in mel_idx], total, seed=seed)
    else:
        mel = synth([(times[i], notes[i]) for i in mel_idx], total, timbre)
    mel = np.asarray(mel[:n], np.float32)
    if remix:
        rh = [(t, m) for t, m, _ in remix]
        up = [(t, m + 12) for t, m, _ in remix]
        if use_meow:
            lead = meow.sing(list(remix), total, seed=seed + 1)
        elif style == "chip":
            lead = np.asarray(synth(up, total, "synth"), np.float32)
        elif style == "trap":
            lead = np.asarray(synth(rh, total, "bell"), np.float32) \
                + 0.25 * np.asarray(synth(up, total, "piano"), np.float32)
        else:
            lead = np.asarray(synth(rh, total, timbre), np.float32) \
                + 0.3 * np.asarray(synth(up, total, "synth"), np.float32)
        mel = mel + np.asarray(lead[:n], np.float32) * 0.9
    bus = np.zeros(n, np.float32)
    kick, clap, hat, snare = _kick(), _noise(0.2, 20, 1, 3), _noise(0.06, 70, 2, 4), _snare()
    all_t = np.array(list(times) + [t for t, _, _ in remix])
    all_n = list(notes[:N]) + [m for _, m, _ in remix]

    def low(m):
        m -= 24
        while m > 50:
            m -= 12
        while m < 36:
            m += 12
        return m

    def note_at(t):
        return low(all_n[max(0, np.searchsorted(all_t, t + 1e-6) - 1)])

    if layered:
        st_times = [ts for ts, _ in layer_stages(M, times)]

        def stage(t):
            return sum(1 for ts in st_times if ts <= t + 1e-6) - 1

        for i in range(N):
            si = stage(times[i])
            if i < M:
                _add(bus, snare, times[i], 1.25 if si < 2 else 0.85)
            if si >= 3:
                _add(bus, _bass(low(notes[i]), min(0.5, durs[i] * 0.9)), times[i], 0.42 if i < M else 0.3)
        k, t = 0, times[0]
        while t < s0 - 0.05:
            si = stage(t)
            if si >= 1:
                _add(bus, hat, t, 0.12)
                _add(bus, hat, t + beat / 2, 0.2)
            if si >= 2:
                _add(bus, kick, t, 0.85)
            if si >= 4:
                if k % 2 == 1:
                    _add(bus, clap, t, 0.3)
                if k % 4 == 0:
                    m = note_at(t)
                    _add(bus, _pad([m + 12, m + 19, m + 24], beat * 4), t, 0.16)
            k += 1
            t = times[0] + k * beat
    else:
        def level(t):
            b = sum(1 for tb in breaks if tb <= t)
            return 0 if b == 0 else 1 + min(3, int(4 * b / max(1, n_rings - 1)))

        k, t = 0, times[0]
        while t < s0 - 0.05:
            lv = level(t)
            if lv >= 1:
                _add(bus, kick, t, 0.85)
            if lv >= 2:
                _add(bus, _bass(note_at(t), beat * 0.9), t, 0.38)
            if lv >= 3:
                if k % 2 == 1:
                    _add(bus, clap, t, 0.34)
                _add(bus, hat, t + beat / 2, 0.13)
                _add(bus, hat, t, 0.08)
            if lv >= 4 and k % 4 == 0:
                m = note_at(t)
                _add(bus, _pad([m + 12, m + 19, m + 24], beat * 4), t, 0.16)
            k += 1
            t = times[0] + k * beat
    # Riser in der Zeitlupe
    rl = max(0.3, v_break - s0)
    m = int(rl * SR)
    tt = np.arange(m) / SR
    rng = np.random.default_rng(seed)
    riser = (rng.normal(0, 1, m) * 0.5 + np.sin(2 * np.pi * np.cumsum(220 + 900 * (tt / rl) ** 2) / SR)) \
        * (tt / rl) ** 2
    _add(bus, riser.astype(np.float32), s0, 0.2)
    # Drop: Boom + Becken + Akkord bis zum Remix
    bt = np.arange(int(1.6 * SR)) / SR
    boom = np.sin(2 * np.pi * np.cumsum(38 + 60 * np.exp(-bt * 10)) / SR) * np.exp(-bt * 2.2)
    _add(bus, boom.astype(np.float32), v_break, 1.0)
    _add(bus, _noise(2.5, 1.6, 1, 9), v_break, 0.3)
    last = notes[N - 1]
    r0 = remix[0][0] if remix else total
    _add(bus, _pad([last - 12, last - 5, last, last + 7], max(0.5, r0 - v_break + 0.3)), v_break, 0.28)

    def house(t, k):
        _add(bus, kick, t, 0.85)
        _add(bus, hat, t + rb / 2, 0.16)
        if k % 2:
            _add(bus, clap, t, 0.34)
        _add(bus, _bass(note_at(t), rb * 0.45), t + rb / 2, 0.42)
        if k % 4 == 0:
            m = note_at(t)
            _add(bus, _pad([m + 12, m + 19, m + 24], rb * 4), t, 0.14)

    def trap(t, k):
        b = k % 4
        if b == 0:
            _add(bus, kick, t, 0.9)
            _add(bus, _808(note_at(t), rb * 2.5), t, 0.5)
        if b == 2:
            _add(bus, clap, t, 0.5)
            _add(bus, snare, t, 0.45)
        if b == 3:
            _add(bus, kick, t + rb / 2, 0.7)
        steps = 8 if b == 3 else 4  # Hi-Hat-Wirbel am Taktende
        for j in range(steps):
            _add(bus, hat, t + j * rb / steps, 0.08)

    def chip(t, k):
        _add(bus, kick, t, 0.7)
        if k % 2:
            _add(bus, _noise(0.12, 30, 1, 7), t, 0.35)
        m = note_at(t)
        for j, d in enumerate((0, 7, 12, 7)):
            _add(bus, _sq(m + 24 + d, rb / 4 * 0.9, 0.25), t + j * rb / 4, 0.06)
        _add(bus, _sq(m, rb * 0.8), t, 0.1)

    fn = {"house": house, "trap": trap, "chip": chip}.get(style, house)
    k, t = 0, v_break
    while t < total - 0.2:
        fn(t, k)
        k += 1
        t = v_break + k * rb
    if remix:  # Becken am Remix-Ende
        _add(bus, _noise(1.5, 2.5, 1, 10), remix[-1][0] + remix[-1][2], 0.2)
    duck = np.ones(n, np.float32)  # Melodie während des Booms kurz leiser
    a = int(v_break * SR)
    duck[a:a + int(0.4 * SR)] = np.linspace(0.6, 1, len(duck[a:a + int(0.4 * SR)]))
    return mel * duck * 0.8 + bus


# ------------------------------------------------------------------ Rätsel
def riddle_lines(title, shown, color, y=250):
    """Liedtitel als Lücken-Rätsel: _ _ E   T O   J _ _ (bei langen Titeln zweizeilig)."""
    T = title.upper()
    chars = [ch if (not ch.isalnum() or i in shown) else "_" for i, ch in enumerate(T)]
    words, cur = [], []
    for ch in chars:
        if ch == " ":
            words.append(" ".join(cur))
            cur = []
        else:
            cur.append(ch)
    words.append(" ".join(cur))
    lines = ["    ".join(words)]
    if len(T) > 15 and len(words) > 1:
        best = min(range(1, len(words)), key=lambda i: abs(len("".join(words[:i])) - len("".join(words[i:]))))
        lines = ["    ".join(words[:best]), "    ".join(words[best:])]
    size = 62 if len(lines) == 1 else 52
    return [(ln, y + i * (size + 14), size, color) for i, ln in enumerate(lines)]


# ------------------------------------------------------------------ Party-Finale
def sunglasses(img, x, y, s):
    """Sonnenbrille über Mochis Augen (Augen bei ±0.37·s, −0.06·s)."""
    for side in (-1, 1):
        cx, cy_ = int(x + side * 0.37 * s), int(y - 0.07 * s)
        ax = (int(0.27 * s), int(0.2 * s))
        cv2.ellipse(img, (cx, cy_), ax, 0, 0, 360, (18, 16, 22), -1, cv2.LINE_AA)
        cv2.ellipse(img, (cx, cy_), ax, 0, 0, 360, (70, 70, 80), max(2, int(s * 0.03)), cv2.LINE_AA)
        cv2.line(img, (cx - int(0.12 * s), cy_ - int(0.06 * s)), (cx - int(0.02 * s), cy_ - int(0.13 * s)),
                 (235, 235, 235), max(2, int(s * 0.035)), cv2.LINE_AA)
    cv2.line(img, (int(x - 0.1 * s), int(y - 0.12 * s)), (int(x + 0.1 * s), int(y - 0.12 * s)), (30, 30, 36),
             max(2, int(s * 0.05)), cv2.LINE_AA)


def disco_ball(img, x, y, r, v):
    cv2.line(img, (x, y - r - 60), (x, y - r), (150, 150, 160), 3, cv2.LINE_AA)
    cv2.circle(img, (x, y), r, (150, 150, 160), -1, cv2.LINE_AA)
    st = max(6, r // 5)
    for gy in range(-r, r, st):
        for gx in range(-r, r, st):
            if gx * gx + gy * gy < (r - 3) ** 2:
                b = int(110 + 145 * abs(math.sin(gx * 0.31 + gy * 0.17 + v * 7)))
                cv2.rectangle(img, (x + gx + 1, y + gy + 1), (x + gx + st - 2, y + gy + st - 2), (b, b, b), -1)
    for i in range(3):
        a = v * 2 + i * 2.1
        px, py = int(x + math.cos(a) * r * 0.6), int(y + math.sin(a) * r * 0.6)
        cv2.line(img, (px - 14, py), (px + 14, py), (255, 255, 255), 2, cv2.LINE_AA)
        cv2.line(img, (px, py - 14), (px, py + 14), (255, 255, 255), 2, cv2.LINE_AA)


# ------------------------------------------------------------------ Video
def render(out: Path, mode, melody, song_title="", song_by="", beat=0.42, name="Mochi", character="cat", sound="auto",
           seed=None, log=print, finale=None, style=None):
    """mode: "escape" (Schicht für Schicht + Remix + Party) oder "battle". Altes "layers" = "escape"."""
    rnd = random.Random(seed)
    mode = "escape" if mode == "layers" else mode
    layered = mode == "escape"
    finale = finale if finale in FINALES else rnd.choice(FINALES)
    style = style if style in REMIX_STYLES else rnd.choice(REMIX_STYLES)
    rbeat = beat * (0.8 if style == "chip" else 1.0)
    top, bottom, hue0 = rnd.choice(PALETTES)
    if mode == "battle":  # dunkler Hintergrund, damit Blau und Rot leuchten
        top, bottom = (18, 6, 12), (34, 10, 22)
    HR = 90.0 if mode == "escape" else 0.0
    orig = [m if isinstance(m, tuple) else (m, 1.0) for m in melody]
    melody = repeat_melody(orig, beat)
    P = None
    for tries in range(4):
        try:
            P = plan(random.Random(rnd.random()), mode, melody, beat, HR)
            break
        except RuntimeError:
            if tries == 3:
                raise
    systems, end_sim, winner = P["systems"], P["end"], P["winner"]
    W_ = systems[winner]
    all_times = P["all_times"][:sum(len(x) for x in P["times"])]
    notes = [m for m, _ in P["notes"]]
    durs = [min((all_times[i + 1] - all_times[i]) if i + 1 < len(all_times) else 9, melody[i][1] * beat)
            for i in range(len(all_times))]
    use_meow = sound == "meow"
    timbre = rnd.choice(TIMBRES)
    n = P["n"]
    N = len(all_times)

    # Zeitlupe: vom letzten Ton bis kurz nach dem letzten Ausbruch läuft die Simulation mit 30 % Tempo
    SLOW = 0.3
    s0 = all_times[-1] + 0.04
    s1 = end_sim + 0.25
    v1 = s0 + (s1 - s0) / SLOW
    v_break = s0 + (end_sim - s0) / SLOW
    loop_fade, card = 0.35, 2.4
    remix, r_end = remix_plan(orig, rbeat, v_break + rbeat * 1.5)
    r0 = remix[0][0]
    v_card = max(v1 + 1.5, r_end + 0.4)
    total_v = v_card + card

    M_mel = None
    stages = []
    if layered:  # Melodie setzt bei ca. 30–50 % ein (bevorzugt am Anfang einer Wiederholung)
        reps = max(1, len(melody) // max(1, len(orig)))
        good = [len(orig) * r for r in range(1, reps) if 0.3 * N <= len(orig) * r <= 0.5 * N]
        M_mel = good[0] if good else int(round(0.4 * N))
        t_last_ring = W_["breaks"][-2][0] if len(W_["breaks"]) > 1 else 0.0
        M_mel = int(max(6, min(M_mel, np.searchsorted(all_times, t_last_ring) - 3)))
        stages = layer_stages(M_mel, all_times)

    def sim_t(v):
        if v < s0:
            return v
        if v < v1:
            return s0 + (v - s0) * SLOW
        return s1 + (v - v1)

    total = int(total_v * FPS)
    cy = CY
    cat_s = HR if mode == "escape" else 92.0
    cat = Cat(cat_s, seed=7) if character == "cat" else None
    cat_xy = (W / 2, cy) if mode == "escape" else (W / 2, cy + 330)
    clone_cat = Cat(52, seed=7) if (cat and finale == "clones") else None
    mega_cat = Cat(200, seed=7) if (cat and finale == "mega") else None
    clone_pos = []
    if clone_cat:
        for i in range(16):
            a = i * 2.399 + 0.3
            rr = 210 + 190 * ((i * 0.618) % 1)
            clone_pos.append((W / 2 + math.cos(a) * min(rr, 440), cat_xy[1] + math.sin(a) * rr * 0.95))
    titles = TITLES[mode] if character == "cat" else [x for x in TITLES[mode] if "{n}" not in x]
    title = rnd.choice(titles).format(n=name, k=n)
    head = text_layer([(title, 195, 60, (255, 255, 255))])
    # Rätsel: mit jedem Ring erscheint ein Buchstabe – der Rest erst beim Ausbruch
    letters = [i for i, ch in enumerate(song_title.upper()) if ch.isalnum()]
    order = letters[:]
    rnd.shuffle(order)
    n_br = n - 1
    riddle_cache = {}

    def riddle(b, final=False):
        k = round(len(letters) * 0.65 * min(b, n_br) / max(1, n_br))
        key = "final" if final else k  # nur so viele Ebenen wie verschiedene Buchstaben-Stände (spart Speicher)
        if key not in riddle_cache:
            shown, col = (set(letters), (90, 255, 140)) if final else (set(order[:k]), (255, 229, 0))
            riddle_cache[key] = text_layer(riddle_lines(song_title, shown, col, 285))
        return riddle_cache[key]

    if mode == "escape":
        big = [("ESCAPED!", 170, 96, (255, 229, 0))]
    else:
        tn, tc = TEAMS[winner]
        big = [(f"{tn} WINS!", 170, 96, tuple(int(x) for x in tc[::-1]))]
    end_layer = text_layer(big + ([(song_by[:34], 420, 38, (220, 220, 235))] if song_by else []))
    # Endkarte: „Ab welcher Sekunde hattest du es?“ → Kommentare
    if layered:
        c1, c2 = stages[3][0], stages[5][0]
    else:
        c1, c2 = v_break / 3, v_break * 2 / 3
    c1, c2 = int(round(c1)), int(round(c2))
    card_layer = text_layer([("What second did you get it?", 1200, 56, (255, 255, 255)),
                             (f"0-{c1}s LEGEND  |  {c1}-{c2}s PRO  |  {c2}s+ FAN", 1278, 40, (120, 230, 255)),
                             ("Comment below!", 1335, 54, (255, 229, 0))])
    pop_y = int(cy + 215) if mode == "escape" else 560
    pops = {"last": text_layer([("LAST RING!", pop_y, 74, (255, 90, 60))]),
            "close": text_layer([("SO CLOSE!", pop_y, 74, (255, 200, 40))]),
            "tease": text_layer([("WAIT FOR THE DROP...", pop_y, 66, (255, 120, 230))]),
            "party": text_layer([(FINALE_POP[finale], pop_y + (60 if finale == "mega" else 0), 84,
                                  (255, 229, 0))])}
    for _, lbl in stages:
        pops[lbl] = text_layer([(lbl, pop_y, 74, (120, 230, 255) if lbl != "MELODY!" else (90, 255, 140))])
    last_entry = [next((tb for tb, ring in s["breaks"] if ring == len(s["radii"]) - 2), None) for s in systems]
    close_t = W_["close"]
    # Zeitplan der Einblendungen vor dem Drop (eine zur Zeit): Stufen, Teaser, letzter Ring, knapp daneben
    pop_plan = [(ts, lbl, 1.3) for ts, lbl in stages]
    le = last_entry[winner]
    if le is not None:
        pop_plan.append((le, "last", 1.3))
    pop_plan += [(ct, "close", 0.7) for ct in close_t]
    busy = sorted(pop_plan)
    for cand in np.arange(0.5 * s0, 0.8 * s0, 0.1):  # Teaser in eine freie Lücke legen
        if all(not (ts - 1.5 <= cand <= ts + d) for ts, _, d in busy):
            pop_plan.append((float(cand), "tease", 1.4))
            break
    pop_plan.sort()
    # Hintergrund: Farbton wechselt mit jedem zerbrochenen Ring
    grad = np.linspace(0, 1, H)[:, None]

    def bg_for(b):
        if mode == "battle":
            tt_, bb_ = np.array(top, float), np.array(bottom, float)
        else:
            hsv = cv2.cvtColor(np.uint8([[top, bottom]]), cv2.COLOR_BGR2HSV).astype(int)
            hsv[..., 0] = (hsv[..., 0] + b * 11) % 180
            hsv[..., 1] = np.minimum(255, hsv[..., 1] + 30)
            tt_, bb_ = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)[0].astype(float)
        col = (tt_[None] * (1 - grad) + bb_[None] * grad).astype(np.uint8)
        return np.ascontiguousarray(np.broadcast_to(col[:, None, :], (H, W, 3)))

    bgs = {}
    all_breaks = sorted((tb, si, ring) for si, s in enumerate(systems) for tb, ring in s["breaks"])
    hit_ev = sorted((ht, si, hp) for si, s in enumerate(systems) for ht, hp in s["hits"])
    beat_t0 = all_times[0]
    shards, sparks, ripples, bursts, trails = [], [], [], [], [[] for _ in systems]
    blinks = [rnd.uniform(1, 4) + 4.3 * i for i in range(16)]
    bi = hi = 0
    flash = shake = 0.0
    last_hit = [-9.0] * len(systems)
    last_note = -9.0
    next_conf = r0
    next_burst = r0
    st_i = 0
    first = None
    tmp = out.with_suffix(".video.mp4")
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                            "-pix_fmt", "yuv420p", str(tmp)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for f in range(total):
            v = f / FPS
            t = sim_t(v)
            party = v >= v_break + 0.2
            pv = v - v_break
            kb = int((v - r0) // rbeat) if v >= r0 else -1
            pb = ((v - r0) % rbeat) / rbeat if v >= r0 else 1.0
            benv = math.exp(-pb * 5) if v >= r0 else 0.0
            # ---- Ereignisse
            while bi < len(all_breaks) and all_breaks[bi][0] <= t:
                tb, si, ring = all_breaks[bi]
                s = systems[si]
                R, c = s["radii"][ring], s["c"]
                final = si == winner and ring == len(s["radii"]) - 1
                flash = max(flash, 1.0 if final else 0.35)
                shake = max(shake, 22.0 if final else 7.0)
                for _ in range(160 if final else (36 if mode == "escape" else 26)):  # Splitter
                    a = rnd.uniform(0, 2 * math.pi)
                    sp = rnd.uniform(150, 650 if final else 420)
                    shards.append([c + np.array([math.cos(a), math.sin(a)]) * R,
                                   np.array([math.cos(a), math.sin(a)]) * sp + [0, -rnd.uniform(0, 220)], a,
                                   rnd.uniform(0.04, 0.1) * R if not final else rnd.uniform(10, 30), tb,
                                   rnd.random() if final else ring * 0.07, rnd.uniform(-6, 6), 1.6 if final else 1.0])
                if final:
                    ripples.append([c.copy(), tb, (255, 255, 255), 1400.0, 0.9])
                bi += 1
            while hi < len(hit_ev) and hit_ev[hi][0] <= t:
                ht, si, hp = hit_ev[hi]
                s = systems[si]
                c = s["c"]
                last_hit[si] = last_note = ht
                nrm = (hp - c) / max(np.linalg.norm(hp - c), 1e-6)
                col = TEAMS[si][1] if mode == "battle" else _hsv((hue0 + ht * 0.05 + 0.5) % 1, 0.6, 1.0)
                for _ in range(10):
                    a = math.atan2(-nrm[1], -nrm[0]) + rnd.uniform(-1.1, 1.1)
                    sparks.append([hp + nrm * s["r"], np.array([math.cos(a), math.sin(a)]) * rnd.uniform(200, 520),
                                   ht, col])
                ripples.append([hp + nrm * s["r"], ht, col, 60.0, 0.35])
                hi += 1
            while st_i < len(stages) and stages[st_i][0] <= t:  # neue Instrumenten-Stufe: Blitz
                if st_i > 0:
                    flash = max(flash, 0.3)
                st_i += 1
            if v >= next_conf and next_conf < v_card + card:  # Party: Konfetti im Takt
                for _ in range(26):
                    shards.append([np.array([rnd.uniform(0, W), rnd.uniform(-60, 80)]),
                                   np.array([rnd.uniform(-120, 120), rnd.uniform(-60, 180)]), rnd.uniform(0, 6),
                                   rnd.uniform(10, 24), t, rnd.random(), rnd.uniform(-8, 8), 2.0])
                next_conf += rbeat * 2
            if finale == "fireworks" and v >= next_burst and next_burst < total_v - 0.5:
                for _ in range(2):
                    bursts.append([np.array([rnd.uniform(150, W - 150), rnd.uniform(560, 1000)]), v,
                                   rnd.random(), [(rnd.uniform(0, 6.283), rnd.uniform(260, 640)) for _ in range(64)]])
                next_burst += rbeat
            hue = (hue0 + t * 0.05) % 1
            broken_w = sum(1 for tb, _ in W_["breaks"] if tb <= t)
            bkey = broken_w if mode == "escape" else 0
            if bkey not in bgs:
                bgs[bkey] = bg_for(bkey)
            img = bgs[bkey].copy()
            if party:  # Hintergrund pulsiert im Takt
                pc = _hsv((v * 0.4 + kb * 0.17) % 1, 0.9, 1.0)
                k = (0.28 if finale in ("disco", "mega", "rave") else 0.14) * benv
                if k > 0.01:
                    img = cv2.addWeighted(img, 1.0, np.full_like(img, pc), k, 0)
            balls = []
            for si, s in enumerate(systems):
                c = s["c"]
                broken = sum(1 for tb, _ in s["breaks"] if tb <= t)
                hit_glow = math.exp(-(t - last_hit[si]) / 0.09)
                for ring in range(len(s["radii"]) - 1, -1, -1):
                    R = s["radii"][ring]
                    if ring < broken:
                        continue
                    gc = math.degrees(s["a0"][ring] + s["omegas"][ring] * t)
                    half = math.degrees(s["halfs"][ring])
                    cur = ring == broken
                    if mode == "battle":  # Team-Farben: links Blau-Türkis, rechts Rot-Pink
                        h = (0.55, 0.96)[si] + 0.04 * math.sin(t * 0.8 + ring)
                        col = _hsv(h % 1, 0.75, 1.0 if cur else 0.5)
                    else:
                        col = _hsv(hue + ring * 0.055, 0.85, 1.0 if cur else 0.62)
                    th = 4
                    if cur:
                        th = 9
                        col = tuple(int(x + (255 - x) * hit_glow * 0.8) for x in col)
                        if si == winner and ring == len(s["radii"]) - 1:  # letzter Ring pulsiert rot
                            pulse = 0.5 + 0.5 * math.sin(v * 9)
                            col = tuple(int(a * (1 - pulse * 0.5) + b * pulse * 0.5)
                                        for a, b in zip(col, (60, 60, 255)))
                            th = 11
                    cv2.ellipse(img, (int(c[0]), int(c[1])), (int(R), int(R)), 0, gc + half, gc + 360 - half, col,
                                th, cv2.LINE_AA)
                p = pos_at(s["arcs"], t)
                rr = s["r"] * (1 + 0.45 * math.exp(-(t - last_hit[si]) / 0.07))
                if mode == "battle" and si != winner and t > end_sim:  # Verlierer verschwindet
                    rr *= max(0.0, 1 - (t - end_sim) / 0.35)
                balls.append((p, rr, si))
            # ---- Party-Hintergrund (vor dem Leuchten)
            if party:
                if finale == "disco":
                    for i, (ox_, oy_, base_a) in enumerate(((0, 520, 0.4), (W, 520, 2.7), (140, 0, 1.2),
                                                            (W - 140, 0, 1.9))):
                        a = base_a + 0.55 * math.sin(v * 1.8 + i * 1.3)
                        cv2.line(img, (ox_, oy_), (int(ox_ + math.cos(a) * 2600), int(oy_ + math.sin(a) * 2600)),
                                 _hsv((v * 0.3 + i * 0.25) % 1, 0.9, 1.0), 6, cv2.LINE_AA)
                    disco_ball(img, W // 2, 560, 50, v)
                elif finale == "rave":
                    a_ = min(1.0, max(0.0, (pv - 0.3) / 0.6))
                    for s in systems:
                        for i, R in enumerate(s["radii"]):
                            Rr = R * (0.35 + 0.65 * a_) * (1 + 0.06 * benv * ((i % 3) + 1) / 3)
                            cv2.circle(img, (int(s["c"][0]), int(s["c"][1])), int(Rr),
                                       _hsv((v * 0.6 + i * 0.06) % 1, 0.9, 1.0), 5, cv2.LINE_AA)
                elif finale == "spin":
                    for i in range(7):
                        R = 125 + i * 14
                        st_ = math.degrees(v * (3 + i) * (1 if i % 2 else -1))
                        cv2.ellipse(img, (int(cat_xy[0]), int(cat_xy[1])), (R, R), 0, st_, st_ + 250,
                                    _hsv(i / 7, 0.9, 1.0), 7, cv2.LINE_AA)
                for bx in bursts:
                    age = v - bx[1]
                    if 0 <= age < 1.05:
                        if age < 0.12:  # heller Kern beim Zünden
                            cv2.circle(img, (int(bx[0][0]), int(bx[0][1])), int(30 + age * 400), (255, 255, 255), -1,
                                       cv2.LINE_AA)
                        for ang, sp in bx[3]:
                            d = np.array([math.cos(ang), math.sin(ang)])
                            p = bx[0] + d * sp * age * (1 - age * 0.35) + np.array([0, 260]) * age * age
                            q = bx[0] + d * sp * max(0.0, age - 0.08) * (1 - max(0.0, age - 0.08) * 0.35) \
                                + np.array([0, 260]) * max(0.0, age - 0.08) ** 2
                            col = _hsv((bx[2] + ang * 0.03) % 1, 0.75, 1 - 0.45 * age / 1.3)
                            cv2.line(img, (int(q[0]), int(q[1])), (int(p[0]), int(p[1])), col, 4, cv2.LINE_AA)
                            cv2.circle(img, (int(p[0]), int(p[1])), 6, col, -1, cv2.LINE_AA)
                bursts = [bx for bx in bursts if v - bx[1] < 1.3]
            # ---- Partikel
            for rp in ripples:
                age = t - rp[1]
                if 0 <= age < rp[4]:
                    k = age / rp[4]
                    cv2.circle(img, (int(rp[0][0]), int(rp[0][1])), int(8 + rp[3] * (1 - (1 - k) ** 2)),
                               tuple(int(x * (1 - k)) for x in rp[2]), max(1, int(6 * (1 - k))), cv2.LINE_AA)
            ripples = [rp for rp in ripples if t - rp[1] < rp[4]]
            for sp in sparks:
                age = t - sp[2]
                if 0 <= age < 0.45:
                    p = sp[0] + sp[1] * age + np.array([0, 900]) * age * age / 2
                    q = p - sp[1] * 0.025
                    k = 1 - age / 0.45
                    cv2.line(img, (int(p[0]), int(p[1])), (int(q[0]), int(q[1])), tuple(int(x * k) for x in sp[3]),
                             3, cv2.LINE_AA)
            sparks = [sp for sp in sparks if t - sp[2] < 0.45]
            for sh in shards:
                age = t - sh[4]
                life = 1.1 * sh[7]
                if age > life:
                    continue
                p = sh[0] + sh[1] * age + np.array([0, 700]) * age * age / 2
                ang = sh[2] + sh[6] * age
                q = p + np.array([math.cos(ang + 1.57), math.sin(ang + 1.57)]) * sh[3]
                cv2.line(img, (int(p[0]), int(p[1])), (int(q[0]), int(q[1])),
                         _hsv(hue + sh[5], 0.75, 1 - 0.5 * age / life), 5, cv2.LINE_AA)
            shards = [sh for sh in shards if t - sh[4] <= 1.1 * sh[7]]
            for p, rr, si in balls:
                trails[si].append((p.copy(), rr))
                trails[si] = trails[si][-22:]
                base = TEAMS[si][1] if mode == "battle" else _hsv(hue + 0.5, 0.65, 1.0)
                for j, (tp, tr) in enumerate(trails[si][:-1]):
                    if tr < 1:
                        continue
                    a = (j + 1) / len(trails[si])
                    cv2.circle(img, (int(tp[0]), int(tp[1])), max(2, int(tr * (0.35 + 0.55 * a))),
                               tuple(int(x * (0.25 + 0.6 * a)) for x in base), -1, cv2.LINE_AA)
                if rr >= 1:
                    cv2.circle(img, (int(p[0]), int(p[1])), int(rr), base, -1, cv2.LINE_AA)
                    cv2.circle(img, (int(p[0] - rr * .3), int(p[1] - rr * .3)), max(2, int(rr * .18)),
                               (245, 245, 245), -1, cv2.LINE_AA)
            img = _glow(img)
            # ---- Mochi
            if cat:
                mouth = 0.0
                if t < s0:
                    for j, ht in enumerate(all_times):  # Mochi singt mit, sobald die Melodie läuft
                        if M_mel is not None and j < M_mel:
                            continue
                        x = (t - ht) / max(0.16, min(0.6, durs[j] * 0.9))
                        if 0 <= x <= 1:
                            mouth = max(mouth, float(meow.mouth_curve(x)) * (1.0 if use_meow else 0.55))
                if v >= v_break:
                    x = pv / 1.2
                    mouth = 1.0 if x < 0.7 else (max(0.25, 1 - (x - 0.7) * 2) if x < 1 else 0.0)
                    for rt, _, rd in remix:  # singt den Remix mit
                        x = (v - rt) / max(0.16, min(0.6, rd * 0.9))
                        if 0 <= x <= 1:
                            mouth = max(mouth, float(meow.mouth_curve(x)) * 0.85)
                bl = 1.0
                if s0 > t or v > v_break + 1:
                    for b_ in blinks:
                        if abs(t - b_) < 0.09:
                            bl = 0.1 + abs(t - b_) / 0.09 * 0.9
                lead = balls[winner][0] if t >= s0 else max(
                    balls, key=lambda b: np.linalg.norm(b[0] - systems[b[2]]["c"]) / systems[b[2]]["radii"][-1])[0]
                cx_, cy_ = cat_xy[0], cat_xy[1] - 9 * math.exp(-(t - last_note) / 0.08)  # nickt bei jedem Ton
                rim = _hsv(hue, 0.85, 1.0)
                hop = abs(math.sin(math.pi * pb)) if v >= r0 else 0.0
                if party and finale == "mega":
                    j_ = 10 * benv + 3
                    mega_cat.draw(img, W / 2 + rnd.uniform(-j_, j_), cy + rnd.uniform(-j_, j_), (W / 2, cy + 600),
                                  max(mouth, 0.85 + 0.15 * math.sin(v * 31)), 1.0, 1.0, rim=rim)
                elif party and finale == "spin":
                    ang = 360 * 0.5 * max(0.0, pv - 0.2) ** 1.7
                    cat.draw(img, cx_, cy_, (cx_, cy_ + 300), max(mouth, 0.6), 0.0, 1.0, rim=rim, spin=ang)
                elif party and finale in ("disco", "rave"):
                    side = 1 if kb % 2 else -1
                    yy = cy_ - 22 * hop
                    cat.draw(img, cx_, yy, (cx_ + side * 400, yy + 260), mouth, 0.0, 1.0, rim=rim)
                    sunglasses(img, cx_, yy, cat_s)
                elif party and finale == "fireworks":
                    cat.draw(img, cx_, cy_ - 80 * hop, (cx_, cy_ - 500), max(mouth, 0.3), 0.0, 1.0, rim=rim)
                else:
                    cat.draw(img, cx_, cy_ - (18 * hop if party else 0), lead if not party else (cx_, cy_ + 300),
                             mouth, 0.0, bl, rim=rim)
                if party and clone_cat and kb >= 0:
                    for i in range(min(16, 2 ** (kb + 1))):
                        px, py = clone_pos[i]
                        bob = 22 * abs(math.sin(math.pi * (pb + i * 0.13)))
                        clone_cat.draw(img, px, py - bob, (px, py + 300), mouth, 0.0, 1.0,
                                       rim=_hsv((i / 16 + v * 0.3) % 1, 0.9, 1.0))
            # ---- Kamera: Takt-Puls, Stufen-Punch, Wackeln, Zoom in der Zeitlupe
            z, ox, oy = 1.0, 0.0, 0.0
            zx, zy = W / 2, cy
            if t < s0 and ((layered and t >= stages[2][0]) or (not layered and broken_w >= 1)):
                ph = ((t - beat_t0) % beat) / beat
                z += 0.014 * math.exp(-ph * 6)
            if layered and t < s0:
                ts_last = max((ts for ts, _ in stages if ts <= t), default=-9)
                if ts_last > 0:
                    z += 0.07 * math.exp(-(t - ts_last) / 0.12)
            if v >= r0:
                z += 0.03 * benv
                if finale == "mega":
                    shake = max(shake, 9 * benv)
            if s0 <= v < v1 + 0.6:
                k = min(1.0, (v - s0) / 0.5) * (1 - max(0.0, (v - v_break) / 0.6) if v > v_break else 1.0)
                k = max(0.0, k)
                z += 0.22 * k
                bp = balls[winner][0]
                zx, zy = W / 2 + (bp[0] - W / 2) * 0.7 * k, cy + (bp[1] - cy) * 0.7 * k
            if shake > 0.5:
                ox, oy = rnd.uniform(-shake, shake), rnd.uniform(-shake, shake)
            if z != 1.0 or shake > 0.5:
                z = max(z, 1.0 + 2.2 * shake / W)  # beim Wackeln leicht zoomen, damit kein Rand sichtbar wird
                tx = float(np.clip(W / 2 - zx * z + ox, W - W * z, 0))
                ty_ = float(np.clip(cy - zy * z + oy, H - H * z, 0))
                img = cv2.warpAffine(img, np.float32([[z, 0, tx], [0, z, ty_]]), (W, H),
                                     borderMode=cv2.BORDER_REPLICATE)
            shake *= 0.84 if v < v1 else 0.9
            if s0 <= v < v_break:  # Vignette in der Zeitlupe
                k = min(1.0, (v - s0) / 0.4)
                img = (img.astype(np.float32) * (1 - 0.25 * k)).astype(np.uint8)
            # ---- Texte
            if v >= v_break + 0.05:
                img = _over(img, end_layer)
                img = _over(img, riddle(0, final=True))
                if v_break + 0.4 <= v < v_break + 1.9:
                    rgb, a_ = pops["party"]
                    img = _over(img, (rgb, a_ * min(1.0, (v - v_break - 0.4) / 0.1)))
                if v >= v_card:  # Endkarte über der weiterlaufenden Party
                    k = min(1.0, (v - v_card) / 0.25)
                    y0_, y1_ = 1170, 1410
                    img[y0_:y1_] = (img[y0_:y1_].astype(np.float32) * (1 - 0.55 * k)).astype(np.uint8)
                    rgb, a_ = card_layer
                    img = _over(img, (rgb, a_ * k))
            else:
                img = _over(img, head)
                img = _over(img, riddle(broken_w))
                cur = None
                for ts, key, d in pop_plan:
                    if ts <= t < ts + d:
                        cur = (ts, key, d)
                if cur:
                    ts, key, d = cur
                    rgb, a_ = pops[key]
                    img = _over(img, (rgb, a_ * min(1.0, (t - ts) / 0.1 + 0.3, (ts + d - t) / 0.15)))
            # Info-Zeile: Stoppuhr + Ringe (oben, außerhalb der Shorts-Bedienelemente)
            secs_ = int(min(v, v_break))
            sw_ = f"0:{secs_:02d}" if secs_ < 60 else f"{secs_ // 60}:{secs_ % 60:02d}"
            if mode == "escape":
                cols = [((255, 255, 255), sw_ + "     "),
                        ((255, 229, 0), f"RING {min(broken_w + 1, n)}/{n}" if v < v_break else "FREE!")]
            else:
                left = [n - sum(1 for tb, _ in s["breaks"] if tb <= t) for s in systems]
                cols = [((255, 255, 255), sw_ + "   "), (TEAMS[0][1], f"BLUE {left[0]}"),
                        ((255, 255, 255), " : "), (TEAMS[1][1], f"{left[1]} RED")]
            if v < v_break + 0.05:
                full = "".join(s_ for _, s_ in cols)
                (tw, _), _ = cv2.getTextSize(full, cv2.FONT_HERSHEY_DUPLEX, 1.3, 3)
                x = (W - tw) // 2
                for col, s_ in cols:
                    for cc, th in (((20, 10, 30), 9), (col, 3)):
                        cv2.putText(img, s_, (x, 470), cv2.FONT_HERSHEY_DUPLEX, 1.3, cc, th, cv2.LINE_AA)
                    x += cv2.getTextSize(s_, cv2.FONT_HERSHEY_DUPLEX, 1.3, 3)[0][0]
                if mode == "escape":  # Fortschrittsbalken mit Teaser am Ende
                    bw = 440
                    x0, y0 = (W - bw) // 2 - 40, 490
                    prog = min(1.0, broken_w / max(1, n))
                    cv2.rectangle(img, (x0, y0), (x0 + bw, y0 + 14), (40, 25, 50), -1, cv2.LINE_AA)
                    cv2.rectangle(img, (x0, y0), (x0 + int(bw * prog), y0 + 14), _hsv(hue + 0.15, 0.8, 1.0), -1,
                                  cv2.LINE_AA)
                    pc_ = _hsv((v * 0.7) % 1, 0.8, 1.0)
                    for cc, th in (((20, 10, 30), 7), (pc_, 2)):
                        cv2.putText(img, "PARTY?", (x0 + bw + 14, y0 + 17), cv2.FONT_HERSHEY_DUPLEX, 0.95, cc, th,
                                    cv2.LINE_AA)
            if flash > 0.03:
                img = cv2.addWeighted(img, 1.0, np.full_like(img, 255), 0.5 * flash, 0)
            flash *= 0.86
            if first is None:
                first = img.copy()
            elif f >= total - int(loop_fade * FPS):
                k = (f - (total - int(loop_fade * FPS))) / (loop_fade * FPS)
                img = cv2.addWeighted(img, 1 - k, first, k, 0)
            enc.stdin.write(img.tobytes())
        enc.stdin.close()
    except BrokenPipeError:
        pass
    if enc.wait() != 0:
        raise RuntimeError("Video fehlgeschlagen: " + enc.stderr.read().decode(errors="ignore")[-300:])
    secs = total / FPS
    w_breaks = [tb for tb, _ in W_["breaks"]]
    audio = build_music(notes, all_times, beat, len(W_["radii"]), w_breaks, s0, v_break, secs, timbre, use_meow,
                        durs, rnd.randrange(1 << 30), layered_from=M_mel, remix=remix, style=style, rbeat=rbeat)
    for i, (tb, si, ring) in enumerate(all_breaks):
        if tb < s0:
            _add(audio, glass(i + 11), tb, 0.13)
    _add(audio, glass(99), v_break, 0.3)
    audio = np.tanh(audio * 1.1) * 0.9
    fade = int(loop_fade * SR)  # Ton am Ende weich ausblenden (Schleife)
    audio[-fade:] *= np.linspace(1, 0.3, fade)
    wav = out.with_suffix(".wav")
    _write_wav(wav, audio)
    p = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(tmp), "-i", str(wav), "-c:v", "copy", "-c:a", "aac",
                        "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out)], capture_output=True,
                       text=True)
    tmp.unlink(missing_ok=True)
    wav.unlink(missing_ok=True)
    if p.returncode != 0:
        raise RuntimeError("Ton fehlgeschlagen: " + p.stderr[-300:])
    rings_left = [n - len(s["breaks"]) for s in systems]
    return {"seconds": secs, "bounces": len(all_times), "rings": n, "score": rings_left, "winner": winner,
            "title": title, "hashtags": HASHTAGS[mode], "timbre": "meow" if use_meow else timbre,
            "finale": finale, "style": style}
