"""Eyecatcher-Startbild: die ersten ~2 Sekunden des Shorts (= Vorschaubild im Feed).

Großer Hook-Text in einer kräftigen Schrift, ein Schlüsselwort farbig hervorgehoben, Signal-Aufkleber
(„NEU“, „BREAKING“ …), optional das Logo der Firma. Layout, Farbe und Aufkleber wechseln von Short zu Short
(fester Zufall pro Story + Sprache), damit nicht jeder Short gleich aussieht.
"""
import random
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
FONT = Path(__file__).parent / "assets" / "fonts" / "Anton-Regular.ttf"
SHOW, FADE = 1.8, 0.3   # Sekunden sichtbar, Ausblenden

PALETTES = [  # (Akzent, Text auf Akzent)
    ((255, 230, 0), (10, 10, 10)), ((0, 229, 255), (5, 15, 25)), ((255, 45, 85), (255, 255, 255)),
    ((163, 255, 18), (10, 10, 10)), ((255, 138, 0), (10, 10, 10)), ((255, 60, 240), (255, 255, 255)),
]
BADGES = {"en": ["BREAKING", "JUST IN", "NEW", "WAIT, WHAT?", "NO WAY", "HUGE"],
          "de": ["NEU", "EILMELDUNG", "KRASS", "GERADE PASSIERT", "WAS?!", "WAHNSINN"]}
STYLES = ["top", "sticker", "bottom", "frame"]
_STOP = {"the", "a", "an", "is", "are", "and", "or", "of", "to", "in", "on", "for", "this", "that", "just", "your",
         "you", "it", "its", "der", "die", "das", "ein", "eine", "ist", "und", "oder", "von", "zu", "im", "in", "auf",
         "für", "dein", "deine", "du", "es", "jetzt", "wie", "was", "mit"}


def _font(size):
    try:
        return ImageFont.truetype(str(FONT), size)
    except OSError:  # Schrift fehlt → Systemschrift
        for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                  "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"):
            if Path(p).exists():
                return ImageFont.truetype(p, size)
        return ImageFont.load_default()


def key_word(words, entities=()):
    """Das Wort, das farbig hervorgehoben wird: Zahl > Firmen-/Produktname > längstes Wort."""
    clean = [re.sub(r"[^\wÄÖÜäöüß$%€.+-]", "", w) for w in words]
    for i, w in enumerate(clean):
        if re.search(r"\d", w):
            return i
    ents = {e.lower() for e in entities or ()}
    for i, w in enumerate(clean):
        if w.lower() in ents or any(w.lower() in e.split() for e in ents):
            return i
    cand = [(len(w), i) for i, w in enumerate(clean) if w.lower() not in _STOP]
    return max(cand)[1] if cand else 0


def _wrap(draw, words, font, max_w):
    lines, cur = [], []
    for i, w in enumerate(words):
        test = " ".join(x for _, x in cur + [(i, w)])
        if cur and draw.textlength(test, font=font) > max_w:
            lines.append(cur)
            cur = [(i, w)]
        else:
            cur.append((i, w))
    if cur:
        lines.append(cur)
    return lines


def _fit(draw, words, max_w, max_lines, start=190, stop=90):
    for size in range(start, stop - 1, -6):
        f = _font(size)
        lines = _wrap(draw, words, f, max_w)
        if len(lines) <= max_lines and all(draw.textlength(w, font=f) <= max_w for w in words):
            return f, lines, size
    f = _font(stop)
    return f, _wrap(draw, words, f, max_w), stop


def _text_block(img, lines, font, size, x0, y0, align, accent, key, fill=(255, 255, 255), stroke=(0, 0, 0),
                hl_box=False, hl_text=(10, 10, 10), max_w=W):
    """Zeilen zeichnen; Schlüsselwort in Akzentfarbe (oder als farbiger Kasten). Rückgabe: Höhe."""
    d = ImageDraw.Draw(img)
    lh = int(size * 1.08)
    sw = max(4, size // 14)
    for n, line in enumerate(lines):
        txt = " ".join(w for _, w in line)
        lw = d.textlength(txt, font=font)
        x = x0 if align == "left" else x0 + (max_w - lw) / 2
        y = y0 + n * lh
        for i, w in line:
            ww = d.textlength(w, font=font)
            if i == key and hl_box:
                pad = size * 0.08
                d.rectangle([x - pad, y + size * 0.08, x + ww + pad, y + size * 1.12], fill=accent)
                d.text((x, y), w, font=font, fill=hl_text)
            else:
                d.text((x, y), w, font=font, fill=accent if i == key else fill, stroke_width=sw, stroke_fill=stroke)
            x += ww + d.textlength(" ", font=font)
    return len(lines) * lh


def _badge(img, text, x, y, accent, on_accent, size=64, angle=0):
    f = _font(size)
    d = ImageDraw.Draw(img)
    tw = d.textlength(text, font=f)
    pw, ph = int(tw + size * 0.9), int(size * 1.45)
    b = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    bd = ImageDraw.Draw(b)
    bd.rounded_rectangle([0, 0, pw - 1, ph - 1], radius=ph // 2, fill=accent + (255,))
    bd.text((size * 0.45, size * 0.12), text, font=f, fill=on_accent)
    if angle:
        b = b.rotate(angle, expand=True, resample=Image.BICUBIC)
    sh = Image.new("RGBA", b.size, (0, 0, 0, 0))
    sh.paste((0, 0, 0, 140), mask=b.split()[3])
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(10)), (int(x) + 6, int(y) + 10))
    img.alpha_composite(b, (int(x), int(y)))
    return b.size


