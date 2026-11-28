# ☁️ Shorts Autopilot auf einem kostenlosen Cloud-Server

Ergebnis: Die App läuft rund um die Uhr auf einem Server, erstellt zu festen Uhrzeiten Vorschläge,
schickt dir eine Push-Nachricht, und du gibst am Handy frei. Kein PC nötig.

**Kosten: 0 €** – Oracle Cloud „Always Free“ (4 CPU-Kerne, 24 GB RAM, 200 GB Speicher, dauerhaft kostenlos)
+ Tailscale (kostenlos für private Nutzung) + ntfy (kostenlos).

> Oracle verlangt bei der Anmeldung eine **Kreditkarte zur Identitätsprüfung** (es wird nichts abgebucht,
> solange du nur „Always Free“-Ressourcen nutzt – diese sind in der Konsole mit „Always Free-eligible“ markiert).

---

## Schritt 1 – Oracle-Konto (10 Min.)
1. https://www.oracle.com/cloud/free → **„Kostenlos starten“**.
2. **Home-Region** sorgfältig wählen (z. B. *Germany Central (Frankfurt)*) – sie lässt sich nicht ändern.
3. Kreditkarte zur Prüfung angeben, Konto bestätigen.

## Schritt 2 – Server anlegen (5 Min.)
1. In der Oracle-Konsole: **Compute → Instances → Create instance**.
2. **Image:** *Canonical Ubuntu 24.04*.
3. **Shape:** *Ampere → VM.Standard.A1.Flex* mit **4 OCPUs** und **24 GB** RAM (Always Free).
4. **SSH-Schlüssel:** „Generate a key pair“ → **Private Key herunterladen** und gut aufbewahren.
5. **Create**. Nach 1–2 Minuten steht dort die **Public IP address**.

> Meldung **„Out of capacity“**? Das passiert bei Oracle häufig. Anderes *Availability Domain* wählen,
> später erneut versuchen oder vorerst 2 OCPUs / 12 GB nehmen.

## Schritt 3 – Tailscale (3 Min.)
1. Auf dem **Handy** die App **Tailscale** installieren und ein kostenloses Konto anlegen
   (z. B. mit Google-Login). Verbindung einschalten.

## Schritt 4 – App auf den Server bringen und installieren (10 Min.)
Mit dem Server verbinden – am einfachsten über die **Cloud Shell** in der Oracle-Konsole
(Symbol `>_` oben rechts, funktioniert auch im Handy-Browser) oder am PC im Terminal:
```bash
ssh -i /pfad/zum/private.key ubuntu@DEINE_PUBLIC_IP
```
Code holen – **Variante A (GitHub-Repository):**
```bash
git clone https://github.com/DEIN-NAME/shorts-autopilot.git && cd shorts-autopilot
```
**Variante B (ZIP vom PC hochladen):** auf dem PC
`scp -i private.key shorts-autopilot.zip ubuntu@DEINE_PUBLIC_IP:~` und dann auf dem Server
`sudo apt-get install -y unzip && unzip shorts-autopilot.zip && cd shorts-autopilot`.

Installieren:
```bash
bash deploy/install.sh
```
Das Skript installiert alles, richtet die App als Dienst ein (startet auch nach Neustarts) und
zeigt einen **Tailscale-Link** – öffnen und mit demselben Tailscale-Konto wie am Handy anmelden.
Am Ende stehen **Adresse und Passwort** da, z. B. `http://100.x.y.z:8080`.

## Schritt 5 – Am Handy einrichten (10 Min.)
1. Tailscale am Handy an → die Adresse im Browser öffnen → Passwort → **„Zum Startbildschirm hinzufügen“**.
2. **Themen** anlegen, **Eingänge** hinzufügen.
3. **Ausgänge → YouTube:** `client_secret.json` hochladen (siehe README) → *Hinzufügen & verbinden* →
   bei Google anmelden → die Seite „nicht erreichbar“ ist richtig → **Adresse kopieren und einfügen**.
4. **Einstellungen → Zeitplan:** „Automatisch laufen lassen“ an, z. B. `08:00, 18:00`.
5. **Einstellungen → Handy:** ntfy-Kanal + App-Adresse eintragen, in der ntfy-App abonnieren.

Fertig: Zu den Uhrzeiten entstehen Vorschläge → Push aufs Handy → freigeben → wird beim nächsten
Lauf gepostet (oder sofort mit „🚀 Jetzt posten“).

---

## Gut zu wissen
- **Updates:** In der App unter *Einstellungen → Version & Updates* auf **„Update installieren“** tippen
  (bei Installation über GitHub). Alternativ auf dem Server: `cd shorts-autopilot && bash deploy/update.sh`
- **Von ZIP- auf GitHub-Installation umstellen** (einmalig, Einstellungen bleiben erhalten):
  `cd ~/shorts-autopilot && git init -q && git remote add origin https://github.com/DEIN-NAME/shorts-autopilot.git && git fetch -q origin && git checkout -f -B main origin/main && git branch -u origin/main && bash deploy/update.sh`
- **Protokoll ansehen:** `journalctl -u shorts-autopilot -f`
- **Geschwindigkeit:** 4 ARM-Kerne transkribieren mit Modell `small` etwa 1 Stunde Video in 20–40 Minuten.
- **Sicherheit:** Die App ist nur über Tailscale erreichbar; Oracle blockiert den Port öffentlich.
  Port 8080 bitte **nicht** in Oracle freigeben.
- **Inaktivität:** Oracle kann *Always-Free*-Server zurückfordern, die über 7 Tage fast nichts tun.
  Regelmäßige Läufe per Zeitplan wirken dem entgegen.

## ⚠️ YouTube blockiert manchmal Server-Adressen
YouTube erkennt Rechenzentrums-IPs und verlangt dann *„Sign in to confirm you're not a bot“* –
**Herunterladen** von Videos (Suche/Kanäle/Links) kann dann scheitern. **Hochladen** über die offizielle
API ist davon nicht betroffen, ebenso wenig **eigene Videodateien**, die du in der App hochlädst.

Abhilfe, falls es auftritt: Mit einem **Zweit-Google-Konto** (nicht deinem Hauptkonto!) in YouTube
einloggen, die Cookies mit der Browser-Erweiterung „Get cookies.txt LOCALLY“ exportieren und in der App unter
**Einstellungen → 🍪 YouTube-Downloads** hochladen – die App nutzt sie dann automatisch.
