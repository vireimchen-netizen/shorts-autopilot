"""Werkzeug für KI-Agenten (Claude Code Skills): liest und ändert den Kanal-Zustand, Ausgabe als JSON.

  python main.py agent status
  python main.py agent clips [--status suggested|approved|rejected|posted] [--topic T] [--limit N]
  python main.py agent clip ID
  python main.py agent approve ID [ID …] | reject ID [ID …]
  python main.py agent edit ID [--title "…"] [--hook "…"] [--hashtags "#a #b"]
  python main.py agent stats [--topic T] [--days N]
  python main.py agent analytics [VIDEO_ID …] [--to KANAL] [--days N] [--limit N]   # Zuschauerbindung, Quellen, Shares,
                                              # Abos je Video (YouTube Analytics, nur lesen; Daten kommen verzögert)
  python main.py agent comments [--to KANAL] [--limit N]
  python main.py agent goals --topic T [--set "…"] [--min 6.5]
  python main.py agent style --topic T [--set "…"]
  python main.py agent feeds --topic T [--add URL --label NAME | --remove URL]
  python main.py agent queries --topic T [--add "…" | --remove "…"]
  python main.py agent language --topic T --set both|en|de
  python main.py agent output NAME --language en|de|all
  python main.py agent scripts [--status pool|approved|rejected|produced] [--topic T]   # Skript-Liste
  python main.py agent script ID                     # Skript (EN/DE) mit Bewertung
  python main.py agent script-approve ID [ID …] | script-reject ID [ID …]
  python main.py agent script-review ID --file BEWERTUNG.json   # Claude-Bewertung speichern
  python main.py agent sources --topic T              # jede Quelle testen + Bilanz (Skripte, Ø Note, freigegeben)
  python main.py agent benchmark --topic T [--check]  # Top-Shorts der Nische + abgeleitete Regeln (--check = neu analysieren)
  python main.py agent niches [--check]             # Nischen-Finder: welche Themen gehen viral (--check = neu, ca. 3.100 Einheiten)
  python main.py agent benchmark-rules --topic T --file REGELN.json   # Claudes eigene Regeln ({"rules": [...]}) – gehen an die Skript-KI
  python main.py agent ideas --topic T [--limit N]   # aktuelle Story-Ideen mit Trend-Wert (für Claude)
  python main.py agent produce --topic T --file SKRIPT.json [--check]
                                              # von Claude geschriebenes Skript (EN/DE) als Short produzieren
  python main.py agent add-video --topic T --file VIDEO.json
                                              # fertig geschnittenes Video als Vorschlag ablegen; JSON: video (Pfad
                                              # relativ zu data/ oder https), title, description, hashtags, lang,
                                              # synthetic (true), pinned_comment,
                                              # tags ("wort, zwei wörter" – YouTube-Tags, Hashtags kommen dazu),
                                              # thumbnail (Vorschaubild JPG/PNG 9:16, Pfad relativ zu data/)
  # Story-Shorts (Claude + Higgsfield) – Skill story-short, Abschnitt „Autopilot“:
  python main.py agent stories [--status S]          # Liste + Wochenbudget
  python main.py agent story ID
  python main.py agent story-add --topic T --file STORY.json   # Vorschlag; Nutzer gibt in der App frei (= Kosten-OK)
  python main.py agent story-next                    # nächste Aufgabe (Änderungswunsch oder neue Freigabe) + Credit-Rahmen
  python main.py agent story-credits ID --set N      # verbrauchte Higgsfield-Credits melden
  python main.py agent story-cut --file CUT.json     # Schnitt (siehe shorts/storycut.py)
  python main.py agent story-ready ID --file VIDEO.json   # fertiges Video als Vorschlag ablegen (wie add-video)
  python main.py agent story-revise ID --set "Wunsch"   # Änderungswunsch aus dem Chat → dann story-next
  python main.py agent story-fail ID --set "Grund" [--min ZUSATZ-CREDITS]
  python main.py agent library [--set "robot factory"] [--status video|music|sfx]   # Clip-Bibliothek durchsuchen
  python main.py agent library-sync                  # ältere Higgsfield-Erzeugungen (library_seed.json) laden
  python main.py agent library-add --file X.json     # {kind, file|url, desc, tags, prompt, model}
  python main.py agent run [--topic T]       # App schreibt + produziert selbst (lokales Modell)
  python main.py agent post ID --to KANAL     # SOFORT öffentlich hochladen – nur nach ausdrücklichem OK
  python main.py agent describe VIDEO_ID --to KANAL --file TEXTE.json   # Beschreibung/Tags eines Videos ersetzen, JSON:
                                              # description und/oder tags – öffentlich sichtbar, nur nach OK
  python main.py agent thumbnail VIDEO_ID --to KANAL --file BILD.jpg   # Vorschaubild eines Videos ändern (Pfad relativ
                                              # zu data/) – öffentlich sichtbar, nur nach OK
"""
import json
import subprocess
import time
from pathlib import Path

from . import config as C


def _out(x):
    print(json.dumps(x, ensure_ascii=False, indent=1, default=str))


def _feat(r):
    try:
        return json.loads(r["features"] or "{}")
    except (TypeError, ValueError):
        return {}


