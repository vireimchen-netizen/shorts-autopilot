"""Story-Short zusammenschneiden (wie der XPeng-Pilot): Szenen-Clips + Profi-Stimme (eine Datei pro Satz)
+ Musik + Effekte → Wort-Untertitel, Namens-Karten, Hook-Text, kleiner „AI-ANIMATED“-Hinweis, MP4 1080×1920.

Aufruf: `python main.py agent story-cut --file data/agent/<story>/cut.json`
Alle Pfade im JSON sind relativ zum Ordner der JSON-Datei. Beispiel:

{
  "out": "final.mp4",
  "tempo": 1.05,                 # Sprechtempo (1.0 = Original)
  "pause": 0.2,                  # Pause zwischen Sätzen (s)
  "hook_text": "HUMAN *INSIDE?*",  # groß über dem Hook-Satz, *Wort* = gelb
  "ai_label_until": 7,           # „AI-ANIMATED“ bis Beginn dieses Satzes (null = ganzes Video, false = nie)
  "twist": 8,                    # Satz der Wendung: Musik-Höhepunkt + Wumms landen hier
  "music": "music.mp3",          # eigene/KI-Musik (keine fremden Songs)
  "music2": "beat.mp3",          # optional: übernimmt nach der Wendung (Musik bis zum Ende)
  "sentences": [
    {"text": "Is there a human inside this robot?", "voice": "v01.mp3", "clip": "s1.mp4",
     "keys": ["human"], "clip_start": 1.0, "punch": true, "pause_after": 0.35,
     "sfx": [{"file": "slice.wav", "at": 0.15, "gain": 0.9}],
     "cards": [{"text": "XPENG", "from": 0.9, "to": -0.4}]}   # Sekunden ab Satzbeginn; negativ = vor Satzende
  ]
}
"""
import json
import subprocess
from pathlib import Path

import numpy as np

SR = 44100
FONT_DIR = Path(__file__).parent / "assets" / "fonts"
YEL = "{\\c&H00F0FF&}"
WHT = "{\\c&HFFFFFF&}"


def _load(path, af=""):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-ac", "1", "-ar", str(SR),
                          *(["-af", af] if af else []), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).astype(np.float64)


def _write_wav(path, x):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-",
                    str(path)], input=x.astype(np.float32).tobytes(), check=True)


def _trim(x, thr=0.02):
    """Stille am Anfang/Ende abschneiden (kleiner Rand bleibt)."""
    env = np.convolve(np.abs(x), np.ones(441) / 441, "same")
    idx = np.where(env > thr * (env.max() + 1e-9))[0]
    if not len(idx):
        return x
    a, b = max(0, idx[0] - int(0.03 * SR)), min(len(x), idx[-1] + int(0.06 * SR))
    return x[a:b]


def _norm(x, peak):
    return x / (np.abs(x).max() + 1e-9) * peak


def _clean(t):
    """Zeichen entfernen, die ASS als Befehle liest."""
    return str(t).replace("{", "(").replace("}", ")").replace("\\", "/").replace("\n", " ")


def _ts(x):
    h, r = divmod(max(0.0, x), 3600)
    m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _climax(m):
    """Zeitpunkt des größten Lautstärke-Anstiegs (der „große Schlag“) in der Musik."""
    fr = SR // 10
    rms = np.sqrt(np.convolve(m ** 2, np.ones(fr) / fr, "same"))[::fr]
    sm = np.convolve(rms, np.ones(5) / 5, "same")
    d = np.diff(sm)
    if len(d) < 40:
        return 0.0
    d[:30] = -1  # nicht in den ersten 3 s
    return (int(np.argmax(d)) + 1) / 10


