"""
Tool: video_add_lower_third
Add an animated lower-third overlay (name + title) to a video.
Classic YouTube/broadcast style — slides in from left, holds, slides out.
Pure FFmpeg drawtext — no external fonts required beyond what's on the system.
"""

import os
from pathlib import Path
from typing import Optional

from mcp.server.fastmcp import Context

from core import log, run_ffmpeg, get_duration, cpu_threads, validate_file, success, error
from config.settings import SUPPORTED_VIDEO_EXTS


ANIMATIONS = {
    "slidein":   "Slides in from the left, holds, then slides out to the left",
    "fadein":    "Fades in from transparent, holds, then fades out",
    "pop":       "Instantly appears, holds, then instantly disappears",
}

POSITIONS = {
    "lower_left":   "Bottom-left (classic broadcast lower third)",
    "lower_center": "Bottom-center",
    "lower_right":  "Bottom-right",
    "upper_left":   "Top-left",
}


def _escape(text: str) -> str:
    """Escape special characters for FFmpeg drawtext filter."""
    return text.replace("'", "\\'").replace(":", "\\:").replace("\\", "\\\\")


def _x_expr(position: str, text_w_approx: int) -> str:
    """Return x expression for drawtext based on position."""
    if "left" in position:
        return "w*0.04"
    elif "right" in position:
        return f"w-text_w-w*0.04"
    else:
        return "(w-text_w)/2"


def _y_name(position: str) -> str:
    if "lower" in position:
        return "h*0.80"
    return "h*0.06"


def _y_title(position: str) -> str:
    if "lower" in position:
        return "h*0.87"
    return "h*0.13"


