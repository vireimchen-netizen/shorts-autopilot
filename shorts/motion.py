"""🎬 Bewegungs-Clips: echte Gestik und Mimik für die Moderatoren.

Pro Moderator lädt man einmalig ein paar kurze Videos hoch (z. B. mit Higgsfield/Kling aus dem Moderator-Bild
erzeugt: Roboter gestikuliert, nickt, schaut in die Kamera – ohne Ton). Die App
  1. bringt sie auf 1080×1920 / 30 fps und legt eine rückwärts laufende Kopie an (nahtlose Schleifen),
  2. verfolgt das Gesicht in jedem Bild (YuNet, OpenCV),
  3. setzt sie in jedem Short zu einer durchgehenden Bewegung zusammen (vorwärts → rückwärts → nächster Clip …)
  4. und legt darauf die KI-Lippen passend zur Stimme (Wav2Lip).
Tipp: alle Clips aus DEMSELBEN Startbild erzeugen – dann sind die Übergänge unsichtbar.
"""
from __future__ import annotations

import json
import random
import subprocess
import time
from pathlib import Path

import cv2
import numpy as np

from . import config as C

W, H, FPS = 1080, 1920, 30
MAX_SECONDS = 12
YUNET = "face_detection_yunet_2023mar.onnx"
YUNET_URL = ("https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/" + YUNET)
PROMPT = ("The robot presenter talks to the camera like a YouTuber: natural hand gestures, small head nods and tilts, "
          "blinking, lively facial expression, lips closed, static camera, same studio background, 9:16")


def mdir(cfg, slot) -> Path:
    d = C.work_dir(cfg) / "studio" / "motion" / f"host{slot}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def clips(cfg, slot):
    """Fertig verarbeitete Clips eines Moderators (mit Gesichtsdaten)."""
    d = C.work_dir(cfg) / "studio" / "motion" / f"host{slot}"
    if not d.exists():
        return []
    return [p for p in sorted(d.glob("clip_*.mp4")) if not p.stem.endswith("_rev") and p.with_suffix(".json").exists()]


def remove(cfg, slot, name):
    d = mdir(cfg, slot)
    stem = Path(name).stem
    for p in (d / f"{stem}.mp4", d / f"{stem}_rev.mp4", d / f"{stem}.json", d / f"{stem}.jpg"):
        p.unlink(missing_ok=True)


# ---------------------------------------------------------------- Gesichtsverfolgung
_det = None


