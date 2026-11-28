"""Shorts Autopilot – Web-Oberfläche.  Start: python app.py  →  http://localhost:8080

Hier pflegst du Eingänge (woher kommen Videos?) und Ausgänge (wohin wird hochgeladen?),
startest Läufe und siehst die Auswertung.
"""
import contextlib
import io
import os
import re
import threading
import time
from pathlib import Path

from flask import Flask, abort, redirect, render_template_string, request, send_file, url_for

from shorts import config as C
from shorts import learn, pipeline
from shorts import upload as up
from shorts.db import DB

os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")  # nur localhost
os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")
PORT = int(os.environ.get("PORT", 8080))
CFG_PATH = os.environ.get("SHORTS_CONFIG", "config.yaml")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 ** 3
JOB = {"name": None, "log": io.StringIO(), "started": 0}
LOCK = threading.Lock()
FLOWS = {}


def cfg():
    return C.load(CFG_PATH)


def db(c):
    return DB(C.work_dir(c) / "shorts.db")


def slug(s):
    return re.sub(r"[^a-z0-9_-]+", "-", s.strip().lower()).strip("-") or "kanal"


# ---------------------------------------------------------------- Hintergrund-Jobs
def start_job(name, fn):
    if not LOCK.acquire(blocking=False):
        return False

    def run():
        JOB.update(name=name, log=io.StringIO(), started=time.time())
        try:
            with contextlib.redirect_stdout(JOB["log"]):
                c = cfg()
                fn(c, db(c))
                print("\n✅ Fertig.")
        except Exception as ex:  # noqa: BLE001
            JOB["log"].write(f"\n❌ Fehler: {ex}")
        finally:
            JOB["name"] = None
            LOCK.release()

    threading.Thread(target=run, daemon=True).start()
    return True


JOBS = {
    "inputs": ("Eingänge verarbeiten", pipeline.run_inputs),
    "upload": ("Hochladen", pipeline.upload),
    "track": ("Statistiken holen", pipeline.track),
    "auto": ("Komplettlauf", lambda c, d: (pipeline.run_inputs(c, d), pipeline.upload(c, d),
                                          pipeline.track(c, d), print(learn.report(d)))),
}


@app.post("/run/<job>")
def run_job(job):
    if job not in JOBS:
        abort(404)
    start_job(*JOBS[job])
    return redirect(url_for("index", tab="start"))


@app.get("/log")
def log():
    return {"running": JOB["name"], "log": JOB["log"].getvalue()[-20000:]}


# ---------------------------------------------------------------- Eingänge
@app.post("/inputs/add")
def inputs_add():
    c = cfg()
    kind, f = request.form["kind"], request.form
    if kind == "query" and f.get("query", "").strip():
        c["inputs"]["search_queries"].append(f["query"].strip())
    elif kind == "channel" and f.get("url", "").strip():
        c["inputs"]["channels"].append({"url": f["url"].strip(), "license": f.get("license", "cc"),
                                        "max_videos": int(f.get("max_videos") or 2)})
    elif kind == "video":
        file = request.files.get("file")
        if file and file.filename:
            dst = C.work_dir(c) / "uploads" / Path(file.filename).name
            dst.parent.mkdir(parents=True, exist_ok=True)
            file.save(dst)
            c["inputs"]["videos"].append({"url": str(dst), "license": "own", "done": False})
        elif f.get("url", "").strip():
            c["inputs"]["videos"].append({"url": f["url"].strip(), "license": f.get("license", "cc"),
                                          "done": False})
    C.save(c)
    return redirect(url_for("index", tab="inputs"))


@app.post("/inputs/del/<kind>/<int:i>")
def inputs_del(kind, i):
    c = cfg()
    key = {"query": "search_queries", "channel": "channels", "video": "videos"}[kind]
    if 0 <= i < len(c["inputs"][key]):
        c["inputs"][key].pop(i)
        C.save(c)
    return redirect(url_for("index", tab="inputs"))