def _posted(db, cid):
    return [{"to": u["platform"], "remote_id": u["remote_id"], "at": time.strftime("%Y-%m-%d %H:%M",
             time.localtime(u["uploaded_at"]))} for u in db.q("SELECT * FROM uploads WHERE clip_id=?", (cid,))]


def _clip(db, r, full=False):
    f = _feat(r)
    d = {"id": r["id"], "topic": r["topic"], "lang": r["lang"] or "en", "status": r["status"],
         "title": r["title"], "hook": r["hook"], "hashtags": r["hashtags"],
         "seconds": round((r["end"] or 0) - (r["start"] or 0)),
         "created": time.strftime("%Y-%m-%d %H:%M", time.localtime(r["created_at"] or 0)),
         "file_exists": Path(r["path"] or "").exists(), "review": f.get("review"),
         "trend_heat": f.get("heat"), "posted": _posted(db, r["id"])}
    if full:
        src = db.q("SELECT * FROM sources WHERE video_id=?", (r["source_id"],))
        d.update(script=r["text"], path=r["path"], features=f,
                 source=dict(src[0]) if src else None)
    return d


def _topic(cfg, name):
    t = C.topic(cfg, name) if name else (cfg["topics"][0] if cfg["topics"] else None)
    if not t:
        raise SystemExit(json.dumps({"error": f"Thema „{name}“ nicht gefunden",
                                     "topics": [x["name"] for x in cfg["topics"]]}, ensure_ascii=False))
    return t


def story_budget(cfg, db):
    """Wochenbudget der Story-Shorts (zählt Erstproduktionen der letzten 7 Tage)."""
    sc = cfg.get("stories") or {}
    used = db.stories_started_since(time.time() - 7 * 86400)
    return {"week_max": int(sc.get("week_max", 3)), "week_used": used,
            "week_left": max(0, int(sc.get("week_max", 3)) - used),
            "credit_max": float(sc.get("credit_max", 90)), "revise_credit_max": float(sc.get("revise_credit_max", 30))}


def validate_story(spec, b):
    """Fehlertext oder None."""
    miss = [k for k in ("title", "hook", "script", "scenes", "sources", "credits_est") if not spec.get(k)]
    if miss:
        return "Felder fehlen: " + ", ".join(miss)
    if not (isinstance(spec["script"], list) and all(isinstance(x, str) and x.strip() for x in spec["script"])):
        return "script muss eine Liste von Sätzen sein"
    if not isinstance(spec["scenes"], list) or len(spec["scenes"]) != len(spec["script"]):
        return "scenes muss genau eine Szene je Satz enthalten"
    if not all(isinstance(q, dict) and str(q.get("url", "")).startswith("https://") for q in spec["sources"]):
        return "sources: Liste von {title, url} mit https-Links"
    try:
        est = float(spec["credits_est"])
    except (TypeError, ValueError):
        return "credits_est muss eine Zahl sein"
    if not 0 < est <= b["credit_max"]:
        return f"credits_est muss zwischen 1 und {b['credit_max']:g} liegen – Plan kürzen."
    return None


INBOX = Path(__file__).parent.parent / "story_inbox"


def import_story_inbox(cfg, db):
    """Story-Vorschläge, die Claude im GitHub-Repo ablegt (Ordner story_inbox/), nach „Update installieren“
    einmalig als Vorschlag übernehmen. Gibt die Zahl neuer Vorschläge zurück."""
    if not INBOX.is_dir() or not cfg["topics"]:
        return 0
    done_f = C.work_dir(cfg) / "agent" / "story_inbox_done.txt"
    done = set(done_f.read_text().split()) if done_f.exists() else set()
    b, n = story_budget(cfg, db), 0
    for f in sorted(INBOX.glob("*.json")):
        if f.name in done:
            continue
        done.add(f.name)
        try:
            spec = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if validate_story(spec, b):
            continue
        names = [t["name"] for t in cfg["topics"]]
        topic = spec.get("topic") if spec.get("topic") in names else next(
            (x for x in names if any(k in x.lower() for k in ("ki", "ai", "robot"))), names[0])
        db.add_story(topic, str(spec["title"])[:120], spec, float(spec["credits_est"]))
        n += 1
    done_f.parent.mkdir(parents=True, exist_ok=True)
    done_f.write_text("\n".join(sorted(done)))
    return n


def _story_to_library(cfg, r, d):
    """Szenen, Musik und Effekte einer fertigen Story in die Clip-Bibliothek übernehmen (für spätere Shorts)."""
    from . import library as L
    wd = C.work_dir(cfg) / "agent" / "stories" / str(r["id"])
    cut = wd / "cut.json"
    if not cut.exists():
        return 0
    try:
        spec = json.loads(cut.read_text())
    except ValueError:
        return 0
    scenes, n = d.get("scenes") or [], 0
    tags = [w.lower().strip(".,:!?\"'") for w in str(r["title"]).split() if len(w) > 3][:8]
    lib = L.root(cfg).resolve()

    def put(kind, rel, desc):
        nonlocal n
        p = (wd / rel).resolve()
        if not p.exists() or lib in p.parents:  # schon aus der Bibliothek
            return
        try:
            _, new = L.add(cfg, {"kind": kind, "desc": desc, "tags": tags, "story_id": r["id"],
                                 "note": f"aus Story #{r['id']}: {r['title']}"}, p)
            n += new
        except (OSError, ValueError):
            pass
    for i, s_ in enumerate(spec.get("sentences", [])):
        sc = scenes[i] if i < len(scenes) and isinstance(scenes[i], dict) else {}
        if s_.get("clip"):
            put("video", s_["clip"], sc.get("visual") or s_.get("text", ""))
        for e in s_.get("sfx", []):
            put("sfx", e.get("file", ""), f"Effekt aus Story #{r['id']}")
    for k in ("music", "music2"):
        if spec.get(k):
            put("music", spec[k], f"Musik aus Story #{r['id']}")
    return n


