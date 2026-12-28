---
name: musik-studio
description: Songs schreiben und bauen - Text, Hook, Akkorde, Melodie als MIDI und Hörprobe (kostenlos, offline), dazu Remixe und neue Lieder auf Basis bestehender, immer mit Rechte-Ampel vor jedem Song. Nutzen bei "Mach einen Song", "Schreib mir einen Songtext", "Remix", "Lied im Stil von", "neues Lied auf Basis von", "Musik für Spotify", "Hintergrundmusik für die Shorts".
---

# Musik-Studio

Ziel: mit dem Nutzer eigene Songs bauen, die er **rechtssicher** veröffentlichen darf, und zwar **komplett
kostenlos**. Antworten auf Deutsch, einfach erklärt (der Nutzer ist kein Musiker und oft am Handy).

## Grundregeln

- **Nur kostenlose Wege.** Kostet ein Schritt Geld oder Credits (Suno-Abo, Higgsfield, bezahlte Distributoren,
  Sample-Abos), nicht ausführen, sondern mit „⚠️ VORSICHT:“, Betrag und kostenloser Alternative melden.
- **Rechte-Ampel vor jedem Song** (siehe unten). Bei 🔴 nicht weiterbauen. Ist der Skill `rechts-assistent`
  vorhanden, für 🟡-Fälle ihn zusätzlich fragen.
- **Kein Kopieren:** keine fremden Textzeilen, keine fremde Hook-Melodie, keine Stimmen echter Künstler
  (keine Stimmklone), keine echten Künstlernamen in Titel, Künstlername oder Beschreibung.
- **Eigener Anteil sichtbar machen:** Spotify kennzeichnet Künstler, deren Identität KI-erzeugt ist („AI Persona“,
  seit 08/2026), und empfiehlt sie standardmäßig nicht. Also kein erfundenes, fotorealistisches Künstlerprofil;
  ein ehrliches Pseudonym ist in Ordnung. Rein KI-erzeugte Musik ist in Deutschland nicht urheberrechtlich geschützt. Darum soll der Nutzer
  möglichst selbst beitragen: Text mitschreiben, selbst singen oder einsprechen, Melodie mit auswählen.
  Den KI-Anteil bei der Veröffentlichung ehrlich angeben.
- **Veröffentlichen, Hochladen, Anmelden bei Diensten nur nach ausdrücklichem Ja** (beginnt mit „⚠️ VORSICHT:“).
- **Nichts installieren ohne Ja** (z. B. Demucs). Vorher Quelle, Paketnamen und was es tut zusammenfassen.

## Ablage

Je Song ein Ordner `musik/<kurzname>/` im Projektordner:
`idee.md` (Ziel, Stimmung, Vorbild), `text.md` (Songtext mit Abschnitten), `song.json` (Noten),
`song.mid`, `vorschau.wav` / `.mp3`, `rechte.md` (Ampel mit Begründung, Quellen und Lizenzen von Fremdmaterial).

## Ablauf: neuer Song

1. **Kurz fragen** (eine Runde, höchstens 4 Fragen): Wofür (Spotify, Shorts-Hintergrund, Hobby)? Stimmung und
   Genre? Sprache? Singt der Nutzer selbst, spricht er, oder instrumental?
2. **Konzept:** Titel, eine Zeile Kernaussage, Tempo (bpm), Tonart, Aufbau
   (z. B. Intro – Strophe – Pre-Chorus – Refrain – Strophe – Refrain – Bridge – Refrain – Outro).
3. **Text** (falls gesungen): starke Hook in den ersten 30 Sekunden, Refrain einfach und wiederholbar,
   gleiche Silbenzahl in parallelen Zeilen, Betonung des Wortes auf der Betonung des Takts, konkrete Bilder statt Floskeln.
4. **Musik als Noten** in `song.json` (Format siehe `musik.py`, Kopf der Datei):
   Akkordfolge für Pad/Piano, Bass auf den Grundtönen, Schlagzeugmuster, Melodie der Hook.
   Gute Hook-Melodie: kleiner Tonumfang, eine wiederkehrende Figur, ein Höhepunkt, endet auf einem Akkordton.
