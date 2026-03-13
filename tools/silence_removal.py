"""
Tool: video_remove_silence
Detect and remove silent segments from a video using FFmpeg silencedetect.
Runs synchronously — blocks until complete, then returns result.
"""

import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

from mcp.server.fastmcp import Context

from core import log, run_ffmpeg, get_duration, cpu_threads, validate_file, success, error
from config.settings import SUPPORTED_VIDEO_EXTS, WHISPER_MODEL


def _detect_silences(video_path: str, noise_floor: float = -35.0, min_duration: float = 0.5) -> list:
    log.info(f"Running silencedetect | noise_floor={noise_floor}dB | min_duration={min_duration}s")
    result = subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-i", video_path,
         "-af", f"silencedetect=noise={noise_floor}dB:d={min_duration}",
         "-f", "null", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    output = result.stderr
    starts   = [float(m) for m in re.findall(r"silence_start: ([0-9.]+)", output)]
    ends     = [float(m) for m in re.findall(r"silence_end: ([0-9.]+)", output)]
    silences = list(zip(starts, ends[:len(starts)]))
    log.info(f"Detected {len(silences)} silence intervals")
    for i, (s, e) in enumerate(silences):
        log.debug(f"  Silence {i+1}: {s:.3f}s -> {e:.3f}s ({e-s:.3f}s)")
    return silences


def _silences_to_keep_segments(silences: list, total_duration: float, padding: float = 0.1) -> list:
    log.info(f"Inverting silences | total_dur={total_duration:.2f}s | padding={padding}s")
    keep   = []
    cursor = 0.0
    for (sil_start, sil_end) in silences:
        seg_end = max(0.0, sil_start - padding)
        if seg_end > cursor:
            keep.append((cursor, seg_end))
        cursor = min(total_duration, sil_end + padding)
    if cursor < total_duration:
        keep.append((cursor, total_duration))
    keep = [(s, e) for (s, e) in keep if e - s >= 0.1]
    log.info(f"Keep segments: {len(keep)} totalling {sum(e-s for s,e in keep):.2f}s")
    return keep


FILLER_WORDS = {"um", "uh", "hmm", "hm", "er", "ah", "like", "you know", "basically", "literally"}

def _find_filler_segments(segments: list) -> list:
    log.info(f"Scanning {len(segments)} segments for filler words")
    filler_segs = []
    for seg in segments:
        text = seg["text"].strip().lower().strip(".,!?")
        if text in FILLER_WORDS:
            filler_segs.append((seg["start"], seg["end"]))
            log.debug(f"  Filler: {seg['start']:.2f}s -> {seg['end']:.2f}s | {text!r}")
    log.info(f"Found {len(filler_segs)} filler word segments")
    return filler_segs


