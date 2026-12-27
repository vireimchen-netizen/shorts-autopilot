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
- Dem Nutzer 2–3 Kandidaten zeigen (je Hook + Bogen in 3 Zeilen + verfügbares Material), er wählt –
  im Autopilot (Abschnitt 7) stattdessen als Story-Vorschläge in die App legen.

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

## 7. Autopilot (Standard): Vorschlag → Freigabe in der App → Claude produziert → Nutzer gibt Video frei
Vom Nutzer festgelegt: **Die Freigabe eines Story-Vorschlags in der App ist das OK für die angezeigten Credits.**
Höchstens 3 Story-Shorts pro 7 Tage (Erstfassungen), höchstens 90 Credits je Video, +30 für Änderungswünsche
(Werte in `config.yaml` → `stories`). Ohne Freigabe nie etwas erzeugen. Vorerst nur Englisch.

**A) Vorschlagen** (wenn weniger als 2 Vorschläge mit Status `proposed` warten – `agent stories`):
1. Schritte 1–3 + 5 (Geschichte, Faktencheck, Bogen, Prüfer-Subagent mit Checkliste).
2. Kosten realistisch schätzen (`estimate_video_cost` für die Szenen + Stimme ~3 + Musik ~7–9 + Effekte ~1 je Stück)
   und 20 % Reserve; über 90 → Plan kürzen.
3. Auf dem Server: `agent story-add --topic NAME --file data/agent/story_new.json`. Aus einer Cloud-Sitzung
   (ohne Server-Zugriff): JSON als `story_inbox/<datum>_<kurzname>.json` ins Repo committen und pushen – nach
   „Update installieren“ übernimmt die App die Datei beim Öffnen des Reiters „Skripte“ einmalig als Vorschlag
   (optional Feld `"topic"`; sonst das KI-/Robotik-Thema). Format:
```json
{"title": "YouTube-Titel", "hook": "erster Satz", "lang": "en", "why": "warum das zieht (1 Satz)",
 "script": ["Satz 1", "Satz 2", "…"],
 "scenes": [{"visual": "was man sieht (MAGI-2 3D / echtes Material + Quelle)", "video_prompt": "…"}],
 "sources": [{"title": "Live Science", "url": "https://…"}], "credits_est": 72,
 "review": {"hook": 8, "virality": 8, "sense": 9, "goal_fit": 8, "verdict": "…"}}
```
   `scenes[i]` gehört zu `script[i]` (ein Satz = eine Szene).

**Clip-Bibliothek – zuerst wiederverwenden, dann erzeugen:** Bereits bezahlte Szenen, Musik und Effekte liegen in
`data/library/` (`agent library --set "robot factory"`, `--status video|music|sfx`; einmalig `agent library-sync`
für ältere Erzeugungen). Für jede Szene erst suchen; passt ein Clip **inhaltlich und optisch** (gleiche Figur!),
ihn nehmen statt neu zu erzeugen und die Credit-Schätzung entsprechend senken. Clips, die ein bestimmtes Modell
zeigen (Hinweis im Feld `note`), nie als anderes konkretes Produkt ausgeben. Neue Szenen landen bei `story-ready`
automatisch in der Bibliothek (aus `<work_dir>/cut.json`); einzeln: `agent library-add`. In `cut.json` werden
Bibliotheksdateien relativ zum work_dir angegeben: `../../../library/video/0004.mp4`.

**B) Produzieren / Überarbeiten:** `agent story-next` → `todo` ist `new`, `revise` oder `null` (dann nichts tun).
1. Alles in `work_dir` (z. B. `data/agent/stories/<id>/`) ablegen. **Nur innerhalb `credits_left` erzeugen**; nach
   jeder Higgsfield-Erzeugung `agent story-credits ID --set <Kosten nur dieser Erzeugung>` (wird aufaddiert).
   Reicht es nicht → `agent story-fail ID --set "brauche mehr Credits für …" --min <zusätzliche Credits>` und
   aufhören – der Nutzer kann in der App „Erneut versuchen (+X Credits OK)“ drücken. `todo: resume_new`/`resume_revise`
   = abgebrochene Arbeit fortsetzen (vorhandene Dateien im work_dir nutzen, nichts doppelt erzeugen).
