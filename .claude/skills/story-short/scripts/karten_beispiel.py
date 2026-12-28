"""BEISPIEL (XPeng DE, Dez. 2026) – Vorlage für eigene Info-Karten, je Story kopieren und Texte/Hintergründe anpassen.
Animierte Karten (libass) über unscharfem, verlangsamtem 3D-Hintergrund -> 8,5-s-Clips (länger als jeder Satz!).
Stil: dunkle Fläche, Gelb-Akzent, Quellzeile klein grau; Übersetzungs-Pille „eigene Übersetzung“ bei fremdsprachigen
Dokumenten. Untertitel liegen bei y≈1290 – Kartentext nie zwischen y 1240 und 1340 (Quellzeile z. B. y 1390).
Aufruf: python3 karten_beispiel.py STORY_DIR FONT_DIR [f10,f11]   (optional: nur diese Karten neu)"""
import subprocess
import sys
from pathlib import Path

D, F = Path(sys.argv[1]), sys.argv[2]
C = D / "de" / "cards"
C.mkdir(parents=True, exist_ok=True)
YEL, WHT, GRY, DGR, INK = "&H3FD2FF&", "&HFFFFFF&", "&HC8C4C4&", "&HA29A9A&", "&H141414&"
HEAD = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: B,Inter ExtraBold,60,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1
Style: S,Inter SemiBold,40,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1
Style: M,Inter SemiBold,40,&H00141414,&H00FFFFFF,&H003FD2FF,&H00000000,0,0,0,0,100,100,0,0,3,8,0,7,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def ts(t):
    return f"0:00:{t:05.2f}"


def ev(layer, t0, style, tags, text, t1=9.0):
    return f"Dialogue: {layer},{ts(t0)},{ts(t1)},{style},,0,0,0,,{{{tags}}}{text}"


def path(x, y, w, h, r):
    k = r * 0.45
    return (f"m {x+r} {y} l {x+w-r} {y} b {x+w-k} {y} {x+w} {y+k} {x+w} {y+r} l {x+w} {y+h-r} "
            f"b {x+w} {y+h-k} {x+w-k} {y+h} {x+w-r} {y+h} l {x+r} {y+h} b {x+k} {y+h} {x} {y+h-k} {x} {y+h-r} "
            f"l {x} {y+r} b {x} {y+k} {x+k} {y} {x+r} {y}")


def panel(x, y, w, h, r, color, alpha="00", t0=0.0, layer=0, extra="", rise=70):
    """Fläche gleitet von unten herein und blendet auf."""
    return ev(layer, t0, "S", f"\\an7\\move(0,{rise},0,0,0,380)\\fad(300,0)\\bord0\\shad0\\1c{color}\\1a&H{alpha}&{extra}\\p1",
              path(x, y, w, h, r) + "{\\p0}")


def line(x, y, s, size, color=WHT, style="S", an=7, t0=0.0, layer=2, extra="", rise=28):
    """Textzeile steigt leicht auf und blendet ein."""
    return ev(layer, t0, style, f"\\an{an}\\move({x},{y+rise},{x},{y},0,320)\\fad(260,0)\\fs{size}\\1c{color}{extra}", s)


def dot(cx, cy, r, color, t0, glow=False):
    tag = f"\\an7\\pos(0,0)\\bord0\\shad0\\1c{color}\\fscx0\\fscy0\\org({cx},{cy})\\t(0,260,\\fscx100\\fscy100)"
    out = [ev(1, t0, "S", tag + "\\p1", path(cx - r, cy - r, 2 * r, 2 * r, r) + "{\\p0}")]
    if glow:
        out.append(ev(1, t0, "S", tag + "\\blur14\\p1", path(cx - r - 6, cy - r - 6, 2 * r + 12, 2 * r + 12, r + 6) + "{\\p0}"))
    return out


cards = {}

# Satz 2 – Titelkarte
cards["f2"] = ("light", [
    ev(0, 0, "S", "\\an7\\pos(0,0)\\fad(300,0)\\bord0\\shad0\\1c&H000000&\\1a&H70&\\blur40\\p1",
       path(-40, 840, 1160, 330, 0) + "{\\p0}"),
    line(540, 870, "Vorgestellt", 48, GRY, an=8, t0=0.15),
    ev(2, 0.45, "B", f"\\an8\\pos(540,925)\\fs190\\fsp40\\1c{YEL}\\alpha&HFF&\\t(0,260,\\alpha&H00&)\\t(0,520,\\fsp6)",
       "IRON"),
    line(540, 1110, "Guangzhou · November 2025", 40, GRY, an=8, t0=0.9),
])

# Satz 8 – Zeitstrahl, große Schrift, Punkte erscheinen nacheinander, Linie wächst
tl = [panel(70, 260, 940, 960, 40, "&H1A1616&", "08"),
      line(130, 320, "XPENG IRON · ZEITSTRAHL", 46, DGR, t0=0.15, extra="\\fsp2"),
      ev(0, 0.3, "S", "\\an7\\pos(0,0)\\bord0\\shad0\\1c&H5A5555&\\clip(140,500,170,500)\\t(0,1000,\\clip(140,500,170,1010))\\p1",
         path(152, 500, 8, 500, 4) + "{\\p0}")]
rows = [("Nov 2025", "Auf der Bühne aufgeschnitten", False), ("Nov 2026", "Fertigungslinie vorgestellt", False),
        ("2027", "Massenproduktion?", True)]