5. **Prüfen und bauen.** `musik.py` liegt im Ordner dieses Skills, auf dem Server
   `~/.claude/skills/musik-studio/musik.py` (sonst `global-skills/musik-studio/musik.py` im Repo shorts-autopilot):
   ```
   M=~/.claude/skills/musik-studio/musik.py
   python3 $M pruefen  musik/<name>/song.json
   python3 $M midi     musik/<name>/song.json musik/<name>/song.mid
   python3 $M vorschau musik/<name>/song.json musik/<name>/vorschau.wav
   ffmpeg -y -i musik/<name>/vorschau.wav -b:a 128k musik/<name>/vorschau.mp3   # falls ffmpeg da ist
   ```
   Die Vorschau ist bewusst einfach (eingebauter Synthesizer, 32 kHz mono): nur zum Anhören von Melodie, Tempo
   und Aufbau, **nie veröffentlichen**. Höchstens 15 Instrument-Spuren plus Drums.
6. **Zweite Instanz prüfen lassen**, bevor der Nutzer es sieht: Subagent (`sonnet`) liest Text und `song.json`:
   Hook stark? Reime und Silben sauber? Melodie singbar? Rechte-Ampel richtig? Klingt etwas zu nah an einem
   bekannten Song? Mängel selbst beheben, höchstens 2 Runden.
7. **Abgeben:** Vorschau-Datei, Text, Rechte-Ampel und die nächsten Schritte für den fertigen Klang (unten).
   Die Dateien dem Nutzer schicken (MP3 zum Anhören, MIDI zum Weiterbauen), damit er sie am Handy hat.

**Singt der Nutzer nicht selbst:** instrumental bauen (Lo-Fi, Ambient, Hintergrundmusik für die Shorts) oder
Sprechgesang/Erzählung mit eigener Stimme. Kostenlose KI-Gesangsstimmen, die kommerziell erlaubt und gut sind,
gibt es derzeit kaum; nichts davon ohne Lizenzprüfung nutzen.

## Fertiger Klang – kostenlos

| Schritt | Kostenloses Werkzeug | Hinweis |
|---|---|---|
| Song aus der MIDI-Datei fertig bauen | **BandLab** (App und Browser) oder **LMMS** (PC, freie Software) | MIDI importieren, je Spur ein besseres Instrument wählen. Die genauen Schritte in der aktuellen BandLab-Version vorher nachsehen, nicht raten. |
| Gesang oder Sprechstimme aufnehmen | **BandLab** am Handy, **Audacity** am PC | eigene Stimme = eigener Anteil und Schutz |
| Noten ansehen und ändern | **MuseScore** | auch zum Ausdrucken |
| Mastering (Lautheit) | **BandLab Mastering** | für Spotify etwa −14 LUFS. Gratis-Umfang vorher prüfen, BandLab ändert Tarife. |
| Fertige Datei | Export als **WAV, 44,1 kHz, 16 Bit, stereo** | dazu ein Cover 3000 × 3000 Pixel ohne fremde Bilder oder Logos |
| Auf Spotify bringen | **RouteNote Free**: ohne Jahresgebühr, behält laut Vergleichsseiten etwa 15 % der Einnahmen | ⚠️ Vorher auf der RouteNote-Seite klären, ob Songs mit KI-Anteil im Gratis-Tarif erlaubt sind (Quellen widersprechen sich). Anmeldung und Upload nur nach Ja. |

**Erwartung ehrlich nennen:** Spotify zahlt erst ab 1.000 Streams pro Titel in 12 Monaten, grob 0,3 Cent pro
Stream. Einnahmen sind steuerpflichtig (über das Gewerbe des Nutzers).

Nicht verwenden: **Cakewalk/Sonar** (inzwischen kostenpflichtige Mitgliedschaft), **Suno kostenlos** (nur nicht-kommerziell erlaubt, also nicht für Spotify), **Udio**
(keine Downloads), **Higgsfield-Audio** (kostet Credits).

