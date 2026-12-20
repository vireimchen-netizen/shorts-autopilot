"""Synthetisches Katzen-Miau in beliebiger Tonhöhe (Formant-Synthese, keine fremden Aufnahmen).

Ein Miau besteht aus „m“ (geschlossen, nasal) → „i/e“ → „a“ (Maul weit offen) → „u/w“ (Maul schließt).
Die Grundfrequenz bleibt im Kern auf der Note (Melodie erkennbar) mit kleinem Anstieg am Anfang, leichtem Vibrato
und Abfall am Ende. Additive Synthese: jede Oberschwingung wird nach den aktuellen Formanten gewichtet.
"""
from __future__ import annotations

import numpy as np

SR = 44100

# Formant-Verlauf (Zeitanteil, F1, F2, F3) – „m“, „i“, „a“, „a“, „u“
_FORMANTS = np.array([
    (0.00, 280, 1300, 2700),
    (0.12, 420, 2300, 3100),
    (0.35, 950, 1750, 2900),
    (0.65, 900, 1550, 2800),
    (1.00, 480, 950, 2600),
])
_BW = (130.0, 190.0, 320.0)
_GAIN = (1.0, 0.75, 0.35)


def mouth_curve(x):
    """Maul-Öffnung (0…1) über den Verlauf eines Miaus (x = 0…1) – passend zu den Formanten."""
    x = np.asarray(x, float)
    return np.interp(x, [0, 0.1, 0.4, 0.68, 0.9, 1.0], [0.05, 0.3, 1.0, 0.95, 0.35, 0.0])


def meow(freq, dur, rng=None, bright=1.0):
    rng = rng or np.random.default_rng()
    n = max(32, int(dur * SR))
    t = np.arange(n) / SR
    x = t / dur
    # Tonhöhe: Anlauf von unten, Kern auf der Note, Abfall am Ende, Vibrato + leichtes Zittern
    contour = np.interp(x, [0, 0.18, 0.55, 0.8, 1.0], [0.9, 1.0, 1.01, 0.985, 0.88])
    vib = 1 + 0.012 * np.sin(2 * np.pi * 5.8 * t + rng.uniform(0, 6)) * np.clip(x * 3, 0, 1)
    jitter = 1 + np.convolve(rng.normal(0, 0.004, n), np.ones(200) / 200, "same")
    f0 = freq * contour * vib * jitter
    phase = 2 * np.pi * np.cumsum(f0) / SR
    F = [np.interp(x, _FORMANTS[:, 0], _FORMANTS[:, i]) for i in (1, 2, 3)]
    out = np.zeros(n)
    kmax = int(9000 / (freq * 1.05))
    for k in range(1, max(2, kmax) + 1):
        fk = k * f0
        g = sum(gain / (1 + ((fk - Fi) / (bw / 2)) ** 2) for Fi, bw, gain in zip(F, _BW, _GAIN))
        tilt = k ** -0.7 * bright
        out += np.sin(k * phase + rng.uniform(0, 6)) * g * tilt
    # „m“ am Anfang gedämpft/nasal, Hauch-Geräusch im offenen Teil
    noise = np.convolve(rng.normal(0, 1, n), np.array([1, -0.6]), "same")
    out += noise * 0.01 * mouth_curve(x)
    env = np.clip(t / 0.018, 0, 1) * np.interp(x, [0, 0.12, 0.3, 0.75, 1.0], [0.35, 0.75, 1.0, 0.8, 0.0])
    out *= env
    return (out / (np.abs(out).max() + 1e-9)).astype(np.float32)


def sing(hits, seconds, seed=0):
    """hits: [(Zeit, MIDI, Dauer)] → Miau-Gesang (Oktave höher = Katzenlage). Liefert Audio-Array."""
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    audio = np.zeros(n, np.float32)
    for ht, note, dur in hits:
        freq = 440 * 2 ** ((note + 12 - 69) / 12)
        while freq > 1250:
            freq /= 2
        m = meow(freq, float(np.clip(dur * 0.92, 0.16, 0.75)), rng) * 0.42
        s = int(ht * SR)
        e = min(n, s + len(m))
        if s < n:
            audio[s:e] += m[: e - s]
    for delay, gain in ((0.03, 0.18), (0.075, 0.1), (0.15, 0.05)):  # etwas Raum
        d = int(delay * SR)
        audio[d:] += audio[:-d] * gain
    return np.tanh(audio * 1.3) * 0.9
