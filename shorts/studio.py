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
    """Studio-Ordner (Moderatoren, Studio-Bilder, Gestik-Clips) – bei Themen mit eigenem Profil ein eigener Ordner."""
    sub = re.sub(r"[^\w-]", "", str((cfg.get("animated") or {}).get("studio_dir") or "")) or "studio"
    d = C.work_dir(cfg) / sub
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


MOTIONS = ["zoom_in", "zoom_out", "pan_right", "pan_left", "pan_up", "pan_down", "push_tl", "push_br"]


class Camera:
    """Kamerabewegungen für Standbilder: alle Arten gemischt, nie zweimal hintereinander dieselbe,
    unterschiedlich stark – damit es nicht eintönig wirkt (Empfehlung: alle 2–4 s eine Veränderung)."""

    def __init__(self, seed=None, strength=(0.08, 0.18), moves=None):
        self.rng = random.Random(seed)
        self.moves = list(moves or MOTIONS)
        self.strength = strength
        self.bag, self.last = [], None

    def next(self, frames):
        if not self.bag:
            self.bag = self.moves[:]
            self.rng.shuffle(self.bag)
            if self.bag[0] == self.last and len(self.bag) > 1:
                self.bag.append(self.bag.pop(0))
        m = self.bag.pop(0)
        self.last = m
        a = self.rng.uniform(*self.strength)
        f = max(1, frames - 1)
        cx, cy = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
        z_in, z_out, z_fix = f"z='1+{a:.3f}*on/{f}'", f"z='{1 + a:.3f}-{a:.3f}*on/{f}'", f"z={1 + a:.3f}"
        return {
            "zoom_in": f"{z_in}:x='{cx}':y='{cy}'",
            "zoom_out": f"{z_out}:x='{cx}':y='{cy}'",
            "pan_right": f"{z_fix}:x='(iw-iw/zoom)*on/{f}':y='{cy}'",
            "pan_left": f"{z_fix}:x='(iw-iw/zoom)*(1-on/{f})':y='{cy}'",
            "pan_up": f"{z_fix}:x='{cx}':y='(ih-ih/zoom)*(1-on/{f})'",
            "pan_down": f"{z_fix}:x='{cx}':y='(ih-ih/zoom)*on/{f}'",
            "push_tl": f"{z_in}:x='(iw-iw/zoom)*0.3':y='(ih-ih/zoom)*0.3'",
            "push_br": f"{z_in}:x='(iw-iw/zoom)*0.7':y='(ih-ih/zoom)*0.7'",
        }[m]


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


def bg_dir(cfg):
    d = sdir(cfg) / "backgrounds"
    d.mkdir(parents=True, exist_ok=True)
    legacy = sdir(cfg) / "background.png"  # früheres Einzelbild übernehmen
    if legacy.exists():
        legacy.replace(d / "bg_00000000-000000.png")
    return d


def backgrounds(cfg):
    """Alle Studio-Bilder (für Kameraschnitte). Leer → Standard-Neonstudio."""
    files = sorted(p for p in bg_dir(cfg).glob("*.png"))
    if files:
        return files
    p = sdir(cfg) / "background_default.png"
    if not p.exists():
        procedural_background(p)
    return [p]


def background(cfg):
    return backgrounds(cfg)[0]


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


def source_path(cfg, slot=1):
    d = sdir(cfg)
    if slot == 2:
        return d / "avatar2_source.png"
    return d / "avatar_source.png" if (d / "avatar_source.png").exists() else d / "avatar_rgba.png"


def choose(cfg, kind, src: Path, slot=1):
    if kind == "avatar":
        if locked(cfg):
            raise RuntimeError("Die Moderatoren sind fixiert – erst im Reiter „Avatar“ entsperren.")
        img = cv2.imread(str(src), cv2.IMREAD_UNCHANGED)
        if img is None:
            raise RuntimeError("Bild konnte nicht gelesen werden")
        if slot == 2:
            out = sdir(cfg) / "avatar2_source.png"
            cv2.imwrite(str(out), img)
            return out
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
    import time as _t
    out = bg_dir(cfg) / f"bg_{_t.strftime('%Y%m%d-%H%M%S')}_{random.randint(100, 999)}.png"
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
    out = sdir(cfg) / "logos" / f"card2_{_slug(name)}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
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
    shadow[sh:sh + ch, sh:sh + cw] = m
    glow = cv2.GaussianBlur(shadow, (0, 0), 12)          # leuchtender Neon-Rand (Eyecatcher)
    card[..., 0], card[..., 1], card[..., 2] = 255, 229, 0
    card[..., 3] = np.clip(glow * 330, 0, 230)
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


GENERIC = {"ai", "ki", "solutions", "solution", "robot", "robots", "roboter", "technology", "technologies", "tech",
           "company", "companies", "startup", "startups", "industry", "artificial", "intelligence", "intelligenz",
           "künstliche", "machine", "learning", "model", "models", "chatbot", "chatbots", "software", "hardware",
           "chip", "chips", "data", "cloud", "future", "zukunft", "research", "scientists", "experts", "humanoid",
           "humanoids", "agents", "agent", "systems", "system", "the", "and", "of", "for", "new"}


