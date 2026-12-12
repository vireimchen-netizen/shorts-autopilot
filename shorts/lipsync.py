"""👄 KI-Lippensynchronisation (Wav2Lip, läuft offline auf der CPU über onnxruntime).

Aus dem Standbild des Moderators und der Tonspur entsteht ein kleines Video nur vom Gesichtsausschnitt
(„Patch“), in dem sich Lippen und Kinn passend zur Sprache bewegen. Beim Rendern wird der Patch auf die
jeweilige Darstellung (Vollbild, nah, Duo, Eckbild) gelegt – der Rest des Bildes bleibt gestochen scharf.

Modell: Wav2Lip-GAN (96×96) als ONNX, aus den FaceFusion-Assets (GitHub). Hinweis: Die Original-Gewichte von
Wav2Lip sind laut ihren Autoren nur für private/nicht-kommerzielle Nutzung freigegeben.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import cv2
import numpy as np

from . import config as C

MODEL = "wav2lip_gan_96.onnx"
MODEL_URL = "https://github.com/facefusion/facefusion-assets/releases/download/models-3.0.0/" + MODEL
SR = 16000
_sess = None
_mel_basis = None


def model_path(cfg) -> Path:
    return C.work_dir(cfg) / "models" / MODEL


def available(cfg) -> bool:
    try:
        import onnxruntime  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


def ensure_model(cfg, log=print) -> Path:
    """Modell beim ersten Gebrauch herunterladen (~145 MB, einmalig)."""
    p = model_path(cfg)
    if p.exists() and p.stat().st_size > 100_000_000:
        return p
    import requests
    p.parent.mkdir(parents=True, exist_ok=True)
    log("   ⬇ Lippensynchron-Modell wird einmalig geladen (~145 MB) …")
    part = p.with_suffix(".part")
    with requests.get(MODEL_URL, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(part, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    part.replace(p)
    return p


def _session(cfg):
    global _sess
    if _sess is None:
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        _sess = ort.InferenceSession(str(ensure_model(cfg)), so, providers=["CPUExecutionProvider"])
    return _sess


# ---------------------------------------------------------------- Audio → Mel (wie im Original-Wav2Lip)
def _hz_to_mel(f):
    f = np.asarray(f, dtype=np.float64)
    lin = f / (200.0 / 3)
    log_t = f >= 1000.0
    return np.where(log_t, 15.0 + np.log(np.maximum(f, 1e-10) / 1000.0) / (np.log(6.4) / 27.0), lin)


def _mel_to_hz(m):
    m = np.asarray(m, dtype=np.float64)
    lin = m * (200.0 / 3)
    return np.where(m >= 15.0, 1000.0 * np.exp((np.log(6.4) / 27.0) * (m - 15.0)), lin)


def _mel_filters(n_fft=800, n_mels=80, fmin=55, fmax=7600):
    """Mel-Filterbank (Slaney, entspricht librosa.filters.mel)."""
    fft_f = np.linspace(0, SR / 2, 1 + n_fft // 2)
    mel_f = _mel_to_hz(np.linspace(_hz_to_mel(fmin), _hz_to_mel(fmax), n_mels + 2))
    fdiff = np.diff(mel_f)
    ramps = mel_f[:, None] - fft_f[None, :]
    w = np.zeros((n_mels, len(fft_f)))
    for i in range(n_mels):
        lower = -ramps[i] / fdiff[i]
        upper = ramps[i + 2] / fdiff[i + 1]
        w[i] = np.maximum(0, np.minimum(lower, upper))
    w *= (2.0 / (mel_f[2:n_mels + 2] - mel_f[:n_mels]))[:, None]
    return w


def melspectrogram(wav):
    global _mel_basis
    if _mel_basis is None:
        _mel_basis = _mel_filters()
    wav = np.append(wav[0], wav[1:] - 0.97 * wav[:-1]).astype(np.float64)   # Pre-Emphasis
    n_fft, hop = 800, 200
    y = np.pad(wav, n_fft // 2, mode="reflect")
    win = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(n_fft) / n_fft)            # Hann (periodisch)
    n = 1 + (len(y) - n_fft) // hop
    idx = np.arange(n_fft)[None, :] + hop * np.arange(n)[:, None]
    spec = np.abs(np.fft.rfft(y[idx] * win, axis=1)).T                         # (401, frames)
    S = 20 * np.log10(np.maximum(1e-5, _mel_basis @ spec)) - 20
    return np.clip(8 * ((S + 100) / 100) - 4, -4, 4).astype(np.float32)


def mel_chunks(wav, n_frames, fps):
    mel = melspectrogram(wav)
    step = 80.0 / fps
    out = []
    for i in range(n_frames):
        s = int(i * step)
        if s + 16 > mel.shape[1]:
            s = max(0, mel.shape[1] - 16)
        c = mel[:, s:s + 16]
        if c.shape[1] < 16:
            c = np.pad(c, ((0, 0), (0, 16 - c.shape[1])), constant_values=-4)
        out.append(c)
    return np.stack(out)


# ---------------------------------------------------------------- Gesichtsausschnitt
def face_box(shape, m):
    """Gesichtsrahmen (wie ihn Wav2Lip erwartet: Stirn bis Kinn) aus der Mundposition schätzen."""
    h, w = shape[:2]
    mx, my, mw = m["x"] * w, m["y"] * h, max(10.0, m["w"] * w)
    fw = mw / 0.40                       # Mund ≈ 40 % der Gesichtsbreite
    fh = fw * 1.05
    x0, x1 = mx - fw / 2, mx + fw / 2
    y0, y1 = my - 0.74 * fh, my + 0.30 * fh   # Mund im unteren Viertel, etwas Platz fürs Kinn
    return [int(max(0, x0)), int(max(0, y0)), int(min(w, x1)), int(min(h, y1))]


def patch_rect(shape, box):
    """Ausschnitt um den Gesichtsrahmen (mit Rand für weiche Übergänge), gerade Maße."""
    h, w = shape[:2]
    x0, y0, x1, y1 = box
    mx, my = int((x1 - x0) * 0.12), int((y1 - y0) * 0.10)
    px0, py0 = max(0, x0 - mx), max(0, y0 - my)
    px1, py1 = min(w, x1 + mx), min(h, y1 + my)
    if (px1 - px0) % 2:
        px1 -= 1
    if (py1 - py0) % 2:
        py1 -= 1
    return [px0, py0, px1, py1]


def _blend_mask(bw, bh):
    """Nur Mund/Kinn ersetzen: weiche Ellipse in der unteren Hälfte des Gesichtsrahmens."""
    m = np.zeros((bh, bw), np.float32)
    cv2.ellipse(m, (bw // 2, int(bh * 0.72)), (int(bw * 0.36), int(bh * 0.25)), 0, 0, 360, 1.0, -1, cv2.LINE_AA)
    return cv2.GaussianBlur(m, (0, 0), max(2.0, bw * 0.05))[..., None]


def prep(frame, box):
    """Gesichtsausschnitt (96×96) + Modelleingang (untere Hälfte geschwärzt + Referenz)."""
    x0, y0, x1, y1 = box
    face = cv2.resize(frame[y0:y1, x0:x1], (96, 96), interpolation=cv2.INTER_AREA)
    masked = face.copy()
    masked[48:] = 0
    return face, np.concatenate([masked, face], axis=2).transpose(2, 0, 1).astype(np.float32) / 255.0


def infer(cfg, mels, targets):
    """Modell in Paketen rechnen. mels: (N,80,16), targets: (N,6,96,96) → (N,3,96,96)."""
    sess, out = _session(cfg), []
    for k in range(0, len(mels), 32):
        out.append(sess.run(None, {"source": mels[k:k + 32][:, None], "target": targets[k:k + 32]})[0])
    return np.concatenate(out) if out else np.zeros((0, 3, 96, 96), np.float32)


def paste(frame, box, pred, face):
    """Vorhersage farblich angleichen, hochskalieren, nachschärfen und weich in den Mundbereich einblenden."""
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    p = np.clip(pred.transpose(1, 2, 0), 0, 1) * 255
    p[48:] += face[48:].reshape(-1, 3).mean(0) - p[48:].reshape(-1, 3).mean(0)
    p = cv2.resize(np.clip(p, 0, 255).astype(np.uint8), (bw, bh), interpolation=cv2.INTER_CUBIC)
    blur = cv2.GaussianBlur(p, (0, 0), max(1.0, bw / 160))
    p = cv2.addWeighted(p, 1.6, blur, -0.6, 0)
    mask = _blend_mask(bw, bh)
    reg = frame[y0:y1, x0:x1].astype(np.float32)
    frame[y0:y1, x0:x1] = (reg * (1 - mask) + p.astype(np.float32) * mask).astype(np.uint8)
    return frame


def talk_mask(n, fps, spans):
    on = np.ones(n, bool)
    if spans is not None:
        t = np.arange(n) / fps
        on[:] = False
        for a_, b_ in spans:
            on |= (t >= a_ - 0.05) & (t < b_ + 0.05)
    return on


def make_patch(cfg, img, m, audio: Path, out: Path, spans=None, fps=30, log=print):
    """Patch-Video (nur Gesichtsausschnitt) erzeugen. Rückgabe: (Pfad, [px0, py0, px1, py1]) in Bildkoordinaten."""
    from .highlights import load_audio
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    rgb = img[..., :3].copy()
    if img.shape[2] == 4:  # transparente Bereiche auf neutrales Grau (fürs Modell)
        a = img[..., 3:4] / 255.0
        rgb = (rgb * a + 90 * (1 - a)).astype(np.uint8)
    box = face_box(img.shape, m)
    rect = patch_rect(img.shape, box)
    x0, y0, x1, y1 = box
    px0, py0, px1, py1 = rect
    bw, bh = x1 - x0, y1 - y0
    face = cv2.resize(rgb[y0:y1, x0:x1], (96, 96), interpolation=cv2.INTER_AREA)
    masked = face.copy()
    masked[48:] = 0
    target = (np.concatenate([masked, face], axis=2).transpose(2, 0, 1)[None].astype(np.float32) / 255.0)

    wav = load_audio(audio, SR)
    n = max(1, int(np.ceil(len(wav) / SR * fps)))
    on = np.ones(n, bool)
    if spans is not None:
        t = np.arange(n) / fps
        on[:] = False
        for a_, b_ in spans:
            on |= (t >= a_ - 0.05) & (t < b_ + 0.05)
    mels = mel_chunks(wav, n, fps)
    sess = _session(cfg)
    base = rgb[py0:py1, px0:px1]
    mask = _blend_mask(bw, bh)
    ox, oy = x0 - px0, y0 - py0
    ref_lower = face[48:].reshape(-1, 3).mean(0)
    out.parent.mkdir(parents=True, exist_ok=True)
    pw, ph = px1 - px0, py1 - py0
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{pw}x{ph}",
                            "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "12",
                            "-pix_fmt", "yuv444p", str(out)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    base_bytes = np.ascontiguousarray(base).tobytes()
    idx = np.flatnonzero(on)
    preds = {}
    B = 32
    for k in range(0, len(idx), B):
        sel = idx[k:k + B]
        res = sess.run(None, {"source": mels[sel][:, None], "target": np.repeat(target, len(sel), 0)})[0]
        for j, i in enumerate(sel):
            preds[int(i)] = res[j]
    try:
        for i in range(n):
            if i not in preds:
                enc.stdin.write(base_bytes)
                continue
            p = np.clip(preds.pop(i).transpose(1, 2, 0), 0, 1) * 255
            p[48:] += ref_lower - p[48:].reshape(-1, 3).mean(0)        # Farbton an das Original angleichen
            p = cv2.resize(np.clip(p, 0, 255).astype(np.uint8), (bw, bh), interpolation=cv2.INTER_CUBIC)
            blur = cv2.GaussianBlur(p, (0, 0), max(1.0, bw / 160))
            p = cv2.addWeighted(p, 1.6, blur, -0.6, 0)                  # nachschärfen (96 px → groß)
            fr = base.copy()
            reg = fr[oy:oy + bh, ox:ox + bw].astype(np.float32)
            fr[oy:oy + bh, ox:ox + bw] = (reg * (1 - mask) + p.astype(np.float32) * mask).astype(np.uint8)
            enc.stdin.write(np.ascontiguousarray(fr).tobytes())
        enc.stdin.close()
    except BrokenPipeError:
        pass
    err = enc.stderr.read().decode(errors="ignore")
    if enc.wait() != 0:
        raise RuntimeError("Lippensynchron-Video fehlgeschlagen: " + err[-300:])
    return out, rect


# ---------------------------------------------------------------- ✨ Nachschärfung (GFPGAN 1.4, Apache-2.0)
# Wav2Lip rechnet den Mund nur in 96×96 Pixeln – im großen Bild wirkt er weich. GFPGAN rekonstruiert das Gesicht
# in 512×512; wir blenden davon nur Mund und Kinn ein (der Rest des Gesichts bleibt original).
ENH_MODEL = "gfpgan_1.4.onnx"
ENH_URL = "https://github.com/facefusion/facefusion-assets/releases/download/models-3.0.0/" + ENH_MODEL
FFHQ = np.array([[0.37691676, 0.46864664], [0.62285697, 0.46912813], [0.50123859, 0.61331904],
                 [0.39308822, 0.72541100], [0.61150205, 0.72490465]], np.float32) * 512
_enh = None
_enh_mask = None


def _enh_session(cfg, log=print):
    global _enh
    if _enh is None:
        import onnxruntime as ort
        p = C.work_dir(cfg) / "models" / ENH_MODEL
        if not p.exists() or p.stat().st_size < 300_000_000:
            import requests
            p.parent.mkdir(parents=True, exist_ok=True)
            log("   ⬇ Nachschärf-Modell wird einmalig geladen (~340 MB) …")
            part = p.with_suffix(".part")
            with requests.get(ENH_URL, stream=True, timeout=60) as r:
                r.raise_for_status()
                with open(part, "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
            part.replace(p)
        _enh = ort.InferenceSession(str(p), providers=["CPUExecutionProvider"])
    return _enh


def _mouth_mask():
    """Weiche Maske für Mund/Kinn im 512er-Gesichtsraster."""
    global _enh_mask
    if _enh_mask is None:
        m = np.zeros((512, 512), np.float32)
        cv2.ellipse(m, (256, 372), (128, 88), 0, 0, 360, 1.0, -1, cv2.LINE_AA)
        _enh_mask = cv2.GaussianBlur(m, (0, 0), 22)
    return _enh_mask


def enhance(cfg, frame, lm5, strength=0.85):
    """Mundbereich im Bild mit GFPGAN nachschärfen. lm5: 5 Gesichtspunkte (Augen, Nase, Mundwinkel) in Pixeln."""
    M, _ = cv2.estimateAffinePartial2D(np.asarray(lm5, np.float32), FFHQ, method=cv2.LMEDS)
    if M is None:
        return frame
    crop = cv2.warpAffine(frame, M, (512, 512), borderMode=cv2.BORDER_REPLICATE, flags=cv2.INTER_AREA)
    x = ((crop[:, :, ::-1].astype(np.float32) / 255.0 - 0.5) / 0.5).transpose(2, 0, 1)[None]
    sess = _enh_session(cfg)
    y = sess.run(None, {sess.get_inputs()[0].name: x})[0][0]
    out = ((np.clip(y, -1, 1) + 1) / 2).transpose(1, 2, 0)[:, :, ::-1] * 255
    h, w = frame.shape[:2]
    inv = cv2.invertAffineTransform(M)
    back = cv2.warpAffine(out.astype(np.float32), inv, (w, h), borderMode=cv2.BORDER_REPLICATE)
    mask = cv2.warpAffine(_mouth_mask() * strength, inv, (w, h))[..., None]
    ys, xs = np.nonzero(mask[..., 0] > 0.003)
    if not len(ys):
        return frame
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    m = mask[y0:y1, x0:x1]
    frame[y0:y1, x0:x1] = (frame[y0:y1, x0:x1] * (1 - m) + back[y0:y1, x0:x1] * m).astype(np.uint8)
    return frame


# ---------------------------------------------------------------- EDTalk (256 px): deutlich feinere Lippen als Wav2Lip
ED_MODEL = "edtalk_256.onnx"
ED_URL = "https://github.com/facefusion/facefusion-assets/releases/download/models-3.3.0/" + ED_MODEL
_ed = None
_ed_mask = None


def _ed_session(cfg, log=print):
    """EDTalk-Modell (~270 MB, einmalig laden)."""
    global _ed
    if _ed is None:
        import onnxruntime as ort
        p = C.work_dir(cfg) / "models" / ED_MODEL
        if not p.exists() or p.stat().st_size < 250_000_000:
            import requests
            p.parent.mkdir(parents=True, exist_ok=True)
            log("   ⬇ Lippen-Modell EDTalk wird einmalig geladen (~270 MB) …")
            part = p.with_suffix(".part")
            with requests.get(ED_URL, stream=True, timeout=60) as r:
                r.raise_for_status()
                with open(part, "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
            part.replace(p)
        so = ort.SessionOptions()
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        _ed = ort.InferenceSession(str(p), so, providers=["CPUExecutionProvider"])
    return _ed


def _ed_lip_mask():
    """Weiche Maske nur für Lippen und Mundumgebung im 256er-Raster (Augen/Nase bleiben original)."""
    global _ed_mask
    if _ed_mask is None:
        m = np.zeros((256, 256), np.float32)
        cv2.ellipse(m, (128, 187), (52, 34), 0, 0, 360, 1.0, -1, cv2.LINE_AA)
        _ed_mask = cv2.GaussianBlur(m, (0, 0), 9)
    return _ed_mask


def edtalk(cfg, frame, lm5, mel, weight=1.0, prev=None):
    """Mund im Bild per EDTalk zur Sprache bewegen. mel: (80,16). prev: geglättete Ausgabe des Vorbilds (gegen Flackern).
    Rückgabe: Ausgabe-Gesicht (256×256, float) für die Glättung im nächsten Bild."""
    T = FFHQ * (256 / 512)
    M, _ = cv2.estimateAffinePartial2D(np.asarray(lm5, np.float32), T, method=cv2.LMEDS)
    if M is None:
        return prev
    crop = cv2.warpAffine(frame, M, (256, 256), borderMode=cv2.BORDER_REPLICATE, flags=cv2.INTER_AREA)
    x = (crop[:, :, ::-1].astype(np.float32) / 255.0).transpose(2, 0, 1)[None]
    sess = _ed_session(cfg)
    y = sess.run(None, {"source": np.asarray(mel, np.float32)[None, None], "target": x,
                        "weight": np.array([weight], np.float32)})[0][0]
    out = np.clip(y, 0, 1).transpose(1, 2, 0)[:, :, ::-1] * 255.0
    if prev is not None and prev.shape == out.shape:
        out = out * 0.75 + prev * 0.25  # leichte zeitliche Glättung
    mask = _ed_lip_mask()
    # Farbe an das Original angleichen (EDTalk verschiebt Hautton leicht)
    w3 = mask[..., None]
    diff = ((crop.astype(np.float32) - out) * w3).sum((0, 1)) / max(w3.sum(), 1)
    fixed = np.clip(out + diff * 0.8, 0, 255)
    h, w = frame.shape[:2]
    inv = cv2.invertAffineTransform(M)
    # nur den Bereich um den Mund zurückrechnen (schneller als das ganze Bild)
    pts = cv2.transform(np.array([[[0, 120], [256, 120], [0, 256], [256, 256]]], np.float32), inv)[0]
    x0, y0 = np.floor(pts.min(0)).astype(int)
    x1, y1 = np.ceil(pts.max(0)).astype(int)
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
    if x1 - x0 < 4 or y1 - y0 < 4:
        return out
    inv_s = inv.copy()
    inv_s[:, 2] -= (x0, y0)
    back = cv2.warpAffine(fixed.astype(np.float32), inv_s, (x1 - x0, y1 - y0), flags=cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_REPLICATE)
    m = cv2.warpAffine(mask, inv_s, (x1 - x0, y1 - y0))[..., None]
    reg = frame[y0:y1, x0:x1].astype(np.float32)
    frame[y0:y1, x0:x1] = np.clip(reg * (1 - m) + back * m, 0, 255).astype(np.uint8)
    return out
