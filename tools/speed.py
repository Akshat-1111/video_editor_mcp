"""
Tool: video_change_speed
Change video playback speed — slow motion or fast forward.
Uses FFmpeg setpts (video) + atempo (audio) filters.
"""

from pathlib import Path

from mcp.server.fastmcp import Context

from core import log, run_ffmpeg, get_duration, cpu_threads, validate_file, success, error
from config.settings import SUPPORTED_VIDEO_EXTS


def _build_audio_tempo_filter(speed: float) -> str:
    """
    Build atempo filter chain for audio.
    atempo only accepts values between 0.5 and 2.0 — chain filters for extreme speeds.
    e.g. 4x = atempo=2.0,atempo=2.0
         0.25x = atempo=0.5,atempo=0.5
    """
    log.debug(f"Building atempo chain for speed={speed}")
    filters = []
    remaining = speed

    if speed > 1.0:
        while remaining > 2.0:
            filters.append("atempo=2.0")
            remaining /= 2.0
        filters.append(f"atempo={remaining:.4f}")
    else:
        while remaining < 0.5:
            filters.append("atempo=0.5")
            remaining *= 2.0
        filters.append(f"atempo={remaining:.4f}")

    chain = ",".join(filters)
    log.debug(f"atempo chain: {chain}")
    return chain


async def video_change_speed(
    video_path: str,
    output_path: str,
    speed: float = 2.0,
    keep_audio: bool = True,
    ctx: Context = None
) -> str:
    """Change video playback speed — slow motion or fast forward.

    Speed examples:
    - 0.25 → 4x slow motion
    - 0.5  → 2x slow motion
    - 1.0  → original speed (no change)
    - 1.5  → 1.5x fast forward
    - 2.0  → 2x fast forward
    - 4.0  → 4x fast forward (timelapse style)

    Args:
        video_path: Absolute path to input video file
        output_path: Absolute path for output video file
        speed: Playback speed multiplier 0.1–10.0 (default: 2.0)
        keep_audio: Keep and pitch-correct audio (default: True).
            Set False to drop audio — useful for silent timelapse

    Returns:
        str: JSON with output_path, speed, original_duration, output_duration
    """
    try:
        log.info("=" * 50)
        log.info("video_change_speed START")
        log.info(f"  video       : {video_path}")
        log.info(f"  output      : {output_path}")
        log.info(f"  speed       : {speed}x")
        log.info(f"  keep_audio  : {keep_audio}")

        if ctx: await ctx.report_progress(0.05, "Validating...")
        validate_file(video_path, SUPPORTED_VIDEO_EXTS)
        log.info("Input file validated")

        if not (0.1 <= speed <= 10.0):
            log.error(f"Speed {speed} out of range 0.1–10.0")
            return error(f"Speed must be between 0.1 and 10.0. Got: {speed}")

        if speed == 1.0:
            log.info("Speed is 1.0 — copying unchanged")
            if ctx: await ctx.report_progress(0.9, "Speed is 1.0, copying...")
            run_ffmpeg(["-i", video_path, "-c", "copy", output_path])
            original_dur = get_duration(video_path)
            return success({
                "output_path": output_path,
                "speed": speed,
                "original_duration_sec": round(original_dur, 2),
                "output_duration_sec": round(original_dur, 2),
                "message": "Speed is 1.0x — video copied unchanged"
            })

        original_dur = get_duration(video_path)
        expected_dur = original_dur / speed
        log.info(f"Original duration : {original_dur:.2f}s")
        log.info(f"Expected output   : {expected_dur:.2f}s at {speed}x")

        threads = cpu_threads()

        # setpts: PTS/speed makes video faster (less time per frame)
        # 1/speed because setpts multiplies presentation timestamps
        pts_factor = 1.0 / speed
        video_filter = f"setpts={pts_factor:.6f}*PTS"
        log.info(f"Video filter: {video_filter}")

        if ctx: await ctx.report_progress(0.30, f"Applying {speed}x speed...")

        if keep_audio:
            audio_filter = _build_audio_tempo_filter(speed)
            log.info(f"Audio filter: {audio_filter}")
            run_ffmpeg([
                "-i", video_path,
                "-vf", video_filter,
                "-af", audio_filter,
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
                "-threads", threads,
                "-c:a", "aac", "-ar", "44100",
                output_path
            ])
        else:
            log.info("Audio dropped (keep_audio=False)")
            run_ffmpeg([
                "-i", video_path,
                "-vf", video_filter,
                "-an",   # no audio
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
                "-threads", threads,
                output_path
            ])

        if ctx: await ctx.report_progress(1.0, "Done!")
        output_dur = get_duration(output_path)
        out_mb     = os.path.getsize(output_path) / 1024 / 1024

        log.info("-" * 40)
        log.info("video_change_speed COMPLETE")
        log.info(f"  output           : {output_path}")
        log.info(f"  size             : {out_mb:.2f} MB")
        log.info(f"  speed            : {speed}x")
        log.info(f"  original duration: {original_dur:.2f}s")
        log.info(f"  output duration  : {output_dur:.2f}s")
        log.info(f"  audio kept       : {keep_audio}")
        log.info("=" * 50)

        speed_label = f"{speed}x {'fast forward' if speed > 1 else 'slow motion'}"
        return success({
            "output_path": output_path,
            "speed": speed,
            "speed_label": speed_label,
            "original_duration_sec": round(original_dur, 2),
            "output_duration_sec": round(output_dur, 2),
            "audio_kept": keep_audio,
            "message": f"Speed changed to {speed_label} — {original_dur:.1f}s -> {output_dur:.1f}s"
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


import os