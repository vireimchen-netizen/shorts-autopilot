# Higgsfield-Vorlagen je Szenentyp (Story-Shorts, 9:16)

Zweck: Szenen beim ersten Versuch richtig erzeugen (jeder Fehlversuch kostet ~12,5 Credits bei MAGI-2) und vorher
prüfen, ob es die Szene schon kostenlos gibt.

## Reihenfolge je Szene (Credits sparen)
1. **Clip-Bibliothek** (`agent library --set "…"`): bereits bezahlte Szenen. Figur muss passen.
2. **Freie Videos** `data/agent/bilder/videos/<thema>/videos.json` (Commons/NASA, Lizenz + Urheber stehen drin;
   `NAME_hoch.mp4` ist schon 1080×1920). Bei CC BY/BY-SA Urheber + Lizenz in die Beschreibung.
3. **Freie Fotos** `data/agent/bilder/frei/<thema>/bilder.json` + langsamer Zoom (ffmpeg `zoompan`, 0 Credits).
4. **Eigene Karten** (Zeitstrahl, Zahl, Artikel-Ausschnitt, Zitat) mit `scripts/karten_beispiel.py` (0 Credits).
5. Erst dann **Higgsfield** mit der passenden Vorlage unten. Optional ein Foto aus Schritt 3 als Startbild
   (image-to-video) – wirkt echter, kostet gleich viel.

**Freie Videos vor dem Einbauen prüfen (die Lizenzangabe allein reicht nicht):**
- **Ist der Urheber glaubwürdig?** Auf Commons liegen auch Firmen- und Nachrichtenvideos, die Dritte unter „CC BY“
  hochgeladen haben (Beispiel: Paketroboter-Clip, Urheber „newscreators on YouTube“). Passt der Urheber nicht zum
  Gezeigten → nicht verwenden. Sicher sind NASA/Behörden, Hochschulen und Firmen mit eigenem Material sowie
  Privatleute mit selbst gefilmten Aufnahmen.
- **Ist der Inhalt brauchbar?** Keine sprechenden Personen, erkennbaren Gesichter, Senderlogos oder Texttafeln. Nur
  Clips mit `"geprueft": true` in `videos.json` verwenden; Aussortiertes liegt in `data/agent/bilder/aussortiert/`.

Fremde Videos (YouTube, Firmen, Nachrichten) nur **ansehen und beschreiben** (Kamera, Licht, Tempo) – nie
herunterladen, einbauen oder als Bewegungs-/Bildvorlage hochladen. Keine echten Personen nachbauen, keine Logos.

## Allgemeine Regeln für Prompts
- Aufbau: **Motiv + Handlung · Kamera · Licht · Stimmung/Stil · Technik**. Eine Handlung pro Clip (5 s).
- Immer anhängen: `vertical 9:16, cinematic 3D animation, photorealistic materials, no text, no logos, no watermark`.
- Hauptfigur als **Referenzbild** (1 Credit, Seedream) erzeugen und bei jeder Szene mitgeben → gleiche Figur.
- Handlung schon im ersten Bild (kein Vorlauf); bei Bedarf `clip_start` ≈ 1 s im Schnitt.
- Satz länger als 5 s → nicht zweite Szene kaufen, sondern Zeitlupe (`setpts=PTS/0.6`) + `tpad`.
- Keine Hände/Gesichter in Nahaufnahme planen (fehleranfällig); Roboter ohne Gesicht oder mit Visier.

## Vorlagen

### 1. Enthüllung / Beweis (Hook)
Wann: „Steckt ein Mensch drin?“, etwas wird geöffnet/gezeigt.
```
extreme close-up of a sleek white humanoid robot leg, a gloved hand slowly cuts open the synthetic skin with a
scalpel revealing metal actuators and cables underneath, slow push-in, hard rim light from the side, dark studio
background, tense mood, vertical 9:16, cinematic 3D animation, photorealistic materials, no text, no logos
```
Achtung: Werkzeug genau benennen (scalpel/scissors), sonst nimmt das Modell ein Messer. Inneres als Referenzbild.

### 2. Bühnen-Auftritt
Wann: Vorstellung eines Roboters/Produkts.
```
a humanoid robot walks confidently down a runway stage toward the camera, silhouetted audience in the foreground,
spotlights and haze, slow tracking shot backwards, keynote event atmosphere, vertical 9:16, cinematic 3D animation,
photorealistic, no text, no logos
```
Achtung: Figur per Referenzbild festlegen (beim XPeng-Pilot wirkte sie ohne Referenz femininer).

### 3. Fabrikband / Massenproduktion
Wann: Stückzahlen, „ab 2027 in Serie“. Erst freie Videos `industrie-roboter` prüfen!
```
long factory assembly line with dozens of identical humanoid robots being assembled by robotic arms, sparks and
soft blue light, slow dolly shot along the line, sense of scale, vertical 9:16, cinematic 3D animation, no text
```

### 4. Chip-Makro
Wann: Chips, Rechenleistung, Exportverbote. Erst freie Videos `chips-rechenzentren` prüfen!
```
macro shot gliding over a glowing microchip surface, tiny circuits light up in sequence like a city at night,
shallow depth of field, slow lateral move, cool blue and gold tones, vertical 9:16, cinematic 3D, no text, no logos
```

### 5. Serverraum-Fahrt
Wann: Rechenzentren, KI-Training, Strombedarf. Erst freie Videos prüfen!
```
endless corridor of server racks with blinking lights, camera flies slowly forward at waist height, cold blue light,
faint fog, humming atmosphere, vertical 9:16, cinematic 3D animation, photorealistic, no text, no logos
```

