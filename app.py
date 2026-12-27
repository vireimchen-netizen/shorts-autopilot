"""Shorts Autopilot – Web-Oberfläche.  Start: python app.py  →  http://localhost:8080

Hier pflegst du Eingänge (woher kommen Videos?) und Ausgänge (wohin wird hochgeladen?),
startest Läufe und siehst die Auswertung.
"""
import contextlib
import io
import json
import os
import re
import threading
import time
from pathlib import Path

import secrets
import socket
import sys

from flask import (Flask, abort, redirect, render_template_string, request, send_file, session,
                   url_for)

from shorts import config as C
from shorts import diag, learn, pipeline, providers, storage
from shorts import upload as up
from shorts.db import DB

os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")  # nur localhost
os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")
PORT = int(os.environ.get("PORT", 8080))
LAN = "--lan" in sys.argv or os.environ.get("SHORTS_LAN") == "1"   # Zugriff vom Handy im WLAN
CFG_PATH = os.environ.get("SHORTS_CONFIG", "config.yaml")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 ** 3
app.config["PERMANENT_SESSION_LIFETIME"] = 3600 * 24 * 90


def _secret_key():
    p = C.work_dir(C.load(CFG_PATH)) / "tokens" / "web_secret"
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        p.write_text(secrets.token_hex(32))
    return p.read_text()


app.secret_key = _secret_key()


@app.template_filter("mtime")
def _mtime(path):
    try:
        return int(Path(path).stat().st_mtime)
    except (OSError, TypeError):
        return 0


@app.template_filter("fromjson")
def _fromjson(s):
    import json as _j
    try:
        return _j.loads(s or "{}")
    except ValueError:
        return {}


@app.template_filter("exists")
def _exists(path):
    return bool(path) and Path(path).exists()


def _is_local():
    return request.remote_addr in ("127.0.0.1", "::1")


@app.before_request
def require_login():
    """Vom PC selbst: kein Login. Vom Handy/anderen Geräten: Passwort."""
    if _is_local() or request.endpoint in ("login", "manifest", "icon") or session.get("ok"):
        return None
    return redirect(url_for("login", next=request.full_path))


@app.route("/login", methods=["GET", "POST"])
def login():
    err = ""
    if request.method == "POST":
        if secrets.compare_digest(request.form.get("pw", ""), C.load(CFG_PATH)["web"]["password"] or secrets.token_hex()):
            session.permanent = True
            session["ok"] = True
            nxt = request.args.get("next") or "/"
            return redirect(nxt if nxt.startswith("/") else "/")
        time.sleep(1)
        err = "Falsches Passwort."
    return render_template_string(LOGIN, err=err)


@app.get("/manifest.webmanifest")
def manifest():
    return {"name": "Shorts Autopilot", "short_name": "Shorts", "start_url": "/?tab=clips",
            "display": "standalone", "background_color": "#0f1115", "theme_color": "#e11d48",
            "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any"}]}


@app.get("/icon.svg")
def icon():
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><rect width="512" height="512" '
           'rx="112" fill="#e11d48"/><rect x="176" y="96" width="160" height="320" rx="28" fill="none" '
           'stroke="#fff" stroke-width="28"/><path d="M228 206v100l84-50z" fill="#fff"/></svg>')
    return app.response_class(svg, mimetype="image/svg+xml")
JOB = {"name": None, "log": io.StringIO(), "started": 0}
LOCK = threading.Lock()
FLOWS = {}


def cfg():
    """Konfiguration; in der App (Reiter Avatar/Einstellungen) ggf. auf das Profil des gewählten Themas zugeschnitten."""
    c = C.load(CFG_PATH)
    sc = edit_scope()
    if sc:
        C.scope(c, sc)
    return c


def edit_scope():
    """Thema, dessen Profil gerade bearbeitet wird (Cookie „ascope“), sonst None = Standard."""
    from flask import has_request_context
    if JOB_SCOPE.get(threading.get_ident()):
        return JOB_SCOPE[threading.get_ident()]
    if not has_request_context():
        return None
    v = request.args.get("scope")
    return (v if v is not None else request.cookies.get("ascope")) or None


JOB_SCOPE = {}  # Thread → Profil, damit z. B. „4 Studio-Vorschläge“ im Profil des Themas landen


def db(c):
    return DB(C.work_dir(c) / "shorts.db")


def cur_topic(c):
    """Aktuell gewähltes Thema (URL ?t=… oder Cookie)."""
    names = [t["name"] for t in c["topics"]]
    t = request.values.get("t") or request.cookies.get("topic")
    if t == "*":
        return "*"
    return t if t in names else (names[0] if names else None)


def go(tab, t=None, **kw):
    resp = redirect(url_for("index", tab=tab, **kw))
    if t:
        resp.set_cookie("topic", t, max_age=3600 * 24 * 365)
    return resp


def slug(s):
    return re.sub(r"[^a-z0-9_-]+", "-", s.strip().lower()).strip("-") or "kanal"


# ---------------------------------------------------------------- Hintergrund-Jobs
class JobCancelled(BaseException):
    """Abbruch durch den Nutzer. BaseException, damit die vielen „except Exception“ im Ablauf ihn nicht schlucken."""


class CancellableLog(io.StringIO):
    """Protokoll des Jobs. Nach „Abbrechen“ löst die nächste Ausgabe des Job-Threads den Abbruch aus."""

    def write(self, s):
        if JOB.get("cancel") and threading.get_ident() == JOB.get("thread"):
            raise JobCancelled()
        return super().write(s)


def _kill_children():
    """Laufende Unterprogramme des Jobs (ffmpeg, Downloads, Installationen) sofort beenden."""
    import subprocess as sp
    try:
        sp.run(["pkill", "-TERM", "-P", str(os.getpid())], timeout=5)
    except Exception:  # noqa: BLE001
        pass


def cancel_job():
    if not JOB.get("name"):
        return False
    JOB["cancel"] = True
    JOB["log"].write("\n⏹ Abbruch angefordert …")
    _kill_children()
    return True


def start_job(name, fn):
    if not LOCK.acquire(blocking=False):
        return False
    scope_ = edit_scope()

    def run():
        if scope_:
            JOB_SCOPE[threading.get_ident()] = scope_
        JOB.update(name=name, log=CancellableLog(), started=time.time(), cancel=False,
                   thread=threading.get_ident())
        try:
            with contextlib.redirect_stdout(JOB["log"]):
                c = cfg()
                fn(c, db(c))
                print("\n✅ Fertig.")
        except JobCancelled:
            io.StringIO.write(JOB["log"], "\n\n⏹ Abgebrochen.")
        except Exception as ex:  # noqa: BLE001
            if JOB.get("cancel"):  # z. B. ffmpeg wurde beim Abbrechen beendet
                io.StringIO.write(JOB["log"], "\n\n⏹ Abgebrochen.")
                return
            JOB["log"].write(f"\n❌ Fehler: {ex}")
            if cfg().get("debug"):
                import traceback
                JOB["log"].write("\n── Details ──\n" + traceback.format_exc())
            try:
                from shorts.notify import push_error
                push_error(cfg(), f"„{name}“ ist abgebrochen: {str(ex)[:200]}")
            except Exception:  # noqa: BLE001
                pass
        finally:
            JOB_SCOPE.pop(threading.get_ident(), None)
            JOB["name"] = None
            JOB["cancel"] = False
            JOB["thread"] = None
            LOCK.release()

    threading.Thread(target=run, daemon=True).start()
    return True


def full_run(c, d):
    pipeline.run_inputs(c, d)
    if c["upload"].get("spread", True):
        n = pipeline.post_due(c, d)
        print(f"📅 Verteiltes Posten: {n} Clip(s) jetzt gepostet, der Rest folgt im Abstand von "
              f"{c['upload'].get('gap_hours', 3)} h.")
    else:
        pipeline.upload(c, d)
    pipeline.track(c, d)
    storage.cleanup(c, d)
    print(learn.report(d))


JOBS = {
    "inputs": ("Skripte & Shorts erstellen", pipeline.run_inputs),
    "research": ("Themen & Skripte", lambda c, d: pipeline.run_inputs(c, d, phase="research")),
    "produce": ("Shorts produzieren", lambda c, d: pipeline.run_inputs(c, d, phase="produce")),
    "upload": ("Hochladen", pipeline.upload),
    "track": ("Statistiken holen", pipeline.track),
    "cleanup": ("Aufräumen", storage.cleanup),
    "diag": ("Diagnose", diag.run),
    "auto": ("Komplettlauf", full_run),
}


ROUTINE_JOBS = {
    "research": ("Tagesablauf: Themen & Skripte",
                 lambda c, d: (pipeline.run_inputs(c, d, phase="research"), pipeline.track(c, d))),
    "produce": ("Tagesablauf: Shorts produzieren",
                lambda c, d: pipeline.run_inputs(c, d, phase="produce",
                                                 take_pool=(pipeline.routine(c) or {}).get("take_pool", True))),
    "post": ("Tagesablauf: Posten", lambda c, d: pipeline.post_round(c, d)),
}


def resume_robot3d():
    """Nach einem Neustart: angefangenes 3D-Rendern fortsetzen (Standard und Themen-Profile)."""
    try:
        from shorts import robot3d
        base = C.load(CFG_PATH)
        for name in [None] + [t["name"] for t in base["topics"] if C.has_profile(t)]:
            c = C.load(CFG_PATH)
            if name:
                C.scope(c, name)
            for sl in (1, 2):
                if robot3d.wanted(c, sl) and robot3d.start_bake(c, sl, name):
                    print(f"🤖 3D-Moderator {sl}: Rendern wird fortgesetzt.")
                    return
    except Exception as ex:  # noqa: BLE001
        print("3D-Moderator fortsetzen:", ex)


def scheduler():
    """Zeitplan bzw. Tagesablauf, verteiltes Posten (jede Minute prüfen) und nächtliches Aufräumen.
    Läuft zur geplanten Zeit schon ein anderer Job, wartet der nächste Schritt (bis zu 4 h) und startet danach."""
    done, queue, last_post_check, last_cleanup = set(), [], 0, ""
    while True:
        try:
            c = cfg()
            sc = c.get("schedule") or {}
            r = pipeline.routine(c)
            if r is not None:  # Tagesablauf (deutsche Zeit)
                now, day = pipeline.local_now(c)
                if r["enabled"]:
                    for step in ("research", "produce", "post"):
                        key = f"{day} {now} {step}"
                        if now in r[step] and key not in done:
                            done.add(key)
                            queue.append((step, time.time()))
            else:  # alter Zeitplan: Komplettlauf zu festen Uhrzeiten (Server-Zeit)
                now = time.strftime("%H:%M")
                key = time.strftime("%Y-%m-%d ") + now
                if sc.get("enabled") and now in sc.get("times", []) and key not in done:
                    done.add(key)
                    queue.append(("auto", time.time()))
            queue = [q for q in queue if time.time() - q[1] < 4 * 3600]
            if queue and not JOB["name"]:
                step = queue[0][0]
                name, fn = ROUTINE_JOBS[step] if step in ROUTINE_JOBS else (f"Zeitplan {now}", JOBS["auto"][1])
                if start_job(name, fn):
                    print(f"⏰ {name} gestartet")
                    queue.pop(0)
            fixed_post = r is not None and r["enabled"] and r["post"]
            if (c["upload"].get("spread", True) and not fixed_post and time.time() - last_post_check > 60
                    and not JOB["name"]):
                last_post_check = time.time()
                d = db(c)
                if pipeline.due_outputs(c, d):
                    start_job("Geplanter Post", pipeline.post_due)
            today = time.strftime("%Y-%m-%d")
            if time.strftime("%H:%M") >= "03:30" and last_cleanup != today and not JOB["name"]:
                last_cleanup = today
                start_job("Nächtliche Wartung", lambda c2, d2: (storage.cleanup(c2, d2), update_tools()))
            if len(done) > 500:
                done = set(sorted(done)[-100:])
        except Exception as ex:  # noqa: BLE001
            print("Zeitplan-Fehler:", ex)
        time.sleep(20)


@app.post("/run/<job>")
def run_job(job):
    if job not in JOBS:
        abort(404)
    start_job(*JOBS[job])
    return redirect(url_for("index", tab="start"))


@app.post("/job/cancel")
def job_cancel():
    ok = cancel_job()
    if request.headers.get("X-Requested-With") == "fetch":
        return {"ok": ok}
    return go("start", msg="⏹ Wird abgebrochen …" if ok else "Es läuft gerade nichts.")


@app.get("/log")
def log():
    return {"running": JOB["name"], "log": JOB["log"].getvalue()[-20000:]}


# ---------------------------------------------------------------- Eingänge
@app.post("/inputs/add")
def inputs_add():
    c = cfg()
    tn = cur_topic(c)
    t = C.topic(c, tn)
    if not t:
        return go("topics", msg="Lege zuerst ein Thema an.")
    inp, kind, f = t["inputs"], request.form["kind"], request.form
    if kind == "feed":
        u = f.get("url", "").strip()
        if not u.startswith("http"):
            return go("inputs", tn, msg="Bitte die Adresse eines RSS-/Atom-Feeds eintragen.")
        if not any(x["url"] == u for x in inp.setdefault("feeds", [])):
            inp["feeds"].append({"url": u, "label": f.get("label", "").strip()[:60]})
    elif kind == "material":
        from shorts import providers as pv
        u = f.get("url", "").strip()
        if not u.startswith("http"):
            return go("inputs", tn, msg="Bitte einen Link (Google Drive, Dropbox-Datei oder direkter Datei-Link) eintragen.")
        try:
            pv.dropbox_direct(u)
        except RuntimeError as ex:
            return go("inputs", tn, msg=str(ex))
        tags = " ".join(h if h.startswith("#") else "#" + h for h in f.get("hashtags", "").split())
        inp.setdefault("material", []).append({
            "url": u, "label": f.get("label", "").strip()[:60], "credit": f.get("credit", "").strip()[:200],
            "hashtags": tags[:200], "link": f.get("link", "").strip()[:300], "per_run": max(1, min(10, int(f.get("per_run") or 2)))})
    elif kind == "example":
        from shorts.animated import video_id
        if not video_id(f.get("url", "")):
            return go("inputs", tn, msg="Das ist kein gültiger YouTube-Link (z. B. youtube.com/shorts/…).")
        inp.setdefault("examples", []).append({"url": f["url"].strip().split("&")[0],
                                               "note": f.get("note", "").strip()[:300],
                                               "transcript": re.sub(r"\s+", " ", f.get("transcript", "")).strip()[:2500]})
    elif kind == "query" and f.get("query", "").strip():
        inp["search_queries"].append(f["query"].strip())
    elif kind == "channel" and f.get("url", "").strip():
        inp["channels"].append({"url": f["url"].strip().split("?")[0].rstrip("/"), "license": f.get("license", "cc"),
                                "max_videos": int(f.get("max_videos") or 2)})
    elif kind == "video":
        file = request.files.get("file")
        if file and file.filename:
            dst = C.work_dir(c) / "uploads" / Path(file.filename).name
            dst.parent.mkdir(parents=True, exist_ok=True)
            file.save(dst)
            inp["videos"].append({"url": str(dst), "license": "own", "done": False})
        elif f.get("url", "").strip():
            inp["videos"].append({"url": f["url"].strip(), "license": f.get("license", "cc"),
                                  "done": False})
    C.save(c)
    return go("inputs", tn)


@app.post("/inputs/language")
def inputs_language():
    from shorts import animated
    c = cfg()
    tn = cur_topic(c)
    t = C.topic(c, tn) or abort(404)
    if request.form.get("language") in animated.LANGS:
        t["language"] = request.form["language"]
    C.save(c)
    return go("inputs", tn, msg="Sprache gespeichert.")


SRC_REPORT = {}


@app.post("/profile/<path:name>/create")
def profile_create(name):
    """Eigenes Profil für ein Thema: Kopie der Standard-Einstellungen, eigener Studio-Ordner (Kopie oder leer)."""
    import shutil
    from shorts import studio
    c = C.load(CFG_PATH)  # ohne Zuschnitt: Ausgangspunkt sind die Standard-Werte
    t = C.topic(c, name)
    if not t:
        abort(404)
    if C.has_profile(t):
        return go(request.form.get("tab") or "avatar", msg="Dieses Thema hat schon ein eigenes Profil.")
    sd = "studio_" + (re.sub(r"[^a-z0-9]+", "", name.lower())[:20] or "thema")
    n = 2
    while (C.work_dir(c) / sd).exists():
        sd = re.sub(r"_\d+$", "", sd) + f"_{n}"
        n += 1
    a = {k: v for k, v in c["animated"].items() if k not in C.GLOBAL_ANIM}
    a["studio_dir"] = sd
    src, dst = studio.sdir(c), C.work_dir(c) / sd
    if request.form.get("start") == "new":
        dst.mkdir(parents=True, exist_ok=True)
        a.update(avatar_locked=False, avatar_look="", tag="")
        msg = f"✓ „{name}“ hat jetzt ein eigenes Profil – jetzt einen Moderator erstellen."
    else:
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("preview*", "*_candidates"), dirs_exist_ok=True)
        msg = f"✓ „{name}“ hat jetzt ein eigenes Profil (Kopie der Standard-Einstellungen mit Moderator & Studio)."
    t["profile"], t["animated"] = True, a
    C.save(c)
    resp = go(request.form.get("tab") or "avatar", msg=msg)
    resp.set_cookie("ascope", name, max_age=3600 * 24 * 365)
    return resp


@app.post("/profile/<path:name>/delete")
def profile_delete(name):
    c = C.load(CFG_PATH)
    t = C.topic(c, name)
    if not t:
        abort(404)
    t["profile"] = False
    t.pop("animated", None)
    C.save(c)
    resp = go(request.form.get("tab") or "avatar",
              msg=f"„{name}“ nutzt wieder die Standard-Einstellungen (der Studio-Ordner bleibt auf dem Server liegen).")
    resp.set_cookie("ascope", "", max_age=3600 * 24 * 365)
    return resp


@app.post("/benchmark/<path:name>/run")
def benchmark_run(name):
    from shorts import benchmark
    c = cfg()
    t = C.topic(c, name)
    if not t:
        abort(404)
    ok = start_job(f"Vorbild-Analyse {name}", lambda c2, d2: benchmark.analyze(c2, d2, C.topic(c2, name)))
    return go("start" if ok else "stats", name, msg=None if ok else "Es läuft gerade ein anderer Job.")


@app.post("/niches/run")
def niches_run():
    from shorts import niches
    ok = start_job("Nischen-Finder", lambda c2, d2: niches.run(c2))
    return go("start" if ok else "stats", msg=None if ok else "Es läuft gerade ein anderer Job.")


@app.post("/benchmark/<path:name>/use")
def benchmark_use(name):
    c = cfg()
    t = C.topic(c, name)
    if not t:
        abort(404)
    t["benchmark_use"] = bool(request.form.get("use"))
    C.save(c)
    return go("stats", name, msg="✓ Erkenntnisse werden beim Skripten verwendet." if t["benchmark_use"]
              else "Erkenntnisse werden nicht mehr verwendet.")


@app.post("/inputs/sources_check")
def inputs_sources_check():
    from shorts import news
    c = cfg()
    tn = cur_topic(c)
    t = C.topic(c, tn) or abort(404)
    SRC_REPORT[tn] = news.source_report(db(c), t)
    bad = sum(1 for r in SRC_REPORT[tn] if "❌" in r["verdict"])
    return go("inputs", tn, msg=f"Quellen geprüft: {len(SRC_REPORT[tn])} Feeds" + (f", {bad} nicht erreichbar" if bad else "")
              + " – Ergebnis steht bei jeder Quelle.")


@app.post("/inputs/google_news")
def inputs_google_news():
    from shorts import news
    c = cfg()
    tn = cur_topic(c)
    t = C.topic(c, tn) or abort(404)
    q = request.form.get("q", "").strip()[:80]
    lang = "de" if request.form.get("lang") == "de" else "en"
    if q:
        url = news.google_news_url(q, lang)
        feeds = t["inputs"].setdefault("feeds", [])
        if url not in [f["url"] for f in feeds]:
            feeds.append({"url": url, "label": f"{'🇩🇪 ' if lang == 'de' else ''}Google News: {q}"})
            C.save(c)
    return go("inputs", tn, msg=f"Google-News-Suche „{q}“ hinzugefügt.")


@app.post("/inputs/goals")
def inputs_goals():
    c = cfg()
    tn = cur_topic(c)
    t = C.topic(c, tn) or abort(404)
    t["goals"] = request.form.get("goals", "").strip()[:1500]
    try:
        t["review_min"] = max(0.0, min(9.0, float(request.form.get("review_min", 6))))
        if "auto_release" in request.form:
            t["auto_release"] = max(0.0, min(10.0, float(request.form["auto_release"])))
    except ValueError:
        pass
    C.save(c)
    return go("inputs", tn, msg="Kanalziele gespeichert.")


@app.post("/inputs/style")
def inputs_style():
    c = cfg()
    tn = cur_topic(c)
    t = C.topic(c, tn) or abort(404)
    t["inputs"]["style"] = request.form.get("style", "").strip()[:1500]
    C.save(c)
    return go("inputs", tn, msg="Stil gespeichert.")


@app.post("/inputs/providers")
def inputs_providers():
    c = cfg()
    tn = cur_topic(c)
    t = C.topic(c, tn) or abort(404)
    allowed = set(providers.PROVIDERS) | {"youtube"}
    t["inputs"]["providers"] = [p for p in request.form.getlist("p") if p in allowed]
    C.save(c)
    return go("inputs", tn)


@app.post("/inputs/del/<kind>/<int:i>")
def inputs_del(kind, i):
    c = cfg()
    tn = cur_topic(c)
    inp = C.topic(c, tn)["inputs"]
    key = {"query": "search_queries", "channel": "channels", "video": "videos", "example": "examples",
           "material": "material", "feed": "feeds"}[kind]
    if 0 <= i < len(inp[key]):
        inp[key].pop(i)
        C.save(c)
    return go("inputs", tn)


# ---------------------------------------------------------------- Kugel-Musik
@app.post("/ballmusic/save")
def ballmusic_save():
    from shorts import ballmusic
    c = cfg()
    t = C.topic(c, cur_topic(c) or "") or abort(404)
    f = request.form
    b = t.setdefault("ballmusic", {})
    try:
        b["per_run"] = max(1, min(5, int(f.get("per_run", 1))))
    except ValueError:
        pass
    b["character"] = "cat" if f.get("character") == "cat" else "none"
    b["sound"] = f.get("sound") if f.get("sound") in ("auto", "meow", "instrument") else "auto"
    b["name"] = (f.get("name") or "Mochi").strip()[:20] or "Mochi"
    b["songs"] = [k for k in f.getlist("songs") if k in ballmusic.MELODIES]
    b["formats"] = [k for k in f.getlist("formats") if k in ballmusic.FORMATS] or ["music"]
    custom, bad = [], []
    for line in (f.get("custom") or "").splitlines():
        parts = [p.strip() for p in line.split("|")]
        if not line.strip():
            continue
        if len(parts) == 2:
            parts = [parts[0], "", parts[1]]
        if len(parts) < 3 or len(ballmusic.parse_notes(parts[2])) < 8:
            bad.append(parts[0][:30] or line[:30])
            continue
        custom.append({"title": parts[0][:60], "by": parts[1][:40], "notes": parts[2][:2000]})
    b["custom"] = custom
    C.save(c)
    msg = "Gespeichert." + (f" Nicht übernommen (Format „Titel | Komponist | Noten“, mind. 8 Noten): {', '.join(bad)}"
                            if bad else "")
    if not b["songs"] and not custom:
        msg += " ⚠ Kein Lied ausgewählt – so kann kein Short entstehen."
    return go("inputs", t["name"], msg=msg, _anchor="ballmusic")


def _ball_view(c, tn):
    from shorts import ballmusic
    t = C.topic(c, tn or "")
    if not t or t.get("mode") != "ballmusic":
        return None
    s = ballmusic.settings(t)
    return {"s": s, "lib": list(ballmusic.MELODIES.items()), "formats": list(ballmusic.FORMATS.items()),
            "custom": "\n".join(f"{x['title']} | {x.get('by', '')} | {x['notes']}" for x in s["custom"])}


# ---------------------------------------------------------------- Themen
@app.post("/topics/add")
def topics_add():
    c = cfg()
    name = request.form.get("name", "").strip()[:40]
    if not name:
        return go("topics")
    C.add_topic(c, name, (request.form.get("mode") if request.form.get("mode") in ("animated", "ballmusic") else "clips"))
    for q in request.form.get("queries", "").split(","):
        if q.strip():
            C.topic(c, name)["inputs"]["search_queries"].append(q.strip())
    C.save(c)
    return go("topics", name, msg=f"Thema „{name}“ angelegt – jetzt in seiner Karte den YouTube-Kanal verknüpfen und Quellen hinzufügen.")


@app.post("/topics/<name>/<action>")
def topics_action(name, action):
    c = cfg()
    t = C.topic(c, name) or abort(404)
    d = db(c)
    if action == "rename":
        new = request.form.get("new", "").strip()[:40]
        if new and not C.topic(c, new):
            t["name"] = new
            for o in c["outputs"]:
                if o.get("topic") == name:
                    o["topic"] = new
            d.exec("UPDATE clips SET topic=? WHERE topic=?", (new, name))
            C.save(c)
            return go("topics", new)
    elif action == "delete":
        c["topics"].remove(t)
        for o in c["outputs"]:
            if o.get("topic") == name:
                o["topic"] = None
                o["enabled"] = False
        C.save(c)
        resp = go("topics", msg=f"Thema „{name}“ gelöscht. Zugehörige Konten wurden pausiert.")
        resp.delete_cookie("topic")
        return resp
    elif action == "mode":
        t["mode"] = (request.form.get("mode") if request.form.get("mode") in ("animated", "ballmusic") else "clips")
        C.save(c)
    elif action == "run":
        ok = start_job(f"Thema {name}", lambda c2, d2: pipeline.run_inputs(c2, d2, name))
        return go("start" if ok else "topics", name, msg=None if ok else "Es läuft gerade ein anderer Job.")
    return go("topics", name)


# ---------------------------------------------------------------- Ausgänge
@app.post("/outputs/add")
def outputs_add():
    c, f = cfg(), request.form
    name = slug(f.get("name", ""))
    while C.output(c, name):
        name += "-2"
    o = {"type": f["type"], "name": name, "enabled": True, "topic": f.get("topic") or cur_topic(c),
         "language": f.get("language") if f.get("language") in ("en", "de") else "",
         "hashtags": [h if h.startswith("#") else "#" + h for h in f.get("hashtags", "").split()]}
    if f["type"] == "youtube":
        o["privacy"] = f.get("privacy", "public")
    else:
        o["user_id"], o["access_token"] = f.get("user_id", "").strip(), f.get("access_token", "").strip()
    c["outputs"].append(o)
    C.save(c)
    if o["type"] == "youtube":
        return redirect(url_for("oauth_start", name=name))
    return redirect(url_for("index", tab="outputs"))


