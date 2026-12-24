---
name: vermarktung
description: Vermarktungsplan für ein Produkt des Nutzers (Shorts-Kanal, T-Shirts, BlinkThis, Telefon-Assistent, neue Ideen) - Zielkunde, Positionierung, Kanäle, Texte, Launch, Preis, erste 30 Tage. Nutzt das Plugin marketing-skills. Nutzen bei "Wie vermarkte ich …?", "Marketing", "Wie finde ich Kunden?", "Launch planen", "Texte für die Seite", "Werbung".
---

# Vermarktung

Baut auf dem Skill `ideen-check` auf (Zielkunde, Zahlungsbereitschaft). Nutzt die Skills aus dem Plugin
`marketing-skills` (coreyhaines31/marketingskills, geprüfte Version 52e78c7).

## Ablauf
1. **Steckbrief:** Mit `product-marketing` den Steckbrief anlegen bzw. lesen (`.agents/product-marketing.md` im
   Projektordner): Zielkunde, Problem, Nutzen, Preis, Konkurrenz, Sprache der Kunden.
2. **Kanäle wählen:** dort, wo die Zielkunden wirklich sind – höchstens 2–3 Kanäle gleichzeitig.
   Passende Skills je Fall: `launch`, `copywriting`, `social`, `seo-audit`, `ai-seo`, `aso` (Apps), `pricing`,
   `offers`, `referrals`, `lead-magnets`, `ad-creative`, `influencer-marketing`, `marketing-plan`.
3. **30-Tage-Plan:** konkrete Schritte pro Woche, mit Zeitaufwand, Kosten und Kennzahl (z. B. Besucher,
   Wartelisten-Einträge, Verkäufe). Dazu fertige Textentwürfe.
4. **Rückblick** nach 30 Tagen: was hat funktioniert, was nicht, Plan anpassen.

## Regeln
- **Nur Entwürfe:** nichts posten, keine E-Mails/Nachrichten an Dritte senden, keine Anzeigen schalten,
  keine Konten anlegen. Dafür immer ⚠️ VORSICHT und Ja des Nutzers.
- **Kosten:** Bezahlte Werbung, Tools oder Dienste vorher mit Betrag melden (⚠️ VORSICHT) und Ja abwarten.
  Skripte, die kostenpflichtige APIs nutzen (z. B. ScrapeCreators in `reverse-engineer-marketing`), nicht verwenden.
- **Deutsches Recht:** Kalt-E-Mails/-Anrufe/-SMS (UWG §7) und Werbeaussagen, Gewinnspiele, Influencer-Kennzeichnung
  sind heikel → im Zweifel Skill `rechts-assistent`.
- Die Skills sind auf den US-Markt zugeschnitten: Kanäle und Ton an den deutschsprachigen Markt anpassen.
- Für Shorts/Reels/TikTok zusätzlich die vorhandenen Viral-Skills nutzen.
