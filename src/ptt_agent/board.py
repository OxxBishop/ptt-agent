"""Post dictated text to a GitHub issue as an order for Claude and/or Gemini (see `duet`)."""

from __future__ import annotations

import json
import re
import subprocess

from ptt_agent.config import BoardConfig

# How Whisper tends to hear the names when they open a sentence.
_NAMES = {
    "both": "both",
    "claude": "claude",
    "claud": "claude",
    "clawed": "claude",
    "cloud": "claude",
    "gemini": "gemini",
}
_ORDER = re.compile(rf"^({'|'.join(_NAMES)})\b(\s+build\b)?[\s,.:;!-]*(.*)$", re.IGNORECASE | re.DOTALL)


def to_order(text: str, default: str = "both") -> str:
    """'Gemini, check the docs' -> 'gemini: check the docs'. No name means `default`."""
    text = text.strip()
    if re.fullmatch(r"reset[\s.!]*", text, re.IGNORECASE):
        return "reset:"
    match = _ORDER.match(text)
    if not match:
        return f"{default}: {text}"
    name, build, rest = match.groups()
    if not rest.strip():
        raise ValueError(f"heard only {text!r}, nothing to post")
    return f"{_NAMES[name.lower()]}{' build' if build else ''}: {rest.strip()}"


class BoardPoster:
    """Sends orders with the GitHub CLI, so no token is stored here."""

    def __init__(self, cfg: BoardConfig) -> None:
        self._cfg = cfg

    def post(self, text: str) -> str:
        order = to_order(text, self._cfg.default_agent)
        path = f"repos/{self._cfg.repo}/issues/{self._cfg.issue}/comments"
        try:
            done = subprocess.run(
                ["gh", "api", "-X", "POST", path, "--input", "-", "-q", ".html_url"],
                input=json.dumps({"body": order}),
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
                check=False,
            )
        except FileNotFoundError:
            raise RuntimeError("the GitHub CLI (gh) is not installed or not on PATH") from None
        if done.returncode != 0:
            raise RuntimeError(f"could not post to the board: {done.stderr.strip() or done.stdout.strip()}")
        return f"{order}\n        {done.stdout.strip()}"
