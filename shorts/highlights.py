"""Transkription (lokal, kostenlos via faster-whisper) und Highlight-Erkennung."""
import json
import re
import subprocess

import numpy as np
import requests

HOOK_WORDS = {
    "de": ["warum", "geheim", "niemand", "nie", "immer", "fehler", "wahrheit", "krass",
           "unglaublich", "achtung", "stell dir vor", "das problem", "der trick", "wusstest du"],
    "en": ["why", "secret", "nobody", "never", "always", "mistake", "truth", "crazy",
           "insane", "imagine", "the problem", "the trick", "did you know", "here's"],
}


def load_audio(path, sr=16000):
    """Audio per ffmpeg als 16-kHz-Mono-Array laden (umgeht Versionskonflikte des PyAV-Pakets)."""
    raw = subprocess.run(["ffmpeg", "-v", "quiet", "-i", str(path), "-ac", "1", "-ar", str(sr),
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).copy()


def transcribe(video, model_size="small"):
    from faster_whisper import WhisperModel
    model = WhisperModel(model_size, device="auto", compute_type="int8")
    segs, inf = model.transcribe(load_audio(video), word_timestamps=True, vad_filter=True)
    words = []
    for s in segs:
        for w in s.words or []:
            words.append({"start": w.start, "end": w.end, "word": w.word})
    return words, inf.language


def loudness(video, hop=0.5):
    """RMS-Lautstärke pro 0,5 s – Emotion/Lachen/Betonung erkennen."""
    sr = 8000
    raw = subprocess.run(
        ["ffmpeg", "-v", "quiet", "-i", str(video), "-ac", "1", "-ar", str(sr),
         "-f", "s16le", "-"], capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    n = int(sr * hop)
    if len(a) < n:
        return np.zeros(1), hop
    a = a[: len(a) // n * n].reshape(-1, n)
    return np.sqrt((a ** 2).mean(1)) + 1e-6, hop


def _sentences(words):
    sents, cur = [], []
    for w in words:
        cur.append(w)
        if re.search(r"[.!?…]$", w["word"].strip()):
            sents.append(cur)
            cur = []
    if cur:
        sents.append(cur)
    return [{"start": s[0]["start"], "end": s[-1]["end"],
             "text": "".join(x["word"] for x in s).strip()} for s in sents]


def _features(text, dur, rms_win, rms_all, lang):
    t = text.lower()
    hooks = HOOK_WORDS.get(lang, HOOK_WORDS["en"])
    first = t[:120]
    return {
        "duration": round(dur, 1),
        "wps": round(len(text.split()) / max(dur, 1), 2),
        "hook_start": int(any(h in first for h in hooks)),
        "question_start": int("?" in first),
        "hook_words": sum(t.count(h) for h in hooks),
        "exclaim": t.count("!"),
        "numbers": len(re.findall(r"\b\d+\b", t)),
        "energy": round(float(rms_win.mean() / rms_all.mean()), 2) if len(rms_win) else 1.0,
        "energy_var": round(float(rms_win.std() / rms_all.mean()), 2) if len(rms_win) else 0.0,
    }


DEFAULT_WEIGHTS = {"hook_start": 2.0, "question_start": 1.5, "hook_words": 0.4,
                   "exclaim": 0.3, "numbers": 0.3, "energy": 1.5, "energy_var": 1.0,
                   "wps": 0.6}


def score(f, weights, pref_duration=None):
    s = sum(weights.get(k, 0) * min(v, 5) for k, v in f.items() if k != "duration")
    if pref_duration:  # gelernt aus Statistik
        s -= abs(f["duration"] - pref_duration) / 15
    return s


def find_clips(words, lang, video, cfg_clips, weights=None, pref_duration=None):
    weights = weights or DEFAULT_WEIGHTS
    sents = _sentences(words)
    rms, hop = loudness(video)
    cands = []
    for i in range(len(sents)):
        for j in range(i, len(sents)):
            dur = sents[j]["end"] - sents[i]["start"]
            if dur > cfg_clips["max_sec"]:
                break
            if dur < cfg_clips["min_sec"]:
                continue
            text = " ".join(s["text"] for s in sents[i:j + 1])
            a, b = int(sents[i]["start"] / hop), int(sents[j]["end"] / hop) + 1
            f = _features(text, dur, rms[a:b], rms, lang)
            cands.append({"start": max(sents[i]["start"] - 0.15, 0), "end": sents[j]["end"] + 0.3,
                          "text": text, "features": f, "score": score(f, weights, pref_duration)})
    cands.sort(key=lambda c: -c["score"])
    picked = []
    for c in cands:  # keine Überlappungen
        if all(c["end"] <= p["start"] or c["start"] >= p["end"] for p in picked):
            picked.append(c)
        if len(picked) >= cfg_clips["per_video"] * 3:
            break
    if cfg_clips.get("use_ollama"):
        picked = _rerank_ollama(picked, cfg_clips["ollama_model"])
    picked = picked[: cfg_clips["per_video"]]
    for c in picked:
        c.setdefault("title", make_title(c["text"]))
        c.setdefault("hook", make_hook(c["text"], c["title"], lang))
    return picked


def make_title(text, n=70):
    first = re.split(r"(?<=[.!?])\s", text.strip())[0]
    return (first[: n - 1] + "…") if len(first) > n else first


def make_hook(text, title, lang="de", n=48):
    """Kurzer, großer Text für die ersten Sekunden: eine Frage/Neugier-Aussage aus dem Clip."""
    hooks = HOOK_WORDS.get(lang, HOOK_WORDS["en"])
    for s in re.split(r"(?<=[.!?])\s+", text.strip())[:4]:
        low = s.lower()
        if 12 <= len(s) <= n and ("?" in s or any(h in low for h in hooks)):
            return s.rstrip(".")
    t = title.rstrip(".…")
    if len(t) <= n:
        return t
    cut = t[:n].rsplit(" ", 1)[0]
    return cut + " …"


def _rerank_ollama(cands, model):
    """Optional: lokales LLM (ollama, kostenlos) bewertet Viralität + schreibt Titel."""
    for c in cands:
        prompt = ("Bewerte diesen Ausschnitt als YouTube Short von 0-10 (Hook, Spannung, "
                  "abgeschlossene Aussage), gib einen kurzen, klickstarken Titel und einen Hook-Text "
                  "(max. 6 Wörter, weckt Neugier, wird in den ersten 3 Sekunden groß eingeblendet). "
                  'Antworte nur als JSON {"score":n,"title":"...","hook":"..."}.\n\n' + c["text"][:2000])
        try:
            r = requests.post("http://localhost:11434/api/generate", timeout=120, json={
                "model": model, "prompt": prompt, "stream": False, "format": "json"})
            j = json.loads(r.json()["response"])
            c["score"] += float(j.get("score", 5)) * 1.5
            c["title"] = j.get("title") or make_title(c["text"])
            if j.get("hook"):
                c["hook"] = j["hook"]
        except Exception as ex:  # noqa: BLE001
            print(f"  ollama nicht erreichbar ({ex}) – nutze Heuristik")
            break
    return sorted(cands, key=lambda c: -c["score"])
