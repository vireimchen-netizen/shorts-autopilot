"""🎵 Kugel-Musik: Eine Kugel springt in einem Ring – jeder Aufprall spielt den nächsten Ton einer Melodie.
In der Mitte sitzt eine Figur (Katze „Mochi“), deren Augen der Kugel folgen, die bei jedem Ton mitsingt und
zusammenzuckt, wenn die Kugel sie trifft. Am Ende wird das Lied verraten („Guess the song?“ → Kommentare).

Komplett per Code (Physik + OpenCV + selbst erzeugte Töne) – keine KI-Kosten, beliebig viele Varianten.
Melodien: gemeinfreie Stücke (Klassik, Volkslieder) oder eigene Noten aus den Einstellungen des Themas.
⚠ Eigene Noten von aktuellen Hits sind Cover-Versionen: YouTube kann sie für den Rechteinhaber beanspruchen
(Einnahmen gehen dann an ihn) oder sperren. Nie Original-Aufnahmen verwenden.
"""
from __future__ import annotations

import json
import random
import re
import subprocess
import time
import wave
from pathlib import Path

import cv2
import numpy as np

from . import config as C
from . import meow
from .catface import Cat

W, H, FPS, SR = 1080, 1920, 60, 44100
MIN_GAP = 0.15           # kürzester Abstand zwischen zwei Aufprallen (s)
BEAT = 0.42              # Standard-Länge eines Schlags (s), wenn das Lied nichts anderes sagt

# Gemeinfreie Melodien: Notenname mit Oktave (C4 = mittleres C), optional „:Länge“ in Schlägen (Standard 1).
# Dritter Wert: Sekunden pro Schlag. Der Rhythmus bestimmt, wann die Kugel aufprallt.
MELODIES = {
    "ode": ("Ode to Joy", "Beethoven",
            "E4 E4 F4 G4 G4 F4 E4 D4 C4 C4 D4 E4 E4:1.5 D4:0.5 D4:2 "
            "E4 E4 F4 G4 G4 F4 E4 D4 C4 C4 D4 E4 D4:1.5 C4:0.5 C4:2 "
            "D4 D4 E4 C4 D4 E4:0.5 F4:0.5 E4 C4 D4 E4:0.5 F4:0.5 E4 D4 C4 D4 G3:2 "
            "E4 E4 F4 G4 G4 F4 E4 D4 C4 C4 D4 E4 D4:1.5 C4:0.5 C4:2", 0.4),
    "twinkle": ("Twinkle Twinkle Little Star", "Traditional",
                "C4 C4 G4 G4 A4 A4 G4:2 F4 F4 E4 E4 D4 D4 C4:2 G4 G4 F4 F4 E4 E4 D4:2 "
                "G4 G4 F4 F4 E4 E4 D4:2 C4 C4 G4 G4 A4 A4 G4:2 F4 F4 E4 E4 D4 D4 C4:2", 0.42),
    "elise": ("Für Elise", "Beethoven",
              "E5:.5 D#5:.5 E5:.5 D#5:.5 E5:.5 B4:.5 D5:.5 C5:.5 A4:1.5 C4:.5 E4:.5 A4:.5 B4:1.5 E4:.5 G#4:.5 "
              "B4:.5 C5:1.5 E4:.5 E5:.5 D#5:.5 E5:.5 D#5:.5 E5:.5 B4:.5 D5:.5 C5:.5 A4:1.5 C4:.5 E4:.5 A4:.5 "
              "B4:1.5 E4:.5 C5:.5 B4:.5 A4:2", 0.5),
    "jingle": ("Jingle Bells", "James Lord Pierpont",
               "E4 E4 E4:2 E4 E4 E4:2 E4 G4 C4:1.5 D4:.5 E4:4 F4 F4 F4:1.5 F4:.5 F4 E4 E4 E4:.5 E4:.5 "
               "E4 D4 D4 E4 D4:2 G4:2 E4 E4 E4:2 E4 E4 E4:2 E4 G4 C4:1.5 D4:.5 E4:4 "
               "F4 F4 F4:1.5 F4:.5 F4 E4 E4 E4:.5 E4:.5 G4 G4 F4 D4 C4:4", 0.32),
    "frere": ("Frère Jacques", "Traditional",
              "C4 D4 E4 C4 C4 D4 E4 C4 E4 F4 G4:2 E4 F4 G4:2 G4:.75 A4:.25 G4:.5 F4:.5 E4 C4 "
              "G4:.75 A4:.25 G4:.5 F4:.5 E4 C4 C4 G3 C4:2 C4 G3 C4:2", 0.42),
    "mountain": ("In the Hall of the Mountain King", "Grieg",
                 "B3:.5 C#4:.5 D4:.5 E4:.5 F#4:.5 D4:.5 F#4 F4:.5 C#4:.5 F4 E4:.5 C4:.5 E4 "
                 "B3:.5 C#4:.5 D4:.5 E4:.5 F#4:.5 D4:.5 F#4:.5 B4:.5 A4:.5 F#4:.5 D4:.5 F#4:.5 A4:2", 0.5),
    "birthday": ("Happy Birthday", "Traditional",
                 "C4:.75 C4:.25 D4 C4 F4 E4:2 C4:.75 C4:.25 D4 C4 G4 F4:2 C4:.75 C4:.25 C5 A4 F4 E4 D4:2 "
                 "A#4:.75 A#4:.25 A4 F4 G4 F4:2", 0.46),
    "lamb": ("Mary Had a Little Lamb", "Traditional",
             "E4 D4 C4 D4 E4 E4 E4:2 D4 D4 D4:2 E4 G4 G4:2 E4 D4 C4 D4 E4 E4 E4 E4 D4 D4 E4 D4 C4:2", 0.4),
    "brahms": ("Brahms' Lullaby", "Brahms",
               "E4:.5 E4:.5 G4:1.5 E4:.5 E4 G4:2 E4:.5 G4:.5 C5 B4:1.5 A4:.5 A4 G4:2 D4:.5 E4:.5 F4 D4 "
               "D4:.5 E4:.5 F4:2 D4:.5 F4:.5 B4:.5 A4:.5 G4 B4 C5:2", 0.46),
    "cancan": ("Can-Can", "Offenbach",
               "C4 D4:.5 F4:.5 E4:.5 D4:.5 G4 G4 G4:.5 A4:.5 E4:.5 F4:.5 D4 D4 D4:.5 F4:.5 E4:.5 D4:.5 "
               "C4:.5 C5:.5 B4:.5 A4:.5 G4:.5 F4:.5 E4:.5 D4:.5 C4:2", 0.4),
}
NOTE = {"C": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3, "E": 4, "F": 5, "F#": 6, "GB": 6, "G": 7, "G#": 8,
        "AB": 8, "A": 9, "A#": 10, "BB": 10, "B": 11, "H": 11}