def real_entity(e):
    """Nur echte Firmen/Produkte bekommen ein Logo – keine Allgemeinbegriffe wie „AI solutions“."""
    e = str(e).strip()
    if not e or e.lower() in KNOWN:
        return bool(e)
    words = re.findall(r"[\w.+-]+", e)
    if not words or len(words) > 4:
        return False
    if all(w.lower() in GENERIC for w in words):
        return False
    # Eigennamen: jedes Wort beginnt mit Großbuchstabe/Ziffer (z. B. „Figure AI“, „Unitree G1“)
    return all(w[:1].isupper() or w[:1].isdigit() for w in words) and any(w.lower() not in GENERIC for w in words)


def logo_events(cfg, entities, script, words, dur, max_logos=7, show=2.4, per_logo=2):
    """Wann welches Logo erscheint: bei Erwähnung der Firma/des Produkts (Mindestabstand, max. per_logo× je Firma)."""
    names = []
    for e in entities or []:
        e = str(e).strip()
        if not real_entity(e):
            continue
        if e and e.lower() not in [n.lower() for n, _ in names]:
            names.append((e, KNOWN.get(e.lower(), e)))
    low = script.lower()
    for key, q in KNOWN.items():
        if re.search(rf"\b{re.escape(key)}\b", low) and q not in [x for _, x in names]:
            names.append((key, q))
    events, busy_until = [], 0.0
    toks = [re.sub(r"[^\w-]", "", w["word"].lower()) for w in words]
    hits = []
    for name, query in names:
        parts = [w for w in name.lower().split() if w not in GENERIC] or name.lower().split()
        first = re.sub(r"[^\w-]", "", parts[0])
        if not first:
            continue
        hits += [(words[i]["start"], name, query) for i, tk in enumerate(toks) if tk.startswith(first)]
    hits.sort()
    cards, last, count = {}, {}, {}
    for j, (t0, name, query) in enumerate(hits):
        if t0 < busy_until or t0 > dur - 1.0 or t0 - last.get(query, -99) < 6.0:  # gleiche Firma max. alle 6 s
            continue
        if count.get(query, 0) >= per_logo:
            continue
        if query not in cards:
            logo = fetch_logo(cfg, query)
            cards[query] = logo_card(cfg, query, logo) if logo else None
        if not cards[query]:
            continue
        nxt = next((h[0] for h in hits[j + 1:] if h[2] != query), None)
        end = min(dur - 0.2, t0 + show)
        if nxt is not None and nxt - 0.2 < end:  # nächste Firma folgt gleich → kürzer zeigen (Logo-Wechsel)
            end = max(t0 + 1.1, nxt - 0.2)
        events.append({"name": name, "card": cards[query], "start": max(0.0, t0 - 0.15), "end": end})
        last[query] = t0
        count[query] = count.get(query, 0) + 1
        busy_until = end + 0.05
        if len(events) >= max_logos:
            break
    return events


# ---------------------------------------------------------------- Stimme → Moderator-Animation
def voice_commands(audio: Path, path: Path, step=1 / 15, targets=("eq@av",), spans=None):
    """Lautstärke der Stimme → Helligkeit des Moderators (sendcmd-Datei für ffmpeg)."""
    from .highlights import load_audio
    a = load_audio(audio, 16000)
    n = int(16000 * step)
    if len(a) < n:
        path.write_text("0 " + ", ".join(f"{t} contrast 1" for t in targets) + ";\n")
        return path
    frames = a[: len(a) // n * n].reshape(-1, n)
    rms = np.sqrt((frames ** 2).mean(1))
    ref = np.percentile(rms, 95) or 1.0
    level = np.clip(rms / ref, 0, 1)
    smooth = np.convolve(level, np.ones(2) / 2, mode="same")
    # Kontrast statt Helligkeit: Visier/Rüstung leuchten auf, dunkler Hintergrund bleibt dunkel
    def lines():
        for k, v in enumerate(smooth):
            tt = k * step
            parts = []
            for tg in targets:
                # spans: pro Ziel nur in seinen Sprech-Abschnitten leuchten (Duo-Modus); sonst immer
                on = spans is None or tg not in spans or any(a <= tt < b for a, b in spans[tg])
                parts.append(f"{tg} contrast {1 + 0.45 * v * on:.3f}")
            yield f"{tt:.3f} " + ", ".join(parts) + ";\n"
    path.write_text("".join(lines()))
    return path


# ---------------------------------------------------------------- Zusammensetzen
def render(cfg, words, audio: Path, shots, out: Path, hook=None, music=None, logos=(), tag=None, cover=None):
    from .animated import audio_seconds, settings
    from .render import _ass
    dur = audio_seconds(audio)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".tmp.mp4")
    ass = out.with_suffix(".ass")
    cmds = out.with_suffix(".cmd")
    # während des Startbilds keine Untertitel (der große Hook-Text ersetzt sie)
    _ass([w for w in words if not cover or w["start"] >= 1.9], 0, dur, ass, cfg["clips"].get("subtitle_style", "bold"),
         hook if cfg["clips"].get("hook_overlay", True) and not cover else None, cfg["clips"].get("hook_seconds", 3),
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
    seg, cam = [], Camera()
    for i, s in enumerate(shots):
        d = max(0.3, s["dur"])
        fr = max(2, int(round(d * FPS)))
        if s["kind"] == "image":
            k = add("-i", str(s["path"]))
            zp = cam.next(fr)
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
                  f"[{cur}][lg{j}]overlay=x={px}+({pw}-w)/2:y='{py}+({ph}-h)/2+max(0,100*(1-(t-{st:.2f})/0.28))':"
                  f"enable='between(t,{st:.2f},{en:.2f})'[l{j}]")
        cur = f"l{j}"
    # Moderator unten: Helligkeit folgt der Stimme, leichtes Wippen
    av = avatar_path(cfg)
    if av:
        voice_commands(audio, cmds)
        k = add("-loop", "1", "-t", f"{dur:.3f}", "-i", str(av))
        ch.append(f"[{k}:v]format=yuva420p,sendcmd=f='{esc(cmds)}',eq@av=contrast=1[avt];"
                  f"[{cur}][avt]overlay=x=0:y='{H - AVATAR_H}+7*sin(2*PI*t/2.6)':shortest=1[a1]")
        cur = "a1"
    ch.append(f"[{cur}]ass='{esc(ass)}',drawbox=x=0:y=ih-14:w=iw*t/{dur:.3f}:h=14:color=0x00e5ff@0.9:t=fill"
              + ("[pre]" if cover else "[v]"))
    if cover:  # Eyecatcher-Startbild über die ersten Sekunden (= Vorschaubild im Feed)
        from . import cover as _cov
        ch.append(_cov.ffmpeg_overlay(add(*_cov.input_args(cover)), "pre", "v"))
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