def _detector(cfg):
    global _det
    if _det is None:
        p = C.work_dir(cfg) / "models" / YUNET
        if not p.exists() or p.stat().st_size < 100_000:
            import requests
            p.parent.mkdir(parents=True, exist_ok=True)
            r = requests.get(YUNET_URL, timeout=60)
            r.raise_for_status()
            p.write_bytes(r.content)
        _det = cv2.FaceDetectorYN.create(str(p), "", (W // 2, H // 2), 0.6)
    return _det


def detect_box(cfg, frame):
    """Gesichtsrahmen (Stirn bis Kinn, für Wav2Lip) im Bild – oder None."""
    det = _detector(cfg)
    small = cv2.resize(frame, (frame.shape[1] // 2, frame.shape[0] // 2), interpolation=cv2.INTER_AREA)
    det.setInputSize((small.shape[1], small.shape[0]))
    _, faces = det.detect(small)
    if faces is None or not len(faces):
        return None
    f = max(faces, key=lambda r: r[2] * r[3]) * 2
    x, y, w, h = f[:4]
    return [float(x), float(y), float(x + w), float(y + h * 1.08)]  # etwas Kinn dazu


def landmarks(cfg, frame):
    """5 Gesichtspunkte (Augen, Nase, Mundwinkel) in Pixeln – oder None."""
    det = _detector(cfg)
    small = cv2.resize(frame, (frame.shape[1] // 2, frame.shape[0] // 2), interpolation=cv2.INTER_AREA)
    det.setInputSize((small.shape[1], small.shape[0]))
    _, faces = det.detect(small)
    if faces is None or not len(faces):
        return None
    f = max(faces, key=lambda r: r[2] * r[3])
    return (np.array(f[4:14], np.float32).reshape(5, 2) * 2).tolist()


def _smooth(boxes):
    """Lücken füllen (Interpolation) und Zittern glätten."""
    n = len(boxes)
    idx = [i for i, b in enumerate(boxes) if b is not None]
    if not idx:
        return None
    arr = np.array([boxes[i] for i in idx], np.float64)
    full = np.stack([np.interp(np.arange(n), idx, arr[:, k]) for k in range(4)], axis=1)
    k = 5
    pad = np.pad(full, ((k // 2, k // 2), (0, 0)), mode="edge")
    sm = np.stack([np.convolve(pad[:, j], np.ones(k) / k, mode="valid") for j in range(4)], axis=1)
    return sm.round(1).tolist()


def track(cfg, path: Path):
    cap = cv2.VideoCapture(str(path))
    boxes = []
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        boxes.append(detect_box(cfg, fr))
    cap.release()
    found = sum(b is not None for b in boxes)
    return boxes, found


# ---------------------------------------------------------------- Clip hinzufügen
def add_clip(cfg, slot, src: Path, log=print):
    """Video normalisieren (1080×1920, 30 fps, ohne Ton, max. 12 s), Rückwärts-Kopie + Gesichtsdaten anlegen."""
    d = mdir(cfg, slot)
    stem = f"clip_{time.strftime('%Y%m%d-%H%M%S')}_{random.randint(100, 999)}"
    out, rev = d / f"{stem}.mp4", d / f"{stem}_rev.mp4"
    vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},setsar=1"
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-t", str(MAX_SECONDS), "-vf", vf, "-an",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", str(out)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("Video konnte nicht gelesen werden: " + r.stderr.strip()[-200:])
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(out), "-vf", "reverse", "-an", "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", str(rev)], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "0.5", "-i", str(out), "-frames:v", "1", "-vf", "scale=270:-2",
                    str(d / f"{stem}.jpg")], capture_output=True)
    log(f"   Gesicht wird verfolgt ({src.name}) …")
    boxes, found = track(cfg, out)
    if not boxes or found < 0.5 * len(boxes):
        remove(cfg, slot, out.name)
        raise RuntimeError(f"{src.name}: In zu wenigen Bildern ein Gesicht erkannt ({found}/{len(boxes)}) – "
                           "der Moderator sollte frontal in die Kamera schauen.")
    out.with_suffix(".json").write_text(json.dumps({"n": len(boxes), "boxes": _smooth(boxes), "src": src.name}))
    return out


# ---------------------------------------------------------------- Durchgehende Bewegung + Lippen
def _sequence(cfg, slot, n):
    """(Datei, Gesichtsrahmen je Bild) – Clips vorwärts/rückwärts aneinandergereiht, bis n Bilder erreicht sind."""
    cs = clips(cfg, slot)
    if not cs:
        return []
    order = cs[:]
    random.shuffle(order)
    seq, total, i = [], 0, 0
    while total < n:
        c = order[i % len(order)]
        meta = json.loads(c.with_suffix(".json").read_text())
        bx = meta["boxes"]
        for path, b in ((c, bx), (c.with_name(c.stem + "_rev.mp4"), bx[::-1])):
            if total >= n:
                break
            take = min(len(b), n - total)
            seq.append((path, b[:take]))
            total += take
        i += 1
    return seq


def render_base(cfg, slot, audio: Path, spans, out: Path, fps=FPS, lips=True, sharp_spans=None, log=print):
    """Moderator-Video über die ganze Tonspur (1080×1920) mit KI-Lippen in seinen Sprech-Abschnitten.
    Rückgabe: (Pfad, typischer Gesichtsrahmen [x0,y0,x1,y1])."""
    from . import lipsync
    from .highlights import load_audio
    wav = load_audio(audio, lipsync.SR)
    n = max(1, int(np.ceil(len(wav) / lipsync.SR * fps)))
    seq = _sequence(cfg, slot, n)
    if not seq:
        raise RuntimeError("Keine Bewegungs-Clips")
    on = lipsync.talk_mask(n, fps, spans)
    sharp = None
    if lips and sharp_spans and (cfg.get("animated") or {}).get("lip_enhance", True):
        sharp = on & lipsync.talk_mask(n, fps, sharp_spans)
        if sharp.any():
            try:
                lipsync._enh_session(cfg)
                log(f"   ✨ Mund-Nachschärfung für {int(sharp.sum())} Bilder (je nach Server 1–4 s pro Bild, "
                    "Fortschritt folgt) …")
            except Exception as ex:  # noqa: BLE001
                log(f"   ⚠ Nachschärfung nicht verfügbar: {str(ex)[:120]}")
                sharp = None
    mels = lipsync.mel_chunks(wav, n, fps) if lips else None
    state = {}
    if lips and lip_engine(cfg) == "edtalk":
        try:
            lipsync._ed_session(cfg, log)
            log(f"   👄 EDTalk-Lippen für {int(on.sum())} Bilder (ca. {on.sum() * 0.8 / 60:.0f} Min.) …")
        except Exception as ex:  # noqa: BLE001
            log(f"   ⚠ EDTalk nicht verfügbar ({str(ex)[:100]}) – nutze Wav2Lip")
            state["ed_failed"] = True
    if lips:
        lipsync._session(cfg)  # Wav2Lip als Rückfall vorab laden (Download beim ersten Mal)
    all_boxes = []
    out.parent.mkdir(parents=True, exist_ok=True)
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                            "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                            "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    fi = 0
    try:
        for path, boxes in seq:
            cap = cv2.VideoCapture(str(path))
            buf = []
            for b in boxes:
                ok, fr = cap.read()
                if not ok:
                    fr = buf[-1][0].copy() if buf else np.zeros((H, W, 3), np.uint8)
                box = [int(max(0, b[0])), int(max(0, b[1])), int(min(W, b[2])), int(min(H, b[3]))]
                buf.append((fr, box, fi))
                all_boxes.append(box)
                fi += 1
                if len(buf) == 32:
                    _flush(cfg, buf, on, mels, enc, lips, sharp, state)
                    buf = []
            if buf:
                _flush(cfg, buf, on, mels, enc, lips, sharp, state)
            cap.release()
        enc.stdin.close()
    except BrokenPipeError:
        pass
    err = enc.stderr.read().decode(errors="ignore")
    if enc.wait() != 0:
        raise RuntimeError("Moderator-Video fehlgeschlagen: " + err[-300:])
    med = np.median(np.array(all_boxes), axis=0).astype(int).tolist()
    return out, med


def _progress(state, sharp, every=40):
    """Fortschritt der Mund-Nachschärfung mit echter Restzeit (gemessen auf diesem Rechner)."""
    import time as _t
    st = state.setdefault("sharp", {"done": 0, "t0": _t.time(), "total": int(sharp.sum()) if sharp is not None else 0})
    st["done"] += 1
    if st["done"] % every == 0 and st["total"]:
        per = (_t.time() - st["t0"]) / st["done"]
        left = (st["total"] - st["done"]) * per
        print(f"   ✨ Nachschärfen {st['done']}/{st['total']} Bilder · {per:.1f} s/Bild · noch ca. {left / 60:.0f} Min.")


def lip_engine(cfg):
    """„edtalk“ (256 px, natürlichere Lippen, langsamer) oder „wav2lip“ (96 px, schnell)."""
    return (cfg.get("animated") or {}).get("lip_engine", "wav2lip")


def _flush(cfg, buf, on, mels, enc, lips, sharp=None, state=None):
    from . import lipsync
    todo = [(fr, box, i) for fr, box, i in buf if lips and on[i] and box[2] - box[0] > 20 and box[3] - box[1] > 20]
    state = state if state is not None else {}
    if todo and lip_engine(cfg) == "edtalk" and not state.get("ed_failed"):
        try:
            for fr, box, i in todo:
                lm = landmarks(cfg, fr)
                if not lm:
                    state["prev"] = None
                    continue
                prev = state.get("prev") if state.get("last") == i - 1 else None
                state["prev"] = lipsync.edtalk(cfg, fr, lm, mels[i], 1.0, prev)
                state["last"] = i
                if sharp is not None and sharp[i]:
                    try:
                        lipsync.enhance(cfg, fr, lm, 0.6)
                    except Exception:  # noqa: BLE001
                        pass
                    _progress(state, sharp)
            todo = []
        except Exception as ex:  # noqa: BLE001
            print(f"   ⚠ EDTalk nicht verfügbar ({str(ex)[:100]}) – nutze Wav2Lip")
            state["ed_failed"] = True
    if todo:
        lms = {i: landmarks(cfg, fr) for fr, _, i in todo if sharp is not None and sharp[i]}
        prepped = [lipsync.prep(fr, box) for fr, box, _ in todo]
        preds = lipsync.infer(cfg, mels[[i for _, _, i in todo]], np.stack([t for _, t in prepped]))
        for (fr, box, i), (face, _), p in zip(todo, prepped, preds):
            lipsync.paste(fr, box, p, face)
            if lms.get(i):
                try:
                    lipsync.enhance(cfg, fr, lms[i])
                except Exception:  # noqa: BLE001
                    pass
                _progress(state, sharp)
    for fr, _, _ in buf:
        enc.stdin.write(np.ascontiguousarray(fr).tobytes())


def start_image(cfg, slot) -> Path | None:
    """Startbild für die Video-KI: Moderator im Studio, 1080×1920 (so passen Clip und Studio zusammen)."""
    from . import studio
    a = studio.presenter_assets(cfg, slot)
    if not a:
        return None
    bg = cv2.imread(str(studio.backgrounds(cfg)[0]))
    s = max(W / bg.shape[1], H / bg.shape[0])
    bg = cv2.resize(bg, (int(bg.shape[1] * s) + 1, int(bg.shape[0] * s) + 1))
    y0, x0 = (bg.shape[0] - H) // 2, (bg.shape[1] - W) // 2
    canvas = bg[y0:y0 + H, x0:x0 + W].astype(np.float32)
    fg = cv2.imread(str(a["full"]), cv2.IMREAD_UNCHANGED)
    y = int(a["full_y"])
    h = min(fg.shape[0], H - y)
    al = fg[:h, :, 3:4] / 255.0 if fg.shape[2] == 4 else np.ones((h, fg.shape[1], 1))
    canvas[y:y + h, :fg.shape[1]] = canvas[y:y + h, :fg.shape[1]] * (1 - al) + fg[:h, :, :3] * al
    p = mdir(cfg, slot) / "start_image.png"
    cv2.imwrite(str(p), canvas.astype(np.uint8))
    return p
