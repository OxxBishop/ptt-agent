"""Speech-to-text backends: local faster-whisper and OpenAI-compatible HTTP API."""

from __future__ import annotations

import json
import os
from typing import Protocol
import urllib.error
import urllib.request
import uuid

import numpy as np

from ptt_agent.audio import to_wav_bytes
from ptt_agent.config import ApiConfig, Config, TranscriptionConfig


class Transcriber(Protocol):
    description: str

    def transcribe(self, audio: np.ndarray, sample_rate: int = 16000) -> str:
        ...


def _resolve_device_and_compute(device: str, compute_type: str) -> tuple[str, str]:
    resolved_device = device
    if resolved_device == "auto":
        try:
            import ctranslate2

            resolved_device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        except Exception:
            resolved_device = "cpu"

    resolved_compute = compute_type
    if resolved_compute == "auto":
        resolved_compute = "float16" if resolved_device == "cuda" else "int8"

    return resolved_device, resolved_compute


class LocalWhisperBackend:
    """Offline transcription via faster-whisper (CTranslate2)."""

    def __init__(self, cfg: TranscriptionConfig) -> None:
        from faster_whisper import WhisperModel

        device, compute_type = _resolve_device_and_compute(cfg.device, cfg.compute_type)
        self._cfg = cfg
        self.description = f"local faster-whisper ({cfg.model}, {device}/{compute_type})"
        self._model = WhisperModel(cfg.model, device=device, compute_type=compute_type)

    def transcribe(self, audio: np.ndarray, sample_rate: int = 16000) -> str:
        del sample_rate  # faster-whisper expects 16kHz float32 mono
        segments, _info = self._model.transcribe(
            audio,
            language=self._cfg.language or None,
            initial_prompt=self._cfg.initial_prompt or None,
            vad_filter=True,
            beam_size=5,
            condition_on_previous_text=False,
        )
        return " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()


def build_multipart_form(
    fields: dict[str, str],
    file_field: str,
    filename: str,
    file_bytes: bytes,
    content_type: str = "audio/wav",
) -> tuple[bytes, str]:
    """Build a standard multipart/form-data body using only Python stdlib."""
    boundary = f"----ptt-agent-{uuid.uuid4().hex}"
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n".encode("utf-8")
        )
    parts.append(
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n".encode("utf-8")
        + file_bytes
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


class ApiWhisperBackend:
    """OpenAI-compatible /audio/transcriptions HTTP backend (Groq, OpenAI, etc.)."""

    def __init__(self, api_cfg: ApiConfig, tr_cfg: TranscriptionConfig) -> None:
        self._api = api_cfg
        self._tr = tr_cfg
        self._api_key = os.environ.get(api_cfg.api_key_env, "").strip()
        if not self._api_key:
            raise RuntimeError(
                f"API backend selected, but environment variable {api_cfg.api_key_env!r} is not set."
            )
        self.description = f"API ({api_cfg.model} @ {api_cfg.endpoint})"

    def transcribe(self, audio: np.ndarray, sample_rate: int = 16000) -> str:
        wav_bytes = to_wav_bytes(audio, sample_rate=sample_rate)
        fields: dict[str, str] = {"model": self._api.model}
        if self._tr.language:
            fields["language"] = self._tr.language
        if self._tr.initial_prompt:
            fields["prompt"] = self._tr.initial_prompt

        body, content_type = build_multipart_form(
            fields=fields,
            file_field="file",
            filename="speech.wav",
            file_bytes=wav_bytes,
        )
        req = urllib.request.Request(
            self._api.endpoint,
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": content_type,
                "User-Agent": "ptt-agent/0.1.0",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self._api.timeout_seconds) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"Transcription API HTTP {exc.code}: {detail}") from exc
        return str(payload.get("text", "")).strip()


def create_transcriber(cfg: Config) -> Transcriber:
    if cfg.transcription.backend == "api":
        return ApiWhisperBackend(cfg.api, cfg.transcription)
    return LocalWhisperBackend(cfg.transcription)
