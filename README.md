# ptt-agent

Lightweight, cross-platform **push-to-talk (PTT) voice dictation** for prompting AI coding agents (Claude Code, Cursor, Antigravity, terminals, browsers, or any focused text box).

Hold **Right Shift**, speak your prompt, release — your speech is transcribed locally via [`faster-whisper`](https://github.com/SYSTRAN/faster-whisper) (or optionally via a fast Groq/OpenAI Whisper API) and pasted directly into whatever window has focus, while preserving your clipboard.

## Features

- **Cross-platform (Linux X11 + Windows)** — one Python codebase, zero heavy Electron/GUI runtime.
- **Offline by default** — runs `faster-whisper` locally (`int8` on CPU, `float16` automatically if an NVIDIA CUDA GPU is present).
- **Optional Cloud API mode** — switch to Groq (`whisper-large-v3-turbo`, ~300ms latency) or OpenAI Whisper in `config.toml` with zero extra dependencies.
- **Terminal-aware pasting** — automatically uses `Ctrl+Shift+V` in Linux terminals and `Ctrl+V` in editors/browsers/Windows, then restores your previous clipboard.
- **Harness-agnostic** — runs as a background OS daemon (not an agent-specific plugin/skill), so it works in Antigravity, Claude Code, Cursor, Codex, Aider, terminals, and browsers alike.
- **Hold-to-talk, release-to-send** — pastes and presses Enter automatically on release (`auto_enter = true` by default; set `false` if you prefer to review before sending).
- **Coding-vocabulary prompt** — biases Whisper toward dev terms (`git`, `TypeScript`, `pytest`, `Docker`, etc.) and filters out accidental short taps or silence.

## Quick Start

### Linux (Ubuntu / Linux Mint / Debian, X11)

```bash
# Ensure system audio & clipboard libs are installed (often already present)
sudo apt install -y libportaudio2 xclip

git clone https://github.com/OxxBishop/ptt-agent.git
cd ptt-agent
chmod +x install.sh
./install.sh

# Run interactively
ptt-agent

# Or install as a background service that starts on login:
./install.sh --systemd
```

### Windows (10 / 11)

Requires Python 3.11+.

```powershell
git clone https://github.com/OxxBishop/ptt-agent.git
cd ptt-agent
.\install.ps1
```

Then run `.\.venv\Scripts\ptt-agent.exe` (or drop a shortcut into `Win+R` -> `shell:startup` to auto-start on login).

## Configuration

Running the installer (or `ptt-agent --init-config`) creates your config file:
- **Linux:** `~/.config/ptt-agent/config.toml`
- **Windows:** `%APPDATA%\ptt-agent\config.toml`

See [`config.example.toml`](config.example.toml) for all options:
- Change the hotkey (`ctrl_r`, `alt_r`, `f9`, etc.) or switch `mode = "hold"` to `"toggle"`.
- Pick a local model (`tiny.en`, `base.en`, `small.en`, `large-v3-turbo`).
- Enable `auto_enter = true` if you want prompts sent immediately after release.
- Switch to Groq/OpenAI API for ultra-low latency on older CPUs:
  ```toml
  [transcription]
  backend = "api"
  ```
  and export `GROQ_API_KEY` (or `OPENAI_API_KEY`).

## Voice to Board

A second key can post what you say to a GitHub issue instead of pasting it, for a thread where Claude and Gemini both answer (a `duet` script watching that issue). It is off until you set `repo`:

```toml
[board]
key = "ctrl_r"
repo = "you/private-repo"
issue = 12
```

Hold **Right Ctrl** and start with a name, or with no name to ask both:

| You say | Posted |
|---|---|
| "Is the save system safe?" | `both: Is the save system safe?` |
| "Gemini, check that against the docs" | `gemini: check that against the docs` |
| "Both build, add the retry" | `both build: add the retry` |
| "Reset" | `reset:` |

It posts as soon as you release the key, with no review step, using the GitHub CLI (`gh auth login` once). Use a private repo.

## Useful Commands

```bash
ptt-agent                        # Run the push-to-talk daemon
ptt-agent --list-mics            # List input microphones
ptt-agent --init-config          # Create default config.toml
ptt-agent --test-transcribe a.wav # Test transcription on a 16-bit WAV file
```

## Troubleshooting

- **Linux Wayland:** Global hotkeys via `pynput` require X11 (or XWayland). On pure Wayland compositors, consider running under an X11 session or binding a compositor shortcut.
- **First run download:** The first time you run local mode, `faster-whisper` downloads the selected model (~145 MB for `base.en`) into your Hugging Face cache; subsequent startups take ~1 second.
