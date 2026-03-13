"""
Tool: video_stabilize
Stabilize shaky video using FFmpeg's vidstab plugin.
Two-pass pipeline:
  Pass 1: vidstabdetect — analyzes motion and writes transforms to a file
  Pass 2: vidstabtransform — applies stabilization using the transforms

Requires FFmpeg built with libvidstab support.
Standard gyan.dev Windows FFmpeg builds include it.
"""

import os
import subprocess
import tempfile
from pathlib import Path

from mcp.server.fastmcp import Context

from core import log, run_ffmpeg, get_duration, cpu_threads, validate_file, success, error
from config.settings import SUPPORTED_VIDEO_EXTS


def _check_vidstab_available() -> bool:
    """Check if FFmpeg was built with vidstab support."""
    log.debug("Checking vidstab availability")
    result = subprocess.run(
        ["ffmpeg", "-hide_banner", "-filters"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    output = result.stdout + result.stderr
    available = "vidstabdetect" in output and "vidstabtransform" in output
    log.info(f"vidstab available: {available}")
    return available


SMOOTHING_PRESETS = {
    # smoothing: number of frames to average for stabilization
    # higher = smoother but more zoom/crop needed
    "light":  {"smoothing": 5,  "zoom": 2,  "desc": "Subtle — minimal crop, preserves FOV"},
    "medium": {"smoothing": 10, "zoom": 4,  "desc": "Balanced — good for handheld footage"},
    "strong": {"smoothing": 20, "zoom": 8,  "desc": "Aggressive — for very shaky footage, more crop"},
}


async def video_stabilize(
    video_path: str,
    output_path: str,
    strength: str = "medium",
    ctx: Context = None
) -> str:
    """Stabilize shaky video using FFmpeg's vidstab plugin (two-pass).

    Requires FFmpeg with libvidstab support.
    If you get an error, download FFmpeg full build from: https://www.gyan.dev/ffmpeg/builds/

    Strength levels:
    - light  : Subtle stabilization, minimal crop — good for mild camera shake
    - medium : Good balance — recommended for typical handheld footage (default)
    - strong : Aggressive — for very shaky footage; applies more zoom/crop to hide edges

    Note: This runs two FFmpeg passes so it takes roughly 2x longer than other tools.

    Args:
        video_path: Absolute path to input video
        output_path: Absolute path for output video
        strength: light | medium | strong (default: medium)

    Returns:
        str: JSON with output_path, strength, smoothing_frames, zoom_percent
    """
    try:
        log.info("=" * 50)
        log.info("video_stabilize START")
        log.info(f"  video    : {video_path}")
        log.info(f"  output   : {output_path}")
        log.info(f"  strength : {strength}")

        if ctx: await ctx.report_progress(0.05, "Validating...")
        validate_file(video_path, SUPPORTED_VIDEO_EXTS)

        strength = strength.lower()
        if strength not in SMOOTHING_PRESETS:
            return error(f"Unknown strength '{strength}'. Choose: light, medium, or strong")

        # Check vidstab is available before starting
        if not _check_vidstab_available():
            return error(
                "FFmpeg vidstab plugin not found.\n"
                "Download a full FFmpeg build from: https://www.gyan.dev/ffmpeg/builds/\n"
                "Get the 'ffmpeg-release-full.7z' build which includes libvidstab."
            )

        preset   = SMOOTHING_PRESETS[strength]
        smoothing = preset["smoothing"]
        zoom      = preset["zoom"]
        threads   = cpu_threads()

        log.info(f"Preset '{strength}': smoothing={smoothing} zoom={zoom}% — {preset['desc']}")

        with tempfile.TemporaryDirectory() as tmpdir:
            transforms_file = os.path.join(tmpdir, "transforms.trf")

            # PASS 1: Detect and save motion transforms
            if ctx: await ctx.report_progress(0.10, "Pass 1/2: Analyzing motion (this takes a while)...")
            log.info("PASS 1: vidstabdetect — analyzing motion")
            log.info(f"  Transforms file: {transforms_file}")

            trf_escaped = transforms_file.replace("\\", "/")
            run_ffmpeg([
                "-i", video_path,
                "-vf", f"vidstabdetect=stepsize=6:shakiness=8:accuracy=9:result='{trf_escaped}'",
                "-f", "null", "-"
            ])
            log.info(f"Pass 1 done — transforms written: {os.path.getsize(transforms_file)} bytes")

            # PASS 2: Apply stabilization
            if ctx: await ctx.report_progress(0.55, "Pass 2/2: Applying stabilization...")
            log.info("PASS 2: vidstabtransform — applying stabilization")

            run_ffmpeg([
                "-i", video_path,
                "-vf", (
                    f"vidstabtransform=input='{trf_escaped}'"
                    f":smoothing={smoothing}"
                    f":zoom={zoom}"
                    f":optzoom=1"
                    f":interpol=bicubic"
                    f",unsharp=5:5:0.8:3:3:0.4"   # slight sharpen to counter stabilization blur
                ),
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
                "-threads", threads,
                "-c:a", "copy",
                output_path
            ])

        if ctx: await ctx.report_progress(1.0, "Done!")
        out_dur = get_duration(output_path)
        out_mb  = os.path.getsize(output_path) / 1024 / 1024

        log.info("video_stabilize COMPLETE")
        log.info(f"  output    : {output_path} ({out_mb:.2f} MB, {out_dur:.2f}s)")
        log.info(f"  smoothing : {smoothing} frames  zoom: {zoom}%")
        log.info("=" * 50)

        return success({
            "output_path": output_path,
            "strength": strength,
            "strength_description": preset["desc"],
            "smoothing_frames": smoothing,
            "zoom_percent": zoom,
            "duration_sec": round(out_dur, 2),
            "message": f"Stabilized '{Path(output_path).name}' with '{strength}' strength ({smoothing} frame smoothing)"
        })

    except FileNotFoundError as e:
        log.error(f"FileNotFoundError: {e}")
        return error(f"File not found: {e}")
    except RuntimeError as e:
        log.error(f"RuntimeError: {e}")
        return error(str(e))
    except Exception as e:
        log.exception(f"Unexpected error: {e}")
        return error(f"Unexpected error: {type(e).__name__}: {e}")
