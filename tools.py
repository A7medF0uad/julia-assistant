"""Screenshots, recordings, reminders, to-dos, a calculator and volume/brightness."""
from __future__ import annotations

import ast
import json
import operator
import re
import shutil
import signal
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

import assistant as a

SHOTS = Path.home() / "Pictures/Screenshots"
VIDEOS = Path.home() / "Videos/Recordings"
VOICE_NOTES = Path.home() / "Documents/VoiceNotes"
TODOS = Path.home() / ".julia_todos.txt"

STOP_SCREEN = {"stop recording", "stop screen recording", "stop the recording"}
STOP_VOICE = {"stop recording", "stop voice note", "stop the voice note", "save voice note",
              "stop sound note", "stop the recording"}
# Allowed without her name even while music or a voice note is running.
CONTROL_PHRASES = STOP_SCREEN | STOP_VOICE | {"volume up", "volume down", "mute", "unmute"}

_jobs: dict[str, tuple[subprocess.Popen, Path]] = {}  # "screen" / "voice"
_timers: list[threading.Timer] = []


def recording_voice() -> bool:
    return "voice" in _jobs and _jobs["voice"][0].poll() is None


def _stamp(folder: Path, suffix: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{datetime.now():%Y-%m-%d_%H-%M-%S}{suffix}"


def _ok(cmd: list[str], **options) -> bool:
    if not shutil.which(cmd[0]):
        return False
    try:
        return subprocess.run(cmd, timeout=options.pop("timeout", 10), **options).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _hypr(what: str):
    try:
        out = subprocess.run(["hyprctl", what, "-j"], capture_output=True, text=True, timeout=5)
        return json.loads(out.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


# ------------------------------------------------------------- screenshots

def screenshot(kind: str) -> None:
    if not shutil.which("grim"):
        return a.speak("Install grim to take screenshots.")
    a.set_waves("hide")  # keep the glow and captions out of the picture
    time.sleep(0.4)
    path = _stamp(SHOTS, ".png")
    geometry: list[str] = []
    if kind == "window":
        info = _hypr("activewindow")
        if not info or "at" not in info:
            return a.speak("I can't tell which window is focused.")
        geometry = ["-g", "{},{} {}x{}".format(*info["at"], *info["size"])]
    elif kind == "area":
        if not shutil.which("slurp"):
            return a.speak("Install slurp to select an area.")
        try:
            chosen = subprocess.run(["slurp"], capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired:
            return a.speak("Screenshot cancelled.")
        if chosen.returncode != 0:
            return a.speak("Screenshot cancelled.")
        geometry = ["-g", chosen.stdout.strip()]
    if not _ok(["grim", *geometry, str(path)]):
        return a.speak("The screenshot failed.")
    if shutil.which("wl-copy"):
        with path.open("rb") as image:
            _ok(["wl-copy", "--type", "image/png"], stdin=image)
    print(f"Saved {path}")
    a.speak("Screenshot saved and copied.")


# ------------------------------------------------------------- recordings

def _spawn(cmd: list[str]) -> subprocess.Popen | None:
    """Start a recorder and make sure it didn't quit straight away."""
    if not shutil.which(cmd[0]):
        return None
    process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               start_new_session=True)
    try:
        process.wait(timeout=0.8)
    except subprocess.TimeoutExpired:
        return process
    return None


def start_screen(with_mic: bool = False) -> None:
    if "screen" in _jobs and _jobs["screen"][0].poll() is None:
        return a.speak("I'm already recording the screen.")
    path = _stamp(VIDEOS, ".mp4")
    monitors = _hypr("monitors") or []
    monitor = next((m["name"] for m in monitors if m.get("focused")), "screen")
    audio = "default_output|default_input" if with_mic else "default_output"
    a.speak("Recording the screen. Say stop recording when you're done.")
    process = (_spawn(["gpu-screen-recorder", "-w", monitor, "-f", "60", "-a", audio,
                       "-o", str(path)])
               or _spawn(["wf-recorder", *(["--audio"] if with_mic else []), "-f", str(path)]))
    if process is None:
        return a.speak("I couldn't start recording. Check gpu-screen-recorder or wf-recorder.")
    _jobs["screen"] = (process, path)


def start_voice() -> None:
    if recording_voice():
        return a.speak("A voice note is already recording.")
    path = _stamp(VOICE_NOTES, ".wav")
    a.speak("Recording a voice note. Say stop recording to save it.")
    process = _spawn(["pw-record", str(path)])
    if process is None:
        return a.speak("I couldn't start the recorder.")
    _jobs["voice"] = (process, path)


def _finish(kind: str) -> Path | None:
    job = _jobs.pop(kind, None)
    if job is None:
        return None
    process, path = job
    if process.poll() is None:
        process.send_signal(signal.SIGINT)  # lets it close the file properly
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
    return path if path.exists() else None


def stop(kinds: tuple[str, ...]) -> None:
    active = [k for k in kinds if k in _jobs]
    if not active:
        return a.speak("Nothing is recording.")
    for kind in active:
        path = _finish(kind)
        if path:
            print(f"Saved {path}")
        a.speak("Recording saved." if path else "The recording failed.")


def stop_all() -> None:
    for kind in list(_jobs):
        _finish(kind)


# Never leave a recorder running after Julia quits.
_shutdown = a.shutdown


def shutdown() -> None:
    stop_all()
    _shutdown()


a.shutdown = shutdown

# No listening chime in the middle of a recording.
_beep = a.beep


def beep() -> None:
    if not _jobs:
        _beep()


a.beep = beep


# ------------------------------------------------------------- reminders and to-dos

NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
           "seven": 7, "eight": 8, "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20,
           "twenty five": 25, "thirty": 30, "forty five": 45, "sixty": 60}
UNITS = {"second": 1, "minute": 60, "hour": 3600}
_AMOUNT = r"(\d+|" + "|".join(sorted(NUMBERS, key=len, reverse=True)) + r")\s+(second|minute|hour)s?"


def parse_reminder(key: str) -> tuple[int, str] | None:
    """(seconds, message) for timers, reminders and focus sessions."""
    key = key.replace("-", " ")
    if m := re.fullmatch(r"(?:set )?(?:a |an )?(?:timer|alarm)(?: for| in)? " + _AMOUNT, key):
        amount, unit, message = m[1], m[2], "Your timer is done."
    elif m := re.fullmatch(r"remind me (?:in|after) " + _AMOUNT + r"(?: to (.+))?", key):
        amount, unit, message = m[1], m[2], f"Reminder: {m[3] or 'time is up'}."
    elif m := re.fullmatch(r"remind me to (.+?) (?:in|after) " + _AMOUNT, key):
        amount, unit, message = m[2], m[3], f"Reminder: {m[1]}."
    elif m := re.fullmatch(r"(?:start )?focus(?: mode| session)?(?: for " + _AMOUNT + r")?", key):
        amount, unit, message = m[1] or "25", m[2] or "minute", "Focus session done. Take a break."
    else:
        return None
    number = int(amount) if amount.isdigit() else NUMBERS[amount]
    return number * UNITS[unit], message


def add_reminder(seconds: int, message: str) -> None:
    timer = threading.Timer(seconds, lambda: a.speak(message))
    timer.daemon = True
    timer.start()
    _timers.append(timer)
    a.speak(f"Set for {seconds // 3600} hours." if seconds % 3600 == 0 and seconds else
            f"Set for {seconds // 60} minutes." if seconds % 60 == 0 and seconds else
            f"Set for {seconds} seconds.")


def cancel_reminders() -> None:
    for timer in _timers:
        timer.cancel()
    _timers.clear()
    a.speak("All timers and reminders cancelled.")


def todos() -> list[str]:
    try:
        return TODOS.read_text("utf-8").splitlines()
    except OSError:
        return []


def save_todos(items: list[str]) -> None:
    TODOS.write_text("".join(item + "\n" for item in items), "utf-8")


# ------------------------------------------------------------- calculator

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Mod: operator.mod, ast.USub: operator.neg}


