"""Microphone recording, WAV encoding, and subtle audio cues."""

from __future__ import annotations

import io
import threading
import wave

import numpy as np
import sounddevice as sd

from ptt_agent.config import AudioConfig


def resolve_input_device(device_spec: str) -> int | None:
    """Resolve empty string (default), numeric index, or substring device name."""
    if not device_spec:
        return None
    if device_spec.isdigit():
        return int(device_spec)
    needle = device_spec.lower()
    for idx, dev in enumerate(sd.query_devices()):
        if dev["max_input_channels"] > 0 and needle in dev["name"].lower():
            return idx
    raise ValueError(f"No input audio device matching {device_spec!r}.")


def list_input_devices() -> list[tuple[int, str, bool]]:
    default_in = sd.default.device[0] if isinstance(sd.default.device, (list, tuple)) else sd.default.device
    devices: list[tuple[int, str, bool]] = []
    for idx, dev in enumerate(sd.query_devices()):
        if dev["max_input_channels"] > 0:
            devices.append((idx, str(dev["name"]), idx == default_in))
    return devices


def to_wav_bytes(audio: np.ndarray, sample_rate: int = 16000) -> bytes:
    """Encode float32 mono audio [-1.0, 1.0] into 16-bit PCM WAV bytes."""
    clipped = np.clip(audio, -1.0, 1.0)
    pcm16 = (clipped * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())
    return buf.getvalue()


def load_wav_float32(path: str) -> tuple[np.ndarray, int]:
    """Load a mono/stereo 16-bit PCM WAV file as mono float32 in [-1.0, 1.0]."""
    with wave.open(path, "rb") as wf:
        channels = wf.getnchannels()
        sample_rate = wf.getframerate()
        sampwidth = wf.getsampwidth()
        if sampwidth != 2:
            raise ValueError(f"Only 16-bit PCM WAV files are supported (got {sampwidth * 8}-bit).")
        raw = wf.readframes(wf.getnframes())
    data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    return data, sample_rate


def play_cue(kind: str, enabled: bool = True) -> None:
    """Play a soft, non-blocking sine-wave tone so the user hears start/stop."""
    if not enabled:
        return
    freqs = {
        "start": (580.0, 740.0),
        "stop": (660.0, 480.0),
        "error": (320.0, 240.0),
    }
    f0, f1 = freqs.get(kind, (600.0, 600.0))
    sr = 22050
    duration = 0.055
    t = np.linspace(0.0, duration, int(sr * duration), endpoint=False, dtype=np.float32)
    freq_sweep = np.linspace(f0, f1, t.size, dtype=np.float32)
    phase = 2.0 * np.pi * np.cumsum(freq_sweep) / sr
    envelope = np.sin(np.pi * t / duration).astype(np.float32)
    tone = (0.12 * envelope * np.sin(phase)).astype(np.float32)
    try:
        sd.play(tone, samplerate=sr, blocking=False)
    except Exception:
        pass


class AudioRecorder:
    """Thread-safe 16kHz mono microphone recorder."""

    def __init__(self, cfg: AudioConfig) -> None:
        self._cfg = cfg
        self._device = resolve_input_device(cfg.device)
        self._lock = threading.Lock()
        self._chunks: list[np.ndarray] = []
        self._stream: sd.InputStream | None = None

    def _callback(self, indata: np.ndarray, frames: int, time_info: object, status: object) -> None:
        del frames, time_info, status
        with self._lock:
            if self._stream is not None:
                self._chunks.append(indata[:, 0].copy())

    def start(self) -> None:
        with self._lock:
            if self._stream is not None:
                return
            self._chunks = []
            self._stream = sd.InputStream(
                samplerate=self._cfg.sample_rate,
                channels=1,
                dtype="float32",
                device=self._device,
                callback=self._callback,
            )
            self._stream.start()

    def stop(self) -> np.ndarray:
        with self._lock:
            stream = self._stream
            self._stream = None
        if stream is not None:
            stream.stop()
            stream.close()
        with self._lock:
            chunks = self._chunks
            self._chunks = []
        if not chunks:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(chunks)

    def is_usable(self, audio: np.ndarray) -> tuple[bool, str]:
        if audio.size == 0:
            return False, "empty"
        duration_ms = (audio.size / self._cfg.sample_rate) * 1000.0
        if duration_ms < self._cfg.min_duration_ms:
            return False, f"too short ({duration_ms:.0f}ms)"
        if self._cfg.silence_rms_threshold > 0:
            rms = float(np.sqrt(np.mean(np.square(audio))))
            if rms < self._cfg.silence_rms_threshold:
                return False, f"silence (rms={rms:.4f})"
        return True, f"{duration_ms / 1000.0:.2f}s"