def _gradient(h, top_alpha, bottom_alpha, flip=False):
    g = Image.linear_gradient("L").resize((W, h))
    g = g.point(lambda v: int(top_alpha + (bottom_alpha - top_alpha) * v / 255))
    if flip:
        g = g.transpose(Image.FLIP_TOP_BOTTOM)
    layer = Image.new("RGBA", (W, h), (0, 0, 0, 0))
    layer.putalpha(g)
    return layer


def _logo(img, logo_path, x, y, size=200):
    try:
        lg = Image.open(logo_path).convert("RGBA")
    except Exception:  # noqa: BLE001
        return
    lg.thumbnail((size, size), Image.LANCZOS)
    img.alpha_composite(lg, (int(x), int(y)))


def make(out: Path, hook: str, lang="en", seed="", entities=(), logo=None, title=""):
    """Startbild als transparentes PNG (1080×1920) erzeugen. Rückgabe: Pfad."""
    text = (hook or title or "").strip().strip('"„“').upper()
    text = re.sub(r"\s+", " ", text)[:70] or "WAIT…"
    words = text.split(" ")
    rnd = random.Random(f"{seed}|{lang}")
    style = rnd.choice(STYLES)
    accent, on_accent = rnd.choice(PALETTES)
    badge = rnd.choice(BADGES.get(lang, BADGES["en"]))
    key = key_word(words, entities)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # leichte Vignette: Motiv bleibt sichtbar, Text springt heraus
    vig = Image.new("L", (W, H), 0)
    ImageDraw.Draw(vig).rectangle([0, 0, W, H], outline=150, width=170)
    img.alpha_composite(Image.merge("RGBA", (*[Image.new("L", (W, H), 0)] * 3, vig.filter(ImageFilter.GaussianBlur(120)))))
    margin = 70
    if style == "top":
        img.alpha_composite(_gradient(980, 215, 0), (0, 0))
        _badge(img, badge, margin, 150, accent, on_accent, 62)
        f, lines, size = _fit(d, words, W - 2 * margin, 4)
        _text_block(img, lines, f, size, margin, 270, "left", accent, key, max_w=W - 2 * margin)
        if logo:
            _logo(img, logo, W - margin - 190, 140, 190)
    elif style == "bottom":
        img.alpha_composite(_gradient(1050, 0, 225), (0, H - 1050))
        f, lines, size = _fit(d, words, W - 2 * margin, 4)
        block = len(lines) * int(size * 1.08)
        y0 = H - 330 - block
        _badge(img, badge, margin, y0 - 120, accent, on_accent, 62, angle=3)
        _text_block(img, lines, f, size, margin, y0, "center", accent, key, hl_box=True, hl_text=on_accent,
                    max_w=W - 2 * margin)
        if logo:
            _logo(img, logo, W - margin - 190, y0 - 260, 190)
    elif style == "sticker":
        img.alpha_composite(_gradient(H, 90, 90), (0, 0))
        f, lines, size = _fit(d, words, W - 260, 4, start=150, stop=80)
        lh = int(size * 1.08)
        bw, bh = W - 140, len(lines) * lh + 110
        card = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        cd = ImageDraw.Draw(card)
        cd.rounded_rectangle([0, 0, bw - 1, bh - 1], radius=36, fill=accent + (255,), outline=(255, 255, 255, 255),
                             width=10)
        _text_block(card, lines, f, size, 60, 45, "center", (255, 255, 255) if on_accent == (10, 10, 10) else (10, 10, 10),
                    key, fill=on_accent, stroke=accent, max_w=bw - 120)
        card = card.rotate(rnd.choice([-4, -3, 3, 4]), expand=True, resample=Image.BICUBIC)
        sh = Image.new("RGBA", card.size, (0, 0, 0, 0))
        sh.paste((0, 0, 0, 170), mask=card.split()[3])
        cx, cy = (W - card.width) // 2, int(H * 0.36 - card.height / 2)
        img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(18)), (cx + 10, cy + 18))
        img.alpha_composite(card, (cx, cy))
        _badge(img, badge, cx + 30, max(60, cy - 70), (255, 255, 255), (10, 10, 10), 58, angle=-6)
        if logo:
            _logo(img, logo, W - margin - 180, cy + card.height + 30, 180)
    else:  # frame: farbiger Rahmen + großer Text oben
        d.rectangle([0, 0, W - 1, H - 1], outline=accent + (255,), width=26)
        img.alpha_composite(_gradient(900, 200, 0), (0, 0))
        f, lines, size = _fit(d, words, W - 2 * margin - 20, 4)
        _text_block(img, lines, f, size, margin + 10, 200, "left", accent, key, max_w=W - 2 * margin - 20)
        _badge(img, badge, W - margin - 20 - _font(60).getlength(badge) - 60, 90, accent, on_accent, 60)
        if logo:
            _logo(img, logo, margin + 10, 60, 120)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return out


def ffmpeg_overlay(idx, cur, out_label="v"):
    """Filter-Kette: Startbild (Eingang idx) über [cur] legen, nach SHOW s ausblenden."""
    return (f"[{idx}:v]format=rgba,fade=t=out:st={SHOW}:d={FADE}:alpha=1[cov];"
            f"[{cur}][cov]overlay=0:0:enable='lt(t,{SHOW + FADE + 0.05:.2f})'[{out_label}]")


def input_args(path):
    return ["-loop", "1", "-framerate", "30", "-t", f"{SHOW + FADE + 0.1:.2f}", "-i", str(path)]
