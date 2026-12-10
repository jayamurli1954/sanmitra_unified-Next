"""Synthesize narration WAV clips using Kokoro TTS (runs under PovFinance .venv)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from kokoro import KPipeline


def main() -> None:
    if len(sys.argv) < 3:
        raise SystemExit("Usage: kokoro_synth.py <manifest_json> <out_dir>")

    manifest_path = Path(sys.argv[1])
    out_dir = Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)

    items = json.loads(manifest_path.read_text(encoding="utf-8"))
    # af_heart / af_bella / am_adam — af_bella is clear and warm for training manuals
    pipeline = KPipeline(lang_code="a")

    results = []
    for item in items:
        clip_id = item["id"]
        text = item["text"]
        voice = item.get("voice", "af_bella")
        speed = float(item.get("speed", 1.0))
        wav_path = out_dir / f"{clip_id}.wav"

        chunks = []
        for _, _, audio in pipeline(text, voice=voice, speed=speed):
            chunks.append(audio)

        full_audio = np.concatenate(chunks) if chunks else np.zeros(2400, dtype=np.float32)
        sf.write(str(wav_path), full_audio, 24000)
        duration = round(len(full_audio) / 24000.0, 3)
        results.append({"id": clip_id, "wav": str(wav_path), "duration": duration})

    print(json.dumps(results))


if __name__ == "__main__":
    main()
