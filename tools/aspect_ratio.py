"""
Tool: video_convert_aspect_ratio
Convert video aspect ratio for different platforms.
16:9 (YouTube) <-> 9:16 (Reels/TikTok) <-> 1:1 (Instagram) etc.
Uses crop + pad to preserve content without distortion.
"""

from pathlib import Path

from mcp.server.fastmcp import Context

from core import log, run_ffmpeg, get_duration, cpu_threads, validate_file, success, error
from config.settings import SUPPORTED_VIDEO_EXTS


# ── Platform presets ──────────────────────────────────────────────────────────

PLATFORM_PRESETS = {
    # (width, height, description)
    "youtube":      (1920, 1080, "YouTube landscape 16:9"),
    "reels":        (1080, 1920, "Instagram Reels / TikTok 9:16"),
    "tiktok":       (1080, 1920, "TikTok 9:16"),
    "instagram":    (1080, 1080, "Instagram square 1:1"),
    "shorts":       (1080, 1920, "YouTube Shorts 9:16"),
    "twitter":      (1280, 720,  "Twitter / X landscape 16:9"),
    "linkedin":     (1920, 1080, "LinkedIn landscape 16:9"),
    "portrait":     (1080, 1350, "Instagram portrait 4:5"),
}

FILL_MODES = {
    "crop":  "Crop edges to fill the frame (no black bars, may lose content)",
    "pad":   "Add black bars to fit the frame (no content lost, adds letterbox)",
    "blur":  "Fill empty space with blurred background (best looking, slowest)",
}


def _build_crop_filter(src_w: int, src_h: int, tgt_w: int, tgt_h: int) -> str:
    """Crop source to target aspect ratio, centered."""
    src_ratio = src_w / src_h
    tgt_ratio = tgt_w / tgt_h
    log.debug(f"Crop filter | src={src_w}x{src_h} ({src_ratio:.3f}) -> tgt={tgt_w}x{tgt_h} ({tgt_ratio:.3f})")

    if src_ratio > tgt_ratio:
        # Source is wider — crop sides
        crop_h = src_h
        crop_w = int(src_h * tgt_ratio)
        x = f"(iw-{crop_w})/2"
        y = "0"
    else:
        # Source is taller — crop top/bottom
        crop_w = src_w
        crop_h = int(src_w / tgt_ratio)
        x = "0"
        y = f"(ih-{crop_h})/2"

    f = f"crop={crop_w}:{crop_h}:{x}:{y},scale={tgt_w}:{tgt_h}"
    log.debug(f"Crop filter: {f}")
    return f


def _build_pad_filter(tgt_w: int, tgt_h: int) -> str:
    """Scale to fit inside target, pad remaining space with black."""
    f = f"scale={tgt_w}:{tgt_h}:force_original_aspect_ratio=decrease,pad={tgt_w}:{tgt_h}:(ow-iw)/2:(oh-ih)/2:black"
    log.debug(f"Pad filter: {f}")
    return f


def _build_blur_filter(tgt_w: int, tgt_h: int) -> str:
    """Scale to fit, fill empty space with blurred version of the video."""
    f = (
        f"[0:v]split=2[fg][bg];"
        f"[bg]scale={tgt_w}:{tgt_h}:force_original_aspect_ratio=increase,"
        f"crop={tgt_w}:{tgt_h},boxblur=20:5[blurred];"
        f"[fg]scale={tgt_w}:{tgt_h}:force_original_aspect_ratio=decrease[scaled];"
        f"[blurred][scaled]overlay=(W-w)/2:(H-h)/2"
    )
    log.debug(f"Blur filter: {f}")
    return f


def _get_video_dimensions(video_path: str):
    """Get video width and height via ffprobe."""
    import subprocess
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=width,height",
            "-of", "csv=p=0",
            video_path
        ],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    try:
        w, h = result.stdout.strip().split(",")
        log.debug(f"Video dimensions: {w}x{h}")
        return int(w), int(h)
    except Exception as e:
        log.error(f"Failed to read video dimensions: {e}")
        raise ValueError(f"Could not read video dimensions: {e}")


