# Globale Skills für alle Projekte auf dem Server

Quelle für `~/.claude/skills/` auf dem Oracle-Server (gilt für alle Projekte dort).
Eingerichtet vom Zentrale-Auftrag „Pakete einrichten“. Fremde Pakete jeweils fest auf die geprüfte Version gepinnt:

| Paket | Quelle | Commit | Form |
|---|---|---|---|
| design-vorlagen | VoltAgent/awesome-design-md | 990a5dcc995de6690a4af28ad65c2cad0b2eb475 | Skill + 134 DESIGN.md |
| ponytail | DietrichGebert/ponytail | c01848810e995f356b91dfcf5d1d24fa8c5dda67 | nur skills/ponytail/SKILL.md (ohne Hooks) |
| superpowers | obra/superpowers | 522986dabe61efd8bee711a6ffe30df679cf6195 | Plugin, global aus, Telemetrie aus |
| rechts-assistent | anthropics/claude-for-legal | 4a6c651889c97cc9140580363c73e0eb17379c2b | Skill + 5 Plugins (ohne .mcp.json) |
| vermarktung | coreyhaines31/marketingskills | 52e78c716af775e50b80f72025413872aa0b09b5 | Skill + Plugin marketing-skills |

## Eigene Skills (ohne fremde Pakete)

| Skill | Inhalt |
|---|---|
| musik-studio | Songs, Remixe und neue Lieder auf Basis bestehender, kostenlos, mit Rechte-Ampel. `musik.py` (nur Python-Standardbibliothek): Song-JSON → MIDI und WAV-Vorschau. |

**Automatisch übernommen:** Was in `auto-sync.txt` steht, kopiert `deploy/tools.sh` (läuft bei „Update installieren“ und nachts)
über `deploy/sync_skills.py` nach `~/.claude/skills/`. Neue eigene Skills (ohne fremde Pakete) hier anlegen und dort
eintragen. Fremde Pakete nie in `auto-sync.txt` – die richtet eine geprüfte Sitzung mit Ja des Nutzers ein.