PALETTES = [  # Hintergrund oben/unten (BGR), Farbton-Start
    ((28, 8, 14), (46, 14, 24), 0.0), ((40, 18, 6), (70, 30, 10), 0.55), ((10, 6, 30), (20, 10, 50), 0.85),
    ((30, 20, 8), (55, 40, 12), 0.35), ((20, 6, 26), (40, 10, 44), 0.7)]
TIMBRES = ("bell", "marimba", "piano", "synth")
TITLES = ["Can {n} guess the song? 🎵", "Every bounce plays a note 🎵 Guess the song?",
          "{n} hears a song… do you know it? 🎶", "Guess the song before {n} does 🎵",
          "This ball plays a famous song 🎶 Can you guess it?"]
HASHTAGS = "#shorts #guessthesong #satisfying #music #bouncingball #cat"


def parse_melody(text):
    """„E4 E4 F4 G4:2 …“ → [(MIDI-Nummer, Länge in Schlägen)] (C4 = 60). Unbekannte Wörter werden übersprungen."""
    out = []
    for tok in re.split(r"[\s,;]+", text.strip()):
        m = re.fullmatch(r"([A-Ha-h][#bB]?)(-?\d)(?::(\d*\.?\d+))?", tok)
        if not m:
            continue
        name = m.group(1).upper()
        if name not in NOTE:
            continue
        beats = min(8.0, max(0.25, float(m.group(3)))) if m.group(3) else 1.0
        out.append((12 * (int(m.group(2)) + 1) + NOTE[name], beats))
    return out


def parse_notes(text):
    return [n for n, _ in parse_melody(text)]


def settings(t):
    b = t.get("ballmusic") or {}
    return {"per_run": max(1, min(5, int(b.get("per_run", 1)))), "character": b.get("character", "cat"),
            "name": (b.get("name") or "Mochi")[:20], "songs": b["songs"] if "songs" in b else list(MELODIES),
            "custom": [c for c in (b.get("custom") or []) if c.get("title") and c.get("notes")],
            "formats": list(dict.fromkeys("escape" if f == "layers" else f for f in (b.get("formats") or list(FORMATS))
                                          if f in FORMATS or f == "layers")) or ["music"],
            "sound": b.get("sound") if b.get("sound") in ("auto", "meow", "instrument") else "auto"}


