"""Cross-platform clipboard-preserving text injection into the focused window."""

from __future__ import annotations

import re
import subprocess
import sys
import time

from pynput.keyboard import Controller, Key
import pyperclip

from ptt_agent.config import InjectionConfig

LINUX_TERMINAL_CLASSES = {
    "alacritty",
    "foot",
    "ghostty",
    "gnome-terminal",
    "gnome-terminal-server",
    "guake",
    "hyper",
    "kitty",
    "konsole",
    "lxterminal",
    "mate-terminal",
    "qterminal",
    "rio",
    "sakura",
    "st",
    "st-256color",
    "tabby",
    "terminator",
    "terminology",
    "tilix",
    "urxvt",
    "warp",
    "wezterm",
    "xfce4-terminal",
    "xterm",
    "yakuake",
}


def parse_wm_class(xprop_output: str) -> set[str]:
    """Extract lowercase class names from `xprop -id <id> WM_CLASS` output."""
    return {m.lower() for m in re.findall(r'"([^"]+)"', xprop_output)}


def is_linux_terminal_focused() -> bool:
    """Best-effort X11 check to choose Ctrl+Shift+V (terminals) vs Ctrl+V (GUI apps)."""
    if not sys.platform.startswith("linux"):
        return False
    try:
        active = subprocess.run(
            ["xprop", "-root", "_NET_ACTIVE_WINDOW"],
            capture_output=True,
            text=True,
            timeout=0.5,
            check=False,
        )
        match = re.search(r"0x[0-9a-fA-F]+", active.stdout)
        if not match or match.group(0) == "0x0":
            return False
        wm_class = subprocess.run(
            ["xprop", "-id", match.group(0), "WM_CLASS"],
            capture_output=True,
            text=True,
            timeout=0.5,
            check=False,
        )
        classes = parse_wm_class(wm_class.stdout)
        return bool(classes & LINUX_TERMINAL_CLASSES)
    except Exception:
        return False


class TextInjector:
    """Pastes transcribed text into the active window while preserving clipboard."""

    def __init__(self, cfg: InjectionConfig) -> None:
        self._cfg = cfg
        self._keyboard = Controller()

    def inject(self, text: str) -> None:
        cleaned = text.strip()
        if not cleaned:
            return
        if self._cfg.trailing_space:
            cleaned += " "

        previous_clipboard: str | None = None
        if self._cfg.restore_clipboard:
            try:
                previous_clipboard = pyperclip.paste()
            except Exception:
                previous_clipboard = None

        pyperclip.copy(cleaned)
        time.sleep(0.03)

        use_shift = is_linux_terminal_focused()
        if use_shift:
            with self._keyboard.pressed(Key.ctrl, Key.shift):
                self._keyboard.tap("v")
        else:
            with self._keyboard.pressed(Key.ctrl):
                self._keyboard.tap("v")

        if self._cfg.auto_enter:
            # Terminal apps treat an Enter that arrives right behind a paste as part of the
            # pasted text (a new line), so let the paste settle before submitting.
            time.sleep(max(self._cfg.enter_delay_ms, 30) / 1000.0)
            self._keyboard.press(Key.enter)
            time.sleep(0.03)
            self._keyboard.release(Key.enter)

        if self._cfg.restore_clipboard and previous_clipboard is not None:
            time.sleep(max(self._cfg.restore_delay_ms, 50) / 1000.0)
            try:
                pyperclip.copy(previous_clipboard)
            except Exception:
                pass
