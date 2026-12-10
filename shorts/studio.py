"""Studio-Look für animierte Shorts: futuristisches Nachrichtenstudio, Roboter-Moderator, Bildschirm mit KI-Bildern
und eingeblendeten Firmenlogos (Wikidata/Wikimedia) – alles einmal erzeugt und dann wiederverwendet (Wiedererkennung).

Aufbau (1080×1920):
  ┌──────────────────────┐  Tag „AI & ROBOTICS • NEWS“ oben links, Hook-Text oben
  │  ┌────────────────┐  │
  │  │  Bildschirm    │  │  KI-Bilder pro Szene (Kamerafahrt), Logos blenden ein, wenn die Firma erwähnt wird
  │  └────────────────┘  │
  │   UNTERTITEL         │
  │      🤖 Moderator     │  Visier/Helligkeit pulsiert mit der Stimme, leichtes Wippen
  └──────────────────────┘
"""
import json
import random
import re
import subprocess
from pathlib import Path
from urllib.parse import quote

import cv2
import numpy as np
import requests

from . import config as C

W, H, FPS = 1080, 1920, 30
PANEL = (70, 230, 940, 820)          # x, y, Breite, Höhe des „Bildschirms“
AVATAR_H = 760                         # Höhe des Moderator-Bereichs unten
CAPTION_Y = 1150                       # Grundlinie der Untertitel
UA = {"User-Agent": "ShortsAutopilot/2.5 (self-hosted video tool)"}

AVATAR_PROMPT = ("upper body portrait of a friendly futuristic humanoid robot news anchor, sleek glossy white and "
                 "chrome armor, glowing cyan visor eyes, facing the camera, centered, shoulders visible, dark navy "
                 "background with soft blue rim light, cinematic studio lighting, high detail, clean design")
STUDIO_PROMPT = ("empty futuristic tech news studio background, dark navy and deep blue, glowing cyan neon lines, "
                 "holographic screens, reflective floor, depth, cinematic, no people, no text, vertical composition")

# Firmen/Produkte, nach denen auch ohne KI-Hinweis im Skript gesucht wird (Name → Suchbegriff bei Wikidata)
KNOWN = {"openai": "OpenAI", "chatgpt": "ChatGPT", "gpt-5": "ChatGPT", "gpt-4": "ChatGPT", "claude": "Claude (language model)",
         "anthropic": "Anthropic", "gemini": "Google Gemini", "google": "Google", "deepmind": "Google DeepMind",
         "nvidia": "Nvidia", "tesla": "Tesla, Inc.", "optimus": "Tesla, Inc.", "boston dynamics": "Boston Dynamics",
         "figure": "Figure AI", "meta": "Meta Platforms", "llama": "Meta Platforms", "microsoft": "Microsoft",
         "copilot": "Microsoft Copilot", "apple": "Apple Inc.", "amazon": "Amazon (company)", "xai": "xAI (company)",
         "grok": "Grok (chatbot)", "unitree": "Unitree Robotics", "mistral": "Mistral AI", "perplexity": "Perplexity AI",
         "deepseek": "DeepSeek", "samsung": "Samsung", "intel": "Intel", "amd": "AMD"}


def sdir(cfg):
    d = C.work_dir(cfg) / "studio"
    d.mkdir(parents=True, exist_ok=True)
    return d


def tag_text(cfg, topic):
    a = cfg.get("animated") or {}
    return (a.get("tag") or f"{topic} • NEWS").strip()[:40]


# ---------------------------------------------------------------- Grafiken (einmal erzeugt, dann Cache)
def _rounded_mask(w, h, r):
    m = np.zeros((h, w), np.uint8)
    cv2.rectangle(m, (r, 0), (w - r, h), 255, -1)
    cv2.rectangle(m, (0, r), (w, h - r), 255, -1)
    for cx, cy in ((r, r), (w - r - 1, r), (r, h - r - 1), (w - r - 1, h - r - 1)):
        cv2.circle(m, (cx, cy), r, 255, -1, cv2.LINE_AA)
    return m


