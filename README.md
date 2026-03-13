# 🎬 Video Editor MCP

> **Chat-driven video editing for Claude Desktop** — trim, merge, subtitle, color grade, stabilize, and export for social media. Just describe what you want.

Built on **FFmpeg + FastMCP**. Runs 100% locally. No cloud, no subscriptions, no upload limits.

---

## ✨ What can it do?

Just type naturally in Claude Desktop:

```
Trim my video from 0:30 to 2:15 and export it for TikTok in 9:16 format
```
```
Add auto-subtitles to my video, color grade it cinematic, then lower the background music to 20%
```
```
Remove all silences from my podcast recording and add a voiceover introduction
```

Claude handles the rest — no timeline scrubbing, no GUI, no exports.

---

## 🖥 System Compatibility

> ✅ **Works on Windows, macOS, and Linux.**
> Performance depends on your CPU. Results are identical across all systems — older hardware just takes longer to encode.

| Component | Minimum | Recommended |
|-----------|---------|-------------|
| OS | Windows 10 / macOS 12 / Ubuntu 20.04 | Windows 11 / macOS 14 / Ubuntu 22.04 |
| CPU | Any dual-core (2012 or newer) | Quad-core or newer (2018+) |
| RAM | 4 GB | 8 GB or more |
| Storage | 2 GB free | 10+ GB for working video files |
| Python | 3.10+ | 3.11 or 3.12 |
| FFmpeg | 4.x | 6.x or 7.x (latest) |
| GPU | Not required | NVIDIA/AMD for future acceleration |
| Internet | Optional | Only needed for Edge TTS voiceover |

### ⏱ A note on encoding speed

Operations like **trim** and **thumbnail extraction** use FFmpeg stream copy and finish **instantly** on any machine.

Re-encoding operations (color grade, subtitles, noise removal, etc.) depend heavily on CPU:

| Hardware | Typical time for a 2-min video |
|----------|-------------------------------|
| Modern quad-core (2018+) | 1–3 minutes |
| Mid-range dual-core (2015–2018) | 3–7 minutes |
| Older dual-core (2012–2014, e.g. i3-3220) | 10–15 minutes |

This is normal — the tool uses `ultrafast` preset by default to minimize wait time without sacrificing quality.

---

## 🛠 Tools — All 15

### Phase 1 — Core Editing
| Tool | Description | Speed |
|------|-------------|-------|
| `video_trim_clip` | Cut to start/end time — stream copy, no re-encoding | ⚡ Instant |
| `video_merge_clips` | Merge 2+ clips with 40+ transitions (fade, wipe, zoom, slide...) | 🐢 Medium |
| `video_add_music` | Mix background music with volume control and fade-out | 🐢 Medium |
| `video_add_smart_music` | Auto-picks the best segment of a song to match video energy | 🐢 Medium |

### Phase 2 — Text & Overlays
| Tool | Description | Speed |
|------|-------------|-------|
| `video_add_animated_text` | Animated text — fadein, fadeout, slidein, typewriter | 🐢 Medium |
| `video_add_lower_third` | Broadcast-style name/title overlay with animated entrance | 🐢 Medium |

### Phase 3 — AI Features
| Tool | Description | Speed |
|------|-------------|-------|
| `video_add_subtitles` | Auto subtitles via Whisper — 5 style presets, exports SRT | 🐌 Slow |
| `video_remove_silence` | Cuts silent gaps, optional filler word removal | 🐌 Slow |
| `video_add_voiceover` | Text-to-speech — auto-detects internet and uses Edge neural TTS or offline SAPI | 🐢 Medium |

### Phase 4 — Polish & Export
| Tool | Description | Speed |
|------|-------------|-------|
| `video_convert_aspect_ratio` | Reformat for YouTube / Reels / TikTok / Instagram — crop, pad, blur | 🐢 Medium |
| `video_change_speed` | Slow-mo or fast-forward 0.1x–10x with pitch-corrected audio | 🐢 Medium |
| `video_extract_thumbnail` | Pull a frame — auto sharpness scoring, middle, or timestamp | ⚡ Instant |
| `video_color_grade` | 7 presets: cinematic, warm, cool, vintage, vivid, matte, noir. Or go custom. | 🐢 Medium |
| `video_remove_noise` | Denoise video grain — fast (hqdn3d) or quality (nlmeans) mode | 🐢–🐌 Slow |
| `video_stabilize` | 2-pass vidstab stabilization for shaky footage | 🐌 Slow |

---

## 🚀 Installation

### 1 — Install FFmpeg