FORMATS = {"music": "🎵 Lied erraten", "escape": "🔓 Escape the Rings (Schicht für Schicht + Party)",
           "battle": "🔵🔴 Team-Battle", "duel": "⚔️ Duell-Liga (Kämpfer-Kugeln, Sieger bleibt)"}


def pick_format(db, t):
    """Format, das in diesem Thema am längsten nicht dran war (zum Testen, was am besten ankommt)."""
    last = {}
    for r in db.q("SELECT features, created_at FROM clips WHERE topic=?", (t["name"],)):
        try:
            fmt = json.loads(r["features"] or "{}").get("format")
        except ValueError:
            continue
        fmt = {"ballmusic": "music", "layers": "escape"}.get(fmt, fmt)
        last[fmt] = max(last.get(fmt, 0), r["created_at"] or 0)
    fmts = settings(t)["formats"]
    random.shuffle(fmts)
    return min(fmts, key=lambda f: last.get(f, 0))


def _least_used(db, t, key, options):
    """Variante (Finale, Remix-Stil), die in diesem Thema am längsten nicht dran war – jedes Video endet anders."""
    last = {}
    for r in db.q("SELECT features, created_at FROM clips WHERE topic=?", (t["name"],)):
        try:
            val = json.loads(r["features"] or "{}").get(key)
        except ValueError:
            continue
        if val:
            last[val] = max(last.get(val, 0), r["created_at"] or 0)
    opts = list(options)
    random.shuffle(opts)
    return min(opts, key=lambda o: last.get(o, 0))


def songs(t):
    s = settings(t)
    out = [(k, *MELODIES[k], False) for k in s["songs"] if k in MELODIES]
    out += [(f"custom{i}", c["title"][:60], c.get("by", "")[:40], c["notes"], BEAT, True)
            for i, c in enumerate(s["custom"])]
    return out


def pick_song(db, t):
    """Lied wählen, das in diesem Thema am längsten nicht dran war."""
    used = {}
    for r in db.q("SELECT source_id, created_at FROM clips WHERE topic=?", (t["name"],)):
        k = str(r["source_id"]).split(":")[1] if str(r["source_id"]).startswith("ball:") else None
        if k:
            used[k] = max(used.get(k, 0), r["created_at"] or 0)
    cands = songs(t)
    if not cands:
        raise RuntimeError("Keine Melodie ausgewählt – unter „Quellen“ mindestens ein Lied anhaken.")
    random.shuffle(cands)
    return min(cands, key=lambda c: used.get(c[0], 0))


# ------------------------------------------------------------------ Zeichnen
def _hsv(h, s=0.9, v=1.0):
    c = cv2.cvtColor(np.uint8([[[int(h * 180) % 180, int(s * 255), int(v * 255)]]]), cv2.COLOR_HSV2BGR)[0, 0]
    return tuple(int(x) for x in c)


