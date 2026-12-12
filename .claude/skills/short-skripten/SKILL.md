---
name: short-skripten
description: OPTIONAL und nur auf ausdrücklichen Wunsch - Claude schreibt selbst ein Short-Skript (Englisch + Deutsch) zu einer Top-Story, prüft es auf Erfolgschancen und lässt die App es produzieren. Nutzen bei "Schreib du einen Short", "Mach einen Short über …", "Claude soll das Skript schreiben". NICHT nötig für den normalen Betrieb - die App schreibt und prüft automatisch.
---

# Short selbst skripten (optional)

Normalbetrieb: Die App schreibt und prüft Skripte selbst (lokales Modell + Prüfinstanz). Diesen Skill nur nutzen,
wenn der Nutzer ausdrücklich will, dass Claude ein Skript schreibt.

## 1. Story wählen
- `.venv/bin/python main.py agent ideas --topic NAME --limit 10` → Ideen mit `trend_heat`; `already_done` ≠ null
  heißt: Story wurde in den letzten 3 Tagen schon gemacht → nicht nehmen.
- Kanalziele stehen im Feld `goals`. Hat der Nutzer ein eigenes Thema genannt, das nehmen.
- **Eine** Story pro Short. Die Quelle (`url`) lesen und Fakten prüfen; nur belegte Fakten verwenden.

## 2. Skript schreiben (Englisch, dann Deutsch)
- 35–50 s gesprochen ≈ 90–130 Wörter. Erster Satz = Hook (max. 12 Wörter, Frage oder überraschende Aussage).
- Kurze, gesprochene Sätze, Tempo, ein „Aha“ in der Mitte, Ende mit Frage an die Zuschauer.
- Firmen/Produkte beim Namen nennen (Logos werden eingeblendet) → `entities`.
- Deutsch: natürlich, „du“-Form, keine Wort-für-Wort-Übersetzung. **Gleiche Szenen-Anzahl und identische
  `image`-Texte** wie Englisch (dann werden dieselben Bilder wiederverwendet).
- `image`: konkrete englische Bildbeschreibung pro Szene. Keine echten Personen namentlich, keine Logos im Bild.

## 3. Erfolgschancen prüfen – ehrlich
Bewerte 1–10: `hook`, `virality`, `sense`, `goal_fit` und schreibe ein `verdict`. Unter ~7 gesamt: überarbeiten oder
andere Story. Dem Nutzer Skript (EN) + Bewertung zeigen, **vor** der Produktion OK holen.

## 4. Produzieren
Datei schreiben, z. B. `data/agent/skript.json`:
```json
{"idea_id": "rss_…"  /* oder "idea": {"title": "…", "url": "…", "summary": "…"} */,
 "review": {"hook": 8, "virality": 7, "sense": 9, "goal_fit": 8, "verdict": "…"},
 "en": {"title": "…", "hook": "max 6 Wörter", "script": "…", "hashtags": ["#ai", "#shorts"], "entities": ["…"],
        "scenes": [{"line": "Satz(e) aus dem Skript", "image": "English image prompt"}]},
 "de": {"title": "…", "hook": "…", "script": "…", "hashtags": ["#ki", "#shorts"], "entities": ["…"],
        "scenes": [{"line": "…", "image": "gleich wie EN"}]}}
```
Alle `line` zusammen = `script`. Sprache je nach Thema-Einstellung (`language`: both/en/de).
- Erst prüfen: `.venv/bin/python main.py agent produce --topic NAME --file data/agent/skript.json --check`
- Dann produzieren (dauert pro Sprache mehrere Minuten → im Hintergrund laufen lassen):
  `.venv/bin/python main.py agent produce --topic NAME --file data/agent/skript.json`
- Ergebnis: Clips mit Status „suggested“. Freigabe wie immer nur mit OK des Nutzers (Skill `shorts-pruefen`).