def procedural_background(path: Path):
    """Dunkles Neon-Studio ohne KI: Verlauf, Perspektiv-Gitter, Lichtpunkte, Vignette."""
    y = np.linspace(0, 1, H)[:, None]
    top, bottom = np.array([42, 14, 6]), np.array([90, 34, 12])  # BGR: fast schwarz → dunkelblau
    img = (top * (1 - y) + bottom * y)[..., None].transpose(0, 2, 1).repeat(W, 1).astype(np.float32)
    img = np.ascontiguousarray(img.reshape(H, W, 3))
    grid = np.zeros_like(img)
    horizon, cx = 1250, W // 2
    for k in range(-14, 15):  # Fluchtlinien
        cv2.line(grid, (cx, horizon), (cx + k * 220, H), (255, 220, 60), 2, cv2.LINE_AA)
    for k in range(1, 12):    # Querlinien, nach unten dichter
        yy = int(horizon + (H - horizon) * (k / 11) ** 1.8)
        cv2.line(grid, (0, yy), (W, yy), (255, 220, 60), 2, cv2.LINE_AA)
    img += cv2.GaussianBlur(grid, (0, 0), 3) * 0.35 + grid * 0.25
    rnd = random.Random(7)
    glow = np.zeros_like(img)
    for _ in range(26):
        cv2.circle(glow, (rnd.randint(0, W), rnd.randint(0, horizon)), rnd.randint(4, 14),
                   rnd.choice([(255, 200, 60), (255, 120, 200), (200, 255, 120)]), -1, cv2.LINE_AA)
    img += cv2.GaussianBlur(glow, (0, 0), 12) * 0.9
    yy, xx = np.mgrid[0:H, 0:W]
    vig = 1 - 0.55 * (((xx - W / 2) / (W / 1.2)) ** 2 + ((yy - H / 2) / (H / 1.1)) ** 2)
    img *= np.clip(vig, 0.25, 1)[..., None]
    cv2.imwrite(str(path), np.clip(img, 0, 255).astype(np.uint8))
    return path


def background(cfg):
    d = sdir(cfg)
    custom = d / "background.png"
    if custom.exists():
        return custom
    p = d / "background_default.png"
    if not p.exists():
        procedural_background(p)
    return p


def panel_assets(cfg):
    """Maske mit runden Ecken + leuchtender Rahmen für den „Bildschirm“."""
    d = sdir(cfg)
    x, y, pw, ph = PANEL
    mask_p, frame_p = d / "panel_mask.png", d / "panel_frame.png"
    if not mask_p.exists():
        cv2.imwrite(str(mask_p), _rounded_mask(pw, ph, 38))
    if not frame_p.exists():
        pad = 40
        fw, fh = pw + 2 * pad, ph + 2 * pad
        line = np.zeros((fh, fw), np.uint8)
        m = _rounded_mask(pw + 8, ph + 8, 42)
        edge = cv2.morphologyEx(m, cv2.MORPH_GRADIENT, np.ones((7, 7), np.uint8))
        line[pad - 4:pad - 4 + ph + 8, pad - 4:pad - 4 + pw + 8] = edge
        glow = cv2.GaussianBlur(line.astype(np.float32), (0, 0), 14)
        alpha = np.clip(line * 1.0 + glow * 2.2, 0, 255).astype(np.uint8)
        rgba = np.dstack([np.full_like(alpha, 255), np.full_like(alpha, 225), np.full_like(alpha, 70), alpha])
        cv2.imwrite(str(frame_p), rgba)
    return mask_p, frame_p


def avatar_path(cfg):
    p = sdir(cfg) / "avatar_rgba.png"
    return p if p.exists() else None