def _glow(img):
    small = cv2.resize(img, (W // 4, H // 4), interpolation=cv2.INTER_AREA).astype(np.float32)
    g = cv2.GaussianBlur(small, (0, 0), 4) * 0.8 + cv2.GaussianBlur(small, (0, 0), 14) * 0.9
    return np.clip(img.astype(np.float32) + cv2.resize(g, (W, H)), 0, 255).astype(np.uint8)


_FONT_CACHE = {}


def _font(size):
    """TrueType-Schrift (für Emojis-freie Texte mit Umlauten); Fallback OpenCV-Schrift."""
    from PIL import ImageFont
    if size not in _FONT_CACHE:
        for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                  "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"):
            if Path(p).exists():
                _FONT_CACHE[size] = ImageFont.truetype(p, size)
                break
        else:
            _FONT_CACHE[size] = ImageFont.load_default()
    return _FONT_CACHE[size]


def text_layer(lines):
    """Texte einmal als RGBA-Ebene vorbereiten: [(text, y, size, (r,g,b))]."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for text, y, size, col in lines:
        f = _font(size)
        while d.textlength(text, font=f) > W - 90 and size > 26:  # zu breit → kleiner
            size -= 2
            f = _font(size)
        w = d.textlength(text, font=f)
        d.text(((W - w) / 2, y), text, font=f, fill=(*col, 255), stroke_width=max(2, size // 14),
               stroke_fill=(10, 5, 20, 255))
    a = np.array(im)
    return a[..., [2, 1, 0]].astype(np.float32), a[..., 3:4].astype(np.float32) / 255.0


def _over(img, layer):
    rgb, a = layer
    ys = np.where(a[..., 0].max(axis=1) > 0)[0]
    if not len(ys):
        return img
    y0, y1 = ys[0], ys[-1] + 1
    roi = img[y0:y1].astype(np.float32)
    img[y0:y1] = (rgb[y0:y1] * a[y0:y1] + roi * (1 - a[y0:y1])).astype(np.uint8)
    return img


# ------------------------------------------------------------------ Ton
def synth(hits, seconds, timbre="bell"):
    n = int(seconds * SR)
    audio = np.zeros(n, np.float32)
    L = int(SR * 1.5)
    tt = np.arange(L) / SR
    for ht, note in hits:
        fq = 440 * 2 ** ((note - 69) / 12)
        w = 2 * np.pi * fq * tt
        if timbre == "marimba":
            tone = np.sin(w) * np.exp(-tt * 6) + 0.25 * np.sin(4 * w) * np.exp(-tt * 18)
        elif timbre == "piano":
            tone = (np.sin(w) + 0.5 * np.sin(2 * w) * np.exp(-tt * 2) + 0.25 * np.sin(3 * w) * np.exp(-tt * 4)) \
                * np.exp(-tt * 2.2)
        elif timbre == "synth":
            tone = (np.sign(np.sin(w)) * 0.35 + np.sin(w)) * np.exp(-tt * 3.5)
        else:  # bell
            tone = (np.sin(w) + 0.45 * np.sin(2 * w) * np.exp(-tt * 3)
                    + 0.2 * np.sin(2 * np.pi * 3.01 * fq * tt) * np.exp(-tt * 6)) * np.exp(-tt * 3.2)
        env = np.minimum(1, tt * 400)
        s = int(ht * SR)
        e = min(n, s + L)
        if s < n:
            audio[s:e] += (tone * env)[: e - s] * 0.26
    # etwas Raum (einfacher Hall)
    for delay, gain in ((0.045, 0.25), (0.09, 0.15), (0.17, 0.08)):
        d = int(delay * SR)
        audio[d:] += audio[:-d] * gain
    return np.tanh(audio * 1.2) * 0.9


def _write_wav(path, audio):
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())


# ------------------------------------------------------------------ Flugbahn passend zur Melodie
def note_times(melody, beat, start=0.9, max_seconds=55.0):
    """Aufprall-Zeitpunkte aus dem Rhythmus (auf Bildraster gerundet, damit Bild und Ton exakt zusammenfallen)."""
    times, t = [], start
    for i, (_, beats) in enumerate(melody):
        if t > max_seconds:
            break
        times.append(round(t * FPS) / FPS)
        t += max(MIN_GAP, beats * beat)
    return times, round(t * FPS) / FPS


def gravity_for(times):
    """Schwerkraft so wählen, dass auch der längste Ton als Bogen in den Ring passt (Scheitelhöhe ≤ ca. 260 px)."""
    gaps = np.diff([0.0] + list(times))[1:] if len(times) > 1 else [0.5]
    tmax = max(gaps) if len(gaps) else 0.5
    return float(np.clip(8 * 260 / max(tmax, 0.1) ** 2, 600, 1400))


def plan_path(times, c, R, HR, radii, g, rnd, start):
    """Für jeden Ton einen Aufprallpunkt so wählen, dass die Kugel GENAU zum Zeitpunkt des Tons den Ring (oder
    selten den Kopf der Figur) berührt – als Wurfparabel unter Schwerkraft, möglichst wie ein echter Abprall.
    Rückgabe: Liste von Bögen (t0, p0, v0) und Trefferart je Ton ("ring"/"head")."""
    c = np.asarray(c, float)
    angles = np.radians(np.arange(0, 360, 3))
    dirs = np.stack([np.cos(angles), np.sin(angles)], 1)
    arcs, kinds, violation = [], [], 0.0
    p, t0, v_in = np.asarray(start, float), 0.0, None
    for i, t1 in enumerate(times):
        T = max(1e-3, t1 - t0)
        r = radii[i]
        cands = [("ring", c + dirs * (R - r))]
        last_head = max([k for k, x in enumerate(kinds) if x == "head"], default=-99)
        if HR and i > 2 and i - last_head >= 8:
            up = dirs[dirs[:, 1] < -0.35]
            cands.append(("head", c + up * (HR + r)))
        best = None
        ss = np.linspace(0.04, 0.96, 24)[:, None, None]
        # zwischen zwei Tönen Abstand zum Ring halten (sonst sieht es aus wie ein Aufprall ohne Ton)
        margin = np.minimum(16.0, 90.0 * np.minimum(ss, 1 - ss))[:, :, 0] * min(1.0, T / 0.3)
        for kind, Q in cands:
            V = (Q - p) / T - 0.5 * g * T                      # Startgeschwindigkeit je Kandidat
            P = p + V[None] * (ss * T) + 0.5 * g * (ss * T) ** 2  # Punkte entlang der Bahn
            dist = np.linalg.norm(P - c, axis=2)
            bad = np.clip(dist - (R - r) + margin, 0, None).sum(0)
            if HR:
                bad += np.clip(HR + r + 2 - dist, 0, None).sum(0)
            Vend = V + g * T
            n = (Q - c) / np.linalg.norm(Q - c, axis=1, keepdims=True)
            vn = (Vend * n).sum(1)
            bad += np.where(vn > 0, 0, 1e4) if kind == "ring" else np.where(vn < 0, 0, 1e4)
            sp = np.linalg.norm(V, axis=1)
            cost = bad * 50 + np.abs(sp - 1250) / 1250 * 0.6
            if v_in is not None:
                pn = (p - c) / max(np.linalg.norm(p - c), 1e-6)
                v_ref = v_in - 2 * (v_in @ pn) * pn           # so würde die Kugel physikalisch abprallen
                cost = cost + np.linalg.norm(V - v_ref, axis=1) / max(np.linalg.norm(v_ref), 300) * 1.5
            cost = cost + (0.6 if kind == "head" else 0) + np.array([rnd.uniform(0, 0.12) for _ in range(len(Q))])
            j = int(np.argmin(cost))
            if best is None or cost[j] < best[0]:
                best = (cost[j], kind, Q[j], V[j], bad[j])
        _, kind, q, v, b = best
        violation += b
        arcs.append((t0, p.copy(), v.copy()))
        kinds.append(kind)
        v_in = v + g * T
        p, t0 = q, t1
    arcs.append((t0, p.copy(), None))  # nach dem letzten Ton: Kugel bleibt am Aufprallpunkt
    return arcs, kinds, violation


def pos_at(arcs, t, g):
    k = 0
    while k + 1 < len(arcs) and arcs[k + 1][0] <= t:
        k += 1
    t0, p0, v0 = arcs[k]
    if v0 is None:
        return p0.copy()
    dt = t - t0
    return p0 + v0 * dt + 0.5 * g * dt * dt


# ------------------------------------------------------------------ Video
def render(out: Path, melody, song_title, song_by, name="Mochi", character="cat", seed=None, log=print, beat=BEAT,
           sound="auto"):
    """Ein Short rendern. melody: [(MIDI, Schläge)] oder [MIDI]. Jeder Aufprall = genau ein Ton, im Rhythmus des
    Lieds. Rückgabe: dict mit Dauer, Anzahl Töne, Titel-Vorschlag."""
    melody = [m if isinstance(m, tuple) else (m, 1.0) for m in melody]
    rnd = random.Random(seed)
    top, bottom, hue0 = rnd.choice(PALETTES)
    timbre = "meow" if sound == "meow" or (sound == "auto" and character == "cat") else rnd.choice(TIMBRES)
    title_tpl = rnd.choice(TITLES if character == "cat" else [x for x in TITLES if "{n}" not in x])
    cx, cy, R = W / 2, H * 0.52, 430.0
    HR = 132.0 if character == "cat" else 0.0
    cat = Cat(HR, seed=7) if character == "cat" else None  # immer dieselbe Mochi (rote Tigerkatze)
    times, end_t = note_times(melody, beat, start=0.35)  # sofort los – kein toter Anfang
    g0 = gravity_for(times)
    notes = [m for m, _ in melody[:len(times)]]
    durs = [min((times[i + 1] - times[i]) if i + 1 < len(times) else 9, melody[i][1] * beat)
            for i in range(len(times))]
    meow_len = [float(np.clip(d * 0.92, 0.16, 0.75)) for d in durs]
    r0, rmax = 26.0, R * (0.2 if character == "cat" else 0.36)
    radii = [min(r0 * 1.02 ** i, rmax) for i in range(len(times) + 1)]
    start = np.array([cx + rnd.uniform(-140, 140), cy - R * 0.62])
    best = None
    for gk in (1.0, 0.8, 0.64, 0.5, 0.4):  # passt eine Bahn nicht sauber, mit weniger Schwerkraft neu planen
        g = np.array([0.0, max(450.0, g0 * gk)])
        arcs, kinds, bad = plan_path(times, (cx, cy), R, HR, radii, g, random.Random(rnd.random()), start)
        if best is None or bad < best[0]:
            best = (bad, g, arcs, kinds)
        if bad < 1:
            break
    _, g, arcs, kinds = best
    hits, trail, notes_played = [], [], 0
    flash = mouth = ouch = 0.0
    reveal = 2.8
    loop_fade = 0.35  # letzte Bilder blenden ins erste über → nahtlose Endlosschleife
    first = None
    done_at = end_t + 0.3
    bg = np.zeros((H, W, 3), np.uint8)
    for y in range(H):
        k = y / H
        bg[y] = tuple(int(a + (b - a) * k) for a, b in zip(top, bottom))
    head = text_layer([(title_tpl.split("🎵")[0].split("🎶")[0].strip().format(n=name)[:48], 200, 60,
                        (255, 255, 255)),
                       ("Guess the song in the comments!", 290, 44, (255, 229, 0))])
    end_layer = None
    blinks = [rnd.uniform(1, 4) + 4.7 * i for i in range(14)]
    tmp = out.with_suffix(".video.mp4")
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                            "-pix_fmt", "yuv420p", str(tmp)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    f = 0
    try:
        while True:
            t = f / FPS
            if t >= done_at + reveal:
                break
            pos = pos_at(arcs, t, g)
            while notes_played < len(times) and times[notes_played] <= t + 1e-6:
                hits.append((times[notes_played], notes[notes_played], pos.copy(), durs[notes_played]))
                if kinds[notes_played] == "head":
                    ouch = 1.0
                notes_played += 1
                flash = 1.0
                if character != "cat":
                    mouth = 1.0
            r = radii[notes_played]
            if notes_played == len(times):  # nach dem letzten Ton: Kugel zerplatzt sanft
                r *= max(0.0, 1 - (t - times[-1]) / 0.45)
            trail.append((pos.copy(), r))
            trail = trail[-26:]
            img = bg.copy()
            hue = (hue0 + t * 0.06) % 1
            ring = _hsv(hue, 0.85, 1.0)
            cv2.circle(img, (int(cx), int(cy)), int(R + 6), ring, 10 + int(10 * flash), cv2.LINE_AA)
            for i, (p, rr) in enumerate(trail[:-1]):
                if rr < 1:
                    continue
                a = (i + 1) / len(trail)
                cv2.circle(img, (int(p[0]), int(p[1])), max(2, int(rr * (0.5 + 0.5 * a))),
                           _hsv(hue + 0.3 + 0.2 * a, 0.8, 0.35 + 0.4 * a), -1, cv2.LINE_AA)
            if r >= 1:
                cv2.circle(img, (int(pos[0]), int(pos[1])), int(r), _hsv(hue + 0.5, 0.75, 1.0), -1, cv2.LINE_AA)
                cv2.circle(img, (int(pos[0] - r * 0.3), int(pos[1] - r * 0.3)), max(2, int(r * 0.12)),
                           (235, 235, 235), -1, cv2.LINE_AA)
            prog = notes_played / max(1, len(times))  # Fortschrittsring: man will sehen, wie er voll wird
            if prog > 0:
                cv2.ellipse(img, (int(cx), int(cy)), (int(R + 30), int(R + 30)), -90, 0, 360 * prog,
                            (90, 235, 255), 7, cv2.LINE_AA)
            for ht, _, hp, _ in hits[-6:]:
                age = t - ht
                if age < 0.5:
                    cv2.circle(img, (int(hp[0]), int(hp[1])), int(10 + 160 * age), _hsv(hue + 0.15, 0.6, 1 - age * 2),
                               3, cv2.LINE_AA)
            img = _glow(img)
            if character == "cat":
                mouth = 0.0
                for j in range(max(0, len(hits) - 3), len(hits)):  # Maul folgt dem Miau (m-i-a-u)
                    x = (t - hits[j][0]) / meow_len[j]
                    if 0 <= x <= 1:
                        mouth = max(mouth, float(meow.mouth_curve(x)))
                bl = 1.0
                for bt in blinks:
                    if abs(t - bt) < 0.09:
                        bl = 0.1 + abs(t - bt) / 0.09 * 0.9
                cat.draw(img, cx, cy, pos, mouth, ouch, bl, rim=ring)
            revealing = t >= done_at
            if revealing:  # Auflösung ersetzt oben die Überschrift (unten verdeckt die YouTube-Oberfläche)
                if end_layer is None:
                    end_layer = text_layer([("It was:", 170, 50, (255, 255, 255)),
                                            (song_title[:48], 240, 72, (255, 229, 0))]
                                           + ([(song_by[:34], 335, 44, (220, 220, 235))] if song_by else []))
                img = _over(img, end_layer)
            else:
                img = _over(img, head)
            cnt = f"{notes_played}/{len(notes)}"
            (tw, _), _ = cv2.getTextSize(cnt, cv2.FONT_HERSHEY_DUPLEX, 2.4, 5)
            for col, th in (((20, 10, 30), 12), ((255, 255, 255), 5)):  # weiß mit dunklem Rand – überall lesbar
                cv2.putText(img, cnt, ((W - tw) // 2, int(cy + R + 150)), cv2.FONT_HERSHEY_DUPLEX, 2.4, col, th,
                            cv2.LINE_AA)
            if first is None:
                first = img.copy()
            elif t > done_at + reveal - loop_fade:
                k = min(1.0, (t - (done_at + reveal - loop_fade)) / loop_fade)
                img = cv2.addWeighted(img, 1 - k, first, k, 0)
            enc.stdin.write(img.tobytes())
            flash *= 0.85
            mouth *= 0.82
            ouch *= 0.9
            f += 1
        enc.stdin.close()
    except BrokenPipeError:
        pass
    if enc.wait() != 0:
        raise RuntimeError("Video fehlgeschlagen: " + enc.stderr.read().decode(errors="ignore")[-300:])
    secs = f / FPS
    wav = out.with_suffix(".wav")
    if timbre == "meow":
        audio = meow.sing([(h[0], h[1], h[3]) for h in hits], secs, seed=rnd.randrange(1 << 30))
    else:
        audio = synth([(h[0], h[1]) for h in hits], secs, timbre)
    _write_wav(wav, audio)
    p = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(tmp), "-i", str(wav), "-c:v", "copy", "-c:a", "aac",
                        "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out)], capture_output=True,
                       text=True)
    tmp.unlink(missing_ok=True)
    wav.unlink(missing_ok=True)
    if p.returncode != 0:
        raise RuntimeError("Ton fehlgeschlagen: " + p.stderr[-300:])
    return {"seconds": secs, "notes": len(hits), "timbre": timbre, "title": title_tpl.format(n=name)}


def run_topic(cfg, db, t, phase="all", log=print):
    """Neue Kugel-Musik-Shorts für ein Thema (in der Produktions-Phase)."""
    if phase == "research":
        return 0
    s = settings(t)
    made = 0
    for _ in range(s["per_run"]):
        fmt = pick_format(db, t)
        if fmt in ("escape", "battle"):
            made += _run_sim(cfg, db, t, s, fmt, log)
            continue
        if fmt == "duel":
            made += _run_duel(cfg, db, t, s, log)
            continue
        key, title, by, notes_txt, beat, custom = pick_song(db, t)
        notes = parse_melody(notes_txt)
        if len(notes) < 8:
            log(f"  ⚠ „{title}“: zu wenige gültige Noten – übersprungen.")
            continue
        notes = notes[:200]
        sid = f"ball:{key}:{int(time.time())}"
        out = C.work_dir(cfg) / "clips" / re.sub(r"[^\w-]+", "_", t["name"]) / f"{sid.replace(':', '_')}.mp4"
        out.parent.mkdir(parents=True, exist_ok=True)
        log(f"  🎵 Kugel-Musik: „{title}“ ({len(notes)} Töne) …")
        t0 = time.time()
        info = render(out, notes, title, by, s["name"], s["character"], seed=sid, log=log, beat=beat,
                      sound=s["sound"])
        lic = ("Eigener Inhalt (Code-Animation, selbst erzeugte Töne) | Melodie: " + title + (f" – {by}" if by else "")
               + (" (eigene Noten – Cover, Rechte beim Rechteinhaber)" if custom else " (gemeinfrei)"))
        db.add_source({"id": sid, "title": title, "channel": by or "Traditional", "webpage_url": "",
                       "view_count": 0}, lic, None)
        text = ("Every bounce plays the next note of a famous song. Can you guess it"
                + (f" before {s['name']} does?" if s["character"] == "cat" else "?") + " Answer at the end! 🎵")
        db.add_clip(sid, out, {"start": 0, "end": info["seconds"], "title": info["title"], "text": text,
                               "score": 6.0, "features": {"format": "ballmusic", "song": title, "custom": custom,
                                                          "timbre": info["timbre"]},
                               "hook": "Every bounce plays a note"}, t["name"], "en")
        db.exec("UPDATE clips SET hashtags=? WHERE path=?", (HASHTAGS, str(out)))
        made += 1
        log(f"  ✅ Short fertig ({info['seconds']:.0f} s, {info['notes']} Töne, Klang: {info['timbre']}, "
            f"{time.time() - t0:.0f} s Rechenzeit)")
    return made


def _run_sim(cfg, db, t, s, fmt, log):
    from . import escape
    key, title, by, notes_txt, beat, custom = pick_song(db, t)
    notes = parse_melody(notes_txt) or [(60, 1)]
    sid = f"ball{fmt}:{key}:{int(time.time())}"
    out = C.work_dir(cfg) / "clips" / re.sub(r"[^\w-]+", "_", t["name"]) / f"{sid.replace(':', '_')}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    log(f"  {FORMATS[fmt]}: Simulation läuft (im Takt von „{title}“) …")
    t0 = time.time()
    finale, style = _least_used(db, t, "finale", escape.FINALES), _least_used(db, t, "style", escape.REMIX_STYLES)
    info = escape.render(out, fmt, notes, title, by, beat, s["name"], s["character"], s["sound"], seed=sid, log=log,
                         finale=finale, style=style)
    lic = ("Eigener Inhalt (Physik-Simulation, selbst erzeugte Töne) | Töne: " + title
           + (" (eigene Noten)" if custom else " (gemeinfrei)"))
    db.add_source({"id": sid, "title": FORMATS[fmt], "channel": "Simulation", "webpage_url": "", "view_count": 0},
                  lic, None)
    if fmt == "escape":
        text = ("First only the drums, then bass and chords – the melody comes last. Wait for the drop 🎉 "
                "At which second did you know the song? ⏱👇")
        hook = "Name this song. Drums only."
    else:
        text = "Blue vs Red play the song together – who escapes first? Which team did you pick? 🔵🔴👇"
        hook = "Blue vs Red – who escapes first?"
    db.add_clip(sid, out, {"start": 0, "end": info["seconds"], "title": info["title"], "text": text, "score": 6.0,
                           "features": {"format": fmt, "rings": info["rings"], "bounces": info["bounces"],
                                        "score": info["score"], "finale": info["finale"], "style": info["style"]},
                           "hook": hook}, t["name"], "en")
    db.exec("UPDATE clips SET hashtags=? WHERE path=?", (info["hashtags"], str(out)))
    log(f"  ✅ Short fertig ({info['seconds']:.0f} s, {info['rings']} Ringe, {info['bounces']} Aufpralle"
        + (f", Sieger {('Blau', 'Rot')[info['winner']]}" if fmt == "battle" else "")
        + f", Finale {info['finale']}/{info['style']}"
        + f", {time.time() - t0:.0f} s Rechenzeit)")
    return 1


def _run_duel(cfg, db, t, s, log):
    from . import duel
    lg = duel.league(db, t["name"])
    ka, kb = lg["next"]
    key, title, by, notes_txt, beat, custom = pick_song(db, t)
    notes = parse_melody(notes_txt) or [(60, 1)]
    sid = f"duel:{key}:{int(time.time())}"
    out = C.work_dir(cfg) / "clips" / re.sub(r"[^\w-]+", "_", t["name"]) / f"{sid.replace(':', '_')}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    log(f"  ⚔️ Duell-Liga, Folge {lg['episode']}: {ka} gegen {kb} – suche einen knappen Kampf …")
    t0 = time.time()
    info = duel.render(out, ka, kb, notes, title, beat, s["name"], seed=sid, lg=lg, log=log)
    lic = ("Eigener Inhalt (Physik-Simulation, eigene Figuren, selbst erzeugte Töne) | Töne: " + title
           + (" (eigene Noten)" if custom else " (gemeinfrei)"))
    db.add_source({"id": sid, "title": FORMATS["duel"], "channel": "Simulation", "webpage_url": "", "view_count": 0},
                  lic, None)
    nm = {k: (s["name"] if k == "mochi" else v[0].title()) for k, v in duel.FIGHTERS.items()}
    text = (f"Episode {info['episode']}: {nm[ka]} vs {nm[kb]}. Every hit makes them stronger – and plays the next "
            f"note of a song 🎵 Who did you pick? Who should fight next? 👇")
    db.add_clip(sid, out, {"start": 0, "end": info["seconds"], "title": info["title"], "text": text, "score": 6.0,
                           "features": {"format": "duel", "a": ka, "b": kb, "winner": info["winner"],
                                        "next": info["next"], "episode": info["episode"], "fight_s": info["fight_s"],
                                        "song": title},
                           "hook": "Who wins?"}, t["name"], "en")
    db.exec("UPDATE clips SET hashtags=? WHERE path=?", (info["hashtags"], str(out)))
    log(f"  ✅ Short fertig ({info['seconds']:.0f} s, Sieger {nm[info['winner']]}, nächstes Duell "
        f"{nm[info['next'][0]]} gegen {nm[info['next'][1]]}, {time.time() - t0:.0f} s Rechenzeit)")
    return 1