def cut(spec_path, log=print):
    spec_path = Path(spec_path)
    D = spec_path.parent
    spec = json.loads(spec_path.read_text())
    S = spec["sentences"]
    if len(S) < 3:
        raise ValueError("Mindestens 3 Sätze nötig.")
    tempo = float(spec.get("tempo", 1.0))
    pause = float(spec.get("pause", 0.2))
    for i, s in enumerate(S):
        for k in ("text", "voice", "clip"):
            if not s.get(k):
                raise ValueError(f"Satz {i + 1}: Feld „{k}“ fehlt.")
        for k in ("voice", "clip"):
            if not (D / s[k]).exists():
                raise ValueError(f"Satz {i + 1}: Datei fehlt: {s[k]}")

    # ------------------------------------------------ Stimme: ein Satz pro Datei → exakte Satzzeiten
    parts, spans, t = [], [], 0.0
    for i, s in enumerate(S):
        v = _trim(_load(D / s["voice"], f"atempo={tempo}" if abs(tempo - 1) > 1e-3 else ""))
        v = v / (np.sqrt(np.mean(v ** 2)) + 1e-9) * 0.12  # gleiche Lautheit je Satz
        gap = float(s.get("pause_after", pause)) if i + 1 < len(S) else 0.0
        spans.append((t, t + len(v) / SR))
        parts += [v, np.zeros(int(gap * SR))]
        t += len(v) / SR + gap
    voice = np.concatenate(parts)
    total = len(voice) / SR + 0.9
    n = int(total * SR)
    voice = _norm(np.pad(voice, (0, n - len(voice))), 0.95)
    tt = np.arange(n) / SR
    tw = int(spec.get("twist", max(1, len(S) * 2 // 3)))
    tw = min(max(tw, 1), len(S) - 1)
    t_twist = spans[tw][0]

    def place(buf, sig, at, gain):
        a = int(at * SR)
        if a >= n or a + len(sig) <= 0:
            return
        if a < 0:
            sig, a = sig[-a:], 0
        b = min(n, a + len(sig))
        buf[a:b] += gain * sig[:b - a]

    # ------------------------------------------------ Musik: Höhepunkt auf die Wende, dann bis zum Ende
    music = np.zeros(n)
    if spec.get("music"):
        m1 = _load(D / spec["music"])
        hit = float(spec["music_climax"]) if spec.get("music_climax") is not None else _climax(m1)
        off = hit - t_twist
        place(music, m1[int(max(0, off) * SR):], max(0, -off), 1.0)
        if spec.get("music2"):
            m2 = _load(D / spec["music2"])
            b0 = t_twist + 1.2
            xf = int(1.0 * SR)
            fo = np.ones(n)
            a = int(b0 * SR)
            fo[a:a + xf] = np.linspace(1, 0, len(fo[a:a + xf]))
            fo[a + xf:] = 0
            music *= fo
            m2 = m2.copy()
            m2[:xf] *= np.linspace(0, 1, len(m2[:xf]))
            place(music, m2, b0, 1.0)
        log(f"Musik: Höhepunkt {hit:.1f} s → Wende bei {t_twist:.1f} s")
    music *= np.clip((total - tt) / 0.5, 0, 1)

    sfx = np.zeros(n)
    for (st, _), s in zip(spans, S):
        for e in s.get("sfx", []):
            if (D / e["file"]).exists():
                place(sfx, _load(D / e["file"]), st + float(e.get("at", 0)), float(e.get("gain", 0.7)))
    venv = np.convolve(np.abs(voice), np.ones(4000) / 4000, "same")
    duck = 1 - 0.6 * np.clip(venv / (venv.max() * 0.25 + 1e-9), 0, 1)
    mix = voice + 0.42 * (_norm(music, 1.0) if music.any() else music) * duck + 0.55 * (_norm(sfx, 1.0) if sfx.any() else sfx)
    mix = _norm(np.tanh(mix * 1.1) / np.tanh(1.1), 0.97)
    work = D / "_cut"
    work.mkdir(exist_ok=True)
    _write_wav(work / "mix.wav", mix)

    # ------------------------------------------------ Untertitel (ASS)
    ass = ["[Script Info]", "ScriptType: v4.00+", "PlayResX: 1080", "PlayResY: 1920", "", "[V4+ Styles]",
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
           "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
           "MarginR, MarginV, Encoding",
           "Style: Cap,Inter ExtraBold,92,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,7,3,5,60,60,0,1",
           "Style: Hook,Inter ExtraBold,118,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,9,4,5,40,40,0,1",
           "Style: Tag,Inter SemiBold,34,&H00E6E6E6,&H00FFFFFF,&H00000000,&H78000000,0,0,0,0,100,100,2,0,3,10,0,5,0,0,0,1",
           "Style: Brand,Inter ExtraBold,96,&H00111111,&H00FFFFFF,&H00FFFFFF,&H00000000,0,0,0,0,100,100,14,0,3,26,0,5,0,0,0,1",
           "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    pop = "{\\fscx80\\fscy80\\t(0,90,\\fscx104\\fscy104)\\t(90,160,\\fscx100\\fscy100)}"
    for (st, en), s in zip(spans, S):
        words = _clean(s["text"]).split()
        keys = {k.lower().strip(".,:;!?") for k in s.get("keys", [])}
        w = np.array([len(x) + 2 for x in words], float)
        cum = np.concatenate([[0], np.cumsum(w)]) / w.sum() * (en - st) + st
        chunks, cur = [], []
        for j, wd in enumerate(words):
            cur.append(j)
            if len(cur) == 3 or wd[-1] in ".,:;?!" or (len(cur) == 2 and len(wd) > 7):
                chunks.append(cur)
                cur = []
        if cur:
            chunks.append(cur)
        for c in chunks:
            txt = " ".join((YEL + words[j].upper() + WHT) if words[j].lower().strip(".,:;!?") in keys
                           else words[j].upper() for j in c)
            ass.append(f"Dialogue: 1,{_ts(cum[c[0]])},{_ts(cum[c[-1] + 1])},Cap,,0,0,0,,{{\\pos(540,1290)}}{pop}{txt}")
        for cd in s.get("cards", []):
            a = st + float(cd.get("from", 0.2))
            to = float(cd.get("to", -0.1))
            b = (en + to) if to < 0 else (st + to)
            if b > a:
                ass.append(f"Dialogue: 3,{_ts(a)},{_ts(b)},Brand,,0,0,0,,{{\\pos(540,760)}}"
                           "{\\fad(120,120)\\fscx70\\fscy70\\t(0,140,\\fscx100\\fscy100)}" + _clean(cd["text"]).upper())
    if spec.get("hook_text"):
        h = _clean(spec["hook_text"]).upper()
        while h.count("*") >= 2:
            h = h.replace("*", YEL, 1).replace("*", WHT, 1)
        ass.append(f"Dialogue: 2,{_ts(0)},{_ts(spans[0][1])},Hook,,0,0,0,,{{\\pos(540,560)\\fad(0,200)}}{h}")
    lab = spec.get("ai_label_until", None)
    if lab is not False:
        end = total if lab is None else spans[min(int(lab), len(S) - 1)][0]
        ass.append(f"Dialogue: 0,{_ts(0)},{_ts(end)},Tag,,0,0,0,,{{\\pos(540,215)\\fad(0,300)}}AI-ANIMATED")
    (work / "subs.ass").write_text("\n".join(ass), encoding="utf-8")

    # ------------------------------------------------ Bild
    inputs, chains = [], []
    for i, ((st, _), s) in enumerate(zip(spans, S)):
        end = spans[i + 1][0] if i + 1 < len(spans) else total
        d = end - st
        ss = ["-ss", f"{float(s['clip_start']):.2f}"] if s.get("clip_start") else []
        inputs += ["-stream_loop", "-1", *ss, "-t", f"{d + 0.1:.3f}", "-i", str(D / s["clip"])]
        punch = "scale=1188:2112,crop=1080:1920," if s.get("punch") else ""
        chains.append(f"[{i}:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,{punch}fps=30,"
                      f"setsar=1,trim=duration={d:.3f},setpts=PTS-STARTPTS[v{i}]")
    k = len(S)
    inputs += ["-i", str(work / "mix.wav")]
    subs = str(work / "subs.ass").replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    fc = ";".join(chains) + ";" + "".join(f"[v{i}]" for i in range(k)) + f"concat=n={k}:v=1:a=0,"
    fc += f"eq=contrast=1.06:saturation=1.08,vignette=PI/5,ass='{subs}':fontsdir='{FONT_DIR}'[out]"
    out = D / spec.get("out", "final.mp4")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *inputs, "-filter_complex", fc, "-map", "[out]",
                    "-map", f"{k}:a", "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out)], check=True)
    return {"out": str(out), "seconds": round(total, 1), "spans": [round(a, 2) for a, _ in spans],
            "twist_at": round(t_twist, 2)}
