"""
Tool: video_add_animated_text
Overlay animated text on a video using FFmpeg drawtext filter.
No full re-encode of video stream — only video filter chain is touched.
"""

from pathlib import Path

from mcp.server.fastmcp import Context

from core import log, run_ffmpeg, get_duration, cpu_threads, validate_file, success, error
from config.settings import SUPPORTED_VIDEO_EXTS, TEXT_POSITIONS


def _esc(s: str) -> str:
    """Escape text for FFmpeg drawtext filter."""
    return s.replace('\\', '\\\\').replace("'", "\\'").replace(':', '\\:')


async def video_add_animated_text(
    video_path: str,
    output_path: str,
    text: str,
    animation: str = "fadein",
    position: str = "bottom",
    start_time: float = 0.0,
    duration: float = 3.0,
    font_size: int = 48,
    font_color: str = "white",
    box_color: str = "black@0.5",
    ctx: Context = None
) -> str:
    """Add animated text overlay to a video.

    Animation styles:
    - fadein     : Text fades in smoothly
    - fadeout    : Text fades out smoothly
    - fadeinout  : Text fades in then out
    - slidein    : Text slides in from the left
    - typewriter : Letters appear one by one

    Position options: top, center, bottom, topleft, topright, bottomleft, bottomright

    Args:
        video_path: Absolute path to input video
        output_path: Absolute path for output video
        text: Text to display
        animation: fadein | fadeout | fadeinout | slidein | typewriter (default: fadein)
        position: top | center | bottom | topleft | topright | bottomleft | bottomright (default: bottom)
        start_time: When text appears in seconds (default: 0.0)
        duration: How long text is visible in seconds (default: 3.0)
        font_size: Font size in pixels (default: 48)
        font_color: Text color e.g. white, yellow, #FF0000 (default: white)
        box_color: Background box with opacity e.g. black@0.5 (default: black@0.5)

    Returns:
        str: JSON with output_path and applied settings
    """
    try:
        log.info(f"▶ video_add_animated_text | text={text!r} | anim={animation} | pos={position}")
        if ctx: await ctx.report_progress(0.1, "Validating...")

        validate_file(video_path, SUPPORTED_VIDEO_EXTS)

        VALID_ANIMS = ("fadein", "fadeout", "fadeinout", "slidein", "typewriter")
        anim = animation.lower()
        if anim not in VALID_ANIMS:
            return error(f"Unknown animation '{animation}'. Choose from: {VALID_ANIMS}")

        if position not in TEXT_POSITIONS:
            return error(f"Unknown position '{position}'. Choose from: {list(TEXT_POSITIONS.keys())}")

        video_dur = get_duration(video_path)
        end_t     = min(start_time + duration, video_dur)
        x_expr, y_expr = TEXT_POSITIONS[position]

        fade  = 0.5
        t_in  = f"(t-{start_time})"
        t_out = f"({end_t}-t)"
        safe  = _esc(text)
        threads = cpu_threads()

        # ── Build vf filter string per animation ─────────────────────────
        if anim == "typewriter":
            # Stack one drawtext per character, each enabled only during its window
            chars     = list(text)
            n         = len(chars)
            char_dur  = duration / max(n, 1)
            parts     = []
            cumulative = ""
            for idx, ch in enumerate(chars):
                cumulative += ch
                t_show = round(start_time + idx * char_dur, 3)
                t_hide = round(start_time + (idx + 1) * char_dur, 3) if idx < n - 1 else end_t
                esc_cum = _esc(cumulative)
                parts.append(
                    f"drawtext=text='{esc_cum}'"
                    f":fontsize={font_size}:fontcolor={font_color}"
                    f":box=1:boxcolor={box_color}:boxborderw=10"
                    f":x={x_expr}:y={y_expr}"
                    f":enable='between(t\\,{t_show}\\,{t_hide})'"
                )
            vf_filter = ",".join(parts)
            log.info(f"Typewriter: {n} chars, {char_dur:.3f}s each")

        elif anim == "slidein":
            sp      = f"min({t_in}/0.5,1)"
            x_slide = f"if(lt(t,{start_time}),-text_w,({x_expr})*{sp}+(-text_w)*(1-{sp}))"
            alpha   = f"if(between(t,{start_time},{end_t}),1,0)"
            vf_filter = (
                f"drawtext=text='{safe}'"
                f":fontsize={font_size}:fontcolor={font_color}"
                f":box=1:boxcolor={box_color}:boxborderw=10"
                f":x={x_slide}:y={y_expr}"
                f":alpha='{alpha}'"
            )

        else:
            ALPHA = {
                "fadein":    f"if(between(t,{start_time},{end_t}),min({t_in}/{fade},1),0)",
                "fadeout":   f"if(between(t,{start_time},{end_t}),min({t_out}/{fade},1),0)",
                "fadeinout": f"if(between(t,{start_time},{end_t}),min(min({t_in},{t_out})/{fade},1),0)",
            }
            vf_filter = (
                f"drawtext=text='{safe}'"
                f":fontsize={font_size}:fontcolor={font_color}"
                f":box=1:boxcolor={box_color}:boxborderw=10"
                f":x={x_expr}:y={y_expr}"
                f":alpha='{ALPHA[anim]}'"
            )

        log.info(f"vf filter:\n  {vf_filter}")
        if ctx: await ctx.report_progress(0.4, "Rendering text overlay...")

        run_ffmpeg([
            "-i", video_path,
            "-vf", vf_filter,
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
            "-threads", threads,
            "-c:a", "copy",           # audio untouched — faster
            output_path
        ])

        if ctx: await ctx.report_progress(1.0, "Done!")
        log.info(f"✅ Animated text done → {output_path}")

        return success({
            "output_path": output_path,
            "text": text,
            "animation": animation,
            "position": position,
            "appears_at_sec": start_time,
            "disappears_at_sec": end_t,
            "message": f"✅ '{animation}' text added to '{Path(output_path).name}'"
        })

    except FileNotFoundError as e:
        return error(f"File not found: {e}")
    except RuntimeError as e:
        return error(str(e))
    except Exception as e:
        return error(f"Unexpected error: {type(e).__name__}: {e}")