@app.post("/outputs/<name>/<action>")
def outputs_action(name, action):
    c = cfg()
    o = C.output(c, name) or abort(404)
    if action == "toggle":
        o["enabled"] = not o.get("enabled", True)
    elif action == "delete":
        c["outputs"].remove(o)
        up.token_path(C.work_dir(c), name).unlink(missing_ok=True)
    elif action == "edit":
        f = request.form
        o["hashtags"] = [h if h.startswith("#") else "#" + h for h in f.get("hashtags", "").split()]
        if f.get("topic"):
            o["topic"] = f["topic"]
            o["enabled"] = True if C.topic(c, f["topic"]) else o.get("enabled")
        if f.get("language") is not None:
            o["language"] = f["language"] if f["language"] in ("en", "de") else ""
        if o["type"] == "youtube":
            o["privacy"] = f.get("privacy", o.get("privacy", "public"))
        else:
            o["user_id"] = f.get("user_id", o["user_id"]).strip()
            if f.get("access_token", "").strip():
                o["access_token"] = f["access_token"].strip()
    C.save(c)
    return redirect(url_for("index", tab="outputs"))


@app.post("/client_secret")
def client_secret():
    c, file = cfg(), request.files.get("file")
    if file and file.filename:
        dst = C.work_dir(c) / "tokens" / "client_secret.json"
        dst.parent.mkdir(parents=True, exist_ok=True)
        file.save(dst)
    return redirect(url_for("index", tab="outputs"))


@app.get("/oauth/start/<name>")
def oauth_start(name):
    from google_auth_oauthlib.flow import Flow
    c = cfg()
    secret = up.client_secret_path(C.work_dir(c))
    if not secret.exists():
        return redirect(url_for("index", tab="outputs", msg="Bitte zuerst client_secret.json hochladen."))
    flow = Flow.from_client_secrets_file(str(secret), up.YT_SCOPES,
                                         redirect_uri=f"http://localhost:{PORT}/oauth/callback")
    auth_url, state = flow.authorization_url(access_type="offline", prompt="consent select_account")
    FLOWS[state] = (flow, name)
    if _is_local():
        return redirect(auth_url)
    # Vom Handy / Server: Google leitet auf localhost um → Adresse kopieren und hier einfügen
    return render_template_string(OAUTH_REMOTE, auth_url=auth_url, name=name, port=PORT)


@app.post("/oauth/paste")
def oauth_paste():
    from urllib.parse import parse_qs, urlparse
    qs = parse_qs(urlparse(request.form.get("url", "").strip()).query)
    state, code = (qs.get("state") or [""])[0], (qs.get("code") or [""])[0]
    flow, name = FLOWS.pop(state, (None, None))
    if not flow or not code:
        return redirect(url_for("index", tab="outputs", msg="Das war nicht die richtige Adresse oder der Login "
                                "ist abgelaufen – bitte „Verbinden“ erneut tippen."))
    try:
        flow.fetch_token(code=code)
    except Exception as ex:  # noqa: BLE001
        return redirect(url_for("index", tab="outputs", msg=f"Google-Login fehlgeschlagen: {ex}"))
    return _finish_oauth(flow, name)


@app.get("/oauth/callback")
def oauth_callback():
    flow, name = FLOWS.pop(request.args.get("state"), (None, None))
    if not flow:
        return redirect(url_for("index", tab="outputs", msg="Login abgelaufen – bitte erneut verbinden."))
    flow.fetch_token(authorization_response=request.url.replace("127.0.0.1", "localhost"))
    return _finish_oauth(flow, name)


def _finish_oauth(flow, name):
    c = cfg()
    tok = up.token_path(C.work_dir(c), name)
    tok.parent.mkdir(parents=True, exist_ok=True)
    tok.write_text(flow.credentials.to_json())
    o = C.output(c, name)
    if o:
        try:
            o["channel_title"] = up.youtube_channel_title(up.youtube_client(C.work_dir(c), name, False))
        except Exception:  # noqa: BLE001
            pass
        C.save(c)
    if o and o.get("topic"):
        resp = go("topics", o["topic"], msg=f"✓ Thema „{o['topic']}“ ist jetzt mit "
                  f"„{o.get('channel_title') or name}“ verknüpft.")
        return resp
    return redirect(url_for("index", tab="outputs", msg=f"„{name}“ verbunden."))


@app.post("/outputs/<name>/check")
def outputs_check(name):
    c = cfg()
    o = C.output(c, name) or abort(404)
    try:
        if o["type"] == "youtube":
            title = up.youtube_channel_title(up.youtube_client(C.work_dir(c), name, False))
            o["channel_title"] = title
            msg = f"✓ {name}: verbunden mit „{title}“"
        else:
            msg = f"✓ {name}: verbunden mit @{up.instagram_check(o)}"
        C.save(c)
    except Exception as ex:  # noqa: BLE001
        msg = f"✗ {name}: {ex}"
    return redirect(url_for("index", tab="outputs", msg=msg))


# ---------------------------------------------------------------- Einstellungen & Clips
# ---------------------------------------------------------------- Updates (git)
APP_DIR = Path(__file__).resolve().parent


def _git(*args, timeout=60):
    import subprocess
    r = subprocess.run(["git", *args], cwd=APP_DIR, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[:300])
    return r.stdout.strip()


def read_version():
    try:
        return (APP_DIR / "VERSION").read_text().strip()
    except OSError:
        return "?"


def changelog_since(text, current):
    """Abschnitte aus CHANGELOG.md, die neuer als `current` sind."""
    def key(v):
        return tuple(int(x) for x in re.findall(r"\d+", v)[:3])
    out, take = [], False
    for line in text.splitlines():
        m = re.match(r"##\s+(\S+)", line)
        if m:
            take = key(m.group(1)) > key(current)
            if take:
                out.append(f"Version {m.group(1)}:")
        elif take and line.strip():
            out.append("  " + line.strip())
    return "\n".join(out)


def version_info():
    info = {"version": read_version(), "git": (APP_DIR / ".git").exists(), "date": ""}
    if info["git"]:
        try:
            info["date"] = _git("log", "-1", "--format=%cd", "--date=format:%d.%m.%Y")
        except Exception:  # noqa: BLE001
            pass
    return info


@app.post("/update/check")
def update_check():
    try:
        _git("fetch", "--quiet", "origin")
        remote_v = _git("show", "@{u}:VERSION").strip()
        cur = read_version()
        if _git("rev-list", "--count", "HEAD..@{u}") == "0":
            msg = f"✓ Du hast die neueste Version ({cur})."
        else:
            notes = changelog_since(_git("show", "@{u}:CHANGELOG.md"), cur)
            msg = f"🆕 Version {remote_v} ist verfügbar (installiert: {cur}).\n\n{notes}".rstrip()
    except Exception as ex:  # noqa: BLE001
        msg = f"Update-Prüfung fehlgeschlagen: {ex}"
    return redirect(url_for("index", tab="settings", msg=msg) + "#version")


def _do_update(c, d):
    import subprocess
    print("⬇ Hole neue Version …")
    print(_git("pull", "--ff-only", timeout=180) or "ok")
    print("📦 Aktualisiere Pakete …")
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", "requirements.txt"],
                   cwd=APP_DIR, check=True)
    update_tools()
    if os.environ.get("INVOCATION_ID"):  # läuft als systemd-Dienst → Neustart automatisch
        print("🔄 Starte neu – Seite in ca. 15 Sekunden neu laden.")
        threading.Timer(2, lambda: os._exit(0)).start()
    else:
        print("✅ Aktualisiert. Bitte die App neu starten (Strg+C, dann python app.py).")


def update_tools(c=None, d=None):
    """yt-dlp + Deno aktuell halten – YouTube ändert seinen Schutz ständig."""
    import subprocess
    r = subprocess.run(["bash", "deploy/tools.sh"], cwd=APP_DIR, capture_output=True, text=True,
                       env={**os.environ, "PY": sys.executable}, timeout=600)
    print((r.stdout + r.stderr).strip())


@app.post("/update/install")
def update_install():
    if not version_info()["git"]:
        return redirect(url_for("index", tab="settings", msg="Updates per Knopf gehen nur bei Installation über GitHub."))
    ok = start_job("Update", _do_update)
    return go("start" if ok else "avatar", msg=None if ok else "Es läuft gerade ein anderer Job.")


@app.post("/animated/settings")
def animated_settings():
    from shorts import animated
    c, f = cfg(), request.form
    a = c.setdefault("animated", {})
    for k in ("pexels_key", "pixabay_key"):
        if f.get(k, "").strip():
            a[k] = f[k].strip()
    if f.get("pexels_clear"):
        a["pexels_key"] = ""
    if f.get("pixabay_clear"):
        a["pixabay_key"] = ""
    # nur Felder übernehmen, die das jeweilige Formular wirklich mitschickt (Teil-Formulare setzen nichts zurück)
    if "model" in f:
        a["model"] = re.sub(r"[^\w.:-]", "", f["model"])[:40] or "qwen2.5:7b"
    if f.get("voice") in animated.VOICES:
        a["voice"] = f["voice"]
    if "words" in f:
        a["words"] = max(60, min(200, int(f.get("words") or 120)))
    if "per_run" in f:
        a["per_run"] = max(1, min(10, int(f.get("per_run") or 2)))
    if "min_heat" in f:
        a["trend_check"] = "trend_check" in f
        a["min_heat"] = max(0, min(90, int(f.get("min_heat") or 0)))
        a["yt_trend_checks"] = max(0, min(10, int(f.get("yt_trend_checks") or 0)))
    if "cut_seconds" in f:
        a["cut_seconds"] = max(1.2, min(8.0, float(f.get("cut_seconds") or 2.5)))
    if f.get("visual_mode") in ("studio", "ai", "stock"):
        a["visual_mode"] = f["visual_mode"]
        a["mix_video"] = bool(f.get("mix_video"))
    if f.get("layout") in ("youtuber", "pip", "panel"):
        a["layout"] = f["layout"]
        a["lip_enhance"] = bool(f.get("lip_enhance"))
        a["cover"] = bool(f.get("cover"))
        a["expressive"] = bool(f.get("expressive"))
    if "tag" in f:
        a["tag"] = f.get("tag", "").strip()[:40]
    if "avatar_look" in f:
        a["avatar_look"] = f.get("avatar_look", "").strip()[:400]
    for k in ("cf_account", "cf_token", "pollinations_token"):
        if f.get(k, "").strip():
            a[k] = f[k].strip()
    if f.get("cf_clear"):
        a["cf_account"], a["cf_token"] = "", ""
    if "music_volume" in f:
        a["music_volume"] = max(0.02, min(0.5, float(f.get("music_volume") or 12) / 100))
    if "speed" in f:
        a["speed"] = max(0.8, min(1.3, float(f.get("speed") or 100) / 100))
    C.save(c)
    sec = f.get("section") or "animated"
    return redirect(url_for("index", tab="avatar" if sec == "studio" else "settings", msg="Gespeichert.") + "#" + sec)


@app.post("/music/upload")
def music_upload():
    from shorts import animated
    c = cfg()
    d = animated.music_dir(c, write=True)
    d.mkdir(parents=True, exist_ok=True)
    n = 0
    for file in request.files.getlist("files"):
        name = re.sub(r"[^\w.\- ]+", "", Path(file.filename or "").name).strip()
        if name and Path(name).suffix.lower() in (".mp3", ".m4a", ".wav", ".ogg", ".aac"):
            file.save(d / name)
            n += 1
    return redirect(url_for("index", tab="settings", msg=f"{n} Musikstück(e) hochgeladen.") + "#animated")


@app.post("/music/delete/<path:name>")
def music_delete(name):
    from shorts import animated
    p = animated.music_dir(cfg()) / Path(name).name
    p.unlink(missing_ok=True)
    return redirect(url_for("index", tab="settings") + "#animated")


# ---------------------------------------------------------------- Studio & Moderator
def _topic_avatar_path(c, t):
    """Bild des Moderators, den dieses Thema benutzt (eigenes Profil oder Standard), sonst None."""
    tc = C.for_topic(c, t)
    sub = re.sub(r"[^\w-]", "", str((tc.get("animated") or {}).get("studio_dir") or "")) or "studio"
    p = C.work_dir(tc) / sub / "avatar_rgba.png"
    return p if p.exists() else None


@app.get("/topic/<path:name>/avatar.png")
def topic_avatar(name):
    c = C.load(CFG_PATH)
    t = C.topic(c, name) or abort(404)
    p = _topic_avatar_path(c, t) or abort(404)
    return send_file(p, max_age=0)


@app.get("/studio/img/<path:name>")
def studio_img(name):
    from shorts import studio
    base = studio.sdir(cfg()).resolve()
    p = (base / name).resolve()
    if base not in p.parents or not p.exists():
        abort(404)
    return send_file(p, max_age=0)


@app.post("/studio/generate/<kind>")
def studio_generate(kind):
    from shorts import studio
    if kind not in ("avatar", "background"):
        abort(404)
    ok = start_job("Moderator-Vorschläge" if kind == "avatar" else "Studio-Vorschläge",
                   lambda c, d: studio.generate_candidates(c, kind))
    return go("start" if ok else "avatar", msg=None if ok else "Es läuft gerade ein anderer Job.")


@app.post("/studio/pick/<kind>/<int:n>")
def studio_pick(kind, n):
    from shorts import studio
    c = cfg()
    src = studio.sdir(c) / f"{kind}_candidates" / f"{n}.jpg"
    if kind not in ("avatar", "background") or not src.exists():
        abort(404)
    try:
        studio.choose(c, kind, src)
    except RuntimeError as ex:
        return redirect(url_for("index", tab="avatar", msg=str(ex)) + "#studio")
    return redirect(url_for("index", tab="avatar", msg="Übernommen.") + "#studio")


@app.post("/studio/upload/<kind>")
def studio_upload(kind):
    from shorts import studio
    c = cfg()
    files = [f for f in request.files.getlist("file") if f and f.filename]
    if kind not in ("avatar", "background") or not files:
        return redirect(url_for("index", tab="avatar", msg="Keine Datei gewählt.") + "#studio")
    n = 0
    for i, file in enumerate(files[:20]):  # Studio: mehrere Bilder auf einmal (Kameraschnitte)
        tmp = studio.sdir(c) / f"upload_{kind}_{i}{Path(file.filename).suffix.lower() or '.png'}"
        file.save(tmp)
        try:
            studio.choose(c, kind, tmp)
            n += 1
        except Exception as ex:  # noqa: BLE001
            return redirect(url_for("index", tab="avatar", msg=f"Bild nicht verwendbar: {ex}") + "#studio")
        finally:
            tmp.unlink(missing_ok=True)
    return redirect(url_for("index", tab="avatar", msg=f"{n} Bild(er) übernommen.") + "#studio")


@app.post("/studio/bg/delete/<name>")
def studio_bg_delete(name):
    from shorts import studio
    (studio.bg_dir(cfg()) / Path(name).name).unlink(missing_ok=True)
    return redirect(url_for("index", tab="avatar") + "#studio")


@app.post("/avatar/generate")
def avatar_generate():
    from shorts import studio
    c, f = cfg(), request.form
    look = f.get("preset") and studio.PRESETS.get(f["preset"]) or f.get("look", "").strip()
    c.setdefault("animated", {})["avatar_look"] = look[:400]
    C.save(c)
    ok = start_job("Avatar-Vorschläge", lambda c2, d2: studio.generate_candidates(c2, "avatar"))
    return go("start" if ok else "avatar", msg=None if ok else "Es läuft gerade ein anderer Job.")


@app.post("/avatar/look")
def avatar_look():
    c = cfg()
    c.setdefault("animated", {})["avatar_look"] = request.form.get("look", "").strip()[:400]
    C.save(c)
    return go("avatar", msg="Beschreibung gespeichert.")


@app.post("/avatar/set/<name>")
def avatar_set(name):
    from shorts import studio
    c = cfg()
    src = studio.gallery_dir(c) / Path(name).name
    slot = 2 if request.values.get("slot") == "2" else 1
    if not src.exists():
        abort(404)
    try:
        studio.choose(c, "avatar", src, slot)
    except RuntimeError as ex:
        return go("avatar", msg=str(ex))
    return go("avatar", msg=f"✓ Als Moderator {slot} festgelegt" + _ensure_studio(c) + ". Tipp: jetzt 🔒 fixieren.")


@app.post("/avatar/hosts")
def avatar_hosts():
    from shorts import animated
    c, f = cfg(), request.form
    a = c.setdefault("animated", {})
    if f.get("host_mode") in ("single", "alternate", "duo"):
        a["host_mode"] = f["host_mode"]
    for k in ("host1_name", "host2_name"):
        if f.get(k, "").strip():
            a[k] = re.sub(r"[^\w .'-]", "", f[k]).strip()[:20]
    for k in ("voice", "voice2", "voice_de", "voice2_de"):
        if f.get(k) in animated.VOICES:
            a[k] = f[k]
    C.save(c)
    return go("avatar", msg="✓ Gespeichert.")


@app.post("/avatar/mouth/<int:slot>")
def avatar_mouth(slot):
    """Sprechart (auto/mouth/glow) und Mundstelle (Tipp aufs Bild) eines Moderators speichern."""
    c, f = cfg(), request.form
    a = c.setdefault("animated", {})
    if slot not in (1, 2):
        abort(404)
    if f.get("speak") in ("auto", "lipsync", "mouth", "glow"):
        a[f"speak{slot}"] = f["speak"]
    if f.get("reset"):
        a.pop(f"mouth{slot}", None)
    elif f.get("x") and f.get("y"):
        try:
            x, y = float(f["x"]), float(f["y"])
            prev = a.get(f"mouth{slot}") or _mouth_info(c, slot) and (_mouth_info(c, slot) or {}).get("m") or {}
            w_ = float(f.get("w") or prev.get("w") or 0.12)
            a[f"mouth{slot}"] = {"x": min(1, max(0, x)), "y": min(1, max(0, y)), "w": min(0.5, max(0.02, w_))}
            if a.get(f"speak{slot}", "auto") == "glow":
                a[f"speak{slot}"] = "auto"
        except ValueError:
            pass
    elif f.get("w") and a.get(f"mouth{slot}"):
        a[f"mouth{slot}"]["w"] = min(0.5, max(0.02, float(f["w"])))
    C.save(c)
    return go("avatar", msg=f"✓ Moderator {slot}: gespeichert – „▶ Vorschau-Video“ (Einstellungen) zeigt den Mund in Bewegung.")


@app.post("/avatar/motion/<int:slot>")
def avatar_motion_upload(slot):
    """🎬 Bewegungs-Clips hochladen → im Hintergrund normalisieren + Gesicht verfolgen."""
    from shorts import motion
    if slot not in (1, 2):
        abort(404)
    c = cfg()
    files = [f for f in request.files.getlist("file") if f and f.filename]
    if not files:
        return go("avatar", msg="Keine Datei gewählt.")
    inbox = motion.mdir(c, slot) / "incoming"
    inbox.mkdir(exist_ok=True)
    saved = []
    for f in files[:8]:
        ext = Path(f.filename).suffix.lower()
        if ext not in (".mp4", ".mov", ".webm", ".m4v", ".mkv"):
            continue
        p = inbox / f"{int(time.time() * 1000)}_{len(saved)}{ext}"
        f.save(p)
        saved.append(p)
    if not saved:
        return go("avatar", msg="Bitte Videos (MP4, MOV, WebM) hochladen.")

    def job(c, d):
        ok = 0
        for p in saved:
            try:
                print(f"🎬 Clip {p.name} wird vorbereitet …")
                motion.add_clip(c, slot, p)
                ok += 1
            except Exception as ex:  # noqa: BLE001
                print(f"   ⚠ {ex}")
            finally:
                p.unlink(missing_ok=True)
        print(f"{ok} von {len(saved)} Clips für Moderator {slot} bereit – ab dem nächsten Short in Bewegung.")
    started = start_job(f"Bewegungs-Clips Moderator {slot}", job)
    return go("start" if started else "avatar", msg=None if started else "Es läuft gerade ein anderer Job.")


@app.post("/avatar/motion/<int:slot>/delete/<name>")
def avatar_motion_delete(slot, name):
    from shorts import motion
    motion.remove(cfg(), slot, Path(name).name)
    return go("avatar", msg="Clip entfernt.")


@app.get("/avatar/motion/<int:slot>/start.png")
def avatar_motion_start(slot):
    from shorts import motion
    p = motion.start_image(cfg(), slot)
    if not p:
        abort(404)
    return send_file(p.resolve(), as_attachment=True, download_name=f"moderator{slot}_startbild.png")


@app.post("/avatar/remove/<int:slot>")
def avatar_remove(slot):
    from shorts import studio
    c = cfg()
    if studio.locked(c):
        return go("avatar", msg="Die Moderatoren sind fixiert – erst entsperren.")
    d = studio.sdir(c)
    names = ["avatar_rgba.png", "avatar_source.png"] if slot == 1 else ["avatar2_source.png"]
    for n in names + [f"presenter{slot}.json"]:
        (d / n).unlink(missing_ok=True)
    return go("avatar", msg=f"Moderator {slot} entfernt.")


def _ensure_studio(c):
    """Moderator gewählt → Studio-Look einschalten (sonst erscheint er nicht)."""
    a = c.setdefault("animated", {})
    if a.get("visual_mode", "studio") != "studio":
        a["visual_mode"] = "studio"
        C.save(c)
        return " und Studio-Look eingeschaltet"
    return ""


@app.post("/avatar/studio_on")
def avatar_studio_on():
    c = cfg()
    _ensure_studio(c)
    return go("avatar", msg="✓ Studio-Look eingeschaltet – der Moderator erscheint ab dem nächsten Short.")


@app.post("/avatar/upload")
def avatar_upload():
    from shorts import studio
    c, file = cfg(), request.files.get("file")
    if not file or not file.filename:
        return go("avatar", msg="Keine Datei gewählt.")
    ext = Path(file.filename).suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        return go("avatar", msg="Bitte ein JPG-, PNG- oder WebP-Bild hochladen.")
    dst = studio.gallery_dir(c) / f"{time.strftime('%Y%m%d-%H%M%S')}_upload{'.jpg' if ext == '.jpeg' else ext}"
    file.save(dst)
    use = request.form.get("use")
    if use in ("1", "2") and not studio.locked(c):
        try:
            studio.choose(c, "avatar", dst, int(use))
            return go("avatar", msg=f"✓ Hochgeladen und als Moderator {use} festgelegt" + _ensure_studio(c) + ".")
        except RuntimeError as ex:
            return go("avatar", msg=f"Hochgeladen, aber: {ex}")
    return go("avatar", msg="✓ In die Galerie hochgeladen.")


@app.post("/avatar/delete/<name>")
def avatar_delete(name):
    from shorts import studio
    (studio.gallery_dir(cfg()) / Path(name).name).unlink(missing_ok=True)
    return go("avatar")


@app.post("/avatar/lock")
def avatar_lock():
    c = cfg()
    a = c.setdefault("animated", {})
    a["avatar_locked"] = not a.get("avatar_locked", False)
    C.save(c)
    return go("avatar", msg="🔒 Moderator fixiert." if a["avatar_locked"] else "🔓 Entsperrt – du kannst ihn jetzt ändern.")


@app.get("/avatar/download/<what>")
def avatar_download(what):
    from shorts import studio
    c = cfg()
    p = {"original": studio.sdir(c) / "avatar_source.png", "profile": studio.profile_square(c)}.get(what)
    if not p or not Path(p).exists():
        abort(404)
    return send_file(Path(p).resolve(), as_attachment=True,
                     download_name="moderator_profilbild.png" if what == "profile" else "moderator.png")


@app.post("/studio/reset/<kind>")
def studio_reset(kind):
    from shorts import studio
    if kind == "avatar" and studio.locked(cfg()):
        return go("avatar", msg="Der Moderator ist fixiert – erst entsperren.")
    d = studio.sdir(cfg())
    (d / ("avatar_rgba.png" if kind == "avatar" else "background.png")).unlink(missing_ok=True)
    return redirect(url_for("index", tab="avatar") + "#studio")


@app.post("/studio/preview")
def studio_preview():
    """Kurzes Vorschau-Video des Studios (ohne KI): zeigt Hintergrund, Bildschirm, Moderator und Untertitel."""
    def job(c, d):
        import subprocess as sp
        from shorts import studio
        work = studio.sdir(c) / "preview"
        work.mkdir(exist_ok=True)
        voice = work / "v.wav"
        from shorts import animated
        st = animated.settings(c)
        line = "Hey everyone, welcome to the studio! This is how your new AI news show will look and sound."
        try:  # echte Stimme, damit man die Lippen sieht
            animated.tts(c, line, voice, st["voice"])
            n = len(line.split())
            step = animated.audio_seconds(voice) / n
        except Exception:  # noqa: BLE001
            sp.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=180:d=6", "-af",
                    "volume='if(lt(mod(t,0.6),0.35),0.6,0.03)':eval=frame", "-ar", "16000", str(voice)], check=True)
            step = 6 / len(line.split())
        words = [{"start": i * step, "end": (i + 0.9) * step, "word": " " + w} for i, w in enumerate(line.split())]
        if st["layout"] in ("youtuber", "pip") and studio.presenter_assets(c, 1):
            two = studio.presenter_assets(c, 2) is not None and st["host_mode"] in ("duo", "alternate")
            bimg = studio.backgrounds(c)[0]
            segs = [{"role": "B", "dur": 3, "speaker": 1, "kind": "image", "path": bimg},
                    {"role": "B", "dur": 3, "speaker": 2 if two else 1, "kind": "image",
                     "path": studio.backgrounds(c)[-1]}] if st["layout"] == "pip" else [{"role": "T" if two and st["host_mode"] == "duo" else "A", "dur": 1.5, "speaker": 1},
                    {"role": "A", "dur": 1.5, "speaker": 2 if two else 1},
                    {"role": "B", "dur": 1.5, "speaker": 1, "kind": "image", "path": bimg},
                    {"role": "A", "dur": 1.5, "speaker": 1}]
            studio.render_presenter(c, words, voice, segs, studio.sdir(c) / "preview.mp4", "Studio preview", None, [],
                                    studio.tag_text(c, "AI & Robotics"))
        else:
            studio.render(c, words, voice, [], studio.sdir(c) / "preview.mp4", "Studio preview", None, [],
                          studio.tag_text(c, "AI & Robotics"))
        print("Vorschau fertig – unter Einstellungen → Moderator & Studio ansehen.")
    ok = start_job("Studio-Vorschau", job)
    return go("start" if ok else "avatar", msg=None if ok else "Es läuft gerade ein anderer Job.")


# ---------------------------------------------------------------- Ein Short, ein Knopf (aus der Push-Nachricht)
@app.get("/review/<int:cid>")
def review(cid):
    c = cfg()
    d = db(c)
    row = d.q("""SELECT c.*, s.title AS src_title,
                 (SELECT GROUP_CONCAT(platform, ', ') FROM uploads WHERE clip_id=c.id) AS posted
                 FROM clips c LEFT JOIN sources s ON s.video_id=c.source_id WHERE c.id=?""", (cid,))
    if not row:
        abort(404)
    k = row[0]
    outs = [o["name"] for o in c["outputs"] if o.get("enabled", True) and (not k["topic"] or o.get("topic") == k["topic"])]
    return render_template_string(REVIEW, k=k, outs=outs, job=JOB["name"],
                                  v=_mtime(k["path"]), exists=Path(k["path"]).exists())


