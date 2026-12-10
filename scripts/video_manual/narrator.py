"""Voiceover synthesis and FFmpeg audio-video muxing helpers for GruhaMitra video manuals."""
from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

KOKORO_PYTHON = Path(
    os.environ.get("KOKORO_PYTHON", r"C:\Users\Muralidhar\PovFinance\.venv\Scripts\python.exe")
)
FFMPEG_BIN = os.environ.get("FFMPEG_BIN", r"C:\Users\Muralidhar\PovFinance\ffmpeg\bin\ffmpeg.exe")
SYNTH_SCRIPT = Path(__file__).resolve().parent / "kokoro_synth.py"


@dataclass
class AudioClip:
    clip_id: str
    text: str
    wav_path: Path
    duration: float


def synthesize_clips(
    video_id: str,
    script_items: Sequence[dict[str, str]],
    audio_root: Path,
    voice: str = "af_bella",
    speed: float = 1.02,
) -> dict[str, AudioClip]:
    """Synthesize all narration lines for a video and return {clip_id: AudioClip}."""
    out_dir = audio_root / video_id
    out_dir.mkdir(parents=True, exist_ok=True)

    manifest = [
        {"id": item["id"], "text": item["text"], "voice": voice, "speed": speed}
        for item in script_items
    ]
    manifest_path = out_dir / "manifest.json"
    durations_path = out_dir / "durations.json"
    new_manifest_str = json.dumps(manifest, indent=2)
    if (
        manifest_path.exists()
        and durations_path.exists()
        and manifest_path.read_text(encoding="utf-8") == new_manifest_str
    ):
        cached = json.loads(durations_path.read_text(encoding="utf-8"))
        if all(Path(row["wav"]).exists() for row in cached):
            text_by_id = {item["id"]: item["text"] for item in script_items}
            return {
                row["id"]: AudioClip(
                    clip_id=row["id"],
                    text=text_by_id[row["id"]],
                    wav_path=Path(row["wav"]),
                    duration=float(row["duration"]),
                )
                for row in cached
            }

    manifest_path.write_text(new_manifest_str, encoding="utf-8")

    proc = subprocess.run(
        [str(KOKORO_PYTHON), str(SYNTH_SCRIPT), str(manifest_path), str(out_dir)],
        capture_output=True,
        text=True,
        check=True,
    )
    # Last line of stdout is JSON array
    last_line = [ln for ln in proc.stdout.strip().splitlines() if ln.strip()][-1]
    durations_path.write_text(last_line, encoding="utf-8")
    parsed = json.loads(last_line)
    text_by_id = {item["id"]: item["text"] for item in script_items}
    return {
        row["id"]: AudioClip(
            clip_id=row["id"],
            text=text_by_id[row["id"]],
            wav_path=Path(row["wav"]),
            duration=float(row["duration"]),
        )
        for row in parsed
    }


def transcode_and_mux(
    raw_webm: Path,
    events: Sequence[tuple[AudioClip, float]],
    output_mp4: Path,
    start_offset: float = 0.0,
) -> Path:
    """Transcode Playwright WebM to H.264 MP4 and mix narration clips at exact timestamps."""
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    if not events:
        subprocess.run(
            [
                FFMPEG_BIN, "-y", "-i", str(raw_webm),
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "fast", "-crf", "20",
                str(output_mp4),
            ],
            check=True,
        )
        return output_mp4

    cmd = [FFMPEG_BIN, "-y", "-i", str(raw_webm)]
    for clip, _ in events:
        cmd.extend(["-i", str(clip.wav_path)])

    filter_parts = []
    mix_labels = []
    for idx, (_, start_sec) in enumerate(events, start=1):
        delay_ms = max(0, int(round((start_sec - start_offset) * 1000)))
        lbl = f"a{idx}"
        filter_parts.append(f"[{idx}:a]adelay={delay_ms}|{delay_ms},volume=1.35[{lbl}]")
        mix_labels.append(f"[{lbl}]")

    amix_in = "".join(mix_labels)
    filter_parts.append(
        f"{amix_in}amix=inputs={len(events)}:duration=longest:dropout_transition=0:normalize=0[aout]"
    )
    # Cut everything before start_offset (page load, login) from the video.
    filter_parts.append(f"[0:v]trim=start={max(0.0, start_offset):.3f},setpts=PTS-STARTPTS[vout]")
    filter_complex = ";".join(filter_parts)

    cmd.extend([
        "-filter_complex", filter_complex,
        "-map", "[vout]",
        "-map", "[aout]",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-preset", "fast",
        "-crf", "20",
        "-r", "30",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "44100",
        "-shortest",
        str(output_mp4),
    ])
    subprocess.run(cmd, check=True)
    return output_mp4
