"""
Tool: video_add_subtitles
Transcribe speech with OpenAI Whisper and burn subtitles into the video.
Runs synchronously — blocks until complete, then returns result.
"""

import os
import tempfile
from pathlib import Path
from typing import Optional

from mcp.server.fastmcp import Context

from core import log, run_ffmpeg, get_duration, cpu_threads, validate_file, success, error
from config.settings import SUPPORTED_VIDEO_EXTS, WHISPER_MODEL


def _seconds_to_srt_time(seconds: float) -> str:
    ms = int((seconds % 1) * 1000)
    s  = int(seconds) % 60
    m  = int(seconds // 60) % 60
    h  = int(seconds // 3600)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _segments_to_srt(segments: list) -> str:
    log.debug(f"Building SRT from {len(segments)} segments")
    lines = []
    for i, seg in enumerate(segments, 1):
        start = _seconds_to_srt_time(seg["start"])
        end   = _seconds_to_srt_time(seg["end"])
        text  = seg["text"].strip()
        lines.append(f"{i}\n{start} --> {end}\n{text}\n")
        log.debug(f"  SRT [{i}] {start} --> {end} | {text!r}")
    srt = "\n".join(lines)
    log.info(f"SRT built: {len(lines)} entries, {len(srt)} chars")
    return srt


def _chunk_segments(segments: list, max_words: int = 7) -> list:
    log.info(f"Chunking {len(segments)} raw segments (max {max_words} words/line)")
    chunked = []
    split_count = 0
    for seg in segments:
        words = seg["text"].strip().split()
        if len(words) <= max_words:
            chunked.append(seg)
            continue
        total_dur     = seg["end"] - seg["start"]
        chunks        = [words[i:i+max_words] for i in range(0, len(words), max_words)]
        dur_per_chunk = total_dur / len(chunks)
        split_count  += 1
        for j, chunk in enumerate(chunks):
            chunked.append({
                "start": seg["start"] + j * dur_per_chunk,
                "end":   seg["start"] + (j + 1) * dur_per_chunk,
                "text":  " ".join(chunk)
            })
    log.info(f"Chunking done: {len(segments)} -> {len(chunked)} segments ({split_count} splits)")
    return chunked


SUBTITLE_STYLES = {
    "classic": {"fontsize": 32, "position": "bottom"},
    "bold":    {"fontsize": 40, "position": "bottom"},
    "minimal": {"fontsize": 28, "position": "bottom"},
    "top":     {"fontsize": 32, "position": "top"},
    "reels":   {"fontsize": 48, "position": "center"},
}
ALIGNMENT_MAP = {"bottom": 2, "top": 6, "center": 10}


async def video_add_subtitles(
    video_path: str,
    output_path: str,
    language: Optional[str] = None,
    style: str = "minimal",
    max_words_per_line: int = 7,
    export_srt: bool = True,
    ctx: Context = None
) -> str:
    """Auto-transcribe and burn subtitles using Whisper.

    Note: This may take several minutes on slow CPUs. Please wait.

    Styles: classic, bold, minimal, top, reels

    Args:
        video_path: Absolute path to input video
        output_path: Absolute path for output video
        language: Language code e.g. en, hi, es or None for auto-detect (default: None)
        style: classic | bold | minimal | top | reels (default: classic)
        max_words_per_line: Max words per subtitle line (default: 7)
        export_srt: Save .srt file alongside output (default: True)

    Returns:
        str: JSON with output_path, srt_path, segment_count, language_detected
    """
    try:
        log.info("=" * 50)
        log.info("video_add_subtitles START")
        log.info(f"  video  : {video_path}")
        log.info(f"  output : {output_path}")
        log.info(f"  lang   : {language or 'auto-detect'}")
        log.info(f"  style  : {style}")

        if ctx: await ctx.report_progress(0.05, "Validating...")
        validate_file(video_path, SUPPORTED_VIDEO_EXTS)

        if style not in SUBTITLE_STYLES:
            return error(f"Unknown style. Choose from: {list(SUBTITLE_STYLES.keys())}")

        try:
            import whisper
        except ImportError:
            return error("Whisper not installed. Run: pip install openai-whisper  then restart Claude Desktop.")

        # STEP 1: Extract audio
        if ctx: await ctx.report_progress(0.10, "Extracting audio...")
        log.info("STEP 1: Extracting audio")
        with tempfile.TemporaryDirectory() as tmpdir:
            audio_path = os.path.join(tmpdir, "audio.wav")
            run_ffmpeg(["-i", video_path, "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", audio_path])
            audio_mb = os.path.getsize(audio_path) / 1024 / 1024
            log.info(f"Audio extracted: {audio_mb:.2f} MB")

            # STEP 2: Load Whisper
            if ctx: await ctx.report_progress(0.20, f"Loading Whisper '{WHISPER_MODEL}' model...")
            log.info(f"STEP 2: Loading Whisper model: {WHISPER_MODEL}")
            model = whisper.load_model(WHISPER_MODEL)
            log.info("Whisper model loaded")

            # STEP 3: Transcribe
            if ctx: await ctx.report_progress(0.35, "Transcribing speech (this may take several minutes)...")
            log.info(f"STEP 3: Transcribing | lang={language or 'auto'}")
            opts = {"verbose": False}
            if language:
                opts["language"] = language
            result = model.transcribe(audio_path, **opts)

            detected_lang = result.get("language", "unknown")
            raw_segments  = result.get("segments", [])
            log.info(f"Transcribed: lang={detected_lang} | segments={len(raw_segments)}")

            if not raw_segments:
                return error("Whisper found no speech in the video. Check the audio track.")

            # STEP 4: Build SRT
            if ctx: await ctx.report_progress(0.60, "Building subtitle file...")
            log.info("STEP 4: Building SRT")
            segments    = _chunk_segments(raw_segments, max_words_per_line)
            srt_content = _segments_to_srt(segments)
            srt_path    = str(Path(output_path).with_suffix(".srt"))

            temp_srt = os.path.join(tmpdir, "subtitles.srt")
            with open(temp_srt, "w", encoding="utf-8") as f:
                f.write(srt_content)

            if export_srt:
                with open(srt_path, "w", encoding="utf-8") as f:
                    f.write(srt_content)
                log.info(f"SRT exported: {srt_path}")

            # STEP 5: Burn subtitles
            if ctx: await ctx.report_progress(0.70, "Burning subtitles into video...")
            log.info("STEP 5: Burning subtitles")
            st        = SUBTITLE_STYLES[style]
            threads   = cpu_threads()
            alignment = ALIGNMENT_MAP.get(st["position"], 2)

            srt_escaped = temp_srt.replace("\\", "/").replace(":", "\\:")
            force_style = (
                f"FontSize={st['fontsize']},"
                f"PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
                f"BackColour=&H99000000,Outline=2,Shadow=1,"
                f"Alignment={alignment},MarginV=30"
            )
            log.info(f"force_style: {force_style}")

            run_ffmpeg([
                "-i", video_path,
                "-vf", f"subtitles='{srt_escaped}':force_style='{force_style}'",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
                "-threads", threads, "-c:a", "copy",
                output_path
            ])

        if ctx: await ctx.report_progress(1.0, "Done!")
        video_dur = get_duration(output_path)
        out_mb    = os.path.getsize(output_path) / 1024 / 1024

        log.info("video_add_subtitles COMPLETE")
        log.info(f"  output : {output_path} ({out_mb:.2f} MB, {video_dur:.2f}s)")
        log.info(f"  lines  : {len(segments)} | lang: {detected_lang}")
        log.info("=" * 50)

        return success({
            "output_path": output_path,
            "srt_path": srt_path if export_srt else None,
            "language_detected": detected_lang,
            "segment_count": len(segments),
            "video_duration_sec": round(video_dur, 2),
            "whisper_model": WHISPER_MODEL,
            "style": style,
            "message": f"Subtitles added to '{Path(output_path).name}' — {len(segments)} lines, lang: {detected_lang}"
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