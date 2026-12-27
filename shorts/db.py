"""SQLite-Speicher für Quellen, Clips, Uploads und Statistik-Snapshots."""
import json
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
  video_id TEXT PRIMARY KEY, title TEXT, channel TEXT, license TEXT,
  url TEXT, views INTEGER, processed_at REAL
);
CREATE TABLE IF NOT EXISTS clips (
  id INTEGER PRIMARY KEY AUTOINCREMENT, source_id TEXT, path TEXT,
  start REAL, end REAL, title TEXT, text TEXT, score REAL,
  features TEXT, created_at REAL
);
CREATE TABLE IF NOT EXISTS uploads (
  id INTEGER PRIMARY KEY AUTOINCREMENT, clip_id INTEGER, platform TEXT,
  remote_id TEXT, uploaded_at REAL
);
CREATE TABLE IF NOT EXISTS failed (
  video_id TEXT PRIMARY KEY, failed_at REAL, reason TEXT
);
CREATE TABLE IF NOT EXISTS scripts (
  id INTEGER PRIMARY KEY AUTOINCREMENT, idea_id TEXT, topic TEXT, title TEXT, idea TEXT, data TEXT,
  review TEXT, score REAL, status TEXT, note TEXT, created_at REAL, updated_at REAL
);
CREATE TABLE IF NOT EXISTS stories (
  id INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT, title TEXT, data TEXT, status TEXT, feedback TEXT,
  clip_id INTEGER, credits_est REAL, credits_used REAL DEFAULT 0, note TEXT,
  created_at REAL, updated_at REAL, approved_at REAL, started_at REAL
);
CREATE TABLE IF NOT EXISTS stats (
  upload_id INTEGER, fetched_at REAL, views INTEGER, likes INTEGER,
  comments INTEGER, shares INTEGER, saves INTEGER
);
"""


class DB:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(path)
        self.con.row_factory = sqlite3.Row
        self.con.executescript(SCHEMA)
        cols = [r[1] for r in self.con.execute("PRAGMA table_info(clips)")]
        if "topic" not in cols:
            self.con.execute("ALTER TABLE clips ADD COLUMN topic TEXT")
            self.con.commit()
        if "status" not in cols:  # Freigabe-Status: suggested | approved | rejected
            self.con.execute("ALTER TABLE clips ADD COLUMN status TEXT DEFAULT 'suggested'")
            self.con.commit()
        if "hashtags" not in cols:  # z. B. von der KI vorgeschlagene Hashtags (animierte Shorts)
            self.con.execute("ALTER TABLE clips ADD COLUMN hashtags TEXT")
            self.con.commit()
        if "hook" not in cols:
            self.con.execute("ALTER TABLE clips ADD COLUMN hook TEXT")
            self.con.commit()
        if "lang" not in cols:  # Sprache des Clips (en/de) – Kanäle können nur eine Sprache bekommen
            self.con.execute("ALTER TABLE clips ADD COLUMN lang TEXT")
            self.con.commit()
        scols = [r[1] for r in self.con.execute("PRAGMA table_info(sources)")]
        if "local_path" not in scols:  # Originalvideo (für Nachschneiden; wird später aufgeräumt)
            self.con.execute("ALTER TABLE sources ADD COLUMN local_path TEXT")
            self.con.commit()

    def q(self, sql, args=()):
        return self.con.execute(sql, args).fetchall()

    def exec(self, sql, args=()):
        cur = self.con.execute(sql, args)
        self.con.commit()
        return cur.lastrowid

    def source_done(self, vid, topic=None):
        if topic is None:
            return bool(self.q("SELECT 1 FROM sources WHERE video_id=?", (vid,)))
        return bool(self.q("SELECT 1 FROM clips WHERE source_id=? AND topic=?", (vid, topic)))

    def add_source(self, info, license_, local_path=None):
        self.exec("INSERT OR REPLACE INTO sources (video_id,title,channel,license,url,views,"
                  "processed_at,local_path) VALUES (?,?,?,?,?,?,?,?)", (
            info["id"], info.get("title"), info.get("channel") or info.get("uploader"),
            license_, info.get("webpage_url"), info.get("view_count"), time.time(),
            str(local_path) if local_path else None))

    def add_clip(self, source_id, path, c, topic=None, lang=None):
        return self.exec(
            "INSERT INTO clips (source_id,path,start,end,title,text,score,features,created_at,topic,hook,lang)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (source_id, str(path), c["start"], c["end"], c["title"], c["text"],
             c["score"], json.dumps(c["features"]), time.time(), topic, c.get("hook"), lang))

    def pending_clips(self, platform, require_approval=True, topic=None, lang=None):
        """lang: nur Clips dieser Sprache (Clips ohne Sprachangabe gelten als Englisch)."""
        # fertig hochgeladene Videos (Story-Shorts u. ä.) brauchen immer deine Freigabe
        cond = ("c.status='approved'" if require_approval else
                "(c.status='approved' OR (c.status!='rejected' AND COALESCE(c.features,'') NOT LIKE '%\"format\": \"upload\"%'))")
        args = ()
        if topic:
            cond += " AND c.topic=?"
            args += (topic,)
        if lang in ("en", "de"):
            cond += " AND COALESCE(c.lang,'en')=?"
            args += (lang,)
        args += (platform,)
        return self.q(
            "SELECT c.*, s.title AS src_title, s.channel AS src_channel, s.url AS src_url,"
            " s.license AS src_license FROM clips c JOIN sources s ON s.video_id=c.source_id"
            f" WHERE {cond} AND c.id NOT IN (SELECT clip_id FROM uploads WHERE platform=?)"
            " ORDER BY c.score DESC", args)

    # ---------------------------------------------------------- Skript-Liste (Backlog vor der Produktion)
    # status: pool (bewertet, wartet) | approved (freigegeben) | rejected | produced | expired | failed
    def add_script(self, topic, idea, data, review, status="pool", note=""):
        score = (review or {}).get("total") if review else None
        now = time.time()
        return self.exec("INSERT INTO scripts (idea_id,topic,title,idea,data,review,score,status,note,created_at,updated_at)"
                         " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                         (idea["id"], topic, idea["title"], json.dumps(idea, default=str), json.dumps(data),
                          json.dumps(review) if review else None, score, status, note, now, now))

    def scripts(self, topic=None, status=None, limit=200):
        cond, args = [], []
        if topic:
            cond.append("topic=?")
            args.append(topic)
        if status:
            st = [status] if isinstance(status, str) else list(status)
            cond.append("status IN (" + ",".join("?" * len(st)) + ")")
            args += st
        where = (" WHERE " + " AND ".join(cond)) if cond else ""
        return self.q(f"SELECT * FROM scripts{where} ORDER BY COALESCE(score,0) DESC, created_at DESC LIMIT ?",
                      (*args, limit))

    def script(self, sid):
        r = self.q("SELECT * FROM scripts WHERE id=?", (sid,))
        return r[0] if r else None

    def set_script(self, sid, **kw):
        kw["updated_at"] = time.time()
        for k in ("data", "review", "idea"):
            if k in kw and not isinstance(kw[k], str) and kw[k] is not None:
                kw[k] = json.dumps(kw[k])
        sets = ",".join(f"{k}=?" for k in kw)
        self.exec(f"UPDATE scripts SET {sets} WHERE id=?", (*kw.values(), sid))

    def script_known(self, idea_id, topic):
        return bool(self.q("SELECT 1 FROM scripts WHERE idea_id=? AND topic=?", (idea_id, topic)))

    # ---------------------------------------------------------- Story-Shorts (Claude + Higgsfield)
    # status: proposed (wartet auf dich) | approved (= Kosten-OK) | producing | ready (Video als Vorschlag)
    #         | revise (Änderungswünsche) | rejected | failed
    def add_story(self, topic, title, data, credits_est):
        now = time.time()
        return self.exec("INSERT INTO stories (topic,title,data,status,credits_est,credits_used,created_at,updated_at)"
                         " VALUES (?,?,?,?,?,0,?,?)", (topic, title, json.dumps(data), "proposed", credits_est, now, now))

    def stories(self, topic=None, status=None, limit=100):
        cond, args = [], []
        if topic:
            cond.append("topic=?")
            args.append(topic)
        if status:
            st = [status] if isinstance(status, str) else list(status)
            cond.append("status IN (" + ",".join("?" * len(st)) + ")")
            args += st
        where = (" WHERE " + " AND ".join(cond)) if cond else ""
        return self.q(f"SELECT * FROM stories{where} ORDER BY id DESC LIMIT ?", (*args, limit))

    def story(self, sid):
        r = self.q("SELECT * FROM stories WHERE id=?", (sid,))
        return r[0] if r else None

    def set_story(self, sid, **kw):
        kw["updated_at"] = time.time()
        if "data" in kw and not isinstance(kw["data"], str):
            kw["data"] = json.dumps(kw["data"])
        sets = ",".join(f"{k}=?" for k in kw)
        self.exec(f"UPDATE stories SET {sets} WHERE id=?", (*kw.values(), sid))

    def stories_started_since(self, ts):
        return self.q("SELECT COUNT(*) n FROM stories WHERE started_at>?", (ts,))[0]["n"]

    def add_failed(self, vid, reason):
        self.exec("INSERT OR REPLACE INTO failed VALUES (?,?,?)", (vid, time.time(), str(reason)[:300]))

    def recently_failed(self, vid, days=7):
        return bool(self.q("SELECT 1 FROM failed WHERE video_id=? AND failed_at>?",
                           (vid, time.time() - days * 86400)))

    def set_status(self, clip_id, status):
        self.exec("UPDATE clips SET status=? WHERE id=?", (status, clip_id))

    def set_title(self, clip_id, title):
        self.exec("UPDATE clips SET title=? WHERE id=?", (title, clip_id))

    def add_upload(self, clip_id, platform, remote_id):
        return self.exec("INSERT INTO uploads (clip_id,platform,remote_id,uploaded_at)"
                         " VALUES (?,?,?,?)", (clip_id, platform, remote_id, time.time()))

    def add_stats(self, upload_id, s):
        self.exec("INSERT INTO stats VALUES (?,?,?,?,?,?,?)", (
            upload_id, time.time(), s.get("views", 0), s.get("likes", 0),
            s.get("comments", 0), s.get("shares", 0), s.get("saves", 0)))
