#!/usr/bin/env python3
"""musik-studio: Song-Datei (JSON) -> MIDI-Datei und WAV-Vorschau. Nur Python-Standardbibliothek, kostenlos, offline.

Aufruf:
  python3 musik.py midi     song.json  song.mid    # MIDI für jedes Musikprogramm (LMMS, Audacity, MuseScore …)
  python3 musik.py vorschau song.json  song.wav    # einfache Hörprobe mit eingebautem Synthesizer
  python3 musik.py pruefen  song.json              # Länge, Tonumfang, Fehler

Song-Datei:
{
  "titel": "Mein Song", "bpm": 96,
  "spuren": [
    {"name": "Melodie", "instrument": "lead",  "noten": [[0, 1, "A4"], [1, 0.5, "C5", 90]]},
    {"name": "Bass",    "instrument": "bass",  "noten": [[0, 2, "A2"]]},
    {"name": "Drums",   "instrument": "drums", "noten": [[0, 0.5, "kick"], [1, 0.5, "snare"], [0.5, 0.25, "hat"]]}
  ]
}
Eine Note: [Start in Schlägen, Dauer in Schlägen, Tonhöhe ("C4", "F#3", "Bb2" oder MIDI-Zahl), optional Lautstärke 1–127].
Instrumente: piano, lead, pad, bass, strings, guitar, pluck, drums (kick, snare, clap, hat, openhat, tom, crash).
"""
import array, json, math, random, struct, sys, wave

PROGRAMME = {"piano": 0, "pluck": 24, "guitar": 25, "bass": 33, "strings": 48, "lead": 81, "pad": 89}
DRUMS = {"kick": 36, "snare": 38, "clap": 39, "hat": 42, "openhat": 46, "tom": 45, "crash": 49}
NAMEN = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "H": 11, "B": 11}


def tonhoehe(t, drums=False):
    if isinstance(t, (int, float)):
        return int(t)
    t = str(t).strip()
    if not t:
        raise ValueError("Leere Tonhöhe")
    if drums:
        if t.lower() in DRUMS:
            return DRUMS[t.lower()]
        raise ValueError(f"Unbekannter Drum-Klang: {t}")
    n = NAMEN.get(t[0].upper())
    if n is None:
        raise ValueError(f"Unbekannte Note: {t}")
    rest = t[1:]
    while rest and rest[0] in "#b":
        n += 1 if rest[0] == "#" else -1
        rest = rest[1:]
    if not rest.lstrip("-").isdigit():
        raise ValueError(f"Oktave fehlt bei Note {t} (z. B. C4)")
    return n + 12 * (int(rest) + 1)


def laden(pfad):
    with open(pfad, encoding="utf-8") as f:
        song = json.load(f)
    if not isinstance(song, dict):
        raise ValueError("Die Song-Datei muss ein Objekt mit \"spuren\" sein")
    bpm = float(song.get("bpm", 100))
    if not 30 <= bpm <= 250:
        raise ValueError("bpm muss zwischen 30 und 250 liegen")
    spuren = []
    for i, s in enumerate(song.get("spuren", [])):
        inst = s.get("instrument", "piano")
        if inst != "drums" and inst not in PROGRAMME:
            raise ValueError(f"Spur {i + 1}: unbekanntes Instrument {inst}")
        noten = []
        for n in s.get("noten", []):
            if not isinstance(n, list) or len(n) < 3:
                raise ValueError(f"Spur {i + 1}: Note braucht [Start, Dauer, Ton], gefunden {n}")
            start, dauer, hoehe = float(n[0]), float(n[1]), tonhoehe(n[2], inst == "drums")
            if not (math.isfinite(start) and math.isfinite(dauer)):
                raise ValueError(f"Spur {i + 1}: ungültige Zahl in {n}")
            vel = int(n[3]) if len(n) > 3 else 100
            if start < 0 or dauer <= 0 or not 0 <= hoehe <= 127:
                raise ValueError(f"Spur {i + 1}: ungültige Note {n}")
            noten.append((start, dauer, hoehe, max(1, min(127, vel))))
        if not noten:
            raise ValueError(f"Spur {i + 1}: keine Noten")
        spuren.append({"name": s.get("name", f"Spur {i + 1}"), "instrument": inst,
                       "lautstaerke": float(s.get("lautstaerke", 1.0)), "noten": noten})
    if not spuren:
        raise ValueError("Keine Spuren im Song")
    if sum(s["instrument"] != "drums" for s in spuren) > 15:
        raise ValueError("Höchstens 15 Instrument-Spuren (plus Drums) möglich")
    return song.get("titel", "Song"), bpm, spuren