def make_avatar_rgba(cfg, src: Path):
    """Moderator-Bild zuschneiden (Oberkörper) und an den Rändern weich in den Hintergrund auslaufen lassen."""
    img = cv2.imread(str(src), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise RuntimeError("Bild konnte nicht gelesen werden")
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGRA)
    has_alpha = img.shape[2] == 4
    if not has_alpha:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
    h, w = img.shape[:2]
    s = W / w
    img = cv2.resize(img, (W, int(h * s)), interpolation=cv2.INTER_AREA)
    h = img.shape[0]
    if h < AVATAR_H:
        pad = np.zeros((AVATAR_H - h, W, 4), np.uint8)
        img = np.vstack([pad, img])
        h = AVATAR_H
    top = int(min(max(0, h * 0.12), h - AVATAR_H))  # Kopf leicht unterhalb der Oberkante
    img = img[top:top + AVATAR_H]
    if not has_alpha:  # weiche Kanten oben/seitlich, unten bis zum Bildrand
        a = np.ones((AVATAR_H, W), np.float32)
        fade_top, fade_side = 170, 110
        a[:fade_top] *= np.linspace(0, 1, fade_top)[:, None]
        a[:, :fade_side] *= np.linspace(0, 1, fade_side)[None, :]
        a[:, -fade_side:] *= np.linspace(1, 0, fade_side)[None, :]
        img[..., 3] = (a * 255).astype(np.uint8)
    out = sdir(cfg) / "avatar_rgba.png"
    cv2.imwrite(str(out), img)
    return out


PRESETS = {
    "Klassisch weiß/cyan": "sleek glossy white and chrome armor, glowing cyan visor eyes, smooth rounded head, friendly",
    "Schwarz/rot": "matte black armor with red accent lines, glowing red visor, sharp angular futuristic design",
    "Weiß/gold": "white and gold armor, warm glowing golden visor, elegant premium design, small antenna",
    "Cyberpunk neon": "dark metallic armor with magenta and cyan neon strips, holographic visor, cyberpunk style",
    "Freundlich/cartoon": "cute friendly cartoon robot, big round glowing eyes, soft pastel blue body, 3D render, Pixar style",
    "Chrom realistisch": "highly realistic polished chrome humanoid robot, human-like face shape, blue glowing eyes",
}


def avatar_prompt(look):
    look = (look or "").strip()
    if not look:
        return AVATAR_PROMPT
    return (f"upper body portrait of a humanoid robot news anchor: {look}. facing the camera, centered, head and "
            "shoulders visible, dark navy background with soft rim light, cinematic studio lighting, high detail, "
            "no text, no logo")


def external_prompt(look):
    """Prompt zum Kopieren für ChatGPT, Gemini, Midjourney & Co."""
    return (f"Create a picture: {avatar_prompt(look)}. Square format, high resolution, the robot fills most of the "
            "frame, plain dark background so it can be cut out easily.")


def gallery_dir(cfg):
    d = sdir(cfg) / "avatar_gallery"
    d.mkdir(parents=True, exist_ok=True)
    return d


def gallery(cfg):
    return sorted((p.name for p in gallery_dir(cfg).glob("*") if p.suffix.lower() in (".jpg", ".png", ".webp")),
                  reverse=True)


def locked(cfg):
    return bool((cfg.get("animated") or {}).get("avatar_locked"))


def generate_candidates(cfg, kind="avatar", n=4):
    """4 Vorschläge per KI (Cloudflare/Pollinations). Moderator → Galerie (bleibt erhalten), Studio → Vorschläge."""
    import time as _t
    from . import imagegen
    if kind == "avatar":
        d = gallery_dir(cfg)
        prompt = avatar_prompt((cfg.get("animated") or {}).get("avatar_look"))
    else:
        d = sdir(cfg) / f"{kind}_candidates"
        d.mkdir(parents=True, exist_ok=True)
        for f in d.glob("*.jpg"):
            f.unlink()
        prompt = STUDIO_PROMPT
    made, stamp = 0, _t.strftime("%Y%m%d-%H%M%S")
    for k in range(n):
        try:
            seed = random.randint(1, 10 ** 6)
            src = imagegen.generate(cfg, prompt, sdir(cfg) / "cache", seed)
            name = f"{stamp}_{k + 1}.jpg" if kind == "avatar" else f"{k + 1}.jpg"
            (d / name).write_bytes(Path(src).read_bytes())
            made += 1
            print(f"  ✓ Vorschlag {k + 1}")
        except RuntimeError as ex:
            print(f"  ✗ Vorschlag {k + 1}: {str(ex)[:120]}")
    if kind == "avatar":  # Galerie begrenzen (älteste zuerst löschen)
        for old in gallery(cfg)[48:]:
            (d / old).unlink(missing_ok=True)
    if not made:
        raise RuntimeError("Keine Vorschläge erzeugt – bitte Cloudflare in den Einstellungen einrichten.")
    if kind == "avatar":
        print("Fertig – im Reiter „Avatar“ den Favoriten antippen.")
    return made


