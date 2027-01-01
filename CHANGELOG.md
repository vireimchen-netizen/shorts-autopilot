# Neuerungen

## 2.45.0 – Kommentare lesen, Beschreibung und Tags nachträglich ändern
- 💬 `agent comments` funktioniert jetzt (YouTube verlangt dafür eine eigene Berechtigung).
- ✏️ `agent describe VIDEO_ID --to KANAL --file TEXTE.json` ersetzt Beschreibung und/oder Tags eines geposteten Videos.
- Dafür die Kanäle einmal unter „Konten“ neu verbinden. Ohne das läuft Posten wie bisher.

## 2.44.0 – Zuschauerbindung lesen
- 📈 `agent analytics` zeigt je Short: wie lange zugeschaut wird, wo Zuschauer aussteigen, Shares, neue Abos und Quellen.
  Dafür einmal in Google Cloud die „YouTube Analytics API“ aktivieren und die Kanäle unter „Konten“ neu verbinden.
  Bestehende Verbindungen laufen ohne das weiter wie bisher (Posten geht).
- Zwei in derselben Sekunde abgelegte Videos überschreiben sich nicht mehr.

## 2.43.0 – Eigenes Vorschaubild für Shorts
- 🖼 Die App setzt nach dem Upload das eigene Startbild als Vorschaubild (Feld `thumbnail` bei `add-video`), statt dass
  YouTube irgendein Bild aus dem Video nimmt.
- `agent thumbnail VIDEO_ID --to KANAL --file BILD.jpg` ändert das Vorschaubild eines schon geposteten Videos.

## 2.42.1 – Kein doppelter Upload mehr
- Posten-Knopf, `agent post` und das verteilte Posten laufen nacheinander (Dateisperre). Vorher konnte ein frisch
  freigegebener Clip zweimal auf dem Kanal landen, wenn beide gleichzeitig starteten.
- Uploads schicken jetzt auch YouTube-Tags mit: eigene aus `tags` (bei `add-video`), dazu die Hashtags des Clips.

## 2.42.0 – Eigene Skills kommen mit dem Update
- 🧩 Die App übernimmt jetzt selbst die eigenen globalen Skills (zuerst `musik-studio`) nach `~/.claude/skills/`:
  bei „Update installieren“ und nachts bei der Wartung – kein extra Schritt auf dem Server mehr. Welche, steht in `global-skills/auto-sync.txt`;
  Skills mit fremden Paketen bleiben außen vor. Laufende Claude-Sitzungen sehen neue Skills nach einem Neustart.

## 2.41.1 – Übergabe an Kanal wächter
- 🗺 Story-Skill: Übersicht, wo welche Dateien liegen, und wie Claude dir fertige Videos per direktem App-Link zeigt.
- `agent status` nennt die App-Adresse (für Links zu Vorschlägen).

## 2.41.0 – Clip-Bibliothek: Higgsfield-Szenen wiederverwenden
- 🎞 Schon erzeugte (bezahlte) Higgsfield-Szenen, Musik und Effekte landen in einer Bibliothek (`data/library/`) und
  werden für weitere Shorts wiederverwendet, bevor neue Credits ausgegeben werden.
- Die vier 3D-Szenen, zwei Musikstücke und drei Effekte des XPeng-Shorts sind schon eingetragen
  (Claude lädt sie einmalig mit `agent library-sync` aus deinem Higgsfield-Konto – kostenlos).
- Neue Story-Szenen kommen automatisch dazu. Anzeige im Reiter „Skripte“ bei den Story-Vorschlägen.

## 2.40.2 – Änderungswünsche auch im Chat
- 💬 Claude (Kanal wächter) kann Änderungswünsche aus dem Chat übernehmen (`agent story-revise`) – du musst dafür
  nicht in die App wechseln.

## 2.40.1 – Erste Story-Vorschläge
- 🎬 Zwei Story-Vorschläge von Claude liegen bereit (Figure „The Loop“: 400 Roboter lernen Geschirrspülen;
  X-Humanoid: Roboter bauen Roboter). Sie erscheinen nach dem Update im Reiter „Skripte“ → Story-Vorschläge.
- Claude kann neue Vorschläge auch aus der Cloud über das Repo (Ordner `story_inbox/`) in die App legen.

## 2.40.0 – Story-Autopilot mit Claude + Higgsfield
- 🎬 Neu im Reiter „Skripte“: **Story-Vorschläge von Claude** – wahre KI-/Robotik-Geschichten mit Skript, Szenenplan,
  Quellen und Credit-Schätzung. **Deine Freigabe ist das OK für die Credits**; Claude produziert den Short (3D-Szenen,
  Profi-Stimme, Musik, Effekte, Untertitel) und legt ihn unter „Vorschläge“ ab. Du gibst nur noch das Video frei.
- ✏️ Beim Story-Video: **Änderungswünsche** eintragen → Claude baut eine neue Fassung und ersetzt die alte.
- 🛡️ Grenzen: höchstens 3 Story-Shorts pro Woche, höchstens 90 Credits je Video (+30 für Änderungen).
- ✂️ Der Schnitt des XPeng-Shorts ist jetzt ein fester Baustein (`agent story-cut`): Wort-Untertitel, Namens-Karten,
  Hook-Text, kleiner „AI-ANIMATED“-Hinweis, Musik-Höhepunkt auf der Wendung.

## 2.39.1 – Claude legt fertige Videos direkt ab
- 🤖 Neuer Befehl `agent add-video`: Claude kann einen fertig geschnittenen Short (z. B. Story-Short) samt Titel,
  Beschreibung, Hashtags und KI-Kennzeichnung direkt als Vorschlag in die App legen – du gibst nur noch frei.

## 2.39.0 – Fertiges Video hochladen
- ⬆ Neu im Reiter „Vorschläge“: **Fertiges Video hochladen** – ein schon geschnittenes Video (z. B. ein Story-Short mit
  3D-Szenen) mit Titel, Beschreibung, Hashtags und Thema/Sprache als Vorschlag übernehmen. Danach wie gewohnt prüfen,
  freigeben und posten; nichts wird sofort veröffentlicht.
- 🤖 Häkchen „realistische KI-Bilder“: Das Video wird bei YouTube automatisch als „veränderte/synthetische Inhalte“
  gekennzeichnet.
- ✍️ Eigene Beschreibung (mit Quellen) wird beim Posten genau so übernommen; beim Vorschlag ist sie noch änderbar.
  Optionaler Kommentar zum Anpinnen wird als Erinnerung angezeigt.

## 2.38.0 – Story-Shorts: echte Clips pro Szene
- 🎬 Skripte (z. B. von Claude) können pro Szene einen fertigen Video-Clip angeben (`clip`: Datei im Datenordner
  oder https-Adresse, etwa eine 3D-Szene von Higgsfield oder frei lizenziertes NASA-/Commons-Material). Die App
  nutzt den Clip statt eines KI-Standbilds; ist er nicht ladbar, kommt wie bisher das KI-Bild.
