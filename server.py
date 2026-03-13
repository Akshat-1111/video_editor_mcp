"""
Video Editor MCP Server
Entry point — registers all tools and starts the MCP server.
Stack: Python + FFmpeg + FastMCP (stdio transport for Claude Desktop)
All tools run synchronously and block until complete.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from mcp.server.fastmcp import FastMCP, Context
from typing import List, Optional

from core import log
from tools import (
    video_merge_clips,
    video_add_music,
    video_add_smart_music,
    video_trim_clip,
    video_add_animated_text,
    video_add_subtitles,
    video_remove_silence,
    video_convert_aspect_ratio,
    video_change_speed,
    video_extract_thumbnail,
    video_color_grade,
    video_add_lower_third,
    video_remove_noise,
    video_stabilize,
    video_add_voiceover,
)

mcp = FastMCP("video_editor_mcp")
log.info("FastMCP server initialized")


# ── Phase 1 — Core ────────────────────────────────────────────────────────────

@mcp.tool(name="video_trim_clip",
    annotations={"title": "Trim a Video Clip", "readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
async def _trim(video_path: str, output_path: str, start_time: str = "0", end_time: Optional[str] = None, ctx: Context = None) -> str:
    return await video_trim_clip(video_path, output_path, start_time, end_time, ctx)


@mcp.tool(name="video_merge_clips",
    annotations={"title": "Merge Video Clips with Transitions", "readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
async def _merge(clips: List[str], output_path: str, transition: str = "fade", transition_duration: float = 1.0, ctx: Context = None) -> str:
    return await video_merge_clips(clips, output_path, transition, transition_duration, ctx)


@mcp.tool(name="video_add_music",
    annotations={"title": "Add Background Music to Video", "readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
async def _music(video_path: str, music_path: str, output_path: str, music_volume: float = 0.3, original_audio_volume: float = 1.0, loop_music: bool = True, fade_out_music: bool = True, ctx: Context = None) -> str:
    return await video_add_music(video_path, music_path, output_path, music_volume, original_audio_volume, loop_music, fade_out_music, ctx)


@mcp.tool(name="video_add_smart_music",
    annotations={"title": "Add Smart Music (Auto-selects Best Part of Song)", "readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
async def _smart_music(video_path: str, music_path: str, output_path: str, strategy: str = "auto", music_volume: float = 0.4, original_audio_volume: float = 1.0, fade_duration: float = 2.0, ctx: Context = None) -> str:
    return await video_add_smart_music(video_path, music_path, output_path, strategy, music_volume, original_audio_volume, fade_duration, ctx)


# ── Phase 2 — Text ────────────────────────────────────────────────────────────

@mcp.tool(name="video_add_animated_text",
    annotations={"title": "Add Animated Text Overlay to Video", "readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
async def _text(video_path: str, output_path: str, text: str, animation: str = "fadein", position: str = "bottom", start_time: float = 0.0, duration: float = 3.0, font_size: int = 48, font_color: str = "white", box_color: str = "black@0.5", ctx: Context = None) -> str:
    return await video_add_animated_text(video_path, output_path, text, animation, position, start_time, duration, font_size, font_color, box_color, ctx)


@mcp.tool(name="video_add_lower_third",
    annotations={"title": "Add Lower Third Name/Title Overlay", "readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
async def _lower(video_path: str, output_path: str, name: str, title: str = "", start_time: float = 1.0, duration: float = 4.0, animation: str = "slidein", position: str = "lower_left", name_font_size: int = 36, title_font_size: int = 24, name_color: str = "white", title_color: str = "yellow", box_color: str = "black@0.55", ctx: Context = None) -> str:
    return await video_add_lower_third(video_path, output_path, name, title, start_time, duration, animation, position, name_font_size, title_font_size, name_color, title_color, box_color, ctx)


# ── Phase 3 — AI ──────────────────────────────────────────────────────────────

@mcp.tool(name="video_add_subtitles",
    annotations={"title": "Auto Subtitles via Whisper", "readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
async def _subtitles(video_path: str, output_path: str, language: Optional[str] = None, style: str = "classic", max_words_per_line: int = 7, export_srt: bool = True, ctx: Context = None) -> str:
    return await video_add_subtitles(video_path, output_path, language, style, max_words_per_line, export_srt, ctx)


@mcp.tool(name="video_remove_silence",
    annotations={"title": "Remove Silence and Filler Words", "readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
async def _silence(video_path: str, output_path: str, noise_floor: float = -35.0, min_silence_duration: float = 0.5, padding: float = 0.1, remove_fillers: bool = False, ctx: Context = None) -> str:
    return await video_remove_silence(video_path, output_path, noise_floor, min_silence_duration, padding, remove_fillers, ctx)


# ── Phase 4 — Extras ──────────────────────────────────────────────────────────

@mcp.tool(name="video_convert_aspect_ratio",
    annotations={"title": "Convert Aspect Ratio for Social Media", "readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
async def _aspect(video_path: str, output_path: str, platform: str = "reels", fill_mode: str = "crop", ctx: Context = None) -> str:
    return await video_convert_aspect_ratio(video_path, output_path, platform, fill_mode, ctx)


@mcp.tool(name="video_change_speed",
    annotations={"title": "Change Video Speed (Slow-mo / Fast Forward)", "readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
async def _speed(video_path: str, output_path: str, speed: float = 2.0, keep_audio: bool = True, ctx: Context = None) -> str:
    return await video_change_speed(video_path, output_path, speed, keep_audio, ctx)


@mcp.tool(name="video_extract_thumbnail",
    annotations={"title": "Extract Thumbnail / Cover Image from Video", "readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
async def _thumbnail(video_path: str, output_path: str, timestamp: Optional[str] = None, method: str = "middle", width: int = 1280, height: int = 720, ctx: Context = None) -> str:
    return await video_extract_thumbnail(video_path, output_path, timestamp, method, width, height, ctx)


@mcp.tool(name="video_color_grade",
    annotations={"title": "Color Grade Video (Cinematic / Warm / Cool / Vintage etc.)", "readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
async def _grade(video_path: str, output_path: str, preset: str = "cinematic", brightness: float = 0.0, contrast: float = 1.0, saturation: float = 1.0, gamma: float = 1.0, ctx: Context = None) -> str:
    return await video_color_grade(video_path, output_path, preset, brightness, contrast, saturation, gamma, ctx)


@mcp.tool(name="video_remove_noise",
    annotations={"title": "Remove Video Noise / Grain", "readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
async def _denoise(video_path: str, output_path: str, mode: str = "fast", strength: str = "medium", ctx: Context = None) -> str:
    return await video_remove_noise(video_path, output_path, mode, strength, ctx)


@mcp.tool(name="video_stabilize",
    annotations={"title": "Stabilize Shaky Video (2-pass vidstab)", "readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
async def _stabilize(video_path: str, output_path: str, strength: str = "medium", ctx: Context = None) -> str:
    return await video_stabilize(video_path, output_path, strength, ctx)


@mcp.tool(name="video_add_voiceover",
    annotations={"title": "Add Text-to-Speech Voiceover to Video", "readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
async def _voiceover(video_path: str, output_path: str, text: str, engine: str = "edge", voice: str = "en_male", speed: float = 1.0, start_time: float = 0.0, voiceover_volume: float = 1.0, original_audio_volume: float = 0.3, ctx: Context = None) -> str:
    return await video_add_voiceover(video_path, output_path, text, engine, voice, speed, start_time, voiceover_volume, original_audio_volume, ctx)


if __name__ == "__main__":
    mcp.run()