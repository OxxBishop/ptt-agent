"""CLI and push-to-talk daemon entry point."""

from __future__ import annotations

import argparse
from pathlib import Path
import queue
import shutil
import sys
import threading
import time

from pynput import keyboard

from ptt_agent.audio import AudioRecorder, list_input_devices, load_wav_float32, play_cue
from ptt_agent.board import BoardPoster
from ptt_agent.config import Config, default_config_path, load_config
from ptt_agent.inject import TextInjector
from ptt_agent.transcribe import create_transcriber

KEY_MAP: dict[str, keyboard.Key] = {
    "ctrl_r": keyboard.Key.ctrl_r,
    "ctrl_l": keyboard.Key.ctrl_l,
    "alt_r": keyboard.Key.alt_r,
    "alt_l": keyboard.Key.alt_l,
    "shift_r": keyboard.Key.shift_r,
    "pause": keyboard.Key.pause,
    "scroll_lock": keyboard.Key.scroll_lock,
    "insert": keyboard.Key.insert,
    **{f"f{i}": getattr(keyboard.Key, f"f{i}") for i in range(1, 13)},
}


def _repo_example_config() -> Path | None:
    candidate = Path(__file__).resolve().parents[2] / "config.example.toml"
    return candidate if candidate.exists() else None


def init_config(target: Path) -> None:
    if target.exists():
        print(f"Config already exists at {target}")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    example = _repo_example_config()
    if example is not None:
        shutil.copyfile(example, target)
    else:
        target.write_text(
            '[hotkey]\nkey = "ctrl_r"\nmode = "hold"\n\n'
            '[transcription]\nbackend = "local"\nmodel = "base.en"\n',
            encoding="utf-8",
        )
    print(f"Wrote default config to {target}")