def profile_square(cfg, size=800):
    """Quadratisches Profilbild (Kopf & Schultern) aus dem gewählten Moderator."""
    src = sdir(cfg) / "avatar_source.png"
    if not src.exists():
        return None
    img = cv2.imread(str(src), cv2.IMREAD_UNCHANGED)
    h, w = img.shape[:2]
    side = min(w, h)
    y0 = 0 if h > w else 0
    x0 = (w - side) // 2
    sq = img[y0:y0 + side, x0:x0 + side]
    if sq.ndim == 3 and sq.shape[2] == 4:  # Transparenz auf dunklen Hintergrund legen
        a = sq[..., 3:4] / 255.0
        sq = (sq[..., :3] * a + np.array([60, 25, 8]) * (1 - a)).astype(np.uint8)
    out = sdir(cfg) / "profile.png"
    cv2.imwrite(str(out), cv2.resize(sq, (size, size), interpolation=cv2.INTER_AREA))
    return out


def choose(cfg, kind, src: Path):
    if kind == "avatar":
        if locked(cfg):
            raise RuntimeError("Der Moderator ist fixiert – erst im Reiter „Avatar“ entsperren.")
        img = cv2.imread(str(src), cv2.IMREAD_UNCHANGED)
        if img is None:
            raise RuntimeError("Bild konnte nicht gelesen werden")
        cv2.imwrite(str(sdir(cfg) / "avatar_source.png"), img)  # Original für Download/Profilbild
        out = make_avatar_rgba(cfg, src)
        profile_square(cfg)
        return out
    img = cv2.imread(str(src))
    h, w = img.shape[:2]
    s = max(W / w, H / h)
    img = cv2.resize(img, (int(w * s) + 1, int(h * s) + 1))
    y0, x0 = (img.shape[0] - H) // 2, (img.shape[1] - W) // 2
    img = (img[y0:y0 + H, x0:x0 + W] * 0.7).astype(np.uint8)  # etwas abdunkeln → Untertitel gut lesbar
    out = sdir(cfg) / "background.png"
    cv2.imwrite(str(out), img)
    return out


# ---------------------------------------------------------------- Logos (Wikidata P154 → Wikimedia Commons)
def _slug(s):
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:40]


def fetch_logo(cfg, name):
    d = sdir(cfg) / "logos"
    d.mkdir(parents=True, exist_ok=True)
    png, miss = d / f"{_slug(name)}.png", d / f"{_slug(name)}.none"
    if png.exists():
        return png
    if miss.exists():
        return None
    try:
        r = requests.get("https://www.wikidata.org/w/api.php", headers=UA, timeout=20, params={
            "action": "wbsearchentities", "search": name, "language": "en", "format": "json", "limit": 3})
        ids = [e["id"] for e in r.json().get("search", [])]
        logo = None
        if ids:
            r = requests.get("https://www.wikidata.org/w/api.php", headers=UA, timeout=20, params={
                "action": "wbgetentities", "ids": "|".join(ids), "props": "claims", "format": "json"})
            for qid in ids:
                claims = r.json().get("entities", {}).get(qid, {}).get("claims", {})
                for c in claims.get("P154", []):
                    logo = c.get("mainsnak", {}).get("datavalue", {}).get("value")
                    if logo:
                        break
                if logo:
                    break
        if not logo:
            miss.write_text("")
            return None
        img = requests.get(f"https://commons.wikimedia.org/wiki/Special:FilePath/{quote(logo)}?width=700",
                           headers=UA, timeout=30)
        img.raise_for_status()
        png.write_bytes(img.content)
        return png
    except Exception as ex:  # noqa: BLE001
        print(f"    (Logo „{name}“ nicht gefunden: {str(ex)[:60]})")
        return None