- 📖 Neuer Claude-Skill „story-short“: wahre, aktuelle KI-/Robotik-Geschichten mit Spannungsbogen – Faktenprüfung,
  Hook-Varianten, Mischung aus echtem Material und 3D-Szenen, Kostenfreigabe vor jeder Higgsfield-Szene.

## 2.37.0 – Neues Format: Duell-Liga
- ⚔️ Neues Kugel-Format „Duell-Liga“ (nach Recherche, was bei Simulations-Shorts gerade viral geht): Zwei
  Kämpfer-Kugeln mit Waffe und Lebensbalken – Mochi (Katana), Drill Bot, Hammer Hamster, Shuriken Panda, Vacuum Bot,
  Venom Frog. Jede Fähigkeit wächst mit jedem Treffer (Klinge länger, Bohrer schneller, Hammer härter, mehr Klingen,
  schneller, Gift).
- 🎯 Ziel im ersten Bild („WHO WINS?“), alle paar Sekunden eine Wendung: Arena schrumpft, SPEED UP, SUDDEN DEATH,
  Zeitlupe vor dem K.o.
- 🎲 Echte Physik, offener Ausgang: Die App rechnet viele Kämpfe durch und nimmt einen knappen mit
  Führungswechseln – der Sieger wird nicht festgelegt.
- 🏆 Liga: Der Sieger bleibt, Herausforderer ist, wer am längsten nicht dran war. Am Ende Tabelle, Siegesserie und
  „NEXT: … vs …“ – ein Grund, das nächste Video zu sehen. Abgelehnte Shorts zählen nicht.
- 🎵 Jeder Treffer spielt den nächsten Ton eines Lieds; der Titel wird am Ende verraten.
- Einschalten: Quellen → Kugel-Musik → Formate → „Duell-Liga“.

## 2.36.1 – Ein Thema = ein Kanal
- 🗂 Reiter „Themen“ zeigt jetzt pro Thema direkt, mit welchem Kanal es verknüpft ist (Kanalname, verbunden/
  pausiert) und mit welchem Moderator (Bild, eigener oder geteilter Standard-Moderator; bei Kugel-Musik die Figur).
- ▶️ „YouTube-Kanal verknüpfen“ direkt in der Themen-Karte – nach der Google-Anmeldung landet man wieder beim Thema.
- ⚠ Warnung, wenn derselbe Kanal an mehreren Themen hängt.

## 2.36.0 – Ein Format mit Aufbau, Remix und wechselndem Party-Finale
- 🔓🥁 Escape und „Schicht für Schicht“ sind jetzt ein Format: Die Aufpralle spielen zuerst nur eine Snare
  („SNARE ONLY“), dann kommen nacheinander Hi-Hat, Bassdrum, Bass und Akkorde dazu, die Melodie bei ca. 30–50 %.
  Jede neue Spur mit Blitz und Zoom-Ruck. Am Ende wird alles zum Remix.
- 🎧 Remix in drei Stilen, die reihum wechseln: House, Trap (808-Bass, Hi-Hat-Wirbel) und Chiptune (8-Bit,
  etwas schneller).
- 🎉 Party-Finale, das jedes Video anders ist (wechselt reihum): Disco (Laser, Discokugel, Mochi mit Sonnenbrille
  headbangt), Klone (Mochi verdoppelt sich im Takt bis x16), Mega-Mochi (riesig, schreit, Bild wackelt),
  Spin (Mochi dreht sich in Regenbogen-Ringen), Feuerwerk (Mochi hüpft), Ring-Rave (die Ringe kommen zurück und
  pulsieren). Teaser: „PARTY?“ am Fortschrittsbalken und „WAIT FOR THE DROP...“ in der Mitte des Videos.
- 🧠 Nach einer Viral-Analyse: neue Hook-Titel („Name this song. Drums only.“, „Guess the song before the bass
  drops“), alle Texte aus dem unteren Bereich geholt (dort liegen die YouTube-Bedienelemente), Stoppuhr und Ringe
  oben, kurze Endkarte „What second did you get it?“ mit LEGEND/PRO/FAN, Mochi nickt bei jedem Ton,
  Bild pulsiert ab der Bassdrum im Takt. 8–14 Ringe.
- Neuer Beschreibungstext; Finale und Remix-Stil werden pro Short gespeichert (für die spätere Auswertung).

## 2.35.0 – Schicht für Schicht, Remix & „Ab welcher Sekunde?“
- 🥁 Neues Format „Schicht für Schicht“ (Escape-Optik): Erst spielen die Aufpralle nur eine Snare – man hört
  nur den Rhythmus des Lieds („DRUMS ONLY“). Dann kommen Bassdrum und Bass dazu (die Tonhöhen ganz tief, „+ BASS“),
  dann Akkorde („+ CHORDS“), und erst zum Schluss die Melodie („MELODY!“). Titel z. B. „Name the song with only
  the drums!“. Läuft in der Format-Rotation neben Escape, Battle und Lied erraten – so sieht man, was besser ankommt.
- 🎧 Remix nach dem letzten Ring (alle Escape-/Battle-Formate): nach Boom und Becken ein kurzer Remix des Lieds –
  Stotter-Intro („O-O-O-Ode…“), dann das Hauptmotiv mit vollem Beat, Mochi singt mit, Konfetti im Takt,
  das Bild pulsiert.
- ⏱ Stoppuhr oben und am Ende eine Rangliste „When did you guess it?“ (z. B. 0–5 s LEGEND (drums only),
  5–11 s GENIUS, 11–16 s PRO, 16 s+ FAN) mit „Comment your second!“ – bringt Kommentare. Auch der
  Beschreibungstext fragt „At which second did you guess the song?“.

## 2.34.0 – Escape mit Sucht-Faktor
- 🔤 Lied-Rätsel: Oben steht der Liedtitel als Lücken (`_ _ E   T _   J _ _`), mit jedem zerbrochenen Ring erscheint
  ein Buchstabe. Der Rest kommt erst beim Ausbruch (grün) – ein Grund, bis zum Ende zu schauen.
- 🥁 Die Musik baut sich auf: zuerst nur die Melodie, dann Bassdrum, Bass, Klatschen und Hi-Hats, zuletzt Akkorde.
  Vor dem Ausbruch Zeitlupe mit Riser (Spannung), beim Ausbruch der Drop: Boom, Becken, volle Begleitung und ein
  Sieger-Arpeggio. Begleitung selbst erzeugt, passt zu Dur und Moll.
- 😱 Finale: Der letzte Ring pulsiert rot und hat eine kleinere Lücke; seine Drehung wird so berechnet, dass die
  Kugel 2–4× knapp daneben aufprallt („LAST RING!“, „SO CLOSE!“). Dann Zeitlupe mit Zoom auf die Kugel,
  Ausbruch mit Schockwelle, Wackeln, Lichtblitz und Konfetti; Mochi jubelt.
