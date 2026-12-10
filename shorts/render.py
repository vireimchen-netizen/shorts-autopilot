"""Schneidet Clips, rahmt sie per Gesichtsverfolgung auf 9:16 um und brennt
animierte Wort-für-Wort-Untertitel ein (Stil wie Ssemble/Opus Clip)."""
import re
import subprocess
from pathlib import Path

import cv2
import numpy as np

OUT_W, OUT_H = 1080, 1920


def _face_track(cap, fps, start, end, crop_w, src_w):
    """Liefert pro Frame die x-Mitte des Ausschnitts (geglättet)."""
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    step = max(int(fps / 4), 1)  # 4 Analysen pro Sekunde
    n = int((end - start) * fps)
    cap.set(cv2.CAP_PROP_POS_MSEC, start * 1000)
    xs, last = [], src_w / 2
    for i in range(n):
        ok, fr = cap.read()
        if not ok:
            break
        if i % step == 0:
            g = cv2.cvtColor(cv2.resize(fr, None, fx=0.5, fy=0.5), cv2.COLOR_BGR2GRAY)
            faces = cascade.detectMultiScale(g, 1.2, 5, minSize=(30, 30))
            if len(faces):
                x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
                last = (x + w / 2) * 2
        xs.append(last)
    if not xs:
        return np.array([src_w / 2])
    xs = np.array(xs, dtype=np.float32)
    k = max(int(fps * 0.8), 1)  # ruhige Kamera: gleitender Mittelwert
    xs = np.convolve(np.pad(xs, (k, k), mode="edge"), np.ones(2 * k + 1) / (2 * k + 1), "valid")
    return np.clip(xs, crop_w / 2, src_w - crop_w / 2)


def _wrap(text, width=20):
    lines, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return "\\N".join(lines[:3])


def clean_hook(text):
    """Emojis/Sonderzeichen entfernen, die die Untertitel-Schrift nicht darstellen kann."""
    text = "".join(ch for ch in (text or "") if ord(ch) < 0x2190 or 0x2E80 <= ord(ch) < 0xFE00)
    return re.sub(r"\s+", " ", text.replace("{", "(").replace("}", ")")).strip()


def _ass(words, start, end, path: Path, style="bold", hook=None, hook_sec=3.0, margin_v=520, tag=None):
    def ts(t):
        t = max(t, 0)
        return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"

    size, outline = (88, 6) if style == "bold" else (64, 3)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {OUT_W}
PlayResY: {OUT_H}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DejaVu Sans,{size},&H00FFFFFF,&H0000FFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,{outline},2,2,60,60,{margin_v},1
Style: Tag,DejaVu Sans,34,&H00FFFFFF,&H00FFFFFF,&H00F5C400,&H00000000,-1,0,0,0,100,100,2,0,3,10,0,7,60,60,92,1
Style: Hook,DejaVu Sans,78,&H00111111,&H00111111,&H00FFFFFF,&H00FFFFFF,-1,0,0,0,100,100,0,0,3,22,0,8,90,90,230,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ws = [w for w in words if w["end"] > start and w["start"] < end]
    lines = []
    for i in range(0, len(ws), 3):  # Gruppen à 3 Wörter, aktives Wort gelb + größer
        grp = ws[i:i + 3]
        for j, w in enumerate(grp):
            s = w["start"] - start
            e = (grp[j + 1]["start"] if j + 1 < len(grp) else grp[-1]["end"]) - start
            txt = " ".join(
                ("{\\c&H00FFFF&\\fscx115\\fscy115}" + x["word"].strip().upper() + "{\\r}") if x is w
                else ("{\\c&H55FF55&}" + x["word"].strip().upper() + "{\\r}") if re.search(r"\d", x["word"])
                else x["word"].strip().upper() for x in grp)  # Zahlen grün hervorheben
            lines.append(f"Dialogue: 0,{ts(s)},{ts(e)},Default,,0,0,0,,{txt}")
    hook = clean_hook(hook)
    if hook:  # großer Titel oben in den ersten Sekunden, weiße Box, sanftes Ausblenden
        lines.insert(0, f"Dialogue: 1,{ts(0)},{ts(hook_sec)},Hook,,0,0,0,,"
                        f"{{\\fad(150,350)}}{_wrap(hook.upper())}")
    if tag:  # Sender-Kennung oben links (z. B. „AI & ROBOTICS • NEWS“)
        lines.insert(0, f"Dialogue: 2,{ts(0)},{ts(end - start)},Tag,,0,0,0,,{tag.upper()}")
    path.write_text(head + "\n".join(lines), encoding="utf-8")


def render_clip(video: Path, words, clip, out: Path, style="bold", hook_sec=3.0):
    out.parent.mkdir(parents=True, exist_ok=True)
    start, end = clip["start"], clip["end"]
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    sw, sh = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    crop_w = min(int(sh * 9 / 16), sw)
    xs = _face_track(cap, fps, start, end, crop_w, sw)

    tmp = out.with_name(out.stem + ".tmp.mp4")  # erst fertig rendern, dann ersetzen
    ass = out.with_suffix(".ass")
    _ass(words, start, end, ass, style, clip.get("hook"), hook_sec)
    ass_arg = str(ass).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    ff = subprocess.Popen([
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{OUT_W}x{OUT_H}", "-r", str(fps), "-i", "-",
        "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(video),
        "-map", "0:v", "-map", "1:a?", "-vf", f"ass='{ass_arg}'",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(tmp),
    ], stdin=subprocess.PIPE)

    cap.set(cv2.CAP_PROP_POS_MSEC, start * 1000)
    for i in range(int((end - start) * fps)):
        ok, fr = cap.read()
        if not ok:
            break
        cx = int(xs[min(i, len(xs) - 1)])
        crop = fr[:, cx - crop_w // 2: cx - crop_w // 2 + crop_w]
        if crop_w < int(sh * 9 / 16):  # Hochkant-/schmale Quelle: unscharfer Hintergrund
            bg = cv2.GaussianBlur(cv2.resize(fr, (OUT_W, OUT_H)), (0, 0), 30)
            fg = cv2.resize(crop, (OUT_W, int(crop.shape[0] * OUT_W / crop.shape[1])))
            y = (OUT_H - fg.shape[0]) // 2
            bg[max(y, 0):max(y, 0) + min(fg.shape[0], OUT_H)] = fg[:OUT_H]
            frame = bg
        else:
            frame = cv2.resize(crop, (OUT_W, OUT_H), interpolation=cv2.INTER_LANCZOS4)
        ff.stdin.write(frame.tobytes())
    cap.release()
    ff.stdin.close()
    ok = ff.wait() == 0
    ass.unlink(missing_ok=True)
    if not ok:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg fehlgeschlagen für {out}")
    tmp.replace(out)
    return out