def logo_card(cfg, name, logo: Path):
    """Logo auf eine weiße Karte mit runden Ecken und Schatten setzen (RGBA)."""
    out = sdir(cfg) / "logos" / f"card_{_slug(name)}.png"
    if out.exists():
        return out
    lg = cv2.imread(str(logo), cv2.IMREAD_UNCHANGED)
    if lg is None:
        return None
    if lg.ndim == 2:
        lg = cv2.cvtColor(lg, cv2.COLOR_GRAY2BGRA)
    if lg.shape[2] == 3:
        lg = cv2.cvtColor(lg, cv2.COLOR_BGR2BGRA)
    cw, ch, pad = 620, 340, 50
    s = min((cw - 2 * pad) / lg.shape[1], (ch - 2 * pad) / lg.shape[0])
    lg = cv2.resize(lg, (max(1, int(lg.shape[1] * s)), max(1, int(lg.shape[0] * s))), interpolation=cv2.INTER_AREA)
    sh = 30
    card = np.zeros((ch + 2 * sh, cw + 2 * sh, 4), np.float32)
    m = _rounded_mask(cw, ch, 34).astype(np.float32) / 255
    shadow = np.zeros(card.shape[:2], np.float32)
    shadow[sh + 10:sh + 10 + ch, sh:sh + cw] = m
    card[..., 3] = cv2.GaussianBlur(shadow, (0, 0), 14) * 140
    body = np.zeros((ch, cw, 4), np.float32)
    body[..., :3] = 255
    body[..., 3] = m * 255
    oy, ox = (ch - lg.shape[0]) // 2, (cw - lg.shape[1]) // 2
    la = lg[..., 3:4].astype(np.float32) / 255
    body[oy:oy + lg.shape[0], ox:ox + lg.shape[1], :3] = (lg[..., :3] * la + body[oy:oy + lg.shape[0], ox:ox + lg.shape[1], :3] * (1 - la))
    ba = body[..., 3:4] / 255
    region = card[sh:sh + ch, sh:sh + cw]
    region[..., :3] = body[..., :3] * ba + region[..., :3] * (1 - ba)
    region[..., 3:4] = np.maximum(region[..., 3:4], body[..., 3:4])
    cv2.imwrite(str(out), np.clip(card, 0, 255).astype(np.uint8))
    return out


def logo_events(cfg, entities, script, words, dur, max_logos=3, show=2.8):
    """Wann welches Logo erscheint: beim ersten Erwähnen der Firma im gesprochenen Text."""
    names = []
    for e in entities or []:
        e = str(e).strip()
        if e and e.lower() not in [n.lower() for n, _ in names]:
            names.append((e, KNOWN.get(e.lower(), e)))
    low = script.lower()
    for key, q in KNOWN.items():
        if re.search(rf"\b{re.escape(key)}\b", low) and q not in [x for _, x in names]:
            names.append((key, q))
    events, busy_until = [], 0.0
    toks = [re.sub(r"[^\w-]", "", w["word"].lower()) for w in words]
    for name, query in names:
        first = re.sub(r"[^\w-]", "", name.lower().split()[0])
        t0 = next((words[i]["start"] for i, tk in enumerate(toks) if first and tk.startswith(first)), None)
        if t0 is None or t0 < busy_until or t0 > dur - 1.0:
            continue
        logo = fetch_logo(cfg, query)
        card = logo_card(cfg, query, logo) if logo else None
        if not card:
            continue
        end = min(dur - 0.2, t0 + show)
        events.append({"name": name, "card": card, "start": max(0.0, t0 - 0.15), "end": end})
        busy_until = end + 0.4
        if len(events) >= max_logos:
            break
    return events


