---
name: story-short
description: Erzählt eine aktuelle, wahre KI-/Robotik-Geschichte als Short mit Spannungsbogen (Hook, Wendung, Auflösung) – recherchiert, prüft Fakten, schreibt Skript EN+DE mit Szenenplan für 3D-/KI-Video (Higgsfield) und lässt die App produzieren. Nutzen bei "Erzähl eine Geschichte als Short", "Story-Short", "Geschichte mit Spannungsbogen", "Mach einen Short über <aktuelles Ereignis> als Geschichte".
---

# Story-Short: wahre Geschichte mit Spannungsbogen

Ziel: Zuschauer sollen nach 1 Sekunde wissen „hier passiert etwas“, und bis zum Ende wissen wollen, wie es ausgeht.
Kanal: „AI&Robotics“. Erzählt wird **eine** aktuelle, belegte Geschichte – keine Nachrichtenübersicht.

## 1. Geschichte finden (Recherche)
- Quellen: Web-Suche (letzte 2–4 Wochen), `.venv/bin/python main.py agent ideas --topic NAME --limit 15`
  (ohne `.venv` → `python3`). Bereits gemachte Storys (`already_done`) überspringen.
- Eine Geschichte taugt nur, wenn sie hat:
  1. **Eine Figur** (Roboter, KI, Forscherin, Firma, Land) – jemand, mit dem man mitgehen kann.
  2. **Einen Konflikt / ein Hindernis** (Problem, Gegner, Frist, Risiko, Rätsel).
  3. **Eine Wendung** (Überraschung, Zahl, die schockiert, unerwarteter Ausgang).
  4. **Eine Bedeutung für den Zuschauer** („Was heißt das für dich?“).
- 2–3 Kandidaten mit Hook und Bogen in je 3 Zeilen dem Nutzer zeigen, er wählt.

## 2. Fakten prüfen – Pflicht
- Jede Zahl, jedes Datum, jeden Namen in **mindestens einer Originalquelle** (Firma, Behörde, Fachartikel) oder
  zwei unabhängigen seriösen Medien prüfen. Übersichtsseiten/Blogs reichen nicht.
- Unsicheres weglassen oder als Behauptung kennzeichnen („laut Firma …“). Nichts erfinden, nichts zuspitzen,
  was nicht stimmt. Quellenliste im Ergebnis mitliefern.
- Keine echten Personen im Bild nachbauen; Personen höchstens als Silhouette/Rückenansicht oder neutral.

## 3. Bogen bauen (≈ 60 s ≈ 140–160 Wörter EN)
| Zeit | Teil | Aufgabe |
|---|---|---|
| 0–2 s | **Hook** | Ein Satz (max. 10 Wörter) + starkes Bild. Behauptung, Zahl oder Frage, die eine Lücke öffnet. Kein „Imagine…“, kein „In this video…“. |
| 2–10 s | **Ausgangslage** | Wer? Was will er/sie? Warum ist das schwer? |
| 10–35 s | **Steigerung** | 2–3 Schritte, jeder macht es ernster (Versuch, Rückschlag, neue Hürde). Alle 5–8 s neue Info oder neues Bild. |
| 35–48 s | **Wendung** | Die Überraschung / Auflösung des Hooks. Konkrete Zahl oder Bild. |
| 48–58 s | **Bedeutung** | Was heißt das für die Welt / für dich? Ein Satz. |
| 58–60 s | **Offene Schleife** | Frage an die Zuschauer oder Satz, der zum Anfang zurückführt (Loop). |

Regeln:
- Kurze, gesprochene Sätze. Präsens („Ein Roboter steht vor dem Tor…“) wirkt wie Film.
- **Mikro-Spannung:** Jede Szene endet mit einem Grund, weiterzuschauen („Doch dann…“, „Das Problem:“, Zahl erst
  im nächsten Satz).
- Den Hook-Versprechen **wirklich** einlösen – sonst fühlen sich Zuschauer betrogen.
- Hilfreich: Skill `viral-hooks` für 5 Hook-Varianten, dann die stärkste nehmen.

## 4. Szenenplan für 3D / KI-Video
5–8 Szenen à 5–10 s. Pro Szene:
- `line`: der gesprochene Text dieser Szene.
- `image`: englische Bildbeschreibung (für das App-Bild / Startbild).
- `video_prompt`: englischer Prompt für Higgsfield (Seedance): Einstellung (close-up/wide), Kamerabewegung
  (slow push-in, orbit, tracking), Licht, Stimmung, Stil „cinematic 3D animation, Pixar-like lighting“ o. ä.,
  9:16, keine Texte/Logos im Bild.
- Wiederkehrende Figur: einmal beschreiben (Figurenblatt), in jeder Szene gleich benennen; mit Higgsfield ein
  Referenzbild erzeugen und für alle Szenen nutzen (Konsistenz).
- Erste Szene = stärkstes Bild (ist auch Vorschaubild).

## 5. Ehrlich bewerten
Je 1–10: `hook` (stoppt es den Daumen?), `tension` (will man das Ende wissen?), `twist`, `truth` (alles belegt?),
`goal_fit`. Unter 7 im Schnitt → überarbeiten oder andere Geschichte. Dem Nutzer Skript (EN), Szenenplan,
Bewertung und Quellen zeigen und **OK holen, bevor** produziert wird.

## 6. Produzieren
- **Higgsfield kostet Credits:** vorher mit `estimate_video_cost` den Gesamtpreis aller Szenen ermitteln und mit
  „⚠️ VORSICHT:“ nennen (Credits, wofür). Erst nach Ja erzeugen. Kein Geld ausgeben ohne Ja.
- Ohne Higgsfield (oder als Vergleich) produziert die App mit eigenen Bildern:
  Skript-Datei wie im Skill `short-skripten` (Format `en`/`de` mit `scenes[{line, image}]`, `review`), zusätzliche
  Felder (`video_prompt`, `sources`) stören nicht.
  - Prüfen: `.venv/bin/python main.py agent produce --topic NAME --file data/agent/story.json --check`
  - Produzieren (dauert, im Hintergrund): `… agent produce --topic NAME --file data/agent/story.json`
- Ergebnis landet als Vorschlag; Freigeben/Posten nur nach ausdrücklichem OK (Skill `shorts-pruefen`).

## Beispiel-Hooks (Muster, nicht kopieren)
- „Ab dem 29. Dezember darf dieser Roboter China nicht mehr verlassen.“
- „50 Jahre scheiterten Genies an diesem Rätsel. Eine KI brauchte vier Tage.“
- „Dieser Roboter kostet so viel wie ein Auto – und ab Januar wird er gebaut.“