- ✨ Mehr Action: 8–18 Ringe statt 5–9 (alle 1–2 s zerbricht einer), Funken und Wellen bei jedem Aufprall,
  der getroffene Ring leuchtet auf, die Kugel federt, das Bild pulsiert im Takt, der Hintergrund wechselt mit jedem
  Ring die Farbe, Fortschrittsbalken „RING 7 / 18“. Neuer Titel „Free Mochi! Break all 18 rings“.
- Battle bekommt Rätsel, Musik-Aufbau, Zeitlupe und Drop ebenfalls.

## 2.33.0 – Escape & Battle spielen die Melodie
- 🎵 Escape the Rings und Team-Battle laufen jetzt im Takt des Lieds: Die Flugbahnen werden vorab berechnet, jeder
  Aufprall ist genau der nächste Ton (mit Rhythmus, lange und kurze Töne). Die Ausbrüche durch die Lücken fallen
  zwischen zwei Töne – die Drehung der Ringe wird so gewählt, dass die Lücke genau dann an der richtigen Stelle ist.
  Kein Zufalls-Gebimmel mehr, das Lied ist klar zu erkennen.
- 🎹 Klarer Instrumentenklang (Klavier, Glocke oder Marimba) statt Miau; Mochi singt stumm mit. Neue Einstellung
  „Klang“: Auto (Lied erraten: Miau, Escape/Battle: Instrument), immer Miau oder immer Instrument.
- Am Ende wird das Lied verraten („ESCAPED! / Song: Ode to Joy“) – Escape wird damit auch zum Lied-Rätsel.
- 🔵🔴 Battle ist jetzt ein Rennen: zwei Ringsysteme nebeneinander (Blau links, Rot rechts, in Team-Farben),
  Blau und Rot spielen abwechselnd die Töne, wer zuerst draußen ist, gewinnt. Mochi schaut von unten zu.
- Ruhiger: weniger, aber größere Ringe, keine Kugel-Kollisionen, leiseres Klirren. Kurze Lieder werden bis zu 3×
  wiederholt (Videos 20–28 s).

## 2.32.0 – Escape the Rings & Team-Battle
- 🔓 Neues Format „Escape the Rings“: Eine Kugel springt in 8–11 sich drehenden Ringen um Mochi; fliegt sie durch
  eine Lücke, zerspringt der Ring (Splitter, Klirren). „Rings left: 7“, am Ende „ESCAPED! 193 bounces“ –
  „Guess how many bounces!“ bringt Tipps in die Kommentare.
- 🔵🔴 Neues Format „Team-Battle“: Blau gegen Rot in denselben Ringen, Kugeln stoßen sich ab; wer eine Lücke
  trifft, sprengt den Ring und bekommt den Punkt. „Comment your team!“, am Ende „RED WINS! 3 : 6“.
- Jeder Aufprall ist ein Miau (Töne aus den ausgewählten Liedern), Mochi schaut immer auf die Kugel, die dem
  Ausgang am nächsten ist, und jubelt am Ende. Nahtlose Endlosschleife wie bei der Kugel-Musik.
- Die Simulation wird vorab durchgerechnet: 18–45 s lang, der erste Ring zerspringt nach 1–3 s (schneller Einstieg),
  bleibt die Kugel zu lange hängen, wächst die Lücke langsam. Battle endet nie unentschieden.
- Im Kugel-Musik-Thema unter „Quellen“ die Formate anhaken – die App wechselt automatisch ab, damit man sieht,
  was am besten ankommt. Kostenlos, ca. 1,5–2 Min. Rechenzeit pro Short.

## 2.31.0 – Mochi singt Miau
- 🐱 Mochi singt die Melodie jetzt selbst: jeder Ton ist ein Miau in der passenden Tonhöhe (synthetisch erzeugt –
  „m-i-a-u“ mit echtem Tonhöhen- und Klangverlauf, keine fremden Aufnahmen).
- Das Maul folgt jedem Miau: Der Unterkiefer klappt herunter, man sieht Rachen, Zunge, Eckzähne und kleine Zähne.
- Mehr Suchtfaktor: nahtlose Endlosschleife (das Ende blendet ins erste Bild über – Zuschauer schauen automatisch
  ein zweites Mal), sofortiger Start ohne Leerlauf, Fortschrittsring um den Kreis, gut lesbarer Zähler.
- Ohne Figur bleiben die Instrument-Klänge (Glocke, Marimba, Klavier, Synth).

## 2.30.2 – Kugel-Musik im Takt
- 🎵 Jede Berührung des Rings ist jetzt genau ein Ton – und kein Ton ohne Berührung. Die Melodie gibt mit ihrem
  echten Rhythmus die Zeitpunkte vor, die Flugbahn wird so berechnet, dass die Kugel genau dann aufprallt
  (Wurfparabeln unter Schwerkraft, möglichst wie ein echter Abprall; zwischen zwei Tönen hält sie Abstand zum Ring).
- Die Lieder haben jetzt Notenlängen (Viertel, Halbe, Achtel …) und sind dadurch viel besser zu erkennen.
- Gelegentlich prallt die Kugel von Mochis Kopf ab (auch das ist ein Ton) – sie kneift dann die Augen zu.
- Eigene Melodien können Längen angeben: `G4:2` = doppelt so lang, `E4:.5` = halb so lang.
- Nach dem letzten Ton zerplatzt die Kugel sanft, dann wird das Lied verraten.

## 2.30.1 – Realistische Mochi
- 🐱 Kugel-Musik: Mochi ist jetzt eine realistisch gemalte rote Tigerkatze – Fell aus tausenden Haar-Strichen,
  Tabby-Streifen, Licht und Schatten, weiche Fellkante mit Randlicht in der Ringfarbe, Schnurrhaare.
- Echte Katzenaugen: grün-goldene Iris mit Schlitzpupille, die der Kugel folgt, Glanzlichter, Blinzeln;
  beim Treffer kneift sie die Augen zu, beim Singen öffnet sich das Maul (Zunge, Eckzähne), der Kopf neigt sich zur Kugel.
- Weiterhin ohne KI und kostenlos, kaum mehr Rechenzeit.

## 2.30.0 – Kugel-Musik
- 🎵 Neue Thema-Art „Kugel-Musik“ (Thema anlegen → Art wählen): Eine Kugel springt im Ring, jeder Aufprall spielt den
  nächsten Ton eines bekannten Lieds. Katze „Mochi“ in der Mitte folgt der Kugel mit den Augen, singt mit und kneift
  bei einem Treffer die Augen zu. „Guess the song?“ – am Ende wird das Lied verraten (gut für Kommentare).
- Komplett per Code: keine KI, keine Kosten, ca. 1–2 Min. Rechenzeit pro Short. Farben, Klang (Glocke, Marimba,
  Klavier, Synth) und Titel wechseln automatisch; immer das Lied, das am längsten nicht dran war.
