---
name: story-short
description: Erzählt eine aktuelle, wahre KI-/Robotik-Geschichte als Short mit Spannungsbogen (Hook, Steigerung, Wendung, Loop) – recherchiert, prüft Fakten, schreibt Skript EN+DE mit Szenenplan aus echtem Material (frei lizenziert) und 3D-/KI-Szenen (Higgsfield) und lässt die App produzieren. Nutzen bei "Erzähl eine Geschichte als Short", "Story-Short", "Geschichte mit Spannungsbogen", "Mach einen Short über <aktuelles Ereignis> als Geschichte".
---

# Story-Short: wahre Geschichte mit Spannungsbogen

Ziel: Nach 1 Sekunde weiß der Zuschauer „hier steht etwas auf dem Spiel“ – und er will wissen, wie es ausgeht.
Kanal „AI&Robotics“. **Eine** aktuelle, belegte Geschichte – keine Nachrichtenübersicht.
Befehle mit `.venv/bin/python main.py agent …` (ohne `.venv` → `python3`).

## 1. Geschichte finden
- Web-Suche (letzte 2–4 Wochen) und `agent ideas --topic NAME --limit 15`; `already_done` ≠ null überspringen.
- Taugt nur mit: **Figur** (Roboter, KI, Team, Firma, Land) · **Ziel + Hindernis** · **Einsatz** (wer verliert was,
  bis wann?) · **Wendung** (überraschende Zahl/Ausgang) · **Bedeutung für den Zuschauer**.
- **Gibt es echtes Bild-/Videomaterial mit freier Lizenz?** (s. 4) – ohne gutes Material eher andere Geschichte.
- Dem Nutzer 2–3 Kandidaten zeigen (je Hook + Bogen in 3 Zeilen + verfügbares Material), er wählt.

## 2. Fakten prüfen – Pflicht
- Jede Zahl, jedes Datum, jeden Namen in einer **Originalquelle** (Firma, Behörde, Fachartikel) oder zwei
  unabhängigen seriösen Medien prüfen. Übersichtsseiten/Blogs reichen nicht.
- Unsicheres weglassen oder kennzeichnen („laut Firma …“). Nichts erfinden, nichts falsch zuspitzen.
- Quellenliste mitliefern (`sources`), geprüfte Kernfakten in `idea.summary`.

## 3. Bogen bauen – 40–50 s (EN ≈ 105–130 Wörter; DE an der Dauer ausrichten, nicht an der Wortzahl)
| Zeit | Teil | Aufgabe |
|---|---|---|
| 0–2 s | **Hook** | ≤ 10 Wörter + stärkstes Bild. Konflikt sofort sichtbar – kein Establishing Shot, kein „Imagine…“, kein „In this video…“. |
| 2–5 s | **Die Frage** | Klar machen, worum es geht: „Kann X schaffen, bevor Y?“ |
| 5–30 s | **Steigerung** | 2–3 Schritte, jeder ernster. Szenen mit **„aber“ / „deshalb“** verbinden, nie mit „und dann“. Bei ~50 % eine **zweite Frage öffnen**, bevor die erste beantwortet ist. |
| 30–42 s | **Wendung** | Auflösung erst im letzten Fünftel. Konkrete Zahl oder Bild. Das Hook-Versprechen wirklich einlösen. |
| 42–48 s | **Ende** | Ein Satz Bedeutung – dann sofort Schluss. **Entweder** Loop (letzter Satz führt grammatisch in den ersten) **oder** eine Frage an die Zuschauer, nicht beides. |

- Kurze, gesprochene Sätze im Präsens. Jede Szene endet mit einem Grund weiterzuschauen („Das Problem:“, Zahl
  erst im nächsten Satz).
- Für den Hook 5 Varianten schreiben (Skill `viral-hooks`), die stärkste nehmen.
- **Vorlese-Test:** Würde man das einem Freund so erzählen? Sonst umschreiben.
- Deutsch: natürlich, „du“-Form, keine Wort-für-Wort-Übersetzung; gleiche Szenenzahl, identische `image`/`clip`.

