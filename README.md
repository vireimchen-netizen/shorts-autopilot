# Shorts Autopilot 🎬

Macht aus langen Videos automatisch Shorts/Reels (wie Ssemble / Opus Clip), lädt sie auf
YouTube und Instagram hoch und lernt aus den Zahlen, welche Clips ankommen.
**100 % kostenlos**: alles läuft lokal bzw. über die kostenlosen offiziellen APIs.

## Zwei Arten von Themen
- **🎨 Animierte Shorts (KI):** Die App findet erfolgreiche YouTube-Videos als Ideengeber (offizielle API, kein Download),
  recherchiert Fakten in Wikipedia, schreibt mit einer lokalen KI ein eigenes englisches Skript, vertont es (Piper)
  und unterlegt es mit Stock-Videos (Pexels). Einmalig unter *Einstellungen → KI-Werkzeuge installieren*.
- **✂ Clips aus freien Videos:** schneidet Highlights aus Videos mit freier Lizenz (siehe unten).

## Was passiert (Clips)
1. **Quellen finden** – sucht passende Videos mit freier Lizenz in **Internet Archive, Wikimedia Commons und NASA** (Download ausdrücklich erlaubt)
   Kanäle oder eigene Videos (alles in der Web-Oberfläche einstellbar).
2. **Transkribieren** – lokal mit Whisper (faster-whisper), mit Zeitstempel pro Wort.
3. **Highlights finden** – bewertet jede mögliche 20–55-s-Passage: Hook am Anfang, Fragen,
   Signalwörter, Zahlen, Lautstärke/Emotion, Sprechtempo, abgeschlossene Sätze.
   Optional bewertet ein lokales LLM (Ollama) zusätzlich und schreibt Titel.
4. **Rendern** – 1080×1920, Kamera folgt dem Gesicht des Sprechers, animierte
   Wort-für-Wort-Untertitel (aktives Wort gelb).
5. **Hochladen** – YouTube Data API (beliebig viele Kanäle) und Instagram Reels.
   Quelle + Lizenz werden automatisch in die Beschreibung geschrieben (Pflicht bei CC-BY).
6. **Tracken & Lernen** – holt Views, Likes, Kommentare, Shares, Saves; zeigt Top/Flop,
   beste Länge, beste Uhrzeit, beste Quellen – und passt die Highlight-Bewertung an.

## Installation
```bash
# Python 3.10+ und ffmpeg nötig
pip install -r requirements.txt
python app.py          # → http://localhost:8080 im Browser öffnen
```

## Die Oberfläche
| Reiter | Was du dort machst |
|---|---|
| **Themen** | Pro Thema (z. B. Motivation, Wissenschaft, Business) eigene Eingänge, eigene Konten, eigene Vorschläge und eigene Auswertung. Clips eines Themas gehen **nur** an die Konten dieses Themas; die App lernt pro Thema, was ankommt. |
| **Eingänge** | Woher die Videos eines Themas kommen: **Suchbegriffe** (beliebte Creative-Commons-Videos), **Kanäle** (beliebteste Videos eines Kanals) und **einzelne Videos** (Link oder eigene Datei hochladen). Jeweils als „nur Creative Commons“ oder „eigen/lizenziert“ markieren. |
| **Ausgänge** | Wohin hochgeladen wird – jedes Konto gehört zu einem Thema: beliebig viele **YouTube-Kanäle** (Login per Klick) und **Instagram-Konten** (User-ID + Token). Jeder Ausgang kann eigene Hashtags und Sichtbarkeit haben, lässt sich testen, pausieren oder löschen. |
| **Start** | Läufe starten (Eingänge → Clips, Hochladen, Statistiken, Komplettlauf) mit Live-Protokoll. |
| **Vorschläge** | Jeder neue Clip landet hier als Vorschlag: ansehen, Titel anpassen, **Anfang/Ende und Hook-Text ändern**, dann **✓ Freigeben** (wird beim nächsten Lauf gepostet), **🚀 Jetzt posten** oder **✗ Ablehnen**. Gepostet wird nur, was du freigibst. In den Einstellungen abschaltbar, dann postet die App alles automatisch. |
| **Auswertung** | Top/Flop, beste Länge, beste Uhrzeit, beste Quellen, gelernte Gewichtung. |
| **Einstellungen** | Clip-Länge, Anzahl, Untertitel-Stil, Hook-Text, verteiltes Posten (Abstand, Zeitfenster, YouTube-Tageslimit), Speicher & automatisches Aufräumen, Zeitplan, Push, Updates … |

