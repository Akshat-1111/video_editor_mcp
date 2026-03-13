"""
Tool: video_add_music
Mix background music into a video with volume control and fade-out.
"""

from pathlib import Path

from mcp.server.fastmcp import Context

from core import log, run_ffmpeg, get_duration, validate_file, success, error
from config.settings import SUPPORTED_VIDEO_EXTS, SUPPORTED_AUDIO_EXTS


async def video_add_music(
    video_path: str,
    music_path: str,
    output_path: str,
    music_volume: float = 0.8,
    original_audio_volume: float = 1.0,
    loop_music: bool = True,
    fade_out_music: bool = True,
    ctx: Context = None
) -> str:
    """Add background music to a video with volume control, looping, and fade-out.

    Args:
        video_path: Absolute path to input video file
        music_path: Absolute path to background music file (mp3, wav, aac, m4a)
        output_path: Absolute path for the output video file
        music_volume: Music loudness 0.0–1.0. Recommended 0.2–0.4 for background (default: 0.3)
        original_audio_volume: Original audio loudness 0.0–1.0 (default: 1.0)
        loop_music: Loop music if shorter than video (default: True)
        fade_out_music: Fade music out in last 3 seconds (default: True)

    Returns:
        str: JSON with output_path, duration, audio_settings
    """
    try:
        log.info(f"▶ video_add_music | video={video_path} | music={music_path} | vol={music_volume}")
        if ctx: await ctx.report_progress(0.1, "Validating files...")

        validate_file(video_path, SUPPORTED_VIDEO_EXTS)
        validate_file(music_path, SUPPORTED_AUDIO_EXTS)

        video_dur = get_duration(video_path)
        if video_dur == 0:
            return error("Could not read video duration. File may be corrupt.")

        if ctx: await ctx.report_progress(0.3, "Building audio filter...")

        fade_dur   = 3.0
        fade_start = max(0, video_dur - fade_dur)

        music_input_flags = ["-stream_loop", "-1", "-i", music_path] if loop_music else ["-i", music_path]

        music_filter = f"[1:a]volume={music_volume}"
        if fade_out_music:
            music_filter += f",afade=t=out:st={fade_start}:d={fade_dur}"
        music_filter += "[music];"

        full_filter = (
            music_filter
            + f"[0:a]volume={original_audio_volume}[orig];"
            + "[orig][music]amix=inputs=2:duration=first:dropout_transition=2[aout]"
        )

        if ctx: await ctx.report_progress(0.5, "Mixing audio and rendering...")
        log.info(f"Audio filter:\n  {full_filter}")

        run_ffmpeg([
            "-i", video_path,
            *music_input_flags,
            "-filter_complex", full_filter,
            "-map", "0:v",
            "-map", "[aout]",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            output_path
        ])

        if ctx: await ctx.report_progress(1.0, "Done!")
        out_dur = get_duration(output_path)
        log.info(f"✅ Music added → {output_path}")

        return success({
            "output_path": output_path,
            "video_duration_sec": round(video_dur, 2),
            "output_duration_sec": round(out_dur, 2),
            "music_volume": music_volume,
            "original_audio_volume": original_audio_volume,
            "music_looped": loop_music,
            "fade_out_applied": fade_out_music,
            "message": f"✅ Music added to '{Path(output_path).name}'"
        })

    except FileNotFoundError as e:
        return error(f"File not found: {e}")
    except ValueError as e:
        return error(str(e))
    except RuntimeError as e:
        return error(str(e))
    except Exception as e:
        return error(f"Unexpected error: {type(e).__name__}: {e}")