## 4. Szenenplan: echtes Material + 3D/KI gemischt
8–12 Szenen (App-Maximum 12), jede `line` = ein Gedanke (8–15 Wörter), das Bild zeigt genau dessen Schlüsselwort.
Bilder mit Handlung, Gefühl, Größenkontrast.

**Echte Bilder/Videos machen die Geschichte glaubwürdig** – „das ist wirklich passiert“. Faustregel: echtes
Material für die **Belege** (der echte Roboter, die echte Halle, das echte Dokument), 3D/KI für das, was es nicht
als Aufnahme gibt (Rückblick, Zukunft, Innenansicht, Symbolbild). Hook oder Wendung möglichst echt.

Erlaubte Quellen für echtes Material (Lizenz und Urheber in `sources` notieren):
- **Gemeinfrei/frei:** NASA, US-Behörden, ESA (CC BY-SA), Wikimedia Commons (Lizenz je Datei prüfen),
  Pexels/Pixabay (Stock, nur symbolisch).
- **Pressematerial der Firma** nur, wenn die Bedingungen die Nutzung in Videos erlauben – sonst nicht.
- **Nicht:** fremde YouTube-/TikTok-/Nachrichtenvideos herunterladen oder einbauen (Urheberrecht, Content ID,
  Kanal-Verwarnung). Keine Logos/Wasserzeichen anderer Sender.
- KI-Szenen nie als echte Aufnahme eines realen Ereignisses ausgeben; realistische KI-Szenen beim Hochladen als
  „veränderte/synthetische Inhalte“ kennzeichnen (YouTube-Pflicht). Keine echten Personen per KI nachbauen.

Pro Szene im JSON:
- `line`, `image` (englische Bildbeschreibung; Ersatz, falls kein Clip da ist),
- optional `clip`: fertiger Clip – Pfad relativ zum Datenordner (z. B. `storyclips/szene1.mp4`) oder https-Adresse
  (Higgsfield-Ergebnis, NASA-Datei). Die App nimmt dann den Clip statt des KI-Bilds (auf Szenenlänge geschnitten,
  kürzere Clips laufen in Schleife, 9:16 wird zugeschnitten). Ist der Clip nicht ladbar, kommt das KI-Bild.
- optional `video_prompt` (Notiz für Higgsfield): Einstellung, Kamerafahrt (slow push-in, orbit, tracking), Licht,
  Stimmung, „cinematic 3D animation“, 9:16, keine Schrift/Logos. Wiederkehrende Figur einmal als Referenzbild
  erzeugen und für alle Szenen nutzen.

## 5. Ehrlich bewerten (Felder, die die App verlangt)
`review`: `hook` (stoppt es den Daumen?), `virality` (Spannung + Wendung: will man das Ende wissen, teilt man es?),
`sense` (stimmt alles, ist es verständlich?), `goal_fit`, `verdict`. **Ist auch nur ein Fakt unbelegt → nicht
produzieren.** Unter 7 im Schnitt → überarbeiten. Dem Nutzer Skript (EN), Szenenplan (welche Szene echt / 3D),
Bewertung und Quellen zeigen und **OK holen**.

### Pflicht-Checkliste für den Prüfer (Skript UND fertiges Video, vor dem Zeigen)
Der Prüfer-Subagent bekommt diese Liste ausdrücklich mit und hakt jeden Punkt ab; Mängel werden vor dem Zeigen
behoben (gelernt aus dem XPeng-Pilot):
- **Zahlen fürs Publikum:** Preise in der Währung der Zuschauer – EN: US-Dollar, DE: Euro (Originalwährung höchstens
  zusätzlich). Gerundet und mit „über/etwa“, wenn der Kurs schwankt. Gleiches für Maße (EN: feet/pounds optional).
