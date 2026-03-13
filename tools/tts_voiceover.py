"""
Tool: video_add_voiceover
Convert text to speech and add it as a voiceover to a video.

Two TTS engines:
  - edge   : Microsoft Edge neural TTS — natural human voices, 400+ voices
              Requires internet. Dramatically better quality. (default)
  - system : Windows SAPI built-in TTS — 100% offline, robotic quality
              Works on any Windows machine with no internet needed.

Install deps:
  pip install edge-tts pyttsx3
"""

import asyncio
import os
import socket
import tempfile
from pathlib import Path
from typing import Optional

from mcp.server.fastmcp import Context

from core import log, run_ffmpeg, get_duration, cpu_threads, validate_file, success, error
from config.settings import SUPPORTED_VIDEO_EXTS


# ── Edge TTS voice presets ────────────────────────────────────────────────────
# Subset of the best English and Hindi voices from edge-tts
# Full list: run `edge-tts --list-voices` in terminal

EDGE_VOICES = {
    # English
    "en_male":          "en-US-GuyNeural",           # American male, natural
    "en_female":        "en-US-JennyNeural",          # American female, natural
    "en_male_uk":       "en-GB-RyanNeural",           # British male
    "en_female_uk":     "en-GB-SoniaNeural",          # British female
    "en_male_au":       "en-AU-WilliamNeural",        # Australian male
    "en_female_au":     "en-AU-NatashaNeural",        # Australian female
    "en_narrator":      "en-US-EricNeural",           # Deep narrator-style US male
    "en_friendly":      "en-US-AriaNeural",           # Warm friendly US female
    # Hindi
    "hi_male":          "hi-IN-MadhurNeural",         # Hindi male
    "hi_female":        "hi-IN-SwaraNeural",          # Hindi female
    # Other popular
    "es_male":          "es-ES-AlvaroNeural",         # Spanish male
    "fr_male":          "fr-FR-HenriNeural",          # French male
    "de_male":          "de-DE-ConradNeural",         # German male
    "ja_female":        "ja-JP-NanamiNeural",         # Japanese female
}

# System (pyttsx3) voices — Windows only
SYSTEM_VOICES = {
    "david":  "HKEY_LOCAL_MACHINE\\SOFTWARE\\Microsoft\\Speech\\Voices\\Tokens\\TTS_MS_EN-US_DAVID_11.0",
    "zira":   "HKEY_LOCAL_MACHINE\\SOFTWARE\\Microsoft\\Speech\\Voices\\Tokens\\TTS_MS_EN-US_ZIRA_11.0",
    "default": None,   # use whatever is default
}



# ── Internet detection ────────────────────────────────────────────────────────

def _internet_available(timeout: float = 3.0) -> bool:
    """Check internet by opening a socket to Microsoft Edge TTS endpoint."""
    try:
        socket.setdefaulttimeout(timeout)
        socket.socket(socket.AF_INET, socket.SOCK_STREAM).connect(("speech.platform.bing.com", 443))
        log.info("Internet check: ONLINE — edge-tts available")
        return True
    except (socket.error, OSError):
        log.info("Internet check: OFFLINE — falling back to system TTS")
        return False


# ── Edge TTS engine ───────────────────────────────────────────────────────────

async def _tts_edge(text: str, voice_key: str, speed: float, output_wav: str) -> str:
    """Generate speech using Microsoft Edge neural TTS. Returns detected voice name."""
    try:
        import edge_tts
    except ImportError:
        raise RuntimeError(
            "edge-tts not installed. Run:\n"
            "  pip install edge-tts\n"
            "Then restart Claude Desktop."
        )

    # Resolve voice
    if voice_key in EDGE_VOICES:
        voice = EDGE_VOICES[voice_key]
    else:
        # Allow passing raw voice name directly e.g. "en-US-GuyNeural"
        voice = voice_key
    log.info(f"Edge TTS | voice={voice} | speed={speed}x")

    # edge-tts speed is expressed as rate e.g. "+20%" or "-10%"
    if speed >= 1.0:
        rate_str = f"+{int((speed - 1.0) * 100)}%"
    else:
        rate_str = f"-{int((1.0 - speed) * 100)}%"
    log.debug(f"Edge TTS rate string: {rate_str}")

    # Generate to temp mp3, then convert to WAV for FFmpeg
    tmp_mp3 = output_wav.replace(".wav", ".mp3")
    communicate = edge_tts.Communicate(text, voice, rate=rate_str)
    await communicate.save(tmp_mp3)
    log.info(f"Edge TTS generated: {os.path.getsize(tmp_mp3)/1024:.1f} KB mp3")

    # Convert mp3 -> WAV 44100Hz stereo for FFmpeg mixing
    run_ffmpeg(["-i", tmp_mp3, "-ar", "44100", "-ac", "2", output_wav])
    os.remove(tmp_mp3)
    log.info(f"Converted to WAV: {output_wav}")
    return voice


