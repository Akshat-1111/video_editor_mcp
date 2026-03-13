"""
FFmpeg and ffprobe wrappers.
All subprocess calls go through here — keeps stdout clean for MCP.
"""

import os
import subprocess
from pathlib import Path
from typing import List

from core.logger import log


def run_ffmpeg(cmd: List[str]) -> str:
    """Run an ffmpeg command. Raises RuntimeError on failure."""
    full_cmd = ["ffmpeg", "-y", "-hide_banner"] + cmd
    log.debug(f"FFmpeg command:\n  {' '.join(full_cmd)}")
    result = subprocess.run(
        full_cmd,
        stdout=subprocess.PIPE,   # never let ffmpeg pollute MCP channel
        stderr=subprocess.PIPE,
        text=True
    )
    if result.returncode != 0:
        log.error(f"FFmpeg FAILED (code {result.returncode}):\n{result.stderr[-2000:]}")
        raise RuntimeError(f"FFmpeg error:\n{result.stderr[-1000:]}")
    log.debug("FFmpeg succeeded")
    return result.stderr


def get_duration(path: str) -> float:
    """Return video/audio duration in seconds via ffprobe."""
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            path
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True
    )
    try:
        dur = float(result.stdout.strip())
        log.debug(f"Duration of {Path(path).name}: {dur:.2f}s")
        return dur
    except ValueError:
        log.warning(f"Could not read duration for {path}")
        return 0.0


def cpu_threads() -> str:
    """Return CPU thread count as string for -threads flag."""
    return str(os.cpu_count() or 4)
