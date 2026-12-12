# Shorts Autopilot – Hinweise für Claude Code

- Nutzer spricht Deutsch; Antworten auf Deutsch.
- Kanal: „AI&Robotics“ (@AIRoboticsShorts), animierte KI-/Robotik-News-Shorts auf Englisch und Deutsch.
- Kanal-Verwaltung über Skills in `.claude/skills/` (kanal-status, shorts-pruefen, kanal-analyse, kommentare).
  Sie nutzen `python3 main.py agent …` (JSON). Hilfe: `python3 main.py agent help`.
- Die Web-App läuft als systemd-Dienst (Port 8080). `config.yaml`, `data/`, Tokens und Schlüssel sind geheim:
  nie ausgeben, nie committen.
- Alles, was öffentlich wirkt (Freigeben, Posten, Kanal-Einstellungen ändern), nur nach ausdrücklichem OK.
