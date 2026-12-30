"""Akzent-Prüfung für deutsche Sprachdateien (kostenlos, läuft auf dem Server).
Misst mit Whisper je 1,5-s-Fenster, ob die Stelle deutsch oder englisch klingt, und vergleicht das Gehörte mit dem Text.
Aufruf im App-Ordner:  .venv/bin/python .claude/skills/story-short/scripts/akzent_pruefen.py DATEI.wav[=Solltext] …
Eichung (30.12.2026): Marcus-Deutsch (Nutzer: „Akzent“) Ø 0.55, Julian Ø 0.85. Grenzen: Ø < 0.85 oder ein Fenster mit
en > de = AKZENT. Eine Messhilfe, kein Ohr: knappe Fälle dem Nutzer mit Sekundenangabe nennen."""
import difflib, re, subprocess, sys
import numpy as np
from faster_whisper import WhisperModel
M = WhisperModel("small", device="cpu", compute_type="int8", local_files_only=True)


def laden(f):
    return np.frombuffer(subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(f), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                                        capture_output=True, check=True).stdout, np.float32)


def messen(f, soll=""):
    x, fen = laden(f), []
    for i in range(0, max(1, int(len(x) - 1.05 * 16000)), 8000):
        p = dict(M.detect_language(x[i:i + 24000])[2]); fen.append((i / 16000, p.get("de", 0), p.get("en", 0)))
    d = float(np.mean([q[1] for q in fen])); s = min(fen, key=lambda q: q[1] - q[2])
    gehoert = " ".join(g.text.strip() for g in M.transcribe(x, language="de")[0])
    w = lambda t: re.findall(r"[a-zäöüß]+", t.lower())
    a, b = w(soll), w(gehoert)
    falsch = [" ".join(a[i:j]) + "→" + " ".join(b[k:l]) for o, i, j, k, l in difflib.SequenceMatcher(None, a, b).get_opcodes() if o != "equal"] if soll else []
    return d, s, gehoert, falsch


if __name__ == "__main__":
    schlecht = 0
    for arg in sys.argv[1:]:
        f, _, soll = arg.partition("=")
        d, s, g, falsch = messen(f, soll)
        ok = d >= .85 and s[1] >= s[2]; schlecht += not ok
        print(f"{'ok    ' if ok else 'AKZENT'} {f.split('/')[-1]:22s} Ø deutsch {d:.2f} | schwächste Stelle {s[0]:.1f}s de {s[1]:.2f}/en {s[2]:.2f} | gehört: {g}"
              + (f" | abweichend: {falsch}" if falsch else ""), flush=True)
    sys.exit(2 if schlecht else 0)
