"""Chatterbox (Resemble AI, MIT-Lizenz): natürliche deutsche Stimme, lokal auf dem Server.

Chatterbox braucht andere Bibliotheksversionen (torch 2.6, numpy < 2) als die App. Es läuft deshalb in einer
eigenen Python-Umgebung unter <Arbeitsordner>/chatterbox/venv und wird als dauerhafter Hilfsprozess
(deploy/chatterbox_worker.py) angesprochen – das Modell wird so nur einmal geladen.

Stimmen:  cb:standard  eingebaute Stimme (weiblich)
          cb:thorsten  Klang der freien Thorsten-Stimme (CC0) – männlich
          cb:probe1 / cb:probe2  eigene Stimmprobe von Moderator 1/2 (nur Stimmen, an denen du die Rechte hast)
Jede Aufnahme enthält ein unhörbares Wasserzeichen von Chatterbox (Perth).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import config as C

VERSION = "0.1.7"
APP_DIR = Path(__file__).resolve().parent.parent
WORKER = APP_DIR / "deploy" / "chatterbox_worker.py"
VOICES = {
    "cb:standard": "🇩🇪 Chatterbox – Standardstimme (weiblich, natürlich) ★",
    "cb:thorsten": "🇩🇪 Chatterbox – Thorsten-Klang (männlich, natürlich) ★",
    "cb:probe1": "🇩🇪 Chatterbox – eigene Stimmprobe Moderator 1",
    "cb:probe2": "🇩🇪 Chatterbox – eigene Stimmprobe Moderator 2",
}
SAMPLE_DE = ("Heute gibt es spannende Neuigkeiten aus der Welt der künstlichen Intelligenz. Ein neuer Roboter "
             "hat gelernt, Wäsche zu falten, nur indem er Menschen dabei zugesehen hat. Würdest du ihn zu Hause einziehen lassen?")

_lock = threading.Lock()
_proc = None


def home(cfg) -> Path:
    return C.work_dir(cfg) / "chatterbox"


def python(cfg) -> Path:
    return home(cfg) / "venv" / "bin" / "python"


def installed(cfg) -> bool:
    return python(cfg).exists() and (home(cfg) / "installed.txt").exists()


def status(cfg):
    h = home(cfg)
    info = {"installed": installed(cfg), "thorsten": (h / "ref_thorsten.wav").exists(), "speed": None}
    try:
        info["speed"] = json.loads((h / "speed.json").read_text())
    except (OSError, ValueError):
        pass
    return info


def _env(cfg):
    h = home(cfg)
    return {**{k: v for k, v in os.environ.items() if not k.startswith("PYTHON")},
            "HF_HOME": str(h / "hf"), "HF_HUB_DISABLE_TELEMETRY": "1", "TOKENIZERS_PARALLELISM": "false"}


def _cpu_index():
    """Auf x86 sonst riesige CUDA-Pakete – dort die CPU-Ausgabe von PyTorch nehmen. Auf ARM ist PyPI schon CPU-only."""
    import platform
    return ["--extra-index-url", "https://download.pytorch.org/whl/cpu"] if platform.machine() in ("x86_64", "AMD64") else []


def install(cfg, log=print):
    """Eigene Umgebung anlegen, Chatterbox installieren, Modell laden (~3 GB) und einmal testen."""
    h = home(cfg)
    h.mkdir(parents=True, exist_ok=True)
    (h / "installed.txt").unlink(missing_ok=True)
    stop()
    if not python(cfg).exists():
        log("📦 Eigene Python-Umgebung für Chatterbox wird angelegt …")
        subprocess.run([sys.executable, "-m", "venv", str(h / "venv")], check=True)
    pip = [str(python(cfg)), "-m", "pip", "install", "--progress-bar", "off"]
    log("📦 Chatterbox und PyTorch werden installiert (ca. 1–2 GB, 5–15 Min.) …")
    for cmd in (pip + ["--upgrade", "pip", "wheel", "setuptools"],
                pip + _cpu_index() + [f"chatterbox-tts=={VERSION}"]):
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=_env(cfg))
        for line in p.stdout:
            line = line.rstrip()
            if line.startswith(("Successfully", "ERROR", "error:")) or "Downloading" in line and "MB" in line:
                log("   " + line[:160])
        if p.wait() != 0:
            raise RuntimeError("Installation von Chatterbox fehlgeschlagen (Details oben).")
    log("🧠 Sprachmodell wird geladen (beim ersten Mal ca. 3 GB) …")
    (h / "installed.txt").write_text(time.strftime("%Y-%m-%d %H:%M ") + VERSION)
    try:
        make_thorsten_ref(cfg, log)
        out = h / "test.wav"
        t0 = time.time()
        r = synth(cfg, "Hallo! Das ist die neue deutsche Stimme.", out, voice="cb:standard", timeout=3600)
        log(f"✅ Chatterbox funktioniert: {r['secs']} s Sprache in {r['took']} s gerechnet "
            f"(Modell laden: {time.time() - t0 - r['took']:.0f} s).")
    except Exception:
        (h / "installed.txt").unlink(missing_ok=True)
        raise


def make_thorsten_ref(cfg, log=print):
    """Stimmprobe im Klang der freien Thorsten-Stimme (Datensatz CC0) aus Piper erzeugen."""
    from . import animated
    ref = home(cfg) / "ref_thorsten.wav"
    if ref.exists():
        return ref
    log("🎙 Stimmprobe „Thorsten“ wird erzeugt …")
    tmp = home(cfg) / "ref_thorsten_raw.wav"
    animated._tts_piper(cfg, SAMPLE_DE, tmp, "de_DE-thorsten-high")
    tmp.replace(ref)
    return ref


def ref_for(cfg, voice):
    """Pfad der Stimmprobe zur Stimme (None = eingebaute Standardstimme)."""
    from . import studio
    if voice == "cb:thorsten":
        return make_thorsten_ref(cfg)
    if voice in ("cb:probe1", "cb:probe2"):
        p = studio.sdir(cfg) / f"voice_probe{voice[-1]}.wav"
        if not p.exists():
            raise RuntimeError(f"Keine eigene Stimmprobe für Moderator {voice[-1]} hochgeladen (Reiter „Avatar“).")
        return p
    return None


def _start(cfg, timeout):
    global _proc
    if _proc and _proc.poll() is None:
        return _proc
    if not installed(cfg):
        raise RuntimeError("Chatterbox ist noch nicht installiert (Reiter „Avatar“ → „Chatterbox installieren“).")
    errlog = open(home(cfg) / "worker.log", "a")
    _proc = subprocess.Popen([str(python(cfg)), "-I", str(WORKER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=errlog, text=True, env=_env(cfg), cwd=str(home(cfg)))
    print("   🧠 Chatterbox wird geladen …")
    line = _readline(_proc, timeout)
    if not line.get("ready"):
        stop()
        raise RuntimeError(f"Chatterbox startet nicht: {line} – siehe {home(cfg) / 'worker.log'}")
    return _proc


def _readline(p, timeout):
    box = {}

    def rd():
        box["l"] = p.stdout.readline()
    th = threading.Thread(target=rd, daemon=True)
    th.start()
    th.join(timeout)
    if th.is_alive():
        p.kill()
        raise RuntimeError("Chatterbox antwortet nicht (Zeitüberschreitung).")
    raw = (box.get("l") or "").strip()
    if not raw:
        raise RuntimeError("Chatterbox wurde beendet – siehe chatterbox/worker.log.")
    try:
        return json.loads(raw)
    except ValueError:
        return {"ok": False, "error": raw[:300]}


def synth(cfg, text, out: Path, voice="cb:standard", lang="de", exaggeration=0.5, cfg_weight=0.5, timeout=900):
    """Einen Text (am besten ein Satz) sprechen lassen → 16-Bit-WAV. Rückgabe: {"sr", "secs", "took"}."""
    ref = ref_for(cfg, voice)
    with _lock:
        p = _start(cfg, 3600)
        job = {"text": text, "out": str(out), "lang": lang, "ref": str(ref) if ref else None,
               "exaggeration": exaggeration, "cfg_weight": cfg_weight}
        p.stdin.write(json.dumps(job, ensure_ascii=False) + "\n")
        p.stdin.flush()
        r = _readline(p, timeout)
    if not r.get("ok"):
        raise RuntimeError("Chatterbox: " + str(r.get("error"))[:300])
    try:  # gemessene Geschwindigkeit merken (für die Anzeige „ca. x s Rechenzeit pro Sekunde Sprache“)
        f = home(cfg) / "speed.json"
        old = json.loads(f.read_text()) if f.exists() else {"secs": 0, "took": 0}
        old = {"secs": old["secs"] + r["secs"], "took": old["took"] + r["took"]}
        old["factor"] = round(old["took"] / max(old["secs"], 0.1), 1)
        f.write_text(json.dumps(old))
    except (OSError, ValueError, KeyError):
        pass
    return r


def stop():
    global _proc
    if _proc and _proc.poll() is None:
        try:
            _proc.stdin.close()
            _proc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            _proc.kill()
    _proc = None
