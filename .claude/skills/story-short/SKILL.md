---
name: story-short
description: Erzählt eine aktuelle, wahre KI-/Robotik-Geschichte als Short mit Spannungsbogen (Hook, Steigerung, Wendung, Loop) – recherchiert, prüft Fakten, schreibt Skript EN+DE mit Szenenplan aus echtem Material (frei lizenziert) und 3D-/KI-Szenen (Higgsfield) und lässt die App produzieren. Nutzen bei "Erzähl eine Geschichte als Short", "Story-Short", "Geschichte mit Spannungsbogen", "Mach einen Short über <aktuelles Ereignis> als Geschichte".
---

# Story-Short: wahre Geschichte mit Spannungsbogen

Ziel: Nach 1 Sekunde weiß der Zuschauer „hier steht etwas auf dem Spiel“ – und er will wissen, wie es ausgeht.
Kanal „AI&Robotics“. **Eine** aktuelle, belegte Geschichte – keine Nachrichtenübersicht.
Befehle mit `.venv/bin/python main.py agent …` (ohne `.venv` → `python3`).

**Zuerst lesen: [`nutzer-regeln.md`](nutzer-regeln.md)** – alles, was der Nutzer bisher verbessert hat (Text, Stimme, Bild,
Mehrwert). Gilt ab dem ersten Entwurf. Neue Rückmeldungen sofort dort ergänzen.

## 1. Geschichte finden
- Web-Suche (letzte 2–4 Wochen) und `agent ideas --topic NAME --limit 15`; `already_done` ≠ null überspringen.
- Taugt nur mit: **Figur** (Roboter, KI, Team, Firma, Land) · **Ziel + Hindernis** · **Einsatz** (wer verliert was,
  bis wann?) · **Wendung** (überraschende Zahl/Ausgang) · **Bedeutung für den Zuschauer** ·
  **Weitererzähl-Satz + Funfact** (Pflicht, `nutzer-regeln.md` Abschnitt 2).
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
| 30–42 s | **Wendung** | Auflösung erst nach etwa 60–75 %, danach Funfact und Mehrwert (`nutzer-regeln.md`, Abschnitt 2). Konkrete Zahl oder Bild. Das Hook-Versprechen wirklich einlösen. |
| 42–48 s | **Ende** | Ein Satz Bedeutung – dann sofort Schluss. **Entweder** Loop (letzter Satz führt grammatisch in den ersten) **oder** eine Aufforderung an die Zuschauer (weiterschicken, Frage), nicht beides. |

- Kurze, gesprochene Sätze im Präsens. Jede Szene endet mit einem Grund weiterzuschauen („Das Problem:“, Zahl
  erst im nächsten Satz).
- Für den Hook 5 Varianten schreiben (Skill `viral-hooks`), die stärkste nehmen.
- **Vorlese-Test:** Würde man das einem Freund so erzählen? Sonst umschreiben.
- Deutsch: natürlich, „du“-Form, keine Wort-für-Wort-Übersetzung; gleiche Szenenzahl, identische `image`/`clip`.

### Redaktion (Pflicht, bevor der Nutzer ein Skript sieht)
Der Nutzer will nur noch absegnen. Alle Schleifen laufen zwischen den Agenten, ohne Zwischenstände im Chat:
1. **`ideen-finder`** (entfällt, wenn der Nutzer das Thema vorgibt): drei geprüfte Themen. Schon gemachte und verworfene Themen mitgeben (Gedächtnis `story-ideen`).
2. Fakten des besten Themas selbst an der Quelle prüfen (Abschnitt 2), in `plan.md` ablegen.
3. **`viral-autor`**: acht Blickwinkel, zwei Skripte. Bei Bedarf beide mischen.
4. **`zuschauer-jury`**: wo wischen Leute weg?
5. **`nutzer-kritiker`**: „ABGELEHNT“ → Gründe einarbeiten und erneut vorlegen. „THEMA WECHSELN“ → nächstes Thema von Schritt 1. Höchstens **drei Runden je Thema und zwei Themen**; danach die beste Fassung zeigen und offen sagen, was der Kritiker noch bemängelt.
6. Dem Nutzer **ein** fertiges Skript zeigen: Text, Bild je Satz, Schluss, Quellen, Kosten mit „⚠️ VORSICHT“, ein Satz zum Urteil von Jury und Kritiker.
7. Korrigiert der Nutzer trotzdem etwas: einarbeiten **und** die Lehre sofort in `nutzer-regeln.md` Abschnitt 10 und im Agenten `nutzer-kritiker` ergänzen.
8. Nach dem Posten (2–3 Tage) `agent analytics` lesen und mit Jury und Kritiker vergleichen (Lehre in `nutzer-regeln.md` Abschnitt 8).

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

