"""Animierte Shorts (Version 2.0): eigene, neu erzählte Kurzvideos – ohne fremde Videos herunterzuladen.

Ablauf je Short:
  1. Ideen finden   – erfolgreiche YouTube-Videos zu den Suchbegriffen/Kanälen (offizielle YouTube Data API:
                      nur Titel, Beschreibung, Aufrufe – kein Download, kein Transkript)
  2. Recherche      – Fakten aus Wikipedia (CC BY-SA)
  3. Skript         – lokale KI (Ollama) schreibt ein EIGENES englisches Skript (eigene Worte, nur belegte Fakten)
  4. Stimme         – Piper TTS (lokal)
  5. Bilder         – Stock-Videos von Pexels (kostenlos nutzbar) oder animierter Farbverlauf
  6. Schnitt        – 9:16, Wort-für-Wort-Untertitel, Hook-Text, Fortschrittsbalken
"""
import hashlib
import json
import random
import re
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np
import requests

from . import config as C

UA = {"User-Agent": "ShortsAutopilot/2.0 (self-hosted video tool)"}
OLLAMA = "http://127.0.0.1:11434"
VOICES = {
    "kokoro:af_heart": "Heart (US, weiblich) – Kokoro, sehr natürlich ★",
    "kokoro:am_michael": "Michael (US, männlich) – Kokoro ★",
    "kokoro:am_fenrir": "Fenrir (US, männlich, energisch) – Kokoro",
    "kokoro:af_bella": "Bella (US, weiblich) – Kokoro",
    "kokoro:bm_george": "George (UK, männlich) – Kokoro",
    "kokoro:bf_emma": "Emma (UK, weiblich) – Kokoro",
    "kokoro:am_onyx": "Onyx (US, männlich, tief) – Kokoro",
    "kokoro:am_adam": "Adam (US, männlich, ruhig) – Kokoro",
    "kokoro:am_puck": "Puck (US, männlich, locker) – Kokoro",
    "kokoro:am_echo": "Echo (US, männlich) – Kokoro",
    "kokoro:af_sarah": "Sarah (US, weiblich) – Kokoro",
    "kokoro:af_nova": "Nova (US, weiblich, klar) – Kokoro",
    "kokoro:af_sky": "Sky (US, weiblich, jung) – Kokoro",
    "kokoro:bm_lewis": "Lewis (UK, männlich, tief) – Kokoro",
    "kokoro:bm_daniel": "Daniel (UK, männlich) – Kokoro",
    "kokoro:bf_isabella": "Isabella (UK, weiblich) – Kokoro",
    "en_US-ryan-high": "Ryan (US, männlich)",
    "en_US-lessac-medium": "Lessac (US, weiblich)",
    "en_US-amy-medium": "Amy (US, weiblich)",
    "en_GB-alan-medium": "Alan (UK, männlich)",
    "de_DE-thorsten-high": "🇩🇪 Thorsten (männlich, beste deutsche Qualität) – Piper",
    "de_DE-kerstin-low": "🇩🇪 Kerstin (weiblich) – Piper",
    "de_DE-ramona-low": "🇩🇪 Ramona (weiblich) – Piper",
    "de_DE-eva_k-x_low": "🇩🇪 Eva (weiblich, einfach) – Piper",
    "de_DE-karlsson-low": "🇩🇪 Karlsson (männlich) – Piper",
}
from .chatterbox import VOICES as _CB_VOICES  # noqa: E402
VOICES.update(_CB_VOICES)
DE_VOICES = [v for v in VOICES if v.startswith(("de_", "cb:"))]
LANGS = {"both": "Englisch + Deutsch", "en": "Englisch", "de": "Deutsch"}


def topic_langs(t):
    """Sprachen, in denen ein Thema produziert wird (Standard: beide)."""
    lg = t.get("language") or "both"
    return ["en", "de"] if lg == "both" else [lg]


def is_german(voice):
    return str(voice).startswith(("de_", "cb:"))
VOICE_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/{lang}/{loc}/{name}/{q}/{voice}.onnx"
W, H, FPS = 1080, 1920, 30


def settings(cfg):
    a = cfg.get("animated") or {}
    return {"pexels_key": a.get("pexels_key", ""), "pixabay_key": a.get("pixabay_key", ""),
            "model": a.get("model", "qwen2.5:7b"),
            "voice": a.get("voice", "en_US-ryan-high"), "words": int(a.get("words", 120)),
            "voice_de": a.get("voice_de", "de_DE-kerstin-low"), "cover": bool(a.get("cover", True)), "voice2_de": a.get("voice2_de", "de_DE-thorsten-high"),
            "per_run": int(a.get("per_run", 2)), "cut_seconds": float(a.get("cut_seconds", 2.5)),
            "music_volume": float(a.get("music_volume", 0.12)), "speed": float(a.get("speed", 1.0)),
            "visual_mode": a.get("visual_mode", "studio"),
            "host_mode": a.get("host_mode", "single"), "voice2": a.get("voice2", "kokoro:am_michael"),
            "host1_name": a.get("host1_name", "Nova"), "host2_name": a.get("host2_name", "Max"),
            "layout": a.get("layout", "youtuber"), "mix_video": bool(a.get("mix_video", False)),
            "trend_check": bool(a.get("trend_check", True)), "min_heat": int(a.get("min_heat", 0)),
            "yt_trend_checks": int(a.get("yt_trend_checks", 3)), "expressive": bool(a.get("expressive", True))}


KOKORO_FILES = {"model": "kokoro-v1.0.int8.onnx", "voices": "voices-v1.0.bin"}


# ---------------------------------------------------------------- 1. Ideen (YouTube Data API)
def _yt(cfg):
    from . import upload as up
    for o in cfg["outputs"]:
        if o["type"] == "youtube" and up.token_path(C.work_dir(cfg), o["name"]).exists():
            return up.youtube_client(C.work_dir(cfg), o["name"], interactive=False)
    raise RuntimeError("Für die Ideensuche wird ein verbundener YouTube-Ausgang gebraucht (Reiter „Konten“ → YouTube).")


STOP = {"the", "and", "for", "with", "how", "what", "why", "this", "that", "from", "explained", "news", "new",
        "best", "top", "video", "videos", "shorts", "short", "your", "you", "are", "was", "will"}


def _keywords(t):
    """Themenwörter aus Suchbegriffen und Themenname (für die Relevanzprüfung der Ideen)."""
    words = set()
    for q in list(t["inputs"]["search_queries"]) + [t["name"]]:
        for w in re.findall(r"[a-zA-ZäöüÄÖÜß]+", q.lower()):
            if (len(w) >= 4 or w in ("ai", "ki", "ml", "agi", "llm")) and w not in STOP:
                words.add(w)
    if "ki" in words:  # deutsches „KI“ = englisch „AI“ (sonst trifft „ki“ Hindi-Videos)
        words.discard("ki")
        words.add("ai")
    return words


def _relevant(idea, kws):
    if not kws:
        return True
    text = " ".join([idea["title"], " ".join(idea["tags"]), idea["description"][:500]]).lower()
    return any(re.search(rf"\b{re.escape(k)}", text) for k in kws)


def _latin(text):
    letters = [c for c in text if c.isalpha()]
    return not letters or sum(c.isascii() for c in letters) / len(letters) > 0.8


def _ts(iso):
    try:
        return time.mktime(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
    except ValueError:
        return 0.0


def find_ideas(cfg, db, t, limit=6):
    """Videos zu Suchbegriffen und aus Kanälen – nur Metadaten über die offizielle API.
    Kanal-Ideen zuerst (vom Nutzer gewählt), dann Suchtreffer; nur Ideen, die zum Thema passen."""
    yt = _yt(cfg)
    inp, name = t["inputs"], t["name"]
    kws = _keywords(t)
    chan_ids, search_ids = [], []
    for ch in inp["channels"]:
        handle = re.search(r"youtube\.com/(@[\w.-]+)", ch["url"])
        cid = re.search(r"youtube\.com/channel/(UC[\w-]+)", ch["url"])
        kw = {"forHandle": handle.group(1)} if handle else {"id": cid.group(1)} if cid else None
        if not kw:
            continue
        r = yt.channels().list(part="contentDetails", **kw).execute()
        items = r.get("items") or []
        if not items:
            print(f"  ✗ Kanal nicht gefunden: {ch['url']}")
            continue
        pl = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        r = yt.playlistItems().list(part="contentDetails", playlistId=pl, maxResults=20).execute()
        chan_ids += [i["contentDetails"]["videoId"] for i in r.get("items", [])]
    after = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 60 * 86400))
    queries = [q for q in inp["search_queries"] if q.strip()]
    random.shuffle(queries)
    for q in queries[:2]:  # Suche kostet 100 Kontingent-Einheiten → max. 2 pro Lauf
        q2 = re.sub(r"\bKI\b", "AI", q)
        r = yt.search().list(part="id", q=q2, type="video", order="relevance", publishedAfter=after,
                             relevanceLanguage="en", regionCode="US", maxResults=15).execute()
        search_ids += [i["id"]["videoId"] for i in r.get("items", []) if i.get("id", {}).get("videoId")]
    seen = set()
    ids = []
    for i in chan_ids + search_ids:
        if i not in seen and not db.source_done(i, name) and not db.recently_failed(i):
            seen.add(i)
            ids.append(i)
    if not ids:
        return []
    meta = {}
    for k in range(0, len(ids), 50):
        r = yt.videos().list(part="snippet,statistics", id=",".join(ids[k:k + 50])).execute()
        for v in r.get("items", []):
            sn, st = v["snippet"], v.get("statistics", {})
            meta[v["id"]] = {"id": v["id"], "title": sn.get("title", ""), "channel": sn.get("channelTitle", ""),
                             "description": (sn.get("description") or "")[:1500], "tags": sn.get("tags", [])[:15],
                             "views": int(st.get("viewCount", 0)), "url": f"https://www.youtube.com/watch?v={v['id']}",
                             "from_channel": v["id"] in chan_ids,
                             "published": _ts(sn.get("publishedAt", ""))}
    ideas, skipped = [], 0
    for i in ids:
        idea = meta.get(i)
        if not idea:
            continue
        if not _latin(idea["title"]) or (not idea["from_channel"] and not _relevant(idea, kws)):
            skipped += 1
            continue
        ideas.append(idea)
    if skipped:
        print(f"  ({skipped} unpassende Treffer aussortiert)")
    # Kanal-Ideen zuerst, innerhalb jeweils nach Aufrufen
    ideas.sort(key=lambda i: (not i["from_channel"], -i["views"]))
    return ideas[:limit]


# ---------------------------------------------------------------- Vorbilder
def video_id(url):
    m = re.search(r"(?:youtube\.com/(?:shorts/|watch\?v=|live/|embed/)|youtu\.be/)([\w-]{11})", url or "")
    return m.group(1) if m else None


def _iso_secs(d):
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d or "")
    if not m:
        return None
    dd, hh, mm, ss = (int(x or 0) for x in m.groups())
    return dd * 86400 + hh * 3600 + mm * 60 + ss


