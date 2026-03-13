"""
Tool: video_add_smart_music
Automatically find the best-fitting segment of a song for a video,
based on energy analysis — then mix it in with fade in/out.

Pipeline:
  1. Get video duration
  2. Extract audio from music file as raw PCM
  3. Compute RMS energy in sliding windows across the song
  4. Score each window using a strategy (energetic, calm, build, drop)
  5. Pick the best-scoring window of exactly video_duration length
  6. Trim that segment from the music, add fade in/out
  7. Mix with video audio using amix
"""

import os
import struct
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

from mcp.server.fastmcp import Context

from core import log, run_ffmpeg, get_duration, cpu_threads, validate_file, success, error
from config.settings import SUPPORTED_VIDEO_EXTS, SUPPORTED_AUDIO_EXTS


# ── Energy analysis ───────────────────────────────────────────────────────────

def _extract_pcm_samples(audio_path: str, tmpdir: str) -> tuple[list[float], int]:
    """
    Extract raw PCM samples from any audio file via FFmpeg.
    Returns (samples_list, sample_rate).
    Downmixes to mono 22050Hz for fast analysis.
    """
    pcm_path = os.path.join(tmpdir, "analysis.pcm")
    log.info("Extracting PCM for energy analysis (mono 22050Hz)")
    run_ffmpeg([
        "-i", audio_path,
        "-ac", "1",           # mono
        "-ar", "22050",       # 22kHz — enough for energy analysis, faster than 44kHz
        "-f", "s16le",        # signed 16-bit little-endian raw PCM
        pcm_path
    ])
    pcm_size = os.path.getsize(pcm_path)
    log.debug(f"PCM file: {pcm_size} bytes")

    # Read raw 16-bit samples
    with open(pcm_path, "rb") as f:
        raw = f.read()

    sample_count = len(raw) // 2
    samples = list(struct.unpack(f"<{sample_count}h", raw[:sample_count * 2]))
    log.info(f"PCM extracted: {sample_count} samples at 22050Hz ({sample_count/22050:.1f}s)")
    return samples, 22050


def _compute_rms_windows(samples: list, sample_rate: int, window_sec: float, hop_sec: float = 0.5) -> list:
    """
    Compute RMS energy for overlapping windows across the audio.
    Returns list of (time_sec, rms) pairs.
    """
    window_size = int(window_sec * sample_rate)
    hop_size    = int(hop_sec * sample_rate)
    n           = len(samples)

    log.info(f"Computing RMS windows | window={window_sec:.1f}s hop={hop_sec:.1f}s total={n/sample_rate:.1f}s")

    windows = []
    i = 0
    while i + window_size <= n:
        chunk = samples[i: i + window_size]
        rms   = (sum(s * s for s in chunk) / len(chunk)) ** 0.5
        t     = i / sample_rate
        windows.append((t, rms))
        i += hop_size

    log.info(f"Computed {len(windows)} windows")
    return windows


def _score_windows(windows: list, strategy: str) -> list:
    """
    Score each window based on the chosen strategy.
    Returns sorted list of (score, time_sec) — highest score first.

    Strategies:
    - energetic : highest energy (best for action/hype videos)
    - calm      : lowest energy (best for calm/emotional videos)
    - build     : energy rising over the window (momentum feel)
    - drop      : peak energy in the middle then drops (chorus feel)
    - auto      : energetic (default fallback)
    """
    log.info(f"Scoring {len(windows)} windows | strategy={strategy}")

    if not windows:
        return []

    rms_values = [rms for _, rms in windows]
    max_rms    = max(rms_values) or 1.0

    scored = []

    if strategy in ("energetic", "auto"):
        for t, rms in windows:
            score = rms / max_rms
            scored.append((score, t))

    elif strategy == "calm":
        for t, rms in windows:
            score = 1.0 - (rms / max_rms)
            scored.append((score, t))

    elif strategy == "build":
        # Reward windows where energy increases from start to end
        n = len(windows)
        for idx, (t, rms) in enumerate(windows):
            # Compare first third vs last third of this window's neighborhood
            # Use surrounding window indices as proxy
            start_zone = max(0, idx - 2)
            end_zone   = min(n - 1, idx + 2)
            start_rms  = windows[start_zone][1]
            end_rms    = windows[end_zone][1]
            slope      = (end_rms - start_rms) / (max_rms or 1.0)
            score      = max(0.0, slope)  # only positive slopes
            scored.append((score, t))

    elif strategy == "drop":
        # Reward windows with a peak in the middle (chorus shape)
        n = len(windows)
        for idx, (t, rms) in enumerate(windows):
            before = windows[max(0, idx - 3)][1]
            after  = windows[min(n-1, idx + 3)][1]
            # Score = how much higher this point is vs its neighbors
            peak_score = rms - (before + after) / 2
            score = max(0.0, peak_score / (max_rms or 1.0))
            scored.append((score, t))

    else:
        # Fallback: energetic
        log.warning(f"Unknown strategy '{strategy}' — falling back to energetic")
        for t, rms in windows:
            score = rms / max_rms
            scored.append((score, t))

    scored.sort(key=lambda x: x[0], reverse=True)
    log.info(f"Top 5 windows: {[(round(s,3), round(t,1)) for s,t in scored[:5]]}")
    return scored


