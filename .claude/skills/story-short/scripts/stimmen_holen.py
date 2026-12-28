#!/usr/bin/env python3
"""Higgsfield-Stimmen (ein Satz je Datei) holen und als vNN.wav ablegen – kostenlos, ein Aufruf.

Aufruf:  python3 .claude/skills/story-short/scripts/stimmen_holen.py ZIELORDNER NN=URL [NN=URL …]
  NN = Satznummer (00, 01, …), URL = result_url aus jobs_wait (cloudfront .mp3).
Vorhandene vNN.wav/.mp3 werden nach ZIELORDNER/alt/ verschoben (nichts gelöscht).
Ausgabe: vNN.mp3 (Original) + vNN.wav (44,1 kHz mono, wie storycut sie erwartet) + Dauer je Satz.
"""
import shutil, subprocess, sys, time, urllib.request
from pathlib import Path


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    ziel = Path(sys.argv[1]); ziel.mkdir(parents=True, exist_ok=True)
    alt = ziel / "alt"
    for arg in sys.argv[2:]:
        nn, url = arg.split("=", 1)
        nn = f"{int(nn):02d}"
        if not url.startswith("https://"):
            sys.exit(f"Keine https-Adresse: {url}")
        tmp_mp3, tmp_wav = ziel / f"v{nn}.neu.mp3", ziel / f"v{nn}.neu.wav"
        with urllib.request.urlopen(url, timeout=60) as r, open(tmp_mp3, "wb") as f:
            shutil.copyfileobj(r, f)
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(tmp_mp3), "-ar", "44100", "-ac", "1",
                        str(tmp_wav)], check=True)
        for end in (".wav", ".mp3"):  # erst jetzt alte Fassung sichern
            f = ziel / f"v{nn}{end}"
            if f.exists():
                alt.mkdir(exist_ok=True)
                shutil.move(str(f), str(alt / f"v{nn}_{int(time.time())}{end}"))
        tmp_mp3.rename(ziel / f"v{nn}.mp3"); tmp_wav.rename(ziel / f"v{nn}.wav")
        d = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                            str(ziel / f"v{nn}.wav")], capture_output=True, text=True).stdout.strip()
        print(f"v{nn}.wav  {float(d or 0):.2f} s")


if __name__ == "__main__":
    main()