Alles wird in `config.yaml` gespeichert, die Logins in `data/tokens/`. Beides bleibt auf deinem
Rechner und wird nicht mit ins Git-Repository geladen.

### YouTube-Ausgang einrichten (einmalig, kostenlos)
1. https://console.cloud.google.com → Projekt anlegen → **YouTube Data API v3** aktivieren.
2. *OAuth-Zustimmungsbildschirm* einrichten (extern, dich als Testnutzer eintragen).
3. *Anmeldedaten → OAuth-Client-ID → Desktop-App* → JSON herunterladen.
4. In der App unter **Ausgänge** die JSON hochladen → Kanal-Namen eingeben → **Hinzufügen & verbinden**
   → bei Google den gewünschten Kanal wählen. Für jeden weiteren Kanal nur noch Schritt 4.

> Kontingent: 10.000 Einheiten/Tag pro Google-Projekt, ein Upload kostet ~1.600 → **ca. 6 Uploads/Tag**.
> Solange die Google-App nicht verifiziert ist, kann YouTube Uploads auf „privat“ setzen –
> dann bei Google die Prüfung beantragen (kostenlos).

### Instagram-Ausgang einrichten
Instagram **Business- oder Creator-Konto** mit Facebook-Seite → App auf developers.facebook.com
→ „Instagram Graph API“ mit `instagram_content_publish` + `instagram_manage_insights` →
Long-lived Token und IG-User-ID in der App unter **Ausgänge** eintragen → **Testen**.

## 📱 Vom Smartphone bedienen
Die App läuft auf deinem PC, du bedienst sie vom Handy:
```bash
python app.py --lan
```
Im Terminal erscheinen Adresse, Passwort und ein QR-Code → mit dem Handy scannen (gleiches WLAN),
Passwort eingeben, im Browser **„Zum Startbildschirm hinzufügen“** – fertig, sieht aus wie eine App.
- YouTube-Konten verbinden geht auch vom Handy: nach dem Google-Login die Adresse der „nicht erreichbaren“ Seite kopieren und in der App einfügen.
- **Push bei neuen Vorschlägen:** kostenlose App **ntfy** installieren, unter *Einstellungen → Handy*
  einen geheimen Kanalnamen eintragen und in ntfy denselben Namen abonnieren.
- **Unterwegs (außerhalb des WLANs):** kostenlos mit **Tailscale** auf PC und Handy – dann die
  Tailscale-Adresse des PCs öffnen. Die App nicht direkt ins Internet freigeben.
- Der PC muss laufen. **Rund um die Uhr ohne PC:** kostenloser Cloud-Server – Schritt-für-Schritt in
  **[CLOUD.md](CLOUD.md)** (Installation mit einem Befehl, Zeitplan & YouTube-Login direkt vom Handy).

## Kommandozeile (optional)
```bash
python main.py inputs          # Eingänge → Clips
python main.py upload [--to NAME]
python main.py track | report
python main.py auto            # alles in einem Rutsch
```

## Vollautomatisch
- **Eigener PC/Server:** `crontab -e` → `17 8,18 * * * cd /pfad/shorts-autopilot && python main.py auto`
- **Mit Freigabe:** Lass die App auf deinem PC laufen (`python app.py`) und per Cron regelmäßig
  `python main.py inputs` (neue Vorschläge) und `python main.py upload` (Freigegebenes posten).
- **Kostenlos in der Cloud (GitHub Actions)** – nur sinnvoll ohne Freigabe (Einstellung abschalten),
  da die Vorschläge dort nicht in deiner Oberfläche erscheinen: `.github/workflows/autopilot.yml`.
  Erst lokal in der App alles einrichten, dann `python main.py export-secrets` ausführen und die
  drei Werte als Repository-Secrets `CONFIG_YAML`, `CLIENT_SECRET_JSON`, `YT_TOKENS_JSON` anlegen.

## ⚠️ Rechtliches – bitte lesen
Fremde Videos ohne Erlaubnis zu schneiden und neu hochzuladen ist eine Urheberrechtsverletzung:
Folge sind Copyright-Strikes, Demonetarisierung und nach 3 Strikes die **Löschung des Kanals**;
YouTube stuft solche Kanäle außerdem als „wiederverwendete Inhalte“ ein. Deshalb verarbeitet die
App nur **Creative-Commons-Videos** (mit automatischer Quellenangabe) oder Videos, die du mit
in der App als „eigen/lizenziert“ markierst. Für Clips von großen Creatorn: viele erlauben
Clipping ausdrücklich (Clip-Programme) – frag nach oder nutze deren Programm, dann „eigen/lizenziert“.