# ---------------------------------------------------------------- MIDI
def varlen(x):
    b = [x & 0x7F]
    x >>= 7
    while x:
        b.insert(0, (x & 0x7F) | 0x80)
        x >>= 7
    return bytes(b)


def midi(titel, bpm, spuren, ziel):
    tpq = 480
    chunks = []
    tempo = int(60_000_000 / bpm)
    meta = b"\x00\xff\x51\x03" + tempo.to_bytes(3, "big")
    name = titel.encode("utf-8")[:120]
    meta += b"\x00\xff\x03" + varlen(len(name)) + name + b"\x00\xff\x2f\x00"
    chunks.append(meta)
    kanal = 0
    for s in spuren:
        if s["instrument"] == "drums":
            ch = 9
        else:
            ch = kanal
            kanal += 1
            if kanal == 9:
                kanal = 10
        ev, frei = [], {}
        for start, dauer, h, v in sorted(s["noten"]):
            a, e = round(start * tpq), round((start + dauer) * tpq)
            if h in frei and frei[h][0] > a:  # gleicher Ton überlappt: vorige Note vorher beenden
                frei[h][1][0] = a
            off = [e, 0, bytes([0x80 | ch, h, 0])]
            frei[h] = (e, off)
            vel = max(1, min(127, round(v * s["lautstaerke"])))
            ev.append([a, 1, bytes([0x90 | ch, h, vel])])
            ev.append(off)
        ev.sort(key=lambda e: (e[0], e[1]))
        nm = s["name"].encode("utf-8")[:120]
        data = b"\x00\xff\x03" + varlen(len(nm)) + nm
        if ch != 9:
            data += b"\x00" + bytes([0xC0 | ch, PROGRAMME[s["instrument"]]])
        t = 0
        for tick, _, msg in ev:
            data += varlen(tick - t) + msg
            t = tick
        chunks.append(data + b"\x00\xff\x2f\x00")
    with open(ziel, "wb") as f:
        f.write(b"MThd" + struct.pack(">IHHH", 6, 1, len(chunks), tpq))
        for c in chunks:
            f.write(b"MTrk" + struct.pack(">I", len(c)) + c)


# ---------------------------------------------------------------- Vorschau-Synthesizer
RATE = 32000
KLANG = {  # Obertöne, Anschlag (s), Abklingen (s), Halten 0..1, Ausklang (s)
    "piano": ([1, .5, .25, .12], .005, .9, .15, .25),
    "pluck": ([1, .6, .3, .15, .08], .002, .35, 0, .1),
    "guitar": ([1, .7, .4, .2, .1], .003, .6, .1, .15),
    "bass": ([1, .4, .1], .005, .3, .7, .08),
    "strings": ([1, .5, .33, .25, .2], .15, .3, .8, .4),
    "lead": ([1, .5, .33, .25, .2, .16], .01, .2, .7, .12),
    "pad": ([1, .3, .15], .4, .5, .8, .8),
}


def huellkurve(t, laenge, a, d, s, r):
    if t < a:
        e = t / a
    elif t < a + d:
        e = 1 - (1 - s) * (t - a) / d
    else:
        e = s
    if s == 0 and t >= a + d:
        e = 0
    if t > laenge:
        e *= max(0.0, 1 - (t - laenge) / r)
    return e