## Remix

Nur mit Material, das ausdrücklich erlaubt ist:
- **Offizielle Remix-Wettbewerbe** oder Spuren, die der Künstler mit Lizenz freigibt (Bedingungen in `rechte.md` notieren).
  Achtung: Wettbewerbe verbieten oft, den Remix selbst auf Spotify zu veröffentlichen.
- **Creative-Commons-Material**: Lizenz genau lesen.
  - **CC0**: frei nutzbar.
  - **CC BY**: erlaubt; Urheber, Lizenz mit Link und „bearbeitet“ angeben (z. B. in der Beschreibung).
  - **CC BY-SA**: wie BY, aber der ganze Song muss dann unter derselben Lizenz stehen → 🟡, mit Nutzer klären.
  - **NC** (nicht kommerziell) und **ND** (keine Bearbeitung): für Spotify ungeeignet.
  Quellen z. B. Freesound (Samples), ccMixter (Spuren).
- **Eigene Songs** des Nutzers neu abmischen.
- **Alte Werke** (Komponist und Texter vor über 70 Jahren gestorben, gezählt ab Ende des Todesjahres,
  z. B. viele Volkslieder, Klassik): Melodie und Text sind frei, also **selbst neu einspielen**. Geschützt bleiben
  fremde Aufnahmen, moderne Arrangements, neuere Übersetzungen oder Texte und gedruckte Notenausgaben;
  darum aus alten Quellen oder aus eigenem Wissen arbeiten.

Spuren trennen (Gesang, Beat, Bass) nur für erlaubtes Material. Kostenlos: **BandLab Splitter** im Browser oder
**Demucs** (freie Software, MIT-Lizenz) auf dem Server. Demucs muss erst installiert werden (Python-Paket `demucs`
von PyPI, zieht PyTorch mit, mehrere GB): nur nach Ja des Nutzers, Paketname genau prüfen.

## Neues Lied auf Basis eines bestehenden

Erlaubt ist, **was nicht geschützt ist**: Stil, Genre, Tempo, Stimmung, Instrumentierung, Aufbau und übliche
Akkordfolgen. Vorgehen:
1. Vorbild beschreiben lassen (oder aus Wissen): Tempo, Tonart, Aufbau, Instrumente, Stimmung, Thema.
2. Daraus ein **Steckbrief ohne Kopie**: nur diese Merkmale, keine Zeilen, keine Melodie.
3. **Neue** Melodie und **neuer** Text nach dem normalen Ablauf.
4. **Abstandsprüfung** in `rechte.md`: Hook-Melodie, Rhythmus der Hook und Kernzeilen mit dem Vorbild
   vergleichen. Wirkt etwas wiedererkennbar ähnlich → umschreiben. Titel und Beschreibung ohne Namen des Vorbilds.

## Rechte-Ampel

- 🟢 **Grün:** alles selbst geschrieben (mit Claude), nur eigene Klänge, freie Werkzeuge oder CC0-Material.
- 🟡 **Gelb:** CC-BY- oder CC-BY-SA-Material, stark an einem Vorbild orientiert, Lizenzbedingungen unklar → erst klären.
  **Cover** eines fremden Songs: Unverändert nachgespielt ist es in Deutschland beim Streaming meist über die GEMA
  abgedeckt (der Distributor muss es als Cover melden). Mit geändertem Text, Übersetzung oder starker Bearbeitung
  braucht es die Erlaubnis des Musikverlags.
- 🔴 **Rot:** fremde Aufnahme oder Spuren ohne Lizenz, fremde Textzeilen oder Hook-Melodie, Stimmklon,
  NC- oder ND-Material für Spotify, Name eines echten Künstlers im Auftritt → nicht veröffentlichen.

Rechtlicher Hinweis bei jeder Ampel: allgemeine Einordnung, keine Rechtsberatung; bei 🟡 vor dem Veröffentlichen
im Zweifel eine Fachperson oder die Lizenzgeber fragen.
