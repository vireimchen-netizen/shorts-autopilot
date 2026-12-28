#!/usr/bin/env python3
"""Story-Short fertig machen – ein Aufruf statt vieler Einzelbefehle (keine Kosten).

Schritte: agent story-cut → Einblendungen (ASS) einbrennen → Startbild 0,4 s davor → Lautheit −14 LUFS (2 Durchgänge)
→ Sprung-Prüfung → Prüfbilder für den Prüfer-Subagenten.

Aufruf im App-Ordner:
  python3 .claude/skills/story-short/scripts/nachbearbeitung.py --cut data/agent/stories/ID/cut.json \
      [--ass data/agent/stories/ID/cta.ass] [--cover data/agent/stories/ID/cover.png] [--out …/final_full.mp4] \
      [--pruefbilder /tmp/…] [--ohne-cut]
Exit: 0 = ok, 2 = Sprung-Warnungen (beheben!), 1 = Fehler.

ASS-Vorlage: Zeiten dürfen Platzhalter aus den Satzgrenzen enthalten, die das Skript einsetzt:
  {{S8+0.3}} = Beginn Satz 8 (0-basiert) plus 0,3 s · {{S9-0.14}} · {{END}} = Videoende − 0,05 s
  Beispiel: Dialogue: 3,{{S8+0.3}},{{S9-0.14}},Brand,,0,0,0,,{\\pos(540,1000)}JAN 2027
  (Zeiten gelten fürs Video OHNE Startbild – das Skript verschiebt nichts, story-cut-Zeiten passen direkt.)
"""
import argparse, json, os, re, subprocess, sys
from pathlib import Path

APP = Path(os.environ.get("SHORTS_APP") or Path(__file__).resolve().parents[4])  # App-Ordner (Skript liegt in .claude/skills/story-short/scripts/)
FONTS = APP / "shorts" / "assets" / "fonts"
VORSPANN = 0.4


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, text=True, capture_output=True, stdin=subprocess.DEVNULL, **kw)


def dauer(f):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)]).stdout)