@app.post("/voice/sample")
def voice_sample():
    """Hörprobe der gewählten (oder übergebenen) Stimme erzeugen."""
    from shorts import animated, chatterbox, studio
    c = cfg()
    de = request.args.get("lang") == "de" or request.form.get("lang") == "de"
    key = "voice_de" if de else "voice"
    v = request.form.get(key)
    if v in animated.VOICES:
        c.setdefault("animated", {})[key] = v
        C.save(c)

    def job(c2, d2):
        out = studio.sdir(c2) / "voice_sample.wav"
        text = chatterbox.SAMPLE_DE if de else (
            "Big news in AI today! A new humanoid robot just learned to fold laundry by watching people. "
            "Would you let one into your home?")
        voice = animated.settings(c2)[key]
        print(f"🔊 Hörprobe: {animated.VOICES.get(voice, voice)}")
        animated.tts(c2, text, out, voice)
        print("Fertig – im Reiter „Avatar“ bei den Stimmen anhören.")
    ok = start_job("Hörprobe", job)
    return redirect(url_for("index", tab="avatar", msg="🔊 Hörprobe wird erzeugt – in ein paar Sekunden die Seite neu laden."
                            if ok else "Es läuft gerade ein anderer Job.") + "#hosts")


@app.post("/chatterbox/install")
def chatterbox_install():
    from shorts import chatterbox

    def job(c, d):
        chatterbox.install(c, print)
        c2 = C.load(CFG_PATH)  # deutsche Stimmen automatisch umstellen (Standard + Profile), wenn noch Piper
        changed = []
        for a in [c2["animated"]] + [t["animated"] for t in c2["topics"] if C.has_profile(t)]:
            for k, new in (("voice_de", "cb:standard"), ("voice2_de", "cb:thorsten")):
                if not str(a.get(k) or "de_").startswith("cb:"):
                    a[k] = new
                    changed.append(k)
        if changed:
            C.save(c2)
            print("🇩🇪 Deutsche Stimmen umgestellt: Moderator 1 → Chatterbox Standard, Moderator 2 → Thorsten-Klang "
                  "(änderbar im Reiter „Avatar“).")
    ok = start_job("Chatterbox installieren", job)
    return go("start" if ok else "avatar", msg=None if ok else "Es läuft gerade ein anderer Job.")


@app.post("/robot3d/install")
def robot3d_install():
    from shorts import robot3d
    ok = start_job("Blender installieren", lambda c, d: robot3d.install(print))
    return go("start" if ok else "avatar", msg=None if ok else "Es läuft gerade ein anderer Job.")


@app.post("/robot3d/<int:slot>")
def robot3d_action(slot):
    """🤖 3D-Moderator: Farben speichern, Vorschau, Rendern starten/anhalten, verwenden ja/nein."""
    from shorts import robot3d, studio
    if slot not in (1, 2):
        abort(404)
    c = cfg()
    f = request.form
    a = c["animated"]
    lk = dict(a.get(f"robot3d_look{slot}") or {})
    for k, allowed in (("led", robot3d.LED), ("body", robot3d.BODY), ("quality", robot3d.QUALITY)):
        if f.get(k) in allowed:
            lk[k] = f[k]
    a[f"robot3d_look{slot}"] = lk
    act = f.get("act", "save")
    msg = "Gespeichert."
    if act == "use":
        st = robot3d.status(c, slot)
        if not st["ready"]:
            return go("avatar", msg="Erst in voller Qualität rendern.", _anchor="robot3d")
        a[f"robot3d{slot}"] = True
        msg = f"🤖 Moderator {slot} ist ab dem nächsten Short der 3D-Roboter."
        try:  # Standbild (Vorschaubild, Duo-Bild …) passend zum 3D-Roboter
            studio.choose(c, "avatar", robot3d.home(c, slot) / "frame0.png", slot)
        except Exception as ex:  # noqa: BLE001
            msg += f" (Moderatorbild nicht ersetzt: {str(ex)[:100]})"
    elif act == "off":
        a[f"robot3d{slot}"] = False
        msg = f"Moderator {slot} nutzt wieder das bisherige Bild bzw. die Gestik-Clips."
    C.save(c)
    if act == "preview":
        ok = start_job(f"3D-Vorschau Moderator {slot}", lambda c2, d: robot3d.preview(c2, slot, print))
        return go("start" if ok else "avatar", msg=None if ok else "Es läuft gerade ein anderer Job.")
    if act == "bake":
        if not robot3d.blender():
            return go("avatar", msg="Erst Blender installieren.", _anchor="robot3d")
        ok = robot3d.start_bake(cfg(), slot, edit_scope())
        msg = ("🎬 Rendern läuft im Hintergrund (niedrige Priorität – Shorts werden weiter produziert). "
               "Fortschritt hier in der Karte.") if ok else "Es wird schon ein 3D-Moderator gerendert."
    elif act == "stop":
        robot3d.stop_bake()
        msg = "⏹ Wird angehalten – „Rendern“ setzt später an derselben Stelle fort."
    return go("avatar", msg=msg, _anchor="robot3d")


@app.post("/avatar/voiceprobe/<int:slot>")
def avatar_voiceprobe(slot):
    """Eigene Stimmprobe (10–20 s) für Chatterbox: wird auf 20 s gekürzt und als WAV gespeichert."""
    import subprocess as sp
    from shorts import studio
    if slot not in (1, 2):
        abort(404)
    c, f = cfg(), request.files.get("file")
    dst = studio.sdir(c) / f"voice_probe{slot}.wav"
    if request.form.get("delete"):
        dst.unlink(missing_ok=True)
        return redirect(url_for("index", tab="avatar", msg="Stimmprobe entfernt.") + "#voices")
    if not f or not f.filename:
        return redirect(url_for("index", tab="avatar", msg="Keine Datei gewählt.") + "#voices")
    raw = dst.with_suffix(".upload")
    f.save(raw)
    r = sp.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-t", "20", "-ac", "1", "-ar", "24000",
                "-af", "silenceremove=start_periods=1:start_threshold=-45dB,loudnorm", str(dst)],
               capture_output=True, text=True)
    raw.unlink(missing_ok=True)
    if r.returncode != 0:
        return redirect(url_for("index", tab="avatar", msg="Datei nicht lesbar: " + r.stderr[-150:]) + "#voices")
    return redirect(url_for("index", tab="avatar", msg=f"✓ Stimmprobe für Moderator {slot} gespeichert – "
                            f"jetzt „Chatterbox – eigene Stimmprobe Moderator {slot}“ wählen.") + "#voices")


@app.post("/ai/install")
def ai_install():
    def job(c, d):
        import subprocess
        s = c.get("animated") or {}
        proc = subprocess.Popen(["bash", "deploy/ai_tools.sh", s.get("model", "qwen2.5:7b"),
                                 s.get("voice", "en_US-ryan-high"), str(C.work_dir(c))], cwd=APP_DIR,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                env={**os.environ, "PY": sys.executable})
        for line in proc.stdout:
            print(line.rstrip())
        proc.wait()
    ok = start_job("KI-Werkzeuge installieren", job)
    return go("start" if ok else "avatar", msg=None if ok else "Es läuft gerade ein anderer Job.")


@app.post("/cookies")
def cookies_upload():
    c, file = cfg(), request.files.get("file")
    if not file or not file.filename:
        return redirect(url_for("index", tab="settings", msg="Keine Datei gewählt.") + "#cookies")
    data = file.read()
    if b"youtube.com" not in data or (b"# Netscape" not in data[:200] and b"\t" not in data):
        return redirect(url_for("index", tab="settings", msg="Das sieht nicht nach einer cookies.txt "
                                "(Netscape-Format) mit YouTube-Cookies aus.") + "#cookies")
    dst = C.work_dir(c) / "tokens" / "youtube_cookies.txt"
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)
    os.chmod(dst, 0o600)
    return redirect(url_for("index", tab="settings", msg="Cookies gespeichert – werden ab dem nächsten Lauf "
                            "für YouTube-Downloads genutzt.") + "#cookies")


@app.post("/cookies/delete")
def cookies_delete():
    c = cfg()
    (C.work_dir(c) / "tokens" / "youtube_cookies.txt").unlink(missing_ok=True)
    return redirect(url_for("index", tab="settings", msg="Cookies gelöscht.") + "#cookies")


@app.post("/failed/clear")
def failed_clear():
    db(cfg()).exec("DELETE FROM failed")
    return redirect(url_for("index", tab="settings", msg="Gesperrte Videos freigegeben.") + "#cookies")


@app.post("/settings")
def settings():
    """Jede Karte der Einstellungen schickt ihren Abschnitt (section) – gespeichert wird nur, was sie enthält."""
    c, f = cfg(), request.form
    sec = f.get("section", "")
    cl, d, u, st = c["clips"], c["discovery"], c["upload"], c["storage"]

    def num(k, default, cast=int):
        try:
            return cast(f.get(k) or default)
        except ValueError:
            return cast(default)
    if sec == "post":
        u["require_approval"] = "require_approval" in f
        u["privacy"] = f.get("privacy") if f.get("privacy") in ("public", "unlisted", "private") else "public"
        u["hashtags"] = [h if h.startswith("#") else "#" + h for h in f.get("hashtags", "").split()]
        u["max_uploads_per_run"] = max(1, num("max_uploads_per_run", 1))
        u["spread"] = "spread" in f
        u["gap_hours"] = max(0.25, num("gap_hours", 3, float))
        m = re.match(r"\s*(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})", f.get("window", ""))
        u["window"] = f"{m[1].zfill(5)}-{m[2].zfill(5)}" if m else "00:00-24:00"
        u["youtube_daily_limit"] = max(0, num("youtube_daily_limit", 6))
    elif sec == "routine":
        def times(k):
            return sorted({t.zfill(5) for t in re.findall(r"\b\d{1,2}:\d{2}\b", f.get(k, ""))
                           if int(t.split(":")[0]) < 24 and int(t.split(":")[1]) < 60})
        sc = c.setdefault("schedule", {})
        sc.update({"mode": "routine", "enabled": "enabled" in f, "tz": "Europe/Berlin",
                   "research": times("research"), "produce": times("produce"), "post": times("post"),
                   "take_pool": "take_pool" in f})
        if sc["enabled"]:
            c["upload"]["require_approval"] = True  # Tagesablauf = du schaust vor dem Posten drüber
    elif sec == "phone":
        c["notify"]["ntfy_topic"] = re.sub(r"[^A-Za-z0-9_-]", "", f.get("ntfy_topic", ""))[:64]
        c["notify"]["app_url"] = f.get("app_url", "").strip()
    elif sec == "storage":
        st["keep_sources"] = "keep_sources" in f
        st["posted_days"] = max(0, num("posted_days", 14))
        st["rejected_days"] = max(0, num("rejected_days", 3))
    elif sec == "debug":
        c["debug"] = "debug" in f
    elif sec == "clipmode":
        cl["per_video"] = max(1, num("per_video", 3)); cl["min_sec"] = num("min_sec", 20); cl["max_sec"] = num("max_sec", 59)
        cl["whisper_model"] = f.get("whisper_model") or cl.get("whisper_model", "small")
        cl["subtitle_style"] = f.get("subtitle_style") or cl.get("subtitle_style", "bold")
        cl["use_ollama"] = "use_ollama" in f
        cl["hook_overlay"] = "hook_overlay" in f
        cl["hook_seconds"] = max(1.0, min(10.0, num("hook_seconds", 3, float)))
        d["min_views"] = num("min_views", 0); d["max_videos_per_run"] = num("max_videos_per_run", 3)
        d["sort"] = "views" if f.get("sort") == "views" else "relevance"
        if f.get("google_api_key", "").strip():
            c.setdefault("google", {})["api_key"] = f["google_api_key"].strip()
    C.save(c)
    return redirect(url_for("index", tab="settings", msg="Gespeichert.") + (f"#{sec}" if sec else ""))


@app.get("/clip/<int:cid>")
def clip_file(cid):
    c = cfg()
    row = db(c).q("SELECT path, title FROM clips WHERE id=?", (cid,))
    if not row or not Path(row[0]["path"]).exists():
        abort(404)
    if request.args.get("dl"):  # „⬇ Herunterladen“: als Datei speichern (z. B. für TikTok von Hand)
        name = re.sub(r"[^\w\- ]+", "", row[0]["title"] or f"short_{cid}").strip()[:60] or f"short_{cid}"
        return send_file(Path(row[0]["path"]).resolve(), mimetype="video/mp4", as_attachment=True,
                         download_name=name.replace(" ", "_") + ".mp4")
    return send_file(Path(row[0]["path"]).resolve(), mimetype="video/mp4")


def _niche_view(c):
    from shorts import niches
    r = niches.load(c)
    if r:
        r["when"] = time.strftime("%d.%m. %H:%M", time.localtime(r.get("at", 0)))
    return r


def _bench_view(c, tn):
    """Vorbild-Analysen der gewählten Themen für den Reiter „Auswertung“."""
    from shorts import benchmark
    out = []
    for t in c["topics"]:
        if tn not in (None, "*") and t["name"] != tn:
            continue
        b = benchmark.load(c, t["name"])
        if b:
            b["when"] = time.strftime("%d.%m. %H:%M", time.localtime(b.get("at", 0)))
            b["age_days"] = int((time.time() - b.get("at", 0)) / 86400)
        out.append({"topic": t["name"], "use": t.get("benchmark_use", True), "b": b})
    return out


def _scripts_view(d, tn):
    """Skript-Liste für den Reiter „Skripte“, gruppiert nach Status."""
    rows = d.scripts(None if tn in (None, "*") else tn, None, 300)
    out = {"approved": [], "pool": [], "rejected": [], "done": []}
    for r in rows:
        data = json.loads(r["data"] or "{}")
        idea = json.loads(r["idea"] or "{}")
        k = {"approved": "approved", "pool": "pool", "rejected": "rejected"}.get(r["status"], "done")
        scs = data.get("scripts") or {}
        first = scs.get("en") or scs.get("de") or {}
        out[k].append({"id": r["id"], "topic": r["topic"], "status": r["status"], "score": r["score"],
                       "review": json.loads(r["review"]) if r["review"] else None, "note": r["note"],
                       "title": first.get("title") or r["title"], "hook": first.get("hook", ""),
                       "src_title": idea.get("title", ""), "src": idea.get("channel", ""), "url": idea.get("url", ""),
                       "heat": idea.get("heat"), "scripts": scs,
                       "created": time.strftime("%d.%m. %H:%M", time.localtime(r["created_at"] or 0))})
    out["done"].sort(key=lambda x: -x["id"])
    return out


def _stories_view(c, d, tn):
    """Story-Vorschläge (Claude + Higgsfield) für den Reiter „Skripte“."""
    from shorts import agent
    try:
        agent.import_story_inbox(c, d)
    except Exception as e:  # noqa: BLE001
        print("Story-Eingang:", e)
    rows = d.stories(None if tn in (None, "*") else tn, None, 60)
    names = {"proposed": "⏳ wartet auf dich", "approved": "✅ freigegeben – Claude produziert",
             "producing": "🎬 wird gerade produziert", "ready": "📥 Video liegt unter Vorschläge",
             "revise": "✏️ Änderungswünsche – Claude baut neu", "rejected": "✗ abgelehnt", "failed": "⚠️ Problem"}
    out = []
    for r in rows:
        dd = json.loads(r["data"] or "{}")
        out.append({"id": r["id"], "topic": r["topic"], "title": r["title"], "status": r["status"],
                    "status_txt": names.get(r["status"], r["status"]), "hook": dd.get("hook", ""),
                    "script": dd.get("script") or [], "scenes": dd.get("scenes") or [], "sources": dd.get("sources") or [],
                    "why": dd.get("why", ""), "credits_est": r["credits_est"], "credits_used": r["credits_used"] or 0,
                    "clip_id": r["clip_id"], "feedback": r["feedback"], "note": r["note"],
                    "revisions": len(dd.get("revisions") or []), "need": float(dd.get("need") or 0),
                    "created": time.strftime("%d.%m. %H:%M", time.localtime(r["created_at"] or 0))})
    from shorts import library
    lib = library.load(c)
    return {"rows": out, "budget": agent.story_budget(c, d),
            "lib": {k: sum(1 for i in lib if i["kind"] == k) for k in ("video", "music", "sfx")}}


@app.post("/story/<int:sid>/<action>")
def story_action(sid, action):
    c = cfg()
    d = db(c)
    r = d.story(sid) or abort(404)
    dd = json.loads(r["data"] or "{}")
    if action == "approve" and r["status"] in ("proposed", "rejected"):
        d.set_story(sid, status="approved", approved_at=time.time(),
                    note=f"von dir freigegeben – OK für bis zu {r['credits_est']:g} Credits")
    elif action == "approve" and r["status"] == "failed":  # Nachbewilligung: zusätzliche Credits freigeben
        need = float(dd.pop("need", 0) or 0)
        dd["extra"] = float(dd.get("extra", 0) or 0) + need
        d.set_story(sid, status="revise" if dd.get("job") == "revise" else "approved", data=dd,
                    approved_at=r["approved_at"] or time.time(),
                    note=f"von dir erneut freigegeben{f' (+{need:g} Credits)' if need else ''}")
    elif action == "reject" and r["status"] in ("proposed", "approved", "failed"):
        d.set_story(sid, status="rejected", note="von dir abgelehnt")
    elif action == "revise":
        fb = request.form.get("feedback", "").strip()[:2000]
        if r["status"] != "ready" or not r["clip_id"]:
            return redirect(url_for("index", tab="clips", msg="Für diese Story läuft gerade schon etwas."))
        if not fb:
            return redirect(url_for("index", tab="clips", msg="Bitte die Änderungswünsche eintragen."))
        # alte Fassung nicht posten, solange die neue entsteht
        d.exec("UPDATE clips SET status='suggested' WHERE id=? AND status='approved'", (r["clip_id"],))
        d.set_story(sid, status="revise", feedback=fb, note="Änderungswünsche von dir")
        return redirect(url_for("index", tab="clips", msg="✏️ Änderungswünsche gespeichert – Claude baut eine neue "
                                "Fassung und legt sie hier wieder ab."))
    return redirect(url_for("index", tab="scripts") + f"#st{sid}")


@app.post("/script/<int:sid>/<action>")
def script_action(sid, action):
    c = cfg()
    d = db(c)
    r = d.script(sid) or abort(404)
    if action == "approve":
        d.set_script(sid, status="approved", note="von dir freigegeben")
    elif action == "reject":
        d.set_script(sid, status="rejected", note="von dir abgelehnt")
    elif action == "pool":
        d.set_script(sid, status="pool", note="")
    elif action == "produce":
        from shorts import animated
        t = C.topic(c, r["topic"])
        if not t:
            abort(404)
        d.set_script(sid, status="approved")
        ok = start_job(f"Skript #{sid} produzieren",
                       lambda c2, d2: animated.produce_script_row(c2, d2, C.topic(c2, r["topic"]), d2.script(sid)))
        return redirect(url_for("index", tab="start" if ok else "scripts",
                                msg=None if ok else "Es läuft gerade schon etwas – bitte warten."))
    return redirect(url_for("index", tab="scripts") + f"#s{sid}")


@app.post("/clip/<int:cid>/review")
def clip_review(cid):
    c = cfg()
    d, f = db(c), request.form
    action = f.get("action")
    row = d.q("SELECT start, end, hook FROM clips WHERE id=?", (cid,))
    if not row:
        abort(404)
    r = row[0]
    if f.get("title", "").strip():
        d.set_title(cid, f["title"].strip()[:95])
    if "description" in f:  # fertig hochgeladenes Video: Beschreibung änderbar
        fr = d.q("SELECT features FROM clips WHERE id=?", (cid,))
        ft = json.loads((fr[0]["features"] if fr else None) or "{}")
        if ft.get("format") == "upload":
            ft["description"] = f["description"].strip()[:4500]
            d.exec("UPDATE clips SET text=?, features=? WHERE id=?", (ft["description"], json.dumps(ft), cid))
    # Clip-Editor: wurden Start/Ende/Hook geändert? → vor dem Freigeben neu schneiden
    try:
        start = float(f.get("start", r["start"]))
        end = float(f.get("end", r["end"]))
    except ValueError:
        start, end = r["start"], r["end"]
    hook = f.get("hook", r["hook"] or "").strip()[:80] or None
    changed = abs(start - r["start"]) > 0.05 or abs(end - r["end"]) > 0.05 or (hook or "") != (r["hook"] or "")
    if action == "recut" or (changed and action in ("approve", "post")):
        def job(c2, d2):
            pipeline.recut(c2, d2, cid, start, end, hook)
            if action in ("approve", "post"):
                d2.set_status(cid, "approved")
            if action == "post":
                pipeline.upload(c2, d2, clip_ids={cid})
        ok = start_job("Clip neu schneiden", job)
        return redirect(url_for("index", tab="start" if ok else "clips",
                                msg=None if ok else "Es läuft gerade ein anderer Job – bitte gleich nochmal."))
    if action in ("approve", "post"):
        d.set_status(cid, "approved")
    elif action == "reject":
        d.set_status(cid, "rejected")
    elif action == "undo":
        d.set_status(cid, "suggested")
    if action == "post":
        ok = start_job("Posten", lambda c2, d2: pipeline.upload(c2, d2, clip_ids={cid}))
        return redirect(url_for("index", tab="start" if ok else "clips",
                                msg=None if ok else "Es läuft gerade ein anderer Job – Clip ist freigegeben."))
    return redirect(url_for("index", tab="clips") + f"#c{cid}")


@app.post("/clips/upload_video")
def clips_upload_video():
    """Fertig geschnittenes Video (z. B. Story-Short von Claude/Higgsfield) als Vorschlag übernehmen."""
    c, f = cfg(), request.form
    file = request.files.get("file")
    tn = f.get("topic") or ""
    back = lambda m: redirect(url_for("index", tab="clips", t=tn or None, msg=m))  # noqa: E731
    if not file or not file.filename:
        return back("Bitte eine Videodatei auswählen.")
    if not any(t["name"] == tn for t in c["topics"]):
        return back("Bitte ein Thema wählen.")
    title = f.get("title", "").strip()[:95]
    if not title:
        return back("Bitte einen Titel eingeben.")
    from shorts import ingest
    ext = (Path(file.filename).suffix or ".mp4").lower()
    if ext not in ingest.EXTS:
        return back("Bitte ein Video als MP4, MOV oder WEBM hochladen.")
    vid, raw = ingest.target(c, tn, ext)
    file.save(raw)
    try:
        cid, warn = ingest.add(c, db(c), vid, raw, tn, title, f.get("description", ""), f.get("hashtags", ""),
                               f.get("lang"), bool(f.get("synthetic")), f.get("pinned", ""))
    except ValueError as e:
        return back(str(e))
    return redirect(url_for("index", tab="clips", t=tn, msg=f"✓ Video übernommen – jetzt prüfen und freigeben. {warn}")
                    + f"#c{cid}")


@app.post("/clips/approve_all")
def clips_approve_all():
    c = cfg()
    tn = cur_topic(c)
    if tn and tn != "*":
        db(c).exec("UPDATE clips SET status='approved' WHERE status='suggested' AND topic=?", (tn,))
    else:
        db(c).exec("UPDATE clips SET status='approved' WHERE status='suggested'")
    return redirect(url_for("index", tab="clips", msg="Alle Vorschläge freigegeben."))


@app.post("/clip/<int:cid>/delete")
def clip_delete(cid):
    c = cfg()
    d = db(c)
    row = d.q("SELECT path FROM clips WHERE id=?", (cid,))
    if row:
        Path(row[0]["path"]).unlink(missing_ok=True)
        d.exec("DELETE FROM clips WHERE id=?", (cid,))
    return redirect(url_for("index", tab="clips"))


def _mouth_info(c, slot):
    from shorts import studio
    if not studio.source_path(c, slot).exists():
        return None
    a = c.get("animated") or {}
    mode = a.get(f"speak{slot}", "auto")
    m = a.get(f"mouth{slot}")
    if not m and mode != "glow":
        try:
            m = studio.mouth_cfg({**c, "animated": {**a, f"speak{slot}": "auto"}}, slot)
        except Exception:  # noqa: BLE001
            m = None
    return {"mode": mode, "m": m, "manual": bool(a.get(f"mouth{slot}"))}


def _avatar_info(c):
    from shorts import animated, motion, studio
    d = studio.sdir(c)
    return {"current": (d / "avatar_source.png").exists() and (d / "avatar_rgba.png").exists(),
            "has2": (d / "avatar2_source.png").exists(), "voices": animated.VOICES,
            "cb": __import__("shorts.chatterbox", fromlist=["status"]).status(c),
            "probe": {sl: (d / f"voice_probe{sl}.wav").exists() for sl in (1, 2)},
            "r3d": {sl: __import__("shorts.robot3d", fromlist=["status"]).status(c, sl) for sl in (1, 2)},
            "r3d_opts": {k: list(getattr(__import__("shorts.robot3d", fromlist=["LED"]), k.upper()))
                         for k in ("led", "body", "quality")},
            "mouth": {sl: _mouth_info(c, sl) for sl in (1, 2)},
            "motion": {sl: [p.name for p in motion.clips(c, sl)] for sl in (1, 2)}, "motion_prompt": motion.PROMPT,
            "locked": studio.locked(c), "gallery": studio.gallery(c), "presets": list(studio.PRESETS),
            "external": studio.external_prompt((c.get("animated") or {}).get("avatar_look")), "v": int(time.time())}


def _studio_info(c):
    from shorts import studio
    d = studio.sdir(c)
    cands = {k: sorted(int(p.stem) for p in (d / f"{k}_candidates").glob("*.jpg"))
             for k in ("avatar", "background") if (d / f"{k}_candidates").exists()}
    studio.background(c)
    return {"avatar": (d / "avatar_rgba.png").exists(),
            "bgs": [p.name for p in sorted(studio.bg_dir(c).glob("*.png"))],
            "bg": "background_default.png",
            "preview": (d / "preview.mp4").exists(), "v": int(time.time()),
            "cands": {"avatar": cands.get("avatar", []), "background": cands.get("background", [])}}


def _disk(c):
    u = storage.usage(c)
    for k in ("free", "total", "sources", "clips"):
        u[k + "_h"] = storage.fmt(u[k])
    return u


