---
name: kanal-analyse
description: Leistung der hochgeladenen Shorts auswerten (Views, Likes, Kommentare, Views/Stunde), Muster erkennen (Hook, Länge, Sprache, Thema, Prüfnote, Uhrzeit) und daraus Kanalziele, Stil, Feeds und Suchbegriffe verbessern. Nutzen bei "Was funktioniert?", "Analysiere den Kanal", "Leg die Kanalziele fest", "Wie werden wir viraler?".
---

# Kanal-Analyse und Strategie

Im Repo-Ordner ausführen, Ausgabe JSON.

## 1. Daten holen
- `.venv/bin/python main.py agent status` (Themen, Ziele, Stil, Kanäle)
- `.venv/bin/python main.py agent stats --days 30` (optional `--topic NAME`) – sortiert nach `perf`
  (Views/Stunde, max. 7 Tage, plus Engagement-Bonus)
- Für Top- und Flop-Clips das Skript lesen: `.venv/bin/python main.py agent clip ID`

Clips mit `hours_online` < 24 nur vorsichtig bewerten (Shorts brauchen 1–3 Tage).
Unter ~10 Uploads: ehrlich sagen, dass die Datenbasis klein ist; Tendenzen statt Regeln.

## 2. Auswerten
Vergleiche Top-Drittel gegen Rest:
- Hook-Art (Frage, Zahl, Behauptung, „Wait…“), erster Satz, On-Screen-Hook
- Länge (`seconds`), Sprache (`lang`, EN- und DE-Kanal getrennt betrachten), Thema/Firma, Trend-Wert (`trend_heat`)
- Passt die eingebaute Prüfnote (`review`) zu echten Ergebnissen? Wenn nicht: Mindestwert oder Ziele anpassen.
- Engagement-Quote (Likes+Kommentare / Views), Upload-Uhrzeit

## 3. Bericht (Deutsch, kurz)
- 3 Top-Shorts mit Grund, warum sie liefen
- 3 Erkenntnisse mit Zahlen
- Konkrete Empfehlungen: neue Formulierung der **Kanalziele**, **Stil**-Beschreibung, Feeds/Suchbegriffe hinzu/weg,
  ggf. `review_min`

## 4. Kanalziele festlegen
Wenn der Nutzer Ziele festlegen will oder sie fehlen, frag kurz nach (falls nicht bekannt): Zielgruppe,
Hauptziel (Abos, Reichweite, Kommentare), Ton, No-Gos. Formuliere daraus 4–8 klare Sätze, die die Prüfinstanz
bewerten kann (messbar/prüfbar, z. B. „Jeder Short endet mit einer Frage zum Kommentieren“).

Anwenden **nur nach OK**:
- `.venv/bin/python main.py agent goals --topic NAME --set "…" [--min 6.5]`
- `.venv/bin/python main.py agent style --topic NAME --set "…"`
- `.venv/bin/python main.py agent sources --topic NAME` – jede Quelle testen + Bilanz (Skripte, Ø Note); ❌/👎-Quellen zum Entfernen vorschlagen
- `.venv/bin/python main.py agent feeds --topic NAME --add URL --label NAME` / `--remove URL`
- `.venv/bin/python main.py agent queries --topic NAME --add "…"` / `--remove "…"`

Feeds vorher prüfen (RSS/Atom muss erreichbar sein). Keine Werte erfinden; Zahlen nur aus den JSON-Daten.