# ---------------------------------------------------------------- 🎥 YouTuber-Layout
# Moderator spricht groß im Bild (A), dazwischen bildschirmfüllende Zwischenbilder/-videos (B) mit kleinem
# Moderator in der Ecke, Zoom-Schnitte (normal ↔ nah). Duo: zwei Moderatoren im Wechsel, Einstieg mit beiden (T).
# Mehrere Studio-Bilder → bei jedem Moderator-Abschnitt ein anderes (wirkt wie Kameraschnitte).
PIP = 300
PIP_POS = (W - PIP - 36, 1560)
PRES_CAPTION_Y = 1480


def _soft_alpha(img, top=220, side=140):
    """BGRA mit weichen Rändern oben/seitlich (für Bilder ohne Transparenz)."""
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGRA)
    if img.shape[2] == 4:
        return img
    img = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
    h, w = img.shape[:2]
    a = np.ones((h, w), np.float32)
    top, side = min(top, h // 3), min(side, w // 4)
    a[:top] *= np.linspace(0, 1, top)[:, None]
    a[:, :side] *= np.linspace(0, 1, side)[None, :]
    a[:, -side:] *= np.linspace(1, 0, side)[None, :]
    img[..., 3] = (a * 255).astype(np.uint8)
    return img


MOUTH_LEVELS = (0.0, 0.25, 0.5, 0.75, 1.0)   # Mundöffnung je Stufe (0 = geschlossen)


def detect_mouth(img):
    """Gesicht suchen (OpenCV) → geschätzte Mundmitte und -breite, relativ zur Bildgröße. None, wenn kein Gesicht."""
    g = cv2.cvtColor(img[..., :3] if img.ndim == 3 else img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    h, w = g.shape[:2]
    s = 640 / max(h, w)
    small = cv2.resize(g, (int(w * s), int(h * s)))
    cas = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    faces = cas.detectMultiScale(small, 1.1, 4, minSize=(40, 40))
    if not len(faces):
        return None
    x, y, fw, fh = max(faces, key=lambda f: f[2] * f[3])
    return {"x": float((x + fw / 2) / s / w), "y": float((y + fh * 0.79) / s / h), "w": float(fw * 0.40 / s / w),
            "auto": True}


def mouth_cfg(cfg, slot, img=None):
    """Mund-Einstellung eines Moderators: manuell gesetzt, sonst automatisch erkannt. Modus: auto|mouth|glow."""
    a = cfg.get("animated") or {}
    mode = a.get(f"speak{slot}", "auto")
    if mode == "glow":
        return None
    m = a.get(f"mouth{slot}")
    if m and all(k in m for k in ("x", "y", "w")):
        return {**m, "auto": False}
    if img is None:
        src = source_path(cfg, slot)
        img = cv2.imread(str(src), cv2.IMREAD_UNCHANGED) if src.exists() else None
    return detect_mouth(img) if img is not None else None


def open_mouth(img, m, level):
    """Mund öffnen: Unterkiefer nach unten verschieben (Warp) und Mundinnenraum dunkel einzeichnen."""
    if level <= 0:
        return img
    h, w = img.shape[:2]
    mx, my, mw = m["x"] * w, m["y"] * h, max(8.0, m["w"] * w)
    d = level * 0.38 * mw                        # Öffnung in Pixeln
    R = mw * 1.7                                 # Einflussbereich nach unten (Kinn)
    x0, x1 = int(max(0, mx - 1.6 * mw)), int(min(w, mx + 1.6 * mw))
    y0, y1 = int(max(0, my - 2)), int(min(h, my + R * 1.4))
    if x1 <= x0 or y1 <= y0:
        return img
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    fx = np.exp(-((xx - mx) / (0.85 * mw)) ** 2)
    rel = np.clip((yy - my) / R, 0, 1.4)
    fall = np.where(rel < 1.0, 1.0, np.clip(1 - (rel - 1.0) / 0.4, 0, 1))
    shift = d * fx * fall * (yy >= my)
    out = img.copy()
    out[y0:y1, x0:x1] = cv2.remap(img, xx, (yy - shift).astype(np.float32), cv2.INTER_LINEAR,
                                  borderMode=cv2.BORDER_REPLICATE)
    # Mundinnenraum: dunkles Oval mit weichem Rand, oben eine helle Zahnkante
    mask = np.zeros((h, w), np.float32)
    cv2.ellipse(mask, (int(mx), int(my + d * 0.5)), (int(mw * 0.42), max(1, int(d * 0.5))), 0, 0, 360, 1.0, -1, cv2.LINE_AA)
    mask = cv2.GaussianBlur(mask, (0, 0), max(1.0, mw * 0.03))
    inner = np.zeros_like(out[..., :3], dtype=np.float32)
    inner[:] = (35, 18, 45)
    teeth = np.zeros((h, w), np.float32)
    cv2.ellipse(teeth, (int(mx), int(my + d * 0.18)), (int(mw * 0.30), max(1, int(d * 0.16))), 0, 180, 360, 1.0, -1, cv2.LINE_AA)
    teeth = cv2.GaussianBlur(teeth, (0, 0), max(1.0, mw * 0.02)) * mask * 0.85
    rgb = out[..., :3].astype(np.float32)
    rgb = rgb * (1 - mask[..., None]) + inner * mask[..., None]
    rgb = rgb * (1 - teeth[..., None]) + 235 * teeth[..., None]
    out[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    return out


def _derive(img, slot, d, suffix=""):
    """Aus einem Moderator-Bild die vier Darstellungen erzeugen (Vollbild, nah, Duo-Hälfte, Eckbild)."""
    out = {}
    for name, tw, cw in (("full", int(W * 1.15), W), ("close", int(W * 1.6), W), ("half", 1020, 620)):
        th = int(img.shape[0] * tw / img.shape[1])
        big = cv2.resize(img, (tw, th), interpolation=cv2.INTER_AREA)
        x0 = (tw - cw) // 2
        big = big[:, x0:x0 + cw]
        if th > H:
            big, th = big[:H], H
        big = _soft_alpha(big, top=220 if name != "half" else 160, side=140 if name != "half" else 90)
        p = d / f"pres{slot}_{name}{suffix}.png"
        cv2.imwrite(str(p), big)
        out[name], out[f"{name}_y"] = p.name, H - th
        out[f"{name}_map"] = [tw / img.shape[1], x0, 0]   # Bildkoordinate → Darstellung: x*s-ox, y*s-oy
    h, w = img.shape[:2]
    side = int(min(w, h) * 0.62)
    x0, y0 = (w - side) // 2, int(h * 0.04)
    sq = img[y0:y0 + side, x0:x0 + side]
    if sq.shape[2] == 4:
        a = sq[..., 3:4] / 255.0
        sq = (sq[..., :3] * a + np.array([60, 25, 8]) * (1 - a)).astype(np.uint8)
    sq = cv2.resize(sq, (PIP, PIP), interpolation=cv2.INTER_AREA)
    pip = np.zeros((PIP, PIP, 4), np.uint8)
    pip[..., :3] = sq
    mask = np.zeros((PIP, PIP), np.uint8)
    cv2.circle(mask, (PIP // 2, PIP // 2), PIP // 2 - 8, 255, -1, cv2.LINE_AA)
    pip[..., 3] = mask
    ring = (255, 229, 0, 255) if slot == 1 else (220, 80, 255, 255)  # Farbe je Moderator
    cv2.circle(pip, (PIP // 2, PIP // 2), PIP // 2 - 6, ring, 8, cv2.LINE_AA)
    cv2.imwrite(str(d / f"pres{slot}_pip{suffix}.png"), pip)
    out["pip"] = f"pres{slot}_pip{suffix}.png"
    out["pip_map"] = [PIP / side, x0 * PIP / side, y0 * PIP / side]
    return out


def presenter_assets(cfg, slot=1):
    """Moderator in Vollbild, Nahaufnahme, Duo-Hälfte + rundes Eckbild – bei Gesichtern zusätzlich in
    mehreren Mundstellungen („levels“: Liste je Darstellung). Mit Cache."""
    d = sdir(cfg)
    src = source_path(cfg, slot)
    if not src.exists():
        return None
    img = None
    meta_p = d / f"presenter{slot}.json"
    a = cfg.get("animated") or {}
    sig = json.dumps([int(src.stat().st_mtime), a.get(f"speak{slot}", "auto"), a.get(f"mouth{slot}")], sort_keys=True)
    keys = ("full", "close", "half", "pip")
    if meta_p.exists():
        meta = json.loads(meta_p.read_text())
        if meta.get("sig") == sig and "full_map" in meta and all((d / meta.get(k, "-")).exists() for k in keys):
            return _resolve(meta, d)
    img = cv2.imread(str(src), cv2.IMREAD_UNCHANGED)
    if img is None:
        return None
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    out = _derive(img, slot, d)
    m = mouth_cfg(cfg, slot, img)
    out["mouth"] = m
    out["levels"] = {}
    out["lipsync"] = bool(m) and a.get(f"speak{slot}", "auto") in ("auto", "lipsync")
    if m and not out["lipsync"]:  # einfacher Mund: Mundstellungen vorberechnen
        lv = {k: [out[k]] for k in keys}
        for i, lev in enumerate(MOUTH_LEVELS[1:], 1):
            o = _derive(open_mouth(img, m, lev), slot, d, f"_m{i}")
            for k in keys:
                lv[k].append(o[k])
        out["levels"] = lv
    out["sig"] = sig
    meta_p.write_text(json.dumps(out))
    return _resolve(out, d)


def _resolve(meta, d):
    keys = ("full", "close", "half", "pip")
    r = {k: (d / v if k in keys else v) for k, v in meta.items()}
    r["levels"] = {k: [d / x for x in v] for k, v in (meta.get("levels") or {}).items()}
    return r


def mouth_timeline(audio: Path, spans=None, fps=FPS):
    """Mundstufe pro Bild aus der Lautstärke (nur innerhalb der Sprech-Abschnitte dieses Moderators)."""
    from .highlights import load_audio
    a = load_audio(audio, 16000)
    n = int(16000 / fps)
    frames = max(1, len(a) // n)
    env = np.sqrt((a[: frames * n].reshape(frames, n) ** 2).mean(1)) if len(a) >= n else np.zeros(1)
    ref = np.percentile(env, 92) or 1.0
    lvl = np.clip(env / ref, 0, 1)
    lvl = np.convolve(lvl, [0.25, 0.5, 0.25], mode="same")  # weicher, aber nicht träge
    steps = np.round(lvl * (len(MOUTH_LEVELS) - 1)).astype(int)
    steps[lvl < 0.12] = 0
    if spans is not None:
        t = np.arange(len(steps)) / fps
        on = np.zeros(len(steps), bool)
        for a_, b_ in spans:
            on |= (t >= a_) & (t < b_)
        steps[~on] = 0
    return steps


def mouth_concat(files, steps, path: Path, fps=FPS):
    """Concat-Liste (ffmpeg) aus Mundstufen: gleiche Stufen hintereinander werden zusammengefasst.
    Absolute Pfade – ffmpeg löst relative Pfade relativ zum Ordner der Liste auf."""
    files = [str(Path(f).resolve()).replace("'", "'\\''") for f in files]
    lines, i = [], 0
    while i < len(steps):
        j = i
        while j < len(steps) and steps[j] == steps[i]:
            j += 1
        lines.append(f"file '{files[int(steps[i])]}'\nduration {(j - i) / fps:.4f}\n")
        i = j
    lines.append(f"file '{files[int(steps[-1])]}'\n")
    path.write_text("".join(lines))
    return path


def plan_roles(n):
    """Rhythmus: Moderator (Hook) → 2 Zwischenbilder → Moderator → … → Moderator (Schlussfrage)."""
    if n <= 1:
        return ["A"] * n
    if n == 2:
        return ["A", "B"]
    roles, pattern = ["A"], ["B", "B", "A"]
    for i in range(1, n - 1):
        roles.append(pattern[(i - 1) % 3])
    roles.append("A" if n >= 4 else "B")
    return roles


def _enable(spans):
    return "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in spans) or "0"


def render_presenter(cfg, words, audio: Path, segs, out: Path, hook=None, music=None, logos=(), tag=None,
                     cover=None):
    """segs: [{"role": "A"|"B"|"T", "dur", "speaker": 1|2, "kind": "image"|"video", "path"}] (zeitlich geordnet).
    A = Sprecher groß, B = Zwischenbild mit Sprecher im Eckbild, T = beide Moderatoren zusammen (Duo)."""
    from .animated import audio_seconds, settings
    from .render import _ass
    slots = sorted({int(s.get("speaker", 1)) for s in segs} | ({1, 2} if any(s["role"] == "T" for s in segs) else set()))
    assets = {sl: presenter_assets(cfg, sl) for sl in slots}
    if not all(assets.values()):
        raise RuntimeError("Moderator fehlt (Reiter „Avatar“).")
    dur = audio_seconds(audio)
    total = sum(s["dur"] for s in segs)
    if segs and abs(total - dur) > 0.05:
        segs[-1]["dur"] += dur - total
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp, ass, cmds = out.with_name(out.stem + ".tmp.mp4"), out.with_suffix(".ass"), out.with_suffix(".cmd")
    # während des Startbilds keine Untertitel (der große Hook-Text ersetzt sie)
    _ass([w for w in words if not cover or w["start"] >= 1.9], 0, dur, ass, cfg["clips"].get("subtitle_style", "bold"),
         hook if cfg["clips"].get("hook_overlay", True) and not cover else None, cfg["clips"].get("hook_seconds", 3),
         margin_v=H - PRES_CAPTION_Y, tag=tag)
    esc = lambda p: str(p).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")  # noqa: E731
    inputs, ch = [], []

    def add(*args):
        inputs.extend(args)
        return sum(1 for x in inputs if x == "-i") - 1

    # Zeitspannen je Darstellung
    spans = {sl: {"full": [], "close": [], "pip": [], "half": [], "talk": []} for sl in slots}
    b_spans, t, a_idx = [], 0.0, 0
    for s in segs:
        sp, sl = (t, t + s["dur"]), int(s.get("speaker", 1))
        spans[sl]["talk"].append(sp)
        if s["role"] == "A":
            first, second = ("close", "full") if a_idx % 2 == 0 else ("full", "close")  # Hook nah, dann abwechselnd
            if s["dur"] > 3.5:  # langer Abschnitt → Zoom-Schnitt in der Mitte (Empfehlung: alle 2–4 s etwas Neues)
                mid = t + s["dur"] / 2
                spans[sl][first].append((t, mid))
                spans[sl][second].append((mid, t + s["dur"]))
            else:
                spans[sl][first].append(sp)
            a_idx += 1
        elif s["role"] == "T":
            for x in slots:
                spans[x]["half"].append(sp)
        else:
            spans[sl]["pip"].append(sp)
            b_spans.append(sp)
        t += s["dur"]
    work = out.with_suffix("")  # Hilfsdateien (Concat-Listen, Lippen-Videos) neben dem Ausgabe-Video
    lists = []
    # 🎬 Bewegungs-Clips (echte Gestik/Mimik) + KI-Lippen → durchgehendes Moderator-Video
    motions = {}
    from . import motion, robot3d
    for sl in slots:  # 🤖 3D-Moderator (Blender) hat Vorrang vor hochgeladenen Clips
        if not robot3d.active(cfg, sl):
            continue
        try:
            print(f"   🤖 Moderator {sl}: 3D-Moderator mit LED-Mund …")
            mp, med = robot3d.render_base(cfg, sl, audio, spans[sl]["talk"], Path(f"{work}_robot{sl}.mp4"), fps=FPS)
            motions[sl] = (mp, med)
            lists.append(mp)
        except Exception as ex:  # noqa: BLE001
            print(f"   ⚠ 3D-Moderator {sl}: {str(ex)[:160]}")
    for sl in slots:
        if sl in motions or not motion.clips(cfg, sl):
            continue
        for lips in (True, False):
            try:
                print(f"   🎬 Moderator {sl}: Bewegung + Lippen werden berechnet …" if lips else
                      f"   🎬 Moderator {sl}: Bewegung ohne Lippen …")
                mp, med = motion.render_base(cfg, sl, audio, spans[sl]["talk"], Path(f"{work}_motion{sl}.mp4"),
                                             fps=FPS, lips=lips,
                                             sharp_spans=spans[sl]["full"] + spans[sl]["close"] + spans[sl]["half"])
                motions[sl] = (mp, med)
                lists.append(mp)
                break
            except Exception as ex:  # noqa: BLE001
                print(f"   ⚠ Bewegungs-Video (Moderator {sl}): {str(ex)[:160]}")
    # 🗣 KI-Lippensynchron: Gesichtsausschnitt-Video pro Moderator (nur in seinen Sprech-Abschnitten)
    patches = {}
    for sl in slots:
        if not assets[sl].get("lipsync") or sl in motions:
            continue
        try:
            from . import lipsync
            src = cv2.imread(str(source_path(cfg, sl)), cv2.IMREAD_UNCHANGED)
            pp, rect = lipsync.make_patch(cfg, src, assets[sl]["mouth"], audio, Path(f"{work}_lips{sl}.mp4"),
                                          spans=spans[sl]["talk"], fps=FPS)
            patches[sl] = (pp, rect)
            lists.append(pp)
        except Exception as ex:  # noqa: BLE001
            print(f"   ⚠ KI-Lippensynchron (Moderator {sl}) nicht möglich: {str(ex)[:160]} – stattdessen Leuchten")
    # Leuchten nur bei Moderatoren ohne Mund (Helm/Visier); mit Gesicht bewegt sich stattdessen der Mund
    targets, talk = [], {}
    for sl in slots:
        if assets[sl].get("levels") or sl in patches or sl in motions:
            continue
        for v in ("full", "close", "pip", "half"):
            targets.append(f"eq@{v}{sl}")
            talk[f"eq@{v}{sl}"] = spans[sl]["talk"]
    voice_commands(audio, cmds, targets=tuple(targets) or ("eq@none",), spans=talk)
    steps = {sl: mouth_timeline(audio, spans[sl]["talk"]) for sl in slots if assets[sl].get("levels")}

    def avatar_input(sl, v):
        """Moderator-Darstellung als Eingang (Filter-Label, Vorfilter): Bewegungs-Video, KI-Lippen, Mundstufen
        oder Standbild."""
        if sl in motions:
            mp, (bx0, by0, bx1, by1) = motions[sl]
            fx, fy, fw = (bx0 + bx1) / 2, (by0 + by1) / 2, bx1 - bx0
            k = add("-i", str(mp))
            cl = lambda v_, lo, hi: int(max(lo, min(hi, v_)))  # noqa: E731
            if v == "close":
                z = 1.3
                return f"[{k}:v]", (f"scale={int(W * z)}:{int(H * z)},crop={W}:{H}:{cl(fx * z - W / 2, 0, W * z - W)}:"
                                    f"{cl(fy * z - H * 0.36, 0, H * z - H)},setsar=1,")
            if v == "half":
                return f"[{k}:v]", f"crop={W // 2}:{H}:{cl(fx - W / 4, 0, W / 2)}:0,setsar=1,"
            if v == "pip":
                side = cl(fw * 2.6, 120, W)
                d_ = sdir(cfg)
                mask, ring = d_ / "pip_mask.png", d_ / f"pip_ring{sl}.png"
                m_ = np.zeros((PIP, PIP), np.uint8)
                cv2.circle(m_, (PIP // 2, PIP // 2), PIP // 2 - 4, 255, -1, cv2.LINE_AA)
                cv2.imwrite(str(mask), m_)
                r_ = np.zeros((PIP, PIP, 4), np.uint8)
                cv2.circle(r_, (PIP // 2, PIP // 2), PIP // 2 - 6, (255, 229, 0, 255) if sl == 1 else (220, 80, 255, 255),
                           8, cv2.LINE_AA)
                cv2.imwrite(str(ring), r_)
                mi = add("-loop", "1", "-t", f"{dur:.3f}", "-i", str(mask))
                ri = add("-loop", "1", "-t", f"{dur:.3f}", "-i", str(ring))
                L = f"mv{sl}pip"
                ch.append(f"[{k}:v]crop={side}:{side}:{cl(fx - side / 2, 0, W - side)}:{cl(fy - side * 0.45, 0, H - side)},"
                          f"scale={PIP}:{PIP},setsar=1,format=rgba[{L}c];[{mi}:v]format=gray,scale={PIP}:{PIP}[{L}m];"
                          f"[{L}c][{L}m]alphamerge[{L}a];[{L}a][{ri}:v]overlay=0:0:format=auto[{L}]")
                return f"[{L}]", ""
            return f"[{k}:v]", "setsar=1,"
        if sl in patches and assets[sl].get(f"{v}_map"):
            pp, (px0, py0, px1, py1) = patches[sl]
            s, ox, oy = assets[sl][f"{v}_map"]
            k = add("-loop", "1", "-framerate", str(FPS), "-t", f"{dur:.3f}", "-i", str(assets[sl][v]))
            p = add("-i", str(pp))
            L = f"ls{sl}{v}"
            pw, ph = max(2, round((px1 - px0) * s)), max(2, round((py1 - py0) * s))
            ch.append(f"[{k}:v]format=rgba,split[{L}a][{L}b];[{L}b]alphaextract[{L}al];"
                      f"[{p}:v]scale={pw}:{ph}:flags=bicubic,format=rgba[{L}p];"
                      f"[{L}a][{L}p]overlay=x={round(px0 * s - ox)}:y={round(py0 * s - oy)}:format=rgb:"
                      f"eof_action=repeat[{L}o];[{L}o][{L}al]alphamerge[{L}]")
            return f"[{L}]", ""
        lv = assets[sl].get("levels", {}).get(v)
        if lv and sl in steps:
            lp = mouth_concat([str(x) for x in lv], steps[sl], Path(f"{work}_m{sl}{v}.txt"))
            lists.append(lp)
            return f"[{add('-f', 'concat', '-safe', '0', '-i', str(lp))}:v]", "fps=%d," % FPS
        return f"[{add('-loop', '1', '-t', f'{dur:.3f}', '-i', str(assets[sl][v]))}:v]", ""
    # Hintergrund: Kameraschnitte – bei jedem Moderator-/Duo-Abschnitt das nächste Studio-Bild
    bgs = backgrounds(cfg)
    lbls, cam_i = [], 0
    cam = Camera()                                        # Zwischenbilder: kräftige, wechselnde Bewegungen
    bgcam = Camera(strength=(0.03, 0.06), moves=["zoom_in", "zoom_out", "pan_left", "pan_right"])
    for i, s in enumerate(segs):
        d = max(0.1, s["dur"])
        fr = max(2, int(round(d * FPS)))
        img = bgs[cam_i % len(bgs)]
        if s["role"] != "B":
            cam_i += 1
        k = add("-i", str(img))
        ch.append(f"[{k}:v]scale={int(W * 1.1)}:{int(H * 1.1)}:force_original_aspect_ratio=increase,"
                  f"crop={int(W * 1.1)}:{int(H * 1.1)},zoompan={bgcam.next(fr)}:"
                  f"d={fr}:s={W}x{H}:fps={FPS},setsar=1,trim=duration={d:.3f},setpts=PTS-STARTPTS[g{i}]")
        lbls.append(f"[g{i}]")
    ch.append("".join(lbls) + f"concat=n={len(lbls)}:v=1:a=0,sendcmd=f='{esc(cmds)}'[bg]")
    cur, bob = "bg", "6*sin(2*PI*t/2.6)"
    for sl in slots:
        a = assets[sl]
        for v in ("full", "close"):
            if not spans[sl][v]:
                continue
            src_l, pre = avatar_input(sl, v)
            yy = "0" if sl in motions else f"'{a[v + '_y']}+{bob}'"
            ch.append(f"{src_l}{pre}format=yuva420p,eq@{v}{sl}=contrast=1[{v}{sl}];"
                      f"[{cur}][{v}{sl}]overlay=x=0:y={yy}:enable='{_enable(spans[sl][v])}'[c_{v}{sl}]")
            cur = f"c_{v}{sl}"
        if spans[sl]["half"]:  # Duo-Bild: Moderator 1 links, Moderator 2 rechts
            src_l, pre = avatar_input(sl, "half")
            x = (0 if sl == 1 else W // 2) if sl in motions else (-50 if sl == 1 else W - 570)
            yy = "0" if sl in motions else f"'{a['half_y']}+{bob}'"
            ch.append(f"{src_l}{pre}format=yuva420p,eq@half{sl}=contrast=1[half{sl}];"
                      f"[{cur}][half{sl}]overlay=x={x}:y={yy}:enable='{_enable(spans[sl]['half'])}'[c_half{sl}]")
            cur = f"c_half{sl}"
    if b_spans:  # Zwischenbilder über die ganze Länge (sonst schwarz und ausgeblendet)
        seg_lbls = []
        for i, s in enumerate(segs):
            d = max(0.1, s["dur"])
            fr = max(2, int(round(d * FPS)))
            if s["role"] == "B" and s.get("kind") == "image":
                k = add("-i", str(s["path"]))
                zp = cam.next(fr)
                ch.append(f"[{k}:v]scale={int(W * 1.5)}:{int(H * 1.5)}:force_original_aspect_ratio=increase,"
                          f"crop={int(W * 1.5)}:{int(H * 1.5)},zoompan={zp}:d={fr}:s={W}x{H}:fps={FPS},setsar=1,"
                          f"trim=duration={d:.3f},setpts=PTS-STARTPTS[t{i}]")
            elif s["role"] == "B" and s.get("kind") == "video":
                k = add("-stream_loop", "-1", "-t", f"{d + 0.05:.3f}", "-i", str(s["path"]))
                ch.append(f"[{k}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,"
                          f"fps={FPS},trim=duration={d:.3f},setpts=PTS-STARTPTS[t{i}]")
            else:
                k = add("-f", "lavfi", "-t", f"{d:.3f}", "-i", f"color=c=black:s={W}x{H}:r={FPS}")
                ch.append(f"[{k}:v]setsar=1[t{i}]")
            seg_lbls.append(f"[t{i}]")
        ch.append("".join(seg_lbls) + f"concat=n={len(seg_lbls)}:v=1:a=0[btr]")
        ch.append(f"[{cur}][btr]overlay=0:0:enable='{_enable(b_spans)}'[c_b]")
        cur = "c_b"
        for sl in slots:
            if not spans[sl]["pip"]:
                continue
            src_l, pre = avatar_input(sl, "pip")
            ch.append(f"{src_l}{pre}format=yuva420p,eq@pip{sl}=contrast=1[pip{sl}];"
                      f"[{cur}][pip{sl}]overlay=x={PIP_POS[0]}:y='{PIP_POS[1]}+4*sin(2*PI*t/2.6)':"
                      f"enable='{_enable(spans[sl]['pip'])}'[c_pip{sl}]")
            cur = f"c_pip{sl}"
    for j, ev in enumerate(logos):
        k = add("-loop", "1", "-t", f"{dur:.3f}", "-i", str(ev["card"]))
        st, en = ev["start"], ev["end"]
        ch.append(f"[{k}:v]format=rgba,fade=t=in:st={st:.2f}:d=0.25:alpha=1,"
                  f"fade=t=out:st={max(st, en - 0.3):.2f}:d=0.3:alpha=1[lg{j}];"
                  f"[{cur}][lg{j}]overlay=x=(W-w)/2:y='440+max(0,140*(1-(t-{st:.2f})/0.28))':"
                  f"enable='between(t,{st:.2f},{en:.2f})'[l{j}]")
        cur = f"l{j}"
    ch.append(f"[{cur}]ass='{esc(ass)}',drawbox=x=0:y=ih-14:w=iw*t/{dur:.3f}:h=14:color=0x00e5ff@0.9:t=fill"
              + ("[pre]" if cover else "[v]"))
    if cover:  # Eyecatcher-Startbild über die ersten Sekunden (= Vorschaubild im Feed)
        from . import cover as _cov
        ch.append(_cov.ffmpeg_overlay(add(*_cov.input_args(cover)), "pre", "v"))
    vi = add("-i", str(audio))
    amap = f"{vi}:a"
    if music:
        vol = max(0.02, min(0.5, settings(cfg)["music_volume"]))
        mi = add("-stream_loop", "-1", "-i", str(music))
        ch.append(f"[{mi}:a]volume={vol},afade=t=in:d=1,afade=t=out:st={max(0, dur - 1.5):.2f}:d=1.5,"
                  f"atrim=duration={dur:.3f}[mus];[{vi}:a][mus]amix=inputs=2:duration=first:normalize=0[aud]")
        amap = "[aud]"
    cmd = ["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(ch), "-map", "[v]", "-map", amap,
           "-t", f"{dur:.3f}", "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(tmp)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    for f in (ass, cmds, *lists):
        f.unlink(missing_ok=True)
    if r.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("Rendern (YouTuber-Layout) fehlgeschlagen: " + r.stderr.strip()[-400:])
    tmp.replace(out)
    return out, dur