def _story_row(r, full=False):
    d = json.loads(r["data"] or "{}")
    out = {"id": r["id"], "topic": r["topic"], "title": r["title"], "status": r["status"], "hook": d.get("hook"),
           "credits_est": r["credits_est"], "credits_used": r["credits_used"], "clip_id": r["clip_id"],
           "feedback": r["feedback"], "note": r["note"]}
    if full:
        out["data"] = d
    return out


def _stories(cfg, db, a, cmd, args):
    """Story-Shorts: Claude schlägt vor, der Nutzer gibt in der App frei (= Kosten-OK), Claude produziert."""
    b = story_budget(cfg, db)

    def get(expect=None):
        if not args or not str(args[0]).isdigit():
            raise SystemExit("Story-ID angeben")
        r = db.story(int(args[0]))
        if not r:
            raise SystemExit(f"Story #{args[0]} nicht gefunden")
        if expect and r["status"] not in expect:
            raise SystemExit(f"Story #{r['id']} hat Status „{r['status']}“ – erwartet: {', '.join(expect)}")
        return r

    if cmd == "stories":
        _out({"budget": b, "stories": [_story_row(r) for r in db.stories(a.topic, a.status, a.limit)]})
    elif cmd == "story":
        _out(_story_row(get(), True))
    elif cmd == "story-add":
        t = _topic(cfg, a.topic)
        spec = json.loads(Path(a.file or "").read_text())
        err = validate_story(spec, b)
        if err:
            raise SystemExit(err)
        est = float(spec["credits_est"])
        sid = db.add_story(t["name"], str(spec["title"])[:120], spec, est)
        _out({"ok": True, "story_id": sid, "status": "proposed",
              "next": "Nutzer gibt im Reiter Skripte → Story-Vorschläge frei (das ist das Kosten-OK)."})
    elif cmd == "story-next":
        # 1. hängengebliebene Arbeit fortsetzen, 2. Änderungswünsche, 3. neue Freigaben (nur im Wochenbudget)
        stuck = db.q("SELECT * FROM stories WHERE status='producing' ORDER BY updated_at LIMIT 1")
        rev = db.q("SELECT * FROM stories WHERE status='revise' ORDER BY updated_at LIMIT 1")
        new = db.q("SELECT * FROM stories WHERE status='approved' ORDER BY approved_at LIMIT 1")
        used = lambda r: float(r["credits_used"] or 0)  # noqa: E731
        if stuck:
            r = stuck[0]
            d = json.loads(r["data"] or "{}")
            kind, limit = "resume_" + d.get("job", "new"), float(d.get("limit") or r["credits_est"])
        elif rev:
            r = rev[0]
            d = json.loads(r["data"] or "{}")
            kind, limit = "revise", used(r) + b["revise_credit_max"] + float(d.pop("extra", 0) or 0)
        elif new and b["week_left"] > 0:
            r = new[0]
            d = json.loads(r["data"] or "{}")
            kind = "new"
            limit = (float(d.get("limit") or 0) if r["started_at"] else float(r["credits_est"])) \
                + float(d.pop("extra", 0) or 0)
        else:
            _out({"todo": None, "budget": b,
                  "reason": "Freigegebene Story wartet, Wochenlimit erreicht." if new else "Nichts zu tun."})
            return
        wd = C.work_dir(cfg) / "agent" / "stories" / str(r["id"])
        wd.mkdir(parents=True, exist_ok=True)
        if not kind.startswith("resume"):
            d["job"], d["limit"] = kind, round(limit, 2)
            db.set_story(r["id"], status="producing", data=d,
                         **({"started_at": time.time()} if kind == "new" and not r["started_at"] else {}))
            r = db.story(r["id"])
        _out({"todo": kind, "story": _story_row(r, True), "work_dir": str(wd),
              "data_rel": str(wd.relative_to(C.work_dir(cfg))),
              "credits_left": round(limit - used(r), 2), "budget": story_budget(cfg, db),
              "rules": "Nur innerhalb credits_left erzeugen; jede Ausgabe mit story-credits melden. Mehr nötig → "
                       "story-fail ID --set Grund --min <zusätzliche Credits>; der Nutzer entscheidet in der App."})
    elif cmd == "story-credits":
        r = get(("producing",))
        add = float(a.set or 0)
        if add < 0:
            raise SystemExit("Nur verbrauchte Credits (≥ 0) melden")
        d = json.loads(r["data"] or "{}")
        tot = float(r["credits_used"] or 0) + add
        db.set_story(r["id"], credits_used=tot)
        _out({"ok": True, "credits_used": tot, "credits_left": round(float(d.get("limit") or 0) - tot, 2)})
    elif cmd == "story-cut":
        from . import storycut
        try:
            _out({"ok": True, **storycut.cut(a.file)})
        except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as e:
            _out({"ok": False, "error": str(e)[:500]})
    elif cmd == "story-ready":
        from . import ingest
        r = get(("producing",))
        spec = json.loads(Path(a.file or "").read_text())
        try:
            vid, raw = ingest.fetch(cfg, r["topic"], spec["video"])
            cid, warn = ingest.add(cfg, db, vid, raw, r["topic"], spec.get("title") or r["title"],
                                   spec.get("description", ""), spec.get("hashtags", ""), spec.get("lang"),
                                   spec.get("synthetic", True), spec.get("pinned_comment", ""), spec.get("tags", ""),
                                   spec.get("thumbnail", ""))
        except (ValueError, OSError, KeyError) as e:
            _out({"ok": False, "error": str(e)})
            return
        ft = json.loads(db.q("SELECT features FROM clips WHERE id=?", (cid,))[0]["features"] or "{}")
        ft["story_id"] = r["id"]
        db.exec("UPDATE clips SET features=? WHERE id=?", (json.dumps(ft), cid))
        old = r["clip_id"]
        if old:  # alte Fassung ersetzen, solange sie nicht gepostet ist
            db.exec("UPDATE clips SET status='rejected' WHERE id=? AND id NOT IN (SELECT clip_id FROM uploads)", (old,))
        d = json.loads(r["data"] or "{}")
        if r["feedback"]:
            d.setdefault("revisions", []).append({"at": time.time(), "feedback": r["feedback"], "old_clip": old})
        lib_new = _story_to_library(cfg, r, d)
        db.set_story(r["id"], status="ready", clip_id=cid, feedback=None, data=d,
                     note=spec.get("note", "Video liegt unter Vorschläge"))
        _out({"ok": True, "clip_id": cid, "warning": warn or None, "library_new": lib_new})
    elif cmd == "story-revise":  # Änderungswunsch aus dem Chat (wie das Textfeld in der App)
        r = get(("ready",))
        if not (a.set or "").strip():
            raise SystemExit('--set "Änderungswunsch" angeben')
        if r["clip_id"]:
            db.exec("UPDATE clips SET status='suggested' WHERE id=? AND status='approved'", (r["clip_id"],))
        db.set_story(r["id"], status="revise", feedback=a.set.strip()[:2000], note="Änderungswunsch aus dem Chat")
        _out({"ok": True, "next": "agent story-next → todo revise"})
    elif cmd == "story-fail":
        r = get(("producing",))
        d = json.loads(r["data"] or "{}")
        d["need"] = max(0.0, float(a.min or 0))
        db.set_story(r["id"], status="failed", data=d, note=(a.set or "fehlgeschlagen")[:300])
        _out({"ok": True, "need_extra_credits": d["need"]})
    else:
        raise SystemExit("Unbekannter Story-Befehl")


