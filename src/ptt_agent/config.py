"""Configuration loading and validation for ptt-agent."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import sys
import tomllib

VALID_MODES = {"hold", "toggle"}
VALID_BACKENDS = {"local", "api"}
VALID_AGENTS = {"both", "claude", "gemini"}
VALID_KEYS = {
    "ctrl_r",
    "ctrl_l",
    "alt_r",
    "alt_l",
    "shift_r",
    "pause",
    "scroll_lock",
    "insert",
    *(f"f{i}" for i in range(1, 13)),
}


@dataclass(slots=True)
class HotkeyConfig:
    key: str = "shift_r"
    mode: str = "hold"


@dataclass(slots=True)
class AudioConfig:
    sample_rate: int = 16000
    device: str = ""
    min_duration_ms: int = 250
    silence_rms_threshold: float = 0.003
    sound_cues: bool = True


@dataclass(slots=True)
class TranscriptionConfig:
    backend: str = "local"
    model: str = "base.en"
    device: str = "auto"
    compute_type: str = "auto"
    language: str = "en"
    initial_prompt: str = (
        "Software engineering prompt: git, GitHub, TypeScript, JavaScript, "
        "Python, API, CLI, JSON, SQL, Docker, pytest, npm, refactor, async, regex."
    )


@dataclass(slots=True)
class ApiConfig:
    endpoint: str = "https://api.groq.com/openai/v1/audio/transcriptions"
    model: str = "whisper-large-v3-turbo"
    api_key_env: str = "GROQ_API_KEY"
    timeout_seconds: int = 20


@dataclass(slots=True)
class InjectionConfig:
    auto_enter: bool = True
    enter_delay_ms: int = 400
    restore_clipboard: bool = True
    restore_delay_ms: int = 150
    trailing_space: bool = False


@dataclass(slots=True)
class BoardConfig:
    """Second hotkey that posts to a GitHub issue. Off while `repo` is empty."""

    key: str = "ctrl_r"
    repo: str = ""
    issue: int = 0
    default_agent: str = "both"


@dataclass(slots=True)
class Config:
    hotkey: HotkeyConfig = field(default_factory=HotkeyConfig)
    audio: AudioConfig = field(default_factory=AudioConfig)
    transcription: TranscriptionConfig = field(default_factory=TranscriptionConfig)
    api: ApiConfig = field(default_factory=ApiConfig)
    injection: InjectionConfig = field(default_factory=InjectionConfig)
    board: BoardConfig = field(default_factory=BoardConfig)


def default_config_path() -> Path:
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
        return base / "ptt-agent" / "config.toml"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "ptt-agent" / "config.toml"


def _merge(dc_instance: object, section: dict) -> None:
    for key, value in section.items():
        if hasattr(dc_instance, key):
            setattr(dc_instance, key, value)


def validate_config(cfg: Config) -> None:
    if cfg.hotkey.key not in VALID_KEYS:
        raise ValueError(
            f"Unsupported hotkey.key={cfg.hotkey.key!r}. "
            f"Choose one of: {', '.join(sorted(VALID_KEYS))}"
        )
    if cfg.hotkey.mode not in VALID_MODES:
        raise ValueError(
            f"Unsupported hotkey.mode={cfg.hotkey.mode!r}. Choose 'hold' or 'toggle'."
        )
    if cfg.transcription.backend not in VALID_BACKENDS:
        raise ValueError(
            f"Unsupported transcription.backend={cfg.transcription.backend!r}. "
            "Choose 'local' or 'api'."
        )
    if cfg.audio.sample_rate <= 0:
        raise ValueError("audio.sample_rate must be positive.")
    if cfg.board.repo:
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", cfg.board.repo):
            raise ValueError(f"board.repo={cfg.board.repo!r} must look like 'owner/repo'.")
        if type(cfg.board.issue) is not int or cfg.board.issue <= 0:
            raise ValueError("board.issue must be the number of the issue to post to.")
        if cfg.board.key not in VALID_KEYS:
            raise ValueError(f"Unsupported board.key={cfg.board.key!r}.")
        if cfg.board.key == cfg.hotkey.key:
            raise ValueError("board.key and hotkey.key must be different keys.")
        if cfg.board.default_agent not in VALID_AGENTS:
            raise ValueError("board.default_agent must be 'both', 'claude' or 'gemini'.")


def load_config(path: Path | None = None) -> Config:
    cfg = Config()
    target = path or default_config_path()
    if target.exists():
        with target.open("rb") as fh:
            data = tomllib.load(fh)
        for name in ("hotkey", "audio", "transcription", "api", "injection", "board"):
            if isinstance(data.get(name), dict):
                _merge(getattr(cfg, name), data[name])
    validate_config(cfg)
    return cfg
