"""Lange Pausen innerhalb der Sprachdateien kürzen (Originale in LANG/orig). Aufruf im App-Ordner: .venv/bin/python <dies> ORDNER_MIT_vNN.wav   (neue Aufnahme: alte Datei vorher aus orig/ wegschieben)"""
import shutil, subprocess, sys
from pathlib import Path
import numpy as np
W = Path(sys.argv[1]).resolve(); O = W / "orig"; O.mkdir(exist_ok=True)
MAX = {"v08": .38}; FEST = {}     # je Story anpassen: MAX = Pointe darf atmen; FEST {("de", "v01", 0): .03} = 1. Lücke in v01 fast ganz weg
for f in sorted(W.glob("v0?.wav")):
    if not (O / f.name).exists() or (O / f.name).stat().st_mtime < f.stat().st_mtime and "--neu" in sys.argv: shutil.copy2(f, O / f.name)
    x = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", O / f.name, "-ac", "1", "-ar", "44100", "-f", "f32le", "-"], capture_output=True, check=True).stdout, np.float32)
    h = 441; e = np.array([np.sqrt(np.mean(x[i:i + h] ** 2)) for i in range(0, len(x) - h, h)]); still = e < 10 ** (-36 / 20) * 1.0
    out, i, k, n, vor = [], 0, 0, len(still), len(x) / 44100
    while i < n:
        j = i
        while j < n and still[j] == still[i]: j += 1
        s = x[i * h:j * h]
        if still[i] and i > 0 and j < n and (j - i) * .01 > .14:
            z = FEST.get((W.name, f.stem, k), MAX.get(f.stem, .26)); k += 1
            if len(s) > z * 44100:
                a = int(z * 22050); s1, s2 = s[:a].copy(), s[len(s) - a:].copy(); r = min(200, a)
                s1[-r:] *= np.linspace(1, 0, r); s2[:r] *= np.linspace(0, 1, r); s = np.concatenate([s1, s2])
        out.append(s); i = j
    y = np.concatenate(out)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", "44100", "-ac", "1", "-i", "-", f], input=y.astype(np.float32).tobytes(), check=True)
    print(f.stem, round(vor, 2), "->", round(len(y) / 44100, 2))