# ---------------------------------------------------------------- Stimme → Moderator-Animation
def voice_commands(audio: Path, path: Path, step=1 / 15):
    """Lautstärke der Stimme → Helligkeit des Moderators (sendcmd-Datei für ffmpeg)."""
    from .highlights import load_audio
    a = load_audio(audio, 16000)
    n = int(16000 * step)
    if len(a) < n:
        path.write_text("0 eq@av contrast 1;\n")
        return path
    frames = a[: len(a) // n * n].reshape(-1, n)
    rms = np.sqrt((frames ** 2).mean(1))
    ref = np.percentile(rms, 95) or 1.0
    level = np.clip(rms / ref, 0, 1)
    smooth = np.convolve(level, np.ones(2) / 2, mode="same")
    # Kontrast statt Helligkeit: Visier/Rüstung leuchten auf, dunkler Hintergrund bleibt dunkel
    path.write_text("".join(f"{k * step:.3f} eq@av contrast {1 + 0.45 * v:.3f};\n" for k, v in enumerate(smooth)))
    return path


# ---------------------------------------------------------------- Zusammensetzen
def render(cfg, words, audio: Path, shots, out: Path, hook=None, music=None, logos=(), tag=None):
    from .animated import audio_seconds, settings
    from .render import _ass
    dur = audio_seconds(audio)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".tmp.mp4")
    ass = out.with_suffix(".ass")
    cmds = out.with_suffix(".cmd")
    _ass(words, 0, dur, ass, cfg["clips"].get("subtitle_style", "bold"),
         hook if cfg["clips"].get("hook_overlay", True) else None, cfg["clips"].get("hook_seconds", 3),
         margin_v=H - CAPTION_Y, tag=tag)
    esc = lambda p: str(p).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")  # noqa: E731
    px, py, pw, ph = PANEL
    mask_p, frame_p = panel_assets(cfg)
    inputs, ch = [], []

    def add(*args):
        inputs.extend(args)
        return sum(1 for x in inputs if x == "-i") - 1

    bg = add("-i", str(background(cfg)))
    frames_all = max(2, int(round(dur * FPS)))
    ch.append(f"[{bg}:v]scale={int(W * 1.08)}:{int(H * 1.08)},zoompan=z='1+0.04*on/{frames_all}':"
              f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames_all}:s={W}x{H}:fps={FPS},setsar=1[bg]")
    # Bildschirm-Inhalt: Szenen (KI-Bilder mit Kamerafahrt oder Videos)
    total = sum(s["dur"] for s in shots) if shots else 0
    if shots and abs(total - dur) > 0.05:
        shots[-1]["dur"] += dur - total
    if not shots:
        shots = [{"kind": "color", "dur": dur}]
    seg = []
    for i, s in enumerate(shots):
        d = max(0.3, s["dur"])
        fr = max(2, int(round(d * FPS)))
        if s["kind"] == "image":
            k = add("-i", str(s["path"]))
            inc = 0.12 / fr
            zp = [f"z='min(zoom+{inc:.6f},1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'",
                  f"z='if(eq(on,0),1.12,max(zoom-{inc:.6f},1.0))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'",
                  f"z=1.1:x='(iw-iw/zoom)*on/{fr}':y='ih/2-(ih/zoom/2)'",
                  f"z=1.1:x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*(1-on/{fr})'"][i % 4]
            ch.append(f"[{k}:v]scale={int(pw * 1.5)}:{int(ph * 1.5)}:force_original_aspect_ratio=increase,"
                      f"crop={int(pw * 1.5)}:{int(ph * 1.5)},zoompan={zp}:d={fr}:s={pw}x{ph}:fps={FPS},setsar=1,"
                      f"trim=duration={d:.3f},setpts=PTS-STARTPTS[s{i}]")
        elif s["kind"] == "video":
            k = add("-stream_loop", "-1", "-t", f"{d + 0.05:.3f}", "-i", str(s["path"]))
            ch.append(f"[{k}:v]scale={pw}:{ph}:force_original_aspect_ratio=increase,crop={pw}:{ph},setsar=1,"
                      f"fps={FPS},trim=duration={d:.3f},setpts=PTS-STARTPTS[s{i}]")
        else:
            k = add("-f", "lavfi", "-t", f"{d:.3f}", "-i",
                    f"gradients=s={pw}x{ph}:c0=0x0b1e3f:c1=0x6d28d9:speed=0.01:r={FPS}")
            ch.append(f"[{k}:v]setsar=1[s{i}]")
        seg.append(f"[s{i}]")
    ch.append("".join(seg) + f"concat=n={len(seg)}:v=1:a=0,format=yuva420p[pan0]")
    mk = add("-loop", "1", "-t", f"{dur:.3f}", "-i", str(mask_p))
    ch.append(f"[{mk}:v]format=gray,scale={pw}:{ph}[pm];[pan0][pm]alphamerge[pan]")
    fr_ = add("-loop", "1", "-t", f"{dur:.3f}", "-i", str(frame_p))
    ch.append(f"[bg][pan]overlay={px}:{py}:shortest=1[b1];[b1][{fr_}:v]overlay={px - 40}:{py - 40}[b2]")
    cur = "b2"
    # Logos auf dem Bildschirm, wenn die Firma erwähnt wird
    for j, ev in enumerate(logos):
        k = add("-loop", "1", "-t", f"{dur:.3f}", "-i", str(ev["card"]))
        st, en = ev["start"], ev["end"]
        ch.append(f"[{k}:v]format=rgba,fade=t=in:st={st:.2f}:d=0.25:alpha=1,"
                  f"fade=t=out:st={max(st, en - 0.3):.2f}:d=0.3:alpha=1[lg{j}];"
                  f"[{cur}][lg{j}]overlay=x={px}+({pw}-w)/2:y={py}+({ph}-h)/2:enable='between(t,{st:.2f},{en:.2f})'[l{j}]")
        cur = f"l{j}"
    # Moderator unten: Helligkeit folgt der Stimme, leichtes Wippen
    av = avatar_path(cfg)
    if av:
        voice_commands(audio, cmds)
        k = add("-loop", "1", "-t", f"{dur:.3f}", "-i", str(av))
        ch.append(f"[{k}:v]format=yuva420p,sendcmd=f='{esc(cmds)}',eq@av=contrast=1[avt];"
                  f"[{cur}][avt]overlay=x=0:y='{H - AVATAR_H}+7*sin(2*PI*t/2.6)':shortest=1[a1]")
        cur = "a1"
    ch.append(f"[{cur}]ass='{esc(ass)}',drawbox=x=0:y=ih-14:w=iw*t/{dur:.3f}:h=14:color=0x00e5ff@0.9:t=fill[v]")
    voice_in = add("-i", str(audio))
    amap = f"{voice_in}:a"
    if music:
        vol = max(0.02, min(0.5, settings(cfg)["music_volume"]))
        mi = add("-stream_loop", "-1", "-i", str(music))
        ch.append(f"[{mi}:a]volume={vol},afade=t=in:d=1,afade=t=out:st={max(0, dur - 1.5):.2f}:d=1.5,"
                  f"atrim=duration={dur:.3f}[mus];[{voice_in}:a][mus]amix=inputs=2:duration=first:normalize=0[aud]")
        amap = "[aud]"
    cmd = ["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(ch), "-map", "[v]", "-map", amap,
           "-t", f"{dur:.3f}", "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(tmp)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    ass.unlink(missing_ok=True)
    cmds.unlink(missing_ok=True)
    if r.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("Rendern (Studio) fehlgeschlagen: " + r.stderr.strip()[-400:])
    tmp.replace(out)
    return out, dur


def entities_json(sc):
    """Firmen/Produkte aus der KI-Antwort (Feld „entities“)."""
    ents = sc.get("entities") or []
    return [str(e) for e in ents if str(e).strip()][:6] if isinstance(ents, list) else []