def run(cfg, db, a):
    cmd, args = a.agent_cmd, a.rest
    if cmd == "status":
        from . import upload as up
        ver = (Path(__file__).parent.parent / "VERSION")
        counts = {r["status"]: r["n"] for r in db.q("SELECT status, COUNT(*) n FROM clips GROUP BY status")}
        counts["posted"] = db.q("SELECT COUNT(DISTINCT clip_id) n FROM uploads")[0]["n"]
        fails = db.q("SELECT * FROM failed ORDER BY failed_at DESC LIMIT 8")
        today = time.time() - 86400
        _out({"version": ver.read_text().strip() if ver.exists() else "?",
              "topics": [{"name": t["name"], "mode": t.get("mode"), "language": t.get("language") or "both",
                          "goals": t.get("goals", ""), "review_min": t.get("review_min", 6),
                          "style": t["inputs"].get("style", ""),
                          "feeds": len(t["inputs"].get("feeds", [])),
                          "search_queries": t["inputs"].get("search_queries", []),
                          "own_profile": C.has_profile(t),
                          "look": {k: C.for_topic(cfg, t)["animated"].get(k) for k in
                                   ("words", "layout", "host_mode", "host1_name", "voice", "voice_de", "tag")}}
                         for t in cfg["topics"]],
              "outputs": [{"name": o["name"], "type": o["type"], "topic": o.get("topic"),
                           "language": o.get("language") or "all", "enabled": o.get("enabled", True),
                           "connected": o["type"] != "youtube" or up.token_path(C.work_dir(cfg), o["name"]).exists(),
                           "channel": o.get("channel_title")} for o in cfg["outputs"]],
              "clips": counts,
              "app_url": (cfg.get("notify") or {}).get("app_url", ""),
              "clips_last_24h": db.q("SELECT COUNT(*) n FROM clips WHERE created_at>?", (today,))[0]["n"],
              "uploads_last_24h": db.q("SELECT COUNT(*) n FROM uploads WHERE uploaded_at>?", (today,))[0]["n"],
              "schedule": cfg.get("schedule"), "require_approval": (cfg.get("upload") or {}).get("require_approval", True),
              "recent_failures": [{"id": r["video_id"], "reason": r["reason"],
                                   "at": time.strftime("%Y-%m-%d %H:%M", time.localtime(r["failed_at"]))} for r in fails]})
    elif cmd == "clips":
        st = a.status or "suggested"
        if st == "posted":
            rows = db.q("SELECT c.* FROM clips c WHERE c.id IN (SELECT clip_id FROM uploads) ORDER BY c.id DESC")
        else:
            rows = db.q("SELECT * FROM clips WHERE status=? AND id NOT IN (SELECT clip_id FROM uploads) "
                        "ORDER BY id DESC", (st,))
        rows = [r for r in rows if not a.topic or r["topic"] == a.topic][:a.limit]
        _out([_clip(db, r) for r in rows])
    elif cmd == "clip":
        r = db.q("SELECT * FROM clips WHERE id=?", (int(args[0]),))
        _out(_clip(db, r[0], full=True) if r else {"error": "nicht gefunden"})
    elif cmd in ("approve", "reject"):
        ids = [int(x) for x in args]
        for i in ids:
            db.set_status(i, "approved" if cmd == "approve" else "rejected")
        _out({"ok": True, cmd + "d": ids})
    elif cmd == "edit":
        cid = int(args[0])
        if a.title:
            db.set_title(cid, a.title[:95])
        if a.hook is not None:
            db.exec("UPDATE clips SET hook=? WHERE id=?", (a.hook[:80], cid))
        if a.hashtags is not None:
            db.exec("UPDATE clips SET hashtags=? WHERE id=?", (a.hashtags, cid))
        _out(_clip(db, db.q("SELECT * FROM clips WHERE id=?", (cid,))[0]))
    elif cmd == "stats":
        from . import learn
        since = time.time() - a.days * 86400
        rows = [r for r in learn.latest(db, a.topic) if r["uploaded_at"] >= since]
        res = []
        for r in rows:
            c = db.q("SELECT id, lang, hook, text FROM clips WHERE id=(SELECT clip_id FROM uploads WHERE id=?)", (r["id"],))
            f = _feat(r)
            res.append({"clip_id": c[0]["id"] if c else None, "to": r["platform"], "remote_id": r["remote_id"],
                        "uploaded": time.strftime("%Y-%m-%d %H:%M", time.localtime(r["uploaded_at"])),
                        "hours_online": round((time.time() - r["uploaded_at"]) / 3600, 1),
                        "title": r["title"], "lang": (c[0]["lang"] if c else None) or "en",
                        "hook": c[0]["hook"] if c else None, "views": r["views"], "likes": r["likes"],
                        "comments": r["comments"], "shares": r["shares"], "saves": r["saves"],
                        "perf": round(learn._perf(r), 2) if r["views"] is not None else None,
                        "seconds": f.get("duration"), "review": (f.get("review") or {}).get("total"),
                        "trend_heat": f.get("heat")})
        res.sort(key=lambda x: -(x["perf"] or 0))
        _out({"uploads": res, "note": "perf = Views/Stunde (max. 7 Tage) + Engagement-Bonus; "
                                      "Statistik wird beim Lauf `track` aktualisiert"})
    elif cmd == "analytics":
        from . import upload as up
        end = time.strftime("%Y-%m-%d")
        start = time.strftime("%Y-%m-%d", time.localtime(time.time() - a.days * 86400))
        res = []
        for o in cfg["outputs"]:
            if o["type"] != "youtube" or (a.to and o["name"] != a.to):
                continue
            own = db.q('SELECT u.remote_id, c.title, c."end"-c.start AS sec FROM uploads u JOIN clips c ON c.id=u.clip_id '
                       "WHERE u.platform=? ORDER BY u.uploaded_at DESC LIMIT ?", (f"youtube:{o['name']}", a.limit))
            info = {r["remote_id"]: r for r in own if not args or r["remote_id"] in args}
            if not info:
                continue
            try:
                rows = up.analytics(up.analytics_client(C.work_dir(cfg), o["name"]), list(info), start, end)
            except Exception as ex:  # noqa: BLE001
                res.append({"to": o["name"], "error": str(ex)[:600]})
                continue
            res.append({"to": o["name"], "ohne_daten": [i for i in info if i not in {r["video"] for r in rows}],
                        "videos": [{"title": info[r["video"]]["title"], "seconds": round(info[r["video"]]["sec"] or 0), **r}
                                   for r in rows]})
        _out(res)
    elif cmd == "comments":
        from . import upload as up
        outs = [o for o in cfg["outputs"] if o["type"] == "youtube" and (not a.to or o["name"] == a.to)]
        res = []
        for o in outs:
            ids = [u["remote_id"] for u in db.q("SELECT remote_id FROM uploads WHERE platform=? "
                                                 "ORDER BY uploaded_at DESC LIMIT 15", (f"youtube:{o['name']}",))]
            if not ids:
                continue
            try:
                yt = up.edit_client(C.work_dir(cfg), o["name"])
            except Exception as ex:  # noqa: BLE001
                res.append({"to": o["name"], "error": str(ex)[:200]})
                continue
            for vid in ids:
                try:
                    r = yt.commentThreads().list(part="snippet", videoId=vid, maxResults=a.limit,
                                                 order="time", textFormat="plainText").execute()
                except Exception as ex:  # noqa: BLE001
                    res.append({"to": o["name"], "video": vid, "error": str(ex)[:150]})
                    continue
                for it in r.get("items", []):
                    s = it["snippet"]["topLevelComment"]["snippet"]
                    res.append({"to": o["name"], "video": vid, "author": s.get("authorDisplayName"),
                                "text": s.get("textDisplay"), "likes": s.get("likeCount"),
                                "at": s.get("publishedAt"), "replies": it["snippet"].get("totalReplyCount"),
                                "url": f"https://www.youtube.com/watch?v={vid}&lc={it['id']}"})
        _out(res)
    elif cmd in ("goals", "style", "feeds", "queries", "language"):
        t = _topic(cfg, a.topic)
        inp = t["inputs"]
        changed = False
        if cmd == "goals":
            if a.set is not None:
                t["goals"], changed = a.set.strip()[:1500], True
            if a.min is not None:
                t["review_min"], changed = max(0.0, min(9.0, a.min)), True
            res = {"goals": t.get("goals", ""), "review_min": t.get("review_min", 6)}
        elif cmd == "style":
            if a.set is not None:
                inp["style"], changed = a.set.strip()[:1500], True
            res = {"style": inp.get("style", "")}
        elif cmd == "language":
            if a.set in ("both", "en", "de"):
                t["language"], changed = a.set, True
            res = {"language": t.get("language") or "both"}
        elif cmd == "feeds":
            inp.setdefault("feeds", [])
            if a.add:
                if a.add not in [f["url"] for f in inp["feeds"]]:
                    inp["feeds"].append({"url": a.add, "label": a.label or ""})
                    changed = True
            if a.remove:
                n = len(inp["feeds"])
                inp["feeds"] = [f for f in inp["feeds"] if f["url"] != a.remove]
                changed = len(inp["feeds"]) != n
            res = {"feeds": inp["feeds"]}
        else:
            q = inp.setdefault("search_queries", [])
            if a.add and a.add not in q:
                q.append(a.add)
                changed = True
            if a.remove and a.remove in q:
                q.remove(a.remove)
                changed = True
            res = {"search_queries": q}
        if changed:
            C.save(cfg)
        _out({"topic": t["name"], "saved": changed, **res})
    elif cmd == "output":
        o = C.output(cfg, args[0]) if args else None
        if not o:
            raise SystemExit(json.dumps({"error": "Kanal nicht gefunden", "outputs": [x["name"] for x in cfg["outputs"]]}))
        if a.language in ("en", "de", "all"):
            o["language"] = "" if a.language == "all" else a.language
            C.save(cfg)
        _out({"name": o["name"], "language": o.get("language") or "all"})
    elif cmd in ("scripts", "script", "script-approve", "script-reject", "script-review"):
        def row(r, full=False):
            data, idea = json.loads(r["data"] or "{}"), json.loads(r["idea"] or "{}")
            scs = data.get("scripts") or {}
            d = {"id": r["id"], "topic": r["topic"], "status": r["status"], "score": r["score"], "note": r["note"],
                 "story": r["title"], "source": idea.get("channel"), "url": idea.get("url"),
                 "trend_heat": idea.get("heat"),
                 "created": time.strftime("%Y-%m-%d %H:%M", time.localtime(r["created_at"] or 0)),
                 "review": json.loads(r["review"]) if r["review"] else None,
                 "titles": {lg: sc.get("title") for lg, sc in scs.items()}}
            if full:
                d.update(summary=idea.get("description", "")[:1500], facts=data.get("facts"),
                         scripts={lg: {k: sc.get(k) for k in ("title", "hook", "script", "hashtags", "entities")}
                                  for lg, sc in scs.items()})
            return d
        if cmd == "scripts":
            _out([row(r) for r in db.scripts(a.topic, a.status or ("pool", "approved"), a.limit)])
        elif cmd == "script":
            r = db.script(int(args[0]))
            _out(row(r, True) if r else {"error": "nicht gefunden"})
        elif cmd == "script-review":
            r = db.script(int(args[0]))
            if not r or not a.file:
                raise SystemExit(json.dumps({"error": "ID und --file nötig"}))
            rv = json.loads(Path(a.file).read_text())
            try:
                rv = {k: float(rv[k]) for k in ("hook", "virality", "sense", "goal_fit")} | {
                    "verdict": str(rv.get("verdict", ""))[:200],
                    "problems": [str(x)[:200] for x in rv.get("problems", [])][:5], "by": "claude"}
            except (KeyError, TypeError, ValueError):
                raise SystemExit(json.dumps({"error": "review braucht hook, virality, sense, goal_fit (1-10)"}))
            rv["total"] = round(0.25 * rv["hook"] + 0.3 * rv["virality"] + 0.3 * rv["sense"] + 0.15 * rv["goal_fit"], 1)
            db.set_script(r["id"], review=rv, score=rv["total"])
            _out(row(db.script(r["id"])))
        else:
            ids = [int(x) for x in args]
            for i in ids:
                db.set_script(i, status="approved" if cmd == "script-approve" else "rejected",
                              note="von Claude " + ("freigegeben" if cmd == "script-approve" else "abgelehnt"))
            _out({"ok": True, cmd: ids})
    elif cmd == "sources":
        from . import news
        t = _topic(cfg, a.topic)
        _out({"topic": t["name"], "sources": news.source_report(db, t),
              "suggested_not_used": {k: v for k, v in news.SUGGESTED.items()
                                     if v not in [f["url"] for f in t["inputs"].get("feeds", [])]}})
    elif cmd == "benchmark":
        from . import benchmark
        t = _topic(cfg, a.topic)
        if a.check:
            import contextlib
            import io
            with contextlib.redirect_stdout(io.StringIO()):
                b = benchmark.analyze(cfg, db, t)
        else:
            b = benchmark.load(cfg, t["name"])
        _out({"topic": t["name"], "used_for_scripts": t.get("benchmark_use", True), "benchmark": b,
              "prompt_block": benchmark.prompt_block(cfg, t)})
    elif cmd == "niches":
        from . import niches
        if a.check:
            import contextlib
            import io
            with contextlib.redirect_stdout(io.StringIO()):
                r = niches.run(cfg, log=lambda *_: None)
        else:
            r = niches.load(cfg)
        _out(r or {"rows": [], "hint": "Noch keine Auswertung – mit --check starten (ca. 3.100 YouTube-Einheiten)."})
    elif cmd == "benchmark-rules":
        from . import benchmark
        t = _topic(cfg, a.topic)
        j = json.loads(Path(a.file).read_text())
        rules = [str(x).strip()[:220] for x in (j.get("rules") if isinstance(j, dict) else j) or [] if str(x).strip()][:6]
        b = benchmark.load(cfg, t["name"]) or {"at": time.time(), "topic": t["name"], "features": {}, "top": [],
                                                 "own": [], "lessons": {}}
        b["claude"] = {"rules": rules, "at": time.time()}
        benchmark.save(cfg, t["name"], b)
        _out({"ok": True, "rules": rules})
    elif cmd == "ideas":
        from . import animated
        t = _topic(cfg, a.topic)
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):  # Fortschrittsausgaben nicht ins JSON mischen
            ideas = animated.collect_ideas(cfg, db, t)
        recent = animated.recent_titles(db, t)
        keep = ideas[:max(a.limit, 1)]
        cache = C.work_dir(cfg) / "agent" / "ideas.json"
        cache.parent.mkdir(parents=True, exist_ok=True)
        old = {}
        try:
            old = json.loads(cache.read_text())
        except (OSError, ValueError):
            pass
        old.update({i["id"]: i for i in keep})
        cache.write_text(json.dumps(old, ensure_ascii=False, default=str)[:5_000_000])
        _out({"topic": t["name"], "language": t.get("language") or "both", "goals": t.get("goals", ""),
              "ideas": [{"idea_id": i["id"], "title": i["title"], "source": i.get("channel"), "url": i.get("url"),
                         "summary": (i.get("description") or "")[:600], "kind": i.get("kind", "video"),
                         "views": i.get("views"), "trend_heat": i.get("heat"), "trend_why": i.get("heat_why"),
                         "already_done": next((r for r in recent if animated.same_story(i["title"], r)), None)}
                        for i in keep],
              "log": buf.getvalue()[-1500:]})
    elif cmd.startswith("library"):
        from . import library as L
        if cmd == "library":
            hits = L.search(cfg, a.set or "", a.status)
            _out({"count": len(hits), "dir": str(L.root(cfg)), "items": hits[:a.limit],
                  "hint": "Datei = Pfad relativ zu data/; in cut.json z. B. ../../../<file> (work_dir liegt in "
                          "data/agent/stories/<id>/). Vor jeder Higgsfield-Erzeugung hier suchen."})
        elif cmd == "library-sync":
            _out(L.sync_seed(cfg))
        elif cmd == "library-add":
            spec = json.loads(Path(a.file or "").read_text())
            src = spec.pop("file", None)
            if src:
                base = C.work_dir(cfg).resolve()
                p_ = (base / src).resolve()
                if base not in p_.parents or not p_.exists():
                    raise SystemExit("file muss im Datenordner liegen und existieren")
                src = p_
            it, new = L.add(cfg, spec, src)
            _out({"ok": True, "new": new, "item": it})
        else:
            raise SystemExit("library [--set SUCHE] [--status video|music|sfx] | library-sync | library-add --file X.json")
    elif cmd.startswith("stor"):
        _stories(cfg, db, a, cmd, args)
    elif cmd == "add-video":
        from . import ingest
        t = _topic(cfg, a.topic)
        if not a.file:
            raise SystemExit("--file VIDEO.json angeben")
        spec = json.loads(Path(a.file).read_text())
        if not spec.get("video"):
            raise SystemExit("Feld \"video\" fehlt (Pfad relativ zu data/ oder https-Link)")
        try:
            vid, raw = ingest.fetch(cfg, t["name"], spec["video"])
            cid, warn = ingest.add(cfg, db, vid, raw, t["name"], spec.get("title", ""),
                                   spec.get("description", ""), spec.get("hashtags", ""), spec.get("lang"),
                                   spec.get("synthetic", True), spec.get("pinned_comment", ""), spec.get("tags", ""),
                                   spec.get("thumbnail", ""))
        except (ValueError, OSError) as e:
            _out({"ok": False, "error": str(e)})
            return
        _out({"ok": True, "clip_id": cid, "status": "suggested", "warning": warn or None,
              "next": "Nutzer prüft und gibt in der App frei (Reiter Vorschläge)."})
    elif cmd == "produce":
        import hashlib
        from . import animated
        t = _topic(cfg, a.topic)
        if not a.file:
            raise SystemExit("--file SKRIPT.json angeben")
        spec = json.loads(Path(a.file).read_text())
        idea = spec.get("idea")
        if not idea and spec.get("idea_id"):
            try:
                idea = json.loads((C.work_dir(cfg) / "agent" / "ideas.json").read_text()).get(spec["idea_id"])
            except (OSError, ValueError):
                idea = None
            if not idea:
                raise SystemExit(json.dumps({"error": f"idea_id {spec['idea_id']} unbekannt – erst `agent ideas` "
                                             "ausführen oder \"idea\" mit title/url/summary angeben"}))
        if not idea or not idea.get("title"):
            raise SystemExit(json.dumps({"error": "idea (title, url, summary) oder idea_id fehlt"}))
        idea = {"id": idea.get("id") or "claude_" + hashlib.sha1((idea.get("url") or idea["title"]).encode()).hexdigest()[:12],
                "title": idea["title"], "channel": idea.get("channel") or idea.get("source") or "Claude-Recherche",
                "description": idea.get("description") or idea.get("summary") or "", "url": idea.get("url") or "",
                "views": int(idea.get("views") or 0), "kind": idea.get("kind") or "news",
                **{k: idea[k] for k in ("heat", "heat_why") if k in idea}}
        scripts = {lg: spec[lg] for lg in ("en", "de") if isinstance(spec.get(lg), dict)}
        if not scripts:
            raise SystemExit(json.dumps({"error": "mindestens \"en\" oder \"de\" Skript angeben"}))
        rv = spec.get("review")
        if isinstance(rv, dict):
            try:
                rv = {k: float(rv[k]) for k in ("hook", "virality", "sense", "goal_fit")} | {
                    "total": float(rv.get("total") or round(0.25 * float(rv["hook"]) + 0.3 * float(rv["virality"])
                                                            + 0.3 * float(rv["sense"]) + 0.15 * float(rv["goal_fit"]), 1)),
                    "verdict": str(rv.get("verdict", ""))[:200], "by": "claude"}
            except (KeyError, TypeError, ValueError):
                raise SystemExit(json.dumps({"error": "review braucht hook, virality, sense, goal_fit (1-10)"}))
        else:
            rv = None
        _, duo, _ = animated.hosts(cfg, db, t)
        try:
            norm = {lg: animated.normalize_script(sc, idea["title"], duo) for lg, sc in scripts.items()}
        except ValueError as ex:
            raise SystemExit(json.dumps({"error": str(ex)}, ensure_ascii=False))
        if a.check:
            _out({"ok": True, "idea": idea, "duo": duo, "review": rv,
                  "scripts": {lg: {"title": n["title"], "words": len(n["script"].split()), "scenes": len(n["scenes"]),
                                   "est_seconds": round(len(n["script"].split()) / 2.6)} for lg, n in norm.items()}})
            return
        n = animated.produce_scripts(cfg, db, t, idea, scripts, rv)
        ids = [r["id"] for r in db.q("SELECT id FROM clips WHERE source_id=? ORDER BY id DESC LIMIT ?", (idea["id"], n))]
        _out({"ok": True, "made": n, "clip_ids": ids, "status": "suggested – zur Freigabe in der App / Skill shorts-pruefen"})
    elif cmd == "run":
        from . import pipeline
        pipeline.run_inputs(cfg, db, a.topic)
    elif cmd == "post":
        from . import pipeline
        if not args or not a.to:
            raise SystemExit("post ID --to KANAL")
        pipeline.upload(cfg, db, a.to, clip_ids=[int(args[0])])
    elif cmd == "describe":
        from . import upload as up
        if not args or not a.to or not a.file:
            raise SystemExit("describe VIDEO_ID --to KANAL --file TEXTE.json")
        spec = json.loads(Path(a.file).read_text(encoding="utf-8"))
        tags = spec.get("tags")
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
        if tags is None and spec.get("description") is None:
            raise SystemExit("TEXTE.json braucht description und/oder tags")
        try:
            old = up.set_texts(up.edit_client(C.work_dir(cfg), a.to), args[0], spec.get("description"), tags)
            _out({"ok": True, "video": args[0], "vorher": old})
        except Exception as e:  # noqa: BLE001
            _out({"ok": False, "error": str(e)[:500]})
    elif cmd == "thumbnail":
        from . import ingest, upload as up
        if not args or not a.to or not a.file:
            raise SystemExit("thumbnail VIDEO_ID --to KANAL --file BILD.jpg")
        try:
            up.set_thumbnail(up.youtube_client(C.work_dir(cfg), a.to, interactive=False), args[0],
                             ingest.check_image(cfg, a.file))
            _out({"ok": True, "video": args[0]})
        except Exception as e:  # noqa: BLE001
            _out({"ok": False, "error": str(e)[:500]})
    else:
        raise SystemExit(__doc__)
