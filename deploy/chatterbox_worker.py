"""Chatterbox-Sprachausgabe als dauerhafter Hilfsprozess (läuft in einer eigenen Python-Umgebung,
weil Chatterbox andere Bibliotheksversionen braucht als die App).

Protokoll: je Zeile ein JSON-Auftrag auf stdin, je Zeile eine JSON-Antwort auf stdout.
  {"text": "...", "out": "/pfad.wav", "lang": "de", "ref": "/stimmprobe.wav" | null,
   "exaggeration": 0.5, "cfg_weight": 0.5}
  → {"ok": true, "sr": 24000, "secs": 3.2, "took": 9.8}   oder   {"ok": false, "error": "..."}
"""
import json
import os
import sys
import time


def main():
    import wave

    import numpy as np
    import torch
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS

    torch.set_num_threads(max(1, os.cpu_count() or 1))
    t0 = time.time()
    model = ChatterboxMultilingualTTS.from_pretrained(device="cpu")
    builtin = model.conds  # eingebaute Standardstimme
    print(json.dumps({"ready": True, "load_secs": round(time.time() - t0, 1)}), flush=True)
    current = None
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            job = json.loads(line)
            t1 = time.time()
            ref = job.get("ref") or None
            ex = float(job.get("exaggeration", 0.5))
            if ref != current:  # Stimme nur bei Wechsel neu einlesen
                if ref:
                    model.prepare_conditionals(ref, exaggeration=ex)
                else:
                    model.conds = builtin
                current = ref
            wav = model.generate(job["text"], language_id=job.get("lang", "de"), exaggeration=ex,
                                 cfg_weight=float(job.get("cfg_weight", 0.5)))
            pcm = (np.clip(wav.squeeze(0).numpy(), -1, 1) * 32767).astype(np.int16)
            with wave.open(job["out"], "wb") as wf:  # 16-Bit-PCM, liest die App ohne Zusatzbibliothek
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(int(model.sr))
                wf.writeframes(pcm.tobytes())
            print(json.dumps({"ok": True, "sr": model.sr, "secs": round(wav.shape[-1] / model.sr, 2),
                              "took": round(time.time() - t1, 1)}), flush=True)
        except Exception as ex_:  # noqa: BLE001
            print(json.dumps({"ok": False, "error": f"{type(ex_).__name__}: {ex_}"[:500]}), flush=True)


if __name__ == "__main__":
    main()
