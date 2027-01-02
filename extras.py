"""Proactive, JARVIS-style features: reports, routines, saved reminders, battery warnings."""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path

import assistant as a
import personality
import tools

REMINDERS = Path.home() / ".julia_reminders.json"
ROUTINES = Path.home() / ".julia_routines.json"
POWER = Path("/sys/class/power_supply")
# A routine must never approve, send or run anything for you.
BLOCKED_STEP = re.compile(r"(run|execute|yes|confirm|send|julia)\b", re.I)
_lock = threading.Lock()


def _load(path: Path, default):
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return default
    return data if isinstance(data, type(default)) else default


def _save_reminders(items: list) -> None:
    REMINDERS.write_text(json.dumps(items), "utf-8")


def _schedule(due: float, message: str) -> None:
    def fire() -> None:
        with _lock:
            _save_reminders([r for r in _load(REMINDERS, []) if r != [due, message]])
        a.speak(message)

    timer = threading.Timer(max(1, due - time.time()), fire)
    timer.daemon = True
    timer.start()
    tools._timers.append(timer)


def add_reminder(seconds: int, message: str) -> None:
    """Like a normal timer, but saved so it survives a restart."""
    due = time.time() + seconds
    with _lock:
        _save_reminders([*_load(REMINDERS, []), [due, message]])
    _schedule(due, message)
    amount, unit = (seconds // 60, "minute") if seconds >= 60 else (seconds, "second")
    a.speak(f"Set for {amount} {unit}{'' if amount == 1 else 's'}.")


def cancel_reminders() -> None:
    for timer in tools._timers:
        timer.cancel()
    tools._timers.clear()
    with _lock:
        _save_reminders([])
    a.speak("All timers and reminders cancelled.")


tools.add_reminder, tools.cancel_reminders = add_reminder, cancel_reminders


def battery() -> tuple[int, bool] | None:
    """(percent, discharging) of the first battery, if there is one."""
    for folder in sorted(POWER.glob("BAT*")):
        try:
            return (int((folder / "capacity").read_text()),
                    (folder / "status").read_text().strip() == "Discharging")
        except (OSError, ValueError):
            continue
    return None


def watch_battery() -> None:
    warned = 101
    while True:
        state = battery()
        if state and not state[1]:
            warned = 101  # charging: warn again next time
        elif state:
            for level in (10, 20):
                if state[0] <= level < warned:
                    warned = level
                    a.speak(f"Battery is at {state[0]} percent. Plug me in.")
                    break
        time.sleep(60)


def report() -> str:
    parts = [f"It's {datetime.now():%A, %I:%M %p}."]
    if state := battery():
        parts.append(f"Battery {state[0]} percent.")
    tasks = tools.todos()
    parts.append(f"{len(tasks)} open tasks, first one: {tasks[0]}." if tasks else "No open tasks.")
    pending = [r for r in _load(REMINDERS, []) if r[0] > time.time()]
    if pending:
        parts.append(f"Next reminder at {datetime.fromtimestamp(min(pending)[0]):%I:%M %p}.")
    return " ".join(parts)


def run_routine(assistant, steps: list) -> None:
    routines = _load(ROUTINES, {})
    for step in map(str, steps):
        if BLOCKED_STEP.match(step.strip()) or step.strip().lower() in routines:
            print(f"(Routine step skipped for safety: {step})")
        else:
            assistant.handle("keyboard", step)


def handle(assistant, clean: str) -> bool:
    """Returns False if the phrase isn't one of these commands."""
    key = " ".join(clean.lower().replace(",", " ").split())
    routines = _load(ROUTINES, {})
    if key in routines:
        run_routine(assistant, routines[key])
    elif key in {"status report", "report", "sitrep", "what did i miss"}:
        a.speak(report())
    elif key in {"rick mode", "normal mode"}:
        personality.set_mode("rick" if key == "rick mode" else "normal")
        a.speak("Done.")
    elif key in {"list routines", "my routines"}:
        a.speak(", ".join(routines) if routines else "You have no routines yet.")
    else:
        return False
    return True


def start() -> None:
    """Restore saved reminders, watch the battery and index apps in the background."""
    now = time.time()
    with _lock:
        saved = _load(REMINDERS, [])
        _save_reminders([r for r in saved if r[0] > now])
    for due, message in saved:
        if due > now:
            _schedule(due, message)
        else:
            a.speak(f"While I was off you missed this. {message}")
    threading.Thread(target=watch_battery, daemon=True).start()
    threading.Thread(target=a.get_desktop_apps, daemon=True).start()  # faster first "open"