- 10 gemeinfreie Lieder (Ode an die Freude, Für Elise, Jingle Bells, Bergkönig …) und eigene Melodien als Notennamen
  (Reiter „Quellen“). Hinweis: Noten aktueller Hits sind Cover – YouTube kann sie für den Rechteinhaber beanspruchen.
- Läuft bei jedem Produktionslauf mit (Shorts pro Lauf einstellbar) oder per „▶ Jetzt einen Short erzeugen“.

## 2.29.0 – Nischen-Finder
- 🧭 Reiter „Auswertung“ → „Nischen-Finder“: wertet die meistgesehenen Shorts der letzten 30 Tage zu 30 Themen aus
  (Kugel-Simulationen, Murmelrennen, Fakten, Rätsel, Weltraum, Geschichte, Größenvergleiche, KI-News …).
- Rangliste mit Chancen-Punktzahl: Reichweite, Durchbrüche kleiner Kanäle (< 20.000 Abos mit ≥ 300.000 Aufrufen),
  Erfolge neuer Kanäle, Konkurrenz-Dominanz, Machbarkeit für die App, Abzug für Kinderinhalte.
- Für die 5 besten Themen: KI-Einschätzung von Format, Viral-Mechanik, eigener Format-Idee und ersten 3 Shorts,
  dazu Beispiel-Shorts mit Kanalgröße.
- Kostet ca. 3.100 von 10.000 YouTube-Einheiten des Tages (kostenlos) – nur gelegentlich starten.
- Für Claude: `python main.py agent niches [--check]`.

## 2.28.0 – 3D-Moderator aus Blender
- 🤖 Eigener 3D-Roboter mit LED-Gesicht (Reiter „Avatar“ → „🤖 3D-Moderator“): einmal in hoher Qualität mit Blender
  gerendert (6-s-Schleife mit Kopfbewegung, Atmen, Blinzeln, Neon-Studio mit Tiefenschärfe), danach in jedem Short
  wiederverwendet – kostenlos, die tägliche Produktion bleibt gleich schnell.
- Der LED-Mund bewegt sich passend zur Stimme (5 Mundstellungen, weich eingeblendet), LEDs und Neon leuchten.
- Farben wählbar (LED: cyan, gelb, grün, pink, weiß · Gehäuse: weiß, graphit, silber, blau), 👁 Vorschau in ca. 30 s.
- Rendern läuft im Hintergrund mit niedriger Priorität (über Nacht, je nach Server ca. 5–10 h), zeigt den
  Fortschritt, lässt sich anhalten und macht nach einem Neustart automatisch weiter.
- „✅ In Shorts verwenden“ übernimmt den Roboter auch als Moderatorbild (Vorschaubild, Eckbild). Gilt pro Profil.
- Blender wird per Knopf installiert (Ubuntu-Paket).

## 2.27.0 – Natürliche deutsche Stimme
- 🇩🇪 Chatterbox (Resemble AI, MIT-Lizenz) als deutsche Stimme: läuft lokal auf dem Server, kein Konto, keine Kosten.
  Reiter „Avatar“ → „🇩🇪 Natürliche deutsche Stimme“ → „Chatterbox installieren“ (eigene Python-Umgebung, damit die
  App unberührt bleibt; ca. 1–2 GB Programme + 3 GB Modell, 10–20 Min.).
- Stimmen: Standardstimme (weiblich), Thorsten-Klang (männlich, aus der freien Thorsten-Stimme, CC0) oder eine eigene
  Stimmprobe pro Moderator (10–20 s, nur Stimmen, an denen du die Rechte hast). Nach der Installation werden die
  deutschen Stimmen automatisch umgestellt.
- Neue Knöpfe „🔊 Hörprobe 🇬🇧“ und „🔊 Hörprobe 🇩🇪“; die gemessene Rechenzeit wird angezeigt.
- Ist Chatterbox nicht installiert oder fällt aus, spricht automatisch Piper „Thorsten“.
- Piper klingt weniger blechern: keine künstliche Tonhöhen-Verschiebung mehr, nur noch Pausen und sanfte Tempo-Wechsel.

## 2.26.0 – Eigene Profile pro Thema
- 🎛 Jedes Thema kann ein eigenes Profil bekommen (Reiter „Avatar“ oder Einstellungen → „Einstellungen für: …“):
  eigener Moderator & Studio (eigener Ordner), eigene Stimmen und Namen, Senderkennung, Layout, Länge, Tempo,
  Eyecatcher, Musik. Start als Kopie des Standards oder leer mit neuem Moderator.
- Gemeinsam für alle Themen bleiben: Zugänge (Cloudflare, Pixabay …), KI-Modell, Trend-Check, Tagesablauf, Posten.
  Quellen, Kanalziele, Sprache und Vorbild-Analyse waren schon pro Thema.
- Themen ohne Profil nutzen „⭐ Standard“. Profil löschen = zurück zum Standard (der Studio-Ordner bleibt erhalten).
- Themen-Karten zeigen „🎛 eigenes Profil“ und haben einen Knopf „Moderator & Aussehen“.
- Claude sieht im Status, welches Thema ein eigenes Profil hat und wie es eingestellt ist.

## 2.25.0 – Tagesablauf
- ⏰ Neuer Tagesablauf (Einstellungen, ganz oben), in deutscher Zeit:
  ① Themen suchen & Skripte schreiben (Skript-Liste füllen, Statistiken, wöchentliche Vorbild-Analyse) →
  ② Shorts produzieren (beste Skripte; ist nichts freigegeben, optional die am besten bewerteten) →
  📱 Push, sobald sie fertig sind → du schaust sie an und gibst frei → ③ Posten zur festen Uhrzeit, je Konto ein Short.
- Läuft zur geplanten Zeit noch ein anderer Schritt, wartet der nächste und startet direkt danach (bis zu 4 h).
- Push „Post-Zeit: nichts freigegeben“, falls du noch nicht freigegeben hast; „Heute kein neuer Short“, wenn die Liste leer war.
- Start-Seite: getrennte Knöpfe ① Themen & Skripte · ② Shorts produzieren · ③ Freigegebene posten.
- Der alte Zeitplan (Komplettlauf zu festen Server-Uhrzeiten) läuft weiter, bis du den Tagesablauf speicherst.

## 2.24.0 – Vorbild-Analyse
- 🏆 „Was machen die besten Shorts der Nische?“ (Reiter Auswertung): Die App holt die meistgesehenen Shorts der letzten
  30 Tage zu deinen Suchbegriffen (EN, bei Deutsch zusätzlich DE; nur Titel, Beschreibung, Länge und Zahlen über die
  offizielle YouTube-API), misst Muster (Länge, Zahl/Frage/Emoji im Titel, Hashtags, Uhrzeiten, Likes je Aufruf),
  vergleicht mit deinen eigenen Shorts und lässt die KI ableiten: Stärken, Regeln, Titel-Formeln, Beispiel-Einstiege, No-Gos.