async def video_add_lower_third(
    video_path: str,
    output_path: str,
    name: str,
    title: str = "",
    start_time: float = 1.0,
    duration: float = 4.0,
    animation: str = "slidein",
    position: str = "lower_left",
    name_font_size: int = 36,
    title_font_size: int = 24,
    name_color: str = "white",
    title_color: str = "yellow",
    box_color: str = "black@0.55",
    ctx: Context = None
) -> str:
    """Add an animated lower-third name/title overlay to a video.

    Animations:
    - slidein : Slides in from left, holds, slides out (default)
    - fadein  : Fades in, holds, fades out
    - pop     : Instantly appears and disappears

    Positions:
    - lower_left   : Bottom-left — classic broadcast style (default)
    - lower_center : Bottom-center
    - lower_right  : Bottom-right
    - upper_left   : Top-left

    Args:
        video_path: Absolute path to input video
        output_path: Absolute path for output video
        name: Main text — person's name or headline (required)
        title: Subtitle text — job title, location etc. (optional)
        start_time: When the lower third appears in seconds (default: 1.0)
        duration: How long it stays visible in seconds (default: 4.0)
        animation: slidein | fadein | pop (default: slidein)
        position: lower_left | lower_center | lower_right | upper_left (default: lower_left)
        name_font_size: Font size for name text (default: 36)
        title_font_size: Font size for title text (default: 24)
        name_color: Color for name text (default: white)
        title_color: Color for title text (default: yellow)
        box_color: Background box color with alpha e.g. black@0.55 (default: black@0.55)

    Returns:
        str: JSON with output_path, name, title, start_time, duration
    """
    try:
        log.info("=" * 50)
        log.info("video_add_lower_third START")
        log.info(f"  video     : {video_path}")
        log.info(f"  output    : {output_path}")
        log.info(f"  name      : {name!r}")
        log.info(f"  title     : {title!r}")
        log.info(f"  start     : {start_time}s  duration: {duration}s")
        log.info(f"  animation : {animation}  position: {position}")

        if ctx: await ctx.report_progress(0.05, "Validating...")
        validate_file(video_path, SUPPORTED_VIDEO_EXTS)

        if not name.strip():
            return error("name cannot be empty.")

        animation = animation.lower()
        if animation not in ANIMATIONS:
            return error(f"Unknown animation '{animation}'. Choose from: {list(ANIMATIONS.keys())}")

        position = position.lower()
        if position not in POSITIONS:
            return error(f"Unknown position '{position}'. Choose from: {list(POSITIONS.keys())}")

        video_dur = get_duration(video_path)
        end_time  = start_time + duration
        if end_time > video_dur:
            log.warning(f"end_time {end_time:.1f}s exceeds video duration {video_dur:.1f}s — clamping")
            end_time = video_dur - 0.1
            duration = end_time - start_time

        log.info(f"Lower third visible: {start_time:.2f}s -> {end_time:.2f}s")

        # Build position expressions
        x_expr   = _x_expr(position, len(name) * name_font_size // 2)
        y_name   = _y_name(position)
        y_title  = _y_title(position)
        name_esc  = _escape(name)
        title_esc = _escape(title) if title else None

        threads = cpu_threads()
        anim_dur = min(0.4, duration / 4)  # slide/fade animation is 0.4s or 1/4 of duration

        # Build alpha (visibility) expression per animation
        if animation == "pop":
            alpha_expr = f"if(between(t,{start_time},{end_time}),1,0)"
        elif animation == "fadein":
            alpha_expr = (
                f"if(lt(t,{start_time}),0,"
                f"if(lt(t,{start_time+anim_dur:.3f}),(t-{start_time})/{anim_dur:.3f},"
                f"if(lt(t,{end_time-anim_dur:.3f}),1,"
                f"if(lt(t,{end_time}),({end_time}-t)/{anim_dur:.3f},0))))"
            )
        else:  # slidein — handled via x offset, alpha is binary
            alpha_expr = f"if(between(t,{start_time},{end_time}),1,0)"

        # Build x expression for slide animation
        if animation == "slidein":
            slide_in_end  = start_time + anim_dur
            slide_out_start = end_time - anim_dur
            # Slides in from left off-screen, then slides back out
            x_slide = (
                f"if(lt(t,{start_time}),-w,"
                f"if(lt(t,{slide_in_end:.3f}),(-w+(({x_expr})+w)*(t-{start_time:.3f})/{anim_dur:.3f}),"
                f"if(lt(t,{slide_out_start:.3f}),{x_expr},"
                f"if(lt(t,{end_time:.3f}),(({x_expr})*(1-(t-{slide_out_start:.3f})/{anim_dur:.3f})-w*(t-{slide_out_start:.3f})/{anim_dur:.3f}),-w))))"
            )
            x_final = x_slide
        else:
            x_final = x_expr

        # Build drawtext filter for name
        name_filter = (
            f"drawtext=text='{name_esc}'"
            f":fontsize={name_font_size}"
            f":fontcolor={name_color}"
            f":x={x_final}"
            f":y={y_name}"
            f":box=1:boxcolor={box_color}:boxborderw=10"
            f":alpha='{alpha_expr}'"
        )
        log.info(f"Name filter built")
        log.debug(f"  {name_filter}")

        filters = [name_filter]

        # Add title line if provided
        if title_esc:
            title_filter = (
                f"drawtext=text='{title_esc}'"
                f":fontsize={title_font_size}"
                f":fontcolor={title_color}"
                f":x={x_final}"
                f":y={y_title}"
                f":box=1:boxcolor={box_color}:boxborderw=8"
                f":alpha='{alpha_expr}'"
            )
            filters.append(title_filter)
            log.info(f"Title filter built")
            log.debug(f"  {title_filter}")

        vf = ",".join(filters)

        if ctx: await ctx.report_progress(0.25, f"Rendering lower third ({animation})...")
        log.info("Running FFmpeg")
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

        log.info("video_add_lower_third COMPLETE")
        log.info(f"  output   : {output_path} ({out_mb:.2f} MB)")
        log.info(f"  name     : {name!r}  title: {title!r}")
        log.info(f"  timing   : {start_time:.1f}s -> {end_time:.1f}s  animation: {animation}")
        log.info("=" * 50)

        return success({
            "output_path": output_path,
            "name": name,
            "title": title,
            "animation": animation,
            "position": position,
            "start_time_sec": start_time,
            "end_time_sec": round(end_time, 2),
            "duration_sec": round(out_dur, 2),
            "message": f"Lower third '{name}' added at {start_time:.1f}s-{end_time:.1f}s with '{animation}' animation"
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