# ── System TTS engine (pyttsx3) ───────────────────────────────────────────────

def _tts_system(text: str, voice_key: str, speed: float, output_wav: str) -> str:
    """Generate speech using Windows SAPI TTS via pyttsx3."""
    try:
        import pyttsx3
    except ImportError:
        raise RuntimeError(
            "pyttsx3 not installed. Run:\n"
            "  pip install pyttsx3\n"
            "Then restart Claude Desktop."
        )

    log.info(f"System TTS | voice={voice_key} | speed={speed}x")
    engine = pyttsx3.init()

    # Set voice
    voice_id = SYSTEM_VOICES.get(voice_key.lower())
    if voice_id:
        engine.setProperty("voice", voice_id)
        log.debug(f"System voice set: {voice_id}")
    else:
        # List available and use first
        voices = engine.getProperty("voices")
        if voices:
            engine.setProperty("voice", voices[0].id)
            log.debug(f"Using first available voice: {voices[0].id}")

    # Rate: default is ~200 wpm. Scale by speed.
    base_rate = engine.getProperty("rate")
    new_rate   = int(base_rate * speed)
    engine.setProperty("rate", new_rate)
    log.debug(f"System TTS rate: {base_rate} -> {new_rate} wpm")

    # Save to wav
    engine.save_to_file(text, output_wav)
    engine.runAndWait()
    log.info(f"System TTS generated: {output_wav}")
    return voice_key


# ── Main tool ─────────────────────────────────────────────────────────────────