def ts(x):
    x = max(0.0, x)
    return f"{int(x // 3600)}:{int(x % 3600 // 60):02d}:{x % 60:05.2f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cut", required=True)
    ap.add_argument("--ass")
    ap.add_argument("--cover")
    ap.add_argument("--out")
    ap.add_argument("--pruefbilder")
    ap.add_argument("--ohne-cut", action="store_true", help="story-cut überspringen (Spans aus letzter Ausgabe)")
    a = ap.parse_args()
    cut = Path(a.cut).resolve()
    base = cut.parent
    plan = json.loads(cut.read_text(encoding="utf-8"))
    roh = (base / plan["out"]).resolve()
    out = Path(a.out).resolve() if a.out else roh.with_name(roh.stem + "_full.mp4")
    spanfile = out.with_suffix(".spans.json")
    py = str(APP / ".venv/bin/python") if (APP / ".venv/bin/python").exists() else "python3"

    # 1. Schnitt
    if a.ohne_cut and spanfile.exists():
        info = json.loads(spanfile.read_text())
    else:
        r = subprocess.run([py, "main.py", "agent", "story-cut", "--file", str(cut)], text=True, capture_output=True,
                           cwd=APP, stdin=subprocess.DEVNULL)
        txt = r.stdout
        if r.returncode or "{" not in txt:
            sys.exit("story-cut fehlgeschlagen:\n" + r.stderr[-1500:] + txt[-800:])
        info = json.loads(txt[txt.index("{"):])
        spanfile.write_text(json.dumps(info))
    sp, tot = info["spans"], info["seconds"]
    print(f"Schnitt ok: {tot} s, {len(sp)} Sätze")

    # 2. Einblendungen
    cur = roh
    if a.ass:
        src = Path(a.ass).read_text(encoding="utf-8")

        def ersetze(m):
            k = m.group(1)
            if k == "END":
                return ts(tot - 0.05)
            mm = re.fullmatch(r"S(\d+)([+-]\d+(?:\.\d+)?)?", k)
            if not mm:
                sys.exit(f"Unbekannter Platzhalter {{{{{k}}}}}")
            i = int(mm.group(1))
            return ts((sp[i] if i < len(sp) else tot) + float(mm.group(2) or 0))
        fertig = re.sub(r"\{\{([A-Z0-9.+-]+)\}\}", ersetze, src)
        if "{{" in fertig:
            sys.exit("Platzhalter nicht ersetzt (Schreibweise {{S8+0.3}} / {{END}}): "
                     + fertig[fertig.index("{{"):fertig.index("{{") + 20])
        assf = out.with_suffix(".ass")
        assf.write_text(fertig, encoding="utf-8")
        cur2 = out.with_name(out.stem + "_cta.mp4")
        run(["ffmpeg", "-v", "error", "-y", "-i", str(cur), "-vf", f"ass={assf}:fontsdir={FONTS}",
             "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-c:a", "copy", str(cur2)])
        cur = cur2

    # 3. Startbild davor
    vors = 0.0
    if a.cover:
        vors = VORSPANN
        cur2 = out.with_name(out.stem + "_pre.mp4")
        run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-t", str(VORSPANN), "-framerate", "30", "-i", a.cover,
             "-i", str(cur), "-filter_complex",
             "[0:v]scale=1080:1920,format=yuv420p,setsar=1,fps=30[c];[1:v]fps=30,setsar=1,format=yuv420p[m];"
             f"[c][m]concat=n=2:v=1:a=0[v];[1:a]adelay={int(VORSPANN * 1000)}:all=1[a]",
             "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-crf", "18", "-preset", "medium",
             "-c:a", "aac", "-b:a", "192k", str(cur2)])
        cur = cur2

    # 4. Lautheit −14 LUFS, zwei Durchgänge
    r = subprocess.run(["ffmpeg", "-i", str(cur), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
                        "-f", "null", "-"], text=True, capture_output=True, stdin=subprocess.DEVNULL)
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    ln = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
          f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    run(["ffmpeg", "-v", "error", "-y", "-i", str(cur), "-c:v", "copy", "-af", ln + ",aresample=48000",
         "-c:a", "aac", "-b:a", "192k", str(out)])
    r = subprocess.run(["ffmpeg", "-i", str(out), "-af", "ebur128", "-f", "null", "-"], text=True, capture_output=True,
                       stdin=subprocess.DEVNULL)
    lufs = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    print(f"Fertig: {out}  ({dauer(out):.1f} s, {lufs[-1] if lufs else '?'} LUFS)")

    # 5. Sprung-Prüfung
    fehler = []
    sents = plan["sentences"]
    for i, s in enumerate(sents):
        lang = (sp[i + 1] if i + 1 < len(sp) else tot) - sp[i]
        clip = s.get("clip")
        if clip and not str(clip).startswith("http"):
            cf = (base / clip)
            if cf.exists():
                verf = dauer(cf) - float(s.get("clip_start") or 0)
                if verf + 0.05 < lang:
                    fehler.append(f"Satz {i}: Clip {clip} reicht {verf:.2f} s, Satz braucht {lang:.2f} s "
                                  "→ Clip läuft in Schleife/springt. Länger rendern (setpts/tpad) oder clip_start senken.")
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-vf",
                        "select='gt(scene,0.12)',metadata=print:file=-", "-an", "-f", "null", "-"],
                       text=True, capture_output=True, stdin=subprocess.DEVNULL)
    cuts = [float(x) for x in re.findall(r"pts_time:([\d.]+)", r.stdout)]
    grenzen = [vors] + [x + vors for x in sp[1:]]
    for c in cuts:
        if not any(abs(c - g) < 0.12 for g in grenzen):
            fehler.append(f"Unerwarteter Bildwechsel bei {c:.2f} s (keine Satzgrenze) → dichte Bilder ansehen: "
                          "Sprung, Schleife, Zoom-Wechsel – oder nur Text, der verschwindet?")
    print("Sprung-Prüfung:", "ok" if not fehler else "")
    for f in fehler:
        print("  ⚠", f)

    # 6. Prüfbilder
    pb = Path(a.pruefbilder) if a.pruefbilder else out.parent / "pruefbilder"
    pb.mkdir(parents=True, exist_ok=True)
    run(["ffmpeg", "-v", "error", "-y", "-i", str(out), "-vf", "fps=1/1.2,scale=216:-1,tile=10x5",
         "-frames:v", "1", str(pb / "bogen.jpg")])
    run(["ffmpeg", "-v", "error", "-y", "-ss", "0", "-t", "2.5", "-i", str(out), "-vf", "fps=4,scale=216:-1,tile=10x1",
         "-frames:v", "1", str(pb / "start.jpg")])
    run(["ffmpeg", "-v", "error", "-y", "-sseof", "-1.6", "-i", str(out), "-vf", "fps=8,scale=135:-1,tile=13x1",
         "-frames:v", "1", str(pb / "ende.jpg")])
    for n, g in enumerate(grenzen[1:], 1):
        run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0, g - 0.5):.2f}", "-t", "1", "-i", str(out),
             "-vf", "fps=8,scale=135:-1,tile=8x1", "-frames:v", "1", str(pb / f"grenze_{n:02d}.jpg")])
    print(f"Prüfbilder: {pb} (bogen.jpg alle 1,2 s, start.jpg, ende.jpg, grenze_NN.jpg je Satzgrenze)")
    sys.exit(2 if fehler else 0)  # 2 = Sprung-Warnungen, 1 = Fehler


if __name__ == "__main__":
    main()
