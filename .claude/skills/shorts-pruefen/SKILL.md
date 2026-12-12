---
name: shorts-pruefen
description: Fertige Shorts-Vorschläge redaktionell prüfen - Skript auf Sinn, Fakten, Hook und Viralität lesen, Titel/Hook/Hashtags verbessern, freigeben oder ablehnen. Nutzen bei "Prüf die neuen Shorts", "Was ist zur Freigabe da?", "Gib die guten frei", "Verbessere die Titel".
---

# Shorts prüfen und freigeben

Ausgabe aller Befehle ist JSON. Im Repo-Ordner ausführen.

## 1. Vorschläge holen
`.venv/bin/python main.py agent clips --status suggested` (optional `--topic NAME`)

Für jeden Clip die Details lesen: `.venv/bin/python main.py agent clip ID` → `script`, `source` (Quelle + Lizenztext mit
Fakten-Herkunft), `review` (Note der eingebauten Prüfinstanz), `lang`.

## 2. Jeden Clip beurteilen
Als strenger Shorts-Redakteur, gemessen an den Kanalzielen (`.venv/bin/python main.py agent goals --topic NAME`):
- **Sinn:** eine klare Story, logisch, keine Widersprüche, keine Füllsätze, verständlich für Laien.
- **Fakten:** Behauptungen müssen zur Quelle passen. Erfundene Zahlen, Daten, Zitate → ablehnen.
  Nicht prüfbar? Im Zweifel als Risiko nennen, nicht raten.
- **Hook:** Stoppt der erste Satz das Scrollen? Ist der On-Screen-Hook (max. 6 Wörter) knackig?
- **Viralität:** Neugier-Lücke, Überraschung, Tempo, Pointe, Frage am Ende zum Kommentieren.
- **Titel:** max. ~60 Zeichen, konkret, Neugier, kein Clickbait, der nicht eingelöst wird. Sprache = `lang`.
- **Sprache:** `de`-Clips in natürlichem Deutsch („du“), `en`-Clips in Englisch.
- Ist `file_exists: false`, wurde die Videodatei schon aufgeräumt → ablehnen.

## 3. Ergebnis zeigen
Eine kompakte Tabelle: ID, Sprache, Titel, eigene Note 1–10, Urteil (freigeben / verbessern / ablehnen), Grund
in einem Satz. Englische und deutsche Fassung derselben Story nebeneinander nennen.

## 4. Ändern – nur mit OK
Freigegebene Clips werden von der App automatisch **öffentlich hochgeladen**. Deshalb:
- Freigeben/Ablehnen nur, wenn der Nutzer es in dieser Unterhaltung ausdrücklich gesagt hat
  (z. B. „gib die guten frei“). Sonst Vorschlag zeigen und fragen.
- Verbesserte Titel/Hooks dürfen vorgeschlagen werden; anwenden nach OK:
  `.venv/bin/python main.py agent edit ID --title "…" --hook "…" --hashtags "#ai #robots #shorts"`
  (Der Hook ist Text im fertigen Video und ändert sich durch `edit` nicht mehr im Video – nur Titel und Hashtags
  wirken sicher auf den Upload.)
- `.venv/bin/python main.py agent approve ID …` / `.venv/bin/python main.py agent reject ID …`
- **Nie** `agent post` ohne ausdrückliche Anweisung für genau diesen Clip und Kanal – das veröffentlicht sofort.

Danach knapp berichten, was geändert wurde.

## Skript-Liste (vor der Produktion)
Die App schreibt zuerst Skripte in eine Liste und produziert nur freigegebene. Wenn der Nutzer
„Prüf die Skripte“ / „Was steht in der Skript-Liste?“ sagt:
- `.venv/bin/python main.py agent scripts` (wartende + freigegebene), Details: `… agent script ID`
- Jede Story wie oben beurteilen (Sinn, Fakten anhand `summary`/`url`, Hook, Viralität, Kanalziele).
  Eigene, ehrliche Bewertung speichern (ersetzt die Note des lokalen Modells):
  JSON-Datei `{"hook": n, "virality": n, "sense": n, "goal_fit": n, "verdict": "…", "problems": ["…"]}` →
  `.venv/bin/python main.py agent script-review ID --file data/agent/bewertung.json`
- Ranking-Tabelle zeigen: beste Storys zuerst, mit Empfehlung.
- Freigeben/Ablehnen nur mit OK: `… agent script-approve ID …` / `… agent script-reject ID …`
  (freigegebene Skripte werden beim nächsten Lauf produziert, danach landen die Videos unter „Vorschläge“).