def ton(buf, start, laenge, h, vel, inst, gain):
    obert, a, d, s, r = KLANG[inst]
    f = 440 * 2 ** ((h - 69) / 12)
    obert = [(k + 1, amp) for k, amp in enumerate(obert) if f * (k + 1) < RATE / 2.2]
    norm = sum(amp for _, amp in obert)
    n = int((laenge + r) * RATE)
    i0 = int(start * RATE)
    lv = vel / 127 * gain * 0.22
    w = 2 * math.pi * f / RATE
    for i in range(min(n, len(buf) - i0)):
        t = i / RATE
        e = huellkurve(t, laenge, a, d, s, r)
        if e <= 0 and t > a:
            if t > laenge:
                break
            continue
        x = sum(amp * math.sin(w * k * i) for k, amp in obert) / norm
        buf[i0 + i] += x * e * lv


def drum(buf, start, h, vel, gain):
    i0 = int(start * RATE)
    lv = vel / 127 * gain * 0.35
    rnd = random.Random(h)
    if h in (36, 35):  # Kick
        n, ph = int(.35 * RATE), 0.0
        for i in range(min(n, len(buf) - i0)):
            t = i / RATE
            ph += 2 * math.pi * (45 + 110 * math.exp(-t * 30)) / RATE
            buf[i0 + i] += math.sin(ph) * math.exp(-t * 9) * lv
    elif h in (45, 41, 43, 47, 48, 50):  # Tom
        n, ph = int(.3 * RATE), 0.0
        for i in range(min(n, len(buf) - i0)):
            t = i / RATE
            ph += 2 * math.pi * (110 + 60 * math.exp(-t * 20)) / RATE
            buf[i0 + i] += math.sin(ph) * math.exp(-t * 10) * lv * .8
    else:  # Rauschen: Snare, Clap, Hats, Crash
        dauer, abkl, mix = {38: (.2, 18, .5), 39: (.18, 22, 0), 42: (.05, 70, 0), 46: (.3, 9, 0),
                            49: (1.2, 3, 0)}.get(h, (.1, 30, 0))
        n, prev = int(dauer * RATE), 0.0
        for i in range(min(n, len(buf) - i0)):
            t = i / RATE
            x = rnd.uniform(-1, 1)
            if h in (42, 46, 49):
                x, prev = x - prev, x  # heller
            x = x * (1 - mix) + mix * math.sin(2 * math.pi * 190 * t)
            buf[i0 + i] += x * math.exp(-t * abkl) * lv * (.45 if h in (42, 46) else .7)


def vorschau(titel, bpm, spuren, ziel):
    sek = 60 / bpm
    ende = max(st + du for s in spuren for st, du, _, _ in s["noten"]) * sek + 1.5
    if ende > 600:
        raise ValueError("Vorschau höchstens 10 Minuten")
    buf = array.array("d", bytes(8 * int(ende * RATE)))
    for s in spuren:
        for st, du, h, v in s["noten"]:
            if s["instrument"] == "drums":
                drum(buf, st * sek, h, v, s["lautstaerke"])
            else:
                ton(buf, st * sek, du * sek, h, v, s["instrument"], s["lautstaerke"])
    spitze = max(1e-9, max(abs(x) for x in buf))
    k = 0.89 / spitze if spitze > 0.89 else 1.0
    pcm = array.array("h", (int(max(-1, min(1, x * k)) * 32767) for x in buf))
    with wave.open(ziel, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())


def pruefen(titel, bpm, spuren):
    ende = max(st + du for s in spuren for st, du, _, _ in s["noten"])
    print(f"„{titel}“: {bpm:g} bpm, {ende:g} Schläge = {ende * 60 / bpm:.0f} s, {len(spuren)} Spuren")
    for s in spuren:
        hs = [h for _, _, h, _ in s["noten"]]
        print(f"  {s['name']} ({s['instrument']}): {len(hs)} Noten" + ("" if not hs else f", MIDI {min(hs)}–{max(hs)}"))


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("midi", "vorschau", "pruefen"):
        print(__doc__)
        sys.exit(1)
    try:
        daten = laden(sys.argv[2])
        if sys.argv[1] == "pruefen":
            pruefen(*daten)
        else:
            if len(sys.argv) < 4:
                raise ValueError("Zieldatei fehlt")
            (midi if sys.argv[1] == "midi" else vorschau)(*daten, sys.argv[3])
            print(f"Fertig: {sys.argv[3]}")
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, OSError, json.JSONDecodeError) as e:
        print(f"Fehler: {e}")
        sys.exit(2)
