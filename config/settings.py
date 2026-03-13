"""
Global constants and settings for the Video Editor MCP server.
Edit this file to change defaults without touching tool logic.
"""

from pathlib import Path

# ── Paths ─────────────────────────────────────────────────────────────
BASE_DIR  = Path(__file__).parent.parent
LOG_FILE  = BASE_DIR / "logs" / "video_editor.log"

# ── Supported formats ─────────────────────────────────────────────────
SUPPORTED_VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}
SUPPORTED_AUDIO_EXTS = {".mp3", ".wav", ".aac", ".m4a", ".ogg"}

# ── Encoding defaults ─────────────────────────────────────────────────
DEFAULT_FPS            = 30
DEFAULT_CRF            = 23          # quality: lower = better, 23 is standard
DEFAULT_PRESET         = "ultrafast" # encoding speed vs compression
DEFAULT_AUDIO_BITRATE  = "192k"
DEFAULT_SAMPLE_RATE    = 44100
DEFAULT_TIMEBASE       = 15360       # standard for 30fps

# ── Whisper settings (Phase 3) ────────────────────────────────────────
WHISPER_MODEL          = "base"      # tiny | base | small | medium | large
WHISPER_LANGUAGE       = None        # None = auto-detect, or "en", "hi", etc.

# ── All supported xfade transitions ───────────────────────────────────
TRANSITION_TYPES: dict = {
    # Classic
    "fade":         "fade",
    "crossfade":    "fade",
    "fadeblack":    "fadeblack",
    "fadewhite":    "fadewhite",
    "dissolve":     "dissolve",
    # Directional wipes
    "wipe":         "wipeleft",
    "wipeleft":     "wipeleft",
    "wiperight":    "wiperight",
    "wipeup":       "wipeup",
    "wipedown":     "wipedown",
    "wipetl":       "wipetl",
    "wipetr":       "wipetr",
    "wipebl":       "wipebl",
    "wipebr":       "wipebr",
    # Slides
    "slide":        "slideleft",
    "slideleft":    "slideleft",
    "slideright":   "slideright",
    "slideup":      "slideup",
    "slidedown":    "slidedown",
    # Smooth slides
    "smoothleft":   "smoothleft",
    "smoothright":  "smoothright",
    "smoothup":     "smoothup",
    "smoothdown":   "smoothdown",
    # Creative
    "circlecrop":   "circlecrop",
    "circleopen":   "circleopen",
    "circleclose":  "circleclose",
    "rectcrop":     "rectcrop",
    "distance":     "distance",
    "radial":       "radial",
    "zoomin":       "zoomin",
    # Stylistic
    "pixelize":     "pixelize",
    "squeezev":     "squeezev",
    "squeezeh":     "squeezeh",
    "hlslice":      "hlslice",
    "hrslice":      "hrslice",
    "vuslice":      "vuslice",
    "vdslice":      "vdslice",
    # Advanced
    "hblur":        "hblur",
    "fadegrays":    "fadegrays",
    "diagtl":       "diagtl",
    "diagtr":       "diagtr",
    "diagbl":       "diagbl",
    "diagbr":       "diagbr",
    # No transition
    "none":         None,
}

# ── Text overlay positions ─────────────────────────────────────────────
TEXT_POSITIONS: dict = {
    "top":          ("(w-text_w)/2",        "h*0.05"),
    "center":       ("(w-text_w)/2",        "(h-text_h)/2"),
    "bottom":       ("(w-text_w)/2",        "h*0.88"),
    "topleft":      ("w*0.03",              "h*0.05"),
    "topright":     ("w-text_w-w*0.03",     "h*0.05"),
    "bottomleft":   ("w*0.03",              "h*0.88"),
    "bottomright":  ("w-text_w-w*0.03",     "h*0.88"),
}