def load_examples(cfg, t):
    """Metadaten der Vorbild-Shorts (offizielle API): Titel, Länge, Hashtags, Aufrufe + Notiz des Nutzers."""
    ex = [e for e in t["inputs"].get("examples", []) if video_id(e.get("url"))]
    if not ex:
        return []
    yt = _yt(cfg)
    ids = [video_id(e["url"]) for e in ex]
    r = yt.videos().list(part="snippet,contentDetails,statistics", id=",".join(ids[:50])).execute()
    meta = {v["id"]: v for v in r.get("items", [])}
    out = []
    for e, vid in zip(ex, ids):
        v = meta.get(vid)
        if not v:
            continue
        sn = v["snippet"]
        tags = re.findall(r"#\w+", sn.get("description", "")) + ["#" + x.replace(" ", "") for x in sn.get("tags", [])[:5]]
        out.append({"title": sn.get("title", ""), "channel": sn.get("channelTitle", ""),
                    "seconds": _iso_secs(v.get("contentDetails", {}).get("duration")),
                    "views": int(v.get("statistics", {}).get("viewCount", 0)),
                    "hashtags": list(dict.fromkeys(tags))[:6], "note": (e.get("note") or "").strip(),
                    "transcript": (e.get("transcript") or "").strip()})
    return out


def examples_block(examples, style):
    lines = []
    if style.strip():
        lines.append(f"STYLE WISHES OF THE CHANNEL OWNER (highest priority, may be German - follow them):\n{style.strip()}")
    if examples:
        lines.append("EXAMPLE SHORTS THE OWNER LIKES (match their tone, hook style, title style and pacing - "
                     "never copy their content):")
        for e in examples:
            lines.append(f"- Title: {e['title']} | {e['seconds'] or '?'} s | {e['views']:,} views"
                         + (f" | hashtags: {' '.join(e['hashtags'])}" if e["hashtags"] else "")
                         + (f" | what the owner likes about it: {e['note']}" if e["note"] else ""))
            if e.get("transcript"):
                tr = " ".join(e["transcript"].split()[:220])
                lines.append(f"  Transcript of this example (ONLY to learn structure, rhythm, sentence length and hook "
                             f"technique - do NOT reuse any sentence, phrase or fact from it): \"{tr}\"")
    return "\n".join(lines)


def target_words(cfg, examples):
    """Ohne Vorbilder: Einstellung. Mit Vorbildern: an deren typische Länge anpassen (~2,6 Wörter/Sekunde)."""
    counts = sorted(len(e["transcript"].split()) for e in examples if len((e.get("transcript") or "").split()) >= 30)
    if counts:  # echte Wortzahl der Vorbilder ist am genauesten
        return max(50, min(200, counts[len(counts) // 2]))
    secs = sorted(e["seconds"] for e in examples if e.get("seconds") and e["seconds"] <= 180)
    if not secs:
        return settings(cfg)["words"]
    med = secs[len(secs) // 2]
    return max(50, min(200, round(med * 2.6)))


# ---------------------------------------------------------------- 2. Recherche (Wikipedia)
def _wiki(lang, query, n):
    params = {"action": "query", "format": "json", "generator": "search", "gsrsearch": query, "gsrlimit": n,
              "prop": "extracts", "exintro": 1, "explaintext": 1, "exchars": 1800}
    for attempt in range(3):  # bei „429 Too Many Requests“ kurz warten und erneut versuchen
        r = requests.get(f"https://{lang}.wikipedia.org/w/api.php", headers=UA, timeout=30, params=params)
        if r.status_code != 429:
            break
        time.sleep(5 * (attempt + 1))
    r.raise_for_status()
    pages = sorted((r.json().get("query", {}).get("pages") or {}).values(), key=lambda p: p.get("index", 99))
    return [{"title": p["title"], "text": p.get("extract", ""), "lang": lang,
             "url": f"https://{lang}.wikipedia.org/wiki/" + p["title"].replace(" ", "_")}
            for p in pages if len(p.get("extract", "")) > 200]


def research(idea, n=2, topic_words=()):
    """Fakten aus Wikipedia: erst Englisch, dann Deutsch (deutsche Titel), dann mit den Themenwörtern."""
    q = re.sub(r"[#|!?:\"“”„()\[\]]+", " ", idea["title"])
    q = re.sub(r"\s+", " ", q).strip()[:120]
    tags = " ".join(idea.get("tags", [])[:4])
    attempts = [("en", q), ("de", q)]
    if tags:
        attempts.append(("en", tags))
    if topic_words:
        attempts.append(("en", " ".join(sorted(topic_words))[:100]))
    for lang, query in attempts:
        if not query.strip():
            continue
        found = _wiki(lang, query, n)
        if found:
            return found
    return []


# ---------------------------------------------------------------- 3. Skript (Ollama)
SYSTEM = ("You are a scriptwriter for viral, factual YouTube Shorts. You always write original text in your own words "
          "and you answer only with the requested JSON object.")

PROMPT = """Write a YouTube Shorts voice-over script about the subject below.

TOPIC AREA: {topic}
{source_label}
Title: {title}
Description: {desc}

FACTS YOU MAY USE (from Wikipedia):
{facts}

{examples}

RULES FOR THE SCRIPT:
- about {words} words, simple spoken English, short sentences
- write it to be SPOKEN with energy, like a top YouTuber: mix very short punchy sentences (2-5 words) with longer
  ones, use rhetorical questions, contractions (it's, you'll, that's), "..." before a reveal, and "!" where something
  is genuinely surprising; react to the facts ("Wait, it gets better.", "Here's the crazy part.")
- first sentence is the hook: max 12 words, a question or surprising statement
- ONE story only: the whole Short is about this single subject. Do not mention other news, other products or
  unrelated background; use a fact from FACTS only if it is directly about this subject
- only facts from the FACTS section or common knowledge; never invent numbers, dates, quotes or names
- end with a punchline or a question to the viewer
- name the companies and products involved explicitly (e.g. "Anthropic's Claude", "OpenAI", "Nvidia", "Tesla") -
  their logos are shown on screen as eye-catchers; list them in "entities"
- plain text only: no emojis, no hashtags, no stage directions
- EVERYTHING in English (title, hook, script, scenes) - even if the source material is German or another language

FIELDS OF THE JSON OBJECT:
- title: catchy YouTube title, max 70 characters
- hook: on-screen text for the first seconds, max 6 words
- script: the complete voice-over text (about {words} words)
- visuals: list of 5 to 8 short English stock-footage search terms matching the script in order
- scenes: the script split into 6 to 10 scenes in order. Each scene has
    "line": the exact sentence(s) of the script spoken in this scene (together all lines = the full script),
    "image": a vivid, specific English image prompt that shows EXACTLY what the line is about - concrete subject,
             action, setting, camera angle, mood (e.g. "close-up of a sleek white humanoid robot folding a towel in a
             modern bright apartment, soft morning light"). Modern and futuristic look. If a real robot, product or
             company is named, describe its real appearance. Never ask for text, logos or words in the image.
- entities: list of companies, products or AI models explicitly named in the script (e.g. "OpenAI", "ChatGPT",
  "Claude", "Nvidia", "Boston Dynamics"); empty list if none
- hashtags: list of 4 to 6 hashtags, the first one is #shorts"""

SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "hook": {"type": "string"},
        "script": {"type": "string"},
        "visuals": {"type": "array", "items": {"type": "string"}},
        "scenes": {"type": "array", "items": {"type": "object", "properties": {
            "line": {"type": "string"}, "image": {"type": "string"}, "speaker": {"type": "integer"}},
            "required": ["line", "image"]}},
        "entities": {"type": "array", "items": {"type": "string"}},
        "hashtags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title", "hook", "script", "visuals", "scenes", "entities", "hashtags"],
}


def _ask(s, prompt, schema=True):
    r = requests.post(f"{OLLAMA}/api/chat", timeout=900, json={
        "model": s["model"], "stream": False, "format": SCHEMA if schema else "json",
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
        "options": {"temperature": 0.7, "num_ctx": 6144, "num_predict": 1200}})
    if r.status_code == 404:
        raise RuntimeError(f"KI-Modell „{s['model']}“ fehlt – Einstellungen → „KI-Werkzeuge installieren“.")
    if r.status_code == 400 and schema:  # ältere Ollama-Version ohne Schema-Unterstützung
        return _ask(s, prompt, schema=False)
    r.raise_for_status()
    return r.json().get("message", {}).get("content", "")


def _parse(raw):
    txt = raw.strip()
    m = re.search(r"\{.*\}", txt, re.S)
    j = json.loads(m.group(0) if m else txt)
    if isinstance(j, dict) and len(j) == 1 and isinstance(next(iter(j.values())), dict):
        j = next(iter(j.values()))  # z. B. {"response": {...}}
    j = {str(k).lower().strip(): v for k, v in j.items()}
    script = j.get("script") or j.get("voiceover") or j.get("voice_over") or j.get("text") or ""
    if isinstance(script, list):
        script = " ".join(str(x) for x in script)
    if len(str(script).split()) < 40:  # Notlösung: längster Text im Objekt
        longest = max((str(v) for v in j.values() if isinstance(v, str)), key=len, default="")
        if len(longest.split()) > len(str(script).split()):
            script = longest
    j["script"] = re.sub(r"\s+", " ", str(script)).strip()
    return j


DUO = """

TWO HOSTS: this Short is presented by two robot news anchors together: {n1} (host 1) and {n2} (host 2).
- write it as a lively dialogue: they take turns every 1-2 sentences and react to each other naturally
  (short reactions like "Wait, seriously?" or "Exactly!" are great), no names in brackets inside the text
- host 1 says the hook, both end together with a question to the viewers
- in "scenes", give every scene a "speaker" field: 1 for {n1}, 2 for {n2}; each scene = one turn of one host
- the "script" field is all lines in order (without speaker names)"""


LANG_DE = """

LANGUAGE OVERRIDE (most important rule, replaces the English-only rule above):
- write title, hook, script, every scene "line" and the hashtags in natural, casual GERMAN (Deutsch, "du"-Form,
  like a German tech YouTuber); translate facts from English sources
- keep "visuals" and every scene "image" description in ENGLISH (they are used for image generation)
- write numbers as words where they are spoken naturally, English product names stay as they are"""


def write_script(cfg, idea, facts, topic_name, examples=(), style="", duo=None, lang="en", feedback="", goals=""):
    s = dict(settings(cfg))
    s["words"] = target_words(cfg, examples)
    fact_txt = "\n\n".join(f"[{f['title']}] {f['text']}" for f in facts) or "(no extra facts - stay general)"
    if idea.get("kind") == "news":
        label = ("NEWS ARTICLE (the facts in it may be used - retell them accurately in your own words, "
                 "do not exaggerate, do not copy sentences):")
    else:
        label = "TRENDING VIDEO (inspiration for the subject only - do NOT copy its wording or claims):"
    prompt = PROMPT.format(topic=topic_name, title=idea["title"], desc=idea["description"][:800],
                           facts=fact_txt[:3500], words=s["words"], examples=examples_block(examples, style),
                           source_label=label)
    if duo:
        prompt += DUO.format(n1=duo[0], n2=duo[1])
    if goals:
        prompt += f"\n\nCHANNEL GOALS (the script must serve them):\n{goals[:2400]}"
    if feedback:
        prompt += ("\n\nAN EDITOR REJECTED THE PREVIOUS DRAFT. Write a clearly better new version and fix exactly these "
                   f"points:\n{feedback}")
    if lang == "de":
        prompt += LANG_DE
    raw, j = "", {}
    for attempt in range(2):
        raw = _ask(s, prompt)
        try:
            j = _parse(raw)
        except (ValueError, AttributeError):
            j = {}
        if len(j.get("script", "").split()) >= 35:
            break
        prompt += "\n\nIMPORTANT: the script field must contain the full voice-over of about " \
                  f"{s['words']} words, not a description."
    target = s["words"]
    for _round in range(2):  # zu kurz → bis zu zweimal gezielt ausbauen lassen
        if not (0 < len(j.get("script", "").split()) < target * 0.75):
            break
        print(f"  ✍ Skript zu kurz ({len(j['script'].split())} Wörter) – KI baut es aus …")
        expand = (f"Here is a draft voice-over script:\n\n{j['script']}\n\n"
                  f"Rewrite and EXPAND it to {target} to {target + 20} words. Keep the hook as the first sentence, "
                  "add 2 or 3 more interesting explanations or examples (only facts from below or common "
                  "knowledge), keep short spoken sentences and end with a question to the viewer."
                  + (" Write it in German (Deutsch)." if lang == "de" else "") + "\n\n"
                  f"FACTS:\n{fact_txt[:2500]}\n\nReturn the same JSON object with all fields.")
        try:
            j2 = _parse(_ask(s, expand))
            if len(j2.get("script", "").split()) > len(j["script"].split()):
                j = {**j, **{k: v for k, v in j2.items() if v}}
        except (ValueError, AttributeError):
            pass
    script = j.get("script", "")
    if len(script.split()) < 35:
        raise RuntimeError("Die KI hat kein brauchbares Skript geliefert. Antwort der KI (Anfang): "
                           + re.sub(r"\s+", " ", raw)[:300])
    script = re.sub(r"[#*_]+", "", script)
    vis = [str(v) for v in (j.get("visuals") or []) if str(v).strip()][:8] or [topic_name]
    tags = [h if str(h).startswith("#") else "#" + str(h) for h in (j.get("hashtags") or ["#shorts"])][:6]
    tags = [re.sub(r"\s+", "", h) for h in tags]
    scenes = []
    for sc_ in j.get("scenes") or []:
        if isinstance(sc_, dict) and str(sc_.get("line", "")).strip() and str(sc_.get("image", "")).strip():
            sp = sc_.get("speaker")
            scenes.append({"line": re.sub(r"\s+", " ", str(sc_["line"])).strip(), "image": str(sc_["image"]).strip()[:600],
                           "speaker": 2 if str(sp).strip() in ("2", "B", "b") else 1})
    if len(scenes) < 3:  # Notlösung: Sätze als Szenen, Bild aus Satz + Suchbegriff
        sents = [x for x in re.split(r"(?<=[.!?])\s+", script) if x.strip()]
        scenes = [{"line": x, "image": f"{vis[k % len(vis)]}, illustrating: {x}", "speaker": 1 + (k % 2 if duo else 0)}
                  for k, x in enumerate(sents)]
    return {"title": str(j.get("title") or idea["title"])[:95], "hook": str(j.get("hook") or "")[:60],
            "script": script, "visuals": vis, "hashtags": tags, "scenes": scenes[:12],
            "entities": [str(e) for e in (j.get("entities") or []) if str(e).strip()][:6]
            if isinstance(j.get("entities"), list) else []}


def scene_times(scenes, words, dur, min_len=1.3):
    """Start/Dauer jeder Szene anhand der Wort-Zeitstempel der Sprachaufnahme (Anteil der Wörter)."""
    counts = [max(1, len(s["line"].split())) for s in scenes]
    total = sum(counts)
    starts, acc = [], 0
    for c in counts:
        f = acc / total
        if words:
            idx = min(len(words) - 1, int(round(f * len(words))))
            starts.append(0.0 if acc == 0 else float(words[idx]["start"]))
        else:
            starts.append(f * dur)
        acc += c
    out = []
    for k, st in enumerate(starts):
        end = starts[k + 1] if k + 1 < len(starts) else dur
        out.append([st, max(0.0, end - st)])
    # zu kurze Szenen mit der vorherigen zusammenlegen
    merged = []
    for (st, d), s in zip(out, scenes):
        if merged and d < min_len:
            merged[-1][1] += d
        else:
            merged.append([st, d, s])
    if len(merged) > 1 and merged[0][1] < min_len:
        merged[1][0], merged[1][1] = 0.0, merged[1][1] + merged[0][1]
        merged.pop(0)
    return [{"start": st, "dur": d, **s} for st, d, s in merged]


# ---------------------------------------------------------------- 4. Stimme (Piper)
def voice_path(cfg, voice=None):
    return C.work_dir(cfg) / "voices" / f"{voice or settings(cfg)['voice']}.onnx"


def voice_url(voice):
    loc, name, q = voice.split("-")
    return VOICE_URL.format(lang=loc.split("_")[0], loc=loc, name=name, q=q, voice=voice)


def kokoro_dir(cfg):
    return C.work_dir(cfg) / "voices" / "kokoro"


def tts_ready(cfg):
    v = settings(cfg)["voice"]
    if v.startswith("kokoro:"):
        d = kokoro_dir(cfg)
        return all((d / f).exists() for f in KOKORO_FILES.values())
    return voice_path(cfg).exists()


_KOKORO = {}


def _sentences(text):
    """Text in Sprech-Einheiten: Sätze und dramatische Pausen („…“, „ – “)."""
    text = re.sub(r"\s+", " ", text).strip()
    parts = re.split(r"(?<=[.!?…])\s+|(?<=\.\.\.)\s*|\s+[–—]\s+", text)
    return [p.strip() for p in parts if p and p.strip(" .")]


def _prosody(s, i, n, rnd):
    """(Tempo-Faktor, Tonhöhe in Halbtönen, Pause danach in s, Lautstärke-Faktor) für einen Satz."""
    words = len(s.split())
    speed, pitch, pause, gain = 1.0, 0.0, 0.30, 1.0
    if s.endswith("?"):
        speed, pitch, pause = 0.97, 0.6, 0.45        # Frage: etwas höher, Pause zum Nachdenken
    elif s.endswith("!"):
        speed, pitch, pause, gain = 1.06, 0.9, 0.32, 1.12   # Ausruf: schneller, höher, lauter
    elif s.endswith("...") or s.endswith("…"):
        speed, pitch, pause = 0.93, -0.4, 0.60       # Spannung vor der Auflösung
    elif words <= 5:
        speed, pitch, pause, gain = 0.92, -0.5, 0.40, 1.08  # kurzer, betonter Satz: langsamer, tiefer
    elif words >= 18:
        speed, pitch, pause = 1.05, -0.2, 0.32       # lange Erklärung: zügig, ruhiger
    if i == 0:
        speed, pause, gain = speed * 1.03, max(pause, 0.45), gain * 1.08  # Hook mit Energie, danach Luft
    if i == n - 1:
        pause = 0.0
    elif i == n - 2:
        pause = max(pause, 0.45)                     # Pause vor dem Schlusssatz
    speed *= 1 + rnd.uniform(-0.035, 0.035)
    pitch += rnd.uniform(-0.45, 0.45)
    pause *= rnd.uniform(0.85, 1.15)
    return speed, pitch, pause, gain


def _pitch_shift(x, sr, semitones, tempo=1.0):
    """Tonhöhe verschieben (Dauer bleibt) und optional Tempo ändern (ffmpeg asetrate + atempo)."""
    if abs(semitones) < 0.05 and abs(tempo - 1) < 0.01:
        return x
    f = 2 ** (semitones / 12)
    r = subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "-",
                        "-af", f"asetrate={sr * f:.0f},aresample={sr},atempo={max(0.5, min(2.0, tempo / f)):.5f}",
                        "-f", "f32le", "-ar", str(sr), "-ac", "1", "-"],
                       input=np.asarray(x, np.float32).tobytes(), capture_output=True)
    y = np.frombuffer(r.stdout, np.float32)
    return y if r.returncode == 0 and len(y) else x


