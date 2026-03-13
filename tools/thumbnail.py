"""
Tool: video_extract_thumbnail
Extract a thumbnail / cover image from a video.
Supports: specific timestamp, middle of video, or sharpness-scored best frame.
"""

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

from mcp.server.fastmcp import Context

from core import log, run_ffmpeg, get_duration, cpu_threads, validate_file, success, error
from config.settings import SUPPORTED_VIDEO_EXTS


def _score_frame_sharpness(frame_path: str) -> float:
    """
    Score a frame's sharpness using FFmpeg's Laplacian variance.
    Higher score = sharper frame = better thumbnail candidate.
    """
    result = subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner",
            "-i", frame_path,
            "-vf", "signalstats",
            "-f", "null", "-"
        ],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    # Parse YDIF from signalstats as proxy for sharpness
    import re
    matches = re.findall(r"YDIF mean:([0-9.]+)", result.stderr)
    score = float(matches[0]) if matches else 0.0
    log.debug(f"Frame sharpness score: {score:.2f} | {Path(frame_path).name}")
    return score


async def video_extract_thumbnail(
    video_path: str,
    output_path: str,
    timestamp: Optional[str] = None,
    method: str = "middle",
    width: int = 1280,
    height: int = 720,
    ctx: Context = None
) -> str:
    """Extract a thumbnail / cover image from a video.

    Methods:
    - middle    : Extract frame from the middle of the video (default, fast)
    - timestamp : Extract frame at a specific time e.g. '0:30' or '45.5'
    - best      : Sample 10 frames and pick the sharpest one (slower but smarter)

    Output formats supported: .jpg, .png, .webp (detected from output_path extension)

    Args:
        video_path: Absolute path to input video file
        output_path: Absolute path for output image (e.g. D:\\thumb.jpg)
        timestamp: Time to extract frame from e.g. '0:30', '45', '1:30:00' (used when method=timestamp)
        method: middle | timestamp | best (default: middle)
        width: Output image width in pixels (default: 1280)
        height: Output image height in pixels (default: 720)

    Returns:
        str: JSON with output_path, timestamp_used, method, dimensions
    """
    try:
        log.info("=" * 50)
        log.info("video_extract_thumbnail START")
        log.info(f"  video     : {video_path}")
        log.info(f"  output    : {output_path}")
        log.info(f"  method    : {method}")
        log.info(f"  timestamp : {timestamp or 'N/A'}")
        log.info(f"  size      : {width}x{height}")

        SUPPORTED_IMG_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
        if ctx: await ctx.report_progress(0.05, "Validating...")
        validate_file(video_path, SUPPORTED_VIDEO_EXTS)

        out_ext = Path(output_path).suffix.lower()
        if out_ext not in SUPPORTED_IMG_EXTS:
            log.error(f"Unsupported image format: {out_ext}")
            return error(f"Output must be .jpg, .png or .webp. Got: {out_ext}")

        method = method.lower()
        if method not in ("middle", "timestamp", "best"):
            log.error(f"Unknown method: {method}")
            return error("method must be: middle, timestamp, or best")

        video_dur = get_duration(video_path)
        log.info(f"Video duration: {video_dur:.2f}s")

        scale_filter = f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:white"
        log.debug(f"Scale filter: {scale_filter}")

        # Determine extraction timestamp
        if method == "timestamp":
            if not timestamp:
                log.warning("method=timestamp but no timestamp given — falling back to middle")
                extract_at = video_dur / 2
            else:
                # Parse timestamp string to seconds
                parts = str(timestamp).split(":")
                try:
                    if len(parts) == 1:
                        extract_at = float(parts[0])
                    elif len(parts) == 2:
                        extract_at = int(parts[0]) * 60 + float(parts[1])
                    else:
                        extract_at = int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
                    extract_at = min(extract_at, video_dur - 0.1)
                    log.info(f"Timestamp parsed: {timestamp!r} -> {extract_at:.2f}s")
                except Exception as e:
                    log.error(f"Failed to parse timestamp {timestamp!r}: {e}")
                    return error(f"Could not parse timestamp '{timestamp}'. Use format: '30', '1:30', '0:01:30'")

        elif method == "best":
            log.info("Method: best — sampling 10 frames for sharpness scoring")
            if ctx: await ctx.report_progress(0.20, "Sampling frames for best thumbnail...")

            with tempfile.TemporaryDirectory() as tmpdir:
                # Sample 10 evenly spaced frames
                sample_times = [video_dur * i / 11 for i in range(1, 11)]
                log.info(f"Sample timestamps: {[f'{t:.1f}s' for t in sample_times]}")

                best_score = -1.0
                best_time  = video_dur / 2  # fallback

                for i, t in enumerate(sample_times):
                    frame_path = os.path.join(tmpdir, f"frame_{i:02d}.jpg")
                    run_ffmpeg([
                        "-ss", str(t),
                        "-i", video_path,
                        "-vframes", "1",
                        "-q:v", "2",
                        frame_path
                    ])
                    score = _score_frame_sharpness(frame_path)
                    log.debug(f"  Frame {i+1}/10 at {t:.1f}s — sharpness score: {score:.2f}")
                    if score > best_score:
                        best_score = score
                        best_time  = t

                extract_at = best_time
                log.info(f"Best frame: {best_time:.2f}s (sharpness score: {best_score:.2f})")

        else:  # middle
            extract_at = video_dur / 2
            log.info(f"Method: middle — extracting at {extract_at:.2f}s")

        # Extract the frame
        if ctx: await ctx.report_progress(0.70, f"Extracting frame at {extract_at:.1f}s...")
        log.info(f"Extracting frame at {extract_at:.2f}s -> {output_path}")

        run_ffmpeg([
            "-ss", str(extract_at),
            "-i", video_path,
            "-vframes", "1",
            "-vf", scale_filter,
            "-q:v", "2",          # highest JPEG quality
            output_path
        ])

        if ctx: await ctx.report_progress(1.0, "Done!")
        img_kb = os.path.getsize(output_path) / 1024

        log.info("-" * 40)
        log.info("video_extract_thumbnail COMPLETE")
        log.info(f"  output        : {output_path}")
        log.info(f"  size          : {img_kb:.1f} KB")
        log.info(f"  dimensions    : {width}x{height}")
        log.info(f"  timestamp_used: {extract_at:.2f}s")
        log.info(f"  method        : {method}")
        log.info("=" * 50)

        return success({
            "output_path": output_path,
            "timestamp_used_sec": round(extract_at, 2),
            "method": method,
            "dimensions": f"{width}x{height}",
            "file_size_kb": round(img_kb, 1),
            "message": f"Thumbnail extracted at {extract_at:.1f}s using '{method}' method -> {Path(output_path).name}"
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
