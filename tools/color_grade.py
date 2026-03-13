"""
Tool: video_color_grade
Apply color grading to a video — brightness, contrast, saturation,
and cinematic LUT-style presets using FFmpeg eq + curves filters.
"""

import os
from pathlib import Path

from mcp.server.fastmcp import Context

from core import log, run_ffmpeg, get_duration, cpu_threads, validate_file, success, error
from config.settings import SUPPORTED_VIDEO_EXTS


# ── Presets ───────────────────────────────────────────────────────────────────
# Each preset is a dict of eq filter values + optional curves/colorchannelmixer
# eq params: brightness (-1 to 1), contrast (0 to 2), saturation (0 to 3), gamma (0.1 to 10)

PRESETS = {
    "cinematic": {
        "desc": "Desaturated teal-orange look — film blockbuster style",
        "eq": {"brightness": -0.03, "contrast": 1.15, "saturation": 0.75, "gamma": 1.05},
        "curves": "r='0/0 0.3/0.25 0.7/0.75 1/0.95':g='0/0 0.5/0.48 1/1':b='0/0.03 0.4/0.45 1/0.92'"
    },
    "warm": {
        "desc": "Golden warm tones — great for vlogs, sunsets, travel",
        "eq": {"brightness": 0.02, "contrast": 1.05, "saturation": 1.2, "gamma": 0.95},
        "curves": "r='0/0 0.5/0.55 1/1':g='0/0 0.5/0.5 1/0.97':b='0/0 0.5/0.45 1/0.88'"
    },
    "cool": {
        "desc": "Blue-tinted cool tones — great for tech, night, urban",
        "eq": {"brightness": -0.01, "contrast": 1.08, "saturation": 0.9, "gamma": 1.0},
        "curves": "r='0/0 0.5/0.45 1/0.92':g='0/0 0.5/0.5 1/0.98':b='0/0.05 0.5/0.55 1/1'"
    },
    "vintage": {
        "desc": "Faded retro film look with lifted blacks",
        "eq": {"brightness": 0.04, "contrast": 0.9, "saturation": 0.7, "gamma": 1.1},
        "curves": "r='0/0.08 0.5/0.55 1/0.95':g='0/0.05 0.5/0.5 1/0.92':b='0/0.1 0.5/0.48 1/0.85'"
    },
    "vivid": {
        "desc": "Boosted saturation and contrast — punchy and vibrant",
        "eq": {"brightness": 0.0, "contrast": 1.2, "saturation": 1.6, "gamma": 0.95},
        "curves": "r='0/0 0.5/0.52 1/1':g='0/0 0.5/0.52 1/1':b='0/0 0.5/0.52 1/1'"
    },
    "matte": {
        "desc": "Soft matte with lifted blacks — modern Instagram look",
        "eq": {"brightness": 0.03, "contrast": 0.85, "saturation": 0.85, "gamma": 1.05},
        "curves": "r='0/0.07 0.5/0.52 1/0.97':g='0/0.06 0.5/0.51 1/0.96':b='0/0.08 0.5/0.52 1/0.95'"
    },
    "noir": {
        "desc": "High contrast black and white",
        "eq": {"brightness": 0.0, "contrast": 1.3, "saturation": 0.0, "gamma": 1.0},
        "curves": None
    },
    "custom": {
        "desc": "Manual control — use brightness/contrast/saturation/gamma params directly",
        "eq": None,
        "curves": None
    },
}


def _build_eq_filter(brightness: float, contrast: float, saturation: float, gamma: float) -> str:
    f = f"eq=brightness={brightness:.3f}:contrast={contrast:.3f}:saturation={saturation:.3f}:gamma={gamma:.3f}"
    log.debug(f"eq filter: {f}")
    return f


async def video_color_grade(
    video_path: str,
    output_path: str,
    preset: str = "cinematic",
    brightness: float = 0.0,
    contrast: float = 1.0,
    saturation: float = 1.0,
    gamma: float = 1.0,
    ctx: Context = None
) -> str:
    """Apply color grading to a video using presets or manual controls.

    Presets:
    - cinematic : Teal-orange desaturated film look
    - warm      : Golden warm tones for vlogs and travel
    - cool      : Blue tones for tech, night, urban shots
    - vintage   : Faded retro film with lifted blacks
    - vivid     : Boosted saturation, punchy and vibrant
    - matte     : Soft lifted blacks, modern Instagram look
    - noir      : High contrast black and white
    - custom    : Manual — set brightness/contrast/saturation/gamma directly

    Manual params (used when preset=custom):
    - brightness: -0.5 to 0.5 (default: 0.0 — no change)
    - contrast:   0.5 to 2.0 (default: 1.0 — no change)
    - saturation: 0.0 to 3.0 (default: 1.0 — no change, 0.0 = grayscale)
    - gamma:      0.5 to 2.0 (default: 1.0 — no change)

    Args:
        video_path: Absolute path to input video
        output_path: Absolute path for output video
        preset: Color grade preset name (default: cinematic)
        brightness: Manual brightness -0.5 to 0.5 (only used when preset=custom)
        contrast: Manual contrast 0.5 to 2.0 (only used when preset=custom)
        saturation: Manual saturation 0.0 to 3.0 (only used when preset=custom)
        gamma: Manual gamma 0.5 to 2.0 (only used when preset=custom)

    Returns:
        str: JSON with output_path, preset_used, filter_applied
    """
    try:
        log.info("=" * 50)
        log.info("video_color_grade START")
        log.info(f"  video   : {video_path}")
        log.info(f"  output  : {output_path}")
        log.info(f"  preset  : {preset}")

        if ctx: await ctx.report_progress(0.05, "Validating...")
        validate_file(video_path, SUPPORTED_VIDEO_EXTS)

        preset = preset.lower()
        if preset not in PRESETS:
            return error(f"Unknown preset '{preset}'. Choose from: {list(PRESETS.keys())}")

        threads = cpu_threads()

        if preset == "custom":
            log.info(f"Custom mode | brightness={brightness} contrast={contrast} saturation={saturation} gamma={gamma}")
            if not (-0.5 <= brightness <= 0.5): return error("brightness must be -0.5 to 0.5")
            if not (0.5 <= contrast <= 2.0):    return error("contrast must be 0.5 to 2.0")
            if not (0.0 <= saturation <= 3.0):  return error("saturation must be 0.0 to 3.0")
            if not (0.5 <= gamma <= 2.0):       return error("gamma must be 0.5 to 2.0")
            eq_filter = _build_eq_filter(brightness, contrast, saturation, gamma)
            vf = eq_filter
        else:
            p = PRESETS[preset]
            eq = p["eq"]
            eq_filter = _build_eq_filter(eq["brightness"], eq["contrast"], eq["saturation"], eq["gamma"])
            if p["curves"]:
                vf = f"{eq_filter},curves={p['curves']}"
            else:
                vf = eq_filter
            log.info(f"Preset '{preset}': {p['desc']}")

        log.info(f"Video filter: {vf}")

        if ctx: await ctx.report_progress(0.20, f"Applying '{preset}' color grade...")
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

        log.info("video_color_grade COMPLETE")
        log.info(f"  output : {output_path} ({out_mb:.2f} MB, {out_dur:.2f}s)")
        log.info(f"  filter : {vf}")
        log.info("=" * 50)

        return success({
            "output_path": output_path,
            "preset_used": preset,
            "preset_description": PRESETS[preset]["desc"],
            "filter_applied": vf,
            "duration_sec": round(out_dur, 2),
            "message": f"Color grade '{preset}' applied to '{Path(output_path).name}'"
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