def _tts_kokoro(cfg, text, out: Path, voice=None):
    from kokoro_onnx import Kokoro
    d = kokoro_dir(cfg)
    if not all((d / f).exists() for f in KOKORO_FILES.values()):
        raise RuntimeError("Kokoro-Stimme fehlt – Einstellungen → „KI-Werkzeuge installieren“.")
    key = str(d)
    if key not in _KOKORO:
        _KOKORO[key] = Kokoro(str(d / KOKORO_FILES["model"]), str(d / KOKORO_FILES["voices"]))
    k = _KOKORO[key]
    voice = (voice or settings(cfg)["voice"]).split(":", 1)[1]
    lang = "en-gb" if voice.startswith("b") else "en-us"
    base = settings(cfg)["speed"]

    def synth(s, speed):
        smp, sr_ = k.create(s, voice=voice, speed=max(0.6, min(1.6, base * speed)), lang=lang)
        return np.asarray(smp, np.float32), sr_, 1.0
    samples, sr = _expressive(cfg, text, synth)
    _write_wav(out, samples, sr)
    return out


def _expressive(cfg, text, synth, pitch=True):
    """🎭 Lebendig: jeder Satz mit eigenem Tempo, eigener Tonhöhe und passender Pause danach.
    synth(satz, tempo) → (samples, sr, noch_anzuwendendes_tempo).
    pitch=False: Tonhöhe nicht verschieben (Piper klingt dadurch blechern) – nur Tempo, Lautstärke und Pausen."""
    sents = _sentences(text)
    if not (settings(cfg).get("expressive", True) and sents):
        smp, sr, tempo = synth(text, 1.0)
        return _pitch_shift(smp, sr, 0, tempo), sr
    rnd = random.Random(hash(text) & 0xFFFFFFFF)
    chunks, sr = [], 24000
    for i, s in enumerate(sents):
        sp, pt, pause, gain = _prosody(s, i, len(sents), rnd)
        if not pitch:
            pt, sp = 0.0, 1.0 + (sp - 1.0) * 0.5  # Piper: keine Tonhöhe, Tempo nur halb so stark verändern
        smp, sr, tempo = synth(s, sp)
        chunks += [_pitch_shift(smp, sr, pt, tempo) * gain, np.zeros(int(sr * pause), np.float32)]
    return np.concatenate(chunks), sr


def _write_wav(out: Path, samples, sr):
    pcm = (np.clip(np.asarray(samples, dtype=np.float32), -1, 1) * 32767).astype(np.int16)
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sr))
        wf.writeframes(pcm.tobytes())
    return out


def tts(cfg, text, out: Path, voice=None):
    voice = voice or settings(cfg)["voice"]
    if voice.startswith("cb:"):
        try:
            return _tts_chatterbox(cfg, text, out, voice)
        except Exception as ex:  # noqa: BLE001
            print(f"  (Chatterbox nicht verfügbar: {str(ex)[:140]} – nutze Piper „Thorsten“)")
            return _tts_piper(cfg, text, out, "de_DE-thorsten-high")
    if voice.startswith("kokoro:"):
        try:
            return _tts_kokoro(cfg, text, out, voice)
        except Exception as ex:  # noqa: BLE001
            if not voice_path(cfg, "en_US-ryan-high").exists():
                raise
            print(f"  (Kokoro nicht verfügbar: {str(ex)[:80]} – nutze Piper „Ryan“)")
            return _tts_piper(cfg, text, out, "en_US-ryan-high")
    return _tts_piper(cfg, text, out, voice)


def tts_dialog(cfg, scenes, voices, out: Path, gap=0.15):
    """Duo: jede Szene mit der Stimme ihres Sprechers, aneinandergehängt. Liefert exakte Szenen-Zeiten."""
    out.parent.mkdir(parents=True, exist_ok=True)
    parts, timed, t = [], [], 0.0
    for k, s in enumerate(scenes):
        raw = out.with_name(f"part{k}.wav")
        tts(cfg, s["line"], raw, voices[int(s.get("speaker", 1))])
        norm = out.with_name(f"part{k}_n.wav")  # gleiche Abtastrate für alle Stimmen + kurze Pause
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-ar", "24000", "-ac", "1",
                        "-af", f"apad=pad_dur={gap}", str(norm)], check=True)
        d = audio_seconds(norm)
        timed.append({**s, "start": t, "dur": d})
        parts.append(norm)
        t += d
    lst = out.with_name("parts.txt")
    lst.write_text("".join(f"file '{p.name}'\n" for p in parts))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    str(out)], check=True)
    return out, timed