- Die Regeln gehen automatisch an die Skript-KI und die Prüfinstanz (abschaltbar per Häkchen).
- Läuft einmal pro Woche automatisch mit (ca. 300 von 10.000 YouTube-Einheiten), oder per Knopf „Jetzt analysieren“.
- Claude (Remote Control): `agent benchmark --topic T [--check]` und `agent benchmark-rules` für eigene, bessere Regeln;
  Skill „kanal-analyse“ nutzt den Vorbild-Vergleich.

## 2.23.0 – Aufgeräumt
- Reiter in der Reihenfolge des Ablaufs und mit klaren Namen: Start · Themen · **Quellen** · Skripte · Vorschläge · **Konten** ·
  Auswertung · Avatar · Einstellungen.
- Einstellungen neu gegliedert: 🎬 Shorts (Länge, Tempo, Layout, Eyecatcher, Trend-Check, Musik) · 📤 Posten & Zeitplan ·
  🔑 Zugänge für Bilder · 📱 Handy · 🧹 Speicher · 🛠 Wartung & Updates. Jede Karte speichert nur ihre eigenen Felder.
- Studio, Senderkennung und Hörprobe sind jetzt im Reiter „Avatar“ bei den Moderatoren (vorher doppelt in den Einstellungen).
- Entfernt: EDTalk-Lippen (Test, abgelehnt) inkl. Modell-Datei (~270 MB wird beim Aufräumen gelöscht), „Einfacher Mund (alt)“.
- Alles vom alten Clip-Modus (Clips aus fremden Videos schneiden: Whisper, Schnitt-Editor, Drive-Material, Einzelvideos,
  Cookies, Google-API-Schlüssel) wird nur noch angezeigt, wenn ein Thema diesen Modus nutzt.
- Quellen-Reiter: News-Feeds zuerst, darüber eine kurze Erklärung des ganzen Ablaufs; Suchbegriff-Text passt jetzt zu animierten Shorts.
- Vorschläge: Bei animierten Shorts kein überflüssiger Schnitt-Editor mehr.

## 2.22.0
- 🩺 Quellen prüfen (Tab Eingaben): Die App testet jeden Feed (erreichbar? wie viele frische Meldungen in 48 h?) und
  zeigt die Bilanz: wie viele Skripte daraus entstanden, Ø Prüfnote, wie viele freigegeben/abgelehnt.
  Urteil pro Quelle: ❌ nicht erreichbar · 💤 kaum frische Meldungen · 👍 liefert gute Storys · 👎 schwache Storys · 🆗.
- 🔎 Google-News-Suche als Quelle: Suchbegriff eingeben (z. B. „humanoid robot“), EN oder DE – wird als Feed mit den
  Meldungen der letzten 2 Tage angelegt.
- Mehr Quellen-Vorschläge: The Decoder (EN/DE), Ars Technica AI, VentureBeat AI, New Atlas Robotik, OpenAI News,
  Google DeepMind, NVIDIA Blog, Hacker News.
- Claude-Befehl `agent sources --topic T` (Quellen-Bilanz als JSON) für die Kanal-Analyse.

## 2.21.1
- Logos nur noch für echte Firmen/Produkte (keine Allgemeinbegriffe wie „AI solutions“), jedes Logo max. 2× pro Short.
- Prüfinstanz strenger: unbelegte Behauptungen → Sinn max. 4, vage Zukunfts-Hype ohne konkreten Fakt → max. 5,
  Wiederholungen → Viralität max. 6. Die eigene Kritik des Prüfers zieht die Note jetzt auch wirklich runter.
- Mund-Nachschärfung: echte Fortschrittsanzeige mit gemessener Restzeit statt einer zu optimistischen Schätzung.

## 2.21.0
- 🎯 Eyecatcher-Startbild: Die ersten ~2 Sekunden jedes Shorts (= Vorschaubild im Feed) zeigen den Hook in großer,
  kräftiger Schrift, das Schlüsselwort (Zahl, Firma, Produkt) farbig hervorgehoben, dazu ein Signal-Aufkleber
  („BREAKING“, „NEU“, „KRASS“ …) und ggf. das Firmenlogo. 4 Layouts × 6 Farben × wechselnde Aufkleber – jeder Short
  sieht anders aus. Danach blendet es weich aus. Abschaltbar unter Einstellungen → Animierte Shorts.
- Schrift „Anton“ (SIL Open Font License) mitgeliefert.

## 2.20.0
- 📝 Skript-Liste (neuer Reiter „Skripte“): Die App sammelt Storys aus allen Quellen, schreibt Skripte (EN + DE) und
  bewertet sie – **ohne** sofort zu produzieren. Produziert werden nur freigegebene Skripte, die besten zuerst.
  Freigabe von dir (✅ / ✗ / 🎬 Jetzt produzieren) oder automatisch ab einer Note (Standard 7, Eingänge → Kanalziele).
  Abgelehnte Storys bleiben mit Begründung sichtbar, alte News-Skripte verfallen nach 4 Tagen.
  Pro Lauf höchstens 3 neue Skripte, höchstens 8 warten gleichzeitig.
- Claude-Skills: Skript-Liste prüfen und mit eigener Bewertung ranken (`agent scripts`, `script`, `script-review`,
  `script-approve`, `script-reject`).

## 2.19.0
- Optional: Claude kann über den Skill **short-skripten** selbst ein Skript (EN + DE) schreiben, bewerten und von der
  App produzieren lassen (`agent ideas`, `agent produce --file … [--check]`). Der automatische Betrieb (App schreibt
  und prüft selbst) bleibt unverändert.

## 2.18.0
- 🤖 Claude-Code-Skills zur Kanal-Verwaltung (`.claude/skills/`): **kanal-status**, **shorts-pruefen** (Skripte
  redaktionell prüfen, Titel verbessern, freigeben/ablehnen nach OK), **kanal-analyse** (Statistik auswerten,
  Kanalziele/Stil/Feeds verbessern), **kommentare** (Kommentare lesen, Antworten entwerfen).
- Neues Werkzeug `python3 main.py agent …` mit JSON-Ausgabe (Status, Clips, Freigabe, Bearbeiten, Statistik,
  Kommentare, Ziele, Stil, Feeds, Suchbegriffe, Sprache, Kanäle).

## 2.17.1
- 👄 Lippen wieder standardmäßig mit Wav2Lip + Nachschärfen (sah im Vergleich besser aus). EDTalk bleibt als Test-Option.