y, t = 440, 0.3
for d, txt, hi in rows:
    tl += dot(156, y + 48, 24, YEL if hi else "&HEAE8E8&", t, glow=hi)
    tl.append(line(225, y, d, 88, YEL if hi else WHT, style="B", t0=t + 0.05))
    tl.append(line(225, y + 112, txt, 58, WHT if hi else GRY, t0=t + 0.12))
    y += 255
    t += 0.35
cards["f8"] = ("dark", tl)

# Satz 10 – Pressemitteilung, Zeilen erscheinen, gelbe Markierung zieht sich über den Kernsatz
pr = "\\frz1\\fry-3\\org(540,650)"
pe = [panel(70, 280, 940, 790, 30, "&HF2F4F4&", extra=pr),
      line(126, 336, "PRESS RELEASE · NOV 25, 2026", 28, "&H666666&", t0=0.2, extra=pr)]
for i, l in enumerate(["XPENG Achieves New Milestone in", "Humanoid Robotics as IRON Brings",
                       "Human-Centric Intelligence into", "the Mass Production Era"]):
    pe.append(line(126, 396 + i * 60, l, 48, INK, style="B", t0=0.3 + i * 0.07, extra=pr))
body = [("At full capacity, the automated line", False), ("is designed to complete", False),
        ("one IRON every 2.5 minutes.", True), ("Hardware mass production is", False),
        ("planned to begin in January 2027.", False)]
for i, (l, hi) in enumerate(body):
    yy = 672 + i * 66
    if hi:  # erst normal, dann läuft die Markierung von links nach rechts darüber
        pe.append(line(126, yy, l, 46, "&H333333&", t0=0.65, extra=pr))
        pe.append(ev(3, 1.15, "M", f"\\an7\\pos(134,{yy})\\fs46{pr}\\clip(110,0,110,1920)\\t(0,550,\\clip(110,0,1000,1920))", l))
    else:
        pe.append(line(126, yy, l, 46, "&H333333&", t0=0.55 + i * 0.06, extra=pr))
pe.append(ev(4, 1.6, "S", "\\an7\\pos(0,0)\\fad(200,0)\\bord0\\shad0\\1c&H141414&\\1a&H20&\\p1", path(150, 1110, 780, 130, 24) + "{\\p0}"))
pe.append(line(540, 1128, "… alle 2,5 Minuten ein IRON", 50, WHT, style="B", an=8, t0=1.6, layer=5))
pe.append(line(540, 1192, "eigene Übersetzung", 28, GRY, an=8, t0=1.7, layer=5))
pe.append(line(540, 1390, "Quelle: XPENG-Pressemitteilung (GlobeNewswire)", 32, GRY, an=8, t0=0.8))
cards["f10"] = ("dark", pe)

# Satz 11 – Preis zählt hoch
pc = [panel(90, 330, 900, 760, 36, "&H1A1616&", "10"),
      line(540, 392, "PREIS IN CHINA", 40, DGR, an=8, t0=0.2, extra="\\fsp3")]
pc.append(ev(2, 0.3, "B", f"\\an8\\pos(540,470)\\fs150\\1c{YEL}\\alpha&HFF&\\fscx70\\fscy70\\t(0,120,\\alpha&H00&)\\t(0,200,\\fscx106\\fscy106)\\t(200,300,\\fscx100\\fscy100)", "¥300.000+"))
pc.append(line(540, 670, "≈ 41.000 €+", 72, WHT, style="B", an=8, t0=0.6))
pc.append(line(540, 820, "He Xiaopeng, XPENG-Chef", 38, GRY, an=8, t0=0.8))
pc.append(ev(3, 3.5, "B", f"\\an8\\pos(540,930)\\fs62\\1c{YEL}\\alpha&HFF&\\fscx80\\fscy80\\t(0,140,\\alpha&H00&)\\t(0,200,\\fscx104\\fscy104)\\t(200,300,\\fscx100\\fscy100)", "ERSTER JOB: XPENG-LÄDEN"))
pc.append(line(540, 1150, "Quelle: CEO-Interview, Dez. 2026 (Electrek, Car News China)", 30, DGR, an=8, t0=0.9))
cards["f11"] = ("dark", pc)

for k, (bg, evs) in [(k, v) for k, v in cards.items() if len(sys.argv) < 4 or k in sys.argv[3].split(",")]:
    a = C / f"{k}_anim.ass"
    a.write_text(HEAD + "\n".join(evs) + "\n", encoding="utf-8")
    look = ("eq=brightness=-0.03:saturation=0.9" if bg == "light"
            else "boxblur=22:2,eq=brightness=-0.30:saturation=0.85")
    # bewegter Hintergrund: passende 3D-Szene, verlangsamt und unscharf, Grafik liegt scharf darüber
    src = {"f2": "s3.mp4", "f8": "s3.mp4", "f10": "s9.mp4", "f11": "s9.mp4"}[k]
    vf = (f"setpts=PTS/0.6,fps=30,scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
          f"{look},ass={a}:fontsdir={F},format=yuv420p")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-stream_loop", "-1", "-i", str(D / src),
                    "-t", "8.5", "-an", "-vf", vf, "-c:v", "libx264", "-crf", "18", "-preset", "medium",
                    str(C / f"{k}_anim.mp4")], check=True)
    for t in (0.3, 0.8, 1.6):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", str(C / f"{k}_anim.mp4"), "-frames:v", "1",
                        "-vf", "scale=240:-1", str(C / f"{k}_a{t}.jpg")], check=True)
    print("ok", k)