def _tts_chatterbox(cfg, text, out: Path, voice):
    """Natürliche deutsche Stimme (Chatterbox, lokal) – Satz für Satz, mit Pausen und leichtem Tempo-Wechsel."""
    from . import chatterbox
    import io
    tmp = out.with_name(out.stem + "_cb.wav")
    t0, spoken = time.time(), 0.0

    def synth(s, speed):
        nonlocal spoken
        ex = 0.65 if s.rstrip().endswith("!") else 0.5   # Ausrufe etwas lebhafter
        r = chatterbox.synth(cfg, s, tmp, voice=voice, exaggeration=ex)
        spoken += r["secs"]
        with wave.open(io.BytesIO(tmp.read_bytes()), "rb") as rf:
            sr_ = rf.getframerate()
            pcm = np.frombuffer(rf.readframes(rf.getnframes()), np.int16)
        return pcm.astype(np.float32) / 32768, sr_, speed * settings(cfg)["speed"]
    samples, sr = _expressive(cfg, text, synth, pitch=False)
    tmp.unlink(missing_ok=True)
    _write_wav(out, samples, sr)
    print(f"   🎙 Chatterbox: {spoken:.0f} s Sprache in {time.time() - t0:.0f} s")
    return out


_PIPER = {}


def ensure_piper_voice(cfg, voice):
    """Piper-Stimme bei Bedarf herunterladen (Hugging Face, ~60–110 MB)."""
    vp = voice_path(cfg, voice)
    if vp.exists() and vp.with_suffix(".onnx.json").exists():
        return vp
    vp.parent.mkdir(parents=True, exist_ok=True)
    print(f"  ⬇ Stimme {voice} wird einmalig geladen …")
    for url, dst in ((voice_url(voice), vp), (voice_url(voice) + ".json", vp.with_suffix(".onnx.json"))):
        r = requests.get(url, headers=UA, timeout=120)
        r.raise_for_status()
        dst.write_bytes(r.content)
    return vp


def _tts_piper(cfg, text, out: Path, voice=None):
    voice = voice or settings(cfg)["voice"]
    vp = voice_path(cfg, voice)
    if not vp.exists():
        try:
            ensure_piper_voice(cfg, voice)
        except Exception as ex:  # noqa: BLE001
            raise RuntimeError(f"Stimme {voice} fehlt und konnte nicht geladen werden: {str(ex)[:80]}")
    from piper import PiperVoice
    if str(vp) not in _PIPER:
        _PIPER[str(vp)] = PiperVoice.load(str(vp))
    v = _PIPER[str(vp)]
    import io

    def synth(s, speed):
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            if hasattr(v, "synthesize_wav"):   # piper-tts ≥ 1.3
                v.synthesize_wav(s, wf)
            else:                               # piper-tts 1.2
                v.synthesize(s, wf)
        buf.seek(0)
        with wave.open(buf, "rb") as rf:
            sr_ = rf.getframerate()
            pcm = np.frombuffer(rf.readframes(rf.getnframes()), np.int16)
        return pcm.astype(np.float32) / 32768, sr_, speed * settings(cfg)["speed"]
    samples, sr = _expressive(cfg, text, synth, pitch=False)
    _write_wav(out, samples, sr)
    return out


