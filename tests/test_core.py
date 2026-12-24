"""Behavioral tests for ptt-agent core components."""

from __future__ import annotations

import io
from pathlib import Path
import wave

import numpy as np
import pytest

from ptt_agent.audio import AudioRecorder, load_wav_float32, to_wav_bytes
from ptt_agent.board import to_order
from ptt_agent.config import AudioConfig, Config, load_config, validate_config
from ptt_agent.inject import LINUX_TERMINAL_CLASSES, parse_wm_class
from ptt_agent.transcribe import build_multipart_form


def test_config_defaults_and_override(tmp_path: Path) -> None:
    cfg_file = tmp_path / "config.toml"
    cfg_file.write_text(
        '[hotkey]\nkey = "f9"\nmode = "toggle"\n'
        '[transcription]\nbackend = "api"\n'
        '[injection]\nauto_enter = true\n',
        encoding="utf-8",
    )
    cfg = load_config(cfg_file)
    assert cfg.hotkey.key == "f9"
    assert cfg.hotkey.mode == "toggle"
    assert cfg.transcription.backend == "api"
    assert cfg.injection.auto_enter is True


def test_config_rejects_invalid_hotkey() -> None:
    cfg = Config()
    cfg.hotkey.key = "not_a_real_key"
    with pytest.raises(ValueError, match="Unsupported hotkey.key"):
        validate_config(cfg)


def test_wav_roundtrip(tmp_path: Path) -> None:
    sr = 16000
    t = np.linspace(0.0, 0.25, sr // 4, endpoint=False, dtype=np.float32)
    tone = 0.5 * np.sin(2.0 * np.pi * 440.0 * t).astype(np.float32)

    raw = to_wav_bytes(tone, sample_rate=sr)
    with wave.open(io.BytesIO(raw), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getframerate() == sr
        assert wf.getsampwidth() == 2

    wav_path = tmp_path / "tone.wav"
    wav_path.write_bytes(raw)
    loaded, loaded_sr = load_wav_float32(str(wav_path))
    assert loaded_sr == sr
    assert loaded.shape == tone.shape
    assert np.allclose(loaded, tone, atol=1e-3)


def test_audio_usability_filters_short_and_silent() -> None:
    rec = AudioRecorder(AudioConfig(sample_rate=16000, min_duration_ms=250, silence_rms_threshold=0.01))
    ok, reason = rec.is_usable(np.zeros(1600, dtype=np.float32))
    assert not ok and "too short" in reason

    ok, reason = rec.is_usable(np.zeros(8000, dtype=np.float32))
    assert not ok and "silence" in reason

    loud = np.full(8000, 0.1, dtype=np.float32)
    ok, _ = rec.is_usable(loud)
    assert ok


def test_parse_wm_class_detects_terminals() -> None:
    out = 'WM_CLASS(STRING) = "gnome-terminal-server", "Gnome-terminal"'
    classes = parse_wm_class(out)
    assert classes & LINUX_TERMINAL_CLASSES

    browser = 'WM_CLASS(STRING) = "google-chrome", "Google-chrome"'
    assert not (parse_wm_class(browser) & LINUX_TERMINAL_CLASSES)


def test_build_multipart_form_contains_fields_and_file() -> None:
    body, content_type = build_multipart_form(
        fields={"model": "whisper-large-v3-turbo", "language": "en"},
        file_field="file",
        filename="speech.wav",
        file_bytes=b"RIFF....WAVE",
    )
    assert content_type.startswith("multipart/form-data; boundary=")
    assert b'name="model"\r\n\r\nwhisper-large-v3-turbo' in body
    assert b'filename="speech.wav"' in body
    assert b"RIFF....WAVE" in body


@pytest.mark.parametrize(
    ("spoken", "order"),
    [
        ("Is the save system safe?", "both: Is the save system safe?"),
        ("Gemini, check the docs.", "gemini: check the docs."),
        ("Cloud, what broke?", "claude: what broke?"),
        ("Both build, add the retry", "both build: add the retry"),
        ("Claude builds are slow", "claude: builds are slow"),
        ("Cloudflare is down", "both: Cloudflare is down"),
        ("Reset.", "reset:"),
        ("Reset the player's health", "both: Reset the player's health"),
    ],
)
def test_speech_becomes_a_board_order(spoken: str, order: str) -> None:
    assert to_order(spoken) == order


def test_name_alone_is_not_posted() -> None:
    with pytest.raises(ValueError, match="nothing to post"):
        to_order("Gemini.")


def test_board_config_is_off_by_default_and_checked_when_on(tmp_path: Path) -> None:
    example = Path(__file__).resolve().parents[1] / "config.example.toml"
    assert load_config(example).board.repo == ""

    cfg = Config()
    cfg.board.repo, cfg.board.issue = "me/private", 3
    validate_config(cfg)
    cfg.board.key = cfg.hotkey.key
    with pytest.raises(ValueError, match="different keys"):
        validate_config(cfg)