async def video_remove_silence(
    video_path: str,
    output_path: str,
    noise_floor: float = -35.0,
    min_silence_duration: float = 0.5,
    padding: float = 0.1,
    remove_fillers: bool = False,
    ctx: Context = None
) -> str:
    """Remove silent segments and optionally filler words from a video.

    Args:
        video_path: Absolute path to input video file
        output_path: Absolute path for output video file
        noise_floor: dB threshold for silence. -35 = quiet room, -25 = noisy (default: -35.0)
        min_silence_duration: Min silence length in seconds to remove (default: 0.5)
        padding: Seconds to keep around each cut to avoid clipping words (default: 0.1)
        remove_fillers: Also remove filler words via Whisper — um, uh, hmm (default: False)

    Returns:
        str: JSON with output_path, original_duration, output_duration, time_saved
    """
    try:
        log.info("=" * 50)
        log.info("video_remove_silence START")
        log.info(f"  video          : {video_path}")
        log.info(f"  output         : {output_path}")
        log.info(f"  noise_floor    : {noise_floor}dB")
        log.info(f"  min_silence    : {min_silence_duration}s")
        log.info(f"  remove_fillers : {remove_fillers}")

        if ctx: await ctx.report_progress(0.05, "Validating...")
        validate_file(video_path, SUPPORTED_VIDEO_EXTS)

        original_dur = get_duration(video_path)
        log.info(f"Original duration: {original_dur:.2f}s")

        # STEP 1: Detect silences
        if ctx: await ctx.report_progress(0.15, "Detecting silences...")
        log.info("STEP 1: Detecting silences")
        silences = _detect_silences(video_path, noise_floor, min_silence_duration)

        if not silences:
            log.warning("No silences detected — copying unchanged")
            if ctx: await ctx.report_progress(0.90, "No silences found, copying...")
            run_ffmpeg(["-i", video_path, "-c", "copy", output_path])
            return success({
                "output_path": output_path,
                "original_duration_sec": round(original_dur, 2),
                "output_duration_sec": round(original_dur, 2),
                "segments_removed": 0,
                "time_saved_sec": 0.0,
                "message": "No silences detected — video copied unchanged"
            })

        # STEP 2: Optional filler removal
        if remove_fillers:
            if ctx: await ctx.report_progress(0.25, "Detecting filler words with Whisper...")
            log.info("STEP 2: Filler word detection via Whisper")
            try:
                import whisper
                with tempfile.TemporaryDirectory() as tmpdir:
                    audio_path = os.path.join(tmpdir, "audio.wav")
                    run_ffmpeg(["-i", video_path, "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", audio_path])
                    model  = whisper.load_model(WHISPER_MODEL)
                    result = model.transcribe(audio_path, verbose=False)
                    fillers  = _find_filler_segments(result.get("segments", []))
                    silences = sorted(silences + fillers, key=lambda x: x[0])
                    log.info(f"Combined silence+filler count: {len(silences)}")
            except ImportError:
                log.warning("Whisper not installed — skipping filler removal")
        else:
            log.info("STEP 2: Skipping filler removal")

        # STEP 3: Invert to keep-segments
        if ctx: await ctx.report_progress(0.40, "Calculating speech segments...")
        log.info("STEP 3: Building keep-segments")
        keep_segments = _silences_to_keep_segments(silences, original_dur, padding)

        if not keep_segments:
            return error("No speech segments found. The video may be entirely silent.")

        # STEP 4: Cut + concat
        if ctx: await ctx.report_progress(0.50, f"Cutting {len(keep_segments)} speech segments...")
        log.info(f"STEP 4: Cutting {len(keep_segments)} speech segments")
        threads = cpu_threads()

        with tempfile.TemporaryDirectory() as tmpdir:
            segment_files = []
            for i, (seg_start, seg_end) in enumerate(keep_segments):
                pct = 0.50 + 0.35 * (i / len(keep_segments))
                if ctx: await ctx.report_progress(pct, f"Cutting segment {i+1}/{len(keep_segments)}...")
                seg_path = os.path.join(tmpdir, f"seg_{i:04d}.mp4")
                log.debug(f"  Segment {i+1}: {seg_start:.3f}s -> {seg_end:.3f}s")
                run_ffmpeg([
                    "-ss", str(seg_start), "-to", str(seg_end),
                    "-i", video_path,
                    "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
                    "-c:a", "aac", "-ar", "44100",
                    "-threads", threads, seg_path
                ])
                segment_files.append(seg_path)

            if ctx: await ctx.report_progress(0.88, "Joining segments...")
            log.info("Joining segments with concat")
            list_file = os.path.join(tmpdir, "concat_list.txt")
            with open(list_file, "w") as f:
                for sp in segment_files:
                    f.write(f"file '{sp}'\n")
            run_ffmpeg(["-f", "concat", "-safe", "0", "-i", list_file, "-c", "copy", output_path])

        if ctx: await ctx.report_progress(1.0, "Done!")
        output_dur = get_duration(output_path)
        time_saved = original_dur - output_dur
        out_mb     = os.path.getsize(output_path) / 1024 / 1024

        log.info("video_remove_silence COMPLETE")
        log.info(f"  output    : {output_path} ({out_mb:.2f} MB)")
        log.info(f"  original  : {original_dur:.2f}s -> {output_dur:.2f}s (saved {time_saved:.2f}s, {time_saved/original_dur*100:.1f}%)")
        log.info("=" * 50)

        return success({
            "output_path": output_path,
            "original_duration_sec": round(original_dur, 2),
            "output_duration_sec": round(output_dur, 2),
            "time_saved_sec": round(time_saved, 2),
            "time_saved_percent": round(time_saved / original_dur * 100, 1),
            "segments_removed": len(silences),
            "speech_segments_kept": len(keep_segments),
            "message": f"Removed {len(silences)} silent segments, saved {time_saved:.1f}s ({time_saved/original_dur*100:.0f}%)"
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