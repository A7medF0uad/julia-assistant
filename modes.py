"""One-phrase modes. Each one is undone by "end mode"."""
from __future__ import annotations

import os
import re
import shutil
import subprocess

import assistant as a
import tools
import work

SINK = "@DEFAULT_AUDIO_SINK@"
# quiet: captions only. name: voice commands need "Julia". dnd: hide notifications.
# open: apps to start. awake: no idle sleep. offline: speech never leaves the laptop.
MODES = {
    "study": {"dnd": True, "name": True, "timer": 25 * 60},
    "meeting": {"dnd": True, "name": True, "quiet": True, "pause": True},
    "movie": {"dnd": True, "name": True, "quiet": True, "pause": True},
    "night": {"brightness": "25%", "volume": "30%"},
    "battery saver": {"brightness": "30%", "pause": True},
    "quiet": {"quiet": True},
    "data": {"dnd": True, "open": ("code",)},
    "training": {"dnd": True, "quiet": True, "awake": True},
    "pentest": {"dnd": True, "name": True, "quiet": True, "offline": True, "open": ("terminal",)},
    "report": {"dnd": True, "name": True, "quiet": True, "offline": True, "timer": 45 * 60},
}
_current = ""
_old_volume: str | None = None
_awake: subprocess.Popen | None = None
_old_stt: str | None = None


def current() -> dict:
    return MODES.get(_current, {})


def needs_name() -> bool:
    return current().get("name", False)


# In quiet modes she shows captions but makes no sound.
_neural_speak = a.neural_speak


def neural_speak(message: str) -> bool:
    return True if current().get("quiet") else _neural_speak(message)


a.neural_speak = neural_speak


def _run(*cmd: str) -> str | None:
    """Output of a command, or None if it's missing or failed."""
    if not shutil.which(cmd[0]):
        return None
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def start(name: str) -> None:
    global _current, _old_volume, _awake, _old_stt
    if _current:
        stop(announce=False)
    mode, failed = MODES[name], []
    if mode.get("pause") and shutil.which("cliamp"):
        _run("cliamp", "pause")  # fails harmlessly when nothing is playing
    if level := mode.get("brightness"):
        if _run("brightnessctl", "-s") is None or _run("brightnessctl", "set", level) is None:
            failed.append("brightness")
    if level := mode.get("volume"):
        found = re.search(r"[\d.]+", _run("wpctl", "get-volume", SINK) or "")
        _old_volume = found[0] if found else None
        if _run("wpctl", "set-volume", SINK, level) is None:
            failed.append("volume")
    if mode.get("dnd") and _run("makoctl", "mode", "-a", "do-not-disturb") is None:
        failed.append("do not disturb")
    if mode.get("awake"):
        if shutil.which("systemd-inhibit"):
            _awake = subprocess.Popen(["systemd-inhibit", "--what=idle:sleep",
                                       "--why=Julia training mode", "sleep", "infinity"])
        else:
            failed.append("sleep settings")
    if mode.get("offline"):
        _old_stt = os.environ.get("JULIA_STT")
        os.environ["JULIA_STT"] = "offline"
    for app in mode.get("open", ()):
        a.open_app(app)
    note = f" I couldn't change {' or '.join(failed)}." if failed else ""
    a.speak(f"{name.capitalize()} mode on.{note}")
    _current = name  # set after speaking, so you hear the confirmation
    if seconds := mode.get("timer"):
        tools.add_reminder(seconds, f"{name.capitalize()} session done. Take a break.")


def stop(announce: bool = True) -> None:
    global _current, _old_volume, _awake
    mode, _current = current(), ""
    if "brightness" in mode:
        _run("brightnessctl", "-r")
    if _old_volume:
        _run("wpctl", "set-volume", SINK, _old_volume)
        _old_volume = None
    if mode.get("dnd"):
        _run("makoctl", "mode", "-r", "do-not-disturb")
    if _awake:
        _awake.terminate()
        _awake = None
    if mode.get("offline"):
        if _old_stt is None:
            os.environ.pop("JULIA_STT", None)
        else:
            os.environ["JULIA_STT"] = _old_stt
    if announce:
        a.speak("Back to normal." if mode else "No mode is on.")


def handle(clean: str) -> bool:
    """Returns False if the phrase isn't a mode or work command."""
    if work.handle(clean):
        return True
    key = " ".join(clean.lower().replace(",", " ").split())
    if m := re.fullmatch(r"(?:(?:start|turn on) )?(.+?) mode(?: on)?", key):
        if m[1] in MODES:
            start(m[1])
            return True
    if key in {"end mode", "stop mode", "exit mode", "mode off"}:
        stop()
    elif key in {"what mode", "which mode", "current mode"}:
        a.speak(f"{_current.capitalize()} mode is on." if _current else "No mode is on.")
    elif key in {"list modes", "modes"}:
        a.speak("Modes: " + ", ".join(MODES) + ".")
    else:
        return False
    return True
