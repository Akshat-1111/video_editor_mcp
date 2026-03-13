"""
Tool: video_merge_clips
Merge 2+ video clips with optional xfade transitions.
Runs synchronously — blocks until complete, then returns result.
"""

import os
import tempfile
from pathlib import Path
from typing import List

from mcp.server.fastmcp import Context

from core import log, run_ffmpeg, get_duration, cpu_threads, validate_file, success, error
from config.settings import SUPPORTED_VIDEO_EXTS, TRANSITION_TYPES


async def video_merge_clips(
    clips: List[str],
    output_path: str,
    transition: str = "fade",
    transition_duration: float = 1.0,
    ctx: Context = None
) -> str:
    """Merge multiple video clips with optional transitions.

    Transitions: fade, crossfade, fadeblack, fadewhite, dissolve,
    wipeleft, wiperight, wipeup, wipedown, slideleft, slideright,
    slideup, slidedown, smoothleft, smoothright, circlecrop,
    circleopen, circleclose, radial, zoomin, pixelize, squeezev,
    squeezeh, hblur, fadegrays, diagtl, diagtr, diagbl, diagbr, none.

    Args:
        clips: Ordered list of absolute video file paths (min 2)
        output_path: Absolute path for the output video file
        transition: Transition type (default: fade)
        transition_duration: Duration in seconds 0.5-3.0 (default: 1.0)

    Returns:
        str: JSON with output_path, clip_count, transition, total_duration
    """
    try:
        log.info("=" * 50)
        log.info("video_merge_clips START")
        log.info(f"  clips      : {len(clips)}")
        log.info(f"  transition : {transition}")
        log.info(f"  td         : {transition_duration}s")
        log.info(f"  output     : {output_path}")

        if len(clips) < 2:
            return error("Need at least 2 clips to merge.")

        transition = transition.lower()
        if transition not in TRANSITION_TYPES:
            return error(f"Unknown transition '{transition}'. Choose from: {list(TRANSITION_TYPES.keys())}")

        if ctx: await ctx.report_progress(0.05, "Validating clips...")
        validated = []
        for clip in clips:
            validated.append(str(validate_file(clip, SUPPORTED_VIDEO_EXTS)))
        log.info(f"All {len(validated)} clips validated")

        transition_filter = TRANSITION_TYPES[transition]
        threads = cpu_threads()

        with tempfile.TemporaryDirectory() as tmpdir:

            if transition_filter is None:
                if ctx: await ctx.report_progress(0.30, "Concatenating clips (stream copy)...")
                log.info("No transition — stream copy concat")
                list_file = os.path.join(tmpdir, "list.txt")
                with open(list_file, "w") as f:
                    for c in validated:
                        f.write(f"file '{c}'\n")
                run_ffmpeg(["-f", "concat", "-safe", "0", "-i", list_file, "-c", "copy", output_path])

            else:
                norm_clips = []
                for i, clip in enumerate(validated):
                    pct = 0.10 + 0.45 * (i / len(validated))
                    if ctx: await ctx.report_progress(pct, f"Normalizing clip {i+1}/{len(validated)}...")
                    norm_path = os.path.join(tmpdir, f"norm_{i}.mp4")
                    log.info(f"Normalizing clip {i+1}/{len(validated)}: {Path(clip).name}")
                    run_ffmpeg([
                        "-i", clip,
                        "-vf", "fps=30,setpts=PTS-STARTPTS",
                        "-af", "aresample=44100,asetpts=PTS-STARTPTS",
                        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "26",
                        "-c:a", "aac", "-ar", "44100", "-ac", "2",
                        "-video_track_timescale", "15360",
                        "-threads", threads, norm_path
                    ])
                    norm_clips.append(norm_path)

                norm_durations = [get_duration(n) for n in norm_clips]
                log.info(f"Normalized durations: {[round(d,2) for d in norm_durations]}")

                if ctx: await ctx.report_progress(0.60, "Applying transitions...")
                norm_inputs = []
                for n in norm_clips:
                    norm_inputs += ["-i", n]

                td = transition_duration
                filter_parts = []
                offset = norm_durations[0] - td
                for i in range(1, len(norm_clips)):
                    in_v  = f"[xv{i-1}]" if i > 1 else "[0:v]"
                    in_a  = f"[xa{i-1}]" if i > 1 else "[0:a]"
                    out_v = "[vout]" if i == len(norm_clips) - 1 else f"[xv{i}]"
                    out_a = "[aout]" if i == len(norm_clips) - 1 else f"[xa{i}]"
                    filter_parts.append(f"{in_v}[{i}:v]xfade=transition={transition_filter}:duration={td}:offset={offset}{out_v}")
                    filter_parts.append(f"{in_a}[{i}:a]acrossfade=d={td}{out_a}")
                    if i < len(norm_clips) - 1:
                        offset += norm_durations[i] - td

                full_filter = ";".join(filter_parts)
                log.info(f"xfade filtergraph: {full_filter}")

                if ctx: await ctx.report_progress(0.75, "Rendering final output (this takes a while on slow CPUs)...")
                run_ffmpeg(norm_inputs + [
                    "-filter_complex", full_filter,
                    "-map", "[vout]", "-map", "[aout]",
                    "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
                    "-threads", threads,
                    "-c:a", "aac", "-ar", "44100",
                    output_path
                ])

        if ctx: await ctx.report_progress(1.0, "Done!")
        total_dur = get_duration(output_path)
        out_mb    = os.path.getsize(output_path) / 1024 / 1024

        log.info("video_merge_clips COMPLETE")
        log.info(f"  output   : {output_path} ({out_mb:.2f} MB, {total_dur:.2f}s)")
        log.info("=" * 50)

        return success({
            "output_path": output_path,
            "clip_count": len(validated),
            "transition_used": transition,
            "transition_duration_sec": transition_duration,
            "total_duration_sec": round(total_dur, 2),
            "message": f"Merged {len(validated)} clips with '{transition}' transition -> {Path(output_path).name}"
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