---
name: design-vorlagen
description: Design-Vorlagen (DESIGN.md) im Stil bekannter Marken wie Apple, Spotify, Airbnb, Notion, Stripe, Shopify, Nike für Webseiten, Landingpages, Shops und Apps. Nutzen, wenn eine Oberfläche gebaut oder umgestaltet wird - "Mach die Seite schöner", "Design wie Apple", "Landingpage", "Shop-Design", "App-Design".
---

# Design-Vorlagen

134 Design-Systeme liegen unter `~/.claude/skills/design-vorlagen/vorlagen/<marke>/DESIGN.md`
(Quelle: VoltAgent/awesome-design-md, MIT, geprüfte Version 990a5dc). Liste: `ls ~/.claude/skills/design-vorlagen/vorlagen`.

## Vorgehen
1. Klären, was gebaut wird und wie es wirken soll (ruhig, verspielt, edel, technisch …).
2. 2–3 passende Vorlagen vorschlagen, z. B.
   - ruhig/aufgeräumt: apple, notion, oura, todoist, linear.app
   - Shop/Produkt: shopify, nike, airbnb, starbucks
   - Tech/Entwickler: stripe, vercel, supabase, raycast
3. Nach Wahl des Nutzers die DESIGN.md lesen und Farben, Schriften, Abstände und Bausteine übernehmen.
   Optional die Vorlage als `DESIGN.md` ins Projekt kopieren, damit alle Agenten dieselbe Grundlage nutzen.

## Regeln
- **Nur Stil-Inspiration, keine Marken-Kopie:** keine Logos, Markennamen, geschützten Schriften, Slogans oder
  einen 1:1-Nachbau (Marken- und Designrecht). Eigene Farben/Logo des Projekts haben Vorrang.
- Barrierefreiheit (Kontrast, Schriftgröße) nicht dem Look opfern.
- Den Hinweis `npx @google/design.md lint` in den Vorlagen nicht ungefragt ausführen (Download aus npm).
