---
name: neues-projekt
description: Ideen-Agent - richtet für eine neue Idee ein eigenes Projekt ein wie Immobilien-Agent und T-Shirts - Ordner auf dem Oracle-Server unter /home/ubuntu, privates GitHub-Repo, eigene Remote-Control-Instanz in tmux, damit es in der Claude-App als eigene Gruppe erscheint. Nutzen bei "Ich hab eine Idee", "Neues Projekt", "Leg ein Projekt für … an", "Richte mir … ein".
---

# Neues Projekt aus einer Idee

Läuft auf dem Server (Oracle, Nutzer `ubuntu`). Der Shorts-Autopilot-Ordner bleibt dabei unberührt:
kein `git`-Befehl, keine Datei darin ändern, das tmux-Fenster von Short Pilot nicht anfassen.

## 0. Erst der Ideen-Check

Bei einer Geschäftsidee (etwas, wofür Kunden zahlen sollen) zuerst den Skill `ideen-check` ausführen.
Ergebnis und Ampel zeigen. Nur wenn der Nutzer danach ausdrücklich weitermachen will, geht es mit Schritt 1 weiter.
Reine Privat- oder Lernprojekte brauchen den Check nicht.

## 1. Idee klären (kurz)

Nur fragen, was fehlt:
- **Projektname** für den Ordner, z. B. `Immobilien-Agent`, `T-Shirts` → Ordner `/home/ubuntu/<Name>`.
  Repo-Name daraus in Kleinbuchstaben mit Bindestrichen (`immobilien-agent`), tmux-Fenster genauso.
- **Worum geht es** in 1–3 Sätzen (kommt in die CLAUDE.md).

Prüfen, dass `/home/ubuntu/<Name>` und das tmux-Fenster noch nicht existieren (`tmux list-windows -t claude`).
Gibt es das schon: Bescheid sagen, nichts überschreiben.

Dann den Plan in einem Satz zeigen (Ordner, privates Repo, tmux-Fenster) und auf ein OK warten.

## 2. Ordner anlegen

```bash
mkdir -p /home/ubuntu/<Name> && cd /home/ubuntu/<Name>
```

`CLAUDE.md` schreiben, nach dem Muster der anderen Projekte:
- Nutzer spricht Deutsch; Antworten auf Deutsch.
- Worum es geht (aus Schritt 1).
- Geheimes (`.env`, Schlüssel, Tokens, `data/`) nie ausgeben, nie committen.
- Öffentlich Wirksames (Posten, Veröffentlichen, Geld ausgeben) nur nach ausdrücklichem OK.

`.gitignore` mit mindestens: `.env`, `*.key`, `*.pem`, `config.yaml`, `data/`, `.venv/`, `node_modules/`, `__pycache__/`.

```bash
git init -b main && git add -A && git commit -m "Projekt angelegt"
```

## 3. Privates GitHub-Repo

`gh auth status` prüfen.
- **gh angemeldet:** `gh repo create <repo-name> --private --source=. --remote=origin --push`
- **nicht angemeldet:** Dem Nutzer den Link geben: `https://github.com/new?name=<repo-name>&visibility=private`
  (leer anlegen, ohne README). Danach `git remote add origin https://github.com/<besitzer>/<repo-name>.git`
  und `git push -u origin main`. Fehlen Zugangsdaten für den Push: einmalig `gh auth login` (Gerätecode-Variante,
  der Nutzer bestätigt am Handy) vorschlagen und danach `gh auth setup-git`. Nie ein Token in den Chat holen.

Immer **privat**. Vor dem Push mit `git status` / `git ls-files` prüfen, dass nichts Geheimes dabei ist.

## 4. Remote Control für den Ordner starten

In der bestehenden tmux-Sitzung `claude` ein neues Fenster neben den anderen öffnen:

```bash
tmux new-window -a -t claude -n <fenstername> -c /home/ubuntu/<Name> 'claude remote-control'
sleep 8; tmux capture-pane -p -t claude:<fenstername> | grep -v '^$' | tail -12
```

Fragt es „Is this a project you created or one you trust?“ für genau diesen Ordner, ist das unser
eben angelegter Ordner: mit `tmux send-keys -t claude:<fenstername> y Enter` bestätigen und erneut prüfen.
Wird die Bestätigung von der Rechteprüfung blockiert: dem Nutzer sagen, er soll `tmux attach -t claude`,
zum Fenster wechseln (Strg+b, Fensternummer), `y` + Enter, und mit Strg+b, d wieder raus (nicht `exit`,
das beendet Remote Control).

Zum Schluss `tmux select-window -t claude:0`, damit Short Pilot vorne bleibt.

## 5. Abschluss

Kurz melden:
- Ordner, Repo-Link (privat), tmux-Fenster.
- In der Claude-App erscheint der Server-Eintrag **„<Name>“**; dort eine neue Sitzung starten.
- Nach einem Server-Neustart müssen die tmux-Fenster wie bei Short Pilot neu gestartet werden
  (Autostart nur auf Wunsch einrichten).