async def video_convert_aspect_ratio(
    video_path: str,
    output_path: str,
    platform: str = "reels",
    fill_mode: str = "crop",
    ctx: Context = None
) -> str:
    """Convert video aspect ratio for different social media platforms.

    Platform presets:
    - youtube   : 1920x1080 (16:9) — standard YouTube landscape
    - reels     : 1080x1920 (9:16) — Instagram Reels, TikTok, YouTube Shorts
    - tiktok    : 1080x1920 (9:16) — same as reels
    - shorts    : 1080x1920 (9:16) — YouTube Shorts
    - instagram : 1080x1080 (1:1)  — Instagram square post
    - portrait  : 1080x1350 (4:5)  — Instagram portrait post
    - twitter   : 1280x720  (16:9) — Twitter / X
    - linkedin  : 1920x1080 (16:9) — LinkedIn

    Fill modes:
    - crop : Zoom and crop edges to fill frame — no black bars (default)
    - pad  : Shrink to fit, add black letterbox bars — no content lost
    - blur : Fill empty space with blurred background — best looking, slowest

    Args:
        video_path: Absolute path to input video file
        output_path: Absolute path for output video file
        platform: Target platform preset (default: reels)
        fill_mode: How to handle aspect ratio mismatch — crop, pad, blur (default: crop)

    Returns:
        str: JSON with output_path, original_size, output_size, platform, fill_mode
    """
    try:
        log.info("=" * 50)
        log.info("video_convert_aspect_ratio START")
        log.info(f"  video     : {video_path}")
        log.info(f"  output    : {output_path}")
        log.info(f"  platform  : {platform}")
        log.info(f"  fill_mode : {fill_mode}")

        if ctx: await ctx.report_progress(0.05, "Validating...")
        validate_file(video_path, SUPPORTED_VIDEO_EXTS)
        log.info("Input file validated")

        platform = platform.lower()
        if platform not in PLATFORM_PRESETS:
            log.error(f"Unknown platform: {platform}")
            return error(f"Unknown platform '{platform}'. Choose from: {list(PLATFORM_PRESETS.keys())}")

        fill_mode = fill_mode.lower()
        if fill_mode not in FILL_MODES:
            log.error(f"Unknown fill mode: {fill_mode}")
            return error(f"Unknown fill_mode '{fill_mode}'. Choose from: {list(FILL_MODES.keys())}")

        tgt_w, tgt_h, platform_desc = PLATFORM_PRESETS[platform]
        log.info(f"Target: {tgt_w}x{tgt_h} — {platform_desc}")
        log.info(f"Fill mode: {fill_mode} — {FILL_MODES[fill_mode]}")

        # Get source dimensions
        if ctx: await ctx.report_progress(0.15, "Reading video dimensions...")
        src_w, src_h = _get_video_dimensions(video_path)
        log.info(f"Source dimensions: {src_w}x{src_h}")

        if src_w == tgt_w and src_h == tgt_h:
            log.info("Source already matches target — copying")
            if ctx: await ctx.report_progress(0.9, "Already correct size, copying...")
            run_ffmpeg(["-i", video_path, "-c", "copy", output_path])
            return success({
                "output_path": output_path,
                "message": f"Video already {tgt_w}x{tgt_h} — copied unchanged"
            })

        threads = cpu_threads()
        if ctx: await ctx.report_progress(0.30, f"Converting to {platform_desc}...")

        if fill_mode == "blur":
            log.info("Building blur filter (filter_complex)")
            vf = _build_blur_filter(tgt_w, tgt_h)
            log.info(f"Filter complex:\n  {vf}")
            run_ffmpeg([
                "-i", video_path,
                "-filter_complex", vf,
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
                "-threads", threads,
                "-c:a", "copy",
                output_path
            ])
        else:
            if fill_mode == "crop":
                vf = _build_crop_filter(src_w, src_h, tgt_w, tgt_h)
            else:  # pad
                vf = _build_pad_filter(tgt_w, tgt_h)
            log.info(f"Video filter: {vf}")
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

        log.info("-" * 40)
        log.info("video_convert_aspect_ratio COMPLETE")
        log.info(f"  output      : {output_path}")
        log.info(f"  size        : {out_mb:.2f} MB")
        log.info(f"  dimensions  : {src_w}x{src_h} -> {tgt_w}x{tgt_h}")
        log.info(f"  platform    : {platform_desc}")
        log.info(f"  fill mode   : {fill_mode}")
        log.info(f"  duration    : {out_dur:.2f}s")
        log.info("=" * 50)

        return success({
            "output_path": output_path,
            "original_dimensions": f"{src_w}x{src_h}",
            "output_dimensions": f"{tgt_w}x{tgt_h}",
            "platform": platform,
            "platform_description": platform_desc,
            "fill_mode": fill_mode,
            "duration_sec": round(out_dur, 2),
            "message": f"Converted {src_w}x{src_h} -> {tgt_w}x{tgt_h} ({platform_desc}) using {fill_mode}"
        })

    except FileNotFoundError as e:
        log.error(f"FileNotFoundError: {e}")
        return error(f"File not found: {e}")
    except ValueError as e:
        log.error(f"ValueError: {e}")
        return error(str(e))
    except RuntimeError as e:
        log.error(f"RuntimeError: {e}")
        return error(str(e))
    except Exception as e:
        log.exception(f"Unexpected error: {e}")
        return error(f"Unexpected error: {type(e).__name__}: {e}")


import os