### 6. Abstrakte KI-Agenten (wenn es kein Bild gibt)
Wann: Software-Agenten, Modelle, „KI außer Kontrolle“ – ohne echte Personen.
```
dozens of small glowing geometric figures move between floating screens in a dark digital space, some of them
gather in a circle, camera slowly orbits, warm light spreads through the network, mysterious mood, vertical 9:16,
cinematic 3D animation, no text, no logos
```

### 7. Alarm / Abschalten
Wann: Stopp, Pause, Sicherheitsvorfall.
```
a dark control room, one large screen switches to red alert, warning light pulses across empty chairs, slow
push-in toward the screen, tense mood, vertical 9:16, cinematic 3D animation, no readable text, no logos
```

### 8. Roboter im Alltag
Wann: Haushalt, Laden, Lieferung. Erst freie Videos `roboter-alltag` prüfen!
```
a humanoid robot carefully loads plates into a dishwasher in a modern kitchen, natural morning light, handheld
camera feel at medium distance, calm everyday mood, vertical 9:16, cinematic 3D animation, photorealistic, no text
```

### 9. Viele gleiche Roboter (Größenkontrast)
Wann: „400 Roboter in einer Halle“, Flotten.
```
wide high-angle shot of a huge hall filled with hundreds of identical humanoid robots working at identical kitchen
stations in perfect rows, slow crane move upward revealing the scale, soft industrial light, vertical 9:16,
cinematic 3D animation, no text, no logos
```

### 10. Roboter baut Roboter
Wann: automatisierte Fertigung, X-Humanoid.
```
a wheeled robot with two arms precisely inserts a chip into the open torso of a humanoid robot lying on a workbench,
close-up, slow orbit, clean lab lighting, focused mood, vertical 9:16, cinematic 3D animation, no text, no logos
```

### 11. Ende / Loop zurück zum Hook
Wann: letzte 1–2 Sätze. Möglichst denselben Clip wie der Hook verwenden (Loop) – kostet nichts.
Sonst: Vorlage 1 oder 2 als Weitwinkel, ruhiger als der Hook.

## Bildsprache (aus Vorbildern des Nutzers, 29.12.2026 – Prinzipien nutzen, Look nicht kopieren)
- **Sinnbild statt Illustration:** Pro Kernsatz ein Bild, das die Aussage übersetzt. Geheimes Modell → Figur im
  Tresor; Jobverlust/Andrang → Wartende im Flur; zu viel für einen Menschen → Schreibtisch vor Papiertürmen;
  versteckte Anlage → eine Halle leuchtet kalt in einer warmen Stadt.
- **Licht erzählt:** kalte Umgebung (blau/grau), EINE warme Lichtquelle auf dem, worum es geht.
- **Menschen ohne Gesicht:** vereinfachte, gesichtslose Figuren oder Rückenansicht. Nie echte Personen erkennbar.
- **Größe zeigen:** kleine Figur vorn, Reihen bis zum Horizont, oder Blick von schräg oben.
- **Eigener Look:** unser hellgrauer Roboter mit dunklem Visier und bernsteinfarbenem Lichtstreifen
  (`data/agent/stories/figure-loop/ref_robot.png`) als Wiedererkennung. Kantige Low-Poly-Figuren sind das
  Markenzeichen eines anderen Kanals – nicht nachbauen.
- **Echtes Material kenntlich machen:** freie echte Aufnahmen/Fotos mit feinen Scanlinien und Quellzeile, damit
  Zuschauer echt und animiert unterscheiden.

### Karten
- Dunkle, leicht gekippte Tafel; Titel, darunter klein Zeitraum/Stand; Vergleich als zwei Balken (grau = vorher,
  gelb = heute); große Zahl rechts; unten Quelle bzw. „Schätzung von …“.
- Große Zahlen greifbar machen: Kästchenraster mit Legende („1 Feld = 1.000“). Eigene Umrechnungen nur mit
  sichtbarem Rechenweg.
- Artikel-Karte: selbst gesetzt (keine fremden Fotos/Logos), Zeilen nacheinander scharf, gelber Marker läuft über
  2–4 Schlüsselwörter, wörtliches Zitat + Quelle + Datum.

### 12. Tresor / Geheimnis
```
two faceless simplified figures seen from behind stand before a huge open steel vault, inside a single humanoid robot
is lit by one warm golden spotlight, everything else cold dark blue, slow push-in between the figures, vertical 9:16,
cinematic 3D animation, no text, no logos
```
### 13. Halle in der nächtlichen Stadt
```
high aerial view of a dark city at night with warm lit windows, in the middle one long low industrial hall glows cold
white through its roof windows, light rain, slow descending camera, vertical 9:16, cinematic 3D animation, no text
```
### 14. Mensch vor der Maschinenarbeit
```
a faceless simplified person seen from behind sits at a small wooden desk under one warm lamp, in front of them towering
stacks of paper and rows of humanoid robots working in cold light, slow pull back, vertical 9:16, cinematic 3D, no text
```
### 15. Warten im Flur
```
faceless simplified people in office clothes sit in two long rows facing each other in a cool grey corridor, a warm lit
door at the far end, slow dolly toward the door, vertical 9:16, cinematic 3D animation, no text, no logos
```

## Nach dem Erzeugen
- Gute Clips mit `agent library-add` aufnehmen (Notiz: welches Modell/welche Figur, wofür geeignet).
- Funktionierende Prompts hier ergänzen, misslungene mit Grund notieren („Messer statt Schere“).
