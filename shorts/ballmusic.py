"""🎵 Kugel-Musik: Eine Kugel springt in einem Ring – jeder Aufprall spielt den nächsten Ton einer Melodie.
In der Mitte sitzt eine Figur (Katze „Mochi“), deren Augen der Kugel folgen, die bei jedem Ton mitsingt und
zusammenzuckt, wenn die Kugel sie trifft. Am Ende wird das Lied verraten („Guess the song?“ → Kommentare).

Komplett per Code (Physik + OpenCV + selbst erzeugte Töne) – keine KI-Kosten, beliebig viele Varianten.
Melodien: gemeinfreie Stücke (Klassik, Volkslieder) oder eigene Noten aus den Einstellungen des Themas.
⚠ Eigene Noten von aktuellen Hits sind Cover-Versionen: YouTube kann sie für den Rechteinhaber beanspruchen
(Einnahmen gehen dann an ihn) oder sperren. Nie Original-Aufnahmen verwenden.
"""
from __future__ import annotations

import math
import random
import re
import subprocess
import time
import wave
from pathlib import Path

import cv2
import numpy as np

from . import config as C

W, H, FPS, SR = 1080, 1920, 60, 44100
NOTE_GAP = 0.24          # Mindestabstand zwischen zwei Tönen (Melodie bleibt erkennbar)

