#!/usr/bin/env python3
"""Eigene globale Skills aus global-skills/ nach ~/.claude/skills/ übernehmen.

Läuft automatisch über deploy/tools.sh: bei „Update installieren“, deploy/update.sh, install.sh und nachts. Übernommen werden NUR die Skills, die in
global-skills/auto-sync.txt stehen: eigene Skills ohne fremde Pakete. Skills mit fremden Paketen
(design-vorlagen, rechts-assistent, vermarktung, ponytail) richtet weiterhin eine geprüfte Sitzung ein.

Sicher: nur normale Textdateien aus dem eigenen, gemergten Repo, keine Links, keine Ordner außerhalb von
~/.claude/skills/<name>/, nichts wird gelöscht, kein Netzwerk. Wurde eine Datei dort von Hand geändert, bleibt die
alte Fassung als <datei>.bak erhalten.
"""
import re
import shutil
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
QUELLE = APP / "global-skills"
ZIEL = Path.home() / ".claude" / "skills"
ENDUNGEN = {".md", ".py", ".txt", ".json"}
MAX_BYTES = 512 * 1024
GESPERRT = {"design-vorlagen", "rechts-assistent", "vermarktung", "ponytail"}  # fremde Pakete, nie automatisch


def namen():
    datei = QUELLE / "auto-sync.txt"
    if not datei.exists():
        return []
    out = []
    for zeile in datei.read_text(encoding="utf-8").splitlines():
        n = zeile.split("#", 1)[0].strip()
        if n and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", n) and n not in GESPERRT:
            out.append(n)
    return out


def sync():
    berichte = []
    for name in namen():
        src = QUELLE / name
        if not (src / "SKILL.md").is_file() or src.is_symlink():
            berichte.append(f"⚠ {name}: keine SKILL.md, übersprungen")
            continue
        dst = ZIEL / name
        if ZIEL.is_symlink() or dst.is_symlink():
            berichte.append(f"⚠ {name}: Zielordner ist ein Link, übersprungen")
            continue
        basis = dst.resolve()
        neu = 0
        for f in sorted(src.rglob("*")):
            rel = f.relative_to(src)
            if f.is_symlink() or not f.is_file() or f.suffix not in ENDUNGEN or f.stat().st_size > MAX_BYTES \
                    or any(p.startswith(".") or p == "__pycache__" for p in rel.parts):
                continue
            z = dst / rel
            kette = [z, *[p for p in z.parents if p == dst or dst in p.parents]]
            if any(p.is_symlink() for p in kette) or basis not in z.resolve().parents:
                berichte.append(f"⚠ {name}/{rel}: Link im Ziel, übersprungen")
                continue
            if z.exists():
                alt = z.read_bytes()
                if alt == f.read_bytes():
                    continue
                z.with_name(z.name + ".bak").write_bytes(alt)
            z.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, z)
            neu += 1
        berichte.append(f"✓ {name}: {neu} Datei(en) aktualisiert" if neu else f"✓ {name}: aktuell")
    return berichte


if __name__ == "__main__":
    try:
        for b in sync() or ["(keine Skills in global-skills/auto-sync.txt)"]:
            print("🧩 Skill " + b)
    except Exception as e:  # noqa: BLE001 – ein Skill-Fehler darf das Update nie stoppen
        print(f"⚠ Skills nicht übernommen: {e}")
    sys.exit(0)
