"""Window control, text help from the local AI, logs and diagnostics."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import urllib.request
from datetime import datetime
from pathlib import Path
import re

import assistant as a
import reader
import tools

LOG_DIR = Path.home() / "Documents/DailyLog"
SCRATCH = Path.home() / ".julia_scratch.md"
NOTES = Path.home() / ".julia_notes.txt"
_paused_until = 0.0


def paused() -> bool:
    return time.monotonic() < _paused_until


def _run(*cmd: str) -> str | None:
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def dispatch(lua: str, *classic: str) -> bool:
    """Newer Hyprland takes Lua; older versions take the classic form."""
    return (_run("hyprctl", "dispatch", lua) == "ok"
            or _run("hyprctl", "dispatch", *classic) == "ok")


def focus_window(query: str) -> bool:
    try:
        windows = json.loads(_run("hyprctl", "clients", "-j") or "[]")
    except ValueError:
        return False
    wanted = query.lower()
    for w in windows:
        if wanted in f"{w.get('class', '')} {w.get('title', '')}".lower():
            target = f"address:{w['address']}"
            return dispatch(f'hl.dsp.focus({{ window = "{target}" }})', "focuswindow", target)
    return False


def ask_ai(instruction: str, text: str) -> str | None:
    """One question to the local model. The text never leaves the laptop."""
    body = {"model": os.getenv("JULIA_MODEL", "llama3.2:1b"), "stream": False,
            "prompt": f"{instruction}\n\n{text[:4000]}", "options": {"num_predict": 300}}
    request = urllib.request.Request("http://localhost:11434/api/generate",
                                     json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=120) as reply:
            return json.load(reply)["response"].strip() or None
    except (OSError, ValueError, KeyError):
        return None


def on_selection(instruction: str) -> None:
    """Run the AI on highlighted text, copy the answer and read it."""
    try:
        text = reader.selection().strip()
    except reader.ReadError as error:
        return a.speak(str(error))
    if not text:
        return a.speak("Select some text first.")
    answer = ask_ai(instruction, text)
    if answer is None:
        return a.speak("The local AI didn't answer. Check Ollama.")
    print(answer)
    if shutil.which("wl-copy"):
        subprocess.run(["wl-copy"], input=answer, text=True, timeout=5)
    a.speak(f"Copied. {answer[:300]}")


def append(path: Path, line: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(line + "\n")


def doctor() -> str:
    needed = ["hyprctl", "wtype", "wl-copy", "grim", "slurp", "tesseract", "cliamp", "mpv",
              "gpu-screen-recorder", "pw-record", "wpctl", "brightnessctl", "adb", "ollama"]
    missing = [tool for tool in needed if not shutil.which(tool)]
    voice = Path.home() / ".local/share/julia-voice/bin/python"
    if not voice.exists():
        missing.append("julia-voice environment")
    return "Missing: " + ", ".join(missing) if missing else "All tools are installed."


ACTIONS = {
    "summarize": "Summarize this in three short sentences.",
    "summarise": "Summarize this in three short sentences.",
    "explain": "Explain this error or text, give the likely cause and a fix.",
    "fix": "Correct the grammar. Reply with only the corrected text.",
    "translate": "Translate this to English, or to Arabic if it is already English. "
                 "Reply with only the translation.",
}


def handle(assistant, clean: str) -> bool:
    """Returns False if the phrase isn't one of these commands."""
    global _paused_until
    key = " ".join(clean.lower().replace(",", " ").split())
    # Speech writes "work Space two"; make it "workspace 2".
    said = {**tools.NUMBERS, "to": 2, "too": 2, "for": 4}
    key = re.sub(r"\bwork ?space (\w+)", lambda m: f"workspace {said.get(m[1], m[1])}", key)
    key = re.sub(r"^(?:open|show) (?=workspace \d)", "go to ", key)
    if m := re.fullmatch(r"(summari[sz]e|explain|fix|translate) (?:this|the selection|selection|selected text|this error)", key):
        on_selection(ACTIONS[m[1]])
    elif m := re.fullmatch(r"(?:switch to|go to|focus) (?:window )?(.+)", key):
        number = re.fullmatch(r"workspace (\d+)", m[1])
        ok = (dispatch(f'hl.dsp.focus({{ workspace = "{number[1]}" }})', "workspace", number[1])
              if number else focus_window(m[1]))
        a.speak("Done." if ok else f"I couldn't find {m[1]}.")
    elif m := re.fullmatch(r"move (?:this |window )?to workspace (\d+)", key):
        ok = dispatch(f'hl.dsp.window.move({{ workspace = "{m[1]}" }})', "movetoworkspace", m[1])
        a.speak("Moved." if ok else "I couldn't move it.")
    elif key in {"toggle floating", "toggle fullscreen"}:
        ok = (dispatch('hl.dsp.window.float({ action = "toggle" })', "togglefloating")
              if "float" in key else dispatch("hl.dsp.window.fullscreen()", "fullscreen"))
        a.speak("Done." if ok else "I couldn't do that.")
    elif m := re.match(r"(?:daily log|log entry)[ :,]+(.+)", clean, re.I):
        append(LOG_DIR / f"{datetime.now():%Y-%m-%d}.md", f"- {datetime.now():%H:%M} {m[1]}")
        a.speak("Logged.")
    elif m := re.match(r"scratch ?pad[ :,]+(.+)", clean, re.I):
        append(SCRATCH, f"- {datetime.now():%Y-%m-%d %H:%M} {m[1]}")
        a.speak("Saved to the scratchpad.")
    elif m := re.fullmatch(r"search (?:my )?notes (?:for )?(.+)", key):
        notes = NOTES.read_text("utf-8").splitlines() if NOTES.exists() else []
        found = [n for n in notes if m[1] in n.lower()]
        a.speak("; ".join(found[-5:]) if found else "No matching notes.")
    elif key in {"git status", "project status"}:
        status = _run("git", "-C", str(Path(__file__).parent), "status", "--short", "--branch")
        print(status or "")
        a.speak("Git status is on screen." if status else "I couldn't read git status.")
    elif key in {"list timers", "my timers", "active timers"}:
        count = sum(t.is_alive() for t in tools._timers)
        a.speak(f"{count} timers or reminders are running.")
    elif m := re.fullmatch(r"mute (?:the |my )?(?:mic|microphone)(?: for (\d+) minutes?)?", key):
        minutes = int(m[1] or 5)
        if _run("wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "1") is None:
            a.speak("I couldn't mute the microphone.")
        else:
            tools.threading.Timer(minutes * 60, _run,
                                  ("wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "0")).start()
            a.speak(f"Microphone muted for {minutes} minutes.")
    elif m := re.fullmatch(r"mute(?: (?:the )?(?:sound|volume|speakers?))? for (\w+) minutes?", key):
        minutes = int(m[1]) if m[1].isdigit() else tools.NUMBERS.get(m[1], 5)
        sink = ("wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@")
        a.speak(f"Muting sound for {minutes} minutes.")
        _run(*sink, "1")
        tools.threading.Timer(minutes * 60, _run, (*sink, "0")).start()
    elif m := re.fullmatch(r"(?:pause julia|go to sleep)(?: for (\d+) minutes?)?", key):
        minutes = int(m[1] or 10)
        _paused_until = time.monotonic() + minutes * 60
        a.speak(f"Sleeping for {minutes} minutes. Say wake up to stop.")
    elif key == "wake up":
        _paused_until = 0.0
        a.speak("I'm awake.")
    elif key in {"repeat that", "say that again"}:
        a.speak(a.current_message or "I haven't said anything yet.")
    elif key in {"run doctor", "check yourself", "diagnostics"}:
        report = doctor()
        print(report)
        a.speak(report)
    elif key in {"clear history", "forget our chat"}:
        assistant.history.clear()
        assistant.pending = assistant.pending_call = assistant.draft_at = None
        a.speak("Cleared.")
    else:
        return False
    return True