**Credits sparen – Reihenfolge je Szene (Pflicht):** Clip-Bibliothek → freie Videos
(`data/agent/bilder/videos/<thema>/videos.json`, `NAME_hoch.mp4` ist schon 9:16) → freie Fotos mit Zoom
(`data/agent/bilder/frei/`) → eigene Karten → erst dann Higgsfield mit fertiger Vorlage aus
[`higgsfield-vorlagen.md`](higgsfield-vorlagen.md). Im Vorschlag pro Szene Herkunft und Kosten angeben.
Bibliotheken auffüllen (kostenlos, im Hintergrund): `python3 -I .claude/skills/story-short/scripts/videos_holen.py
data/agent/bilder/videos <rohordner>` (Wikimedia, oft überlastet),
`.venv/bin/python .claude/skills/story-short/scripts/pixabay_holen.py data/agent/bilder/videos "thema=suchwort"`
(schneller; Liste in `pixabay.json`) bzw. `bilder_holen.py data/agent/bilder/frei` (Themen/Suchwörter oben im
Skript; vorhandene Suchwörter werden übersprungen).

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
- **Weitererzählen (zuerst prüfen):** Besteht die Geschichte die vier Fragen aus `nutzer-regeln.md` Abschnitt 2
  (Weitererzähl-Satz, Geschichte, Funfact, Mehrwert)? Der Prüfer schreibt den Weitererzähl-Satz selbst auf, nur aus dem
  Skript. Gelingt das nicht oder klingt er langweilig → Skript überarbeiten, bevor Credits fließen.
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
- **Nichts erfinden (wichtigste Regel des Nutzers):** Zu jedem Satz, jeder Karte und jeder Zahl steht in `plan.md` die
  gelesene Quelle. Zeigt ein nachgestelltes Bild einen konkreten Vorgang, der nicht belegt ist (Werkzeug, Missgeschick,
  Reaktion), das dem Nutzer VOR dem Erzeugen sagen oder neutral darstellen. Hoffnungen als Hoffnung formulieren.
- **Firmennamen, die wie deutsche Wörter aussehen:** vollen Namen und Einordnung sprechen lassen („Die US-Firma
  Figure AI“). Bei heiklen Namen erst 3–4 Hörproben (je ~0,2 Credits) zeigen, dann das ganze Video vertonen.
- **Keine Sprünge:** Jeder Clip ist mindestens so lang wie sein Satz (kein Loop, kein Neustart). Bildwechsel nur an
  Satzgrenzen. Dazu dichte Bilder (8/s) an jeder Satzgrenze und in der letzten Sekunde ansehen: Loop-Schnitt,
  Standbild (tpad), gleiches Motiv mit anderem Zoom. `scripts/nachbearbeitung.py` prüft das automatisch.
- **Text bis zum Schluss:** Endet Text vor dem Video, wirkt das wie ein Schnitt. Die Pillen am Ende laufen bis `{{END}}`.
- **Kartentext nicht unter Untertiteln:** Untertitel liegen bei y ≈ 1250–1340. Quellzeilen und Pillen darüber oder
  darunter setzen (z. B. y 1390) und hell genug machen (grau C8C4C4, mindestens 30 px).
- **Deutsche Aussprache (vor dem Vertonen!):** Zahlen und Jahreszahlen im Sprechtext ausschreiben
  („zweitausendsiebenundzwanzig“); die Untertitel dürfen Ziffern zeigen. Kein Satz beginnt mit einem Monatsnamen, Firmen-/
  Produktnamen oder Fremdwort („November …“, „XPeng …“, „Tesla …“), sonst startet die Stimme mit englischem Akzent. Also
  „Im November …“, „Ab Januar …“, Firmennamen mitten in den Satz.