def _pick_best_start(scored_windows: list, music_duration: float, needed_duration: float, min_gap_from_end: float = 2.0) -> float:
    """
    Pick the highest-scoring window start time that leaves enough room
    for the full needed_duration before the music ends.
    """
    for score, t in scored_windows:
        if t + needed_duration + min_gap_from_end <= music_duration:
            log.info(f"Best window: start={t:.2f}s score={score:.3f} (fits {needed_duration:.1f}s before end)")
            return t

    # Fallback: just use the most energetic point that fits
    log.warning("No scored window fits cleanly — using safe fallback start")
    safe_max = max(0.0, music_duration - needed_duration - 1.0)
    fallback = min(scored_windows[0][1], safe_max) if scored_windows else 0.0
    log.info(f"Fallback start: {fallback:.2f}s")
    return fallback


# ── Main tool ─────────────────────────────────────────────────────────────────

async def video_add_smart_music(
    video_path: str,
    music_path: str,
    output_path: str,
    strategy: str = "auto",
    music_volume: float = 0.4,
    original_audio_volume: float = 1.0,
    fade_duration: float = 2.0,
    ctx: Context = None
) -> str:
    """Add background music to a video by auto-selecting the best part of the song.

    Analyzes the full song's energy profile and picks the segment that best
    matches your video's length using the chosen strategy. No manual trimming needed.

    Strategies:
    - auto      : Picks the most energetic part (good default for most videos)
    - energetic : Highest energy section — great for action, hype, sports clips
    - calm      : Lowest energy section — great for vlogs, travel, emotional moments
    - build     : Rising energy section — great for intros, reveals, build-ups
    - drop      : Peak energy section (chorus-shaped) — great for highlights, drops

    Args:
        video_path: Absolute path to input video file
        music_path: Absolute path to music file (.mp3, .wav, .aac, .m4a, .ogg)
        output_path: Absolute path for the output video file
        strategy: auto | energetic | calm | build | drop (default: auto)
        music_volume: Music volume 0.0-1.0 (default: 0.4)
        original_audio_volume: Original video audio volume 0.0-1.0 (default: 1.0)
        fade_duration: Fade in/out duration in seconds (default: 2.0)

    Returns:
        str: JSON with output_path, music_start_sec, music_end_sec, strategy_used, score
    """
    try:
        log.info("=" * 50)
        log.info("video_add_smart_music START")
        log.info(f"  video     : {video_path}")
        log.info(f"  music     : {music_path}")
        log.info(f"  output    : {output_path}")
        log.info(f"  strategy  : {strategy}")
        log.info(f"  music_vol : {music_volume}")
        log.info(f"  orig_vol  : {original_audio_volume}")
        log.info(f"  fade      : {fade_duration}s")

        if ctx: await ctx.report_progress(0.05, "Validating files...")
        validate_file(video_path, SUPPORTED_VIDEO_EXTS)
        validate_file(music_path, SUPPORTED_AUDIO_EXTS)
        log.info("Both files validated")

        strategy = strategy.lower()
        valid_strategies = {"auto", "energetic", "calm", "build", "drop"}
        if strategy not in valid_strategies:
            return error(f"Unknown strategy '{strategy}'. Choose from: {sorted(valid_strategies)}")

        # STEP 1: Get durations
        if ctx: await ctx.report_progress(0.10, "Reading durations...")
        video_dur = get_duration(video_path)
        music_dur = get_duration(music_path)
        log.info(f"Video duration : {video_dur:.2f}s")
        log.info(f"Music duration : {music_dur:.2f}s")

        if video_dur <= 0:
            return error("Could not read video duration.")
        if music_dur <= 0:
            return error("Could not read music duration.")
        if music_dur < video_dur:
            log.warning(f"Music ({music_dur:.1f}s) is shorter than video ({video_dur:.1f}s) — will use full song from best point")

        needed = min(video_dur, music_dur)
        log.info(f"Need {needed:.2f}s of music")

        # STEP 2: Analyze music energy
        if ctx: await ctx.report_progress(0.20, "Analyzing music energy profile...")
        log.info("STEP 2: Music energy analysis")

        with tempfile.TemporaryDirectory() as tmpdir:
            samples, sr = _extract_pcm_samples(music_path, tmpdir)

            # Use hop of 0.5s for decent resolution without being slow
            windows = _compute_rms_windows(samples, sr, window_sec=needed, hop_sec=0.5)

            if not windows:
                log.warning("No analysis windows — music may be too short. Using start=0")
                best_start = 0.0
                best_score = 0.0
            else:
                if ctx: await ctx.report_progress(0.35, f"Scoring windows with '{strategy}' strategy...")
                log.info(f"STEP 3: Scoring windows | strategy={strategy}")
                scored = _score_windows(windows, strategy)
                best_score = scored[0][0] if scored else 0.0
                best_start = _pick_best_start(scored, music_dur, needed)

            best_end = best_start + needed
            log.info(f"Selected music segment: {best_start:.2f}s -> {best_end:.2f}s (score={best_score:.3f})")

            # STEP 3: Trim music segment with fade in/out
            if ctx: await ctx.report_progress(0.50, f"Trimming music segment {best_start:.1f}s-{best_end:.1f}s...")
            log.info("STEP 4: Trimming and fading music segment")

            trimmed_music = os.path.join(tmpdir, "trimmed_music.aac")
            fade_out_start = max(0.0, needed - fade_duration)

            run_ffmpeg([
                "-ss", str(best_start),
                "-t",  str(needed),
                "-i",  music_path,
                "-af", f"afade=t=in:st=0:d={fade_duration},afade=t=out:st={fade_out_start:.3f}:d={fade_duration}",
                "-c:a", "aac", "-ar", "44100", "-ac", "2",
                "-q:a", "2",
                trimmed_music
            ])
            log.info(f"Music trimmed and faded: {os.path.getsize(trimmed_music)/1024:.1f} KB")

            # STEP 4: Mix trimmed music into video
            if ctx: await ctx.report_progress(0.70, "Mixing music into video...")
            log.info("STEP 5: Mixing music into video")
            threads = cpu_threads()

            # amix: blend original audio + music
            # amerge would combine channels; amix blends them at set volumes
            mix_filter = (
                f"[0:a]volume={original_audio_volume}[orig];"
                f"[1:a]volume={music_volume}[music];"
                f"[orig][music]amix=inputs=2:duration=first:dropout_transition=2[aout]"
            )
            log.info(f"amix filter: {mix_filter}")

            run_ffmpeg([
                "-i", video_path,
                "-i", trimmed_music,
                "-filter_complex", mix_filter,
                "-map", "0:v",
                "-map", "[aout]",
                "-c:v", "copy",
                "-c:a", "aac", "-ar", "44100",
                "-threads", threads,
                output_path
            ])

        if ctx: await ctx.report_progress(1.0, "Done!")
        out_dur = get_duration(output_path)
        out_mb  = os.path.getsize(output_path) / 1024 / 1024

        log.info("video_add_smart_music COMPLETE")
        log.info(f"  output       : {output_path} ({out_mb:.2f} MB, {out_dur:.2f}s)")
        log.info(f"  music used   : {best_start:.2f}s -> {best_end:.2f}s of {Path(music_path).name}")
        log.info(f"  strategy     : {strategy} | score={best_score:.3f}")
        log.info("=" * 50)

        return success({
            "output_path": output_path,
            "music_file": Path(music_path).name,
            "music_segment_start_sec": round(best_start, 2),
            "music_segment_end_sec": round(best_end, 2),
            "music_segment_duration_sec": round(needed, 2),
            "strategy_used": strategy,
            "energy_score": round(best_score, 4),
            "video_duration_sec": round(out_dur, 2),
            "message": (
                f"Added best '{strategy}' segment of '{Path(music_path).name}' "
                f"({best_start:.1f}s-{best_end:.1f}s) to video"
            )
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