2. Szenen (MAGI-2, Referenzbild der Figur für alle Szenen), Stimme **pro Satz eine Datei** (ElevenLabs, z. B.
   Marcus), eigene Musik (Höhepunkt ≈ 70 % der Länge) + ggf. zweiter Beat, Effekte (Mirelo).
3. `cut.json` schreiben (Format siehe Kopf von `shorts/storycut.py`: Sätze mit voice/clip/keys/cards/sfx,
   hook_text, ai_label_until, twist, music) → `agent story-cut --file <work_dir>/cut.json`.
4. Fertiges Video prüfen lassen: Prüfer-Subagent (sonnet) bekommt Standbilder (z. B. alle 3 s per ffmpeg) + Skript
   + **Pflicht-Checkliste** (Abschnitt 5). Mängel beheben (max. 2 Runden).
5. `agent story-ready ID --file <work_dir>/video.json` (Felder wie `add-video`; `video` relativ zu `data/`,
   also `<data_rel>/final.mp4` aus `story-next`; Beschreibung mit Quellen und
   „⚠️ AI-animated reenactment – not real footage“, `synthetic: true`, `pinned_comment` mit Quellen-Link).
   Das Video erscheint unter „Vorschläge“; eine alte, noch nicht freigegebene Fassung wird ersetzt.
6. **Änderungswünsche** (aus der App oder im Chat mit `agent story-revise ID --set "Wunsch"`, dann
   `story-next` → `todo: revise`, Text in `story.feedback`): vorhandene Dateien wiederverwenden, nur Nötiges
   neu erzeugen (Schnitt/Einblendungen/Musik-Lautstärke = kostenlos über `cut.json`), dann wieder `story-ready`.
   Wiederkehrende Wünsche als Regel in die Checkliste (Abschnitt 5) übernehmen.
7. Nie selbst freigeben oder posten.

## 8. Erfahrungswissen (XPeng-Pilot, Dez. 2026) – vor jeder Produktion lesen
**Wo liegt was (auf dem Server, alles unter `data/`):**
| Was | Ort |
|---|---|
| Arbeitsordner je Story (Szenen, Stimme, Musik, `cut.json`, `final.mp4`) | `data/agent/stories/<story_id>/` |
| XPeng-Pilot komplett (Arbeitsdateien + `cut.json` + `final_gepostet.mp4`) | `data/agent/stories/xpeng/` (einmalig aus dem Archiv geladen) |
| Clip-Bibliothek (wiederverwendbare Szenen/Musik/Effekte) + `index.json` | `data/library/` |
| Videos, die als Vorschlag in der App liegen | `data/clips/<thema>/uploads/` (Pfad: `agent clip ID`) |
| Story-Liste, Vorschläge, Uploads | Datenbank – nur über `agent stories`, `agent clips`, `agent clip ID` |
- **Video zeigen:** Dateien kannst du nicht in den Chat schicken. Darum jedes fertige Video sofort mit
  `story-ready`/`add-video` in die App legen und dem Nutzer den direkten Link nennen:
  `<notify.app_url aus agent status>/?tab=clips#c<clip_id>` (sonst: App → Reiter „Vorschläge“). Dort spielt er es
  ab, lädt es herunter oder gibt es frei.
- **Immer auf dem Server produzieren** (in `data/agent/stories/<id>/`), damit alles für spätere Änderungen da ist.

**Was der Nutzer will (seine Rückmeldungen):**
- Alles im Chat erledigen, nicht zwischen App und Chat springen. Fertiges Video in den Chat schicken; „posten“ im
  Chat = OK zum Hochladen (`agent approve` + `agent post`). Vorerst **nur Englisch**.
- Selbstgebauter Sound war „nicht gut“ → immer Profi-Ton von Higgsfield: ElevenLabs-Stimme, ElevenLabs-Musik,
  Mirelo-Effekte. Ergebnis: „schon viel besser“.
- Kein Wort „reenactment“ im Bild, sondern klein „AI-ANIMATED“ oben (y ≈ 215 von 1920), nur in nachgestellten Szenen.
- Preise in US-Dollar (EN), gerundet mit „over/about“. Firmen-/Produktnamen beim Nennen einblenden (Namens-Karten).
- Solche Punkte soll der Prüfer **vorher** finden (Checkliste Abschnitt 5) – nicht erst der Nutzer.
- Bereits erzeugte Szenen wiederverwenden (Bibliothek), Credits sparen.