@app.get("/")
def index():
    c = cfg()
    d = db(c)
    wd = C.work_dir(c)
    tab = request.args.get("tab", "start")
    tn = cur_topic(c)
    if tn == "*" and tab == "inputs":
        tn = c["topics"][0]["name"] if c["topics"] else None
    for o in c["outputs"]:
        o["connected"] = up.token_path(wd, o["name"]).exists() if o["type"] == "youtube" \
            else bool(o.get("access_token") and o.get("user_id"))
    flt = "" if tn in (None, "*") else "WHERE c.topic=?"
    args = () if not flt else (tn,)
    clips = d.q(f"""SELECT c.*, s.title AS src_title, s.local_path AS src_path, s.license AS src_license,
                   (SELECT GROUP_CONCAT(platform, ', ') FROM uploads WHERE clip_id=c.id) AS posted
                   FROM clips c LEFT JOIN sources s ON s.video_id=c.source_id {flt}
                   ORDER BY c.score DESC, c.created_at DESC LIMIT 200""", args)
    groups = {"suggested": [], "approved": [], "posted": [], "rejected": []}
    for k in clips:
        st = "posted" if k["posted"] else (k["status"] or "suggested")
        groups.setdefault(st, []).append(k)
    views_sql = """SELECT c.topic, COALESCE(SUM(s.views),0) v FROM stats s
        JOIN uploads u ON u.id=s.upload_id JOIN clips c ON c.id=u.clip_id
        WHERE s.fetched_at=(SELECT MAX(fetched_at) FROM stats WHERE upload_id=s.upload_id)
        GROUP BY c.topic"""
    views = {r["topic"]: r["v"] for r in d.q(views_sql)}
    opened = {r["topic"]: r["n"] for r in d.q(
        "SELECT topic, COUNT(*) n FROM clips WHERE status='suggested' AND id NOT IN "
        "(SELECT clip_id FROM uploads) GROUP BY topic")}
    for t in c["topics"]:
        i = t["inputs"]
        t["n_inputs"] = len(i["search_queries"]) + len(i["channels"]) + len(i["videos"]) + len(i.get("feeds") or [])
        t["accounts"] = [o for o in c["outputs"] if o.get("topic") == t["name"]]
        t["open"] = opened.get(t["name"], 0)
        t["views"] = views.get(t["name"], 0)
        t["clips"] = d.q("SELECT COUNT(*) n FROM clips WHERE topic=?", (t["name"],))[0]["n"]
        t["own_avatar"] = C.has_profile(t)
        t["has_avatar_img"] = _topic_avatar_path(c, t) is not None if t.get("mode") == "animated" else False
    shared = [t["name"] for t in c["topics"] if t.get("mode") == "animated" and not t["own_avatar"]]
    by_chan = {}
    for o in c["outputs"]:
        if o.get("channel_title") and o.get("topic"):
            by_chan.setdefault((o["type"], o["channel_title"]), set()).add(o["topic"])
    for t in c["topics"]:
        t["shared_with"] = [n for n in shared if n != t["name"]] if t.get("mode") == "animated" and not t["own_avatar"] else []
        t["chan_clash"] = sorted({n for o in t["accounts"] for n in by_chan.get((o["type"], o.get("channel_title")), ())
                                  if n != t["name"]})
        t["has_yt"] = any(o["type"] == "youtube" for o in t["accounts"])
    counts = {"clips": d.q("SELECT COUNT(*) n FROM clips")[0]["n"],
              "uploads": d.q("SELECT COUNT(*) n FROM uploads")[0]["n"],
              "open": sum(opened.values()), "views": sum(views.values()),
              "pool": d.q("SELECT COUNT(*) n FROM scripts WHERE status='pool'")[0]["n"]}
    resp = app.make_response(render_template_string(
        PAGE, c=c, tab=tab, providers=providers.PROVIDERS,
        sample=_mtime(__import__("shorts.studio", fromlist=["sdir"]).sdir(c) / "voice_sample.wav") if tab == "avatar" else 0, av=_avatar_info(c) if tab == "avatar" else None, studio=_studio_info(c) if tab == "avatar" else None,
        clipmode=any(t.get("mode") not in ("animated", "ballmusic") for t in c["topics"]),
        rt=pipeline.routine(c), rt_now=pipeline.local_now(c)[0],
        scope_t=edit_scope() if C.topic(c, edit_scope() or "") else None,
        scope_has=C.has_profile(C.topic(c, edit_scope() or "")),
        profiles=[t["name"] for t in c["topics"] if C.has_profile(t)], suggested_feeds=__import__("shorts.news", fromlist=["SUGGESTED"]).SUGGESTED,
        music=sorted(p.name for p in __import__("shorts.animated", fromlist=["music_dir"]).music_dir(c).glob("*") if p.is_file()) if tab == "settings" and __import__("shorts.animated", fromlist=["music_dir"]).music_dir(c).exists() else [], voices=__import__("shorts.animated", fromlist=["VOICES"]).VOICES, msg=request.args.get("msg"), tn=tn, topic=C.topic(c, tn),
        groups=groups, counts=counts, src_report=SRC_REPORT if tab == "inputs" else None, scripts=_scripts_view(d, tn) if tab == "scripts" else None,
        stories=_stories_view(c, d, tn) if tab == "scripts" else None,
        bench=_bench_view(c, tn) if tab == "stats" else None, niche=_niche_view(c) if tab == "stats" else None, ball=_ball_view(c, tn) if tab == "inputs" else None, report=learn.report(d, None if tn in (None, "*") else tn),
        job=JOB["name"], port=PORT, now=time.strftime("%H:%M"),
        version=version_info() if tab == "settings" else None, app_version=read_version(),
        yt_today=pipeline.youtube_today(d), disk=_disk(c),
        has_cookies=(wd / "tokens" / "youtube_cookies.txt").exists(),
        n_failed=d.q("SELECT COUNT(*) n FROM failed WHERE failed_at>?", (time.time() - 7 * 86400,))[0]["n"], has_secret=up.client_secret_path(wd).exists(),
        orphans=[o for o in c["outputs"] if not o.get("topic")]))
    if request.args.get("t"):
        resp.set_cookie("topic", request.args["t"], max_age=3600 * 24 * 365)
    if request.args.get("scope") is not None:
        resp.set_cookie("ascope", request.args["scope"], max_age=3600 * 24 * 365)
    return resp