## 6. Produzieren
1. **Higgsfield kostet Credits:** Für die 3D-Szenen vorher mit `estimate_video_cost` den Gesamtpreis ermitteln und
   mit „⚠️ VORSICHT:“ nennen (Credits, wofür) – **einmal für den ganzen Short** (Szenen, Stimme, Musik, Effekte,
   Puffer). Nach dem Ja ohne weitere Rückfragen bis zum fertigen Video durcharbeiten; erneut fragen nur, wenn das
   Budget um mehr als 20 % überschritten würde oder Credits nachgekauft werden müssten. Ergebnis-Adressen als `clip` eintragen.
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
   "hashtags": "#robot #ai #shorts", "lang": "en", "synthetic": true, "pinned_comment": "…", "tags": "humanoid robot, robot news",
   "thumbnail": "agent/stories/ID/vorschau_en.jpg"}`
   (`video` darf auch ein https-Link sein).
5. Ergebnis ist ein Vorschlag; Freigeben/Posten nur nach ausdrücklichem OK (Skill `shorts-pruefen`).
6. **Lernen:** Nach 5 Story-Shorts mit `kanal-analyse` vergleichen (angesehen vs. weggewischt, Wiedergabedauer):
   Welche Hooks, welche Mischung echt/3D, welche Länge funktionieren?

## 7. Autopilot (Standard): Vorschlag → Freigabe in der App → Claude produziert → Nutzer gibt Video frei
Vom Nutzer festgelegt: **Die Freigabe eines Story-Vorschlags in der App ist das OK für die angezeigten Credits.**
Höchstens 3 Story-Shorts pro 7 Tage (Erstfassungen), höchstens 90 Credits je Video, +30 für Änderungswünsche
(Werte in `config.yaml` → `stories`). Ohne Freigabe nie etwas erzeugen. Kanäle: Englisch „AI&Robotics“
(`airobotics-yt`) und Deutsch „KI&Robotik“ (`ki-robotik`) – DE-Fassung siehe Abschnitt 9.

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
2. Szenen (MAGI-2, Referenzbild der Figur für alle Szenen), Stimme **pro Satz eine Datei** (ElevenLabs:
   EN Marcus, DE Julian), eigene Musik (Höhepunkt ≈ 70 % der Länge) + ggf. zweiter Beat, Effekte (Mirelo).
3. `cut.json` schreiben (Format siehe Kopf von `shorts/storycut.py`: Sätze mit voice/clip/keys/cards/sfx,
   hook_text, ai_label_until, twist, music) → `agent story-cut --file <work_dir>/cut.json`.
4. Fertiges Video prüfen lassen: Prüfer-Subagent (sonnet) bekommt die Prüfbilder aus `scripts/nachbearbeitung.py` + Skript
   + **Pflicht-Checkliste** (Abschnitt 5). Mängel beheben (max. 2 Runden).
5. `agent story-ready ID --file <work_dir>/video.json` (Felder wie `add-video`; `video` relativ zu `data/`,
   also `<data_rel>/final.mp4` aus `story-next`; Beschreibung mit Quellen und
   „⚠️ AI-animated reenactment – not real footage“, `synthetic: true`, `pinned_comment` mit Quellen-Link).
   Das Video erscheint unter „Vorschläge“; eine alte, noch nicht freigegebene Fassung wird ersetzt.
6. **Änderungswünsche** (aus der App oder im Chat mit `agent story-revise ID --set "Wunsch"`, dann
   `story-next` → `todo: revise`, Text in `story.feedback`): vorhandene Dateien wiederverwenden, nur Nötiges
   neu erzeugen (Schnitt/Einblendungen/Musik-Lautstärke = kostenlos über `cut.json`), dann wieder `story-ready`.
   Wiederkehrende Wünsche als Regel in die Checkliste (Abschnitt 5) übernehmen.
7. Nie ohne ausdrückliches „posten“ des Nutzers freigeben oder posten.

## 8. Erfahrungswissen (XPeng-Pilot, Dez. 2026) – vor jeder Produktion lesen
**Wo liegt was (auf dem Server, alles unter `data/`):**
| Was | Ort |
|---|---|
| Arbeitsordner je Story (Szenen, Stimme, Musik, `cut.json`, `final.mp4`) | `data/agent/stories/<story_id>/` |
| XPeng-Pilot komplett (Arbeitsdateien + `cut.json` + `final_gepostet.mp4`) | `data/agent/stories/xpeng/` (einmalig aus dem Archiv geladen) |
| Clip-Bibliothek (wiederverwendbare Szenen/Musik/Effekte) + `index.json` | `data/library/` |
| Freie Bilder (gemeinfrei/CC) nach Thema und Firma, mit Lizenz/Urheber in `bilder.json` | `data/agent/bilder/frei/<thema>/` |
| XPeng-DE-Fassung (Julian-Stimmen, `cut_de.json`, ASS-Vorlage `cta_de_vorlage.ass`) | `data/agent/stories/xpeng/de/` |
| Videos, die als Vorschlag in der App liegen | `data/clips/<thema>/uploads/` (Pfad: `agent clip ID`) |
| Story-Liste, Vorschläge, Uploads | Datenbank – nur über `agent stories`, `agent clips`, `agent clip ID` |
- **Video zeigen:** Dateien lassen sich nicht in den Chat schicken. Deshalb das fertige MP4 kostenlos zu Higgsfield
  hochladen (`media_upload` → `curl -s -o /dev/null -w "%{http_code}" -X PUT -H "Content-Type: video/mp4"
  --data-binary @DATEI '<upload_url>'` → `media_confirm`). Dem Nutzer den cloudfront-Link (`url`) nennen, der
  spielt am Handy direkt ab. Derselbe Link ist `video` in `add-video` (Vorschlag in der App).
- **Immer auf dem Server produzieren** (in `data/agent/stories/<id>/`), damit alles für spätere Änderungen da ist.

**Was der Nutzer will (seine Rückmeldungen):**
- Alles im Chat erledigen, nicht zwischen App und Chat springen. Fertiges Video als Link zeigen; „posten“ im
  Chat = OK zum Hochladen (`agent approve ID`, dann `agent post ID --to airobotics-yt|ki-robotik`).
- Am Ende spricht die Stimme eine Aufforderung („Leave a comment – and subscribe for more!“ bzw. „Schreib's in die
  Kommentare – und abonnier für mehr!“), dazu Pillen KOMMENTIEREN/ABONNIEREN bis zum letzten Bild.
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
| Stimme EN | `text2speech_v2`, variant `elevenlabs`, preset „Marcus“ (`6f98d3dd-324f-4845-8c28-c1d1647a06cd`) | 0,15 kurzer / 0,3 langer Satz, ~3 für 45 s |
| Stimme DE | wie EN, aber preset „Julian“ (`95429266-c0ac-4137-a209-63b8812b0f23`) – Marcus klingt auf Deutsch amerikanisch | wie EN |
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

## 9. Schnell-Ablauf (Standard, gelernt aus XPeng EN + DE, Dez. 2026)
Ziel: vom OK bis zum Link in wenigen Schritten, ohne Rückfragen außer beim einmaligen Credit-Budget und „posten“.

**Arbeitsweise:** Mehrschrittige Befehle als **ein Skript** in den Scratchpad schreiben und mit
`bash <scratchpad>/NAME.sh` starten. Das ist übersichtlicher, lässt sich wiederholen und spart Zeit.
`ffmpeg` in Schleifen immer mit `-nostdin`, sonst frisst es die Eingabe der Schleife. Nachfragen bei Kosten
(Higgsfield-Erzeugung), Freigeben/Posten, Löschen und allem Öffentlichen (Grundregeln in CLAUDE.md gelten).

**Ablauf je Story:**
1. Vorschläge (Abschnitt 1–3, 5) → Nutzer wählt = Credit-OK für die genannte Schätzung.
2. Stimmen: je Satz ein Job (`generate_audio_batch`, höchstens 3 je Aufruf, dann `jobs_wait`), abholen mit
   `python3 .claude/skills/story-short/scripts/stimmen_holen.py <ordner> 00=URL 01=URL …` (EN: `<work_dir>`,
   DE: `<work_dir>/de`).
   Bei Unsicherheit über Aussprache oder Stimme **erst eine Probe** (0,15–0,3 Credits) mit 2–3 Varianten zeigen.
   Danach lange Pausen kürzen: `.venv/bin/python .claude/skills/story-short/scripts/pausen_kuerzen.py <ordner>`.
   **Deutsch: danach immer `scripts/akzent_pruefen.py` laufen lassen** (Regeln: `nutzer-regeln.md`, Abschnitt 4), vor dem Schnitt.
3. Clips je Satz **länger als der Satz** vorbereiten:
   - Zeitlupe: `setpts=PTS/0.6`.
   - Standbild-Polster: `tpad=stop_mode=clone:stop_duration=0.3`.
   - Die letzten 2 Sätze laufen auf **einem** durchgehenden Clip (z. B. `endlong.mp4`, `clip_start` beim 2. Satz =
     Länge des 1.), nie zwei Schnitte desselben Motivs.
4. Info-Karten nach `scripts/karten_beispiel.py` (je Story kopieren, Clips 8,5 s).
5. `cut.json` (Pfade relativ zum Ordner der cut-Datei!). Einblendungen als ASS-Vorlage mit Platzhaltern (`{{S8+0.3}}`,
   `{{END}}`), damit Zeiten nach neuer Vertonung nicht von Hand angepasst werden müssen.
6. **Ein Aufruf für alles Weitere (kostenlos):**
   `python3 .claude/skills/story-short/scripts/nachbearbeitung.py --cut <work_dir>/cut.json --ass <cta.ass>
   --cover <cover.png> --out <work_dir>/final_full.mp4`. Das Skript erledigt:
   - story-cut
   - Einblendungen einbrennen
   - Startbild 0,4 s vor das Video setzen
   - Lautstärke auf −14 LUFS
   - Sprung-Prüfung
   - Prüfbilder in `pruefbilder/`

   Exit 2 heißt: Es gibt Sprung-Warnungen, erst beheben. Exit 1 heißt: ein Fehler.
7. Prüfer-Subagent (sonnet) bekommt `pruefbilder/*.jpg`, cut.json, ASS und die Checkliste (Abschnitt 5). Mängel beheben,
   höchstens 2 Runden. Satzänderungen kosten Stimm-Credits, also nur Wichtiges umsetzen und Kleines dem Nutzer nennen.
8. Hochladen in den eigenen Higgsfield-Speicher (kostenlos, privater Link, Abschnitt 8). Im Chat-Ablauf dann
   `agent add-video` (im App-Autopilot stattdessen `story-ready`): `agent add-video --topic KI --file data/agent/<name>_video.json`
   (`lang`, `synthetic: true`, Beschreibung mit „⚠️ AI-animated reenactment – not real footage“ /
   „⚠️ KI-animierte Nachstellung – keine echten Aufnahmen“ + Quellen, `pinned_comment` – wird nur gespeichert, NICHT gepostet; Text dem Nutzer zum Einfügen und Anheften geben). `thumbnail` = starkes Szenenbild aus dem Video (Pflicht, sonst wählt YouTube ein Zufallsbild, z. B. „SHARE / SUBSCRIBE“). Dem Nutzer Link, Vorschaubild, Clip-Nummer
   und tatsächliche Credits nennen.
9. „posten“ → `agent approve ID` **und dann** `agent post ID --to airobotics-yt` bzw. `--to ki-robotik`. Ohne
   approve oder mit Präfix „youtube:“ kommt stumm „0 Uploads“. Beide Kanäle laden öffentlich hoch (`privacy: public`).
10. Veraltete Vorschläge derselben Story nach OK ablehnen (`agent reject ID`).

**Deutsche Fassung einer fertigen EN-Story (≈ 3–4 Credits, nur Stimme):**
- Alles wiederverwenden (Szenen, Musik, Effekte, Cover-Vorlage): `cut_de.json` als Kopie von `cut.json` mit
  deutschen `text`/`keys`, `voice` = `de/vNN.wav`, `hook_text`, `out` = `de/final_de.mp4`. Die Datei liegt im
  selben Ordner wie `cut.json`, wegen der relativen Pfade.
- Deutscher Text: natürlich, „du“-Form, Preise in Euro (Kurs prüfen, „über …“), Aussprache-Regeln aus Abschnitt 5.
  Deutsch ist ~20 % länger als Englisch, Julian sprach beim XPeng-Short aber ~20 % schneller als Marcus (Erfahrungswert). Clip-Längen deshalb erst
  nach der Vertonung prüfen (macht das Skript).
- Karten mit deutschen Texten, fremdsprachige Dokumente bleiben im Original + Pille „eigene Übersetzung“.
- Cover: `~/motion/cover/<name>.html` kopieren, Text übersetzen, `node shot.cjs NAME` (in `~/motion`, Node aus
  `~/.local/node/bin`), AI-ANIMATED-Label drauf.

## Hook-Muster (Platzhalter, nicht kopieren)
- „[Figur] hat [Frist], um [Unmögliches] zu schaffen.“
- „[Zahl] Jahre scheiterten [Experten] daran. [KI/Roboter] brauchte [kurze Zeit].“
- „Ab [Datum] darf [Ding] nicht mehr [Handlung]. Der Grund: …“
