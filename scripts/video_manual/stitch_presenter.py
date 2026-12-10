#!/usr/bin/env python3
"""
Stitch a lip-synced presenter intro & outro around any GruhaMitra module MP4.

Usage:
  1. Preview 36s sample (using static studio portrait + Kokoro intro/outro WAVs):
     python stitch_presenter.py --preview-sample

  2. Stitch real HeyGen/D-ID lip-synced clips onto any module video:
     python stitch_presenter.py \
       --intro outputs/video_manual/presenter/presenter_intro.mp4 \
       --main  outputs/video_manual/01_login_and_dashboard_overview.mp4 \
       --outro outputs/video_manual/presenter/presenter_outro.mp4 \
       --out   outputs/video_manual/01_with_presenter.mp4
"""
from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path

FFMPEG_BIN = os.environ.get("FFMPEG_BIN", r"C:\Users\Muralidhar\PovFinance\ffmpeg\bin\ffmpeg.exe")
ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "outputs" / "video_manual"
PRES_DIR = OUT_DIR / "presenter"


def make_still_clip(image_path: Path, wav_path: Path, out_mp4: Path) -> None:
    """Create a 1366x768 30fps MP4 clip from a still presenter portrait + Kokoro WAV."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    vf = (
        "scale=1366:768:force_original_aspect_ratio=increase,"
        "crop=1366:768,"
        "zoompan=z='min(zoom+0.0005,1.04)':d=1:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1366x768:fps=30,"
        "format=yuv420p"
    )
    subprocess.run(
        [
            FFMPEG_BIN, "-y",
            "-loop", "1", "-i", str(image_path),
            "-i", str(wav_path),
            "-vf", vf,
            "-c:v", "libx264", "-preset", "fast", "-crf", "20",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "1",
            "-shortest",
            str(out_mp4),
        ],
        check=True,
    )


def stitch_three(intro_mp4: Path, main_mp4: Path, outro_mp4: Path, out_mp4: Path) -> None:
    """Normalize resolution/fps/audio of 3 clips and concatenate cleanly."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    filter_complex = (
        "[0:v]scale=1366:768:force_original_aspect_ratio=decrease,"
        "pad=1366:768:(ow-iw)/2:(oh-ih)/2,fps=30,format=yuv420p,setsar=1[v0];"
        "[1:v]scale=1366:768:force_original_aspect_ratio=decrease,"
        "pad=1366:768:(ow-iw)/2:(oh-ih)/2,fps=30,format=yuv420p,setsar=1[v1];"
        "[2:v]scale=1366:768:force_original_aspect_ratio=decrease,"
        "pad=1366:768:(ow-iw)/2:(oh-ih)/2,fps=30,format=yuv420p,setsar=1[v2];"
        "[0:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=mono[a0];"
        "[1:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=mono[a1];"
        "[2:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=mono[a2];"
        "[v0][a0][v1][a1][v2][a2]concat=n=3:v=1:a=1[vout][aout]"
    )
    subprocess.run(
        [
            FFMPEG_BIN, "-y",
            "-i", str(intro_mp4),
            "-i", str(main_mp4),
            "-i", str(outro_mp4),
            "-filter_complex", filter_complex,
            "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "fast", "-crf", "20",
            "-c:a", "aac", "-b:a", "192k",
            str(out_mp4),
        ],
        check=True,
    )


def build_preview_sample() -> Path:
    img = PRES_DIR / "presenter_studio.png"
    intro_wav = PRES_DIR / "presenter_sample" / "presenter_intro.wav"
    outro_wav = PRES_DIR / "presenter_sample" / "presenter_outro.wav"
    main_src = OUT_DIR / "01_login_and_dashboard_overview.mp4"

    intro_clip = PRES_DIR / "_tmp_intro.mp4"
    mid_clip = PRES_DIR / "_tmp_mid20s.mp4"
    outro_clip = PRES_DIR / "_tmp_outro.mp4"
    out_mp4 = OUT_DIR / "sample_36s_presenter_preview.mp4"

    make_still_clip(img, intro_wav, intro_clip)
    make_still_clip(img, outro_wav, outro_clip)

    # Extract 20s from Video 01 (starting at 00:22 where the Dashboard appears)
    subprocess.run(
        [
            FFMPEG_BIN, "-y",
            "-ss", "00:00:22", "-t", "20",
            "-i", str(main_src),
            "-c:v", "libx264", "-preset", "fast", "-crf", "20",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "1",
            str(mid_clip),
        ],
        check=True,
    )

    stitch_three(intro_clip, mid_clip, outro_clip, out_mp4)
    for tmp in (intro_clip, mid_clip, outro_clip):
        tmp.unlink(missing_ok=True)
    return out_mp4


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview-sample", action="store_true")
    parser.add_argument("--intro", type=Path)
    parser.add_argument("--main", type=Path)
    parser.add_argument("--outro", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    if args.preview_sample:
        out = build_preview_sample()
        print(f"DONE: {out}")
        return

    if not (args.intro and args.main and args.outro and args.out):
        raise SystemExit("Provide --preview-sample OR --intro, --main, --outro, and --out")
    stitch_three(args.intro, args.main, args.outro, args.out)
    print(f"DONE: {args.out}")


if __name__ == "__main__":
    main()
