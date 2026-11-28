# Shorts Autopilot 🎬

Macht aus langen Videos automatisch Shorts/Reels (wie Ssemble / Opus Clip), lädt sie auf
YouTube und Instagram hoch und lernt aus den Zahlen, welche Clips ankommen.
**100 % kostenlos**: alles läuft lokal bzw. über die kostenlosen offiziellen APIs.

## Was passiert
1. **Quellen finden** – sucht beliebte Videos mit **Creative-Commons-Lizenz** (Wiederverwendung erlaubt)
   oder du gibst eigene Videos an (`--own`).
2. **Transkribieren** – lokal mit Whisper (faster-whisper), mit Zeitstempel pro Wort.
3. **Highlights finden** – bewertet jede mögliche 20–55-s-Passage: Hook am Anfang, Fragen,
   Signalwörter, Zahlen, Lautstärke/Emotion, Sprechtempo, abgeschlossene Sätze.
   Optional bewertet ein lokales LLM (Ollama) zusätzlich und schreibt Titel.
4. **Rendern** – 1080×1920, Kamera folgt dem Gesicht des Sprechers, animierte
   Wort-für-Wort-Untertitel (aktives Wort gelb).
5. **Hochladen** – YouTube Data API (beliebig viele Kanäle via `--channel`) und Instagram Reels.
   Quelle + Lizenz werden automatisch in die Beschreibung geschrieben (Pflicht bei CC-BY).
6. **Tracken & Lernen** – holt Views, Likes, Kommentare, Shares, Saves; zeigt Top/Flop,
   beste Länge, beste Uhrzeit, beste Quellen – und passt die Highlight-Bewertung an.

## Installation
```bash
# Python 3.10+ und ffmpeg nötig
pip install -r requirements.txt
cp config.example.yaml config.yaml
```

### YouTube einrichten (einmalig, kostenlos)
1. https://console.cloud.google.com → Projekt anlegen → **YouTube Data API v3** aktivieren.
2. *OAuth-Zustimmungsbildschirm* (extern, dich als Testnutzer eintragen).
3. *Anmeldedaten → OAuth-Client-ID → Desktop-App* → JSON als `client_secret.json` speichern.
4. Erster Upload öffnet einen Login-Link → mit dem Ziel-Kanal anmelden.
   Weitere Kanäle: `python main.py upload --channel zweitkanal`.

> Kontingent: 10.000 Einheiten/Tag kostenlos, ein Upload kostet ~1.600 → **ca. 6 Uploads/Tag**.
> Solange die Google-App nicht verifiziert ist, können Uploads als „privat“ gesperrt werden –
> dann bei Google die Prüfung beantragen (kostenlos).

### Instagram einrichten (optional)
Instagram **Business- oder Creator-Konto** mit Facebook-Seite → App auf developers.facebook.com
→ Produkt „Instagram Graph API“ → Berechtigungen `instagram_content_publish`,
`instagram_manage_insights` → Long-lived Token + IG-User-ID in `config.yaml`, `instagram: true`.

## Benutzung
```bash
python main.py discover                       # CC-Videos finden & Clips erstellen
python main.py process "https://youtu.be/…"   # nur wenn CC-lizenziert, sonst Abbruch
python main.py process mein_podcast.mp4 --own # eigene Videos
python main.py upload                         # Clips hochladen (beste zuerst)
python main.py track                          # Statistiken holen
python main.py report                         # Was läuft gut?
python main.py auto                           # alles in einem Rutsch
```
Fertige Clips liegen in `data/clips/` – du kannst sie vor dem Upload ansehen.

## Vollautomatisch
- **Eigener PC/Server:** `crontab -e` → `17 8,18 * * * cd /pfad/shorts-autopilot && python main.py auto`
- **Kostenlos in der Cloud:** GitHub Actions – siehe `.github/workflows/autopilot.yml`
  (Config und Tokens als Repository-Secrets hinterlegen).

## ⚠️ Rechtliches – bitte lesen
Fremde Videos ohne Erlaubnis zu schneiden und neu hochzuladen ist eine Urheberrechtsverletzung:
Folge sind Copyright-Strikes, Demonetarisierung und nach 3 Strikes die **Löschung des Kanals**;
YouTube stuft solche Kanäle außerdem als „wiederverwendete Inhalte“ ein. Deshalb verarbeitet die
App nur **Creative-Commons-Videos** (mit automatischer Quellenangabe) oder Videos, die du mit
`--own` als eigene/lizenzierte markierst. Für Clips von großen Creatorn: viele erlauben
Clipping ausdrücklich (Clip-Programme) – frag nach oder nutze deren Programm, dann `--own`.