# Gemeinfreie Melodien als Notennamen (Oktave 4 = mittlere Lage). „-“ trennt nichts, nur Leerzeichen.
MELODIES = {
    "ode": ("Ode to Joy", "Beethoven",
            "E4 E4 F4 G4 G4 F4 E4 D4 C4 C4 D4 E4 E4 D4 D4 E4 E4 F4 G4 G4 F4 E4 D4 C4 C4 D4 E4 D4 C4 C4 "
            "D4 D4 E4 C4 D4 E4 F4 E4 C4 D4 E4 F4 E4 D4 C4 D4 G3 E4 E4 F4 G4 G4 F4 E4 D4 C4 C4 D4 E4 D4 C4 C4"),
    "twinkle": ("Twinkle Twinkle Little Star", "Traditional",
                "C4 C4 G4 G4 A4 A4 G4 F4 F4 E4 E4 D4 D4 C4 G4 G4 F4 F4 E4 E4 D4 G4 G4 F4 F4 E4 E4 D4 "
                "C4 C4 G4 G4 A4 A4 G4 F4 F4 E4 E4 D4 D4 C4"),
    "elise": ("Für Elise", "Beethoven",
              "E5 D#5 E5 D#5 E5 B4 D5 C5 A4 C4 E4 A4 B4 E4 G#4 B4 C5 E4 E5 D#5 E5 D#5 E5 B4 D5 C5 A4 "
              "C4 E4 A4 B4 E4 C5 B4 A4"),
    "jingle": ("Jingle Bells", "James Lord Pierpont",
               "E4 E4 E4 E4 E4 E4 E4 G4 C4 D4 E4 F4 F4 F4 F4 F4 E4 E4 E4 E4 D4 D4 E4 D4 G4 "
               "E4 E4 E4 E4 E4 E4 E4 G4 C4 D4 E4 F4 F4 F4 F4 F4 E4 E4 E4 G4 G4 F4 D4 C4"),
    "frere": ("Frère Jacques", "Traditional",
              "C4 D4 E4 C4 C4 D4 E4 C4 E4 F4 G4 E4 F4 G4 G4 A4 G4 F4 E4 C4 G4 A4 G4 F4 E4 C4 C4 G3 C4 C4 G3 C4"),
    "mountain": ("In the Hall of the Mountain King", "Grieg",
                 "B3 C#4 D4 E4 F#4 D4 F#4 F4 C#4 F4 E4 C4 E4 B3 C#4 D4 E4 F#4 D4 F#4 B4 A4 F#4 D4 F#4 A4"),
    "birthday": ("Happy Birthday", "Traditional",
                 "C4 C4 D4 C4 F4 E4 C4 C4 D4 C4 G4 F4 C4 C4 C5 A4 F4 E4 D4 A#4 A#4 A4 F4 G4 F4"),
    "lamb": ("Mary Had a Little Lamb", "Traditional",
             "E4 D4 C4 D4 E4 E4 E4 D4 D4 D4 E4 G4 G4 E4 D4 C4 D4 E4 E4 E4 E4 D4 D4 E4 D4 C4"),
    "brahms": ("Brahms' Lullaby", "Brahms",
               "E4 E4 G4 E4 E4 G4 E4 G4 C5 B4 A4 A4 G4 D4 E4 F4 D4 D4 E4 F4 D4 F4 B4 A4 G4 B4 C5"),
    "cancan": ("Can-Can", "Offenbach",
               "C4 D4 F4 E4 D4 G4 G4 G4 A4 E4 F4 D4 D4 D4 F4 E4 D4 C4 C5 B4 A4 G4 F4 E4 D4 C4"),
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


def parse_notes(text):
    """„E4 E4 F4 G4 …“ → MIDI-Nummern (C4 = 60). Unbekannte Wörter werden übersprungen."""
    out = []
    for tok in re.split(r"[\s,;]+", text.strip()):
        m = re.fullmatch(r"([A-Ha-h][#bB]?)(-?\d)", tok)
        if not m:
            continue
        name = m.group(1).upper()
        if name not in NOTE:
            continue
        out.append(12 * (int(m.group(2)) + 1) + NOTE[name])
    return out


def settings(t):
    b = t.get("ballmusic") or {}
    return {"per_run": max(1, min(5, int(b.get("per_run", 1)))), "character": b.get("character", "cat"),
            "name": (b.get("name") or "Mochi")[:20], "songs": b["songs"] if "songs" in b else list(MELODIES),
            "custom": [c for c in (b.get("custom") or []) if c.get("title") and c.get("notes")]}


def songs(t):
    s = settings(t)
    out = [(k, *MELODIES[k], False) for k in s["songs"] if k in MELODIES]
    out += [(f"custom{i}", c["title"][:60], c.get("by", "")[:40], c["notes"], True) for i, c in enumerate(s["custom"])]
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


def draw_cat(img, x, y, s, target, mouth, ouch, blink, fur=(175, 182, 196)):
    """Katzenkopf: Augen folgen dem Ziel, Mund singt, zuckt bei Treffer zusammen."""
    x, y = int(x), int(y + 8 * ouch)
    dark = (40, 30, 45)
    for sx in (-1, 1):  # Ohren
        pts = np.array([[x + sx * 0.92 * s, y - 0.35 * s], [x + sx * 0.62 * s, y - 1.12 * s],
                        [x + sx * 0.18 * s, y - 0.78 * s]], np.int32)
        cv2.fillPoly(img, [pts], fur, cv2.LINE_AA)
        inner = np.array([[x + sx * 0.78 * s, y - 0.48 * s], [x + sx * 0.62 * s, y - 0.95 * s],
                          [x + sx * 0.34 * s, y - 0.75 * s]], np.int32)
        cv2.fillPoly(img, [inner], (170, 140, 235), cv2.LINE_AA)
    cv2.ellipse(img, (x, y), (int(s), int(0.88 * s)), 0, 0, 360, fur, -1, cv2.LINE_AA)
    cv2.ellipse(img, (x, y + int(0.3 * s)), (int(0.55 * s), int(0.38 * s)), 0, 0, 360, (235, 238, 245), -1,
                cv2.LINE_AA)
    v = np.array(target, float) - (x, y)
    v = v / max(np.linalg.norm(v), 1e-6)
    for sx in (-1, 1):  # Augen
        ex, ey = x + int(sx * 0.38 * s), y - int(0.12 * s)
        if ouch > 0.35:  # zusammengekniffen: > <
            k = int(0.16 * s)
            cv2.line(img, (ex - k * sx, ey - k), (ex + k * sx, ey), dark, max(3, int(s * 0.06)), cv2.LINE_AA)
            cv2.line(img, (ex + k * sx, ey), (ex - k * sx, ey + k), dark, max(3, int(s * 0.06)), cv2.LINE_AA)
            continue
        h = max(2, int(0.24 * s * blink))
        cv2.ellipse(img, (ex, ey), (int(0.2 * s), h), 0, 0, 360, (255, 255, 255), -1, cv2.LINE_AA)
        if blink > 0.3:
            px, py = ex + int(v[0] * 0.09 * s), ey + int(v[1] * 0.1 * s * blink)
            cv2.circle(img, (px, py), int(0.12 * s), dark, -1, cv2.LINE_AA)
            cv2.circle(img, (px - int(0.04 * s), py - int(0.05 * s)), max(2, int(0.035 * s)), (255, 255, 255), -1,
                       cv2.LINE_AA)
    nx, ny = x, y + int(0.17 * s)
    cv2.fillPoly(img, [np.array([[nx - 0.07 * s, ny], [nx + 0.07 * s, ny], [nx, ny + 0.07 * s]], np.int32)],
                 (150, 110, 240), cv2.LINE_AA)
    if mouth > 0.08:
        cv2.ellipse(img, (nx, ny + int(0.2 * s)), (int(0.13 * s), int(0.04 * s + 0.16 * s * mouth)), 0, 0, 360,
                    (60, 40, 110), -1, cv2.LINE_AA)
    else:
        for sx in (-1, 1):
            cv2.ellipse(img, (nx + sx * int(0.07 * s), ny + int(0.09 * s)), (int(0.07 * s), int(0.06 * s)), 0, 0,
                        180, dark, max(2, int(s * 0.035)), cv2.LINE_AA)
    for sx in (-1, 1):  # Schnurrhaare
        for k in (-1, 0, 1):
            cv2.line(img, (x + sx * int(0.3 * s), y + int((0.25 + 0.06 * k) * s)),
                     (x + sx * int(0.85 * s), y + int((0.2 + 0.12 * k) * s)), (150, 150, 165), 2, cv2.LINE_AA)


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


# ------------------------------------------------------------------ Video
def render(out: Path, notes, song_title, song_by, name="Mochi", character="cat", seed=None, log=print):
    """Ein Short rendern. Rückgabe: dict mit Dauer, Anzahl Töne, Titel-Vorschlag."""
    rnd = random.Random(seed)
    top, bottom, hue0 = rnd.choice(PALETTES)
    timbre = rnd.choice(TIMBRES)
    title_tpl = rnd.choice(TITLES if character == "cat" else [x for x in TITLES if "{n}" not in x])
    cx, cy, R = W / 2, H * 0.52, 430.0
    HR = 118.0 if character == "cat" else 0.0
    pos = np.array([cx + rnd.uniform(-120, 120), cy - 260.0])
    vel = np.array([rnd.choice([-1, 1]) * rnd.uniform(300, 450), 0.0])
    g = np.array([0.0, 1400.0])
    r, rmax = 26.0, R * (0.2 if character == "cat" else 0.36)
    min_speed = rnd.uniform(950, 1080)
    hits, trail, notes_played = [], [], 0
    sub = 8
    dt = 1 / FPS / sub
    flash = mouth = ouch = 0.0
    reveal = 3.0
    max_seconds = 58.0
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
    f, done_at = 0, None
    try:
        while True:
            t = f / FPS
            if done_at is not None and t >= done_at + reveal:
                break
            if done_at is None and t > max_seconds:
                done_at = t  # Notbremse: Lied ist zu lang für einen Short → jetzt auflösen
            for _ in range(sub):
                vel += g * dt
                pos += vel * dt
                d = pos - (cx, cy)
                dist = math.hypot(*d)
                hit = False
                if HR and dist < r + HR:  # trifft die Figur
                    nrm = d / max(dist, 1e-6)
                    pos[:] = np.array([cx, cy]) + nrm * (r + HR + 0.5)
                    vn = vel @ nrm
                    if vn < 0:
                        vel -= 2 * vn * nrm
                        ouch, hit = 1.0, True
                elif dist + r >= R:      # trifft den Ring
                    nrm = d / dist
                    pos[:] = np.array([cx, cy]) + nrm * (R - r - 0.5)
                    vn = vel @ nrm
                    if vn > 0:
                        vel -= 2 * vn * nrm
                        sp = math.hypot(*vel)
                        if sp < min_speed:
                            vel *= min_speed / sp
                        hit = True
                if hit and done_at is None and (not hits or t - hits[-1][0] >= NOTE_GAP):
                    hits.append((t, notes[notes_played], pos.copy()))
                    notes_played += 1
                    r = min(r * 1.02, rmax)
                    flash = mouth = 1.0
                    if notes_played >= len(notes):
                        done_at = t + 0.6
            trail.append((pos.copy(), r))
            trail = trail[-26:]
            img = bg.copy()
            hue = (hue0 + t * 0.06) % 1
            ring = _hsv(hue, 0.85, 1.0)
            cv2.circle(img, (int(cx), int(cy)), int(R + 6), ring, 10 + int(10 * flash), cv2.LINE_AA)
            for i, (p, rr) in enumerate(trail[:-1]):
                a = (i + 1) / len(trail)
                cv2.circle(img, (int(p[0]), int(p[1])), max(2, int(rr * (0.5 + 0.5 * a))),
                           _hsv(hue + 0.3 + 0.2 * a, 0.8, 0.35 + 0.4 * a), -1, cv2.LINE_AA)
            cv2.circle(img, (int(pos[0]), int(pos[1])), int(r), _hsv(hue + 0.5, 0.75, 1.0), -1, cv2.LINE_AA)
            cv2.circle(img, (int(pos[0] - r * 0.3), int(pos[1] - r * 0.3)), max(2, int(r * 0.12)), (235, 235, 235),
                       -1, cv2.LINE_AA)
            for ht, _, hp in hits[-6:]:
                age = t - ht
                if age < 0.5:
                    cv2.circle(img, (int(hp[0]), int(hp[1])), int(10 + 160 * age), _hsv(hue + 0.15, 0.6, 1 - age * 2),
                               3, cv2.LINE_AA)
            img = _glow(img)
            if character == "cat":
                bl = 1.0
                for bt in blinks:
                    if abs(t - bt) < 0.09:
                        bl = 0.1 + abs(t - bt) / 0.09 * 0.9
                draw_cat(img, cx, cy, HR * 0.95, pos, mouth, ouch, bl)
            revealing = done_at is not None and t >= done_at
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
            cv2.putText(img, cnt, ((W - tw) // 2, int(cy + R + 150)), cv2.FONT_HERSHEY_DUPLEX, 2.4, ring, 5,
                        cv2.LINE_AA)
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
    _write_wav(wav, synth([(h[0], h[1]) for h in hits], secs, timbre))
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
        key, title, by, notes_txt, custom = pick_song(db, t)
        notes = parse_notes(notes_txt)
        if len(notes) < 8:
            log(f"  ⚠ „{title}“: zu wenige gültige Noten – übersprungen.")
            continue
        notes = notes[:200]
        sid = f"ball:{key}:{int(time.time())}"
        out = C.work_dir(cfg) / "clips" / re.sub(r"[^\w-]+", "_", t["name"]) / f"{sid.replace(':', '_')}.mp4"
        out.parent.mkdir(parents=True, exist_ok=True)
        log(f"  🎵 Kugel-Musik: „{title}“ ({len(notes)} Töne) …")
        t0 = time.time()
        info = render(out, notes, title, by, s["name"], s["character"], seed=sid, log=log)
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