PAGE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Shorts Autopilot</title>
<link rel="manifest" href="/manifest.webmanifest"><link rel="icon" href="/icon.svg"><link rel="apple-touch-icon" href="/icon.svg">
<meta name="theme-color" content="#e11d48"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="mobile-web-app-capable" content="yes">
<style>
:root{--bg:#f6f7f9;--card:#fff;--fg:#1b1d21;--mut:#6b7280;--line:#e5e7eb;--acc:#e11d48;--ok:#16a34a;--warn:#d97706}
@media (prefers-color-scheme:dark){:root{--bg:#0f1115;--card:#181b21;--fg:#e8eaed;--mut:#9aa0a6;--line:#2a2e36}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif}
header{display:flex;gap:16px;align-items:center;padding:14px 20px;border-bottom:1px solid var(--line);background:var(--card);flex-wrap:wrap}
header b{font-size:18px}nav{display:flex;gap:4px;flex-wrap:wrap}
nav a{padding:6px 12px;border-radius:8px;color:var(--fg);text-decoration:none}nav a.on{background:var(--acc);color:#fff}
main{max-width:1000px;margin:0 auto;padding:20px 16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px;margin-bottom:16px}
h2{margin:0 0 4px;font-size:17px}p.mut,.mut{color:var(--mut);font-size:13px;margin:0 0 12px}
form.row{display:flex;gap:8px;flex-wrap:wrap;align-items:end;margin:0}
input,select{padding:8px 10px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--fg);font:inherit}
input[type=text],input[type=password]{flex:1;min-width:180px}
button{padding:8px 14px;border:0;border-radius:8px;background:var(--acc);color:#fff;font:inherit;cursor:pointer}
button.sec{background:transparent;color:var(--fg);border:1px solid var(--line)}button.mini{padding:4px 10px;font-size:13px}
table{width:100%;border-collapse:collapse}td{padding:8px 4px;border-top:1px solid var(--line);vertical-align:middle}
.pill{display:inline-block;padding:2px 8px;border-radius:99px;font-size:12px;border:1px solid var(--line)}
.ok{color:var(--ok);border-color:var(--ok)}.warn{color:var(--warn);border-color:var(--warn)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.stats div{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px}.stats b{font-size:26px;display:block}
pre{background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:12px;overflow:auto;max-height:420px;white-space:pre-wrap;font-size:13px}
.msg{white-space:pre-line;padding:10px 14px;border-radius:8px;background:var(--card);border-left:4px solid var(--acc);margin-bottom:16px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:12px}
.grid video{width:100%;aspect-ratio:9/16;background:#000;border-radius:8px}
.inline{display:inline}.tbar{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-bottom:16px}
.tbar a{padding:4px 12px;border:1px solid var(--line);border-radius:99px;color:var(--fg);text-decoration:none;font-size:14px;background:var(--card)}
.tbar a.on{border-color:var(--acc);color:var(--acc);font-weight:600}
.sgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}.sgrid .wide,.sgrid details{grid-column:1/-1}
.sgrid label input:not([type=checkbox]),.sgrid label select{width:100%;min-width:0;box-sizing:border-box;margin-top:4px}.sgrid label>span.mut{display:block;margin-top:2px}
.topics{display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));gap:16px}.topics .card{margin:0}
.kv{display:flex;gap:16px;margin:10px 0;flex-wrap:wrap}.kv div b{display:block;font-size:20px}.badge{background:var(--acc);color:#fff;border-radius:99px;padding:0 7px;font-size:12px}
nav a.on .badge{background:#fff;color:var(--acc)}
.sugg{display:grid;grid-template-columns:220px 1fr;gap:16px;padding:14px 0;border-top:1px solid var(--line)}
.sugg video{width:220px;aspect-ratio:9/16;background:#000;border-radius:10px}
.sugg textarea{width:100%;min-height:70px;font-size:13px;color:var(--mut);background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:8px;resize:vertical}
.sugg input[name=title]{width:100%;font-weight:600}.btns{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
button.okb{background:var(--ok)}
details.edit{margin-top:10px;border:1px solid var(--line);border-radius:10px;padding:8px 12px}details.edit[open]{padding-bottom:12px}
details.edit input[name=hook]{width:100%;margin-bottom:8px}.trim{display:flex;gap:14px;flex-wrap:wrap;align-items:end}
.step{display:flex;gap:4px;align-items:center}.step input{width:90px;text-align:center}.len{padding:8px 0;font-weight:600}
.provs{display:flex;gap:6px 16px;flex-wrap:wrap;align-items:center;margin:0 0 12px}.provs label{white-space:nowrap}
a.dl{display:inline-flex;align-items:center;justify-content:center;padding:8px 14px;border:1px solid var(--line);border-radius:8px;color:var(--fg);text-decoration:none}
a.dl.mini{padding:4px 10px;font-size:13px}
.gone{aspect-ratio:9/16;display:grid;place-items:center;background:var(--bg);border:1px dashed var(--line);border-radius:8px;color:var(--mut);font-size:13px}
.bar{height:8px;background:var(--bg);border-radius:99px;overflow:hidden;margin-top:6px}.bar i{display:block;height:100%;background:var(--ok)}
.bar.warn i{background:var(--warn)}.bar.full i{background:var(--acc)}
@media(max-width:600px){.sugg{grid-template-columns:1fr}.sugg video{width:100%;max-height:70vh}
 header{position:sticky;top:0;z-index:5;padding:10px 12px;gap:8px}header b{font-size:16px}
 nav{flex-wrap:nowrap;overflow-x:auto;width:100%;-webkit-overflow-scrolling:touch;scrollbar-width:none}nav a{white-space:nowrap}
 main{padding:14px 12px}.card{padding:14px}.btns button{flex:1;padding:12px 10px}
 input,select{font-size:16px}input[type=text],input[type=password]{min-width:0;width:100%}form.row>*{flex:1 1 100%}
 td{display:block;border:0;padding:4px 0}tr{display:block;border-top:1px solid var(--line);padding:8px 0}
 .grid{grid-template-columns:repeat(2,1fr)}.stats{grid-template-columns:repeat(2,1fr)}.stats b{font-size:22px}}details summary{cursor:pointer;color:var(--mut);font-size:13px}
</style></head><body>
<header><b>🎬 Shorts Autopilot <span class="mut" style="font-weight:400;font-size:12px">v{{app_version}}</span></b><nav>
{% for k,l in [('start','Start'),('topics','Themen'),('inputs','Quellen'),('scripts','Skripte'),('clips','Vorschläge'),('outputs','Konten'),('stats','Auswertung'),('avatar','Avatar'),('settings','Einstellungen')] %}
<a href="/?tab={{k}}" class="{{'on' if tab==k}}">{{l}}{% if k=='clips' and counts.open %} <span class="badge">{{counts.open}}</span>{% endif %}{% if k=='scripts' and counts.pool %} <span class="badge">{{counts.pool}}</span>{% endif %}</a>{% endfor %}</nav></header><main>
{% if msg %}<div class="msg">{{msg}}</div>{% endif %}
{% if job and tab!='start' %}<div class="msg" style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
<span>⏳ Läuft: <b>{{job}}</b> · <a href="/?tab=start">Protokoll</a></span>
<form method="post" action="/job/cancel" onsubmit="return confirm('Laufenden Vorgang wirklich abbrechen?')"><button class="mini" style="background:#b91c1c">⏹ Abbrechen</button></form></div>{% endif %}
{% if tab in ['inputs','outputs','clips','stats'] and c.topics %}<div class="tbar"><span class="mut">Thema:</span>
{% if tab!='inputs' %}<a href="/?tab={{tab}}&t=*" class="{{'on' if tn=='*'}}">Alle</a>{% endif %}
{% for t in c.topics %}<a href="/?tab={{tab}}&t={{t.name|urlencode}}" class="{{'on' if tn==t.name}}">{{t.name}}{% if tab=='clips' and t.open %} <span class="badge">{{t.open}}</span>{% endif %}</a>{% endfor %}
<a href="/?tab=topics" title="Thema hinzufügen">＋</a></div>{% endif %}

{% macro scopebar(tabname) %}<div class="tbar" style="margin:0 0 12px"><span class="mut">Einstellungen für:</span>
<a href="/?tab={{tabname}}&scope=" class="{{'on' if not scope_t}}">⭐ Standard</a>
{% for t in c.topics %}<a href="/?tab={{tabname}}&scope={{t.name|urlencode}}" class="{{'on' if scope_t==t.name}}">{{t.name}}{% if t.name in profiles %} 🎛{% endif %}</a>{% endfor %}</div>
{% if scope_t and not scope_has %}<div class="card"><h2>„{{scope_t}}“ nutzt die Standard-Einstellungen</h2>
<p class="mut">Für ein weiteres Thema (z. B. ein anderer Kanal) kannst du eigene Einstellungen anlegen: eigener Moderator und Studio, eigene Stimmen,
Senderkennung, Layout, Länge, Tempo und Musik. Zugänge, KI-Modell, Tagesablauf und Posten bleiben gemeinsam.
Quellen, Kanalziele und Sprache stellst du wie bisher im Reiter <a href="/?tab=inputs&t={{scope_t|urlencode}}">Quellen</a> ein.</p>
<div class="btns"><form method="post" action="/profile/{{scope_t|urlencode}}/create"><input type="hidden" name="tab" value="{{tabname}}"><input type="hidden" name="start" value="copy">
<button>🎛 Eigenes Profil anlegen (Kopie des Standards)</button></form>
<form method="post" action="/profile/{{scope_t|urlencode}}/create"><input type="hidden" name="tab" value="{{tabname}}"><input type="hidden" name="start" value="new">
<button class="sec">🎛 Eigenes Profil, neuer Moderator</button></form></div></div>
{% elif scope_t %}<div class="msg" style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
<span>🎛 Du bearbeitest das eigene Profil von <b>„{{scope_t}}“</b>. Änderungen gelten nur für dieses Thema.</span>
<form method="post" action="/profile/{{scope_t|urlencode}}/delete" onsubmit="return confirm('Eigenes Profil von {{scope_t}} löschen? Das Thema nutzt dann wieder die Standard-Einstellungen.')">
<input type="hidden" name="tab" value="{{tabname}}"><button class="mini sec">Profil löschen</button></form></div>
{% elif profiles %}<p class="mut" style="margin:-4px 0 12px">⭐ Standard gilt für alle Themen ohne eigenes Profil (🎛).</p>{% endif %}{% endmacro %}
{% if tab=='start' %}
<div class="stats"><div><a href="/?tab=topics" style="color:inherit;text-decoration:none"><span class="mut">Themen</span><b>{{c.topics|length}}</b></a></div>
<div><span class="mut">Konten aktiv</span><b>{{c.outputs|selectattr('enabled')|list|length}}</b></div>
<div><a href="/?tab=clips" style="color:inherit;text-decoration:none"><span class="mut">Vorschläge offen</span><b>{{counts.open}}</b></a></div><div><span class="mut">Uploads</span><b>{{counts.uploads}}</b></div>
<div><span class="mut">Views gesamt</span><b>{{"{:,}".format(counts.views).replace(",",".")}}</b></div>
<div><span class="mut">YouTube heute</span><b>{{yt_today}}/{{c.upload.youtube_daily_limit}}</b></div>
<div><a href="/?tab=settings" style="color:inherit;text-decoration:none"><span class="mut">Speicher frei</span><b>{{disk.free_h}}</b>
<div class="bar {{'full' if disk.used_pct>=90 else 'warn' if disk.used_pct>=75}}"><i style="width:{{disk.used_pct}}%"></i></div></a></div></div><br>
<div class="card"><h2>Läufe starten</h2><p class="mut">{% if rt and rt.enabled %}⏰ Tagesablauf: ① Themen & Skripte {{rt.research|join(', ') or '–'}} · ② Shorts {{rt.produce|join(', ') or '–'}} · ③ Posten {{rt.post|join(', ') or 'sofort nach Freigabe'}} Uhr (deutsche Zeit).
{% elif c.schedule.enabled and not rt %}⏰ Automatisch täglich um {{c.schedule.times|join(', ')}} Uhr (Server-Zeit) – <a href="/?tab=settings#routine">auf Tagesablauf umstellen</a>.
{% else %}Automatik aus – unter <a href="/?tab=settings#routine">Einstellungen → Tagesablauf</a> einschalten.{% endif %}</p>
<form class="row" method="post">{% for k,l in [('research','① Themen & Skripte'),('produce','② Shorts produzieren'),('upload','③ Freigegebene posten'),('track','Statistiken holen'),('auto','▶ Alles nacheinander')] %}
<button formaction="/run/{{k}}" class="{{'sec' if k!='auto'}}" {{'disabled' if job}}>{{l}}</button>{% endfor %}</form>
<div style="display:flex;justify-content:space-between;align-items:center;margin-top:12px;gap:8px">
<p class="mut" id="st" style="margin:0"></p><div class="btns" style="margin:0">
<button type="button" id="cancelBtn" class="mini" style="display:none;background:#b91c1c" onclick="cancelJob(this)">⏹ Abbrechen</button>
<button type="button" class="mini sec" onclick="copyLog(this)">📋 Kopieren</button></div></div>
<pre id="log">–</pre></div>
<script>function copyLog(b){var t=document.getElementById('log').textContent;
function ok(){b.textContent='✓ Kopiert';setTimeout(function(){b.textContent='📋 Kopieren'},2000)}
if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(t).then(ok);return}
var a=document.createElement('textarea');a.value=t;a.style.position='fixed';a.style.opacity='0';document.body.appendChild(a);
a.focus();a.select();try{document.execCommand('copy');ok()}catch(e){alert('Bitte Text markieren und kopieren')}document.body.removeChild(a)}
async function cancelJob(b){if(!confirm('Laufenden Vorgang wirklich abbrechen?'))return;b.disabled=true;b.textContent='⏹ wird abgebrochen …';
await fetch('/job/cancel',{method:'POST',headers:{'X-Requested-With':'fetch'}})}
async function poll(){const r=await (await fetch('/log')).json();document.getElementById('log').textContent=r.log||'–';
document.getElementById('st').textContent=r.running?('⏳ Läuft: '+r.running):'';document.querySelectorAll('button[formaction]').forEach(b=>b.disabled=!!r.running);
var cb=document.getElementById('cancelBtn');if(cb){cb.style.display=r.running?'':'none';if(!r.running){cb.disabled=false;cb.textContent='⏹ Abbrechen'}}
setTimeout(poll,r.running?1500:5000)}poll()</script>

{% elif tab=='topics' %}
<div class="card"><h2>🗂 Themen = Kanäle</h2><p class="mut">Ein Thema ist ein Kanal: Es hat eigene Quellen, einen eigenen YouTube-Kanal (und ggf. Instagram) und – bei animierten Shorts – einen eigenen Moderator. Shorts eines Themas werden nur auf dessen Kanal gepostet, und die App lernt pro Thema, was ankommt.</p>
<form class="row" method="post" action="/topics/add"><input type="text" name="name" placeholder="Neues Thema, z. B. Motivation" required maxlength="40">
<select name="mode"><option value="animated">🎨 Animierte Shorts (KI, neu erzählt)</option><option value="ballmusic">🎵 Kugel-Musik (Rätsel-Short, ohne KI)</option>{% if clipmode %}<option value="clips">✂ Clips aus freien Videos schneiden</option>{% endif %}</select>
<input type="text" name="queries" placeholder="Suchbegriffe, durch Komma getrennt (optional)"><button>Thema anlegen</button></form></div>
{% if orphans %}<div class="msg">⚠ Konten ohne Thema (pausiert): {{orphans|map(attribute='name')|join(', ')}} – unter „Konten“ → Bearbeiten einem Thema zuordnen.</div>{% endif %}
<div class="topics">{% for t in c.topics %}<div class="card">
<div style="display:flex;justify-content:space-between;align-items:center"><h2>{{t.name}}{% if t.mode=='ballmusic' %} <span class="pill">🎵 Kugel-Musik</span>{% elif clipmode %} <span class="pill">{{'🎨 animiert' if t.mode=='animated' else '✂ Clips'}}</span>{% endif %}{% if t.name in profiles %} <span class="pill">🎛 eigenes Profil</span>{% endif %}</h2>
<form method="post" action="/topics/{{t.name|urlencode}}/run"><button class="mini" {{'disabled' if job}} title="Nur dieses Thema verarbeiten">▶ Shorts erstellen</button></form></div>
<div class="kv"><div><span class="mut">Quellen</span><b>{{t.n_inputs}}</b></div><div><span class="mut">Shorts</span><b>{{t.clips}}</b></div>
<div><span class="mut">Offen</span><b>{{t.open}}</b></div><div><span class="mut">Views</span><b>{{"{:,}".format(t.views).replace(",",".")}}</b></div></div>
<div style="border-top:1px solid #2a2f3a;padding-top:8px;margin-bottom:8px"><b>📺 Kanal</b>
<div class="mut" style="margin-top:4px">{% for o in t.accounts %}{{'▶️' if o.type=='youtube' else '📸'}}
{% if o.channel_title %}<b style="color:#e5e7eb">{{o.channel_title}}</b> <span class="mut">({{o.name}})</span>{% else %}{{o.name}}{% endif %}
{% if not o.connected %}<span class="pill warn">nicht verbunden</span>{% if o.type=='youtube' %} <a href="/oauth/start/{{o.name|urlencode}}">jetzt verbinden</a>{% endif %}{% elif not o.enabled %}<span class="pill">pausiert</span>{% else %}<span class="pill">✓ verbunden</span>{% endif %}<br>
{% else %}<span class="pill warn">noch kein Kanal – Shorts dieses Themas werden nirgends gepostet</span>{% endfor %}
{% if t.chan_clash %}<div class="pill warn" style="margin-top:4px">⚠ Derselbe Kanal hängt auch an: {{t.chan_clash|join(', ')}}</div>{% endif %}</div>
{% if not t.has_yt %}<form method="post" action="/outputs/add" style="margin-top:6px"><input type="hidden" name="type" value="youtube">
<input type="hidden" name="name" value="{{t.name}}"><input type="hidden" name="topic" value="{{t.name}}"><input type="hidden" name="privacy" value="public">
<button class="mini">▶️ YouTube-Kanal verknüpfen</button></form>
<p class="mut" style="font-size:12px;margin:4px 0 0">Bei der Google-Anmeldung den Kanal wählen, der zu diesem Thema gehört (eigener Kanal = eigenes Google- oder Brand-Konto). Instagram: Reiter „Konten“.</p>{% endif %}</div>
<div style="border-top:1px solid #2a2f3a;padding-top:8px;margin-bottom:10px"><b>🎨 Inhalt</b>
{% if t.mode=='animated' %}<div style="display:flex;gap:10px;align-items:center;margin-top:4px">
{% if t.has_avatar_img %}<img src="/topic/{{t.name|urlencode}}/avatar.png?v={{now}}" alt="" style="width:52px;height:52px;object-fit:contain;border-radius:10px;background:#1b1f27">{% endif %}
<div class="mut">{% if t.own_avatar %}Eigener Moderator & eigenes Aussehen{% else %}Standard-Moderator{% if t.shared_with %} – geteilt mit {{t.shared_with|join(', ')}}{% endif %}{% endif %}
{% if not t.has_avatar_img %}<br><span class="pill warn">noch kein Moderator-Bild</span>{% endif %}<br>
<a href="/?tab=avatar&scope={{t.name|urlencode}}">{{'Moderator bearbeiten' if t.own_avatar else 'Eigenen Moderator für dieses Thema anlegen'}} →</a></div></div>
{% elif t.mode=='ballmusic' %}<div class="mut" style="margin-top:4px">🎵 Kugel-Musik mit eigener Figur (kein Moderator nötig) – Figur, Formate & Lieder unter
<a href="/?tab=inputs&t={{t.name|urlencode}}#ballmusic">Quellen</a>.</div>
{% else %}<div class="mut" style="margin-top:4px">✂ Clips aus freien Videos – Quellen unter <a href="/?tab=inputs&t={{t.name|urlencode}}">Quellen</a>.</div>{% endif %}</div>
<div class="btns"><a href="/?tab=inputs&t={{t.name|urlencode}}"><button class="mini sec">Quellen</button></a>
<a href="/?tab=scripts&t={{t.name|urlencode}}"><button class="mini sec">Skripte</button></a>
<a href="/?tab=outputs&t={{t.name|urlencode}}"><button class="mini sec">Konten</button></a>
<a href="/?tab=clips&t={{t.name|urlencode}}"><button class="mini sec">Vorschläge{% if t.open %} ({{t.open}}){% endif %}</button></a>
<a href="/?tab=stats&t={{t.name|urlencode}}"><button class="mini sec">Auswertung</button></a>
{% if t.mode=='animated' %}<a href="/?tab=avatar&scope={{t.name|urlencode}}"><button class="mini sec">🎛 Moderator & Aussehen</button></a>{% endif %}</div>
<details style="margin-top:10px"><summary>Art · Umbenennen · Löschen</summary>
<form class="row" method="post" action="/topics/{{t.name|urlencode}}/mode" style="margin-top:8px"><select name="mode" onchange="this.form.submit()">
<option value="animated" {{'selected' if t.mode=='animated'}}>🎨 Animierte Shorts (KI, neu erzählt)</option>
<option value="ballmusic" {{'selected' if t.mode=='ballmusic'}}>🎵 Kugel-Musik (Rätsel-Short, ohne KI)</option>
{% if clipmode or t.mode not in ('animated','ballmusic') %}<option value="clips" {{'selected' if t.mode not in ('animated','ballmusic')}}>✂ Clips aus freien Videos schneiden</option>{% endif %}</select></form><form class="row" method="post" action="/topics/{{t.name|urlencode}}/rename" style="margin-top:8px">
<input type="text" name="new" value="{{t.name}}" maxlength="40"><button class="mini sec">Umbenennen</button></form>
<form method="post" action="/topics/{{t.name|urlencode}}/delete" onsubmit="return confirm('Thema {{t.name}} löschen? Quellen gehen verloren, Konten werden pausiert.')" style="margin-top:8px"><button class="mini sec">Thema löschen</button></form></details>
</div>{% else %}<p class="mut">Noch keine Themen – oben das erste anlegen.</p>{% endfor %}</div>

{% elif tab=='inputs' and not topic %}
<div class="card"><h2>Noch kein Thema</h2><p class="mut">Quellen gehören immer zu einem Thema.</p><a href="/?tab=topics"><button>Thema anlegen</button></a></div>

{% elif tab=='inputs' %}
<h2 style="margin:0 0 12px">Quellen für „{{topic.name}}“</h2>
{% if topic.mode=='ballmusic' %}{% set bm = ball %}
<div class="card" id="ballmusic"><h2>🎵 Kugel-Musik</h2>
<p class="mut">Eine Kugel springt im Ring – jeder Aufprall spielt den nächsten Ton eines bekannten Lieds. {{bm.s.name}} in der Mitte
folgt der Kugel mit den Augen und singt mit. Zuschauer raten das Lied in den Kommentaren, am Ende wird es verraten.
Komplett per Code: keine KI, keine Kosten, ca. 1–3 Min. Rechenzeit pro Short. Farben und Klang wechseln automatisch.</p>
<form method="post" action="/ballmusic/save">
<p style="margin:0 0 4px"><b>Formate</b> – die App wechselt ab (immer das, das am längsten nicht dran war), damit du siehst, was am besten ankommt:</p>
<div class="row">{% for k, lab in bm.formats %}<label><input type="checkbox" name="formats" value="{{k}}" {{'checked' if k in bm.s.formats}}> {{lab}}</label>{% endfor %}</div>
<p class="mut" style="margin:4px 0 6px">⚔️ <b>Duell-Liga</b> (neu, nach Recherche, was gerade viral geht): Zwei Kämpfer-Kugeln mit Waffe
und Lebensbalken – {{bm.s.name}} mit Katana, Drill Bot, Hammer Hamster, Shuriken Panda, Vacuum Bot und Venom Frog. Jede Fähigkeit wächst
mit jedem Treffer, die Arena schrumpft, wird schneller, dann Sudden Death. Echte Physik: Die App rechnet viele Kämpfe durch und nimmt einen
knappen mit Führungswechseln. Der Sieger bleibt, am Ende stehen Tabelle und nächstes Duell. Jeder Treffer spielt den nächsten Ton des Lieds.</p>
<p class="mut" style="margin:0 0 10px">🔓 Escape (Schicht für Schicht + Party):Kugel bricht durch 8–18 drehende Ringe. Erst spielen die Aufpralle nur eine
Snare, dann kommen Hi-Hat, Bassdrum, Bass und Akkorde dazu, die Melodie zuletzt; oben wird der Liedtitel Buchstabe für
Buchstabe verraten. Am letzten Ring knappe Fehlversuche, Zeitlupe, Drop, dann ein Remix (House, Trap oder Chiptune) mit
wechselndem Party-Finale (Disco, Klone, Mega-Mochi, Spin, Feuerwerk, Ring-Rave) und „What second did you get it?“.
🔵🔴 Battle: Blau und Rot in zwei Ringsystemen – wer zuerst draußen ist, gewinnt („Comment your team!“).</p>
<div class="row"><label>Shorts pro Lauf<br><input type="number" name="per_run" min="1" max="5" value="{{bm.s.per_run}}"></label>
<label>Figur in der Mitte<br><select name="character"><option value="cat" {{'selected' if bm.s.character=='cat'}}>🐱 Katze</option><option value="none" {{'selected' if bm.s.character!='cat'}}>Keine (nur Kugel)</option></select></label>
<label>Name der Figur<br><input type="text" name="name" maxlength="20" value="{{bm.s.name}}"></label>
<label>Klang<br><select name="sound"><option value="auto" {{'selected' if bm.s.sound=='auto'}}>Auto (Lied erraten: Miau, Escape/Battle: Instrument)</option><option value="meow" {{'selected' if bm.s.sound=='meow'}}>Immer Miau</option><option value="instrument" {{'selected' if bm.s.sound=='instrument'}}>Immer Instrument</option></select></label></div>
<p style="margin:12px 0 4px"><b>Lieder (gemeinfrei)</b> – die App nimmt jeweils das, das am längsten nicht dran war:</p>
<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:4px">{% for k, m in bm.lib %}
<label><input type="checkbox" name="songs" value="{{k}}" {{'checked' if k in bm.s.songs}}> {{m[0]}} <span class="mut">· {{m[1]}}</span></label>{% endfor %}</div>
<p style="margin:12px 0 4px"><b>Eigene Melodien</b> – eine pro Zeile: <code>Titel | Komponist | Noten</code>, z. B.
<code>Mein Lied | Ich | C4 E4 G4:2 C5 G4:.5 E4:.5 C4:2</code> (Notenname mit Oktave, # für Halbtöne;
„:2“ = doppelt so lang, „:.5“ = halb so lang – der Rhythmus bestimmt, wann die Kugel aufprallt).</p>
<textarea name="custom" rows="4" style="width:100%">{{bm.custom}}</textarea>
<div class="msg">⚠ Melodien aktueller Hits (z. B. Chart-Songs) sind Cover-Versionen: YouTube kann den Short für den Rechteinhaber
beanspruchen (Einnahmen gehen an ihn) oder sperren – auf eigene Verantwortung. Gemeinfreie Lieder sind unbedenklich.</div>
<button>Speichern</button></form>
<form method="post" action="/topics/{{topic.name|urlencode}}/run" style="margin-top:10px"><button class="sec">▶ Jetzt einen Short erzeugen</button></form></div>
{% else %}
{% if topic.mode=='animated' %}<div class="msg">🎨 <b>So entsteht ein Short:</b> Quellen liefern Storys → Trend-Check → KI recherchiert und schreibt ein
{{ "deutsches" if topic.language == "de" else "englisches" if topic.language == "en" else "englisches und deutsches" }} Skript →
Prüfinstanz bewertet → <a href="/?tab=scripts">Skripte</a> → Video → <a href="/?tab=clips">Vorschläge</a> → Freigabe → Konten.</div>{% endif %}
{% if topic.mode=='animated' %}<div class="card"><h2>📰 News-Feeds</h2>
<p class="mut">Aktuelle Tech-Meldungen als Ideen: Die App liest Schlagzeile und Kurztext, die KI erzählt die Fakten in eigenen Worten
neu, die Quelle steht in der Beschreibung. Ideal für „AI &amp; Robot News in 40 Sekunden“.</p>
{% set rep = src_report.get(topic.name) if src_report else None %}
<table>{% for fd in topic.inputs.feeds %}{% set r = (rep|selectattr('url','equalto',fd.url)|list|first) if rep else None %}<tr><td style="word-break:break-all"><b>{{fd.label or fd.url}}</b>{% if fd.label %}<br><span class="mut">{{fd.url[:90]}}</span>{% endif %}
{% if r %}<br><span class="pill {{'ok' if '👍' in r.verdict else 'warn' if ('❌' in r.verdict or '👎' in r.verdict or '💤' in r.verdict) else ''}}">{{r.verdict}}</span>
<span class="mut" style="font-size:12px">{% if r.ok %}{{r.fresh}} Meldungen in 48 h{% if r.newest_h is not none %} · neueste vor {{r.newest_h}} h{% endif %}{% else %}{{r.error}}{% endif %}{% if r.scripts %} · {{r.scripts}} Skripte, Ø {{r.avg or '–'}}/10, {{r.good}} freigegeben, {{r.rejected}} abgelehnt{% endif %}</span>{% endif %}</td>
<td align=right><form class="inline" method="post" action="/inputs/del/feed/{{loop.index0}}"><button class="mini sec">Entfernen</button></form></td></tr>{% endfor %}</table>
{% if topic.inputs.feeds %}<form method="post" action="/inputs/sources_check" style="margin-top:8px"><button class="mini">🩺 Quellen prüfen</button>
<span class="mut" style="font-size:12px">testet jede Quelle und zeigt, wie gut ihre Storys bisher bewertet wurden</span></form>{% endif %}
<p class="mut" style="margin:12px 0 6px"><b>🔎 Google-News-Suche als Quelle</b> – liefert Meldungen der letzten 2 Tage zu einem Begriff
(z. B. „humanoid robot“, „OpenAI“, „Figure AI“). Gut für gezielte Themen; der Kurztext ist dort knapp.</p>
<form class="row" method="post" action="/inputs/google_news"><input type="text" name="q" placeholder="Suchbegriff, z. B. humanoid robot" required>
<select name="lang"><option value="en">🇬🇧 englische News</option><option value="de">🇩🇪 deutsche News</option></select><button class="sec">Hinzufügen</button></form>
<p class="mut" style="margin:10px 0 6px">Schnell hinzufügen:</p><div class="btns" style="margin-top:0">
{% for label, url in suggested_feeds.items() if url not in topic.inputs.feeds|map(attribute='url')|list %}
<form method="post" action="/inputs/add"><input type="hidden" name="kind" value="feed"><input type="hidden" name="url" value="{{url}}"><input type="hidden" name="label" value="{{label}}"><button class="mini sec">+ {{label}}</button></form>{% endfor %}</div><br>
<form class="row" method="post" action="/inputs/add"><input type="hidden" name="kind" value="feed">
<input type="text" name="url" placeholder="Eigener Feed: https://…/feed" required><input type="text" name="label" placeholder="Name (optional)"><button>Feed hinzufügen</button></form></div>
<div class="card"><h2>🌍 Sprache der Videos</h2>
<form method="post" action="/inputs/language" class="row"><select name="language" onchange="this.form.submit()">
<option value="both" {{'selected' if (topic.language or 'both')=='both'}}>🇬🇧+🇩🇪 Englisch UND Deutsch (jede Story zweimal)</option>
<option value="en" {{'selected' if topic.language=='en'}}>🇬🇧 nur Englisch (Kokoro-Stimmen)</option>
<option value="de" {{'selected' if topic.language=='de'}}>🇩🇪 nur Deutsch (Piper-Stimmen, Auswahl im Reiter „Avatar“)</option></select></form>
<p class="mut">Bei „Englisch UND Deutsch“ wird jede Story einmal recherchiert und geprüft und dann in beiden Sprachen
produziert, mit denselben Bildern. Im Reiter „Konten“ stellst du bei jedem Kanal ein, welche Sprache er bekommt
(z. B. englischer Kanal → „nur Englisch“, deutscher Kanal → „nur Deutsch“).</p></div>
<div class="card"><h2>🎯 Kanalziele & Prüfinstanz</h2>
<p class="mut">Bevor Bilder und Video entstehen, bewertet eine zweite KI jedes fertige Skript mit 1–10 Punkten:
<b>Hook</b> (stoppt es das Scrollen?), <b>Viralität</b> (Neugier, Überraschung, Tempo, Pointe),
<b>Sinnhaftigkeit</b> (eine klare Story, logisch, durch Fakten gedeckt) und <b>Passung zu deinen Zielen</b>.
Liegt es unter dem Mindestwert, schreibt die KI es einmal mit der Kritik neu. Ist es dann immer noch schwach, wird
die Story übersprungen. Alle bewerteten Skripte landen im Reiter <a href="/?tab=scripts">„Skripte“</a>; produziert wird nur,
was freigegeben ist (von dir oder automatisch ab der eingestellten Note).</p>
<form method="post" action="/inputs/goals">
<label class="mut">Ziele dieses Kanals (Deutsch ist ok): Zielgruppe, was Zuschauer mitnehmen sollen, Ton, No-Gos</label>
<textarea name="goals" rows="5" style="width:100%;margin:6px 0;padding:10px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--fg);font:inherit"
placeholder="z. B. Zielgruppe: Tech-Interessierte 18–35 ohne Fachwissen. Ziel: in unter 60 Sekunden die wichtigste KI-/Roboter-News des Tages verstehen und staunen. Jeder Short endet mit einer Frage, die zum Kommentieren anregt. Ziel: Abonnenten gewinnen. No-Gos: Panikmache, unbelegte Behauptungen, Clickbait, der nicht eingelöst wird.">{{topic.goals or ''}}</textarea>
<div class="row"><label class="mut">Mindestwert <select name="review_min">
{% for v in [0,5,5.5,6,6.5,7,7.5,8] %}<option value="{{v}}" {{'selected' if (topic.review_min if topic.review_min is defined else 6)|float==v}}>{{'aus (keine Prüfung)' if v==0 else v}}</option>{% endfor %}</select></label>
<label class="mut">Skripte automatisch freigeben ab <select name="auto_release">
{% for v in [0,6,6.5,7,7.5,8,8.5] %}<option value="{{v}}" {{'selected' if (topic.auto_release if topic.auto_release is defined else 7)|float==v}}>{{'nie (alles selbst freigeben)' if v==0 else v}}</option>{% endfor %}</select></label>
<button class="sec">Ziele speichern</button></div></form>
<p class="mut" style="margin-top:8px">Empfehlung: 6 zum Start. Höher = weniger, aber bessere Shorts. Die Noten siehst du später bei jedem Clip (🧪).</p></div>
<div class="card"><h2>⭐ Vorbilder & Stil</h2>
<p class="mut">Verlinke Shorts, die dir gefallen, und schreib dazu, <b>was</b> dir daran gefällt. Die App liest Titel, Länge und Hashtags
(das Video selbst kann sie nicht ansehen) – deine Beschreibung ist deshalb das Wichtigste. Die Länge deiner Shorts richtet sich nach den Vorbildern.</p>
<form method="post" action="/inputs/style"><label class="mut">Stil-Beschreibung für dieses Thema (Deutsch ist ok)</label>
<textarea name="style" rows="4" style="width:100%;margin:6px 0;padding:10px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--fg);font:inherit"
placeholder="z. B. Sehr schnell erzählt, lockerer Ton, beginnt mit einer krassen Behauptung, eine überraschende Zahl in der Mitte, endet mit einer Frage. Keine Fachbegriffe.">{{topic.inputs.style}}</textarea>
<button class="sec">Stil speichern</button></form><br>
<table>{% for e in topic.inputs.examples %}<tr><td style="word-break:break-all"><a href="{{e.url}}" target="_blank">{{e.url}}</a>{% if e.note %}<br><span class="mut">„{{e.note}}“</span>{% endif %}{% if e.transcript %}<br><span class="pill ok">Transkript: {{e.transcript.split()|length}} Wörter</span>{% endif %}</td>
<td align=right><form class="inline" method="post" action="/inputs/del/example/{{loop.index0}}"><button class="mini sec">Entfernen</button></form></td></tr>{% endfor %}</table><br>
<form class="row" method="post" action="/inputs/add"><input type="hidden" name="kind" value="example">
<input type="text" name="url" placeholder="https://youtube.com/shorts/…" required>
<input type="text" name="note" placeholder="Was gefällt dir daran? (Hook, Tempo, Humor, …)">
<textarea name="transcript" rows="3" style="flex:1 1 100%;padding:10px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--fg);font:inherit"
placeholder="Optional: Transkript des Vorbilds einfügen (YouTube: „… mehr“ → „Transkript anzeigen“ → kopieren). Die KI lernt daraus Aufbau und Tempo, übernimmt aber keine Formulierungen."></textarea>
<button>Vorbild hinzufügen</button></form></div>{% endif %}
<div class="card"><h2>🔎 Suchbegriffe</h2><p class="mut">{% if topic.mode=='animated' %}Findet erfolgreiche YouTube-Videos zu diesen Begriffen und nutzt
Titel &amp; Beschreibung als Ideen (kein Download). Englische Begriffe finden deutlich mehr.{% else %}Sucht passende Videos in Quellen, die Herunterladen und Bearbeiten erlauben – nur mit freier Lizenz
(CC BY, CC BY-SA, Public Domain). Englische Begriffe finden deutlich mehr.{% endif %}</p>
{% if topic.mode!='animated' %}<form method="post" action="/inputs/providers" class="provs"><span class="mut">Suchen in:</span>
{% for key, label in providers.items() %}<label><input type="checkbox" name="p" value="{{key}}" {{'checked' if key in topic.inputs.providers}} onchange="this.form.submit()"> {{label}}</label>{% endfor %}
<label title="YouTube sperrt Downloads von Cloud-Servern meist"><input type="checkbox" name="p" value="youtube" {{'checked' if 'youtube' in topic.inputs.providers}} onchange="this.form.submit()"> YouTube <span class="mut">(vom Server meist gesperrt)</span></label></form>{% endif %}
<table>{% for q in topic.inputs.search_queries %}<tr><td>{{q}}</td><td align=right><form class="inline" method="post" action="/inputs/del/query/{{loop.index0}}"><button class="mini sec">Entfernen</button></form></td></tr>{% endfor %}</table><br>
<form class="row" method="post" action="/inputs/add"><input type="hidden" name="kind" value="query"><input type="text" name="query" placeholder="z. B. robotics lecture"><button>Hinzufügen</button></form></div>
<div class="card"><h2>📺 Kanäle</h2><p class="mut">{% if topic.mode=='animated' %}Die neuesten, erfolgreichsten Videos dieser Kanäle werden als Ideen genutzt (nur Titel &amp; Beschreibung).{% else %}Nimmt automatisch die beliebtesten Videos eines Kanals. „Eigen/lizenziert“ nur für Kanäle, an deren Videos du die Rechte hast (dein Kanal, Clip-Programm, schriftliche Erlaubnis).{% endif %}</p>
<table>{% for ch in topic.inputs.channels %}<tr><td>{{ch.url}}</td>{% if topic.mode!='animated' %}<td><span class="pill {{'ok' if ch.license=='own'}}">{{'eigen/lizenziert' if ch.license=='own' else 'nur CC'}}</span></td><td class="mut">{{ch.max_videos}} Videos/Lauf</td>{% endif %}
<td align=right><form class="inline" method="post" action="/inputs/del/channel/{{loop.index0}}"><button class="mini sec">Entfernen</button></form></td></tr>{% endfor %}</table><br>
<form class="row" method="post" action="/inputs/add"><input type="hidden" name="kind" value="channel"><input type="text" name="url" placeholder="https://www.youtube.com/@kanalname">
{% if topic.mode!='animated' %}<select name="license"><option value="cc">nur Creative Commons</option><option value="own">eigen/lizenziert</option></select>
<input type="number" name="max_videos" value="2" min="1" max="20" style="width:80px" title="Videos pro Lauf">{% endif %}<button>Hinzufügen</button></form></div>
{% if topic.mode!='animated' %}

<div class="card"><h2>🤝 Freigegebenes Material (Clip-Programme)</h2>
<p class="mut">Für Material, das du clippen <b>darfst</b>: Clip-Programme von Creators, Kampagnen auf Clipping-Plattformen oder eine
direkte Erlaubnis. Trag den <b>Google-Drive-Ordner</b> (öffentlich freigegeben) ein – die App holt sich neue Videos daraus automatisch.
Einzelne Dropbox-Dateilinks und direkte Datei-Links gehen auch. Quellenangabe und Pflicht-Hashtags des Programms kommen automatisch in jede Beschreibung.
{% if not c.google.api_key %}<br><b>Für Drive-Ordner:</b> einmalig einen Google-API-Schlüssel unter Einstellungen eintragen.{% endif %}</p>
<table>{% for m in topic.inputs.material %}<tr><td style="word-break:break-all"><b>{{m.label or m.url}}</b><br><span class="mut">{{m.credit or 'ohne Quellenangabe'}}{% if m.hashtags %} · {{m.hashtags}}{% endif %} · {{m.per_run}} Videos/Lauf</span></td>
<td align=right><form class="inline" method="post" action="/inputs/del/material/{{loop.index0}}"><button class="mini sec">Entfernen</button></form></td></tr>{% endfor %}</table><br>
<form class="row" method="post" action="/inputs/add"><input type="hidden" name="kind" value="material">
<input type="text" name="url" placeholder="https://drive.google.com/drive/folders/…" required>
<input type="text" name="label" placeholder="Name, z. B. „Kampagne XY“">
<input type="text" name="credit" placeholder="Quellenangabe, z. B. „Clip from @creator (official clipping program)“">
<input type="text" name="hashtags" placeholder="Pflicht-Hashtags, z. B. #creator #ad">
<input type="text" name="link" placeholder="Link in der Beschreibung (optional, z. B. Kanal des Creators)">
<input type="number" name="per_run" value="2" min="1" max="10" style="width:80px" title="Videos pro Lauf">
<button>Hinzufügen</button></form></div>
<div class="card"><h2>🎞 Einzelne Videos</h2><p class="mut">Eigene Videodatei, ein Link auf <b>archive.org</b> oder <b>Wikimedia Commons</b> (Lizenz wird geprüft)
oder ein direkter Datei-Link (nur „eigen/lizenziert“). Wird beim nächsten Lauf einmal verarbeitet.</p>
<table>{% for v in topic.inputs.videos %}<tr><td style="word-break:break-all">{{v.url}}</td><td><span class="pill {{'ok' if v.license=='own'}}">{{'eigen' if v.license=='own' else 'nur CC'}}</span></td>
<td>{% if v.done %}<span class="pill ok">erledigt</span>{% else %}<span class="pill warn">wartet</span>{% endif %}</td>
<td align=right><form class="inline" method="post" action="/inputs/del/video/{{loop.index0}}"><button class="mini sec">Entfernen</button></form></td></tr>{% endfor %}</table><br>
<form class="row" method="post" action="/inputs/add"><input type="hidden" name="kind" value="video"><input type="text" name="url" placeholder="https://archive.org/details/… oder Datei-Link">
<select name="license"><option value="cc">nur Creative Commons</option><option value="own">eigen/lizenziert</option></select><button>Link hinzufügen</button></form><br>
<form class="row" method="post" action="/inputs/add" enctype="multipart/form-data"><input type="hidden" name="kind" value="video"><input type="file" name="file" accept="video/*"><button class="sec">Eigene Datei hochladen</button></form></div>{% endif %}
{% endif %}

{% elif tab=='outputs' %}
<div class="card"><h2>{{'Alle Konten' if tn=='*' else 'Konten für „'~tn~'“'}}</h2><p class="mut">Jedes Konto bekommt die freigegebenen Shorts seines Themas (beste zuerst).</p>
<table>{% for o in c.outputs if tn=='*' or o.topic==tn or not o.topic %}<tr>
<td>{{'▶️' if o.type=='youtube' else '📸'}} <b>{{o.name}}</b><br><span class="mut">{% if o.topic %}<span class="pill">{{o.topic}}</span>{% else %}<span class="pill warn">kein Thema</span>{% endif %} {{o.type|capitalize}}{% if o.channel_title %} · {{o.channel_title}}{% endif %} · {{(o.hashtags or c.upload.hashtags)|join(' ')}}{% if o.privacy %} · {{o.privacy}}{% endif %}{% if o.language=='en' %} · 🇬🇧 nur Englisch{% elif o.language=='de' %} · 🇩🇪 nur Deutsch{% endif %}</span></td>
<td>{% if o.connected %}<span class="pill ok">verbunden</span>{% else %}<span class="pill warn">nicht verbunden</span>{% endif %}
{% if not o.enabled %}<span class="pill">pausiert</span>{% endif %}</td>
<td align=right style="white-space:nowrap">
{% if o.type=='youtube' %}<a href="/oauth/start/{{o.name}}"><button class="mini sec">{{'Neu verbinden' if o.connected else 'Verbinden'}}</button></a>{% endif %}
<form class="inline" method="post" action="/outputs/{{o.name}}/check"><button class="mini sec">Testen</button></form>
<form class="inline" method="post" action="/outputs/{{o.name}}/toggle"><button class="mini sec">{{'Pausieren' if o.enabled else 'Aktivieren'}}</button></form>
<form class="inline" method="post" action="/outputs/{{o.name}}/delete" onsubmit="return confirm('Konto {{o.name}} löschen?')"><button class="mini sec">Löschen</button></form></td></tr>
<tr><td colspan=3 style="border:0;padding-top:0"><details><summary>Bearbeiten</summary><form class="row" method="post" action="/outputs/{{o.name}}/edit" style="margin-top:8px">
<select name="topic" title="Thema">{% for t in c.topics %}<option value="{{t.name}}" {{'selected' if o.topic==t.name}}>{{t.name}}</option>{% endfor %}</select>
<select name="language" title="Sprache der Videos für dieses Konto"><option value="">🌍 alle Sprachen</option><option value="en" {{'selected' if o.language=='en'}}>🇬🇧 nur Englisch</option><option value="de" {{'selected' if o.language=='de'}}>🇩🇪 nur Deutsch</option></select>
<input type="text" name="hashtags" value="{{(o.hashtags or [])|join(' ')}}" placeholder="eigene Hashtags (leer = Standard)">
{% if o.type=='youtube' %}<select name="privacy">{% for p in ['public','unlisted','private'] %}<option {{'selected' if o.privacy==p}}>{{p}}</option>{% endfor %}</select>
{% else %}<input type="text" name="user_id" value="{{o.user_id}}" placeholder="IG User-ID"><input type="password" name="access_token" placeholder="neuer Token (leer = behalten)">{% endif %}
<button class="mini">Speichern</button></form></details></td></tr>
{% else %}<tr><td class="mut">Noch keine Konten.</td></tr>{% endfor %}</table></div>

<div class="card"><h2>▶️ YouTube-Kanal hinzufügen</h2>
{% if not has_secret %}<p class="mut"><b>Einmalig:</b> In der <a href="https://console.cloud.google.com/apis/library/youtube.googleapis.com" target="_blank">Google Cloud Console</a> „YouTube Data API v3“ aktivieren → OAuth-Client-ID vom Typ <i>Desktop-App</i> erstellen → JSON herunterladen und hier hochladen. Gilt für alle YouTube-Kanäle.</p>
<form class="row" method="post" action="/client_secret" enctype="multipart/form-data"><input type="file" name="file" accept=".json"><button>client_secret.json hochladen</button></form><br>
{% else %}<p class="mut">Nach „Hinzufügen“ öffnet sich der Google-Login – dort den gewünschten Kanal wählen. <a href="#" onclick="document.getElementById('cs').style.display='flex';return false">client_secret.json ersetzen</a></p>
<form id="cs" style="display:none" class="row" method="post" action="/client_secret" enctype="multipart/form-data"><input type="file" name="file" accept=".json"><button class="sec">Ersetzen</button></form><br>{% endif %}
<form class="row" method="post" action="/outputs/add"><input type="hidden" name="type" value="youtube"><select name="topic" title="Thema" required>{% for t in c.topics %}<option value="{{t.name}}" {{'selected' if tn==t.name}}>{{t.name}}</option>{% endfor %}</select>
<select name="language" title="Sprache der Videos für dieses Konto"><option value="">🌍 alle Sprachen</option><option value="en">🇬🇧 nur Englisch</option><option value="de">🇩🇪 nur Deutsch</option></select><input type="text" name="name" placeholder="Name, z. B. hauptkanal" required><input type="text" name="hashtags" placeholder="#shorts #motivation">
<select name="privacy"><option>public</option><option>unlisted</option><option>private</option></select><button {{'disabled' if not has_secret}}>Hinzufügen & verbinden</button></form></div>

<div class="card"><h2>📸 Instagram-Konto hinzufügen</h2><p class="mut">Voraussetzung: Instagram Business-/Creator-Konto mit Facebook-Seite und eine App auf
<a href="https://developers.facebook.com/apps" target="_blank">developers.facebook.com</a> (Rechte <code>instagram_content_publish</code>, <code>instagram_manage_insights</code>). Dort Long-lived Access-Token und Instagram-User-ID kopieren.</p>
<form class="row" method="post" action="/outputs/add"><input type="hidden" name="type" value="instagram"><select name="topic" title="Thema" required>{% for t in c.topics %}<option value="{{t.name}}" {{'selected' if tn==t.name}}>{{t.name}}</option>{% endfor %}</select>
<select name="language" title="Sprache der Videos für dieses Konto"><option value="">🌍 alle Sprachen</option><option value="en">🇬🇧 nur Englisch</option><option value="de">🇩🇪 nur Deutsch</option></select><input type="text" name="name" placeholder="Name, z. B. insta-haupt" required><input type="text" name="user_id" placeholder="Instagram User-ID" required>
<input type="password" name="access_token" placeholder="Access-Token" required><input type="text" name="hashtags" placeholder="#reels #motivation"><button>Hinzufügen</button></form></div>

{% elif tab=='scripts' %}
<div class="card"><h2>📝 Skript-Liste{% if tn and tn!='*' %} für „{{tn}}“{% endif %}</h2>
<p class="mut">Die App sammelt die Storys aus deinen Quellen, schreibt dazu Skripte (Englisch + Deutsch) und lässt
jedes bewerten: Hook, Viralität, Sinn, Kanalziele. <b>Produziert werden nur freigegebene Skripte</b>, die besten zuerst.
Das spart Rechenzeit und Bild-Kontingent. Automatische Freigabe ab einer Note stellst du unter Quellen → 🎯 Kanalziele ein.</p></div>
<div class="card" id="stories"><h2>🎬 Story-Vorschläge von Claude (3D-Szenen mit Higgsfield)</h2>
<p class="mut">Claude recherchiert wahre Geschichten und schlägt sie hier mit Skript, Szenenplan, Quellen und Credit-Schätzung vor.
<b>Deine Freigabe ist zugleich das OK für die angezeigten Higgsfield-Credits.</b> Claude produziert dann den Short und legt ihn
unter <a href="/?tab=clips">Vorschläge</a> ab – dort gibst du ihn frei oder trägst Änderungswünsche ein.
Diese Woche: <b>{{stories.budget.week_used}}/{{stories.budget.week_max}}</b> Story-Shorts · höchstens {{stories.budget.credit_max|int}} Credits je Video
(+{{stories.budget.revise_credit_max|int}} für Änderungen).<br>
🎞 Clip-Bibliothek (wird wiederverwendet, spart Credits): {{stories.lib.video}} Szenen · {{stories.lib.music}} Musikstücke · {{stories.lib.sfx}} Effekte.</p>
{% for s in stories.rows %}<div id="st{{s.id}}" style="border-top:1px solid var(--line);padding:12px 0;margin-top:10px">
<div style="display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;align-items:start"><div style="flex:1 1 300px">
<span class="pill {{'ok' if s.status in ('ready','approved','producing') else 'warn' if s.status in ('failed','revise') else ''}}">{{s.status_txt}}</span>
<span class="mut" style="font-size:12px">ca. {{s.credits_est|int}} Credits{% if s.credits_used %} · verbraucht {{'%.0f'|format(s.credits_used)}}{% endif %}{% if s.revisions %} · {{s.revisions}}× überarbeitet{% endif %}</span>
<div style="margin-top:6px"><b>{{s.title}}</b>{% if s.hook %}<br><span class="mut">Hook: „{{s.hook}}“</span>{% endif %}</div>
{% if s.why %}<div class="mut" style="font-size:13px;margin-top:4px">💬 {{s.why}}</div>{% endif %}
<div class="mut" style="font-size:12px;margin-top:4px">#{{s.id}} · {{s.created}}{% if tn=='*' %} · {{s.topic}}{% endif %}{% if s.note %} · {{s.note}}{% endif %}{% if s.clip_id and s.status=='ready' %} · <a href="/?tab=clips#c{{s.clip_id}}">zum Video</a>{% endif %}</div>
{% if s.feedback %}<div class="mut" style="font-size:13px;margin-top:4px">✏️ Deine Wünsche: <i>{{s.feedback}}</i></div>{% endif %}
<details style="margin-top:6px" {{'open' if s.status=='proposed' and loop.first}}><summary>Skript ({{s.script|join(' ')|wordcount}} Wörter) & Szenen</summary>
<ol style="font-size:14px;margin:6px 0 0 18px;padding:0">{% for ln in s.script %}<li>{{ln}}{% if s.scenes[loop.index0] %}<br><span class="mut" style="font-size:12px">🎞 {{s.scenes[loop.index0].visual or s.scenes[loop.index0]}}</span>{% endif %}</li>{% endfor %}</ol>
{% if s.sources %}<p class="mut" style="font-size:12px;margin:6px 0 0">Quellen: {% for q in s.sources %}<a href="{{q.url}}" target="_blank" rel="noopener">{{q.title or q.url}}</a>{{' · ' if not loop.last}}{% endfor %}</p>{% endif %}
</details></div><div class="btns" style="margin:0">
{% if s.status in ('proposed','rejected') %}<form method="post" action="/story/{{s.id}}/approve" onsubmit="return confirm('Freigeben? Claude darf dafür bis zu {{s.credits_est|int}} Higgsfield-Credits verbrauchen.')"><button class="mini">✅ Freigeben (= {{s.credits_est|int}} Credits OK)</button></form>{% endif %}
{% if s.status=='failed' %}<form method="post" action="/story/{{s.id}}/approve" onsubmit="return confirm('Erneut versuchen{% if s.need %} und zusätzlich {{s.need|int}} Credits freigeben{% endif %}?')"><button class="mini">🔁 Erneut versuchen{% if s.need %} (+{{s.need|int}} Credits OK){% endif %}</button></form>{% endif %}
{% if s.status in ('proposed','approved','failed') %}<form method="post" action="/story/{{s.id}}/reject"><button class="mini sec">✗ Ablehnen</button></form>{% endif %}
</div></div></div>{% else %}<p class="mut">Noch keine Story-Vorschläge. Claude legt sie hier ab (Skill <code>story-short</code>).</p>{% endfor %}</div>

{% for key, label, open_ in [('approved','✅ Freigegeben – wird beim nächsten Lauf produziert',True),('pool','⏳ Wartet auf Freigabe',True),('rejected','✗ Abgelehnt',False),('done','📦 Erledigt / verfallen',False)] %}
<div class="card"><details {{'open' if open_ and scripts[key]}}><summary><b style="font-size:16px;color:var(--fg)">{{label}} ({{scripts[key]|length}})</b></summary>
{% for s in scripts[key] %}<div id="s{{s.id}}" style="border-top:1px solid var(--line);padding:12px 0;margin-top:10px">
<div style="display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;align-items:start"><div style="flex:1 1 300px">
{% if s.review %}<span class="pill {{'ok' if s.review.total>=7 else 'warn' if s.review.total<6 else ''}}">🧪 {{s.review.total}}/10</span>
<span class="mut" style="font-size:12px">Hook {{s.review.hook|int}} · Viral {{s.review.virality|int}} · Sinn {{s.review.sense|int}} · Ziele {{s.review.goal_fit|int}}{% if s.review.by=='claude' %} · geprüft von Claude{% endif %}</span>{% else %}<span class="pill">ohne Bewertung</span>{% endif %}
{% if s.heat is not none %} <span class="pill">🔥 {{s.heat}}</span>{% endif %}
<div style="margin-top:6px"><b>{{s.title}}</b>{% if s.hook %}<br><span class="mut">Hook: „{{s.hook}}“</span>{% endif %}</div>
{% if s.review and s.review.verdict %}<div class="mut" style="font-size:13px;margin-top:4px">💬 {{s.review.verdict}}</div>{% endif %}
{% if s.review and s.review.problems %}<ul class="mut" style="font-size:13px;margin:4px 0 0 18px;padding:0">{% for p_ in s.review.problems[:3] %}<li>{{p_}}</li>{% endfor %}</ul>{% endif %}
<div class="mut" style="font-size:12px;margin-top:4px">#{{s.id}} · {{s.created}} · Quelle: {% if s.url %}<a href="{{s.url}}" target="_blank">{{s.src or 'Link'}}</a>{% else %}{{s.src}}{% endif %}{% if tn=='*' %} · {{s.topic}}{% endif %}{% if s.note %} · {{s.note}}{% endif %}</div>
{% for lg, sc in s.scripts.items() %}<details style="margin-top:6px"><summary>{{'🇩🇪 Deutsch' if lg=='de' else '🇬🇧 Englisch'}}: {{sc.title}} ({{sc.script.split()|length}} Wörter, ca. {{(sc.script.split()|length/2.6)|round|int}} s)</summary>
<p style="white-space:pre-wrap;font-size:14px;margin:6px 0">{{sc.script}}</p></details>{% endfor %}
</div><div class="btns" style="margin:0">
{% if s.status in ('pool','rejected','expired','failed') %}<form method="post" action="/script/{{s.id}}/approve"><button class="mini">✅ Freigeben</button></form>{% endif %}
{% if s.status in ('pool','approved') %}<form method="post" action="/script/{{s.id}}/reject"><button class="mini sec">✗ Ablehnen</button></form>{% endif %}
{% if s.status=='approved' %}<form method="post" action="/script/{{s.id}}/pool"><button class="mini sec">Zurück in die Warteliste</button></form>{% endif %}
{% if s.status in ('pool','approved','failed') and s.scripts %}<form method="post" action="/script/{{s.id}}/produce"><button class="mini sec">🎬 Jetzt produzieren</button></form>{% endif %}
</div></div></div>{% else %}<p class="mut">Keine.</p>{% endfor %}</details></div>{% endfor %}

{% elif tab=='clips' %}
<div class="card"><div style="display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;align-items:start">
<div><h2>📥 Vorschläge{% if tn and tn!='*' %} für „{{tn}}“{% endif %} – warten auf deine Freigabe ({{groups.suggested|length}})</h2>
<p class="mut">{% if c.upload.require_approval %}Nur freigegebene Shorts werden gepostet – beim nächsten Lauf oder sofort mit „Jetzt posten“. Titel ist änderbar; passt der Inhalt nicht, einfach ablehnen.{% else %}Freigabe ist ausgeschaltet (Einstellungen → Posten): alle Shorts außer abgelehnten werden automatisch gepostet.{% endif %}</p></div>
{% if groups.suggested %}<form method="post" action="/clips/approve_all" onsubmit="return confirm('Alle {{groups.suggested|length}} Vorschläge freigeben?')"><button class="sec">Alle freigeben</button></form>{% endif %}</div>
{% for k in groups.suggested %}{% set ft0 = k.features|fromjson %}{% set upl = ft0.format=='upload' %}{% set anim = (k.src_license or '').startswith('Eigener Inhalt') or upl %}<form class="sugg" id="c{{k.id}}" method="post" action="/clip/{{k.id}}/review">
<video src="/clip/{{k.id}}?v={{k.path|mtime}}#t=1" controls preload="metadata"></video>
<div><label class="mut">{% if k.lang=='de' %}🇩🇪 Deutsch · {% elif k.lang=='en' %}🇬🇧 Englisch · {% endif %}Titel (für YouTube/Instagram)</label><input type="text" name="title" value="{{k.title}}" maxlength="95" onkeydown="if(event.key==='Enter')event.preventDefault()">
{% set ft = k.features|fromjson %}{% if ft.heat is defined %}<p style="margin:8px 0 0"><span class="pill {{'ok' if ft.heat>=60 else 'warn' if ft.heat>=30 else ''}}">🔥 Trend {{ft.heat}}/100</span>
<span class="mut" style="font-size:12px">{{ft.heat_why}}</span></p>{% endif %}
{% if ft.review is defined %}<p style="margin:6px 0 0"><span class="pill {{'ok' if ft.review.total>=7 else 'warn' if ft.review.total<6 else ''}}">🧪 Prüfung {{ft.review.total}}/10</span>
<span class="mut" style="font-size:12px">Hook {{ft.review.hook|int}} · Viral {{ft.review.virality|int}} · Sinn {{ft.review.sense|int}} · Ziele {{ft.review.goal_fit|int}}{% if ft.review.verdict %} – {{ft.review.verdict}}{% endif %}</span></p>{% endif %}
<p class="mut" style="margin:8px 0 4px">{% if tn=='*' %}<span class="pill">{{k.topic or '–'}}</span> {% endif %}⭐ Score {{'%.1f'|format(k.score)}} · {{'%.0f'|format(k.end-k.start)}} s{% if anim %}{% if k.src_title %} · Story: „{{k.src_title}}“{% endif %}{% else %} · aus „{{k.src_title}}“ ({{'%d:%02d'|format(k.start//60, k.start%60)}}){% endif %}</p>
{% if upl %}<label class="mut">Beschreibung (YouTube/Instagram)</label><textarea name="description" rows="6">{{ft0.description}}</textarea>
<p class="mut" style="margin:4px 0 0">{% if k.hashtags %}Hashtags: {{k.hashtags}} · {% endif %}{% if ft0.synthetic %}🤖 wird als „KI-/synthetischer Inhalt“ gekennzeichnet{% else %}ohne KI-Kennzeichnung{% endif %}</p>
{% if ft0.pinned_comment %}<p class="mut" style="margin:4px 0 0">📌 Nach dem Posten selbst als Kommentar anpinnen: <i>{{ft0.pinned_comment}}</i></p>{% endif %}
{% if ft0.story_id %}<details style="margin-top:6px"><summary>✏️ Änderungswünsche an Claude (neue Fassung)</summary>
<textarea name="feedback" rows="3" placeholder="z. B. Preis in Dollar, Hinweis weiter nach oben, Szene 3 passt nicht zum Roboter, Musik leiser …"></textarea>
<button formaction="/story/{{ft0.story_id}}/revise" class="mini sec" style="margin-top:6px">✏️ Neu bauen lassen</button>
<span class="mut" style="font-size:12px"> Schnitt-Änderungen kosten nichts, neue Szenen/Stimme etwas Credits (bis +{{c.stories.revise_credit_max|int}}).</span></details>{% endif %}
{% else %}<textarea readonly>{{k.text}}</textarea>{% endif %}
{% if not anim %}<details class="edit" {{'open' if loop.first}}><summary>✂ Bearbeiten: Anfang, Ende, Hook-Text</summary>
{% if k.src_path|exists %}
<label class="mut">Hook-Text (groß oben in den ersten Sekunden, leer = keiner · Emojis erscheinen im Video nicht)</label>
<input type="text" name="hook" value="{{k.hook or ''}}" maxlength="80" placeholder="z. B. Der Fehler, den alle machen" onkeydown="if(event.key==='Enter')event.preventDefault()">
<div class="trim"><div><label class="mut">Anfang (s)</label><div class="step"><button type="button" class="mini sec" onclick="nudge(this,-1)">−1</button>
<input type="number" name="start" value="{{'%.1f'|format(k.start)}}" step="any" min="0" inputmode="decimal"><button type="button" class="mini sec" onclick="nudge(this,1)">+1</button></div></div>
<div><label class="mut">Ende (s)</label><div class="step"><button type="button" class="mini sec" onclick="nudge(this,-1)">−1</button>
<input type="number" name="end" value="{{'%.1f'|format(k.end)}}" step="any" min="0" inputmode="decimal"><button type="button" class="mini sec" onclick="nudge(this,1)">+1</button></div></div>
<div><label class="mut">Länge</label><div class="len">{{'%.0f'|format(k.end-k.start)}} s</div></div></div>
<p class="mut" style="margin:6px 0 0">Zeiten beziehen sich aufs Originalvideo. Änderungen werden beim Freigeben automatisch übernommen – oder vorher mit „Neu schneiden“ ansehen.</p>
<button name="action" value="recut" class="mini sec" style="margin-top:8px">✂ Neu schneiden & ansehen</button>
{% else %}<p class="mut">Das Originalvideo wurde schon aufgeräumt – Anfang/Ende lassen sich nicht mehr ändern.</p>{% endif %}
</details>{% endif %}
<div class="btns"><button name="action" value="approve" class="okb">✓ Freigeben</button>
<button name="action" value="post" class="okb" title="An alle aktiven Konten">🚀 Freigeben & jetzt posten</button>
<button name="action" value="save" class="sec">Titel speichern</button>
<button name="action" value="reject" class="sec">✗ Ablehnen</button>
<a href="/clip/{{k.id}}?dl=1" class="dl">⬇ Herunterladen</a></div></div></form>
{% else %}<p class="mut">Keine offenen Vorschläge. Neue entstehen bei jedem Lauf aus den freigegebenen <a href="/?tab=scripts">Skripten</a>.</p>{% endfor %}</div>

<div class="card"><details {{'open' if not groups.suggested}}><summary><b style="font-size:16px;color:var(--fg)">⬆ Fertiges Video hochladen</b></summary>
<p class="mut">Ein schon fertig geschnittenes Video (z. B. ein Story-Short mit 3D-Szenen) als Vorschlag übernehmen. Danach wie
gewohnt prüfen, freigeben und posten – es wird nichts sofort veröffentlicht. Hochformat 9:16, höchstens 3 Minuten.</p>
<form method="post" action="/clips/upload_video" enctype="multipart/form-data" class="grid" style="grid-template-columns:1fr 1fr">
<label class="wide">Videodatei<input type="file" name="file" accept="video/mp4,video/quicktime,video/webm,.mp4,.mov,.m4v,.webm" required></label>
<label>Thema / Kanal<select name="topic" required>{% for t in c.topics %}<option value="{{t.name}}" {{'selected' if tn==t.name}}>{{t.name}}</option>{% endfor %}</select></label>
<label>Sprache<select name="lang"><option value="en">🇬🇧 Englisch</option><option value="de">🇩🇪 Deutsch</option></select></label>
<label class="wide">Titel<input type="text" name="title" maxlength="95" required placeholder="z. B. They Cut This Robot Open to Prove It Wasn't Human 🤖"></label>
<label class="wide">Beschreibung<textarea name="description" rows="6" placeholder="Worum geht es, Quellen, Hinweis „AI-animated“ …"></textarea></label>
<label class="wide">Hashtags<input type="text" name="hashtags" placeholder="#robot #ai #humanoid #shorts"></label>
<label class="wide">Kommentar zum Anpinnen (optional – postest du nach dem Hochladen selbst)<input type="text" name="pinned" placeholder="🎥 Real footage: https://…"></label>
<label class="wide"><input type="checkbox" name="synthetic" checked> Enthält realistische KI-Bilder → bei YouTube als „veränderte/synthetische Inhalte“ kennzeichnen</label>
<div class="wide"><button>⬆ Hochladen & als Vorschlag übernehmen</button></div></form></details></div>

{% for key,label,undo in [('approved','✅ Freigegeben – wird beim nächsten Lauf gepostet',true),('posted','📤 Gepostet',false),('rejected','🗑 Abgelehnt',true)] %}
{% if groups[key] %}<div class="card"><details {{'open' if key=='approved'}}><summary><b style="font-size:16px;color:var(--fg)">{{label}} ({{groups[key]|length}})</b></summary><div class="grid" style="margin-top:12px">
{% for k in groups[key] %}<div>{% if k.path|exists %}<video src="/clip/{{k.id}}?v={{k.path|mtime}}#t=1" controls preload="metadata"></video>{% else %}<div class="gone">🧹 Datei aufgeräumt</div>{% endif %}<b style="font-size:14px">{% if k.lang=='de' %}🇩🇪 {% elif k.lang=='en' %}🇬🇧 {% endif %}{{k.title}}</b>
<div class="mut">Score {{'%.1f'|format(k.score)}} · {{'%.0f'|format(k.end-k.start)}} s{% if k.posted %}<br>✓ {{k.posted}}{% endif %}</div>
<div class="btns">{% if undo %}<form method="post" action="/clip/{{k.id}}/review"><button name="action" value="undo" class="mini sec">↩ Zurück zu Vorschlägen</button></form>{% endif %}
{% if key=='approved' %}<form method="post" action="/clip/{{k.id}}/review"><button name="action" value="post" class="mini okb">🚀 Jetzt posten</button></form>{% endif %}
{% if key=='rejected' %}<form method="post" action="/clip/{{k.id}}/delete"><button class="mini sec">Datei löschen</button></form>{% endif %}
{% if k.path|exists %}<a href="/clip/{{k.id}}?dl=1" class="dl mini">⬇</a>{% endif %}</div></div>{% endfor %}
</div></details></div>{% endif %}{% endfor %}

{% elif tab=='stats' %}
<div class="card" id="niches"><div style="display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;align-items:start">
<div><h2>🧭 Nischen-Finder: Welche Themen gehen gerade viral?</h2>
<p class="mut">Wertet die meistgesehenen Shorts der letzten 30 Tage zu 30 Themen aus – vor allem, ob <b>kleine und neue Kanäle</b> dort Millionen Aufrufe holen.
Dann belohnt YouTube das Format und nicht die Bekanntheit, und ein neuer Kanal hat echte Chancen. Kostet ca. 3.100 von 10.000 YouTube-Einheiten des Tages – kostenlos, aber nur gelegentlich starten.</p></div>
<form method="post" action="/niches/run" onsubmit="return confirm('Nischen-Finder starten? Braucht ca. 3.100 YouTube-Einheiten (ein Drittel des Tages) und dauert einige Minuten.')"><button {{'disabled' if job}}>🧭 {{'Neu auswerten' if niche else 'Nischen-Finder starten'}}</button></form></div>
{% if niche %}<p class="mut">Stand {{niche.when}} · Punktzahl = Reichweite (30) + Durchbrüche kleiner Kanäle (30) + neue Kanäle (15) + wenig Konkurrenz-Dominanz (10) + für die App machbar (15) − Kinderinhalte (bis 25)</p>
<div style="overflow-x:auto"><table style="width:100%;border-collapse:collapse;font-size:14px">
<tr class="mut" style="text-align:left"><th>Pkt</th><th>Thema</th><th>Median-Aufrufe</th><th title="Anteil der Treffer ab 300.000 Aufrufen von Kanälen unter 20.000 Abos">Kleine Kanäle</th><th title="Treffer von Kanälen jünger als 1 Jahr">Neue Kanäle</th><th>Kinder</th><th>Machbar</th><th>Ø Länge</th></tr>
{% for r in niche.rows %}<tr style="border-top:1px solid #1d3a6b"><td><b>{{r.score}}</b></td><td>{{r.name}}{% if r.note %}<br><span class="mut" style="font-size:12px">{{r.note}}</span>{% endif %}</td>
<td>{{'{:,}'.format(r.median_views or 0).replace(',', '.')}}</td><td>{{(100*(r.small_share or 0))|round|int}} % <span class="mut">({{r.small_hits or 0}})</span></td><td>{{(100*(r.new_share or 0))|round|int}} %</td>
<td>{{(100*(r.kids_share or 0))|round|int}} %</td><td>{{ {'voll':'✅','teilweise':'🟡','nein':'❌'}[r.feasible] }}</td><td>{{r.median_seconds or '–'}} s</td></tr>{% endfor %}</table></div>
{% for r in niche.rows if r.ai %}<details style="margin-top:10px" {{'open' if loop.first}}><summary><b>{{loop.index}}. {{r.name}}</b> <span class="pill">{{r.score}} Pkt</span>{% if r.ai.effort %} <span class="pill">Aufwand: {{r.ai.effort}}</span>{% endif %}</summary>
<p style="margin:6px 0"><b>Format:</b> {{r.ai.format_de}}<br><b>Warum viral:</b> {{r.ai.why_de}}<br><b>Unsere Idee:</b> {{r.ai.our_idea_de}}</p>
{% if r.ai.series_de %}<ul class="mut" style="margin:4px 0 6px 18px;padding:0">{% for x in r.ai.series_de %}<li>{{x}}</li>{% endfor %}</ul>{% endif %}
<div class="mut" style="font-size:13px">Beispiele: {% for e in r.examples[:4] %}<a href="{{e.url}}" target="_blank" rel="noopener">{{e.title[:60]}}</a> ({{'{:,}'.format(e.views).replace(',', '.')}} Aufrufe · {% if e.subs is not none %}{{'{:,}'.format(e.subs).replace(',', '.')}} Abos{% else %}Abos verborgen{% endif %}){{' · ' if not loop.last}}{% endfor %}</div></details>{% endfor %}
{% endif %}</div>
{% for bv in bench %}{% set b = bv.b %}<div class="card" id="bench"><div style="display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;align-items:start">
<div><h2>🏆 Was machen die besten Shorts der Nische?{% if bench|length > 1 %} – {{bv.topic}}{% endif %}</h2>
<p class="mut">Die App holt jede Woche die meistgesehenen Shorts der letzten 30 Tage zu deinen Suchbegriffen (nur Titel, Beschreibung und Zahlen über die
offizielle YouTube-Schnittstelle), vergleicht sie mit deinen Shorts und leitet Regeln ab. Diese Regeln bekommen die Skript-KI und die Prüfinstanz mit.</p></div>
<form method="post" action="/benchmark/{{bv.topic|urlencode}}/run"><button {{'disabled' if job}}>🔎 {{'Neu analysieren' if b else 'Jetzt analysieren'}}</button></form></div>
<form method="post" action="/benchmark/{{bv.topic|urlencode}}/use" style="margin:4px 0 10px"><label><input type="checkbox" name="use" value="1" {{'checked' if bv.use}} onchange="this.form.submit()">
Erkenntnisse beim Skripten und Prüfen verwenden</label></form>
{% if b %}{% set f = b.features %}{% set l = b.lessons %}
<p class="mut">Stand {{b.when}}{% if b.age_days >= 7 %} – wird beim nächsten Lauf erneuert{% endif %} · {{f.n}} Top-Shorts ausgewertet · ca. 300 von 10.000 YouTube-Einheiten</p>
{% if l.summary_de %}<div class="msg">💡 {{l.summary_de}}</div>{% endif %}
<div class="kv" style="margin:10px 0">
<div><span class="mut">Ø Länge Top-Shorts</span><b>{{f.median_seconds}} s</b></div>
<div><span class="mut">Ideal laut KI</span><b>{{l.ideal_seconds}} s</b></div>
<div><span class="mut">Titel mit Zahl</span><b>{{f.title_number}} %</b></div>
<div><span class="mut">Titel als Frage</span><b>{{f.title_question}} %</b></div>
<div><span class="mut">Titel mit Emoji</span><b>{{f.title_emoji}} %</b></div>
<div><span class="mut">Wörter im Titel</span><b>{{f.title_words}}</b></div>
<div><span class="mut">Likes je Aufruf</span><b>{{f.median_like_rate}} %</b></div></div>
<p class="mut" style="margin:0 0 10px">Häufige Hashtags: {{f.top_hashtags|join(' ') or '–'}} · Beste Upload-Stunden (Server-Zeit): {{f.top_hours|map('string')|join(', ')}} Uhr ·
Deine Länge jetzt: ca. {{(c.animated.words/2.6)|round|int}} s ({{c.animated.words}} Wörter)</p>
<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:14px">
<div><b>👍 Das machen sie gut</b><ul class="mut" style="margin:6px 0 0 18px;padding:0">{% for x in l.strengths %}<li>{{x}}</li>{% endfor %}</ul></div>
<div><b>✅ Übernehmen wir (geht an die Skript-KI)</b><ul style="margin:6px 0 0 18px;padding:0;font-size:14px">{% for x in (b.claude.rules if b.claude else []) %}<li>{{x}} <span class="pill">Claude</span></li>{% endfor %}{% for x in l.rules %}<li>{{x}}</li>{% endfor %}</ul></div>
<div><b>🏷 Titel-Formeln</b><ul class="mut" style="margin:6px 0 0 18px;padding:0">{% for x in l.title_formulas %}<li>{{x}}</li>{% endfor %}</ul>
<b>🎬 Beispiel-Einstiege</b><ul class="mut" style="margin:6px 0 0 18px;padding:0">{% for x in l.hook_examples %}<li>„{{x}}“</li>{% endfor %}</ul></div>
<div><b>🚫 Vermeiden</b><ul class="mut" style="margin:6px 0 0 18px;padding:0">{% for x in l.avoid %}<li>{{x}}</li>{% endfor %}</ul></div></div>
<details style="margin-top:12px"><summary>Die Top-Shorts ansehen ({{b.top|length}})</summary><table style="margin-top:8px">
{% for x in b.top[:15] %}<tr><td><a href="{{x.url}}" target="_blank">{{x.title}}</a><br><span class="mut">{{x.channel}} · {{'🇩🇪' if x.lang=='de' else '🇬🇧'}} · {{x.seconds}} s</span></td>
<td align=right style="white-space:nowrap"><b>{{"{:,}".format(x.views).replace(",",".")}}</b><br><span class="mut">{{x.views_h|round|int}}/h · ♥ {{x.like_rate}} %</span></td></tr>{% endfor %}</table></details>
{% if b.own %}<details style="margin-top:6px"><summary>Zum Vergleich: deine Shorts</summary><table style="margin-top:8px">
{% for x in b.own %}<tr><td>{{x.title}}</td><td align=right class="mut" style="white-space:nowrap">{{x.views}} Aufrufe · {{x.perf}}/h · {{x.seconds}} s</td></tr>{% endfor %}</table></details>{% endif %}
{% else %}<p class="mut">Noch keine Analyse – oben „Jetzt analysieren“ tippen (braucht ein verbundenes YouTube-Konto und die lokale KI, dauert 1–3 Minuten).</p>{% endif %}
</div>{% endfor %}
<div class="card"><h2>Was läuft gut?{% if tn and tn!='*' %} – {{tn}}{% endif %}</h2><p class="mut">Aktualisieren: Start → ③ Statistiken holen (läuft auch automatisch mit dem Zeitplan).</p><pre>{{report}}</pre></div>

{% elif tab=='avatar' %}
{{ scopebar('avatar') }}{% if not scope_t or scope_has %}
{% if c.animated.visual_mode in ('ai','stock') %}<div class="msg" style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
<span>⚠️ Der <b>Studio-Look ist aus</b> (Einstellung „Bilder“) – der Moderator erscheint deshalb nicht in den Shorts.</span>
<form method="post" action="/avatar/studio_on"><button class="mini">🤖 Studio einschalten</button></form></div>{% endif %}
<div class="card" id="hosts"><h2>🤖 Deine Moderatoren</h2>
<div class="grid" style="grid-template-columns:repeat(2,1fr);gap:14px">
{% for slot, ok, img, nm in [(1, av.current, 'avatar_source.png', c.animated.host1_name or 'Nova'), (2, av.has2, 'avatar2_source.png', c.animated.host2_name or 'Max')] %}
<div><b>Moderator {{slot}}</b> <span class="mut">„{{nm}}“</span>
{% if ok %}{% set mi = av.mouth[slot] %}
<div class="mouthpick" data-slot="{{slot}}" style="position:relative;margin-top:6px;cursor:crosshair" onclick="pickMouth(event,this)">
<img src="/studio/img/{{img}}?{{av.v}}" style="width:100%;display:block;border-radius:12px;background:#0b1e3f">
{% if mi and mi.m and mi.mode!='glow' %}<span style="position:absolute;left:{{(mi.m.x*100)|round(1)}}%;top:{{(mi.m.y*100)|round(1)}}%;width:{{(mi.m.w*100)|round(1)}}%;height:10px;transform:translate(-50%,-50%);border:3px solid #ff2d55;border-radius:50%;box-shadow:0 0 8px #ff2d55;pointer-events:none"></span>{% endif %}</div>
<form method="post" action="/avatar/mouth/{{slot}}" style="margin-top:6px">
<select name="speak" onchange="this.form.submit()" style="width:100%">
<option value="auto" {{'selected' if mi.mode=='auto'}}>🤖 Automatisch (KI-Lippen bei Gesicht)</option>
<option value="lipsync" {{'selected' if mi.mode=='lipsync'}}>🗣 KI-Lippensynchron</option>
<option value="glow" {{'selected' if mi.mode=='glow'}}>💡 Visier leuchtet</option></select>
{% if mi.mode!='glow' %}<p class="mut" style="margin:6px 0">{% if mi.m %}👄 Mund {{'markiert' if mi.manual else 'automatisch erkannt'}} (roter Kreis). Falsch? Auf die Mundmitte im Bild tippen.{% if mi.mode in ('auto','lipsync') %} Die KI bewegt Lippen und Kinn passend zur Stimme – die Mundbreite bestimmt den Gesichtsausschnitt (≈ 40 % der Gesichtsbreite).{% endif %}{% else %}Kein Gesicht erkannt – auf die Mundmitte im Bild tippen oder „Visier leuchtet“ wählen.{% endif %}</p>
{% if mi.m %}<label class="mut">Mundbreite <input type="range" name="w" min="0.03" max="0.35" step="0.005" value="{{mi.m.w}}" onchange="this.form.submit()" style="width:100%"></label>{% endif %}
{% if mi.manual %}<button name="reset" value="1" class="mini sec">Automatisch erkennen</button>{% endif %}{% endif %}</form>
<div style="margin-top:8px;padding:8px;border:1px solid #1d3a6b;border-radius:10px"><b>🎬 Gestik & Mimik</b> <span class="mut">({{av.motion[slot]|length}} Clips)</span>
{% if av.motion[slot] %}<div style="display:flex;flex-wrap:wrap;gap:6px;margin:6px 0">{% for n in av.motion[slot] %}<div style="width:31%;position:relative">
<video src="/studio/img/motion/host{{slot}}/{{n}}" poster="/studio/img/motion/host{{slot}}/{{n[:-4]}}.jpg" muted loop playsinline preload="none" onclick="this.paused?this.play():this.pause()" style="width:100%;border-radius:8px;display:block"></video>
<form method="post" action="/avatar/motion/{{slot}}/delete/{{n}}" onsubmit="return confirm('Clip entfernen?')" style="position:absolute;top:2px;right:2px"><button class="mini sec" style="padding:2px 6px">🗑</button></form></div>{% endfor %}</div>
{% else %}<p class="mut" style="margin:6px 0">Noch keine Clips – der Moderator ist ein Standbild (nur Lippen bewegen sich).</p>{% endif %}
<form method="post" action="/avatar/motion/{{slot}}" enctype="multipart/form-data"><input type="file" name="file" accept="video/*" multiple onchange="this.form.submit()"></form>
<details class="mut" style="margin-top:4px"><summary>So erstellst du die Clips</summary>
<ol style="padding-left:18px;margin:4px 0"><li><a href="/avatar/motion/{{slot}}/start.png">⬇ Startbild laden</a> (Moderator im Studio, 9:16)</li>
<li>In Higgsfield (oder Kling, Runway …) „Bild zu Video“ wählen, Startbild hochladen, 5–10 s, 9:16, Prompt:<br><code style="user-select:all">{{av.motion_prompt}}</code></li>
<li>3–5 Clips erzeugen (alle aus demselben Startbild!) und hier hochladen.</li></ol>
Die App spielt die Clips abwechselnd vor- und rückwärts und legt die KI-Lippen passend zur Stimme darauf.</details></div>
{% if not av.locked %}<form method="post" action="/avatar/remove/{{slot}}" onsubmit="return confirm('Moderator {{slot}} entfernen?')"><button class="mini sec">Entfernen</button></form>{% endif %}
{% else %}<div class="gone" style="aspect-ratio:1;margin-top:6px">{{'noch keiner' if slot==1 else 'optional'}}</div>{% endif %}</div>{% endfor %}</div>
<div class="btns" style="margin-top:10px"><form method="post" action="/avatar/lock"><button class="{{'sec' if av.locked else ''}}">{{'🔓 Entsperren' if av.locked else '🔒 Fixieren'}}</button></form>
{% if av.current %}<a class="dl" href="/avatar/download/original">⬇ Original 1</a><a class="dl" href="/avatar/download/profile">⬇ Profilbild</a>{% endif %}</div>
<p class="mut">{% if av.locked %}🔒 Fixiert – beide werden in jedem Short unverändert verwendet.{% else %}🔓 Nicht fixiert.{% endif %}</p>
<form method="post" action="/avatar/hosts" class="sgrid" style="margin-top:8px">
<label>Wer moderiert?<br><select name="host_mode">
<option value="single" {{'selected' if (c.animated.host_mode or 'single')=='single'}}>Nur Moderator 1</option>
<option value="alternate" {{'selected' if c.animated.host_mode=='alternate'}}>Abwechselnd pro Short</option>
<option value="duo" {{'selected' if c.animated.host_mode=='duo'}}>👩‍🚀👨‍🚀 Duo: beide im Dialog</option></select></label>
<label>Name Moderator 1<br><input type="text" name="host1_name" value="{{c.animated.host1_name or 'Nova'}}" maxlength="20"></label>
<label>Stimme Moderator 1<br><select name="voice">{% for v,l in av.voices.items() if not v.startswith('cb:') %}<option value="{{v}}" {{'selected' if c.animated.voice==v}}>{{l}}</option>{% endfor %}</select></label>
<label>Name Moderator 2<br><input type="text" name="host2_name" value="{{c.animated.host2_name or 'Max'}}" maxlength="20"></label>
<label>Stimme Moderator 2<br><select name="voice2">{% for v,l in av.voices.items() if not v.startswith('cb:') %}<option value="{{v}}" {{'selected' if (c.animated.voice2 or 'kokoro:am_michael')==v}}>{{l}}</option>{% endfor %}</select></label>
<label>🇩🇪 Deutsche Stimme Moderator 1<br><select name="voice_de">{% for v,l in av.voices.items() if v.startswith('de_') or v.startswith('cb:') %}<option value="{{v}}" {{'selected' if (c.animated.voice_de or 'de_DE-kerstin-low')==v}}>{{l}}</option>{% endfor %}</select></label>
<label>🇩🇪 Deutsche Stimme Moderator 2<br><select name="voice2_de">{% for v,l in av.voices.items() if v.startswith('de_') or v.startswith('cb:') %}<option value="{{v}}" {{'selected' if (c.animated.voice2_de or 'de_DE-thorsten-high')==v}}>{{l}}</option>{% endfor %}</select></label>
<div class="wide"><button>Speichern</button> <button formaction="/voice/sample" class="sec" {{'disabled' if job}} title="Hörprobe mit der englischen Stimme von Moderator 1">🔊 Hörprobe 🇬🇧</button>
<button formaction="/voice/sample?lang=de" class="sec" {{'disabled' if job}} title="Hörprobe mit der deutschen Stimme von Moderator 1">🔊 Hörprobe 🇩🇪</button></div></form>
{% if sample %}<audio src="/studio/img/voice_sample.wav?{{sample}}" controls style="width:100%;margin-top:8px"></audio>{% endif %}
<p class="mut">Duo und „abwechselnd“ brauchen beide Moderatoren und das YouTuber-Layout (Einstellungen → Shorts → Layout).
Die Namen nutzt die KI im Dialog. Die ★-Stimmen (Kokoro) klingen am natürlichsten.</p></div>

<div class="card" id="robot3d"><h2>🤖 3D-Moderator (Blender)</h2>
<p class="mut">Ein eigener 3D-Roboter mit LED-Gesicht – einmal in Kinoqualität gerendert, danach in jedem Short wiederverwendet.
Der LED-Mund bewegt sich passend zur Stimme, Kopf und Körper bewegen sich natürlich. Kostet nichts und macht die tägliche Produktion nicht langsamer.</p>
{% if not av.r3d[1].blender %}<form method="post" action="/robot3d/install"><button {{'disabled' if job}}>📦 Blender installieren</button></form>
<p class="mut">Einmalig, ca. 300 MB. Klappt die automatische Installation nicht, steht im Protokoll der Befehl fürs Server-Terminal.</p>
{% else %}<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px">{% for sl in [1,2] %}{% set r = av.r3d[sl] %}<div>
<b>Moderator {{sl}}</b> {% if r.active %}<span class="pill ok">in Verwendung</span>{% elif r.ready %}<span class="pill">fertig gerendert</span>{% endif %}
{% if r.preview or r.ready %}<img src="/studio/img/robot3d_{{sl}}/{{'frame0.png' if r.ready else 'preview.jpg'}}?{{av.v}}" style="width:100%;display:block;border-radius:12px;margin-top:6px">{% endif %}
<form method="post" action="/robot3d/{{sl}}" class="sgrid" style="margin-top:6px">
<label>LED-Farbe <select name="led">{% for o in av.r3d_opts.led %}<option {{'selected' if r.look.led==o}}>{{o}}</option>{% endfor %}</select></label>
<label>Gehäuse <select name="body">{% for o in av.r3d_opts.body %}<option {{'selected' if r.look.body==o}}>{{o}}</option>{% endfor %}</select></label>
<label class="wide">Qualität <select name="quality">{% for o in av.r3d_opts.quality %}<option {{'selected' if r.look.quality==o}}>{{o}}</option>{% endfor %}</select></label>
<div class="btns wide"><button name="act" value="preview" class="mini sec" {{'disabled' if job}}>👁 Vorschau (≈ 30 s)</button>
{% if r.running %}<button name="act" value="stop" class="mini sec">⏹ Anhalten</button>
{% else %}<button name="act" value="bake" class="mini" onclick="return confirm('In voller Qualität rendern? Läuft im Hintergrund, je nach Server mehrere Stunden (am besten über Nacht).')">🎬 {{'Fortsetzen' if r.done and not r.ready else ('Neu rendern' if r.ready else 'In voller Qualität rendern')}}</button>{% endif %}
{% if r.ready and not r.active %}<button name="act" value="use" class="mini">✅ In Shorts verwenden</button>{% endif %}
{% if r.active %}<button name="act" value="off" class="mini sec">Nicht mehr verwenden</button>{% endif %}</div></form>
{% if r.running or (r.done and not r.ready) %}<p class="mut">🎞 {{r.done}} / {{r.total}} Bilder{% if r.running %} – läuft …{% else %} – angehalten{% endif %}</p>{% endif %}
{% if r.log %}<pre class="mut" style="white-space:pre-wrap;font-size:12px;margin:4px 0">{{ r.log|join('\n') }}</pre>{% endif %}
{% if r.ready and r.baked_look and r.baked_look != r.look %}<p class="mut">⚠ Farben geändert – „Neu rendern“, damit sie im Short erscheinen.</p>{% endif %}
</div>{% endfor %}</div>
<p class="mut" style="margin-top:8px">Ablauf: Farben wählen → <b>👁 Vorschau</b> → <b>🎬 In voller Qualität rendern</b> (über Nacht) → <b>✅ In Shorts verwenden</b>.
Das Rendern läuft mit niedriger Priorität neben der normalen Produktion und macht nach einem Neustart automatisch weiter.</p>{% endif %}</div>

<div class="card" id="voices"><h2>🇩🇪 Natürliche deutsche Stimme (Chatterbox)</h2>
<p class="mut">Chatterbox (Resemble AI, frei nutzbar, MIT-Lizenz) spricht Deutsch viel natürlicher als Piper. Es läuft lokal auf deinem Server –
kein Konto, keine Kosten. Einmalig installieren: ca. 1–2 GB Programme + 3 GB Sprachmodell, 10–20 Min.
Danach braucht jeder deutsche Short etwas mehr Rechenzeit (gemessene Zeit siehst du hier). Jede Aufnahme enthält ein unhörbares Wasserzeichen.</p>
<p>{% if av.cb.installed %}<span class="pill ok">installiert</span>{% if av.cb.speed and av.cb.speed.factor %} <span class="mut">gemessen: ca. {{av.cb.speed.factor}} s Rechenzeit pro Sekunde Sprache
(≈ {{((av.cb.speed.factor*45)/60)|round(1)}} Min. für einen 45-s-Short)</span>{% endif %}{% else %}<span class="pill warn">noch nicht installiert</span>{% endif %}</p>
<form method="post" action="/chatterbox/install"><button {{'disabled' if job}} class="{{'mini sec' if av.cb.installed}}">{{'⬇ Neu installieren' if av.cb.installed else '⬇ Chatterbox installieren'}}</button></form>
<p class="mut" style="margin-top:10px">Nach der Installation stellt die App die deutschen Stimmen automatisch um: Moderator 1 → <b>Standardstimme</b> (weiblich),
Moderator 2 → <b>Thorsten-Klang</b> (männlich, aus der freien Thorsten-Stimme). Oben bei den Moderatoren änderbar, mit „🔊 Hörprobe 🇩🇪“ anhören.</p>
<h3 style="margin:14px 0 4px;font-size:15px">🎙 Eigene Stimmprobe (optional)</h3>
<p class="mut">Chatterbox kann jede Stimme aus 10–20 Sekunden Aufnahme nachsprechen: ruhig, deutlich, ohne Musik, am besten deutsch.
<b>Nur Stimmen, an denen du die Rechte hast</b> – z. B. deine eigene oder eine mit schriftlicher Erlaubnis. Keine Promis oder fremden YouTuber.</p>
<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:10px">{% for sl in [1,2] %}<div>
<b>Moderator {{sl}}</b> {% if av.probe[sl] %}<span class="pill ok">Stimmprobe da</span>{% endif %}
<form class="row" method="post" action="/avatar/voiceprobe/{{sl}}" enctype="multipart/form-data" style="margin-top:6px"><input type="file" name="file" accept="audio/*,video/*" required><button class="mini sec">Hochladen</button></form>
{% if av.probe[sl] %}<audio src="/studio/img/voice_probe{{sl}}.wav?{{av.v}}" controls style="width:100%;margin-top:6px"></audio>
<form method="post" action="/avatar/voiceprobe/{{sl}}"><input type="hidden" name="delete" value="1"><button class="mini sec">Entfernen</button></form>{% endif %}</div>{% endfor %}</div></div>

<div class="card" id="studio"><h2>🏙 Studio & Senderkennung</h2>
<p class="mut">Das Studio hinter dem Moderator. Mehrere Studio-Bilder = Kameraschnitte. KI-Vorschläge brauchen Cloudflare (Einstellungen → Zugänge).</p>
<div class="grid" style="grid-template-columns:repeat(auto-fill,minmax(150px,1fr))">
{% if studio.bgs %}{% for b in studio.bgs %}<div><b>Kamera {{loop.index}}</b><img src="/studio/img/backgrounds/{{b}}?{{studio.v}}" style="width:100%;border-radius:10px;margin-top:6px">
<form method="post" action="/studio/bg/delete/{{b|urlencode}}"><button class="mini sec">🗑</button></form></div>{% endfor %}
{% else %}<div><b>Studio (Standard)</b><img src="/studio/img/{{studio.bg}}?{{studio.v}}" style="width:100%;border-radius:10px;margin-top:6px"></div>{% endif %}
{% if studio.preview %}<div><b>Vorschau</b><video src="/studio/img/preview.mp4?{{studio.v}}" controls style="width:100%;aspect-ratio:9/16;background:#000;border-radius:10px;margin-top:6px"></video></div>{% endif %}
</div>
{% if studio.cands.background %}<p style="margin:14px 0 6px"><b>Studio-Vorschläge</b> – antippen zum Übernehmen:</p><div class="grid" style="grid-template-columns:repeat(4,1fr)">
{% for n in studio.cands.background %}<form method="post" action="/studio/pick/background/{{n}}"><button style="padding:0;border:0;background:none;width:100%">
<img src="/studio/img/background_candidates/{{n}}.jpg?{{studio.v}}" style="width:100%;border-radius:8px"></button></form>{% endfor %}</div>{% endif %}
<div class="btns" style="margin-top:12px">
<form method="post" action="/studio/generate/background"><button class="mini sec" {{'disabled' if job}}>🏙 4 Studio-Vorschläge</button></form>
<form method="post" action="/studio/preview"><button class="mini sec" {{'disabled' if job}}>▶ Vorschau-Video</button></form></div>
<form class="row" method="post" action="/studio/upload/background" enctype="multipart/form-data" style="margin-top:6px"><input type="file" name="file" accept="image/*" multiple><button class="mini sec">Studio-Bilder hinzufügen</button></form>
<form class="row" method="post" action="/animated/settings" style="margin-top:10px"><input type="hidden" name="section" value="studio">
<input type="text" name="tag" value="{{c.animated.tag}}" placeholder="Senderkennung oben links, z. B. AI & ROBOTICS • NEWS"><button class="mini sec">Speichern</button></form></div>

<div class="card"><h2>✨ Neu erstellen</h2>
<p class="mut">Beschreibe das Aussehen (am besten auf Englisch) oder tippe eine Vorlage an – es werden 4 Vorschläge erzeugt
(Cloudflare nötig, siehe Einstellungen). Alle Vorschläge bleiben unten in der Galerie.</p>
<form method="post" action="/avatar/generate"><textarea name="look" rows="3" style="width:100%;padding:10px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--fg);font:inherit"
placeholder="z. B. sleek white and gold armor, glowing red visor, small antenna, friendly, slim design">{{c.animated.avatar_look}}</textarea>
<div class="btns"><button {{'disabled' if job}}>✨ 4 Vorschläge erzeugen</button><button formaction="/avatar/look" class="sec">Nur speichern</button></div></form>
<p class="mut" style="margin:12px 0 6px">Vorlagen:</p><div class="btns" style="margin-top:0">
{% for name in av.presets %}<form method="post" action="/avatar/generate"><input type="hidden" name="preset" value="{{name}}"><button class="mini sec" {{'disabled' if job}}>{{name}}</button></form>{% endfor %}</div></div>

<div class="card"><h2>🎨 Mit einer anderen KI erstellen</h2>
<p class="mut">Kopiere diesen Text in ChatGPT, Gemini, Midjourney o. Ä., lade das Bild dort herunter und hier hoch.</p>
<textarea id="extp" readonly rows="4" style="width:100%;padding:10px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--fg);font:13px monospace">{{av.external}}</textarea>
<button type="button" class="mini sec" onclick="var t=document.getElementById('extp');t.select();try{document.execCommand('copy');this.textContent='✓ Kopiert'}catch(e){}">📋 Prompt kopieren</button>
<form class="row" method="post" action="/avatar/upload" enctype="multipart/form-data" style="margin-top:12px">
<input type="file" name="file" accept="image/*" required><select name="use"><option value="1">→ als Moderator 1</option><option value="2">→ als Moderator 2</option><option value="0">nur in die Galerie</option></select>
<button class="sec">Hochladen</button></form></div>

<div class="card"><h2>🖼 Galerie ({{av.gallery|length}})</h2>
{% if av.gallery %}<p class="mut">Mit „→ 1“ / „→ 2“ als Moderator 1 oder 2 festlegen{% if av.locked %} (erst entsperren){% endif %}.</p>
<div class="grid" style="grid-template-columns:repeat(auto-fill,minmax(140px,1fr))">
{% for g in av.gallery %}<div><img src="/studio/img/avatar_gallery/{{g|urlencode}}" loading="lazy" style="width:100%;aspect-ratio:1;object-fit:cover;border-radius:10px">
<div class="btns" style="margin-top:4px">{% for sl in [1,2] %}<form method="post" action="/avatar/set/{{g|urlencode}}?slot={{sl}}"><button class="mini" {{'disabled' if av.locked}}>→ {{sl}}</button></form>{% endfor %}
<a class="dl mini" href="/studio/img/avatar_gallery/{{g|urlencode}}" download>⬇</a>
<form method="post" action="/avatar/delete/{{g|urlencode}}"><button class="mini sec">🗑</button></form></div></div>{% endfor %}</div>
{% else %}<p class="mut">Noch leer.</p>{% endif %}</div>{% endif %}

{% elif tab=='settings' %}
<div class="card" id="routine"><h2>⏰ Tagesablauf</h2>
<p class="mut">Jeden Tag zur gleichen Zeit, in deutscher Zeit (jetzt {{rt_now}} Uhr): <b>① Themen suchen & Skripte schreiben</b>
(neue Storys aus deinen Quellen → bewertet in die <a href="/?tab=scripts">Skript-Liste</a>, dazu Statistiken und einmal pro Woche die
Vorbild-Analyse) → <b>② Shorts produzieren</b> (die besten Skripte, {{c.animated.per_run}} Story/Storys × Sprachen; dauert je nach Layout
ca. 20–60 Min. pro Short) → <b>📱 Push aufs Handy</b>, sobald sie fertig sind: ansehen und freigeben →
<b>③ Posten</b> zur festen Uhrzeit, je Konto ein Short.</p>
{% if not rt and c.schedule.enabled %}<div class="msg">Bisher: Komplettlauf um {{c.schedule.times|join(', ')}} (Server-Zeit). Mit „Speichern“ wird auf den Tagesablauf umgestellt.</div>{% endif %}
<form method="post" action="/settings" class="sgrid"><input type="hidden" name="section" value="routine">
<label class="wide"><input type="checkbox" name="enabled" {{'checked' if rt and rt.enabled}}> Tagesablauf aktiv</label>
<label>① Themen & Skripte um<br><input type="text" name="research" value="{{(rt.research if rt else ['06:00'])|join(', ')}}" placeholder="06:00">
<span class="mut" style="font-size:12px">mehrere möglich, z. B. 06:00, 14:00</span></label>
<label>② Shorts produzieren um<br><input type="text" name="produce" value="{{(rt.produce if rt else ['07:00'])|join(', ')}}" placeholder="07:00">
<span class="mut" style="font-size:12px">startet sonst, sobald ① fertig ist</span></label>
<label>③ Posten um<br><input type="text" name="post" value="{{(rt.post if rt else ['17:00'])|join(', ')}}" placeholder="17:00">
<span class="mut" style="font-size:12px">leer = sofort nach Freigabe</span></label>
<label class="wide"><input type="checkbox" name="take_pool" {{'checked' if not rt or rt.take_pool}}> Wenn kein Skript freigegeben ist: die am besten bewerteten aus der Liste nehmen
<span class="mut">(du siehst den fertigen Short trotzdem vor dem Posten)</span></label>
<div><br><button>Speichern</button></div></form>
<p class="mut" style="margin-top:8px">💡 Empfehlung: ① 06:00 · ② 07:00 · ③ 17:00 – dann sind die Shorts gegen 8–9 Uhr fertig, du gibst sie tagsüber frei,
und gepostet wird zur Hauptzeit (17 Uhr Deutschland = 11 Uhr US-Ostküste). Für die Push-Nachricht unten bei „📱 Handy“ ntfy einrichten.
Freigegebene Shorts kannst du jederzeit auch sofort mit „🚀 Jetzt posten“ veröffentlichen.</p></div>

<h2 style="margin:6px 0 10px">🎬 Aussehen & Länge der Shorts</h2>
{{ scopebar('settings') }}{% if not scope_t or scope_has %}
<div class="card" id="animated"><h2>🎬 Shorts{% if scope_t %} – „{{scope_t}}“{% endif %}</h2>
<p class="mut">Länge, Tempo und Aussehen deiner Shorts. Moderatoren, Stimmen und Studio stellst du im Reiter <a href="/?tab=avatar">„Avatar“</a> ein.</p>
<form method="post" action="/animated/settings" class="sgrid"><input type="hidden" name="section" value="animated">
<label>Wörter pro Short (≈ Länge)<br><input type="number" name="words" value="{{c.animated.words}}" min="60" max="200">
<span class="mut" style="font-size:12px">120 ≈ 45 Sekunden</span></label>
<label>Top-Storys pro Lauf & Thema<br><input type="number" name="per_run" value="{{c.animated.per_run}}" min="1" max="10">
<span class="mut" style="font-size:12px">je Sprache 1 Short</span></label>
<label>Sprechtempo (%)<br><input type="number" name="speed" value="{{(c.animated.speed*100)|round|int}}" min="80" max="130" step="5"></label>
<label>Schnitt-Tempo: neues Bild alle … s<br><input type="number" name="cut_seconds" value="{{c.animated.cut_seconds}}" min="1.2" max="8" step="0.1"></label>
<label>Layout<br><select name="layout">
<option value="youtuber" {{'selected' if (c.animated.layout or 'youtuber')=='youtuber'}}>🎥 YouTuber: Moderator groß + Zwischenbilder ★</option>
<option value="pip" {{'selected' if c.animated.layout=='pip'}}>⭕ Moderator klein im Kreis (rendert viel schneller)</option>
<option value="panel" {{'selected' if c.animated.layout=='panel'}}>🖥 Studio mit Bildschirm</option></select></label>
<label>Musik-Lautstärke (%)<br><input type="number" name="music_volume" value="{{(c.animated.music_volume*100)|round|int}}" min="2" max="50"></label>
<label class="wide"><input type="checkbox" name="cover" value="1" {{'checked' if c.animated.cover is not defined or c.animated.cover}}> 🎯 Eyecatcher-Startbild (großer Hook-Text in den ersten 2 s = Vorschaubild im Feed)</label>
<label class="wide"><input type="checkbox" name="lip_enhance" value="1" {{'checked' if c.animated.lip_enhance is not defined or c.animated.lip_enhance}}> ✨ Mund nachschärfen, wenn der Moderator groß zu sehen ist (schöner, kostet 1–4 s Rechenzeit pro Bild)</label>
<label class="wide"><input type="checkbox" name="expressive" value="1" {{'checked' if c.animated.expressive is not defined or c.animated.expressive}}> 🎭 Lebendige Stimme: Pausen, wechselnde Tonhöhe und Tempo pro Satz</label>
<div class="wide"><h2 style="margin-top:8px">🔥 Trend-Check</h2>
<p class="mut">Bewertet jede Idee vor dem Skripten (YouTube-Aufrufe/Stunde, Hacker News, andere News-Quellen, Wikipedia) und nimmt die heißesten zuerst.
Jede YouTube-Prüfung kostet 100 von 10.000 täglichen Einheiten (≈ 1/16 Upload).</p></div>
<label><br><input type="checkbox" name="trend_check" {{'checked' if c.animated.trend_check is not defined or c.animated.trend_check}}> Trend-Check aktiv</label>
<label>Mindest-Score (0 = nur sortieren)<br><input type="number" name="min_heat" value="{{c.animated.min_heat or 0}}" min="0" max="90"></label>
<label>YouTube-Prüfungen pro Lauf<br><input type="number" name="yt_trend_checks" value="{{c.animated.yt_trend_checks if c.animated.yt_trend_checks is defined else 3}}" min="0" max="10"></label>
<details class="wide"><summary>Erweitert: Bildquelle & KI-Modell</summary><div class="sgrid" style="margin-top:10px">
<label>Bilder<br><select name="visual_mode">
<option value="studio" {{'selected' if c.animated.visual_mode not in ('ai','stock')}}>🤖 Studio: Moderator + KI-Bilder + Logos ★</option>
<option value="ai" {{'selected' if c.animated.visual_mode=='ai'}}>🖼 Nur KI-Bilder, ohne Moderator</option>
<option value="stock" {{'selected' if c.animated.visual_mode=='stock'}}>🎞 Nur Stock-Videos (Pixabay/Pexels)</option></select></label>
<label>KI-Modell (Skripte)<br><select name="model">{% for m,l in [('qwen2.5:7b','qwen2.5:7b – gut (Standard)'),('llama3.1:8b','llama3.1:8b – gut'),('qwen2.5:3b','qwen2.5:3b – schneller, einfacher')] %}<option value="{{m}}" {{'selected' if c.animated.model==m}}>{{l}}</option>{% endfor %}</select></label>
<label class="wide"><input type="checkbox" name="mix_video" value="1" {{'checked' if c.animated.mix_video}}> Kurze Videoausschnitte (Pixabay) zwischen die KI-Bilder mischen</label>
<p class="mut wide" style="margin:0">Nach einem Modellwechsel unter „Wartung“ einmal „KI-Werkzeuge installieren“ tippen.</p></div></details>
<div><button>Speichern</button></div></form>
<h2 style="margin-top:16px">🎵 Hintergrundmusik</h2>
<p class="mut">Lizenzfreie Musik hochladen, z. B. aus der YouTube Audio Library (YouTube Studio → Audio-Mediathek, am einfachsten Titel ohne
„Namensnennung erforderlich“). Pro Short wird zufällig ein Stück leise untergelegt.</p>
<table>{% for m in music %}<tr><td>🎵 {{m}}</td><td align=right><form class="inline" method="post" action="/music/delete/{{m|urlencode}}"><button class="mini sec">Löschen</button></form></td></tr>{% else %}<tr><td class="mut">Noch keine Musik – Shorts laufen ohne.</td></tr>{% endfor %}</table>
<form class="row" method="post" action="/music/upload" enctype="multipart/form-data" style="margin-top:8px"><input type="file" name="files" accept="audio/*" multiple><button class="sec">Musik hochladen</button></form>
{% if scope_t %}<p class="mut" style="margin-top:6px">Lädst du hier Musik hoch, nutzt „{{scope_t}}“ nur noch seine eigene Musik; sonst die gemeinsame.</p>{% endif %}</div>{% endif %}
<h2 style="margin:18px 0 10px">⚙️ Weitere Einstellungen (für alle Themen)</h2>

<div class="card" id="post"><h2>📤 Posten & Zeitplan</h2>
<form method="post" action="/settings" class="sgrid"><input type="hidden" name="section" value="post">
<label class="wide"><input type="checkbox" name="require_approval" {{'checked' if c.upload.require_approval}}> Shorts erst nach meiner Freigabe posten (empfohlen)</label>
<label>Standard-Sichtbarkeit<br><select name="privacy">{% for p in ['public','unlisted','private'] %}<option {{'selected' if c.upload.privacy==p}}>{{p}}</option>{% endfor %}</select></label>
<label>Standard-Hashtags<br><input type="text" name="hashtags" value="{{c.upload.hashtags|join(' ')}}"></label>
<label>Uploads pro Lauf & Konto<br><input type="number" name="max_uploads_per_run" value="{{c.upload.max_uploads_per_run}}" min="1"></label>
<label>YouTube-Uploads pro Tag (max.)<br><input type="number" name="youtube_daily_limit" value="{{c.upload.youtube_daily_limit}}" min="0" max="50">
<span class="mut" style="font-size:12px">heute schon {{yt_today}}</span></label>
<label class="wide"><input type="checkbox" name="spread" {{'checked' if c.upload.spread}}> Verteilt posten: Freigegebenes sofort, dann je Konto Pause</label>
<label>Abstand je Konto (Stunden)<br><input type="number" name="gap_hours" value="{{c.upload.gap_hours}}" min="0.25" step="0.25"></label>
<label>Zeitfenster<br><input type="text" name="window" value="{{c.upload.window}}" placeholder="08:00-22:00"></label>
<div><br><button>Speichern</button></div></form>
<p class="mut" style="margin-top:8px">{% if rt and rt.enabled and rt.post %}Gepostet wird zu den festen Post-Zeiten im Tagesablauf (oben); „Verteilt posten“ ist dann aus.{% else %}„Verteilt posten“ gilt, solange im Tagesablauf keine Post-Zeit eingetragen ist.{% endif %}</p></div>

<div class="card" id="keys"><h2>🔑 Zugänge für Bilder</h2>
<p class="mut"><b>Cloudflare</b> liefert die KI-Bilder am zuverlässigsten (kostenlos): <a href="https://dash.cloudflare.com/sign-up" target="_blank">Konto anlegen</a> →
„Workers AI“ → „REST API“ → Account-ID kopieren und „Create a Workers AI API Token“. Ohne Cloudflare wird Pollinations versucht;
klappt beides nicht, nimmt die App Videos von <a href="https://pixabay.com/api/docs/" target="_blank">Pixabay</a> oder <a href="https://www.pexels.com/api/" target="_blank">Pexels</a>.</p>
<form method="post" action="/animated/settings" class="sgrid"><input type="hidden" name="section" value="keys">
<label>Cloudflare Account-ID {% if c.animated.cf_token %}<span class="pill ok">eingerichtet</span>{% endif %}<br><input type="text" name="cf_account" value="{{c.animated.cf_account or ''}}"></label>
<label>Cloudflare API-Token<br><input type="password" name="cf_token" placeholder="{{'leer lassen = behalten' if c.animated.cf_token else 'Token mit „Workers AI“-Recht'}}"></label>
<label>Pollinations-Token {% if c.animated.pollinations_token %}<span class="pill ok">gespeichert</span>{% endif %}<br><input type="password" name="pollinations_token" placeholder="{{'leer lassen = behalten' if c.animated.pollinations_token else 'optional, von auth.pollinations.ai'}}"></label>
<label>Pixabay-Schlüssel {% if c.animated.pixabay_key %}<span class="pill ok">gespeichert</span>{% endif %}<br><input type="password" name="pixabay_key" placeholder="{{'leer lassen = behalten' if c.animated.pixabay_key else 'optional'}}"></label>
<label>Pexels-Schlüssel {% if c.animated.pexels_key %}<span class="pill ok">gespeichert</span>{% endif %}<br><input type="password" name="pexels_key" placeholder="{{'leer lassen = behalten' if c.animated.pexels_key else 'optional'}}"></label>
<div><br><button>Speichern</button></div></form>
{% if c.animated.pexels_key or c.animated.pixabay_key %}<div class="btns">
{% for k, l in [('pixabay','Pixabay'),('pexels','Pexels')] if c.animated[k ~ '_key'] %}<form method="post" action="/animated/settings"><input type="hidden" name="section" value="keys"><input type="hidden" name="{{k}}_clear" value="1"><button class="mini sec">{{l}}-Schlüssel löschen</button></form>{% endfor %}</div>{% endif %}</div>

<div class="card" id="phone"><h2>📱 Handy</h2>
<p class="mut">Push bei neuen Shorts: kostenlose App <b>ntfy</b> (Android/iOS) installieren, hier einen geheimen Kanalnamen wählen und in ntfy denselben Namen abonnieren.</p>
<form method="post" action="/settings" class="sgrid"><input type="hidden" name="section" value="phone">
<label>ntfy-Kanal (geheim halten)<br><input type="text" name="ntfy_topic" value="{{c.notify.ntfy_topic}}" placeholder="z. B. shorts-{{range(100000,999999)|random}}"></label>
<label>Adresse der App fürs Handy<br><input type="text" name="app_url" value="{{c.notify.app_url}}" placeholder="http://100.x.x.x:{{port}}"></label>
<div><br><button>Speichern</button></div></form></div>

<div class="card" id="storage"><h2>🧹 Speicher</h2>
<p class="mut">Frei: {{disk.free_h}} von {{disk.total_h}} · Videos: {{disk.clips_h}}{% if clipmode %} · Originalvideos: {{disk.sources_h}}{% endif %}. Aufgeräumt wird jede Nacht um 3:30 Uhr; Statistiken bleiben immer erhalten.</p>
<div class="bar {{'full' if disk.used_pct>=90 else 'warn' if disk.used_pct>=75}}" style="margin-bottom:12px"><i style="width:{{disk.used_pct}}%"></i></div>
<form method="post" action="/settings" class="sgrid"><input type="hidden" name="section" value="storage">
<label>Gepostete Videos löschen nach (Tagen)<br><input type="number" name="posted_days" value="{{c.storage.posted_days}}" min="0"></label>
<label>Abgelehnte Videos löschen nach (Tagen)<br><input type="number" name="rejected_days" value="{{c.storage.rejected_days}}" min="0"></label>
{% if clipmode %}<label class="wide"><input type="checkbox" name="keep_sources" {{'checked' if c.storage.keep_sources}}> Originalvideos behalten, solange Vorschläge offen sind (zum Nachschneiden)</label>{% elif c.storage.keep_sources %}<input type="hidden" name="keep_sources" value="1">{% endif %}
<div><br><button>Speichern</button></div></form>
<form method="post" action="/run/cleanup" style="margin-top:10px"><button class="mini sec" {{'disabled' if job}}>🧹 Jetzt aufräumen</button></form></div>

{% if clipmode %}<div class="card" id="clipmode"><h2>✂ Clip-Modus</h2>
<p class="mut">Nur für Themen der Art „Clips aus freien Videos schneiden“.</p>
<form method="post" action="/settings" class="sgrid"><input type="hidden" name="section" value="clipmode">
<label>Clips pro Video<br><input type="number" name="per_video" value="{{c.clips.per_video}}" min="1" max="10"></label>
<label>Min. Länge (s)<br><input type="number" name="min_sec" value="{{c.clips.min_sec}}"></label>
<label>Max. Länge (s)<br><input type="number" name="max_sec" value="{{c.clips.max_sec}}" max="180"></label>
<label>Whisper-Modell<br><select name="whisper_model">{% for m in ['tiny','base','small','medium','large-v3'] %}<option {{'selected' if c.clips.whisper_model==m}}>{{m}}</option>{% endfor %}</select></label>
<label>Untertitel<br><select name="subtitle_style">{% for m in ['bold','minimal'] %}<option {{'selected' if c.clips.subtitle_style==m}}>{{m}}</option>{% endfor %}</select></label>
<label><br><input type="checkbox" name="use_ollama" {{'checked' if c.clips.use_ollama}}> Lokale KI bewertet & betitelt</label>
<label><br><input type="checkbox" name="hook_overlay" {{'checked' if c.clips.hook_overlay}}> Hook-Text oben einblenden</label>
<label>Hook-Dauer (s)<br><input type="number" name="hook_seconds" value="{{c.clips.hook_seconds}}" min="1" max="10" step="0.5"></label>
<label>Suche: min. Aufrufe<br><input type="number" name="min_views" value="{{c.discovery.min_views}}"></label>
<label>Suche: Reihenfolge<br><select name="sort"><option value="relevance" {{'selected' if c.discovery.sort!='views'}}>passendste zuerst</option><option value="views" {{'selected' if c.discovery.sort=='views'}}>meiste Aufrufe zuerst</option></select></label>
<label>Suche: Videos pro Lauf<br><input type="number" name="max_videos_per_run" value="{{c.discovery.max_videos_per_run}}"></label>
<label>Google-API-Schlüssel (Drive-Ordner) {% if c.google.api_key %}<span class="pill ok">gespeichert</span>{% endif %}<br>
<input type="password" name="google_api_key" placeholder="{{'leer lassen = behalten' if c.google.api_key else 'Schlüssel einfügen'}}"></label>
<div><br><button>Speichern</button></div></form>
{% if has_cookies or n_failed %}<p id="cookies" style="margin-top:10px">{% if has_cookies %}<span class="pill warn">YouTube-Cookies hinterlegt – nicht empfohlen</span>{% endif %}
{% if n_failed %} <span class="pill warn">{{n_failed}} Video(s) wegen Download-Fehler 7 Tage pausiert</span>{% endif %}</p>
<div class="btns">{% if has_cookies %}<form method="post" action="/cookies/delete"><button class="mini sec">Cookies löschen</button></form>{% endif %}
{% if n_failed %}<form method="post" action="/failed/clear"><button class="mini sec">Pausierte Videos erneut versuchen</button></form>{% endif %}</div>{% endif %}</div>
{% elif has_cookies %}<div class="card" id="cookies"><h2>🍪 Alte YouTube-Cookies</h2><p class="mut">Stammen aus einer früheren Version und werden nicht mehr gebraucht.</p>
<form method="post" action="/cookies/delete"><button class="mini sec">Cookies löschen</button></form></div>{% endif %}

<div class="card" id="version"><h2>🛠 Wartung & Updates</h2>
<p style="margin:4px 0 12px">Installiert: <b>Version {{version.version}}</b>{% if version.date %} <span class="mut">({{version.date}})</span>{% endif %}</p>
{% if version.git %}<form class="row" method="post"><button formaction="/update/check" class="sec">Nach Updates suchen</button>
<button formaction="/update/install" onclick="return confirm('Update installieren? Die App startet dabei kurz neu – ein laufender Short wird abgebrochen.')" {{'disabled' if job}}>Update installieren</button></form>
<p class="mut" style="margin-top:6px">Erst installieren, wenn gerade kein Short entsteht.</p>
{% else %}<p class="mut">Diese Installation stammt aus einer ZIP-Datei. Für Updates per Knopf einmalig auf GitHub umstellen (siehe CLOUD.md).</p>{% endif %}
<div class="btns" style="margin-top:12px">
<form method="post" action="/ai/install"><button class="mini sec" {{'disabled' if job}}>⬇ KI-Werkzeuge installieren / aktualisieren</button></form>
<form method="post" action="/run/diag"><button class="mini sec" {{'disabled' if job}}>🩺 Diagnose starten</button></form></div>
<p class="mut" style="margin-top:6px">Die Diagnose prüft Server, Werkzeuge, YouTube-Zugriff und Konten. Ergebnis unter „Start“ → „📋 Kopieren“ → an Claude schicken (ohne Passwörter).</p>
<form method="post" action="/settings"><input type="hidden" name="section" value="debug">
<label class="mut"><input type="checkbox" name="debug" {{'checked' if c.debug}} onchange="this.form.submit()"> Ausführliches Protokoll für die Fehlersuche</label></form></div>
{% endif %}
</main><script>function pickMouth(e,el){var r=el.getBoundingClientRect();var f=document.createElement('form');f.method='post';
f.action='/avatar/mouth/'+el.dataset.slot;[['x',(e.clientX-r.left)/r.width],['y',(e.clientY-r.top)/r.height]].forEach(function(p){
var i=document.createElement('input');i.type='hidden';i.name=p[0];i.value=p[1].toFixed(4);f.appendChild(i)});document.body.appendChild(f);f.submit()}
function nudge(b,d){var i=b.parentNode.querySelector('input');i.value=Math.max(0,(parseFloat(i.value)||0)+d).toFixed(1);
var f=b.closest('form'),s=parseFloat(f.start.value),e=parseFloat(f.end.value);f.querySelector('.len').textContent=Math.round(e-s)+' s';}
document.addEventListener('input',function(ev){var f=ev.target.form;if(f&&f.start&&(ev.target.name=='start'||ev.target.name=='end'))f.querySelector('.len').textContent=Math.round(f.end.value-f.start.value)+' s';});
var on=document.querySelector('nav a.on');if(on)on.scrollIntoView({inline:'center',block:'nearest'});</script></body></html>"""

OAUTH_REMOTE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>YouTube verbinden</title>
<style>:root{--bg:#f6f7f9;--card:#fff;--fg:#1b1d21;--mut:#6b7280;--line:#e5e7eb}@media (prefers-color-scheme:dark){:root{--bg:#0f1115;--card:#181b21;--fg:#e8eaed;--mut:#9aa0a6;--line:#2a2e36}}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,sans-serif;padding:16px}
.card{max-width:560px;margin:20px auto;background:var(--card);border:1px solid var(--line);border-radius:16px;padding:22px}
ol{padding-left:20px}li{margin-bottom:10px}.mut{color:var(--mut);font-size:14px}
a.btn,button{display:block;text-align:center;padding:13px;border:0;border-radius:10px;background:#e11d48;color:#fff;font:inherit;text-decoration:none;width:100%;box-sizing:border-box}
textarea{width:100%;box-sizing:border-box;min-height:90px;padding:10px;border:1px solid var(--line);border-radius:10px;background:var(--bg);color:var(--fg);font:14px monospace;margin:10px 0}</style></head><body>
<div class="card"><h2 style="margin-top:0">▶️ YouTube „{{name}}“ verbinden</h2><ol>
<li><a class="btn" href="{{auth_url}}" target="_blank" rel="noopener">1. Bei Google anmelden</a>
<span class="mut">Öffnet sich in einem neuen Tab. Kanal wählen, „Erweitert → Weiter“ falls Google warnt, dann zulassen.</span></li>
<li>Danach zeigt der Browser <b>„Seite nicht erreichbar“</b> (Adresse beginnt mit <code>http://localhost:{{port}}/oauth/callback…</code>). <b>Das ist richtig so.</b></li>
<li>Tippe in die Adresszeile, <b>kopiere die komplette Adresse</b> und füge sie hier ein:</li></ol>
<form method="post" action="/oauth/paste"><textarea name="url" placeholder="http://localhost:{{port}}/oauth/callback?state=…&code=…" required></textarea>
<button>2. Verbinden</button></form><p class="mut"><a href="/?tab=outputs" style="color:inherit">Abbrechen</a></p></div></body></html>"""


REVIEW = r"""<!doctype html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Short freigeben</title>
<link rel="manifest" href="/manifest.webmanifest"><meta name="theme-color" content="#e11d48">
<style>:root{--bg:#f6f7f9;--card:#fff;--fg:#1b1d21;--mut:#6b7280;--line:#e5e7eb}@media (prefers-color-scheme:dark){:root{--bg:#0f1115;--card:#181b21;--fg:#e8eaed;--mut:#9aa0a6;--line:#2a2e36}}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,sans-serif}main{max-width:480px;margin:0 auto;padding:14px}
video{width:100%;max-height:68vh;aspect-ratio:9/16;background:#000;border-radius:14px;display:block}
h1{font-size:19px;margin:12px 0 4px}.mut{color:var(--mut);font-size:14px}
button,a.b{display:block;width:100%;box-sizing:border-box;text-align:center;padding:15px;border:0;border-radius:12px;font:inherit;font-weight:600;margin-top:10px;text-decoration:none;cursor:pointer}
.go{background:#16a34a;color:#fff;font-size:18px}.sec{background:var(--card);color:var(--fg);border:1px solid var(--line)}
.row{display:flex;gap:10px}.row>*{flex:1}</style></head><body><main>
{% if exists %}<video src="/clip/{{k.id}}?v={{v}}" controls autoplay playsinline></video>{% else %}<p class="mut">Datei nicht mehr vorhanden.</p>{% endif %}
<h1>{{k.title}}</h1><p class="mut">{{k.topic or ''}} · {{'%.0f'|format(k.end-k.start)}} s{% if k.posted %} · ✓ gepostet: {{k.posted}}{% endif %}</p>
{% if not k.posted and k.status!='rejected' %}
<form method="post" action="/clip/{{k.id}}/review"><input type="hidden" name="title" value="{{k.title}}">
<button name="action" value="post" class="go" {{'disabled' if job or not outs}}>🚀 Jetzt posten{% if outs %} → {{outs|join(', ')}}{% endif %}</button>
{% if not outs %}<p class="mut">Für dieses Thema ist noch kein Konto eingerichtet (Reiter „Konten“).</p>{% endif %}
<div class="row"><button name="action" value="approve" class="sec">✓ Später posten</button><button name="action" value="reject" class="sec">✗ Ablehnen</button></div></form>
{% elif k.status=='rejected' %}<p class="mut">Abgelehnt.</p>{% endif %}
<a class="b sec" href="/?tab=clips">Alle Vorschläge</a><a class="b sec" href="/clip/{{k.id}}?dl=1">⬇ Herunterladen</a>
</main></body></html>"""


LOGIN = r"""<!doctype html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Shorts Autopilot</title>
<link rel="manifest" href="/manifest.webmanifest"><link rel="apple-touch-icon" href="/icon.svg"><meta name="theme-color" content="#e11d48">
<style>:root{--bg:#f6f7f9;--card:#fff;--fg:#1b1d21;--line:#e5e7eb}@media (prefers-color-scheme:dark){:root{--bg:#0f1115;--card:#181b21;--fg:#e8eaed;--line:#2a2e36}}
body{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--bg);color:var(--fg);font:16px system-ui,sans-serif}
form{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:28px;width:min(340px,90vw);display:grid;gap:12px}
input{padding:12px;border:1px solid var(--line);border-radius:10px;font:inherit;background:var(--bg);color:var(--fg)}
button{padding:12px;border:0;border-radius:10px;background:#e11d48;color:#fff;font:inherit}</style></head><body>
<form method="post"><b style="font-size:20px">🎬 Shorts Autopilot</b><input type="password" name="pw" placeholder="Passwort" autofocus required>
{% if err %}<span style="color:#e11d48">{{err}}</span>{% endif %}<button>Anmelden</button></form></body></html>"""


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


if __name__ == "__main__":
    host = "127.0.0.1"
    print(f"\n  Shorts Autopilot läuft:  http://localhost:{PORT}")
    if LAN:
        c = cfg()
        if not c["web"]["password"]:
            c["web"]["password"] = secrets.token_urlsafe(6)
            C.save(c)
        host = "0.0.0.0"
        url = f"http://{lan_ip()}:{PORT}"
        print(f"  📱 Vom Handy (gleiches WLAN): {url}")
        print(f"     Passwort: {c['web']['password']}   (ändern in config.yaml → web.password)")
        try:
            import qrcode
            q = qrcode.QRCode(border=1)
            q.add_data(url)
            q.print_ascii(invert=True)
        except ImportError:
            pass
    print()
    threading.Thread(target=scheduler, daemon=True).start()
    threading.Timer(20, resume_robot3d).start()
    import shutil
    if not shutil.which("deno") and not Path("/usr/local/bin/deno").exists():
        # Erster Start nach dem Update: YouTube-Werkzeuge gleich einrichten
        threading.Timer(5, lambda: start_job("YouTube-Werkzeuge einrichten", update_tools)).start()
    app.run(host=host, port=PORT, debug=False, threaded=True)