## 2.17.0
- 👄 Bessere Lippen: neues KI-Lippenmodell EDTalk (256 px statt 96 px bei Wav2Lip) für die Gestik-Clips. Echte
  Lippenformen mit geschlossenen Lippen, Zähnen und runden Vokalen, nur die Mundpartie wird ersetzt, Hautton
  angeglichen, leicht geglättet gegen Flackern. Einmaliger Download ~270 MB. Code-Lizenz Apache-2.0.
  Einstellungen → Animierte Shorts → „KI-Lippen“ (Wav2Lip bleibt wählbar und springt automatisch ein, falls EDTalk fehlt).

## 2.16.0
- 🇬🇧+🇩🇪 Jede Story in beiden Sprachen: neue Standard-Einstellung „Englisch UND Deutsch“ (Eingänge → Sprache). Die Story
  wird einmal recherchiert und geprüft, dann ins Deutsche übertragen und mit denselben KI-Bildern produziert.
- Konten: pro Kanal „alle / nur Englisch / nur Deutsch“ – so bekommt der englische Kanal nur englische Shorts.
- 🎯 Kanalziele & Prüfinstanz: eine zweite KI bewertet jedes Skript vor der Produktion (Hook, Viralität,
  Sinnhaftigkeit, Ziele, je 1–10). Unter dem Mindestwert wird mit der Kritik neu geschrieben, sonst übersprungen.
  Die Note steht bei jedem Clip (🧪) und fließt in die Upload-Reihenfolge ein.
- Nur eine Top-Story pro Short: das Skript bleibt bei der einen Meldung (keine Nebenthemen, keine allgemeinen
  Wikipedia-Artikel bei News), und dieselbe Story wird innerhalb von 3 Tagen nicht nochmal gemacht (auch nicht aus
  einem anderssprachigen Feed).