**Windows:**
Download from [gyan.dev/ffmpeg/builds](https://www.gyan.dev/ffmpeg/builds/) — get the `ffmpeg-release-full.7z` build (includes `libvidstab` for stabilization). Add the `bin/` folder to your system PATH.

**macOS:**
```bash
brew install ffmpeg
```

**Linux:**
```bash
sudo apt install ffmpeg
```

Verify: `ffmpeg -version`

---

### 2 — Clone the repo

```bash
git clone https://github.com/your-username/video-editor-mcp.git
cd video-editor-mcp
```

---

### 3 — Create virtual environment

**Windows:**
```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

**macOS / Linux:**
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

---

### 4 — Install optional dependencies

```bash
# Auto-subtitles (required for video_add_subtitles and video_remove_silence filler removal)
pip install openai-whisper

# High-quality neural voiceover — needs internet at runtime
pip install edge-tts

# Offline voiceover fallback — Windows built-in voices, no internet needed
pip install pyttsx3
```

> The voiceover tool automatically detects your internet connection and picks the best engine. No configuration needed.

---

### 5 — Configure Claude Desktop

Open your Claude Desktop config file:

- **Windows:** `%APPDATA%\Claude\claude_desktop_config.json`
- **macOS:** `~/Library/Application Support/Claude/claude_desktop_config.json`

Add this block:

```json
{
  "mcpServers": {
    "video_editor": {
      "command": "C:\\path\\to\\venv\\Scripts\\python.exe",
      "args": ["C:\\path\\to\\video-editor-mcp\\server.py"]
    }
  }
}
```

> Replace both paths with your actual install locations. On macOS/Linux use `venv/bin/python` and forward slashes.

Restart Claude Desktop. The tools will appear automatically.

---

## 💬 Example Prompts

### Trim and export
```
Trim D:\videos\raw.mp4 from 0:30 to 2:15, save to D:\videos\trimmed.mp4
```

### Merge with transitions
```
Merge these 3 clips with a crossfade transition:
  D:\clips\intro.mp4
  D:\clips\main.mp4
  D:\clips\outro.mp4
Output: D:\final.mp4
```

### Social media export
```
Convert D:\video.mp4 to vertical 9:16 for Reels using blur fill → D:\reels.mp4
```

### Color grading
```
Color grade D:\video.mp4 with the cinematic preset → D:\graded.mp4
```

### Auto subtitles
```
Add subtitles to D:\video.mp4 using the reels style → D:\subtitled.mp4
```

### Voiceover
```
Add a voiceover saying "Welcome to my channel, today we explore AI tools" to
D:\video.mp4, lower the original audio to 20%, start at 2 seconds → D:\out.mp4
```

### Lower third
```
Add a lower third to D:\interview.mp4 with name "Akshat Thakkar" and
title "Software Engineer", slidein animation at 3 seconds → D:\out.mp4
```

### Full pipeline in one go
```
1. Trim D:\raw.mp4 from 0:10 to 5:00 → D:\trim.mp4
2. Remove silence from D:\trim.mp4 → D:\tight.mp4
3. Add subtitles to D:\tight.mp4 in reels style → D:\sub.mp4
4. Convert D:\sub.mp4 to 9:16 for TikTok with blur fill → D:\final.mp4
```

---

## 📁 Project Structure

```
video-editor-mcp/
├── server.py                  ← Entry point — registers all 15 tools
├── requirements.txt
├── config/
│   ├── __init__.py
│   └── settings.py            ← FFmpeg defaults, Whisper model, transitions list
├── core/
│   ├── __init__.py
│   ├── ffmpeg.py              ← run_ffmpeg(), get_duration(), cpu_threads()
│   ├── logger.py              ← File-only logger (stdout = MCP JSON-RPC protocol)
│   ├── validators.py          ← validate_file(), validate_output_dir()
│   └── responses.py           ← success() / error() JSON response helpers
├── tools/
│   ├── __init__.py
│   ├── trim.py
│   ├── merge.py
│   ├── music.py
│   ├── smart_music.py
│   ├── text_overlay.py
│   ├── lower_thirds.py
│   ├── subtitles.py
│   ├── silence_removal.py
│   ├── tts_voiceover.py
│   ├── aspect_ratio.py
│   ├── speed.py
│   ├── thumbnail.py
│   ├── color_grade.py
│   ├── noise_removal.py
│   └── stabilize.py
└── logs/
    └── video_editor.log
```

---

## ⚙️ Configuration

Edit `config/settings.py` to change defaults:

```python
WHISPER_MODEL   = "base"        # tiny | base | small | medium | large
                                # tiny = fastest, large = most accurate
DEFAULT_CRF     = 23            # Video quality — lower = better (range 18–28)
DEFAULT_PRESET  = "ultrafast"   # Encoding speed — ultrafast / fast / medium / slow
```

---

## 🔧 Troubleshooting

| Problem | Fix |
|---------|-----|
| Tools not showing in Claude Desktop | Restart Claude Desktop after editing the config file |
| `ffmpeg: command not found` | Add FFmpeg `bin/` folder to system PATH. Test with `ffmpeg -version` |
| Stabilization fails with filter error | Needs full FFmpeg build with vidstab. Download from [gyan.dev](https://www.gyan.dev/ffmpeg/builds/) |
| Whisper transcription very slow | Change `WHISPER_MODEL = "tiny"` in `config/settings.py` |
| Edge TTS voiceover fails | Tool auto-falls back to system TTS if offline — check your internet connection |
| Video is black after merge | Check logs at `logs/video_editor.log` — usually a resolution or timebase mismatch |
| Encoding takes 10–15 minutes | Expected on older CPUs — see speed table above. Use trim where possible |
| `pip install openai-whisper` fails | Try `pip install openai-whisper --no-deps`, then install torch separately |

---

## 🤝 Contributing

1. Fork the repo and create a feature branch
2. **One tool per file** — keep `tools/` clean and independent
3. Use `core.run_ffmpeg()` — never call `subprocess` directly in a tool
4. All tools must run **synchronously** — no background job system
5. Add full logging: `INFO` at each step, `DEBUG` for filter details
6. Test on a short clip before opening a PR

---

## 📄 License

MIT License — free to use, modify, and distribute. See [LICENSE](LICENSE) for details.

---

*Built with [FFmpeg](https://ffmpeg.org) + [FastMCP](https://github.com/modelcontextprotocol/python-sdk) + [Claude](https://www.anthropic.com)*