async def video_add_voiceover(
    video_path: str,
    output_path: str,
    text: str,
    engine: str = "auto",
    voice: str = "en_male",
    speed: float = 1.0,
    start_time: float = 0.0,
    voiceover_volume: float = 1.0,
    original_audio_volume: float = 0.3,
    ctx: Context = None
) -> str:
    """Add a text-to-speech voiceover to a video.

    Engine selection:
    - auto   : Checks internet — uses edge if online, system if offline (default)
    - edge   : Force Microsoft Edge neural TTS (needs internet)
    - system : Force Windows built-in SAPI (fully offline, robotic quality)

    Edge voice options (engine=edge):
    - en_male       : American male (default)
    - en_female     : American female
    - en_male_uk    : British male
    - en_female_uk  : British female
    - en_male_au    : Australian male
    - en_female_au  : Australian female
    - en_narrator   : Deep narrator-style US male
    - en_friendly   : Warm friendly US female
    - hi_male       : Hindi male
    - hi_female     : Hindi female
    - es_male       : Spanish male
    - fr_male       : French male
    - de_male       : German male
    You can also pass a raw voice name e.g. "en-US-GuyNeural"

    System voice options (engine=system):
    - default : OS default voice
    - david   : Microsoft David (US male)
    - zira    : Microsoft Zira (US female)

    Install dependencies:
      pip install edge-tts        (for engine=edge)
      pip install pyttsx3         (for engine=system)

    Args:
        video_path: Absolute path to input video
        output_path: Absolute path for output video
        text: The text to convert to speech (supports long paragraphs)
        engine: edge | system (default: edge)
        voice: Voice preset name or raw voice ID (default: en_male)
        speed: Speech speed multiplier 0.5-2.0 (default: 1.0)
        start_time: When voiceover starts in the video in seconds (default: 0.0)
        voiceover_volume: Voiceover volume 0.0-1.0 (default: 1.0)
        original_audio_volume: Original video audio volume 0.0-1.0 (default: 0.3)

    Returns:
        str: JSON with output_path, engine, voice_used, tts_duration, text_length
    """
    try:
        log.info("=" * 50)
        log.info("video_add_voiceover START")
        log.info(f"  video    : {video_path}")
        log.info(f"  output   : {output_path}")
        log.info(f"  engine   : {engine}")
        log.info(f"  voice    : {voice}")
        log.info(f"  speed    : {speed}x")
        log.info(f"  start    : {start_time}s")
        log.info(f"  text     : {text[:80]}{'...' if len(text) > 80 else ''} ({len(text)} chars)")

        if ctx: await ctx.report_progress(0.05, "Validating...")
        validate_file(video_path, SUPPORTED_VIDEO_EXTS)

        engine = engine.lower()
        if engine not in ("auto", "edge", "system"):
            return error("engine must be 'auto', 'edge', or 'system'")

        # Auto-detect: check internet and pick best available engine
        if engine == "auto":
            if ctx: await ctx.report_progress(0.08, "Checking internet connection...")
            engine = "edge" if _internet_available() else "system"
            log.info(f"Auto engine selected: {engine}")

        if not (0.5 <= speed <= 2.0):
            return error("speed must be between 0.5 and 2.0")
        if not (0.0 <= voiceover_volume <= 1.0):
            return error("voiceover_volume must be 0.0 to 1.0")
        if not (0.0 <= original_audio_volume <= 1.0):
            return error("original_audio_volume must be 0.0 to 1.0")

        video_dur = get_duration(video_path)
        log.info(f"Video duration: {video_dur:.2f}s")
        threads = cpu_threads()

        with tempfile.TemporaryDirectory() as tmpdir:
            tts_wav = os.path.join(tmpdir, "voiceover.wav")

            # STEP 1: Generate TTS audio
            if ctx: await ctx.report_progress(0.15, f"Generating speech with {engine} TTS...")
            log.info(f"STEP 1: TTS generation | engine={engine}")

            if engine == "edge":
                voice_used = await _tts_edge(text, voice, speed, tts_wav)
            else:
                voice_used = _tts_system(text, voice, speed, tts_wav)

            tts_dur = get_duration(tts_wav)
            tts_mb  = os.path.getsize(tts_wav) / 1024 / 1024
            log.info(f"TTS audio: {tts_dur:.2f}s | {tts_mb:.2f} MB")

            if tts_dur <= 0:
                return error("TTS generated no audio. Check your text input.")

            # STEP 2: Pad TTS with silence if start_time > 0
            if start_time > 0.01:
                if ctx: await ctx.report_progress(0.45, f"Inserting {start_time:.1f}s silence before voiceover...")
                log.info(f"STEP 2: Padding {start_time:.2f}s silence before voiceover")
                padded_wav = os.path.join(tmpdir, "voiceover_padded.wav")
                run_ffmpeg([
                    "-f", "lavfi", "-i", f"anullsrc=r=44100:cl=stereo:d={start_time}",
                    "-i", tts_wav,
                    "-filter_complex", "[0:a][1:a]concat=n=2:v=0:a=1[aout]",
                    "-map", "[aout]",
                    "-ar", "44100", "-ac", "2",
                    padded_wav
                ])
                tts_wav = padded_wav
                tts_dur = get_duration(tts_wav)
                log.info(f"Padded TTS duration: {tts_dur:.2f}s")
            else:
                log.info("STEP 2: No padding needed (start_time=0)")

            # STEP 3: Mix voiceover into video
            if ctx: await ctx.report_progress(0.60, "Mixing voiceover into video...")
            log.info("STEP 3: Mixing voiceover with video audio")

            # amix blends original audio + voiceover at set volumes
            # duration=longest ensures video length is preserved
            mix_filter = (
                f"[0:a]volume={original_audio_volume}[orig];"
                f"[1:a]volume={voiceover_volume}[vo];"
                f"[orig][vo]amix=inputs=2:duration=longest:dropout_transition=1[aout]"
            )
            log.info(f"Mix filter: {mix_filter}")

            run_ffmpeg([
                "-i", video_path,
                "-i", tts_wav,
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

        log.info("video_add_voiceover COMPLETE")
        log.info(f"  output        : {output_path} ({out_mb:.2f} MB, {out_dur:.2f}s)")
        log.info(f"  engine        : {engine}")
        log.info(f"  voice used    : {voice_used}")
        log.info(f"  tts duration  : {tts_dur:.2f}s")
        log.info(f"  text length   : {len(text)} chars")
        log.info("=" * 50)

        return success({
            "output_path": output_path,
            "engine": engine,
            "voice_used": voice_used,
            "tts_duration_sec": round(tts_dur, 2),
            "voiceover_start_sec": start_time,
            "text_length_chars": len(text),
            "video_duration_sec": round(out_dur, 2),
            "message": (
                f"Voiceover added using {engine} TTS ({voice_used}) — "
                f"{tts_dur:.1f}s of speech starting at {start_time:.1f}s"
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