- **Bild = Ton:** Einblendungen (Zahlen, Namen) stimmen wörtlich mit dem Gesprochenen überein.
- **Kennzeichnung:** KI-Hinweis kurz („AI-ANIMATED“), klein, oben (y ≈ 10–12 %), nur solange nachgestellt wird.
- **Sichere Zone:** Nichts Wichtiges in den obersten ~8 % (YouTube-Symbole), unten nichts unter ~75 % (Titel/Buttons).
- **Gleiche Figur:** Hauptfigur sieht in allen Szenen gleich aus (vorher Referenzbild erzeugen und mitgeben).
- **Ton:** Profi-Sprecher (ElevenLabs über Higgsfield), eigene Musik + echte Effekte; kein selbst synthetisierter
  Sound. Musik-Höhepunkt auf der Wendung; Musik läuft bis zum Ende (nicht vorher ausblenden).
- **Untertitel:** satzgenau zum Sprecher (jeden Satz einzeln sprechen lassen), Schlüsselwörter hervorgehoben.
- **Hook-Bild:** Das erste Bild zeigt schon Handlung (kein Vorlauf, Clip ggf. später starten).
- **Logos/Namen:** Firmen- und Produktnamen beim Erwähnen einblenden (echtes Logo, wenn frei verfügbar).

## 6. Produzieren
1. **Higgsfield kostet Credits:** Für die 3D-Szenen vorher mit `estimate_video_cost` den Gesamtpreis ermitteln und
   mit „⚠️ VORSICHT:“ nennen (Credits, wofür). Erst nach Ja erzeugen; Ergebnis-Adressen als `clip` eintragen.
2. Echte Clips nur aus den erlaubten Quellen (oben) eintragen.
3. Datei `data/agent/story.json`:
```json
{"idea": {"title": "…", "url": "Hauptquelle", "summary": "geprüfte Kernfakten"},
 "review": {"hook": 8, "virality": 8, "sense": 9, "goal_fit": 8, "verdict": "…"},
 "sources": ["https://… (Fakt X)", "https://… (Clip Szene 2, NASA, gemeinfrei)"],
 "en": {"title": "…", "hook": "max 6 Wörter (Startbild)", "script": "alle lines zusammen",
        "hashtags": ["#ai", "#robots", "#shorts"], "entities": ["Firma"],
        "scenes": [{"line": "…", "image": "…", "clip": "https://…", "video_prompt": "…"}]},
 "de": {"title": "…", "hook": "…", "script": "…", "hashtags": ["#ki", "#roboter", "#shorts"], "entities": ["Firma"],
        "scenes": [{"line": "…", "image": "gleich wie EN", "clip": "gleich wie EN"}]}}
```
4. Prüfen: `agent produce --topic NAME --file data/agent/story.json --check`
   Produzieren (dauert, im Hintergrund): `agent produce --topic NAME --file data/agent/story.json`
   **Alternative (selbst geschnitten, wie der XPeng-Short):** fertiges MP4 nach `data/agent/` legen, dann
   `agent add-video --topic NAME --file data/agent/video.json` mit
   `{"video": "agent/story.mp4", "title": "…", "description": "… mit Quellen + AI-animated-Hinweis",
   "hashtags": "#robot #ai #shorts", "lang": "en", "synthetic": true, "pinned_comment": "…"}`
   (`video` darf auch ein https-Link sein).
5. Ergebnis ist ein Vorschlag; Freigeben/Posten nur nach ausdrücklichem OK (Skill `shorts-pruefen`).
6. **Lernen:** Nach 5 Story-Shorts mit `kanal-analyse` vergleichen (angesehen vs. weggewischt, Wiedergabedauer):
   Welche Hooks, welche Mischung echt/3D, welche Länge funktionieren?

## Hook-Muster (Platzhalter, nicht kopieren)
- „[Figur] hat [Frist], um [Unmögliches] zu schaffen.“
- „[Zahl] Jahre scheiterten [Experten] daran. [KI/Roboter] brauchte [kurze Zeit].“
- „Ab [Datum] darf [Ding] nicht mehr [Handlung]. Der Grund: …“
