"""Stitch Veo clips into a single MP4 with aligned video and audio."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path


def _ffmpeg_bin() -> str:
    binary = shutil.which("ffmpeg")
    if not binary:
        raise RuntimeError("ffmpeg is required to stitch video clips")
    return binary


def stitch_mp4_clips(clip_paths: list[Path], output_path: Path) -> Path:
    """Concatenate MP4 clips (video + audio) into one clean file.

    Re-encodes through a concat filter so fps, resolution, and audio layout match
    and the join does not introduce desync or abrupt timestamp glitches.
    """
    clips = [Path(p) for p in clip_paths]
    if not clips:
        raise ValueError("no clips to stitch")
    for path in clips:
        if not path.exists() or path.stat().st_size == 0:
            raise RuntimeError(f"clip is missing or empty: {path}")

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)

    if len(clips) == 1:
        shutil.copyfile(clips[0], output)
        return output

    ffmpeg = _ffmpeg_bin()
    n = len(clips)
    filter_parts: list[str] = []
    concat_inputs: list[str] = []
    for i in range(n):
        filter_parts.append(
            f"[{i}:v]scale=1280:720:force_original_aspect_ratio=decrease,"
            f"pad=1280:720:(ow-iw)/2:(oh-ih)/2,fps=24,setsar=1,format=yuv420p[v{i}]"
        )
        filter_parts.append(
            f"[{i}:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
            f"aresample=async=1:first_pts=0[a{i}]"
        )
        concat_inputs.append(f"[v{i}][a{i}]")
    filter_complex = ";".join(filter_parts) + ";" + "".join(concat_inputs) + f"concat=n={n}:v=1:a=1[v][a]"

    cmd = [ffmpeg, "-y"]
    for path in clips:
        cmd.extend(["-i", str(path)])
    cmd.extend(
        [
            "-filter_complex",
            filter_complex,
            "-map",
            "[v]",
            "-map",
            "[a]",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            "-shortest",
            str(output),
        ]
    )
    with tempfile.TemporaryDirectory() as tmp:
        log_path = Path(tmp) / "ffmpeg.log"
        try:
            completed = subprocess.run(
                cmd,
                check=False,
                capture_output=True,
                text=True,
            )
        except OSError as exc:
            raise RuntimeError(f"failed to run ffmpeg: {exc}") from exc
        if completed.returncode != 0:
            log_path.write_text(completed.stderr or completed.stdout or "")
            err = (completed.stderr or completed.stdout or "unknown ffmpeg error").strip()
            raise RuntimeError(f"ffmpeg stitch failed: {err[-2000:]}")
    if not output.exists() or output.stat().st_size == 0:
        raise RuntimeError("ffmpeg produced an empty stitched video")
    return output
