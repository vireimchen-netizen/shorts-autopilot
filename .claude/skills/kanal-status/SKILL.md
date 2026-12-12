---
name: kanal-status
description: Überblick über den YouTube-Kanal „AI&Robotics“ und die Shorts-Autopilot-App - Version, Themen, Kanäle, offene Vorschläge, Uploads der letzten 24 h, Fehler. Nutzen bei "Wie läuft der Kanal?", "Status", "Was ist los?", "Gibt es Fehler?" oder als ersten Schritt vor jeder Kanal-Aufgabe.
---

# Kanal-Status

Alle Befehle im Repo-Ordner ausführen (dort liegt `config.yaml`). Ausgabe ist JSON.

1. `.venv/bin/python main.py agent status`
2. Wenn `recent_failures` Einträge hat: Ursachen gruppieren (gleiche Fehlerart zusammenfassen) und erklären.
   Bekannte Muster:
   - "Prüfinstanz: Skript abgelehnt" → normal, Story war zu schwach; nur auffällig, wenn fast alles abgelehnt wird
     (dann `review_min` oder Kanalziele prüfen).
   - Cloudflare/Pollinations/Kontingent → Bild-Kontingent für heute aufgebraucht.
   - "fehlt" / "ungültig" → Einstellung oder Schlüssel fehlt; dem Nutzer sagen, wo in der App.
3. Prüfen und ansprechen, falls zutreffend:
   - Kanal mit `connected: false` oder `enabled: false`
   - Thema mit `language: both`, aber ein YouTube-Kanal des Themas hat `language: all` → er bekommt beide
     Sprachen. Meist soll der englische Kanal `en` und der deutsche `de` haben
     (`.venv/bin/python main.py agent output NAME --language en`; erst nach OK des Nutzers ändern).
   - `goals` leer → Kanalziele fehlen, die Prüfinstanz nutzt nur Standardziele. Skill `kanal-analyse` anbieten.
   - viele `suggested` Clips → Skill `shorts-pruefen` anbieten.
4. Antwort auf Deutsch, kurz: Zustand in 3–6 Punkten, dann konkrete nächste Schritte.

Nichts ändern, nur berichten.
