"""Shorts Autopilot – Kommandozeile.  Bequemer: `python app.py` (Web-Oberfläche).

  python main.py inputs [--topic NAME]   # Eingänge (aller Themen) verarbeiten → Clips
  python main.py process URL|DATEI [--own]
  python main.py upload [--to NAME]      # an alle aktiven Ausgänge (oder einen)
  python main.py connect NAME            # YouTube-Ausgang per Login verbinden
  python main.py track | report | auto
  python main.py export-secrets          # Werte für GitHub-Actions-Secrets anzeigen
"""
import argparse
import sys

from shorts import config as C
from shorts import learn, pipeline
from shorts.db import DB


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("cmd", choices=["inputs", "process", "upload", "connect", "track", "report", "auto", "export-secrets"])
    ap.add_argument("src", nargs="?")
    ap.add_argument("--own", action="store_true", help="Video gehört dir / du hast die Rechte")
    ap.add_argument("--to", help="nur an diesen Ausgang hochladen")
    ap.add_argument("--topic", help="nur dieses Thema verarbeiten / Clip diesem Thema zuordnen")
    ap.add_argument("--config", default="config.yaml")
    a = ap.parse_args()
    cfg = C.load(a.config)
    db = DB(C.work_dir(cfg) / "shorts.db")

    if a.cmd == "process":
        if not a.src:
            sys.exit("URL oder Datei angeben.")
        pipeline.process(cfg, db, a.src, "own" if a.own else "cc",
                         a.topic or (cfg["topics"][0]["name"] if cfg["topics"] else None))
    if a.cmd == "connect":
        from shorts import upload as up
        if not a.src:
            sys.exit("Name des YouTube-Ausgangs angeben.")
        yt = up.youtube_client(C.work_dir(cfg), a.src)
        print("Verbunden mit:", up.youtube_channel_title(yt))
    if a.cmd == "export-secrets":
        import json
        from pathlib import Path
        from shorts import upload as up
        wd = C.work_dir(cfg)
        toks = {p.stem[len("youtube_"):]: json.loads(p.read_text())
                for p in (wd / "tokens").glob("youtube_*.json")}
        print("── CONFIG_YAML ──\n" + Path(a.config).read_text())
        print("── CLIENT_SECRET_JSON ──\n" + up.client_secret_path(wd).read_text())
        print("── YT_TOKENS_JSON ──\n" + json.dumps(toks))
    if a.cmd in ("inputs", "auto"):
        pipeline.run_inputs(cfg, db, a.topic)
    if a.cmd in ("upload", "auto"):
        pipeline.upload(cfg, db, a.to)
    if a.cmd in ("track", "auto"):
        pipeline.track(cfg, db)
    if a.cmd == "auto":
        from shorts import storage
        storage.cleanup(cfg, db)
    if a.cmd in ("report", "auto"):
        print(learn.report(db, a.topic))


if __name__ == "__main__":
    main()
