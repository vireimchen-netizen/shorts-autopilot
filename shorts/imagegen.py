"""KI-Bilder pro Szene (FLUX) – kostenlos über Pollinations (ohne Anmeldung) oder Cloudflare Workers AI (Gratis-Kontingent)."""
import base64
import hashlib
import random
import time
from pathlib import Path
from urllib.parse import quote

import requests

UA = {"User-Agent": "ShortsAutopilot/2.4 (self-hosted video tool)"}
STYLE = ("cinematic still, futuristic, ultra detailed, dramatic lighting, vibrant colors, shallow depth of field, "
         "photorealistic, 4k, vertical composition, subject centered, no text, no letters, no watermark, no logo")


def _ok_image(data):
    return data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or data[:4] == b"RIFF"


_LAST = {"t": 0.0}
BLOCKED = {"pollinations": False}  # nach „402/Payment Required“ für den Rest des Laufs überspringen


class Unavailable(RuntimeError):
    pass


def pollinations(prompt, out: Path, seed, token=""):
    if BLOCKED["pollinations"]:
        raise Unavailable("Pollinations verlangt eine Anmeldung/Bezahlung")
    wait = (3 if token else 16) - (time.time() - _LAST["t"])  # ohne Anmeldung nur ca. 1 Bild / 15 s
    if wait > 0:
        time.sleep(wait)
    url = (f"https://image.pollinations.ai/prompt/{quote(prompt[:900])}"
           f"?width=1080&height=1920&model=flux&nologo=true&safe=true&seed={seed}")
    headers = {**UA, **({"Authorization": f"Bearer {token}"} if token else {})}
    r = requests.get(url, headers=headers, timeout=150)
    _LAST["t"] = time.time()
    if r.status_code in (401, 402, 403):
        BLOCKED["pollinations"] = True
        raise Unavailable(f"Pollinations verlangt eine Anmeldung/Bezahlung (HTTP {r.status_code})")
    r.raise_for_status()
    if not _ok_image(r.content):
        raise RuntimeError("Pollinations lieferte kein Bild")
    out.write_bytes(r.content)
    return out


CF_VARIANT = {"i": 0}  # welche Anfrage-Form Cloudflare akzeptiert hat (wird gemerkt)


def _cf_bodies(prompt, seed):
    p = prompt[:2000]
    return [{"prompt": p, "steps": 4, "seed": seed},  # volle Variante
            {"prompt": p, "steps": 4},                 # ohne seed
            {"prompt": p}]                             # nur Bildbeschreibung


_CF_DAY = {"day": None}


def _cf_exhausted(mark=False):
    """Cloudflare-Tageskontingent: einmal erreicht → bis Mitternacht (UTC) nicht mehr fragen."""
    today = time.strftime("%Y-%m-%d", time.gmtime())
    if mark:
        _CF_DAY["day"] = today
    return _CF_DAY["day"] == today


def cloudflare(prompt, out: Path, seed, account, token):
    if _cf_exhausted():
        raise Unavailable("Cloudflare: Tageskontingent heute schon erreicht")
    url = f"https://api.cloudflare.com/client/v4/accounts/{account.strip()}/ai/run/@cf/black-forest-labs/flux-1-schnell"
    bodies = _cf_bodies(prompt, seed)
    last = ""
    for i in range(CF_VARIANT["i"], len(bodies)):
        r = requests.post(url, headers={"Authorization": f"Bearer {token.strip()}", **UA}, timeout=120, json=bodies[i])
        if r.status_code in (401, 403):
            raise RuntimeError("Cloudflare-Zugang ungültig (Einstellungen → Animierte Shorts): " + _cf_err(r))
        if r.status_code == 400:  # Anfrage-Form nicht akzeptiert → schlankere Variante probieren
            last = _cf_err(r)
            continue
        if r.status_code == 429:
            _cf_exhausted(True)
            raise Unavailable("Cloudflare: Tageskontingent erreicht – ab morgen geht es weiter")
        r.raise_for_status()
        CF_VARIANT["i"] = i
        res = r.json().get("result") or {}
        img = res.get("image") if isinstance(res, dict) else None
        data = base64.b64decode(img) if img else (r.content if _ok_image(r.content) else b"")
        if not _ok_image(data):
            raise RuntimeError("Cloudflare lieferte kein Bild")
        out.write_bytes(data)
        return out
    raise RuntimeError(f"Cloudflare lehnt die Anfrage ab (400): {last}")


def _cf_err(r):
    try:
        errs = r.json().get("errors") or []
        return "; ".join(str(e.get("message", e)) for e in errs)[:200] or r.text[:200]
    except ValueError:
        return r.text[:200]


def generate(cfg, prompt, cache_dir: Path, seed=None):
    """Ein Bild erzeugen (mit Cache). Reihenfolge: Cloudflare (falls eingerichtet) → Pollinations."""
    a = cfg.get("animated") or {}
    full = f"{prompt.strip().rstrip('.')}. {STYLE}"
    seed = seed if seed is not None else random.randint(1, 10 ** 6)
    key = hashlib.sha1(f"{full}|{seed}".encode()).hexdigest()[:16]
    cache_dir.mkdir(parents=True, exist_ok=True)
    out = cache_dir / f"img_{key}.jpg"
    if out.exists() and out.stat().st_size > 5000:
        return out
    order = []
    if a.get("cf_account") and a.get("cf_token"):
        order.append(("Cloudflare", lambda: cloudflare(full, out, seed, a["cf_account"], a["cf_token"])))
    order.append(("Pollinations", lambda: pollinations(full, out, seed, a.get("pollinations_token", ""))))
    errors = []
    for name, fn in order:
        for attempt in range(2):
            try:
                return fn()
            except Unavailable as ex:
                errors.append(f"{name}: {ex}")
                break
            except RuntimeError as ex:
                if "ungültig" in str(ex):
                    raise
                errors.append(f"{name}: {ex}")
            except Exception as ex:  # noqa: BLE001
                errors.append(f"{name}: {str(ex)[:80]}")
            time.sleep(2 + attempt * 3)
    raise RuntimeError("Bild konnte nicht erzeugt werden – " + "; ".join(errors[-2:]))