# ---------------------------------------------------------------- Ausgänge
@app.post("/outputs/add")
def outputs_add():
    c, f = cfg(), request.form
    name = slug(f.get("name", ""))
    while C.output(c, name):
        name += "-2"
    o = {"type": f["type"], "name": name, "enabled": True,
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
    return redirect(auth_url)


@app.get("/oauth/callback")
def oauth_callback():
    flow, name = FLOWS.pop(request.args.get("state"), (None, None))
    if not flow:
        return redirect(url_for("index", tab="outputs", msg="Login abgelaufen – bitte erneut verbinden."))
    flow.fetch_token(authorization_response=request.url.replace("127.0.0.1", "localhost"))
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
@app.post("/settings")
def settings():
    c, f = cfg(), request.form
    cl, d, u = c["clips"], c["discovery"], c["upload"]
    cl["per_video"] = int(f["per_video"]); cl["min_sec"] = int(f["min_sec"]); cl["max_sec"] = int(f["max_sec"])
    cl["whisper_model"] = f["whisper_model"]; cl["subtitle_style"] = f["subtitle_style"]
    cl["use_ollama"] = "use_ollama" in f
    d["min_views"] = int(f["min_views"]); d["max_videos_per_run"] = int(f["max_videos_per_run"])
    u["max_uploads_per_run"] = int(f["max_uploads_per_run"]); u["privacy"] = f["privacy"]
    u["require_approval"] = "require_approval" in f
    u["hashtags"] = [h if h.startswith("#") else "#" + h for h in f.get("hashtags", "").split()]
    C.save(c)
    return redirect(url_for("index", tab="settings", msg="Gespeichert."))


@app.get("/clip/<int:cid>")
def clip_file(cid):
    c = cfg()
    row = db(c).q("SELECT path FROM clips WHERE id=?", (cid,))
    if not row or not Path(row[0]["path"]).exists():
        abort(404)
    return send_file(Path(row[0]["path"]).resolve(), mimetype="video/mp4")


@app.post("/clip/<int:cid>/review")
def clip_review(cid):
    c = cfg()
    d, f = db(c), request.form
    action = f.get("action")
    if f.get("title", "").strip():
        d.set_title(cid, f["title"].strip()[:95])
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


@app.post("/clips/approve_all")
def clips_approve_all():
    c = cfg()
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


@app.get("/")
def index():
    c = cfg()
    d = db(c)
    wd = C.work_dir(c)
    for o in c["outputs"]:
        o["connected"] = up.token_path(wd, o["name"]).exists() if o["type"] == "youtube" \
            else bool(o.get("access_token") and o.get("user_id"))
    clips = d.q("""SELECT c.*, s.title AS src_title,
                   (SELECT GROUP_CONCAT(platform, ', ') FROM uploads WHERE clip_id=c.id) AS posted
                   FROM clips c LEFT JOIN sources s ON s.video_id=c.source_id
                   ORDER BY c.score DESC, c.created_at DESC LIMIT 200""")
    groups = {"suggested": [], "approved": [], "posted": [], "rejected": []}
    for k in clips:
        st = "posted" if k["posted"] else (k["status"] or "suggested")
        groups.setdefault(st, []).append(k)
    counts = {"clips": d.q("SELECT COUNT(*) n FROM clips")[0]["n"],
              "uploads": d.q("SELECT COUNT(*) n FROM uploads")[0]["n"],
              "open": len(groups["suggested"]),
              "views": d.q("""SELECT COALESCE(SUM(views),0) n FROM stats s WHERE fetched_at=
                   (SELECT MAX(fetched_at) FROM stats WHERE upload_id=s.upload_id)""")[0]["n"]}
    return render_template_string(
        PAGE, c=c, tab=request.args.get("tab", "start"), msg=request.args.get("msg"),
        groups=groups, counts=counts, report=learn.report(d), job=JOB["name"], port=PORT,
        has_secret=up.client_secret_path(wd).exists())


PAGE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Shorts Autopilot</title>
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
.msg{padding:10px 14px;border-radius:8px;background:var(--card);border-left:4px solid var(--acc);margin-bottom:16px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:12px}
.grid video{width:100%;aspect-ratio:9/16;background:#000;border-radius:8px}
.inline{display:inline}.badge{background:var(--acc);color:#fff;border-radius:99px;padding:0 7px;font-size:12px}
nav a.on .badge{background:#fff;color:var(--acc)}
.sugg{display:grid;grid-template-columns:220px 1fr;gap:16px;padding:14px 0;border-top:1px solid var(--line)}
.sugg video{width:220px;aspect-ratio:9/16;background:#000;border-radius:10px}
.sugg textarea{width:100%;min-height:70px;font-size:13px;color:var(--mut);background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:8px;resize:vertical}
.sugg input[name=title]{width:100%;font-weight:600}.btns{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
button.okb{background:var(--ok)}@media(max-width:600px){.sugg{grid-template-columns:1fr}.sugg video{width:100%}}details summary{cursor:pointer;color:var(--mut);font-size:13px}
</style></head><body>
<header><b>🎬 Shorts Autopilot</b><nav>
{% for k,l in [('start','Start'),('inputs','Eingänge'),('outputs','Ausgänge'),('clips','Vorschläge'),('stats','Auswertung'),('settings','Einstellungen')] %}
<a href="/?tab={{k}}" class="{{'on' if tab==k}}">{{l}}{% if k=='clips' and counts.open %} <span class="badge">{{counts.open}}</span>{% endif %}</a>{% endfor %}</nav></header><main>
{% if msg %}<div class="msg">{{msg}}</div>{% endif %}

{% if tab=='start' %}
<div class="stats"><div><span class="mut">Eingänge</span><b>{{c.inputs.search_queries|length + c.inputs.channels|length + c.inputs.videos|length}}</b></div>
<div><span class="mut">Ausgänge aktiv</span><b>{{c.outputs|selectattr('enabled')|list|length}}</b></div>
<div><a href="/?tab=clips" style="color:inherit;text-decoration:none"><span class="mut">Vorschläge offen</span><b>{{counts.open}}</b></a></div><div><span class="mut">Uploads</span><b>{{counts.uploads}}</b></div>
<div><span class="mut">Views gesamt</span><b>{{"{:,}".format(counts.views).replace(",",".")}}</b></div></div><br>
<div class="card"><h2>Läufe starten</h2><p class="mut">Für Vollautomatik: Komplettlauf per Cron oder GitHub Actions (<code>python main.py auto</code>).</p>
<form class="row" method="post">{% for k,l in [('inputs','① Eingänge → Clips'),('upload','② Hochladen'),('track','③ Statistiken'),('auto','▶ Komplettlauf')] %}
<button formaction="/run/{{k}}" class="{{'sec' if k!='auto'}}" {{'disabled' if job}}>{{l}}</button>{% endfor %}</form>
<p class="mut" id="st" style="margin-top:12px"></p><pre id="log">–</pre></div>
<script>async function poll(){const r=await (await fetch('/log')).json();document.getElementById('log').textContent=r.log||'–';
document.getElementById('st').textContent=r.running?('⏳ Läuft: '+r.running):'';document.querySelectorAll('button[formaction]').forEach(b=>b.disabled=!!r.running);
setTimeout(poll,r.running?1500:5000)}poll()</script>

{% elif tab=='inputs' %}
<div class="card"><h2>🔎 Suchbegriffe</h2><p class="mut">Findet beliebte YouTube-Videos zu diesem Thema – nur mit Creative-Commons-Lizenz (Wiederverwendung erlaubt).</p>
<table>{% for q in c.inputs.search_queries %}<tr><td>{{q}}</td><td align=right><form class="inline" method="post" action="/inputs/del/query/{{loop.index0}}"><button class="mini sec">Entfernen</button></form></td></tr>{% endfor %}</table><br>
<form class="row" method="post" action="/inputs/add"><input type="hidden" name="kind" value="query"><input type="text" name="query" placeholder="z. B. podcast motivation"><button>Hinzufügen</button></form></div>

<div class="card"><h2>📺 Kanäle</h2><p class="mut">Nimmt automatisch die beliebtesten Videos eines Kanals. „Eigen/lizenziert“ nur für Kanäle, an deren Videos du die Rechte hast (dein Kanal, Clip-Programm, schriftliche Erlaubnis).</p>
<table>{% for ch in c.inputs.channels %}<tr><td>{{ch.url}}</td><td><span class="pill {{'ok' if ch.license=='own'}}">{{'eigen/lizenziert' if ch.license=='own' else 'nur CC'}}</span></td><td class="mut">{{ch.max_videos}} Videos/Lauf</td>
<td align=right><form class="inline" method="post" action="/inputs/del/channel/{{loop.index0}}"><button class="mini sec">Entfernen</button></form></td></tr>{% endfor %}</table><br>
<form class="row" method="post" action="/inputs/add"><input type="hidden" name="kind" value="channel"><input type="text" name="url" placeholder="https://www.youtube.com/@kanalname">
<select name="license"><option value="cc">nur Creative Commons</option><option value="own">eigen/lizenziert</option></select>
<input type="number" name="max_videos" value="2" min="1" max="20" style="width:80px" title="Videos pro Lauf"><button>Hinzufügen</button></form></div>

<div class="card"><h2>🎞 Einzelne Videos</h2><p class="mut">Link oder eigene Videodatei. Wird beim nächsten Lauf einmal verarbeitet.</p>
<table>{% for v in c.inputs.videos %}<tr><td style="word-break:break-all">{{v.url}}</td><td><span class="pill {{'ok' if v.license=='own'}}">{{'eigen' if v.license=='own' else 'nur CC'}}</span></td>
<td>{% if v.done %}<span class="pill ok">erledigt</span>{% else %}<span class="pill warn">wartet</span>{% endif %}</td>
<td align=right><form class="inline" method="post" action="/inputs/del/video/{{loop.index0}}"><button class="mini sec">Entfernen</button></form></td></tr>{% endfor %}</table><br>
<form class="row" method="post" action="/inputs/add"><input type="hidden" name="kind" value="video"><input type="text" name="url" placeholder="https://youtube.com/watch?v=…">
<select name="license"><option value="cc">nur Creative Commons</option><option value="own">eigen/lizenziert</option></select><button>Link hinzufügen</button></form><br>
<form class="row" method="post" action="/inputs/add" enctype="multipart/form-data"><input type="hidden" name="kind" value="video"><input type="file" name="file" accept="video/*"><button class="sec">Eigene Datei hochladen</button></form></div>

{% elif tab=='outputs' %}
<div class="card"><h2>Deine Ausgänge</h2><p class="mut">Jeder aktive Ausgang bekommt alle neuen Clips (beste zuerst).</p>
<table>{% for o in c.outputs %}<tr>
<td>{{'▶️' if o.type=='youtube' else '📸'}} <b>{{o.name}}</b><br><span class="mut">{{o.type|capitalize}}{% if o.channel_title %} · {{o.channel_title}}{% endif %} · {{(o.hashtags or c.upload.hashtags)|join(' ')}}{% if o.privacy %} · {{o.privacy}}{% endif %}</span></td>
<td>{% if o.connected %}<span class="pill ok">verbunden</span>{% else %}<span class="pill warn">nicht verbunden</span>{% endif %}
{% if not o.enabled %}<span class="pill">pausiert</span>{% endif %}</td>
<td align=right style="white-space:nowrap">
{% if o.type=='youtube' %}<a href="/oauth/start/{{o.name}}"><button class="mini sec">{{'Neu verbinden' if o.connected else 'Verbinden'}}</button></a>{% endif %}
<form class="inline" method="post" action="/outputs/{{o.name}}/check"><button class="mini sec">Testen</button></form>
<form class="inline" method="post" action="/outputs/{{o.name}}/toggle"><button class="mini sec">{{'Pausieren' if o.enabled else 'Aktivieren'}}</button></form>
<form class="inline" method="post" action="/outputs/{{o.name}}/delete" onsubmit="return confirm('Ausgang {{o.name}} löschen?')"><button class="mini sec">Löschen</button></form></td></tr>
<tr><td colspan=3 style="border:0;padding-top:0"><details><summary>Bearbeiten</summary><form class="row" method="post" action="/outputs/{{o.name}}/edit" style="margin-top:8px">
<input type="text" name="hashtags" value="{{(o.hashtags or [])|join(' ')}}" placeholder="eigene Hashtags (leer = Standard)">
{% if o.type=='youtube' %}<select name="privacy">{% for p in ['public','unlisted','private'] %}<option {{'selected' if o.privacy==p}}>{{p}}</option>{% endfor %}</select>
{% else %}<input type="text" name="user_id" value="{{o.user_id}}" placeholder="IG User-ID"><input type="password" name="access_token" placeholder="neuer Token (leer = behalten)">{% endif %}
<button class="mini">Speichern</button></form></details></td></tr>
{% else %}<tr><td class="mut">Noch keine Ausgänge.</td></tr>{% endfor %}</table></div>

<div class="card"><h2>▶️ YouTube-Kanal hinzufügen</h2>
{% if not has_secret %}<p class="mut"><b>Einmalig:</b> In der <a href="https://console.cloud.google.com/apis/library/youtube.googleapis.com" target="_blank">Google Cloud Console</a> „YouTube Data API v3“ aktivieren → OAuth-Client-ID vom Typ <i>Desktop-App</i> erstellen → JSON herunterladen und hier hochladen. Gilt für alle YouTube-Kanäle.</p>
<form class="row" method="post" action="/client_secret" enctype="multipart/form-data"><input type="file" name="file" accept=".json"><button>client_secret.json hochladen</button></form><br>
{% else %}<p class="mut">Nach „Hinzufügen“ öffnet sich der Google-Login – dort den gewünschten Kanal wählen. <a href="#" onclick="document.getElementById('cs').style.display='flex';return false">client_secret.json ersetzen</a></p>
<form id="cs" style="display:none" class="row" method="post" action="/client_secret" enctype="multipart/form-data"><input type="file" name="file" accept=".json"><button class="sec">Ersetzen</button></form><br>{% endif %}
<form class="row" method="post" action="/outputs/add"><input type="hidden" name="type" value="youtube">
<input type="text" name="name" placeholder="Name, z. B. hauptkanal" required><input type="text" name="hashtags" placeholder="#shorts #motivation">
<select name="privacy"><option>public</option><option>unlisted</option><option>private</option></select><button {{'disabled' if not has_secret}}>Hinzufügen & verbinden</button></form></div>

<div class="card"><h2>📸 Instagram-Konto hinzufügen</h2><p class="mut">Voraussetzung: Instagram Business-/Creator-Konto mit Facebook-Seite und eine App auf
<a href="https://developers.facebook.com/apps" target="_blank">developers.facebook.com</a> (Rechte <code>instagram_content_publish</code>, <code>instagram_manage_insights</code>). Dort Long-lived Access-Token und Instagram-User-ID kopieren.</p>
<form class="row" method="post" action="/outputs/add"><input type="hidden" name="type" value="instagram">
<input type="text" name="name" placeholder="Name, z. B. insta-haupt" required><input type="text" name="user_id" placeholder="Instagram User-ID" required>
<input type="password" name="access_token" placeholder="Access-Token" required><input type="text" name="hashtags" placeholder="#reels #motivation"><button>Hinzufügen</button></form></div>

{% elif tab=='clips' %}
<div class="card"><div style="display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;align-items:start">
<div><h2>📥 Vorschläge – warten auf deine Freigabe ({{groups.suggested|length}})</h2>
<p class="mut">{% if c.upload.require_approval %}Nur freigegebene Clips werden gepostet – beim nächsten Lauf oder sofort mit „Jetzt posten“.{% else %}Freigabe ist ausgeschaltet (Einstellungen): alle Clips außer abgelehnten werden automatisch gepostet.{% endif %}</p></div>
{% if groups.suggested %}<form method="post" action="/clips/approve_all" onsubmit="return confirm('Alle {{groups.suggested|length}} Vorschläge freigeben?')"><button class="sec">Alle freigeben</button></form>{% endif %}</div>
{% for k in groups.suggested %}<form class="sugg" id="c{{k.id}}" method="post" action="/clip/{{k.id}}/review">
<video src="/clip/{{k.id}}#t=1" controls preload="metadata"></video>
<div><label class="mut">Titel</label><input type="text" name="title" value="{{k.title}}" maxlength="95" onkeydown="if(event.key==='Enter')event.preventDefault()">
<p class="mut" style="margin:8px 0 4px">⭐ Score {{'%.1f'|format(k.score)}} · {{'%.0f'|format(k.end-k.start)}} s · aus „{{k.src_title}}“ ({{'%d:%02d'|format(k.start//60, k.start%60)}})</p>
<textarea readonly>{{k.text}}</textarea>
<div class="btns"><button name="action" value="approve" class="okb">✓ Freigeben</button>
<button name="action" value="post" class="okb" title="An alle aktiven Ausgänge">🚀 Freigeben & jetzt posten</button>
<button name="action" value="save" class="sec">Titel speichern</button>
<button name="action" value="reject" class="sec">✗ Ablehnen</button></div></div></form>
{% else %}<p class="mut">Keine offenen Vorschläge. Neue entstehen bei jedem Lauf (Start → ① Eingänge → Clips).</p>{% endfor %}</div>

{% for key,label,undo in [('approved','✅ Freigegeben – wird beim nächsten Lauf gepostet',true),('posted','📤 Gepostet',false),('rejected','🗑 Abgelehnt',true)] %}
{% if groups[key] %}<div class="card"><details {{'open' if key=='approved'}}><summary><b style="font-size:16px;color:var(--fg)">{{label}} ({{groups[key]|length}})</b></summary><div class="grid" style="margin-top:12px">
{% for k in groups[key] %}<div><video src="/clip/{{k.id}}#t=1" controls preload="metadata"></video><b style="font-size:14px">{{k.title}}</b>
<div class="mut">Score {{'%.1f'|format(k.score)}} · {{'%.0f'|format(k.end-k.start)}} s{% if k.posted %}<br>✓ {{k.posted}}{% endif %}</div>
<div class="btns">{% if undo %}<form method="post" action="/clip/{{k.id}}/review"><button name="action" value="undo" class="mini sec">↩ Zurück zu Vorschlägen</button></form>{% endif %}
{% if key=='approved' %}<form method="post" action="/clip/{{k.id}}/review"><button name="action" value="post" class="mini okb">🚀 Jetzt posten</button></form>{% endif %}
{% if key=='rejected' %}<form method="post" action="/clip/{{k.id}}/delete"><button class="mini sec">Datei löschen</button></form>{% endif %}</div></div>{% endfor %}
</div></details></div>{% endif %}{% endfor %}

{% elif tab=='stats' %}
<div class="card"><h2>Was läuft gut?</h2><p class="mut">Aktualisieren: Start → ③ Statistiken.</p><pre>{{report}}</pre></div>

{% elif tab=='settings' %}
<div class="card"><h2>Einstellungen</h2><form method="post" action="/settings" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px">
<label>Clips pro Video<br><input type="number" name="per_video" value="{{c.clips.per_video}}" min="1" max="10"></label>
<label>Min. Länge (s)<br><input type="number" name="min_sec" value="{{c.clips.min_sec}}"></label>
<label>Max. Länge (s)<br><input type="number" name="max_sec" value="{{c.clips.max_sec}}" max="180"></label>
<label>Whisper-Modell<br><select name="whisper_model">{% for m in ['tiny','base','small','medium','large-v3'] %}<option {{'selected' if c.clips.whisper_model==m}}>{{m}}</option>{% endfor %}</select></label>
<label>Untertitel<br><select name="subtitle_style">{% for m in ['bold','minimal'] %}<option {{'selected' if c.clips.subtitle_style==m}}>{{m}}</option>{% endfor %}</select></label>
<label><br><input type="checkbox" name="use_ollama" {{'checked' if c.clips.use_ollama}}> Lokale KI (Ollama) bewertet & betitelt</label>
<label>Suche: min. Aufrufe<br><input type="number" name="min_views" value="{{c.discovery.min_views}}"></label>
<label>Suche: Videos pro Lauf<br><input type="number" name="max_videos_per_run" value="{{c.discovery.max_videos_per_run}}"></label>
<label>Uploads pro Lauf & Ausgang<br><input type="number" name="max_uploads_per_run" value="{{c.upload.max_uploads_per_run}}"></label>
<label><br><input type="checkbox" name="require_approval" {{'checked' if c.upload.require_approval}}> Clips erst nach meiner Freigabe posten</label>
<label>Standard-Sichtbarkeit<br><select name="privacy">{% for p in ['public','unlisted','private'] %}<option {{'selected' if c.upload.privacy==p}}>{{p}}</option>{% endfor %}</select></label>
<label>Standard-Hashtags<br><input type="text" name="hashtags" value="{{c.upload.hashtags|join(' ')}}"></label>
<div><br><button>Speichern</button></div></form></div>
{% endif %}
</main></body></html>"""

if __name__ == "__main__":
    print(f"\n  Shorts Autopilot läuft:  http://localhost:{PORT}\n")
    app.run(host="127.0.0.1", port=PORT, debug=False)
