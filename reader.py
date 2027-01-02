"""Get the text you're looking at: a selection, the clipboard or the focused window."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

LIMIT = 3000  # characters read aloud at most


class ReadError(Exception):
    pass


def _run(cmd: list[str], timeout: int = 30) -> str:
    if not shutil.which(cmd[0]):
        raise ReadError(f"{cmd[0]} isn't installed.")
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, errors="replace",
                                timeout=timeout)
    except (OSError, subprocess.SubprocessError) as error:
        raise ReadError(f"{cmd[0]} didn't work.") from error
    return result.stdout if result.returncode == 0 else ""


def selection() -> str:
    """Text currently highlighted with the mouse or keyboard."""
    return _run(["wl-paste", "--primary", "--no-newline", "--type", "text"])


def clipboard() -> str:
    return _run(["wl-paste", "--no-newline", "--type", "text"])


def window() -> str:
    """Screenshot the focused window and recognize its text. The image is deleted after."""
    try:
        info = json.loads(_run(["hyprctl", "activewindow", "-j"]))
        (x, y), (width, height) = info["at"], info["size"]
    except (ValueError, KeyError, TypeError) as error:
        raise ReadError("I can't tell which window is focused.") from error
    with tempfile.TemporaryDirectory() as folder:
        shot = str(Path(folder, "window.png"))
        # Twice the size helps OCR with small fonts.
        _run(["grim", "-s", "2", "-g", f"{x},{y} {width}x{height}", shot])
        if not Path(shot).exists():
            raise ReadError("I couldn't capture that window.")
        languages = _run(["tesseract", "--list-langs"]).split()
        wanted = "+".join(code for code in ("eng", "ara") if code in languages)
        if not wanted:
            raise ReadError("Tesseract has no English language data.")
        return _run(["tesseract", shot, "stdout", "-l", wanted], timeout=60)


def chunks(text: str, size: int = 250) -> list[str]:
    """Tidy the text and split it at sentence ends so it can be interrupted."""
    lines = [line.strip() for line in text[:LIMIT].splitlines()]
    # Drop lines that are only OCR noise from icons and borders.
    text = " ".join(line for line in lines if sum(c.isalnum() for c in line) >= 2)
    result: list[str] = []
    for sentence in re.split(r"(?<=[.!?؟])\s+", " ".join(text.split())):
        if result and len(result[-1]) + len(sentence) < size:
            result[-1] += " " + sentence
        else:
            result += [sentence[i:i + size] for i in range(0, len(sentence), size)]
    return result
