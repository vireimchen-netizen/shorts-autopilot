"""Lädt/speichert config.yaml inkl. Eingängen (Quellen) und Ausgängen (Konten)."""
import copy
from pathlib import Path

import yaml

DEFAULTS = {
    "work_dir": "./data",
    "topics": [],                      # [{name, inputs: {...}}] – je Thema eigene Quellen
    "discovery": {"max_videos_per_run": 2, "min_views": 50000, "max_duration_min": 90,
                  "sort": "relevance"},          # relevance = passendste zuerst | views = meiste Aufrufe
    "clips": {"per_video": 3, "min_sec": 20, "max_sec": 55, "whisper_model": "small",
              "subtitle_style": "bold", "use_ollama": False, "ollama_model": "llama3.1",
              "hook_overlay": True, "hook_seconds": 3},
    "upload": {"require_approval": True, "privacy": "public", "hashtags": ["#shorts"],
               "max_uploads_per_run": 3,
               "spread": True,             # über den Tag verteilt posten statt alles auf einmal
               "gap_hours": 3,             # Mindestabstand je Konto
               "window": "08:00-22:00",    # nur in diesem Zeitfenster posten
               "youtube_daily_limit": 6},  # kostenloses API-Kontingent pro Google-Projekt
    "storage": {"keep_sources": True,      # Original behalten, solange noch Vorschläge offen sind
                "posted_days": 14,         # gepostete Clip-Dateien nach X Tagen löschen
                "rejected_days": 3},       # abgelehnte Clip-Dateien nach X Tagen löschen
    "notify": {"ntfy_topic": "", "app_url": ""},   # Push aufs Handy via ntfy.sh (kostenlos)
    "web": {"password": ""},
    "google": {"api_key": ""},          # Google-API-Schlüssel (Drive-Ordner von Clip-Programmen)
    "debug": False,
    "animated": {"pexels_key": "", "pixabay_key": "", "model": "qwen2.5:7b", "voice": "en_US-ryan-high",
                 "words": 120, "per_run": 2, "cut_seconds": 2.5, "music_volume": 0.12,
                 "speed": 1.0, "visual_mode": "studio", "cf_account": "", "cf_token": "", "tag": "", "avatar_look": "",
                 "trend_check": True, "min_heat": 0, "yt_trend_checks": 3,
                 "pollinations_token": ""},  # animierte Shorts                    # ausführliches Protokoll für die Fehlersuche
    "schedule": {"enabled": False, "times": ["08:00", "18:00"]},   # automatische Komplettläufe           # Passwort für Zugriff vom Handy (WLAN-Modus)
    "outputs": [],                     # {type: youtube|instagram, name, topic, enabled, ...}
}


EMPTY_INPUTS = {
    "search_queries": [],   # Suche nach beliebten Creative-Commons-Videos
    "channels": [],         # {url, license: own|cc, max_videos}
    "videos": [],           # Einzelvideos/Dateien {url, license, done}
    "providers": ["archive", "commons", "nasa"],   # wo mit den Suchbegriffen gesucht wird
    "examples": [],         # Vorbild-Shorts {url, note} (animierte Shorts)
    "feeds": [],            # News-Feeds (RSS/Atom) als Ideengeber {url, label} (animierte Shorts)
    "material": [],         # Freigegebenes Material {url, label, credit, hashtags, link, per_run}
    "style": "",            # Stil-Beschreibung des Nutzers (animierte Shorts)
}


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load(path="config.yaml"):
    p = Path(path)
    raw = yaml.safe_load(p.read_text()) if p.exists() else {}
    if raw.get("inputs") and not raw.get("topics"):  # alte Config → Thema „allgemein“
        raw["topics"] = [{"name": "allgemein", "inputs": raw.pop("inputs")}]
    raw.pop("inputs", None)
    cfg = _merge(DEFAULTS, raw)
    for t in cfg["topics"]:
        t["inputs"] = _merge(EMPTY_INPUTS, t.get("inputs"))
    names = [t["name"] for t in cfg["topics"]]
    for o in cfg["outputs"]:
        if o.get("topic") not in names:
            o["topic"] = names[0] if names else None
    cfg["_path"] = str(p)
    return cfg


def save(cfg):
    data = {k: v for k, v in cfg.items() if not k.startswith("_")}
    data["work_dir"] = str(data["work_dir"])
    Path(cfg["_path"]).write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False))


def work_dir(cfg):
    return Path(cfg["work_dir"])


def output(cfg, name):
    return next((o for o in cfg["outputs"] if o["name"] == name), None)


def topic(cfg, name):
    return next((t for t in cfg["topics"] if t["name"] == name), None)


def add_topic(cfg, name, mode="clips"):
    if not topic(cfg, name):
        cfg["topics"].append({"name": name, "mode": mode, "inputs": copy.deepcopy(EMPTY_INPUTS)})
    return topic(cfg, name)