class PushToTalkDaemon:
    """Global hotkey -> record -> transcribe -> paste (or post to the board) state machine."""

    def __init__(self, cfg: Config) -> None:
        self._cfg = cfg
        self._paste_key = KEY_MAP[cfg.hotkey.key]
        self._board = BoardPoster(cfg.board) if cfg.board.repo else None
        self._board_key = KEY_MAP[cfg.board.key] if self._board else None
        if self._board:
            cfg.transcription.initial_prompt += " Claude, Gemini, both build."
        self._recorder = AudioRecorder(cfg.audio)
        print("Loading transcription engine...", flush=True)
        t0 = time.monotonic()
        self._transcriber = create_transcriber(cfg)
        print(f"Ready in {time.monotonic() - t0:.2f}s — {self._transcriber.description}", flush=True)
        self._injector = TextInjector(cfg.injection)

        self._lock = threading.Lock()
        self._active_key: keyboard.Key | None = None  # the hotkey being held, if any
        self._recording_key: keyboard.Key | None = None  # the hotkey that started the recording
        self._recording = False
        self._busy = False
        # Key events are handled off the listener thread: opening a microphone can take
        # long enough that Windows drops the key-release event if the hook is blocked.
        self._events: queue.SimpleQueue[tuple[keyboard.Key, bool]] = queue.SimpleQueue()

    def _start_recording(self) -> None:
        play_cue("start", self._cfg.audio.sound_cues)
        self._recorder.start()
        self._recording = True
        print("[rec] listening...", flush=True)

    def _stop_and_transcribe(self) -> None:
        self._recording = False
        self._busy = True
        audio = self._recorder.stop()
        play_cue("stop", self._cfg.audio.sound_cues)
        threading.Thread(target=self._process_audio, args=(audio, self._recording_key == self._board_key), daemon=True).start()

    def _process_audio(self, audio, to_board: bool = False) -> None:
        try:
            ok, reason = self._recorder.is_usable(audio)
            if not ok:
                print(f"[skip] {reason}", flush=True)
                return
            t0 = time.monotonic()
            text = self._transcriber.transcribe(audio, sample_rate=self._cfg.audio.sample_rate)
            dt = time.monotonic() - t0
            if not text:
                print(f"[empty] no speech detected ({dt:.2f}s)", flush=True)
                return
            print(f"[ok {dt:.2f}s] {text}", flush=True)
            if to_board and self._board:
                print(f"[board] {self._board.post(text)}", flush=True)
            else:
                self._injector.inject(text)
        except Exception as exc:
            play_cue("error", self._cfg.audio.sound_cues)
            print(f"[error] {exc}", file=sys.stderr, flush=True)
        finally:
            with self._lock:
                self._busy = False

    def _on_press(self, key: keyboard.Key | keyboard.KeyCode | None) -> None:
        if key is not None and key in (self._paste_key, self._board_key):
            self._events.put((key, True))

    def _on_release(self, key: keyboard.Key | keyboard.KeyCode | None) -> None:
        if key is not None and key in (self._paste_key, self._board_key):
            self._events.put((key, False))

    def _event_loop(self) -> None:
        while True:
            key, pressed = self._events.get()
            try:
                if pressed:
                    self._handle_press(key)
                else:
                    self._handle_release(key)
            except Exception as exc:  # e.g. microphone unplugged or in use
                play_cue("error", self._cfg.audio.sound_cues)
                print(f"[error] {exc}", file=sys.stderr, flush=True)

    def _handle_press(self, key: keyboard.Key) -> None:
        with self._lock:
            if self._active_key is not None:
                return  # OS key auto-repeat, or the other hotkey while one is held
            self._active_key = key
            if self._busy:
                return
            if self._cfg.hotkey.mode == "hold":
                if not self._recording:
                    self._recording_key = key
                    self._start_recording()
            else:  # toggle
                if not self._recording:
                    self._recording_key = key
                    self._start_recording()
                elif key == self._recording_key:
                    self._stop_and_transcribe()

    def _handle_release(self, key: keyboard.Key) -> None:
        with self._lock:
            if key != self._active_key:
                return
            self._active_key = None
            if self._cfg.hotkey.mode == "hold" and self._recording:
                self._stop_and_transcribe()

    def run(self) -> None:
        action = "Hold" if self._cfg.hotkey.mode == "hold" else "Tap"
        print(
            f"ptt-agent running. {action} [{self._cfg.hotkey.key}] to dictate. Press Ctrl+C to quit.",
            flush=True,
        )
        if self._board:
            b = self._cfg.board
            print(f"{action} [{b.key}] to post to {b.repo}#{b.issue}.", flush=True)
        threading.Thread(target=self._event_loop, daemon=True).start()
        with keyboard.Listener(on_press=self._on_press, on_release=self._on_release) as listener:
            try:
                listener.join()
            except KeyboardInterrupt:
                print("\nStopping ptt-agent.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ptt-agent",
        description="Push-to-talk voice dictation for prompting AI coding agents.",
    )
    parser.add_argument("--config", type=Path, default=None, help="Path to config.toml")
    parser.add_argument("--init-config", action="store_true", help="Write default config.toml and exit")
    parser.add_argument("--list-mics", action="store_true", help="List available input microphones and exit")
    parser.add_argument(
        "--test-transcribe",
        type=Path,
        default=None,
        help="Transcribe a 16-bit PCM WAV file using the configured backend and print the result",
    )
    args = parser.parse_args(argv)

    cfg_path = args.config or default_config_path()

    if args.init_config:
        init_config(cfg_path)
        return 0

    if args.list_mics:
        for idx, name, is_default in list_input_devices():
            marker = " (default)" if is_default else ""
            print(f"[{idx}] {name}{marker}")
        return 0

    cfg = load_config(cfg_path)

    if args.test_transcribe is not None:
        audio, sr = load_wav_float32(str(args.test_transcribe))
        transcriber = create_transcriber(cfg)
        t0 = time.monotonic()
        text = transcriber.transcribe(audio, sample_rate=sr)
        print(f"({transcriber.description}, {time.monotonic() - t0:.2f}s)")
        print(text)
        return 0

    daemon = PushToTalkDaemon(cfg)
    daemon.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