def audio_seconds(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


# ---------------------------------------------------------------- 5. Bilder (Pexels)
def pexels_clip(cfg, query, used):
    key = settings(cfg)["pexels_key"]
    if not key:
        return None
    r = requests.get("https://api.pexels.com/videos/search", headers={"Authorization": key, **UA}, timeout=30,
                     params={"query": query, "orientation": "portrait", "size": "medium", "per_page": 8})
    if r.status_code in (401, 403):
        raise RuntimeError("Pexels-Schlüssel ungültig (Einstellungen → Animierte Shorts).")
    r.raise_for_status()
    for v in r.json().get("videos", []):
        if v["id"] in used:
            continue
        files = [f for f in v.get("video_files", []) if f.get("file_type") == "video/mp4"
                 and (f.get("height") or 0) >= 960 and (f.get("height") or 0) > (f.get("width") or 0)]
        if not files:
            continue
        f = sorted(files, key=lambda f: abs((f.get("height") or 0) - 1920))[0]
        dst = C.work_dir(cfg) / "broll" / f"pexels_{v['id']}.mp4"
        if not dst.exists():
            from .providers import download_file
            download_file(f["link"], dst, max_bytes=300 * 1024 ** 2)
        used.add(v["id"])
        return dst
    return None


def pixabay_clip(cfg, query, used):
    """Stock-Videos von Pixabay (kostenlos, Schlüssel sofort nach Anmeldung). Meist Querformat → wird zugeschnitten."""
    key = settings(cfg)["pixabay_key"]
    if not key:
        return None
    r = requests.get("https://pixabay.com/api/videos/", headers=UA, timeout=30,
                     params={"key": key, "q": query[:100], "per_page": 10, "safesearch": "true"})
    if r.status_code in (400, 401, 403) and "key" in r.text.lower():
        raise RuntimeError("Pixabay-Schlüssel ungültig (Einstellungen → Animierte Shorts).")
    r.raise_for_status()
    for v in r.json().get("hits", []):
        vid = f"pb{v['id']}"
        if vid in used:
            continue
        sizes = [s for s in (v.get("videos") or {}).values() if s.get("url") and (s.get("height") or 0) >= 720]
        if not sizes:
            continue
        # Hochformat bevorzugen, sonst die Größe, die beim Zuschnitt auf 9:16 am schärfsten bleibt
        f = sorted(sizes, key=lambda s: (s["height"] < s["width"], abs(s["height"] - 1920)))[0]
        dst = C.work_dir(cfg) / "broll" / f"pixabay_{v['id']}.mp4"
        if not dst.exists():
            from .providers import download_file
            download_file(f["url"], dst, max_bytes=300 * 1024 ** 2)
        used.add(vid)
        return dst
    return None


def stock_clip(cfg, query, used, credits):
    """Erst Pexels, dann Pixabay – je nachdem, welcher Schlüssel hinterlegt ist."""
    for name, fn in (("Pexels", pexels_clip), ("Pixabay", pixabay_clip)):
        c = fn(cfg, query, used)
        if c:
            credits.add(name)
            return c
    return None


def music_dir(cfg, write=False):
    """Musik des Themen-Profils (falls dort welche liegt), sonst die gemeinsame. write=True: Ordner zum Hochladen."""
    sd = (cfg.get("animated") or {}).get("studio_dir")
    if sd and write:
        return C.work_dir(cfg) / re.sub(r"[^\w-]", "", str(sd)) / "music"
    if sd:
        own = C.work_dir(cfg) / re.sub(r"[^\w-]", "", str(sd)) / "music"
        if own.exists() and any(own.iterdir()):
            return own
    return C.work_dir(cfg) / "music"


def pick_music(cfg):
    d = music_dir(cfg)
    files = [f for f in d.glob("*") if f.suffix.lower() in (".mp3", ".m4a", ".wav", ".ogg", ".aac")] if d.exists() else []
    return random.choice(files) if files else None


PALETTES = [("0x0f172a", "0x7c3aed"), ("0x111827", "0x0ea5e9"), ("0x1e1b4b", "0xdb2777"), ("0x052e16", "0x16a34a")]


# ---------------------------------------------------------------- 6. Schnitt
def _clip_len(path):
    try:
        return audio_seconds(path)
    except Exception:  # noqa: BLE001
        return 0.0


def render(cfg, script, words, audio: Path, broll, out: Path, hook=None, music=None):
    from .render import _ass
    dur = audio_seconds(audio)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".tmp.mp4")
    ass = out.with_suffix(".ass")
    _ass(words, 0, dur, ass, cfg["clips"].get("subtitle_style", "bold"),
         hook if cfg["clips"].get("hook_overlay", True) else None, cfg["clips"].get("hook_seconds", 3))
    ass_arg = str(ass).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    inputs, chains = [], []
    from .studio import Camera
    cam = Camera()
    if broll and isinstance(broll[0], dict):
        # Szenen-Modus: jede Szene hat ihre eigene Dauer; Bilder bekommen Kamerafahrt/Zoom (Ken Burns)
        total = sum(s["dur"] for s in broll)
        if abs(total - dur) > 0.05:
            broll[-1]["dur"] += dur - total
        for i, s in enumerate(broll):
            d = max(0.3, s["dur"])
            frames = max(2, int(round(d * FPS)))
            if s.get("kind") == "image":
                inputs += ["-i", str(s["path"])]
                zp = cam.next(frames)  # wechselnde Kamerabewegung, nie zweimal dieselbe hintereinander
                chains.append(f"[{i}:v]scale={int(W * 1.5)}:{int(H * 1.5)}:force_original_aspect_ratio=increase,"
                              f"crop={int(W * 1.5)}:{int(H * 1.5)},zoompan={zp}:d={frames}:s={W}x{H}:fps={FPS},"
                              f"setsar=1,trim=duration={d:.3f},setpts=PTS-STARTPTS[v{i}]")
            else:
                inputs += ["-stream_loop", "-1", "-t", f"{d + 0.05:.3f}", "-i", str(s["path"])]
                chains.append(f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,"
                              f"fps={FPS},trim=duration={d:.3f},setpts=PTS-STARTPTS,eq=brightness=-0.06[v{i}]")
        chains.append("".join(f"[v{i}]" for i in range(len(broll))) + f"concat=n={len(broll)}:v=1:a=0[bg]")
        n_in = len(broll)
    elif broll:
        # schnelle Schnitte: alle ~cut_seconds ein neues Bild; Clips werden bei Bedarf mit anderem Ausschnitt wiederverwendet
        cut = max(1.2, settings(cfg)["cut_seconds"])
        n = max(len(broll), min(30, int(np.ceil(dur / cut))))
        seg = dur / n
        lens = {b: _clip_len(b) for b in broll}
        for i in range(n):
            b = broll[i % len(broll)]
            rnd = (i // len(broll)) * 0.37 % 1  # beim Wiederholen andere Stelle im Clip
            start = max(0.0, (lens[b] - seg - 0.1)) * rnd
            inputs += ["-ss", f"{start:.2f}", "-stream_loop", "-1", "-t", f"{seg + 0.05:.3f}", "-i", str(b)]
            zoom = 1.0 + (0.06 if i % 2 else 0.0)  # abwechselnd leicht reingezoomt → mehr Dynamik
            chains.append(f"[{i}:v]scale={int(W * zoom)}:{int(H * zoom)}:force_original_aspect_ratio=increase,"
                          f"crop={W}:{H},setsar=1,fps={FPS},trim=duration={seg:.3f},setpts=PTS-STARTPTS,"
                          f"eq=brightness=-0.06:saturation=1.1[v{i}]")
        chains.append("".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[bg]")
        n_in = n
    else:
        c0, c1 = random.choice(PALETTES)
        inputs += ["-f", "lavfi", "-t", f"{dur:.3f}", "-i",
                   f"gradients=s={W}x{H}:c0={c0}:c1={c1}:speed=0.008:r={FPS}"]
        chains.append("[0:v]setsar=1[bg]")
        n_in = 1
    chains.append(f"[bg]ass='{ass_arg}',drawbox=x=0:y=ih-14:w=iw*t/{dur:.3f}:h=14:color=white@0.85:t=fill[v]")
    inputs += ["-i", str(audio)]
    amap = f"{n_in}:a"
    if music:  # leise Hintergrundmusik, sanft ein- und ausgeblendet
        vol = max(0.02, min(0.5, settings(cfg)["music_volume"]))
        inputs += ["-stream_loop", "-1", "-i", str(music)]
        chains.append(f"[{n_in + 1}:a]volume={vol},afade=t=in:d=1,afade=t=out:st={max(0, dur - 1.5):.2f}:d=1.5,"
                      f"atrim=duration={dur:.3f}[mus];[{n_in}:a][mus]amix=inputs=2:duration=first:normalize=0[aud]")
        amap = "[aud]"
    cmd = ["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(chains),
           "-map", "[v]", "-map", amap, "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(tmp)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    ass.unlink(missing_ok=True)
    if r.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("Rendern fehlgeschlagen: " + r.stderr.strip()[-300:])
    tmp.replace(out)
    return out, dur


# ---------------------------------------------------------------- Gesamtablauf
def scene_clip(cfg, clip):
    """Fertigen Szenen-Clip bereitstellen: https-Adresse → einmal herunterladen (Cache), sonst Datei im Datenordner."""
    if not clip:
        return None
    if re.match(r"https?://", clip):
        dst = C.work_dir(cfg) / "broll" / f"ext_{hashlib.md5(clip.encode()).hexdigest()[:16]}.mp4"
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            r = requests.get(clip, timeout=120, stream=True)
            r.raise_for_status()
            tmp = dst.with_suffix(".part")
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
            tmp.replace(dst)
        return str(dst)
    p = Path(clip).expanduser()
    if not p.is_absolute():
        p = C.work_dir(cfg) / p
    if not p.is_file():
        raise RuntimeError(f"Szenen-Clip nicht gefunden: {clip}")
    return str(p)


def _clip_or_none(cfg, s):
    try:
        return scene_clip(cfg, s.get("clip"))
    except Exception as ex:  # noqa: BLE001
        print(f"    ✗ Szenen-Clip nicht nutzbar ({str(ex)[:80]}) – nehme KI-Bild")
        return None


def ai_scenes(cfg, sc, words, dur, work, credits, seed0=None):
    """Pro Szene ein passendes KI-Bild erzeugen. Fallen zu viele aus, wird auf Stock-Videos umgeschaltet."""
    from . import imagegen
    scenes = scene_times(sc["scenes"], words, dur)
    # genug Bilder: etwa alle 4,5 s ein neues – zu lange Szenen bekommen ein zweites Motiv (anderer Blickwinkel)
    want = max(4, min(12, round(dur / 4.5)))
    variants = ["wide establishing shot", "dramatic close-up detail", "different camera angle, dynamic composition"]
    guard = 0
    while len(scenes) < want and guard < 20:
        guard += 1
        k = max(range(len(scenes)), key=lambda i: scenes[i]["dur"] * (0 if scenes[i].get("clip") else 1))
        s0 = scenes[k]
        if s0["dur"] < 3.0 or s0.get("clip"):
            break
        half = s0["dur"] / 2
        a = {**s0, "dur": half}
        b = {**s0, "start": s0["start"] + half, "dur": half,
             "image": f"{s0['image']}, {variants[guard % len(variants)]}"}
        scenes[k:k + 1] = [a, b]
    cut = max(1.5, settings(cfg)["cut_seconds"])
    # lange Szenen bekommen ein ZWEITES, eigenes Motiv (statt dasselbe Bild zweimal)
    shots_plan = []
    for k, s in enumerate(scenes):
        cp = _clip_or_none(cfg, s)
        if cp:
            shots_plan.append({"clip": cp, "dur": s["dur"]})
            continue
        parts = 2 if s["dur"] > cut * 1.8 else 1
        for p in range(parts):
            prompt = s["image"] if p == 0 else f"{s['image']}, {SHOT_VARIANTS[(k + p) % len(SHOT_VARIANTS)]}"
            shots_plan.append({"prompt": prompt, "dur": s["dur"] / parts})
    n_fix = sum(1 for sp in shots_plan if sp.get("clip"))
    print(f"  🖼 Erzeuge {len(shots_plan) - n_fix} KI-Bilder" + (f" + {n_fix} fertige Szenen-Clips" if n_fix else "") + " …")
    shots, fails, seen = [], 0, set()
    seed0 = seed0 if seed0 is not None else random.randint(1, 10 ** 6)
    imagegen.BLOCKED["pollinations"] = False
    for k, sp in enumerate(shots_plan):
        if sp.get("clip"):
            shots.append({"kind": "video", "path": sp["clip"], "dur": sp["dur"]})
            continue
        try:
            img = unique_image(cfg, sp["prompt"], _pseed(seed0, sp["prompt"]), seen)
        except RuntimeError as ex:
            if "ungültig" in str(ex):
                raise
            if "Anmeldung" in str(ex) and not (cfg.get("animated") or {}).get("cf_token"):
                print("    ✗ Pollinations verlangt eine Anmeldung – bitte Cloudflare einrichten "
                      "(Einstellungen → Animierte Shorts). Nutze für diesen Short Stock-Videos.")
                return []
            fails += 1
            print(f"    ✗ Bild {k + 1}: {str(ex)[:90]}")
            if shots:  # kein Ersatz durch ein Wiederholungsbild – vorheriges Bild läuft einfach länger
                shots[-1]["dur"] += sp["dur"]
            continue
        shots.append({"kind": "image", "path": img, "dur": sp["dur"]})
    if not shots or fails > (len(shots_plan) - n_fix) / 2:
        print("  (zu viele Bilder fehlgeschlagen – nutze Stock-Videos)")
        return []
    if len(shots) > n_fix:
        credits.add("KI")
    print(f"  🎞 {len(shots) - n_fix} KI-Bilder, {n_fix} Szenen-Clips")
    return shots


SHOT_VARIANTS = ["wide establishing shot", "dramatic close-up detail", "low angle shot, dynamic composition",
                 "top-down view", "over-the-shoulder perspective", "side view, cinematic depth"]


def _pseed(seed0, prompt):
    """Startwert aus Short-Startwert + Bild-Beschreibung: gleiche Beschreibung → gleiches Bild (auch in der 2. Sprache)."""
    return (seed0 + int(hashlib.md5(prompt.encode()).hexdigest()[:6], 16)) % 10 ** 7


def unique_image(cfg, prompt, seed, seen):
    """KI-Bild erzeugen und sicherstellen, dass es im selben Short nicht doppelt vorkommt."""
    import hashlib
    from . import imagegen
    for attempt in range(3):
        p = prompt if attempt == 0 else f"{prompt}, {SHOT_VARIANTS[(seed + attempt) % len(SHOT_VARIANTS)]}"
        img = imagegen.generate(cfg, p, C.work_dir(cfg) / "aiimages", seed + attempt * 7919)
        h = hashlib.md5(Path(img).read_bytes()).hexdigest()
        if h not in seen:
            seen.add(h)
            return img
    raise RuntimeError("nur doppelte Bilder erhalten")


def presenter_segments(cfg, sc, words, dur, credits, used, scenes=None, speaker=1, duo=False, seed0=None):
    """YouTuber-Layout: Abschnitte festlegen (A = Moderator spricht, B = Zwischenbild/-video, T = Duo-Bild) und
    B-Bilder erzeugen. Duo: Einstieg mit beiden, danach wechseln Sprecher-Bild und Zwischenbilder."""
    from . import imagegen, studio
    scenes = scenes or [{**s, "speaker": speaker} for s in scene_times(sc["scenes"], words, dur)]
    if settings(cfg)["layout"] == "pip":  # Moderator nur klein im Kreis, durchgehend Zwischenbilder
        roles = ["B"] * len(scenes)
    elif duo:
        roles = ["T"] + [("A" if i % 2 == 0 else "B") for i in range(len(scenes) - 2)] + (["A"] if len(scenes) > 1 else [])
    else:
        roles = studio.plan_roles(len(scenes))
    segs = []
    for s, r in zip(scenes, roles):
        cp = _clip_or_none(cfg, s) if s.get("clip") else None
        if cp:  # fertiger Clip: ganze Szene als Zwischen-Video
            segs.append({**s, "role": "B", "kind": "video", "path": cp, "fixed": True})
            continue
        if r == "A" and s["dur"] > 5.5 and s is not scenes[-1]:  # langer Moderator-Teil → danach ein Zwischenbild
            segs += [{**s, "role": "A", "dur": 3.2}, {**s, "role": "B", "start": s["start"] + 3.2, "dur": s["dur"] - 3.2}]
        elif r == "B" and s["dur"] > 4.5:                          # langes Zwischenbild → zwei Motive
            h = s["dur"] / 2
            segs += [{**s, "role": "B", "dur": h},
                     {**s, "role": "B", "start": s["start"] + h, "dur": h,
                      "image": f"{s['image']}, {SHOT_VARIANTS[len(segs) % len(SHOT_VARIANTS)]}"}]
        else:
            segs.append({**s, "role": r})
    n_b = sum(1 for s in segs if s["role"] == "B")
    print(f"  🎥 {'Kreis-Layout' if settings(cfg)['layout'] == 'pip' else 'YouTuber-Layout'}{' (Duo)' if duo else ''}: "
          f"{len(segs) - n_b} Moderator-Abschnitte, {n_b} Zwischenbilder")
    mix = settings(cfg)["mix_video"]
    imagegen.BLOCKED["pollinations"] = False
    ok_img, seen = 0, set()
    seed0 = seed0 if seed0 is not None else random.randint(1, 10 ** 6)
    for k, sg in enumerate(segs):
        if sg["role"] != "B" or sg.get("fixed"):
            continue
        path, kind = None, "image"
        if mix and k % 3 == 2:  # jedes dritte Zwischenbild als kurzer Videoausschnitt
            try:
                path = stock_clip(cfg, sc["visuals"][k % len(sc["visuals"])], used, credits)
                kind = "video" if path else "image"
            except Exception:  # noqa: BLE001
                path = None
        if not path:
            try:
                path = unique_image(cfg, sg["image"], _pseed(seed0, sg["image"]), seen)
                kind, ok_img = "image", ok_img + 1
                credits.add("KI")
            except RuntimeError as ex:
                if "ungültig" in str(ex):
                    raise
                print(f"    ✗ Zwischenbild {k + 1}: {str(ex)[:90]}")
                try:  # Ersatz: Stock-Video
                    path = stock_clip(cfg, sc["visuals"][k % len(sc["visuals"])], used, credits)
                    kind = "video"
                except Exception:  # noqa: BLE001
                    path = None
        if path:
            sg.update(kind=kind, path=path)
        else:
            sg["role"] = "A"  # kein Bild → Moderator spricht weiter
    return segs


def normalize_script(j, fallback_title="", duo=False):
    """Skript-JSON (z. B. von Claude) prüfen und in das interne Format bringen."""
    script = re.sub(r"[#*_]+", "", str(j.get("script") or "")).strip()
    scenes = []
    for sc_ in j.get("scenes") or []:
        if isinstance(sc_, dict) and str(sc_.get("line", "")).strip() and str(sc_.get("image", "")).strip():
            sp = sc_.get("speaker")
            scenes.append({"line": re.sub(r"\s+", " ", str(sc_["line"])).strip(), "image": str(sc_["image"]).strip()[:600],
                           "speaker": 2 if duo and str(sp).strip() in ("2", "B", "b") else 1})
            if str(sc_.get("clip") or "").strip():  # fertiger Video-Clip (z. B. Higgsfield) statt KI-Bild
                scenes[-1]["clip"] = str(sc_["clip"]).strip()[:500]
    if not script and scenes:
        script = " ".join(x["line"] for x in scenes)
    if len(script.split()) < 25:
        raise ValueError("script fehlt oder ist zu kurz (mind. 25 Wörter)")
    if len(scenes) < 3:
        raise ValueError("mindestens 3 scenes mit line und image nötig")
    vis = [str(v) for v in (j.get("visuals") or []) if str(v).strip()][:8] or [scenes[0]["image"][:60]]
    tags = [re.sub(r"\s+", "", h if str(h).startswith("#") else "#" + str(h)) for h in (j.get("hashtags") or ["#shorts"])][:6]
    return {"title": str(j.get("title") or fallback_title)[:95], "hook": str(j.get("hook") or "")[:60],
            "script": script, "visuals": vis, "hashtags": tags, "scenes": scenes[:12],
            "entities": [str(e) for e in (j.get("entities") or []) if str(e).strip()][:6]}


def produce_scripts(cfg, db, t, idea, scripts, review=None, facts=None):
    """Fertige Skripte (z. B. von Claude geschrieben und geprüft) direkt produzieren: {"en": {...}, "de": {...}}."""
    cfg = C.for_topic(cfg, t)
    host, duo, _ = hosts(cfg, db, t)
    langs = [lg for lg in ("en", "de") if lg in scripts]
    norm = {lg: normalize_script(scripts[lg], idea["title"], duo) for lg in langs}  # erst alles prüfen
    seed0 = int(hashlib.sha1(idea["id"].encode()).hexdigest()[:8], 16) % 10 ** 6
    if facts is None:
        facts = [{"title": idea.get("channel", ""), "text": idea.get("description", ""), "lang": "news",
                  "url": idea.get("url", "")}] if idea.get("kind") == "news" else []
    made = 0
    for lg in langs:
        print(f"🎬 Produziere {lg.upper()}: „{norm[lg]['title']}“ ({len(norm[lg]['script'].split())} Wörter)")
        made += _produce(cfg, db, t, idea, facts, norm[lg], lg, host, duo, seed0, review,
                         suffix=f"_{lg}" if len(langs) > 1 else "")
    return made


class ScriptRejected(RuntimeError):
    """Die Prüfinstanz hat das Skript (auch nach Überarbeitung) abgelehnt – nächste Idee nehmen."""

    def __init__(self, msg, review=None, script=None):
        super().__init__(msg)
        self.review, self.script = review, script


REVIEW = """You are a strict, experienced YouTube Shorts editor. Judge this finished voice-over script BEFORE it is
produced. Be honest and critical - most drafts deserve 5-7, only truly scroll-stopping scripts get 9-10.

CHANNEL: {topic}
CHANNEL GOALS:
{goals}

SOURCE / SUBJECT: {title}
SOURCE FACTS (for checking): {facts}

SCRIPT:
Title: {s_title}
On-screen hook: {s_hook}
Voice-over: {script}

Score each from 1 to 10:
- hook: does the first sentence stop the scroll within 2 seconds?
- virality: curiosity gap, emotion or surprise, pacing, a payoff, would people comment or share it?
- sense: is it logical and coherent, ONE clear story, understandable for a layperson, no contradictions,
  no claims that are not backed by the source facts or common knowledge, no filler or nonsense sentences?
- goal_fit: does it serve the channel goals?

HARD RULES (apply them strictly):
- if ANY claim is not backed by the source facts or common knowledge: sense max 4
- vague futurism or hype without one concrete, new, checkable fact (who did what, when): sense max 5, virality max 5
- repetitive (the same idea said twice or more): virality max 6
- a scene, sentence or idea that has nothing to do with the main story: sense max 5

Answer only with JSON: {{"hook": n, "virality": n, "sense": n, "goal_fit": n, "verdict": "one short sentence",
"problems": ["concrete problem", ...], "improvements": ["concrete instruction for the rewrite", ...]}}"""

DEFAULT_GOALS = ("Viewers should understand the latest AI and robotics news in under a minute, be surprised by "
                 "something new and want to follow the channel. Accurate, no clickbait lies, no hype without facts.")


def review_script(cfg, sc, idea, facts, topic_name, goals):
    """Prüfinstanz: bewertet Hook, Viralität, Sinnhaftigkeit und Passung zu den Kanalzielen (je 1-10)."""
    s = settings(cfg)
    fact_txt = " | ".join(f"{f['title']}: {f['text'][:600]}" for f in facts)[:2000] or "(none)"
    prompt = REVIEW.format(topic=topic_name, goals=(goals or DEFAULT_GOALS)[:2400], title=idea["title"],
                           facts=fact_txt, s_title=sc["title"], s_hook=sc["hook"], script=sc["script"])
    j = {}
    for _ in range(2):
        try:
            raw = _ask(s, prompt, schema=False)
            m = re.search(r"\{.*\}", raw, re.S)
            j = json.loads(m.group(0) if m else raw)
            if isinstance(j, dict) and "sense" in j:
                break
        except (ValueError, AttributeError, TypeError):
            j = {}
    def num(k):
        try:
            return max(1.0, min(10.0, float(j.get(k))))
        except (TypeError, ValueError):
            return None
    sc_ = {k: num(k) for k in ("hook", "virality", "sense", "goal_fit")}
    if any(v is None for v in sc_.values()):
        return None  # Prüfer hat nicht sauber geantwortet → nicht blockieren
    # kleine lokale Modelle bewerten zu milde: eigene Kritik muss sich in der Note niederschlagen
    probs = " ".join(str(x) for x in (j.get("problems") or []) if isinstance(j.get("problems"), list)).lower()
    if re.search(r"not (supported|backed|accurate|verified)|unsupported|invent|made.up|speculat|no (source|evidence)|"
                 r"inaccura|false|wrong|unbelegt|nicht belegt|erfunden", probs):
        sc_["sense"] = min(sc_["sense"], 4.0)
    if re.search(r"vague|generic|hype|unclear|no concrete|not specific|abstract|vage|allgemein", probs):
        sc_["sense"] = min(sc_["sense"], 5.0)
        sc_["virality"] = min(sc_["virality"], 5.0)
    if re.search(r"repetit|redundan|repeats|wiederhol", probs):
        sc_["virality"] = min(sc_["virality"], 6.0)
    total = round(0.25 * sc_["hook"] + 0.30 * sc_["virality"] + 0.30 * sc_["sense"] + 0.15 * sc_["goal_fit"], 1)
    lst = lambda k: [str(x)[:200] for x in (j.get(k) or []) if str(x).strip()][:5] if isinstance(j.get(k), list) else []
    return {**sc_, "total": total, "verdict": str(j.get("verdict", ""))[:200],
            "problems": lst("problems"), "improvements": lst("improvements")}


def _print_review(r, n):
    print(f"  🧪 Prüfung {n}: {r['total']}/10  (Hook {r['hook']:.0f} · Viral {r['virality']:.0f} · "
          f"Sinn {r['sense']:.0f} · Ziele {r['goal_fit']:.0f})  {r['verdict'][:110]}")
    for p_ in r["problems"][:3]:
        print(f"     – {p_[:140]}")


def full_goals(cfg, t):
    """Kanalziele + Erkenntnisse der Vorbild-Analyse (Top-Shorts der Nische)."""
    from . import benchmark
    goals = (t.get("goals") or "").strip()
    bm = benchmark.prompt_block(cfg, t)
    if bm:
        goals = ((goals or DEFAULT_GOALS) + "\n\n" + bm).strip()
    return goals


def checked_script(cfg, t, idea, facts, examples, duo, lang):
    """Skript schreiben und von der Prüfinstanz bewerten lassen; zu schwach → einmal mit Kritik neu schreiben."""
    name, goals = t["name"], full_goals(cfg, t)
    min_score = float(t.get("review_min", 6))
    style = t["inputs"].get("style", "")
    sc = write_script(cfg, idea, facts, name, examples, style, duo=duo, lang=lang, goals=goals)
    print(f"  „{sc['title']}“ – {len(sc['script'].split())} Wörter")
    if min_score <= 0:
        return sc, None
    r = review_script(cfg, sc, idea, facts, name, goals)
    if not r:
        print("  🧪 Prüfung: keine verwertbare Bewertung – Skript wird trotzdem verwendet")
        return sc, None
    _print_review(r, 1)
    if r["total"] >= min_score and r["sense"] >= 5:
        return sc, r
    print(f"  ✍ Unter Mindestwert {min_score:g} – KI überarbeitet das Skript mit der Kritik …")
    fb = "\n".join(f"- {x}" for x in r["problems"] + r["improvements"]) or f"- {r['verdict']}"
    sc2 = write_script(cfg, idea, facts, name, examples, style, duo=duo, lang=lang, feedback=fb, goals=goals)
    print(f"  „{sc2['title']}“ – {len(sc2['script'].split())} Wörter")
    r2 = review_script(cfg, sc2, idea, facts, name, goals)
    if r2:
        _print_review(r2, 2)
    if r2 and r2["total"] >= r["total"]:
        sc, r = sc2, r2
    if r["total"] < min_score or r["sense"] < 5:
        raise ScriptRejected(f"Prüfinstanz: Skript abgelehnt ({r['total']}/10, Mindestwert {min_score:g}) – "
                             f"{r['verdict'][:120]}", r, sc)
    return sc, r


TRANSLATE = """Translate this YouTube Shorts script into natural, casual GERMAN as spoken by a German tech YouTuber
("du"-Form, short punchy sentences, keep "..." and "!" for the energy). Translate the meaning, not word by word.
English product and company names stay as they are. Write numbers as words where they are spoken naturally.
Keep EXACTLY the same number of lines in the same order.

INPUT JSON:
{data}

Answer only with JSON: {{"title": "German title, max 70 characters", "hook": "German on-screen hook, max 6 words",
"lines": ["German line 1", "German line 2", ...], "hashtags": ["#...", ...]}}"""


def translate_script(cfg, sc):
    """Deutsche Fassung desselben Skripts: gleiche Szenen und Bild-Beschreibungen (→ dieselben KI-Bilder)."""
    s = settings(cfg)
    data = json.dumps({"title": sc["title"], "hook": sc["hook"], "lines": [x["line"] for x in sc["scenes"]],
                       "hashtags": sc["hashtags"]}, ensure_ascii=False)
    for _ in range(2):
        try:
            raw = _ask(s, TRANSLATE.format(data=data), schema=False)
            m = re.search(r"\{.*\}", raw, re.S)
            j = json.loads(m.group(0) if m else raw)
        except (ValueError, AttributeError, TypeError):
            continue
        lines = [re.sub(r"\s+", " ", str(x)).strip() for x in (j.get("lines") or []) if str(x).strip()]
        if len(lines) != len(sc["scenes"]):
            continue
        tags = [re.sub(r"\s+", "", h if str(h).startswith("#") else "#" + str(h)) for h in (j.get("hashtags") or [])][:6]
        return {**sc, "title": str(j.get("title") or sc["title"])[:95], "hook": str(j.get("hook") or sc["hook"])[:60],
                "script": re.sub(r"[#*_]+", "", " ".join(lines)),
                "scenes": [{**x, "line": ln} for x, ln in zip(sc["scenes"], lines)],
                "hashtags": tags or sc["hashtags"]}
    return None


def hosts(cfg, db, t):
    """(Moderator-Nr., Duo?, Namen) für den nächsten Short."""
    st_ = settings(cfg)
    from . import studio as _st
    youtuber = st_["visual_mode"] == "studio" and st_["layout"] in ("youtuber", "pip")
    has2 = _st.source_path(cfg, 2).exists()
    duo = youtuber and st_["host_mode"] == "duo" and has2 and _st.source_path(cfg, 1).exists()
    host = 1
    if st_["host_mode"] == "alternate" and has2:  # abwechselnd pro Short
        host = 1 + db.q("SELECT COUNT(DISTINCT source_id) n FROM clips WHERE topic=?", (t["name"],))[0]["n"] % 2
    return host, duo, ((st_["host1_name"], st_["host2_name"]) if duo else None)


def script_story(cfg, db, t, idea, examples=()):
    """Story recherchieren, Skript schreiben, prüfen und übersetzen – OHNE Produktion.
    Rückgabe: {"scripts": {lang: sc}, "review": {...}|None, "facts": [...]}. ScriptRejected bei zu schwachem Skript."""
    cfg = C.for_topic(cfg, t)
    if idea.get("kind") == "news":
        print(f"📰 News: „{idea['title'][:80]}“ ({idea['channel']})")
    else:
        print(f"💡 Idee: „{idea['title'][:80]}“ ({idea.get('views') or 0:,} Aufrufe, {idea['channel']})")
    facts = []
    try:
        # News: keine allgemeinen Themen-Artikel als Fallback – sonst schweift das Skript auf andere Themen ab
        facts = research(idea, topic_words=() if idea.get("kind") == "news" else _keywords(t))
        print("  📚 Fakten: " + (", ".join(f"{f['title']} ({f['lang']})" for f in facts) or "– keine passenden Artikel"))
    except Exception as ex:  # noqa: BLE001
        print(f"  (Wikipedia nicht erreichbar: {str(ex)[:80]})")
    if idea.get("kind") == "news" and idea.get("description"):
        facts.insert(0, {"title": idea["channel"], "text": idea["description"], "lang": "news", "url": idea["url"]})
    _, duo, duo_names = hosts(cfg, db, t)
    langs = topic_langs(t)
    master = langs[0]
    print(f"  ✍ KI schreibt eigenes Skript" + (" auf Deutsch" if master == "de" else "")
          + (f" (Duo: {duo_names[0]} & {duo_names[1]})" if duo else "") + " …")
    sc, review = checked_script(cfg, t, idea, facts, examples, duo_names, master)
    out = {master: sc}
    for lang in langs[1:]:
        print("  🇩🇪 Deutsche Fassung (gleiche Story, gleiche Bilder) …")
        sc_l = translate_script(cfg, sc)
        if not sc_l:
            print("  (Übersetzung uneinheitlich – KI schreibt die deutsche Fassung direkt)")
            sc_l = write_script(cfg, idea, facts, t["name"], examples, t["inputs"].get("style", ""),
                                duo=duo_names, lang=lang, goals=full_goals(cfg, t))
        print(f"  „{sc_l['title']}“ – {len(sc_l['script'].split())} Wörter")
        out[lang] = sc_l
    return {"scripts": out, "review": review,
            "facts": [{"title": f["title"], "lang": f["lang"], "url": f.get("url", "")} for f in facts]}


def make_short(cfg, db, t, idea, examples=()):
    """Ein Top-Thema → je ein Short pro Sprache (ohne Skript-Liste). Gibt die Zahl der Shorts zurück."""
    st = script_story(cfg, db, t, idea, examples)
    return produce_scripts(cfg, db, t, idea, st["scripts"], st["review"], st["facts"])


def _produce(cfg, db, t, idea, facts, sc, lang, host, duo, seed0, review=None, suffix=""):
    from . import highlights
    from . import studio as _st
    name, wd = t["name"], C.work_dir(cfg)
    st_ = settings(cfg)
    youtuber = st_["visual_mode"] == "studio" and st_["layout"] in ("youtuber", "pip")
    voices = {1: st_["voice_de"], 2: st_["voice2_de"]} if lang == "de" else {1: st_["voice"], 2: st_["voice2"]}
    work = wd / "animated" / (idea["id"] + suffix)
    timed = None
    if duo:
        audio, timed = tts_dialog(cfg, sc["scenes"], voices, work / "voice.wav")
    else:
        audio = tts(cfg, sc["script"], work / "voice.wav", voices[host])
    words, _ = highlights.transcribe(audio, "base")  # Wort-Zeitstempel für die Untertitel
    dur = audio_seconds(audio)
    print(f"  🎙 Sprachaufnahme ({lang.upper()}): {dur:.0f} s")
    broll, used, credits = [], set(), set()
    mode = st_["visual_mode"]
    segs = None
    if youtuber and _st.presenter_assets(cfg, host):
        segs = presenter_segments(cfg, sc, words, dur, credits, used, scenes=timed, speaker=host, duo=duo, seed0=seed0)
    if segs is not None:
        pass
    elif mode in ("ai", "studio"):
        broll = ai_scenes(cfg, sc, words, dur, work, credits, seed0=seed0)
    n_clips = 0 if (broll or segs is not None) else max(3, min(10, round(dur / 4)))
    for q in (sc["visuals"] * 3)[:n_clips * 2]:
        if len(broll) >= n_clips:
            break
        try:
            c = stock_clip(cfg, q, used, credits)
            if c:
                broll.append(c)
        except RuntimeError:
            raise
        except Exception as ex:  # noqa: BLE001
            print(f"  (Stock-Video „{q}“: {str(ex)[:60]})")
    if broll and not isinstance(broll[0], dict):
        print(f"  🎞 Bilder: {len(broll)} Stock-Clips ({', '.join(sorted(credits))})")
    elif not broll and segs is None:
        print("  🎞 Bilder: animierter Farbverlauf (keine KI-Bilder/Stock-Videos verfügbar)")
    out = wd / "clips" / re.sub(r"[^\w-]+", "_", name) / f"anim_{idea['id']}{suffix}.mp4"
    music = pick_music(cfg)
    if music:
        print(f"  🎵 Musik: {music.name}")
    cov = None
    if st_["cover"] and (mode == "studio" or segs is not None):
        try:
            from . import cover as _cover
            from . import studio as _s2
            lg = None
            try:
                ev = _s2.logo_events(cfg, sc.get("entities"), sc["script"], words, dur)
                lg = ev[0]["card"] if ev else None
            except Exception:  # noqa: BLE001
                lg = None
            cov = _cover.make(work / "cover.png", sc["hook"] or sc["title"], lang, seed=idea["id"],
                              entities=sc.get("entities") or (), logo=lg, title=sc["title"])
            print("  🎯 Eyecatcher-Startbild erstellt")
        except Exception as ex:  # noqa: BLE001
            print(f"  (Startbild übersprungen: {str(ex)[:80]})")
            cov = None
    if segs is not None:
        from . import studio
        logos = studio.logo_events(cfg, sc.get("entities"), sc["script"], words, dur)
        if logos:
            print("  🏷 Logos: " + ", ".join(e["name"] for e in logos))
        studio.render_presenter(cfg, words, audio, segs, out, sc["hook"], music, logos, studio.tag_text(cfg, name),
                                cover=cov)
    elif mode == "studio":
        from . import studio
        shots = broll if broll and isinstance(broll[0], dict) else \
            [{"kind": "video", "path": b, "dur": dur / len(broll)} for b in broll]
        logos = studio.logo_events(cfg, sc.get("entities"), sc["script"], words, dur)
        if logos:
            print("  🏷 Logos: " + ", ".join(e["name"] for e in logos))
        print("  🤖 Studio" + (" mit Moderator" if studio.avatar_path(cfg) else " (noch kein Moderator gewählt)"))
        studio.render(cfg, words, audio, shots, out, sc["hook"], music, logos, studio.tag_text(cfg, name), cover=cov)
    else:
        render(cfg, sc["script"], words, audio, broll, out, sc["hook"], music)
    feats = highlights._features(sc["script"], dur, np.ones(4), np.ones(4), lang)
    if "heat" in idea:
        feats["heat"], feats["heat_why"] = idea["heat"], idea.get("heat_why", "")
    if review:
        feats["review"] = review
    lic = "Eigener Inhalt (KI-Skript)"
    wiki = [f["title"] for f in facts if f.get("lang") != "news"]
    if idea.get("kind") == "news":
        lic += f" | Quelle: {idea['channel']} – {idea['url']}"
    if wiki:
        lic += " | Fakten: Wikipedia (CC BY-SA): " + ", ".join(wiki)
    if broll or segs:
        stock = sorted(c for c in credits if c in ("Pexels", "Pixabay"))
        if stock:
            lic += " | Stock-Videos: " + ", ".join(stock)
        if "KI" in credits:
            lic += " | Bilder: KI-generiert"
    db.add_source({"id": idea["id"], "title": idea["title"], "channel": idea["channel"],
                   "webpage_url": idea["url"], "view_count": idea["views"]}, lic, None)
    score = 5 + min(idea["views"], 5_000_000) / 1_000_000 + (review["total"] - 6 if review else 0)
    db.add_clip(idea["id"], out, {"start": 0, "end": dur, "title": sc["title"], "text": sc["script"],
                                   "score": score, "features": feats, "hook": sc["hook"]}, name, lang)
    db.exec("UPDATE clips SET hashtags=? WHERE path=?", (" ".join(sc["hashtags"]), str(out)))
    for f in work.glob("*"):
        f.unlink(missing_ok=True)
    print(f"  ✅ Short fertig ({lang.upper()}, {dur:.0f} s)")
    return 1


_STOP = {"the", "and", "for", "with", "that", "this", "from", "new", "how", "why", "what", "der", "die", "das",
         "und", "mit", "für", "von", "ein", "eine", "neue", "neuer", "neues", "wie", "was", "ist", "sind", "jetzt"}


def _story_tokens(title):
    return {w.lower() for w in re.findall(r"[A-Za-zÄÖÜäöüß0-9][\w.\-]{2,}", title) if w.lower() not in _STOP}


def same_story(a, b):
    """Grob: Zwei Schlagzeilen meinen dieselbe Story (auch Englisch vs. Deutsch – Namen/Zahlen bleiben gleich)."""
    ta, tb = _story_tokens(a), _story_tokens(b)
    if not ta or not tb:
        return False
    common = ta & tb
    # gleiche Produktnummer/Version (GPT-6, Gemini 3) + noch ein gemeinsamer Name → dieselbe Story
    return (len(common) / min(len(ta), len(tb)) >= 0.6 or len(common) >= 3
            or (len(common) >= 2 and any(re.search(r"\d", w) for w in common)))


def recent_titles(db, t, days=3):
    return [r["title"] for r in db.q(
        "SELECT DISTINCT s.title FROM clips c JOIN sources s ON s.video_id=c.source_id WHERE c.topic=? AND c.created_at>?",
        (t["name"], time.time() - days * 86400)) if r["title"]]


def collect_ideas(cfg, db, t):
    """Neue Ideen eines Themas sammeln (News-Feeds + YouTube-Ideengeber), nach Trend-Wert sortiert."""
    from . import news
    s = settings(cfg)
    inp = t["inputs"]
    ideas = []
    if inp.get("feeds"):
        print(f"📰 Lese {len(inp['feeds'])} News-Feed(s) …")
        ideas += news.ideas(db, t)
        print(f"  {len(ideas)} neue Meldungen")
    if inp["search_queries"] or inp["channels"]:
        print("🔎 Suche erfolgreiche Videos als Ideengeber (offizielle YouTube-API) …")
        try:
            yt_ideas = find_ideas(cfg, db, t)
        except Exception as ex:  # noqa: BLE001
            yt_ideas = []
            print(f"  ✗ {str(ex)[:150]}")
        # abwechselnd News und Video-Ideen → mehr Abwechslung
        merged, a, b = [], ideas, yt_ideas
        for i in range(max(len(a), len(b))):
            merged += ([a[i]] if i < len(a) else []) + ([b[i]] if i < len(b) else [])
        ideas = merged
    if not ideas:
        print("  Keine neuen Ideen gefunden.")
        return []
    if s["trend_check"]:
        from . import trends
        print(f"🔥 Trend-Check für {len(ideas)} Ideen (YouTube, Hacker News, News-Quellen, Wikipedia) …")
        try:
            yt = _yt(cfg) if s["yt_trend_checks"] > 0 else None
        except Exception:  # noqa: BLE001
            yt = None
        trends.score(cfg, ideas, news.ALL_ITEMS, yt, s["yt_trend_checks"])
        for i, idea in enumerate(ideas[:8], 1):
            print(f"  {i}. 🔥 {idea['heat']:3d}  {idea['title'][:60]}  ({idea['heat_why']})")
        hot = [i for i in ideas if i["heat"] >= s["min_heat"]]
        if s["min_heat"] and len(hot) < len(ideas):
            print(f"  {len(ideas) - len(hot)} Ideen unter Mindest-Score {s['min_heat']} übersprungen")
        ideas = hot
        if not ideas:
            print("  Gerade kein Thema heiß genug – nächster Versuch beim nächsten Lauf.")
            return []
    return ideas


POOL_MAX = 8          # so viele bewertete Skripte dürfen höchstens auf Freigabe/Produktion warten
SCRIPTS_PER_RUN = 3   # so viele neue Skripte schreibt ein Lauf höchstens (nur Text – schnell, kein Bild-Kontingent)
POOL_DAYS = 4         # News-Skripte älter als das verfallen (Nachricht ist dann nicht mehr frisch)


def pool_settings(t):
    return {"auto_release": float(t.get("auto_release", 7.0)), "max": int(t.get("pool_max", POOL_MAX)),
            "per_run": int(t.get("scripts_per_run", SCRIPTS_PER_RUN))}


def produce_script_row(cfg, db, t, row):
    """Ein Skript aus der Liste produzieren (alle Sprachen). Gibt die Zahl der Shorts zurück."""
    idea, data = json.loads(row["idea"]), json.loads(row["data"])
    review = json.loads(row["review"]) if row["review"] else None
    print(f"\n🎬 Skript #{row['id']} ({row['score'] or '–'}/10): „{row['title'][:70]}“")
    try:
        n = produce_scripts(cfg, db, t, idea, data["scripts"], review, data.get("facts"))
    except Exception as ex:
        db.set_script(row["id"], status="failed", note=str(ex)[:300])
        raise
    db.set_script(row["id"], status="produced", note="")
    return n


def run_pool(cfg, db, t, examples=(), push_err=None, phase="all", take_pool=False):
    """1) neue Storys skripten + bewerten (Skript-Liste), 2) Gute automatisch freigeben, 3) Freigegebene produzieren.
    phase: "research" = nur 1+2 (Backlog füllen), "produce" = nur 2+3, "all" = alles.
    take_pool: ist nichts freigegeben, die besten bewerteten Skripte der Liste nehmen (Tagesablauf)."""
    if phase in ("all", "research"):
        fill_pool(cfg, db, t, examples, push_err)
    release_pool(db, t)
    if phase in ("all", "produce"):
        return produce_pool(cfg, db, t, push_err, take_pool)
    return 0


def fill_pool(cfg, db, t, examples=(), push_err=None):
    """Skript-Liste (Backlog) mit neuen, bewerteten Skripten auffüllen."""
    ps = pool_settings(t)
    name = t["name"]
    # alte News-Skripte verfallen lassen
    for r in db.scripts(name, ("pool", "approved")):
        if json.loads(r["idea"]).get("kind") == "news" and time.time() - r["created_at"] > POOL_DAYS * 86400:
            db.set_script(r["id"], status="expired", note="Nachricht älter als %d Tage" % POOL_DAYS)
    from . import benchmark
    benchmark.maybe_refresh(cfg, db, t)
    waiting = db.scripts(name, ("pool", "approved"))
    print(f"📝 Skript-Liste: {len(waiting)} bewertete Skripte warten")
    # 1) auffüllen
    if len(waiting) < ps["max"] and ps["per_run"] > 0:
        ideas = collect_ideas(cfg, db, t)
        known = recent_titles(db, t) + [r["title"] for r in db.scripts(name, ("pool", "approved", "produced"), 100)
                                        if time.time() - r["created_at"] < 7 * 86400]
        written, last_err, same = 0, None, 0
        for idea in ideas:
            if written >= ps["per_run"] or len(waiting) + written >= ps["max"]:
                break
            if db.script_known(idea["id"], name):
                continue
            dup = next((k for k in known if same_story(idea["title"], k)), None)
            if dup:
                print(f"  ⏭ „{idea['title'][:60]}“ – Story schon in der Liste/gemacht („{dup[:45]}“)")
                continue
            try:
                st = script_story(cfg, db, t, idea, examples)
                sid = db.add_script(name, idea, {"scripts": st["scripts"], "facts": st["facts"]}, st["review"])
                print(f"  📝 In die Skript-Liste: #{sid} ({(st['review'] or {}).get('total', '–')}/10)")
                written += 1
                known.append(idea["title"])
                last_err, same = None, 0
            except ScriptRejected as ex:
                sc_ = {"scripts": {topic_langs(t)[0]: ex.script}} if ex.script else {"scripts": {}}
                db.add_script(name, idea, sc_, ex.review, status="rejected", note=str(ex)[:300])
                print(f"  ⏭ {str(ex)[:200]}")
            except Exception as ex:  # noqa: BLE001
                db.add_failed(idea["id"], ex)
                print(f"  ✗ {str(ex)[:200]}")
                key = re.sub(r"0x[0-9a-f]+|\d+", "", str(ex))[:80]
                same = same + 1 if key == last_err else 1
                last_err = key
                if same >= 2:
                    print("  ⏹ Zweimal derselbe Fehler – Skripten für diesen Lauf beendet.")
                    if push_err:
                        push_err(cfg, f"Skripten abgebrochen (wiederholter Fehler): {str(ex)[:150]}")
                    break


def release_pool(db, t):
    """Skripte ab der eingestellten Note automatisch freigeben."""
    ps, name = pool_settings(t), t["name"]
    if ps["auto_release"] > 0:
        for r in db.scripts(name, "pool"):
            if (r["score"] or 0) >= ps["auto_release"]:
                db.set_script(r["id"], status="approved", note=f"automatisch freigegeben (≥ {ps['auto_release']:g})")
                print(f"  ✅ Skript #{r['id']} automatisch freigegeben ({r['score']}/10)")


def produce_pool(cfg, db, t, push_err=None, take_pool=False):
    """Freigegebene Skripte produzieren, beste zuerst (per_run Storys, je Sprache ein Short)."""
    s, name = settings(cfg), t["name"]
    todo = db.scripts(name, "approved")
    rest = len(db.scripts(name, "pool"))
    if not todo and take_pool and rest:
        todo = db.scripts(name, "pool")[: s["per_run"]]
        print(f"  Nichts freigegeben – Tagesablauf nimmt die {len(todo)} am besten bewerteten Skripte der Liste.")
        for r in todo:
            db.set_script(r["id"], status="approved", note="vom Tagesablauf ausgewählt (beste Note)")
    if not todo:
        print("  Kein freigegebenes Skript zum Produzieren" + (f" – {rest} warten auf deine Freigabe (Reiter „Skripte“)."
                                                                 if rest else "."))
        return 0
    made, stories = 0, 0
    recent = recent_titles(db, t)
    for r in todo:
        if stories >= s["per_run"]:
            break
        if any(same_story(r["title"], x) for x in recent):
            db.set_script(r["id"], status="expired", note="Story wurde inzwischen schon produziert")
            continue
        try:
            n = produce_script_row(cfg, db, t, r)
            made += n
            stories += 1 if n else 0
            recent.append(r["title"])
        except Exception as ex:  # noqa: BLE001
            print(f"  ✗ {str(ex)[:200]}")
            if push_err and ("fehlt" in str(ex) or "ungültig" in str(ex) or "gebraucht" in str(ex)):
                push_err(cfg, str(ex))
                break
    return made


def run_topic(cfg, db, t, push_err=None, phase="all", take_pool=False):
    from . import news
    cfg = C.for_topic(cfg, t)  # eigenes Profil des Themas (Moderator, Stimmen, Layout …)
    if C.has_profile(t):
        print(f"🎛 Eigenes Profil für „{t['name']}“")
    s = settings(cfg)
    inp = t["inputs"]
    if not inp["search_queries"] and not inp["channels"] and not inp.get("feeds"):
        print("  Keine Ideengeber eingetragen (News-Feeds, Suchbegriffe oder Kanäle).")
        return 0
    try:
        examples = load_examples(cfg, t)
    except Exception as ex:  # noqa: BLE001
        examples = []
        print(f"  (Vorbilder konnten nicht geladen werden: {str(ex)[:100]})")
    if examples or t["inputs"].get("style", "").strip():
        print(f"⭐ Vorbilder: {len(examples)}" + (" + Stil-Beschreibung" if t["inputs"].get("style", "").strip() else "")
              + f" → Ziel ca. {target_words(cfg, examples)} Wörter")
    if t.get("pool", True):  # Standard: erst Skript-Liste füllen und bewerten, dann nur Freigegebenes produzieren
        return run_pool(cfg, db, t, examples, push_err, phase, take_pool)
    if phase == "research":
        return 0
    ideas = collect_ideas(cfg, db, t)
    if not ideas:
        return 0
    made, stories = 0, 0
    last_err, same = None, 0
    recent = recent_titles(db, t)
    for idea in ideas:
        if stories >= s["per_run"]:  # per_run = Anzahl Top-Themen; jedes Thema ergibt einen Short pro Sprache
            break
        dup = next((r for r in recent if same_story(idea["title"], r)), None)
        if dup:
            print(f"  ⏭ „{idea['title'][:60]}“ – dieselbe Story wurde schon gemacht („{dup[:50]}“)")
            continue
        try:
            n = make_short(cfg, db, t, idea, examples)
            made += n
            stories += 1 if n else 0
            recent.append(idea["title"])
            last_err, same = None, 0
        except ScriptRejected as ex:
            db.add_failed(idea["id"], ex)
            print(f"  ⏭ {str(ex)[:200]} – nächstes Thema")
            continue
        except Exception as ex:  # noqa: BLE001
            db.add_failed(idea["id"], ex)
            print(f"  ✗ {str(ex)[:200]}")
            key = re.sub(r"0x[0-9a-f]+|\d+", "", str(ex))[:80]  # gleiche Fehlerart erkennen
            same = same + 1 if key == last_err else 1
            last_err = key
            if same >= 2:
                print("  ⏹ Zweimal derselbe Fehler – Lauf wird beendet, damit kein Bild-Kontingent verschwendet wird.")
                if push_err:
                    push_err(cfg, f"Lauf abgebrochen (wiederholter Fehler): {str(ex)[:150]}")
                break
            if cfg.get("debug"):
                import traceback
                print(traceback.format_exc())
            if push_err and ("fehlt" in str(ex) or "ungültig" in str(ex) or "gebraucht" in str(ex)):
                push_err(cfg, str(ex))
                break
    return made
