"""🤖 3D-Moderator aus Blender: ein eigener Roboter mit LED-Gesicht, einmal vorgerendert, in jedem Short wiederverwendet.

Ablauf
  1. bake(): Blender rendert eine nahtlose Bewegungsschleife (6 s) in hoher Qualität – Mund geschlossen als ganzes
     Bild, die übrigen Mundstufen nur als kleiner Ausschnitt um den LED-Mund. Danach wird entrauscht und die
     Schleife als Video gespeichert (einmalig, je nach Server einige Stunden; läuft im Hintergrund, setzt nach
     Abbruch fort).
  2. render_base(): pro Short wird die Schleife über die ganze Tonspur gelegt; in jedem Bild wird der Mund-Ausschnitt
     passend zur Lautstärke der Stimme eingesetzt (weich überblendet) und die LEDs bekommen ihr Leuchten.
     Ergebnis ist ein Moderator-Video wie bei den Bewegungs-Clips (motion.py) – der Rest der Pipeline bleibt gleich.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import threading
import time
from pathlib import Path

import cv2
import numpy as np

W, H, FPS = 1080, 1920, 30
APP_DIR = Path(__file__).resolve().parent.parent
SCENE = APP_DIR / "deploy" / "robot3d_scene.py"
LEVELS = (0.0, 0.25, 0.5, 0.75, 1.0)   # wie studio.MOUTH_LEVELS
SECONDS = 6.0
BATCH = 6                               # Bilder pro Blender-Aufruf (Fortschritt + Fortsetzen nach Abbruch)

LED = {"cyan": (0.15, 0.85, 1.0), "gelb": (1.0, 0.78, 0.05), "grün": (0.2, 1.0, 0.45), "pink": (1.0, 0.3, 0.8),
       "weiß": (0.9, 0.95, 1.0)}
BODY = {"weiß": (0.86, 0.88, 0.92), "graphit": (0.10, 0.11, 0.13), "silber": (0.55, 0.57, 0.6),
        "blau": (0.08, 0.2, 0.55)}
QUALITY = {"hoch": 96, "mittel": 64, "schnell": 32}


def blender():
    return shutil.which("blender")


def home(cfg, slot=1) -> Path:
    from .studio import sdir
    d = sdir(cfg) / f"robot3d_{slot}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def look(cfg, slot=1):
    a = cfg.get("animated") or {}
    lk = a.get(f"robot3d_look{slot}") or {}
    return {"led": lk.get("led") if lk.get("led") in LED else ("cyan" if slot == 1 else "pink"),
            "body": lk.get("body") if lk.get("body") in BODY else ("weiß" if slot == 1 else "graphit"),
            "quality": lk.get("quality") if lk.get("quality") in QUALITY else "hoch"}


def _scene_look(lk):
    led = LED[lk["led"]]
    acc = (1.0, 0.80, 0.0) if lk["led"] != "gelb" else (0.15, 0.85, 1.0)
    return {"led": led, "body": BODY[lk["body"]], "accent": acc}


def _meta(cfg, slot):
    p = home(cfg, slot) / "meta.json"
    try:
        return json.loads(p.read_text())
    except Exception:  # noqa: BLE001
        return None


def status(cfg, slot=1):
    d = home(cfg, slot)
    m = _meta(cfg, slot) or {}
    n = int(SECONDS * FPS)
    raw = d / "raw"
    done = len(list(raw.glob("f*_m0.png"))) if raw.exists() else 0
    on = bool((cfg.get("animated") or {}).get(f"robot3d{slot}"))
    ready = bool(m.get("done")) and (d / "base.mp4").exists()
    running = bake_running() and _BAKE.get("dir") == str(d)
    return {"blender": bool(blender()), "ready": ready, "running": running, "log": log_tail(cfg, slot), "active": on and ready, "on": on, "done": done, "total": n,
            "look": look(cfg, slot), "baked_look": m.get("look"), "preview": (d / "preview.jpg").exists(),
            "took_h": round(m.get("took", 0) / 3600, 1) if m.get("took") else None}


def active(cfg, slot=1):
    return status(cfg, slot)["active"]


# ------------------------------------------------------------------ Blender
class Stopped(Exception):
    pass


_BAKE = {"thread": None, "proc": None, "stop": False, "slot": None, "dir": None}


def _run(args, log=print, timeout=None, nice=False):
    if not blender():
        raise RuntimeError("Blender ist nicht installiert – im Reiter „Avatar“ auf „Blender installieren“ tippen.")
    cmd = [blender(), "-b", "--factory-startup", "-noaudio", "-P", str(SCENE), "--", json.dumps(args)]
    if nice and shutil.which("nice"):
        cmd = ["nice", "-n", "19", *cmd]  # Shorts-Produktion hat Vorrang
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if nice:
        _BAKE["proc"] = p
    try:
        out, err_ = p.communicate(timeout=timeout)
    finally:
        _BAKE["proc"] = None if nice else _BAKE["proc"]
    if _BAKE["stop"] and nice:
        raise Stopped()
    if p.returncode != 0:
        err = [x for x in (out + err_).splitlines() if "Error" in x and "OpenImageDenoise" not in x]
        raise RuntimeError("Blender: " + (" | ".join(err[-3:]) or (err_ or out)[-300:]))
    return out


def install(log=print):
    """Blender über apt installieren (braucht sudo ohne Passwort – wie bei der Erstinstallation)."""
    if blender():
        log("✓ Blender ist schon installiert.")
        return True
    log("📦 Installiere Blender (einmalig, ca. 300 MB) …")
    p = subprocess.run("sudo -n apt-get update -qq && sudo -n env DEBIAN_FRONTEND=noninteractive "
                       "apt-get install -y -qq blender", shell=True,
                       capture_output=True, text=True, timeout=3600)
    if p.returncode != 0 or not blender():
        log("❌ Automatische Installation nicht möglich. Bitte einmal im Server-Terminal ausführen:\n"
            "   sudo apt-get install -y blender\n" + (p.stderr or "")[-300:])
        return False
    log("✓ Blender installiert: " + subprocess.run([blender(), "--version"], capture_output=True,
                                                   text=True).stdout.splitlines()[0])
    return True


def preview(cfg, slot=1, log=print):
    """Schnelles Vorschaubild (halbe Auflösung, ~10–40 s) mit den gewählten Farben, Mund halb offen."""
    d = home(cfg, slot)
    tmp = d / "preview_tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    t0 = time.time()
    _run({"out": str(tmp), "frames": [0, 1], "levels": [0.5], "samples": 32, "samples_nodenoise": 64, "scale": 0.5,
          "look": _scene_look(look(cfg, slot)), "seconds": SECONDS})
    img = cv2.imread(str(tmp / "f0000_m0.png"))
    img = glow(_denoise(img))
    cv2.imwrite(str(d / "preview.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 92])
    shutil.rmtree(tmp, ignore_errors=True)
    log(f"✓ Vorschau fertig ({time.time() - t0:.0f} s).")
    return d / "preview.jpg"


def _rect_px(rect, w=W, h=H):
    """Bildausschnitt so runden, wie Blender den Render-Rahmen rundet (x von links, y von unten)."""
    x0, y0, x1, y1 = rect
    bx0, bx1 = int(x0 / W * w), int(x1 / W * w)
    by0, by1 = int((1 - y1 / H) * h), int((1 - y0 / H) * h)
    return bx0, h - by1, bx1 - bx0, by1 - by0


def _denoise(img, strong=True):
    return cv2.fastNlMeansDenoisingColored(img, None, 4 if strong else 3, 4, 5, 15)


def bake(cfg, slot=1, log=print):
    """Die Schleife in voller Qualität rendern (setzt nach Abbruch fort) und für die Shorts vorbereiten."""
    d = home(cfg, slot)
    lk = look(cfg, slot)
    raw = d / "raw"
    sig = json.dumps(lk, sort_keys=True)
    if (d / "raw_look.json").exists() and (d / "raw_look.json").read_text() != sig:
        shutil.rmtree(raw, ignore_errors=True)  # andere Farben → neu rendern
    raw.mkdir(exist_ok=True)
    (d / "raw_look.json").write_text(sig)
    n = int(SECONDS * FPS)
    samples = QUALITY[lk["quality"]]
    t0, done0 = time.time(), len(list(raw.glob("f*_m0.png")))
    log(f"🤖 3D-Moderator {slot}: {n} Bilder × {len(LEVELS)} Mundstellungen, Qualität „{lk['quality']}“ "
        f"({samples} Samples). Bereits fertig: {done0}.")
    for i in range(0, n, BATCH):
        j = min(n, i + BATCH)
        if all((raw / f"f{f:04d}_m{k}.png").exists() for f in range(i, j) for k in range(len(LEVELS))) and \
                (raw / f"meta_{i:04d}.json").exists():
            continue
        if _BAKE["stop"]:
            raise Stopped()
        _run({"out": str(raw), "frames": [i, j], "levels": list(LEVELS), "samples": samples,
              "samples_nodenoise": samples, "scale": 1.0, "look": _scene_look(lk), "seconds": SECONDS,
              "skip_existing": True, "meta": str(raw / f"meta_{i:04d}.json")}, nice=True)
        k = len(list(raw.glob("f*_m0.png")))
        el = time.time() - t0
        per = el / max(1, k - done0)
        log(f"   🎞 {k}/{n} Bilder · noch ca. {(n - k) * per / 3600:.1f} h")
    log("   🧹 Entrauschen und Schleife speichern …")
    frames = {}
    for p in sorted(raw.glob("meta_*.json")):
        frames.update(json.loads(p.read_text())["frames"])
    mdir = d / "mouth_new"
    shutil.rmtree(mdir, ignore_errors=True)
    mdir.mkdir()
    tmp = d / "base_tmp.mp4"
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "slow", "-crf", "12",
                            "-pix_fmt", "yuv420p", str(tmp)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    info = {}
    for f in range(n):
        fr = cv2.imread(str(raw / f"f{f:04d}_m0.png"))
        if fr is None or fr.shape[:2] != (H, W):
            raise RuntimeError(f"Bild {f} fehlt oder hat falsche Größe")
        base = _denoise(fr)
        enc.stdin.write(base.tobytes())
        x, y, w, h = _rect_px(frames[str(f)]["mouth"])
        for k in range(1, len(LEVELS)):
            pt = cv2.imread(str(raw / f"f{f:04d}_m{k}.png"))
            if pt is None:
                raise RuntimeError(f"Mund-Ausschnitt {f}/{k} fehlt")
            if pt.shape[:2] != (h, w):
                pt = cv2.resize(pt, (w, h), interpolation=cv2.INTER_AREA)
            cv2.imwrite(str(mdir / f"f{f:04d}_m{k}.png"), _denoise(pt))
        hb = frames[str(f)]["head"]
        info[f] = {"mouth": [x, y, w, h], "head": [int(v) for v in hb]}
        if f == 0:
            cv2.imwrite(str(d / "frame0.png"), glow(base))
    enc.stdin.close()
    if enc.wait() != 0:
        raise RuntimeError("Video der Schleife fehlgeschlagen: " + enc.stderr.read().decode(errors="ignore")[-300:])
    shutil.rmtree(d / "mouth", ignore_errors=True)
    mdir.rename(d / "mouth")
    tmp.replace(d / "base.mp4")
    (d / "meta.json").write_text(json.dumps({"done": True, "n": n, "fps": FPS, "levels": list(LEVELS),
                                             "frames": info, "look": lk, "took": time.time() - t0}))
    for p in raw.glob("f*_m0.png"):  # große Vollbilder nicht mehr nötig (Video + Ausschnitte reichen)
        p.unlink()
    log(f"✓ 3D-Moderator {slot} fertig ({(time.time() - t0) / 3600:.1f} h).")
    return d / "base.mp4"


def bake_running():
    t = _BAKE["thread"]
    return bool(t and t.is_alive())


def start_bake(cfg, slot=1, scope=None):
    """Rendern im Hintergrund (eigener Thread, niedrige Priorität) – blockiert die Shorts-Jobs nicht.
    Merkt sich den Auftrag (want.json), damit es nach einem Neustart der App weitergeht."""
    if bake_running():
        return False
    d = home(cfg, slot)
    (d / "want.json").write_text(json.dumps({"scope": scope, "slot": slot}))
    _BAKE.update(stop=False, slot=slot, dir=str(d))

    def run():
        with open(d / "bake.log", "a") as fh:
            def log(m):
                fh.write(time.strftime("%d.%m. %H:%M ") + m + "\n")
                fh.flush()
            try:
                bake(cfg, slot, log)
                (d / "want.json").unlink(missing_ok=True)
            except Stopped:
                log("⏹ Angehalten – „Rendern“ setzt später an derselben Stelle fort.")
            except Exception as ex:  # noqa: BLE001
                log("❌ " + str(ex)[:400])
                (d / "want.json").unlink(missing_ok=True)
    t = threading.Thread(target=run, daemon=True, name=f"robot3d{slot}")
    _BAKE["thread"] = t
    t.start()
    return True


def stop_bake():
    _BAKE["stop"] = True
    p = _BAKE.get("proc")
    if p and p.poll() is None:
        p.terminate()
    if _BAKE.get("dir"):
        Path(_BAKE["dir"], "want.json").unlink(missing_ok=True)


def wanted(cfg, slot):
    p = home(cfg, slot) / "want.json"
    try:
        return json.loads(p.read_text()) if p.exists() else None
    except Exception:  # noqa: BLE001
        return None


def log_tail(cfg, slot, n=4):
    p = home(cfg, slot) / "bake.log"
    return p.read_text().splitlines()[-n:] if p.exists() else []


# ------------------------------------------------------------------ pro Short
def glow(fr, strength=1.0):
    """LED-Leuchten: nur helle UND farbige Stellen (LEDs, Neon) weich überstrahlen – das weiße Gehäuse nicht.
    Auf ¼ Größe gerechnet → schnell."""
    small = cv2.resize(fr, (fr.shape[1] // 4, fr.shape[0] // 4), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV).astype(np.float32)
    w = np.clip((hsv[..., 2] - 140) / 90, 0, 1) * np.clip((hsv[..., 1] - 50) / 90, 0, 1)
    hot = small.astype(np.float32) * w[..., None]
    g = cv2.GaussianBlur(hot, (0, 0), 3) * 0.55 + cv2.GaussianBlur(hot, (0, 0), 10) * 0.7
    up = cv2.resize(g, (fr.shape[1], fr.shape[0]), interpolation=cv2.INTER_LINEAR)
    return np.clip(fr.astype(np.float32) + up * strength, 0, 255).astype(np.uint8)


def _feather(w, h, edge=14):
    m = np.ones((h, w), np.float32)
    e = max(2, min(edge, w // 4, h // 4))
    ramp = np.linspace(0, 1, e, dtype=np.float32)
    m[:e] *= ramp[:, None]
    m[-e:] *= ramp[::-1][:, None]
    m[:, :e] *= ramp[None, :]
    m[:, -e:] *= ramp[::-1][None, :]
    return m[..., None]


def render_base(cfg, slot, audio: Path, spans, out: Path, fps=FPS, log=print):
    """Moderator-Video über die ganze Tonspur: Schleife + Mund passend zur Stimme. Rückgabe (Pfad, Kopfrahmen)."""
    from .highlights import load_audio
    from .studio import mouth_timeline
    d = home(cfg, slot)
    meta = _meta(cfg, slot)
    if not meta or not (d / "base.mp4").exists():
        raise RuntimeError("3D-Moderator noch nicht gerendert")
    secs = len(load_audio(audio, 16000)) / 16000
    total = max(1, int(np.ceil(secs * fps)))
    steps = np.zeros(total, int)
    st = mouth_timeline(audio, spans, fps)[:total]
    steps[:len(st)] = st
    n, info = meta["n"], meta["frames"]
    cache, masks = {}, {}
    out.parent.mkdir(parents=True, exist_ok=True)
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                            "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
                            "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    cap = None
    try:
        for i in range(total):
            f = i % n
            if f == 0:
                if cap is not None:
                    cap.release()
                cap = cv2.VideoCapture(str(d / "base.mp4"))
            ok, fr = cap.read()
            if not ok:
                raise RuntimeError("Schleifen-Video unvollständig")
            lv = int(steps[i])
            if lv > 0:
                x, y, w, h = info[str(f)]["mouth"]
                key = (f, lv)
                if key not in cache:
                    cache[key] = cv2.imread(str(d / "mouth" / f"f{f:04d}_m{lv}.png")).astype(np.float32)
                pt = cache[key]
                if (w, h) not in masks:
                    masks[(w, h)] = _feather(w, h)
                m = masks[(w, h)]
                roi = fr[y:y + h, x:x + w].astype(np.float32)
                fr[y:y + h, x:x + w] = (pt * m + roi * (1 - m)).astype(np.uint8)
            enc.stdin.write(glow(fr).tobytes())
        enc.stdin.close()
    except BrokenPipeError:
        pass
    finally:
        if cap is not None:
            cap.release()
    err = enc.stderr.read().decode(errors="ignore")
    if enc.wait() != 0:
        raise RuntimeError("3D-Moderator-Video fehlgeschlagen: " + err[-300:])
    med = np.median(np.array([v["head"] for v in info.values()]), axis=0).astype(int).tolist()
    return out, med
