"""
Tool: video_remove_noise
Reduce video noise using FFmpeg denoising filters.
Two modes:
  - fast   : hqdn3d — very fast, good for mild noise, no quality loss risk
  - quality: nlmeans — slow but excellent, great for low-light phone footage
"""

import os
from pathlib import Path

from mcp.server.fastmcp import Context

from core import log, run_ffmpeg, get_duration, cpu_threads, validate_file, success, error
from config.settings import SUPPORTED_VIDEO_EXTS


# ── Filter presets ────────────────────────────────────────────────────────────

# hqdn3d: luma_spatial:chroma_spatial:luma_temporal:chroma_temporal
# Higher values = more smoothing but risks blurring detail
HQDN3D_PRESETS = {
    "light":  "2:1.5:2:1.5",    # subtle — barely noticeable, safe for all footage
    "medium": "4:3:6:4.5",      # good balance — recommended starting point
    "strong": "8:6:12:9",       # aggressive — for very noisy low-light footage
}

# nlmeans: s (strength) h (luma strength) — slow but high quality
NLMEANS_PRESETS = {
    "light":  "s=1.0:h=1.0",
    "medium": "s=2.0:h=2.0",
    "strong": "s=4.0:h=4.0",
}


async def video_remove_noise(
    video_path: str,
    output_path: str,
    mode: str = "fast",
    strength: str = "medium",
    ctx: Context = None
) -> str:
    """Reduce video noise — great for low-light footage, phone cameras, grainy video.

    Modes:
    - fast    : Uses hqdn3d filter — very fast, minimal quality risk (default)
                Good for: mild noise, daytime footage, quick cleanup
    - quality : Uses nlmeans filter — slow but excellent results
                Good for: heavy noise, dark footage, phone camera grain
                Note: nlmeans is 5-10x slower than fast mode on your CPU

    Strength levels:
    - light  : Subtle noise reduction, preserves maximum detail
    - medium : Good balance of noise removal vs sharpness (default)
    - strong : Aggressive — for very noisy or dark footage

    Args:
        video_path: Absolute path to input video
        output_path: Absolute path for output video
        mode: fast | quality (default: fast)
        strength: light | medium | strong (default: medium)

    Returns:
        str: JSON with output_path, mode, strength, filter_used
    """
    try:
        log.info("=" * 50)
        log.info("video_remove_noise START")
        log.info(f"  video    : {video_path}")
        log.info(f"  output   : {output_path}")
        log.info(f"  mode     : {mode}")
        log.info(f"  strength : {strength}")

        if ctx: await ctx.report_progress(0.05, "Validating...")
        validate_file(video_path, SUPPORTED_VIDEO_EXTS)

        mode     = mode.lower()
        strength = strength.lower()

        if mode not in ("fast", "quality"):
            return error(f"Unknown mode '{mode}'. Choose: fast or quality")
        if strength not in ("light", "medium", "strong"):
            return error(f"Unknown strength '{strength}'. Choose: light, medium, or strong")

        if mode == "fast":
            params = HQDN3D_PRESETS[strength]
            vf     = f"hqdn3d={params}"
            mode_desc = "hqdn3d (fast)"
        else:
            params = NLMEANS_PRESETS[strength]
            vf     = f"nlmeans={params}"
            mode_desc = "nlmeans (high quality)"

        log.info(f"Filter: {vf}")
        threads = cpu_threads()

        if mode == "quality":
            log.warning("nlmeans mode selected — this will be slow on CPU. Estimated 5-15 min for a 2-min video.")

        if ctx: await ctx.report_progress(0.15, f"Denoising with {mode_desc} ({strength})...")
        run_ffmpeg([
            "-i", video_path,
            "-vf", vf,
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
            "-threads", threads,
            "-c:a", "copy",
            output_path
        ])

        if ctx: await ctx.report_progress(1.0, "Done!")
        out_dur = get_duration(output_path)
        out_mb  = os.path.getsize(output_path) / 1024 / 1024

        log.info("video_remove_noise COMPLETE")
        log.info(f"  output   : {output_path} ({out_mb:.2f} MB, {out_dur:.2f}s)")
        log.info(f"  filter   : {vf}")
        log.info("=" * 50)

        return success({
            "output_path": output_path,
            "mode": mode,
            "mode_description": mode_desc,
            "strength": strength,
            "filter_used": vf,
            "duration_sec": round(out_dur, 2),
            "message": f"Noise removed from '{Path(output_path).name}' using {mode_desc} at {strength} strength"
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