def calculate(text: str) -> float | None:
    """Arithmetic only: never uses eval, so dictated text can't run code."""
    for words, symbol in (("multiplied by", "*"), ("times", "*"), ("divided by", "/"),
                          ("over", "/"), ("plus", "+"), ("minus", "-"), ("percent of", "/100*")):
        text = re.sub(rf"\b{words}\b", symbol, text)
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text).replace("%", "/100*").replace("×", "*")
    text = re.sub(r"(?<=\d)\s*x\s*(?=\d)", "*", text).rstrip(" ?=")

    def walk(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](walk(node.left), walk(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](walk(node.operand))
        raise ValueError

    try:
        return walk(ast.parse(text.strip(), mode="eval").body) if len(text) < 100 else None
    except (SyntaxError, ValueError, ZeroDivisionError, RecursionError, OverflowError):
        return None


# ------------------------------------------------------------- router

def _system(cmd: list[str], done: str) -> None:
    a.speak(done if _ok(cmd) else f"I couldn't do that. Check {cmd[0]}.")


def handle(clean: str) -> bool:
    """Run a productivity command. Returns False if the phrase isn't one."""
    key = " ".join(clean.lower().replace(",", " ").split())
    sink = "@DEFAULT_AUDIO_SINK@"
    if m := re.fullmatch(r"(?:take (?:a )?)?screen ?shot(?: of)?(?: (?:the |this )?(window|area|selection|screen))?", key):
        screenshot({"window": "window", "area": "area", "selection": "area"}.get(m[1], "screen"))
    elif m := re.fullmatch(r"(?:start )?(?:record(?:ing)?(?: the| my)? screen|screen record(?:ing)?)( with (?:mic|microphone|voice|sound))?", key):
        start_screen(with_mic=bool(m[1]))
    elif re.fullmatch(r"(?:take|record|start)(?: a)? (?:voice|sound|audio) (?:note|memo)|record (?:my )?voice", key):
        start_voice()
    elif key in STOP_SCREEN | STOP_VOICE:
        stop(tuple(k for k, words in (("screen", STOP_SCREEN), ("voice", STOP_VOICE)) if key in words))
    elif reminder := parse_reminder(key):
        add_reminder(*reminder)
    elif key in {"cancel timer", "cancel timers", "cancel reminders", "cancel the timer"}:
        cancel_reminders()
    elif m := re.match(r"(?:add (?:a )?(?:task|to ?do)|to ?do)[ :]+(.+)", clean, re.I):
        save_todos([*todos(), m[1]])
        a.speak("Added to your to do list.")
    elif key in {"my tasks", "list tasks", "read my tasks", "my to do list", "read my to do list"}:
        items = todos()
        a.speak("; ".join(f"{i}: {t}" for i, t in enumerate(items, 1)) if items else "Your list is empty.")
    elif m := re.fullmatch(r"(?:done|finish|complete|remove) task (\w+)", key):
        items = todos()
        number = int(m[1]) if m[1].isdigit() else NUMBERS.get(m[1], 0)
        if 1 <= number <= len(items):
            finished = items.pop(number - 1)
            save_todos(items)
            a.speak(f"Done: {finished}.")
        else:
            a.speak("There's no task with that number.")
    elif (m := re.match(r"(?:calculate|what is|what's|how much is)\s+(.+)", key)) and (
            result := calculate(m[1])) is not None:
        a.speak(f"That's {round(result, 6):g}.")
    elif key in {"volume up", "volume down"}:
        _system(["wpctl", "set-volume", "-l", "1.0", sink, "10%+" if key.endswith("up") else "10%-"], "Done.")
    elif key in {"mute", "unmute"}:
        _system(["wpctl", "set-mute", sink, "1" if key == "mute" else "0"], "Done.")
    elif key in {"brightness up", "brightness down"}:
        _system(["brightnessctl", "set", "10%+" if key.endswith("up") else "10%-"], "Done.")
    else:
        return False
    return True
