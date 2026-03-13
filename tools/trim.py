"""
Tool: video_trim_clip
Trim a video to a time range using stream copy (no re-encode, near instant).
"""

from pathlib import Path
from typing import Optional

from mcp.server.fastmcp import Context

from core import log, run_ffmpeg, get_duration, validate_file, success, error
from config.settings import SUPPORTED_VIDEO_EXTS


async def video_trim_clip(
    video_path: str,
    output_path: str,
    start_time: str = "0",
    end_time: Optional[str] = None,
    ctx: Context = None
) -> str:
    """Trim a video to a specific time range. Fast — no re-encoding (stream copy).

    Time format supports:
    - Seconds as number: "30", "90.5"
    - MM:SS format: "1:30" (1 min 30 sec)
    - HH:MM:SS format: "0:01:30"

    Examples:
    - Cut from 1 min to 1 min 30 sec → start_time="1:00", end_time="1:30"
    - Cut first 30 seconds → start_time="0", end_time="30"
    - Cut from 45 sec to end → start_time="45", end_time=None

    Args:
        video_path: Absolute path to input video file
        output_path: Absolute path for trimmed output file
        start_time: Start of trim (default: "0" = beginning)
        end_time: End of trim (default: None = end of video)

    Returns:
        str: JSON with output_path, original_duration, trimmed_duration
    """
    try:
        log.info(f"▶ video_trim_clip | video={video_path} | start={start_time} | end={end_time}")
        if ctx: await ctx.report_progress(0.1, "Validating file...")

        validate_file(video_path, SUPPORTED_VIDEO_EXTS)
        original_dur = get_duration(video_path)

        cmd = ["-i", video_path, "-ss", str(start_time)]
        if end_time is not None:
            cmd += ["-to", str(end_time)]
        cmd += ["-c", "copy", "-avoid_negative_ts", "make_zero", output_path]

        if ctx: await ctx.report_progress(0.5, "Trimming...")
        run_ffmpeg(cmd)

        trimmed_dur = get_duration(output_path)
        if ctx: await ctx.report_progress(1.0, "Done!")
        log.info(f"✅ Trimmed → {output_path} ({trimmed_dur:.2f}s)")

        return success({
            "output_path": output_path,
            "original_duration_sec": round(original_dur, 2),
            "trimmed_duration_sec": round(trimmed_dur, 2),
            "start_time": start_time,
            "end_time": end_time or "end of video",
            "message": f"✅ Trimmed '{Path(video_path).name}' → {trimmed_dur:.1f}s clip"
        })

    except FileNotFoundError as e:
        return error(f"File not found: {e}")
    except RuntimeError as e:
        return error(str(e))
    except Exception as e:
        return error(f"Unexpected error: {type(e).__name__}: {e}")