## 2.15.0
- 🏷 Logos als Eyecatcher: bei jeder Erwähnung einer Firma/eines Produkts (bis zu 7 pro Short, gleiche Firma max.
  alle 6 s), Karte mit Neon-Leuchtrand, fliegt von unten ein; schnelle Logo-Wechsel bei mehreren Firmen hintereinander.
  Die KI nennt Firmen und Produkte jetzt ausdrücklich (z. B. „Anthropic's Claude“)
- 🇩🇪 Deutsche Videos: Sprache pro Thema (Eingänge → „Sprache der Videos“). Deutsch = deutsches Skript, Titel und
  Untertitel, deutsche Piper-Stimmen (Thorsten, Kerstin, Ramona, Eva, Karlsson; Auswahl im Reiter „Avatar“,
  werden beim ersten Gebrauch automatisch geladen). Die lebendige Sprechweise gilt auch für Piper
- Deutsche News-Feeds zum schnellen Hinzufügen: heise, t3n, golem

## 2.14.0
- 🎭 Lebendige Stimme (Kokoro): jeder Satz bekommt eigenes Tempo, eigene Tonhöhe und eine passende Pause –
  Fragen etwas höher mit Nachdenk-Pause, Ausrufe schneller und lauter, kurze Sätze betont und tiefer, „…“ baut
  Spannung auf, Luft nach dem Hook und vor dem Schlusssatz. Abschaltbar unter Einstellungen
- Skripte werden „zum Sprechen“ geschrieben: Wechsel aus sehr kurzen und längeren Sätzen, rhetorische Fragen,
  Reaktionen („Here's the crazy part…“)
- Kokoro-Modell wird nur noch einmal pro Lauf geladen (schneller)

## 2.13.0
- ✨ Mund-Nachschärfung (GFPGAN 1.4, kostenlos, Apache-2.0): Wenn der Moderator groß zu sehen ist und spricht,
  werden Lippen und Zähne nachgeschärft (nur Mund/Kinn, der Rest des Gesichts bleibt original). Kostet ca. 1–1,5 s
  Rechenzeit pro Bild; im Kreis-Layout fällt sie weg. Abschaltbar unter Einstellungen. Modell (~340 MB) wird beim
  ersten Mal automatisch geladen

## 2.12.0
- ⭕ Neues Layout „Moderator klein im Kreis“: durchgehend bildschirmfüllende Zwischenbilder, der Moderator spricht
  unten rechts im runden Eckbild (mit Gestik-Clips und KI-Lippen). Einstellungen → Layout

## 2.11.0
- 🎬 Gestik & Mimik: Pro Moderator kurze Bewegungs-Clips hochladen (z. B. einmalig mit Higgsfield „Bild zu Video“ erzeugt).
  Die App verfolgt das Gesicht, spielt die Clips nahtlos vor-/rückwärts aneinander und legt die KI-Lippen passend zur
  Stimme darauf – echte Gestik, Kopfbewegung und Mimik, jedes weitere Video kostenlos
- Avatar-Reiter: „⬇ Startbild laden“ (Moderator im Studio, 9:16) und fertiger Prompt für die Video-KI
- Nahaufnahme, Duo-Bild und rundes Eckbild werden automatisch aus dem bewegten Video geschnitten

## 2.10.0
- 🗣 KI-Lippensynchron: Lippen und Kinn des Moderators bewegen sich jetzt echt passend zur Sprache (Wav2Lip, läuft
  kostenlos auf dem Server, ca. 1 s Rechenzeit pro Sekunde Video). Nur der Mundbereich wird ersetzt, der Rest bleibt scharf.
  Das Modell (~145 MB) wird beim ersten Video automatisch geladen.
- Avatar-Reiter: Sprechart „Automatisch“ nutzt bei Gesichtern die KI-Lippen; der alte Mund heißt jetzt „Einfacher Mund (alt)“
- Vorschau-Video spricht mit echter Stimme (statt Pieptönen), damit man die Lippen beurteilen kann
- Klappt die KI-Lippensynchronisation nicht, leuchtet der Moderator stattdessen (Video wird trotzdem fertig)

## 2.9.1
- 🐛 Rendern mit sprechendem Mund schlug fehl („Impossible to open …pres1_full_m1.png“) – Pfade werden jetzt absolut übergeben
- Cloudflare: Ist das Tageskontingent erreicht, wird es sich gemerkt – keine weiteren vergeblichen Anfragen bis morgen
- Lauf bricht ab, wenn zweimal hintereinander derselbe Fehler auftritt (verbraucht keine Bilder/Kontingent mehr)
- Wikipedia „429 Too Many Requests“: Trend-Check prüft nur noch die 6 besten Ideen mit Pausen, Recherche wartet und versucht erneut
- Skripte, Titel und Szenen immer auf Englisch – auch wenn die Quelle deutsch ist

## 2.9.0
- 👄 Sprechender Mund: Gesicht wird automatisch erkannt, der Mund öffnet sich Bild für Bild im Takt der Stimme
  (im Duo nur beim Sprechenden); Mundstelle per Tipp aufs Bild korrigierbar, Mundbreite per Regler
- Pro Moderator wählbar: automatisch / Mund bewegt sich / Visier leuchtet (für Helm-Roboter)
- 🎥 Kamera: 8 Bewegungsarten (Zoom rein/raus, Schwenks in alle Richtungen, Schub in Ecken) in zufälliger Reihenfolge,
  nie zweimal hintereinander dieselbe, unterschiedlich stark; Studio-Hintergrund bewegt sich ebenfalls abwechselnd
- Lange Moderator-Abschnitte bekommen in der Mitte einen Zoom-Schnitt (alle 2–4 s eine Veränderung)
- 🖼 Keine doppelten Bilder mehr: jede Einstellung bekommt ein eigenes Motiv (anderer Blickwinkel), identische Bilder
  werden erkannt und neu erzeugt, fehlgeschlagene Bilder werden nicht durch Wiederholungen ersetzt

## 2.8.0
- 🎥 YouTuber-Layout (neuer Standard im Studio): Moderator spricht groß im Bild, Zoom-Schnitte (normal ↔ nah),
  dazwischen bildschirmfüllende KI-Bilder bzw. optional Pixabay-Videoausschnitte mit Moderator im Eckbild
- 👩‍🚀👨‍🚀 Zwei Moderatoren: Moderator 1 + 2 mit eigenem Namen und eigener Stimme; Modus „nur 1“, „abwechselnd pro
  Short“ oder „Duo“ – die KI schreibt einen Dialog, im Video sieht man immer den Sprechenden, Einstieg mit beiden
- 🎬 Mehrere Studio-Bilder: bei jedem Moderator-Abschnitt ein anderes (wirkt wie Kameraschnitte); mehrere auf einmal hochladbar
- Galerie: Bilder mit „→ 1“ / „→ 2“ zuweisen; Upload direkt als Moderator 1 oder 2
- Vorschau-Video zeigt das gewählte Layout (inkl. Duo)

## 2.7.0
- 🔥 Trend-Check: jede Idee wird vor dem Erstellen bewertet (YouTube-Aufrufe/Stunde der letzten 7 Tage, Hacker-News-
  Diskussion, Anzahl weiterer News-Quellen, Wikipedia-Aufrufe) → Score 0–100, die heißesten Themen zuerst
- Rangliste im Protokoll, „🔥 Trend xx/100“ mit Begründung an jedem Vorschlag
- Einstellungen: Trend-Check an/aus, Mindest-Score, Anzahl YouTube-Prüfungen (Kontingent)
- Behoben: Teil-Formulare (z. B. „Schlüssel löschen“) setzen andere Einstellungen nicht mehr zurück

## 2.6.4
- 🔊 Hörprobe: gewählte Stimme vorher anhören (Einstellungen → Animierte Shorts)
- 10 weitere Kokoro-Stimmen (u. a. Onyx tief, Adam ruhig, Puck locker, Nova, Sarah, Lewis UK tief)

## 2.6.3
- Moderator festlegen schaltet den Studio-Look automatisch ein; Hinweis mit Knopf im Avatar-Reiter, falls er aus ist

## 2.6.2
- ⏹ Abbrechen-Knopf: stoppt jeden laufenden Vorgang sofort (auch Videoschnitt/Downloads); unter „Start“ und als
  Hinweisleiste oben auf jeder Seite, solange etwas läuft

## 2.6.1
- Cloudflare-Bilder: bei „400 Bad Request“ automatisch schlankere Anfrage-Varianten, die funktionierende wird gemerkt;
  Cloudflares genaue Fehlermeldung steht im Protokoll; „429“ (Kontingent) wird erkannt
- Mehr Bilder pro Short: etwa alle 4,5 s ein neues Motiv (lange Szenen bekommen einen zweiten Blickwinkel)
- Diagnose erzeugt mit Cloudflare ein echtes Testbild

## 2.6.0
- 🤖 Neuer Reiter „Avatar“: Moderator erstellen (eigene Beschreibung oder 6 Stilvorlagen → 4 KI-Vorschläge),
  Prompt zum Kopieren für ChatGPT/Gemini/Midjourney, Upload eigener Bilder
- Galerie: alle Vorschläge und Uploads bleiben erhalten, antippen = als Moderator festlegen, herunterladen, löschen
- 🔒 Fixieren: der Moderator kann nicht versehentlich ersetzt werden
- Download als Original und als quadratisches Profilbild (z. B. Kanalbild)

## 2.5.1
- Feld „Aussehen des Moderators“: Moderator-Vorschläge werden nach deiner Beschreibung erzeugt
- Hinweis: Der gewählte Moderator ist ein festes Bild und sieht in jedem Short identisch aus

## 2.5.0
- 🤖 Roboter-Moderator: einmal per KI erzeugen (4 Vorschläge) oder eigenes Bild hochladen – erscheint in jedem Short,
  Visier/Rüstung leuchten im Takt der Stimme, leichtes Wippen
- 🏙 Studio-Look (neuer Standard): futuristisches Neon-Studio (oder KI-/eigenes Hintergrundbild), leuchtender
  „Bildschirm“ mit KI-Bildern pro Szene, Senderkennung oben links
- 🏷 Firmenlogos (OpenAI, ChatGPT, Claude, Nvidia, Tesla, Boston Dynamics …) aus Wikidata/Wikimedia blenden ein,
  wenn die Firma im Text erwähnt wird
- 📲 Push-Nachricht öffnet direkt den neuen Short mit großem „🚀 Jetzt posten“-Knopf
- Vorschau-Video des Studios in den Einstellungen

## 2.4.1
- KI-Bilder: Pollinations verlangt inzwischen oft eine Anmeldung („402“) – wird jetzt sofort erkannt und übersprungen,
  Pausen zwischen Anfragen, optionaler Pollinations-Token; Cloudflare empfohlen
- Zu kurze Skripte werden bis zu zweimal ausgebaut

## 2.4.0
- 🖼 KI-Bilder pro Szene: Die KI teilt das Skript in Szenen und beschreibt für jede ein passendes Bild; die Bilder werden
  per FLUX erzeugt (kostenlos über Pollinations, optional Cloudflare Workers AI) und mit Zoom/Schwenk animiert
- Bildwechsel exakt zum gesprochenen Satz (Wort-Zeitstempel); lange Szenen bekommen zwei Kamerabewegungen
- Einstellung „Bilder“: KI-Bilder (Standard) oder Stock-Videos; Stock bleibt automatischer Ersatz
- Diagnose erzeugt ein Testbild und prüft den Cloudflare-Zugang

## 2.3.0
- 📰 News-Feeds (RSS/Atom) als Ideenquelle für animierte Shorts – mit Schnellauswahl (The Verge, TechCrunch, IEEE Spectrum,
  MIT Technology Review, The Robot Report); Fakten werden neu erzählt, Quelle steht in der Beschreibung
- 🎙 Kokoro-Stimmen (deutlich natürlicher, lokal & kostenlos) – Piper bleibt als Ersatz
- 🎵 Hintergrundmusik: eigene lizenzfreie Stücke hochladen, leise und mit Ein-/Ausblendung untergemischt
- ⚡ Schnellere Schnitte (Standard alle 2,5 s, einstellbar), abwechselnder Zoom, Clips werden mit anderem Ausschnitt wiederverwendet
- Zahlen in den Untertiteln grün hervorgehoben; Sprechtempo einstellbar

## 2.2.0
- 🤝 Freigegebenes Material (Clip-Programme): Google-Drive-Ordner (auch Unterordner), Dropbox-Dateilinks und direkte Links
  als Eingang – neue Videos werden automatisch geholt und geschnitten
- Pro Quelle: Quellenangabe, Pflicht-Hashtags und Link für die Beschreibung; Videos pro Lauf
- Google-API-Schlüssel in den Einstellungen (für Drive-Ordner); Diagnose prüft die Material-Quellen

## 2.1.0
- ⭐ Vorbilder & Stil (animierte Shorts): Lieblings-Shorts verlinken mit Notiz „Was gefällt dir daran?“ und optionalem
  Transkript; Stil-Beschreibung pro Thema. Die KI übernimmt Ton, Hook-Art, Tempo und Länge – nie den Inhalt.
- Länge der Shorts richtet sich nach den Vorbildern (Wortzahl des Transkripts bzw. Videolänge)
- ⬇ Herunterladen-Knopf an jedem Short (z. B. zum Posten von Hand auf TikTok)

## 2.0.3
- Spracherkennung repariert (Konflikt mit PyAV 19: „unexpected keyword argument metadata_errors“) – betrifft beide Modi
- Zu kurze KI-Skripte werden automatisch auf die gewünschte Länge ausgebaut
- Wikipedia-Recherche auch auf Deutsch (deutsche Videotitel) und mit Themenwörtern

## 2.0.2
- Animierte Shorts: Ideen müssen zum Thema passen (Relevanz-Suche, Themenwörter-Prüfung, „KI“ → „AI“), Kanal-Ideen haben Vorrang
- KI-Skript zuverlässiger: feste Antwort-Struktur, längere Antworten, zweiter Versuch, Fehlantwort wird im Protokoll gezeigt
- Kanal-Links mit „?si=…“ werden automatisch gekürzt

## 2.0.1
- Pixabay als zweite Quelle für Stock-Videos (Schlüssel sofort nach Anmeldung) – Pexels optional
- Diagnose prüft den Pixabay-Schlüssel

## 2.0.0
- 🎨 Animierte Shorts: Themen können jetzt eigene, neu erzählte englische Shorts erstellen – ohne fremde Videos herunterzuladen
  - Ideen: erfolgreiche YouTube-Videos zu Suchbegriffen/Kanälen über die offizielle YouTube-API (nur Titel/Beschreibung)
  - Fakten: Wikipedia · Skript: lokale KI (Ollama) in eigenen Worten · Stimme: Piper · Bilder: Pexels oder Farbverlauf
  - Beschreibung nennt Inspiration, Faktenquellen und Stock-Material automatisch
- Pro Thema wählbar: „Animierte Shorts“ oder „Clips aus freien Videos“
- Einstellungen → Animierte Shorts: Pexels-Schlüssel, KI-Modell, Stimme, Länge, Knopf „KI-Werkzeuge installieren“
- Diagnose prüft KI, Stimme, Pexels, YouTube-API und Wikipedia
- Cookies-Hinweise entfernt (nicht empfohlen)

## 1.9.0
- Neue Videoquellen, die Herunterladen ausdrücklich erlauben: Internet Archive, Wikimedia Commons, NASA
- Die Suchbegriffe eines Themas suchen jetzt dort (pro Thema wählbar); nur CC BY, CC BY-SA, CC0, Public Domain
- Links auf archive.org und Wikimedia Commons als Einzelvideo (Lizenz wird geprüft), direkte Datei-Links für eigenes Material
- Quellenangabe mit Autor und Lizenz automatisch in der Beschreibung
- YouTube-Suche optional (vom Server meist gesperrt), standardmäßig aus
- Diagnose prüft die Erreichbarkeit der neuen Quellen

## 1.8.1
- YouTube-Download probiert bei „403 Forbidden“ automatisch andere YouTube-Clients (TV, Handy-Browser …) und merkt sich, was klappt
- Diagnose macht jetzt einen echten Mini-Download je Variante und stellt die App auf die funktionierende ein

## 1.8.0
- 🩺 Diagnose in der App: prüft Server, Werkzeuge, YouTube-Zugriff, Konten und Einstellungen (Einstellungen → Diagnose)
- Häkchen „Ausführliches Protokoll“ zeigt bei Fehlern alle Details
- „📋 Kopieren“-Knopf am Protokoll – zum einfachen Weiterschicken

## 1.7.3
- Cookies-Datei für YouTube-Downloads direkt in der App hochladen (Einstellungen → YouTube-Downloads)
- Videos, deren Download scheitert, werden 7 Tage übersprungen – die Suche findet dann andere
- Suche wahlweise „passendste zuerst“ (neu, Standard) oder „meiste Aufrufe zuerst“

## 1.7.2
- Kanäle ohne Creative-Commons-Videos werden nach 5 Videos erkannt und übersprungen (kürzeres Protokoll, schneller)

## 1.7.1
- YouTube-Downloads repariert: yt-dlp mit Zusatzpaket und Deno (wird automatisch eingerichtet)
- yt-dlp wird jede Nacht automatisch aktualisiert
- Verständliche Meldung, wenn YouTube den Download blockiert

## 1.7.0
- Clip-Editor: Anfang und Ende anpassen, Hook-Text ändern, neu schneiden
- Hook-Text: großer Titel oben in den ersten Sekunden (abschaltbar)
- Posten über den Tag verteilt (Abstand je Konto, Zeitfenster)
- YouTube-Tageslimit wird beachtet, Anzeige „YouTube heute“
- Push-Nachricht bei Problemen (z. B. abgelaufener Login, Speicher fast voll)
- Speicher wird automatisch aufgeräumt, Speicheranzeige

## 1.6.0
- Update-Knopf in der App (Einstellungen → Version & Updates)
- Richtige Versionsnummern mit Liste der Neuerungen

## 1.5.0
- Installation auf kostenlosem Cloud-Server mit einem Befehl
- Zeitplan für automatische Läufe direkt in der App
- YouTube-Konten auch vom Handy aus verbinden

## 1.4.0
- Bedienung vom Smartphone (Passwortschutz, „Zum Startbildschirm hinzufügen“)
- Push-Nachrichten bei neuen Vorschlägen über ntfy

## 1.3.0
- Themen: je Thema eigene Quellen, Konten, Vorschläge und Auswertung

## 1.2.0
- Freigabe-Modus: Shorts erst als Vorschlag, gepostet wird nach deiner Freigabe

## 1.1.0
- Web-Oberfläche: Eingänge und Ausgänge in der App verwalten

## 1.0.0
- Erste Version: Clips erstellen, hochladen, Erfolg tracken