**Higgsfield – Modelle, Kosten, Eigenheiten (Plus-Abo, Stand Dez. 2026):**
| Zweck | Modell | Kosten |
|---|---|---|
| 3D-Szene 5 s, 1080×1920 | MAGI-2 (`magi_2`) – Nutzer-Wahl, gutes Preis-Leistungs-Verhältnis | 12,5 Credits |
| 3D-Szene hochwertiger | Seedance 2.6 | 35 Credits / 5 s |
| Standbild 9:16 | `auto` (Seedream) | 1 Credit |
| Stimme | ElevenLabs v4, Sprecher „Marcus“ (`6f98d3dd-324f-4845-8c28-c1d1647a06cd`) | ~0,5 je Satz, ~3 für 45 s |
| Musik | ElevenLabs Music v2.5 | ~6,5 für 45 s, ~2,6 für 18 s |
| Effekt | Mirelo SFX 2.0 | 1 je Effekt |
- Immer erst `estimate_*_cost`; Gesamtkosten eines Story-Shorts lagen bei ≈ 66 Credits (4 Szenen + Ton).
- Höchstens 3 Jobs gleichzeitig abschicken: der 4. scheiterte mit irreführendem „Out of credits“ – nach Abschluss
  der anderen erneut senden (kostet nichts extra).
- Ergebnis-Links (cloudfront) sind direkt ladbar; sie gehören dem Nutzerkonto und bleiben abrufbar.
- Clips sind 5,2 s: für Satzlängen > 5 s läuft der Clip in Schleife – lieber Standbilder aus dem Clip mit
  langsamem Zoom ergänzen (ffmpeg `zoompan`) als teure zusätzliche Szenen.
- Gleiche Figur in allen Szenen: Referenzbild erzeugen und mitgeben; beim Pilot wich die Laufsteg-Szene ab
  (wirkte femininer) – Prüfer darauf ansetzen.

**Ton und Timing:**
- **Jeden Satz einzeln** sprechen lassen (eine Datei pro Satz) – dann stimmen Untertitel und Schnitte exakt.
  Eine lange Datei (56 s) musste mühsam per Pausenanalyse zerlegt werden.
- Sprechtempo mit `tempo` 1.05–1.1 straffen; Pausen 0,2 s, nach Spannungssätzen 0,35–0,5 s (`pause_after`).
- Musik: Höhepunkt (großer Schlag) auf die Wendung legen (`twist`); endet die Musik vorher, zweiten Beat
  (`music2`) bis zum Schluss laufen lassen. Stimme duckt die Musik automatisch.
- Effekte: Wumms auf Hook (0 s) und kurz vor der Wendung, passende Geräusche auf Schlüsselwörter (Klinge, Raunen).

**Bild:** Hook-Clip mitten in der Handlung starten (`clip_start` ≈ 1 s), leichter Punch-in auf Schlüsselszenen
(`punch`), Untertitel 2–3 Wörter mittig (y = 1290), Schlüsselwörter gelb, Hook-Text groß oben (y = 560).

**Inhalt:**
- KI-/News-Nische ist schwach (Median ~147 K Views); Geschichte/Erklären läuft deutlich besser → echte Geschichte mit
  Figur, Einsatz, Wendung statt Nachrichtenüberblick. Eigene Shorts mit „Imagine…“-Hook bekamen 2–5 Views.
- Keine fremden Videos/Bilder ohne freie Lizenz (Content ID); Wikimedia war vom Server oft gesperrt (429) →
  Namens-Karten statt Logos. Echte Aufnahme im angepinnten Kommentar verlinken.

## Hook-Muster (Platzhalter, nicht kopieren)
- „[Figur] hat [Frist], um [Unmögliches] zu schaffen.“
- „[Zahl] Jahre scheiterten [Experten] daran. [KI/Roboter] brauchte [kurze Zeit].“
- „Ab [Datum] darf [Ding] nicht mehr [Handlung]. Der Grund: …“
