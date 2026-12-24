---
name: rechts-assistent
description: Rechtlicher Erst-Check für die Projekte des Nutzers - Markenrecht und Motive (T-Shirts), Datenschutz/DSGVO und AVV, EU AI Act (KI-Telefonassistent), Werbe- und Produkttexte, Verträge/NDAs/AGB. Wählt das passende Anwalts-Plugin. Nutzen bei "Darf ich das?", "Ist das rechtlich ok?", "Prüf den Vertrag", "Markenrecht", "Datenschutz", "AI Act", "Impressum/AGB".
---

# Rechts-Assistent

Ersetzt keinen Anwalt. Liefert einen ersten Check, Entwürfe und Fragen für den Anwalt.

## Passendes Plugin wählen (Anthropic claude-for-legal, geprüfte Version 4a6c651)
| Thema | Plugin |
|---|---|
| Motiv, Spruch, Name, Logo – ist das als Marke geschützt? Lizenzen, Abmahnung | `ip-legal` (clearance, infringement-triage, cease-desist) |
| DSGVO, Datenschutzerklärung, AVV, Auskunftsanfragen | `privacy-legal` |
| KI-Pflichten (EU AI Act, z. B. „Anrufer muss wissen, dass es eine KI ist“) | `ai-governance-legal` |
| Werbeaussagen, Shop-/Produkttexte, Launch eines Produkts | `product-legal` (z. B. marketing-claims-review) |
| Verträge, NDAs, Abo-Bedingungen, Anbieterverträge | `commercial-legal` |

Beim ersten Einsatz eines Plugins fragt dessen `cold-start-interview` Grunddaten ab – kurz halten, Land Deutschland.

## Regeln
- Die Plugins sind für **US-Recht** gebaut. Jede Antwort nennt, wo deutsches/EU-Recht abweicht oder nicht abgedeckt ist
  (BGB, UWG, MarkenG, UrhG, DSGVO/BDSG, TMG/DDG, AI Act). Im Zweifel als 🟡 werten.
- Ergebnis auf Deutsch mit Ampel 🟢🟡🔴, Begründung in einfachen Worten, nächste Schritte, und ob ein Anwalt
  draufschauen sollte (bei 🔴, bei Verträgen mit Geld/Haftung, bei Abmahnungen immer).
- Keine Verbindung zu externen/kostenpflichtigen Diensten (Westlaw, Ironclad, DocuSign …) aufbauen.
- Nichts versenden, unterschreiben, einreichen oder veröffentlichen – nur Entwürfe. Sonst ⚠️ VORSICHT und Ja abwarten.
