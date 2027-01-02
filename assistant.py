"""Voice assistant core with XDG/Omarchy app control and notifications.

Run with: python assistant.py          (microphone + keyboard)
          python assistant.py --text   (keyboard only)
Say "help" to hear the available commands, or "quit" to stop.
"""
from __future__ import annotations

import argparse
import array
import collections
import asyncio
import configparser
import difflib
import json
import math
import os
import platform
import queue
import re
import shlex
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
import wave
import webbrowser
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus

try:
    import speech_recognition as sr
except ImportError:
    sr = None

try:
    import edge_tts
except ImportError:
    edge_tts = None

SYSTEM = platform.system()
SPEED = float(os.getenv("JULIA_SPEED", "1.4"))  # 1.0 is normal; higher is faster
WORK_DIR = tempfile.TemporaryDirectory(prefix="assistant-")

speaking = threading.Event()
speech_id = 0


# ---------------------------------------------------------------- audio & notifications

@lru_cache(maxsize=None)
def find_player() -> tuple[str, ...]:
    for command in (
        ("mpv", "--no-video", "--really-quiet"),
        ("ffplay", "-nodisp", "-autoexit", "-loglevel", "error"),
        ("afplay",),
        ("aplay", "-q"),
    ):
        if shutil.which(command[0]):
            return command
    return ()


@lru_cache(maxsize=1)
def find_notifier() -> tuple[str, ...]:
    if SYSTEM == "Darwin" and shutil.which("osascript"):
        return ("osascript",)
    if shutil.which("notify-send"):
        return ("notify-send", "-a", "Julia", "-t", "5000")
    return ()


def _spawn_detached(cmd: list[str]) -> None:
    subprocess.Popen(
        cmd,
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def notify(message: str, title: str = "Julia") -> None:
    notifier = find_notifier()
    if not notifier:
        return
    try:
        if notifier[0] == "osascript":
            script = f"display notification {json.dumps(message)} with title {json.dumps(title)}"
            _spawn_detached(["osascript", "-e", script])
        else:
            _spawn_detached([*notifier, "--", title, message])
    except OSError:
        pass


_waves: subprocess.Popen | None = None
_waves_lock = threading.Lock()


def waves_python() -> str | None:
    """The GTK bindings usually live in the system Python, not in mise or a venv."""
    for python in (sys.executable, "/usr/bin/python3"):
        try:
            if subprocess.run([python, "-c", "import gi, cairo"], capture_output=True,
                              timeout=10).returncode == 0:
                return python
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def start_waves() -> None:
    """Start the edge glow overlay (Linux/Wayland only)."""
    global _waves
    script = Path(__file__).with_name("edge_waves.py")
    if SYSTEM != "Linux" or not os.environ.get("WAYLAND_DISPLAY") or not script.exists():
        return
    python = waves_python()
    if python is None:
        print("(Edge glow off: no Python here can load gi and cairo. See README.)")
        return
    try:
        _waves = subprocess.Popen([python, str(script)], stdin=subprocess.PIPE,
                                  text=True, start_new_session=True)
    except OSError as error:
        print(f"(Edge glow unavailable: {error})")


def set_waves(mode: str) -> None:
    with _waves_lock:
        if _waves is None or _waves.poll() is not None or _waves.stdin is None:
            return
        try:
            _waves.stdin.write(mode + "\n")
            _waves.stdin.flush()
        except OSError:
            pass


def listen_notification_reply(commands: queue.Queue, prompt: str = "Reply to Julia") -> None:
    """Listen for a `notify-send -A` reply action in the background."""
    if SYSTEM != "Linux" or not shutil.which("notify-send"):
        return

    def _worker() -> None:
        try:
            res = subprocess.run(
                ["notify-send", "-a", "Julia", "-A", "reply=Reply", "Julia", prompt],
                capture_output=True, text=True, timeout=20,
            )
            if res.returncode == 0 and res.stdout.strip() == "reply":
                commands.put(("notification", "help"))
        except (OSError, subprocess.SubprocessError):
            pass

    threading.Thread(target=_worker, daemon=True).start()


stop_count = 0            # goes up each time you interrupt her
current_message = ""      # what she is saying now
_speech_stops = 0         # stop_count when the current reply started
_player_process: subprocess.Popen | None = None
STOP_WORDS = ("no", "nope", "stop", "enough", "cancel", "quiet", "wait", "shut up", "never mind")


def wants_stop(heard: str, saying: str) -> bool:
    """True if a stop word was heard that she isn't saying herself."""
    def words(text: str) -> str:
        return f" {' '.join(re.sub(r'[^a-z ]', ' ', text.lower()).split())} "

    heard, saying = words(heard), words(saying)
    return any(f" {w} " in heard and f" {w} " not in saying for w in STOP_WORDS)


def stop_speaking() -> None:
    global stop_count
    stop_count += 1
    process = _player_process
    if process is not None and process.poll() is None:
        process.terminate()


def play(path: Path, timeout: int = 30) -> bool:
    player = find_player()
    if not player or (player[0] == "aplay" and path.suffix != ".wav"):
        return False
    global _player_process
    if speaking.is_set() and stop_count != _speech_stops:
        return True  # interrupted before playback began
    try:
        process = subprocess.Popen([*player, str(path)], stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL)
    except OSError:
        return False
    _player_process = process
    if speaking.is_set() and stop_count != _speech_stops:
        process.terminate()
    try:
        code = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        return False
    # Being interrupted is not a failure, so no other voice should repeat it.
    return code == 0 or (speaking.is_set() and stop_count != _speech_stops)


@lru_cache(maxsize=1)
def beep_file() -> Path:
    """A soft rising two-note chime, built once and reused."""
    path = Path(WORK_DIR.name) / "beep.wav"
    rate = 22050
    samples = [0] * int(rate * 0.34)
    for start, pitch in ((0.0, 523.25), (0.09, 659.25)):  # C5 then E5
        first, length = int(rate * start), int(rate * 0.24)
        for i in range(length):
            fade_in = min(1.0, i / (rate * 0.025))
            fade_out = (1 - i / length) ** 2
            samples[first + i] += int(1600 * fade_in * fade_out
                                      * math.sin(2 * math.pi * pitch * i / rate))
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return path


def beep() -> None:
    if SYSTEM == "Windows":
        import winsound
        getattr(winsound, "Beep")(880, 160)
    else:
        play(beep_file(), timeout=3)


@lru_cache(maxsize=1)
def local_voice():
    try:
        import pyttsx3
        engine = pyttsx3.init()
        engine.setProperty("rate", round(190 * SPEED))
        engine.setProperty("volume", 0.75)
        try:
            engine.setProperty("voice", "en-us+f3")
        except Exception:
            pass
        return engine
    except Exception:
        return None


_edge_down_until = 0.0


async def _stream_voice(message: str, process: subprocess.Popen) -> None:
    """Feed the player while the audio is still downloading."""
    voice = edge_tts.Communicate(message, voice="en-US-JennyNeural",
                                 rate=f"{round((SPEED - 1) * 100):+d}%", pitch="-2Hz")
    chunks = voice.stream().__aiter__()
    while True:
        try:
            chunk = await asyncio.wait_for(chunks.__anext__(), timeout=12)
        except StopAsyncIteration:
            return
        if chunk["type"] == "audio":
            process.stdin.write(chunk["data"])
            process.stdin.flush()


def neural_speak(message: str) -> bool:
    global _player_process, _edge_down_until
    player = find_player()
    # After a failure, use the local voice for a minute instead of waiting again.
    if edge_tts is None or not player or player[0] == "aplay" or time.monotonic() < _edge_down_until:
        return False
    if stop_count != _speech_stops:
        return True
    try:
        process = subprocess.Popen([*player, "-"], stdin=subprocess.PIPE,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return False
    _player_process = process
    try:
        asyncio.run(_stream_voice(message, process))
        process.stdin.close()
        return process.wait(timeout=60) == 0 or stop_count != _speech_stops
    except Exception as error:
        process.kill()
        process.wait()
        if stop_count != _speech_stops:
            return True  # you interrupted her; that isn't a failure
        _edge_down_until = time.monotonic() + 60
        print(f"(Neural voice unavailable: {error!r})")
        return False


PIPER_DIR = Path.home() / ".local/share/julia-voice"
PIPER_VOICE = os.getenv("JULIA_VOICE", "en_US-amy-medium")


def piper_speak(message: str) -> bool:
    """Natural offline voice. Piper runs from its own environment (see README)."""
    python = PIPER_DIR / "bin/python"
    if not python.exists() or not (PIPER_DIR / f"{PIPER_VOICE}.onnx").exists():
        return False
    path = Path(WORK_DIR.name) / "piper.wav"
    try:
        result = subprocess.run(
            [str(python), "-m", "piper", "-m", PIPER_VOICE, "--data-dir", str(PIPER_DIR),
             "--length-scale", f"{1 / SPEED:.2f}", "-f", str(path), "--", message],
            capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0 and play(path)


def speak(message: str) -> None:
    global speech_id
    print(f"Julia: {message}")
    notify(message)
    set_waves("say:" + json.dumps(message))
    set_waves("speaking")
    speech_id += 1
    global current_message, _speech_stops
    current_message, _speech_stops = message, stop_count
    speaking.set()
    try:
        if not neural_speak(message) and not piper_speak(message):
            engine = local_voice()
            if engine is not None:
                engine.say(message)
                engine.runAndWait()
    except Exception as error:
        print(f"(Couldn't play the voice reply: {error})")
    finally:
        speaking.clear()
        set_waves("idle")


# ---------------------------------------------------------------- input

def keyboard_worker(commands: queue.Queue) -> None:
    while True:
        try:
            text = input().strip()
        except (EOFError, KeyboardInterrupt):
            commands.put(("keyboard", "quit"))
            return
        commands.put(("keyboard", text))


_stt: subprocess.Popen | None = None
_google_down_until = 0.0


_stt_lock = threading.Lock()


class Tee:
    """Wrap the microphone stream and keep a copy of what's being recorded."""

    def __init__(self, stream) -> None:
        self.stream = stream
        self.chunks: collections.deque = collections.deque(maxlen=900)  # about 20 s
        self.active, self.turn, self.shown = False, 0, False

    def read(self, size):
        data = self.stream.read(size)
        if self.active:
            self.chunks.append(data)
        return data

    def start(self) -> None:
        self.chunks.clear()
        self.turn, self.active, self.shown = self.turn + 1, True, False

    def __getattr__(self, name):
        return getattr(self.stream, name)


def loud(chunk: bytes, threshold: float) -> bool:
    samples = array.array("h", chunk[:len(chunk) // 2 * 2])
    return bool(samples) and math.sqrt(sum(s * s for s in samples) / len(samples)) > threshold


def live_captions(tee: Tee, recognizer, rate: int, width: int, closed: threading.Event) -> None:
    """While you talk, recognize what has been said so far and show it."""
    while not closed.wait(0.7):
        turn, chunks = tee.turn, list(tee.chunks)
        if not tee.active or not any(loud(c, recognizer.energy_threshold) for c in chunks[-40:]):
            continue
        wav = sr.AudioData(b"".join(chunks), rate, width).get_wav_data(
            convert_rate=16000, convert_width=2)
        text = offline_transcribe(wav, wait=False)
        if text and tee.active and tee.turn == turn:
            tee.shown = True
            set_waves("live:" + json.dumps(text))


def live_available() -> bool:
    return (os.getenv("JULIA_LIVE") != "0" and _waves is not None
            and (PIPER_DIR / "bin/python").exists())


def offline_transcribe(wav: bytes, wait: bool = True) -> str | None:
    """One recognition at a time. With wait=False, skip if the recognizer is busy."""
    if not _stt_lock.acquire(blocking=wait):
        return None
    try:
        return _whisper(wav)
    finally:
        _stt_lock.release()


def _whisper(wav: bytes) -> str | None:
    """Recognize speech with local Whisper. Returns None if it isn't installed."""
    global _stt
    python, script = PIPER_DIR / "bin/python", Path(__file__).with_name("stt_worker.py")
    if not python.exists() or not script.exists():
        return None
    path = Path(WORK_DIR.name) / "heard.wav"
    path.write_bytes(wav)
    try:
        if _stt is None or _stt.poll() is not None:
            _stt = subprocess.Popen([str(python), str(script)], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, text=True)
        _stt.stdin.write(f"{path}\n")
        _stt.stdin.flush()
        line = _stt.stdout.readline()
        return json.loads(line) if line else None
    except (OSError, ValueError):
        return None


def transcribe(recognize_google, audio, request_error) -> str:
    """Google when online, local Whisper when not (or always with JULIA_STT=offline)."""
    global _google_down_until
    failure = None
    if os.getenv("JULIA_STT") != "offline" and time.monotonic() >= _google_down_until:
        try:
            return recognize_google(audio)
        except (request_error, OSError) as error:
            failure = error
            _google_down_until = time.monotonic() + 60  # don't retry on every phrase
    text = offline_transcribe(audio.get_wav_data(convert_rate=16000, convert_width=2))
    if text is None:
        raise failure or request_error("offline recognition isn't set up (see README)")
    return text


def listen_for_stop(recognizer, source, recognize_google, request_error, quiet_errors) -> None:
    """Record a short piece while she speaks and interrupt her on a stop word."""
    saying = current_message
    try:
        audio = recognizer.listen(source, timeout=0.5, phrase_time_limit=1.5)
        if screen_locked():
            return
        heard = transcribe(recognize_google, audio, request_error)
    except (*quiet_errors, request_error):
        return
    if wants_stop(heard, saying + " " + current_message):
        print(f"(Stopped: heard {heard!r})")
        stop_speaking()


def microphone_worker(commands: queue.Queue) -> None:
    if sr is None:
        print("(Microphone unavailable: speech_recognition is not installed. Typing still works.)")
        return

    recognizer = sr.Recognizer()
    recognizer.operation_timeout = 8
    recognizer.pause_threshold = 1.0  # silence that ends your sentence (default 0.8)
    recognizer.non_speaking_duration = 0.35
    wait_timeout_error = getattr(sr, "WaitTimeoutError")
    unknown_value_error = getattr(sr, "UnknownValueError")
    request_error = getattr(sr, "RequestError")
    recognize_google = getattr(recognizer, "recognize_google")

    calibrated = paused = False
    try:
        while True:
            if screen_locked():
                if not paused:
                    paused = True
                    set_waves("idle")
                    print("(Screen locked: microphone off.)")
                time.sleep(1.5)
                continue
            if paused:
                paused = False
                time.sleep(3.2)
                print("(Unlocked: listening again.)")
                speak("Welcome back Master!")
            # Leaving this block closes the microphone.
            with sr.Microphone() as source:
                if not calibrated:
                    recognizer.adjust_for_ambient_noise(source, duration=0.5)
                    calibrated = True
                need_beep = True
                tee, closed = None, threading.Event()
                if live_available():
                    tee = source.stream = Tee(source.stream)
                    threading.Thread(target=live_captions, daemon=True, args=(
                        tee, recognizer, source.SAMPLE_RATE, source.SAMPLE_WIDTH, closed)).start()
                while not screen_locked():
                    if speaking.is_set():
                        need_beep = True
                        listen_for_stop(recognizer, source, recognize_google, request_error,
                                        (wait_timeout_error, unknown_value_error))
                        continue
                    if not commands.empty():
                        need_beep = True
                        time.sleep(0.1)
                        continue
                    if need_beep:
                        beep()
                        set_waves("listening")
                        print("Listening…")
                        need_beep = False
                    before = speech_id
                    try:
                        if tee:
                            tee.start()
                        try:
                            audio = recognizer.listen(source, timeout=5, phrase_time_limit=20)
                        finally:
                            if tee:
                                tee.active = False
                        if speaking.is_set() or speech_id != before:
                            continue
                        set_waves("idle")
                        if screen_locked():
                            break  # never upload audio recorded while locked
                        phrase = transcribe(recognize_google, audio, request_error).strip()
                    except (wait_timeout_error, unknown_value_error):
                        set_waves("idle")
                        continue
                    except request_error as error:
                        print(f"(Voice recognition unavailable: {error})")
                        time.sleep(5)
                        continue
                    if phrase and speech_id == before:
                        print(f"You (voice): {phrase}")
                        kind = "live:" if tee and tee.shown else "heard:"
                        set_waves(kind + json.dumps(phrase))
                        commands.put(("voice", phrase))
                        need_beep = True
                        time.sleep(0.2)
                closed.set()
    except (AttributeError, OSError) as error:
        print(f"(Microphone unavailable: {error}. Typing still works.)")
        if isinstance(error, OSError):
            time.sleep(5)
            threading.Thread(target=microphone_worker, args=(commands,), daemon=True).start()


# ---------------------------------------------------------------- desktop apps (XDG / Omarchy)

@dataclass(frozen=True)
class DesktopApp:
    desktop_id: str
    name: str
    exec_cmd: str
    terminal: bool = False


def _xdg_app_dirs() -> tuple[Path, ...]:
    dirs: list[Path] = [
        Path.home() / ".local/share/applications",
        Path.home() / ".local/share/flatpak/exports/share/applications",
        Path("/var/lib/flatpak/exports/share/applications"),
        Path("/usr/local/share/applications"),
        Path("/usr/share/applications"),
    ]
    for item in os.environ.get("XDG_DATA_DIRS", "").split(":"):
        if item.strip():
            dirs.append(Path(item.strip()) / "applications")
    seen: set[Path] = set()
    return tuple(d for d in dirs if not (d in seen or seen.add(d)))


def _clean_exec(exec_cmd: str) -> list[str]:
    try:
        tokens = shlex.split(exec_cmd)
    except ValueError:
        tokens = exec_cmd.split()
    return [t for t in tokens if not t.startswith("%")]


def _normalize(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", s.lower()).split())


def discover_desktop_apps() -> list[DesktopApp]:
    apps_by_id: dict[str, DesktopApp] = {}
    for base in _xdg_app_dirs():
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.desktop")):
            if path.name in apps_by_id:
                continue
            parser = configparser.ConfigParser(interpolation=None)
            try:
                parser.read(path, encoding="utf-8")
            except (OSError, ValueError, configparser.Error):
                continue
            if not parser.has_section("Desktop Entry"):
                continue
            entry = parser["Desktop Entry"]
            if entry.get("Hidden", "false").lower() == "true":
                continue
            if entry.get("NoDisplay", "false").lower() == "true":
                continue
            if entry.get("Type", "Application") != "Application":
                continue
            try_exec = entry.get("TryExec", "").strip()
            if try_exec and not shutil.which(try_exec):
                continue
            name = entry.get("Name", "").strip()
            exec_cmd = entry.get("Exec", "").strip()
            if name and exec_cmd:
                terminal = entry.get("Terminal", "false").lower() == "true"
                apps_by_id[path.name] = DesktopApp(path.name, name, exec_cmd, terminal)
    return list(apps_by_id.values())


_APP_CACHE: tuple[float, list[DesktopApp]] = (0.0, [])


def get_desktop_apps(ttl: float = 300.0, force: bool = False) -> list[DesktopApp]:
    global _APP_CACHE
    now = time.monotonic()
    ts, apps = _APP_CACHE
    if force or not apps or (now - ts) > ttl:
        apps = discover_desktop_apps()
        _APP_CACHE = (now, apps)
    return apps


APP_ALIASES = {
    "whatsapp": "zapzap",
    "whats app": "zapzap",
    "vs code": "visual studio code",
    "vscode": "visual studio code",
    "chrome": "google chrome",
    "music": "cliamp",
    "share": "local send"
}


# Spoken names for your default apps: the first command that exists wins.
DEFAULT_APPS = {
    "terminal": (["xdg-terminal-exec"],),
    "browser": (["omarchy-launch-browser"], ["omarchy", "launch", "browser"]),
    "editor": (["omarchy-launch-editor"], ["omarchy", "launch", "editor"]),
    "files": (["nautilus", "--new-window"],),
    "file manager": (["nautilus", "--new-window"],),
}
TERMINAL_APPS = {"nvim", "vim", "nano", "btop", "htop", "lazygit", "lazydocker", "yazi",
                 "cliamp", "impala", "bluetui", "wiremix"}


def _launch(cmd: list[str]) -> bool:
    """Start a program detached. It may run for hours, so never wait for it or kill it."""
    try:
        process = subprocess.Popen(cmd, start_new_session=True,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return False
    try:
        return process.wait(timeout=0.5) == 0  # quick exit: did it fail?
    except subprocess.TimeoutExpired:
        return True


def match_desktop_app(query: str, apps: list[DesktopApp]) -> DesktopApp | None:
    q = _normalize(query)
    if not q:
        return None
    q = APP_ALIASES.get(q, q)
    q_tokens = set(q.split())

    best_app: DesktopApp | None = None
    best_score = 0.0

    for app in apps:
        name_norm = _normalize(app.name)
        stem_norm = _normalize(app.desktop_id.removesuffix(".desktop").replace(".", " "))
        if not name_norm:
            continue
        joined = q.replace(" ", "")  # "whats app" should match "WhatsApp"
        if q == name_norm or q == stem_norm or joined == name_norm.replace(" ", ""):
            return app

        score = 0.0
        name_tokens = set(name_norm.split())
        if len(name_norm) >= 2 and re.search(rf"\b{re.escape(name_norm)}\b", q):
            score = max(score, 0.92)
        if len(q) >= 2 and re.search(rf"\b{re.escape(q)}\b", name_norm):
            score = max(score, 0.90)
        if q_tokens and name_tokens:
            score = max(score, (len(q_tokens & name_tokens) / len(q_tokens | name_tokens)) * 0.88)
        if abs(len(q) - len(name_norm)) <= max(4, len(q) // 2):
            ratio = difflib.SequenceMatcher(None, q, name_norm).ratio()
            if ratio >= 0.75:
                score = max(score, ratio * 0.85)
        if score > best_score:
            best_score = score
            best_app = app

    return best_app if best_score >= 0.60 else None


# ---------------------------------------------------------------- commands

def open_app(name: str) -> None:
    cleaned = name.strip().rstrip(".!?")
    target = APP_ALIASES.get(_normalize(cleaned), cleaned)
    try:
        if SYSTEM == "Darwin":
            ok = subprocess.run(["open", "-a", target]).returncode == 0
            label = target
        elif SYSTEM == "Windows":
            os.startfile(target)  # type: ignore[attr-defined]
            ok = True
            label = target
        else:
            label, ok = target, False
            for cmd in DEFAULT_APPS.get(_normalize(target), ()):
                if shutil.which(cmd[0]) and _launch(cmd):
                    ok = True
                    break
            app = None
            if not ok:
                app = (match_desktop_app(target, get_desktop_apps())
                       or match_desktop_app(target, get_desktop_apps(force=True)))
            if app is not None:
                label = app.name
                for launcher in (["uwsm-app", "--"], ["gtk-launch"]):
                    if shutil.which(launcher[0]) and _launch([*launcher, app.desktop_id]):
                        ok = True
                        break
                if not ok:
                    cmd = _clean_exec(app.exec_cmd)
                    if app.terminal:
                        cmd = ["xdg-terminal-exec", *cmd]
                    ok = bool(cmd) and _launch(cmd)
            if not ok:
                slug = _normalize(target).replace(" ", "-")
                exe = shutil.which(target) or shutil.which(slug)
                if exe:
                    in_terminal = Path(exe).name in TERMINAL_APPS
                    ok = _launch(["xdg-terminal-exec", exe] if in_terminal else [exe])
        speak(f"Opening {label}." if ok else f"I couldn't find {cleaned}.")
    except (OSError, subprocess.SubprocessError) as error:
        speak(f"I couldn't open {cleaned}: {error}")


# Wrappers and system processes that must never be killed by name.
PROTECTED = {"env", "flatpak", "sh", "bash", "zsh", "fish", "python", "python3", "systemd",
             "uwsm", "uwsm-app", "gtk-launch", "xdg-terminal-exec", "hyprland", "julia"}
PROCESS_NAMES = {"google chrome": "chrome", "visual studio code": "code"}


def _candidate_process_names(name: str, app: DesktopApp | None) -> list[str]:
    """Exact process names to try. Linux truncates them to 15 characters."""
    norm = _normalize(name)
    target = _normalize(APP_ALIASES.get(norm, norm))
    names: list[str] = []
    if app is not None:
        command = [t for t in _clean_exec(app.exec_cmd) if "=" not in t]
        if command and Path(command[0]).name == "env":
            command = command[1:]
        if command:
            base = Path(command[0]).name
            if base.startswith("omarchy") or base.lower() in PROTECTED:
                return []  # a launcher or web app: its process name isn't the app
            names.append(base)
        names.append(app.desktop_id.removesuffix(".desktop").split(".")[-1].lower())
    names += [PROCESS_NAMES.get(target, target).replace(" ", "-"), norm.replace(" ", "-")]
    return list(dict.fromkeys(
        n[:15] for n in names if len(n) >= 2 and n.lower() not in PROTECTED))


def _own_processes() -> set[int]:
    """Julia and its parents, so she never closes the terminal she runs in."""
    pids, pid = set(), os.getpid()
    while pid > 1 and pid not in pids:
        pids.add(pid)
        try:
            pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return pids


def _window_matches(window: dict, query: str) -> bool:
    joined = query.replace(" ", "")
    for field in ("class", "initialClass"):
        cls = str(window.get(field, "")).lower()
        if not cls:
            continue
        if joined in (_normalize(cls).replace(" ", ""), _normalize(cls.split(".")[-1]).replace(" ", "")):
            return True
        # Web apps look like chrome-web.whatsapp.com__-Default
        if cls.startswith(("chrome-", "brave-")) and len(joined) >= 4 and joined in cls:
            return True
    return False


def close_windows(query: str) -> int:
    """Politely close matching Hyprland windows. Returns how many were asked to close."""
    if not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") or not shutil.which("hyprctl"):
        return 0

    def hyprctl(*args: str) -> str:
        return subprocess.run(["hyprctl", *args], capture_output=True, text=True,
                              timeout=5).stdout.strip()

    try:
        if query in ("this", "window", "this window"):
            windows = [json.loads(hyprctl("activewindow", "-j"))]
        else:
            windows = [w for w in json.loads(hyprctl("clients", "-j")) if _window_matches(w, query)]
        mine, closed = _own_processes(), 0
        for window in windows:
            address = window.get("address")
            if not address or window.get("pid") in mine:
                continue
            # Newer Hyprland takes Lua; older versions take the classic form.
            lua = f'hl.dsp.window.close({{ window = "address:{address}" }})'
            if (hyprctl("dispatch", lua) == "ok"
                    or hyprctl("dispatch", "closewindow", f"address:{address}") == "ok"):
                closed += 1
        return closed
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0


def focus_window(query: str) -> bool:
    """Focus the first matching Hyprland window. Returns True if focused."""
    if not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") or not shutil.which("hyprctl"):
        return False
    norm = _normalize(query)
    if not norm:
        return False
    alias_norm = _normalize(APP_ALIASES.get(norm, norm))
    mine = _own_processes()
    try:
        res = subprocess.run(["hyprctl", "clients", "-j"], capture_output=True, text=True, timeout=5)
        clients = json.loads(res.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return False

    candidates = []
    for win in clients:
        if win.get("pid") in mine or not win.get("address"):
            continue
        title = _normalize(str(win.get("title", "")))
        cls = _normalize(str(win.get("class", "")))
        init_cls = _normalize(str(win.get("initialClass", "")))
        if (
            _window_matches(win, norm)
            or _window_matches(win, alias_norm)
            or norm in title or norm in cls or norm in init_cls
            or alias_norm in title or alias_norm in cls or alias_norm in init_cls
        ):
            candidates.append(win)
    if not candidates:
        return False

    candidates.sort(key=lambda w: (not w.get("mapped", True), -int(w.get("focusHistoryID", 0) or 0)))
    addr = candidates[0]["address"]
    try:
        out = subprocess.run(
            ["hyprctl", "dispatch", "focuswindow", f"address:{addr}"],
            capture_output=True, text=True, timeout=5,
        ).stdout.strip()
        return out == "ok"
    except (OSError, subprocess.SubprocessError):
        return False


def _window_queries(cleaned: str, target: str, app: DesktopApp | None) -> list[str]:
    """Every name a window of this app might use as its class."""
    said = _normalize(cleaned)
    queries = [said, _normalize(target)]
    if app is not None:
        queries.append(_normalize(app.name))
    queries += [_normalize(n) for n in _candidate_process_names(target, app)]
    if said == "terminal":
        queries += ["ghostty", "alacritty", "kitty", "foot"]
    if said == "files":
        queries.append("nautilus")
    if said == "browser" and shutil.which("xdg-settings"):
        try:
            default = subprocess.run(["xdg-settings", "get", "default-web-browser"],
                                     capture_output=True, text=True, timeout=5).stdout.strip()
            stem = default.removesuffix(".desktop")
            queries += [_normalize(stem), _normalize(stem.split(".")[-1])]
        except (OSError, subprocess.SubprocessError):
            pass
    return [q for q in dict.fromkeys(queries) if q]


def show_open_windows() -> None:
    """Print window classes, to see why a close didn't match."""
    if not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        print("(Not inside a Hyprland session: HYPRLAND_INSTANCE_SIGNATURE is missing.)")
        return
    try:
        result = subprocess.run(["hyprctl", "clients", "-j"], capture_output=True,
                                text=True, timeout=5)
        classes = sorted({str(w.get("class")) for w in json.loads(result.stdout)})
        print("Open window classes:", ", ".join(classes))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"(Couldn't list windows: {error})")


def close_app(name: str) -> None:
    cleaned = re.sub(r"^(?:the|my)\s+", "", name.strip().rstrip(".!?"), flags=re.I)
    target = APP_ALIASES.get(_normalize(cleaned), cleaned)
    try:
        if SYSTEM in ("Darwin", "Windows"):
            if SYSTEM == "Darwin":
                cmd = ["osascript", "-e", f"quit app {json.dumps(target)}"]
            else:
                exe = target if target.lower().endswith(".exe") else f"{target}.exe"
                cmd = ["taskkill", "/IM", exe]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            speak(f"Closing {target}." if res.returncode == 0 else f"I couldn't close {cleaned}.")
            return

        app = match_desktop_app(target, get_desktop_apps())
        label = app.name if app is not None else target
        if any(close_windows(q) for q in _window_queries(cleaned, target, app)):
            speak(f"Closing {label}.")
            return
        names = _candidate_process_names(target, app)
        if not names or not shutil.which("pkill"):
            show_open_windows()
            speak(f"I couldn't find a window for {label}.")
            return

        quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "timeout": 5}
        mine = ["-u", str(os.getuid())]
        # Exact names only, and a polite SIGTERM so the app can save its work.
        closed = [n for n in names
                  if subprocess.run(["pkill", *mine, "-x", re.escape(n)], **quiet).returncode == 0]
        if not closed:
            show_open_windows()
            speak(f"{label} doesn't appear to be running.")
            return
        time.sleep(1.5)
        alive = any(subprocess.run(["pgrep", *mine, "-x", re.escape(n)], **quiet).returncode == 0
                    for n in closed)
        speak(f"{label} is still running. It may be asking you to save." if alive
              else f"Closed {label}.")
    except (OSError, subprocess.SubprocessError) as error:
        speak(f"I couldn't close {cleaned}: {error}")


_lock_sent_at = float("-inf")  # covers the second before the lock screen appears


def screen_locked() -> bool:
    """True while the screen is locked, so the microphone can be switched off."""
    if time.monotonic() - _lock_sent_at < 5:
        return True
    if SYSTEM != "Linux":
        return False

    def run(cmd: list[str]) -> tuple[int | None, str]:
        if not shutil.which(cmd[0]):
            return None, ""
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=3)
            return result.returncode, result.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return None, ""

    # Ask the compositor first: the shell's own flag can stay stuck after unlock.
    code, _ = run(["omarchy-hyprland-session-locked"])
    if code in (0, 1):
        return code == 0
    if run(["pgrep", "-x", "hyprlock|swaylock"])[0] == 0:
        return True
    return run(["omarchy-shell", "lock", "isLocked"])[1] == "true"


def lock_laptop() -> bool:
    """Lock the screen. Returns True only if a lock command actually worked."""
    if SYSTEM == "Darwin":
        candidates = (["pmset", "displaysleepnow"],)
    elif SYSTEM == "Windows":
        candidates = (["rundll32.exe", "user32.dll,LockWorkStation"],)
    else:
        # Omarchy's own lock first; try the next one if a command fails.
        candidates = (["omarchy-system-lock"], ["omarchy", "system", "lock"],
                      ["omarchy-lock-screen"], ["hyprlock"], ["swaylock"],
                      ["loginctl", "lock-session"])
    for cmd in candidates:
        if shutil.which(cmd[0]) and _launch(cmd):
            return True
    speak("I couldn't lock the laptop.")
    return False


def close_laptop() -> None:
    try:
        if SYSTEM == "Darwin":
            cmd = ["shutdown", "-h", "now"]
        elif SYSTEM == "Windows":
            cmd = ["shutdown", "/s", "/t", "0"]
        elif shutil.which("systemctl"):
            cmd = ["systemctl", "poweroff"]
        elif shutil.which("loginctl"):
            cmd = ["loginctl", "poweroff"]
        else:
            speak("No poweroff command found.")
            return
        speak("Shutting down the laptop.")
        subprocess.Popen(cmd, start_new_session=True)
    except (OSError, subprocess.SubprocessError) as error:
        speak(f"Couldn't shut down the laptop: {error}")


def run_shell_command(command: str) -> None:
    try:
        result = subprocess.run(command, shell=True, text=True, errors="replace",
                                capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
    except subprocess.TimeoutExpired:
        speak("The command ran for over a minute, so I stopped it.")
        return
    except OSError as error:
        speak(f"I couldn't run that command: {error}")
        return
    for output in (result.stdout, result.stderr):
        if output.strip():
            print(output.rstrip())
    speak(f"Command finished with exit code {result.returncode}.")


HELP = ("Ask for the time, say hello, say GG to lock the laptop, open, focus, or close an app, "
        "close laptop, open YouTube, open VS Code, open music, search Google, or run command. Say quit to exit.")


RUN_PATTERN = r"(?:run|execute)(?:\s+the)?(?:\s+command)?\s+(.+)"


def spoken_to_shell(text: str) -> str:
    """Turn dictated words into shell text, e.g. "L S dash L A" -> "ls -la"."""
    words = text.rstrip(".!?").lower().split()
    letters = 0
    while letters < len(words) and len(words[letters]) == 1 and words[letters].isalpha():
        letters += 1
    if letters > 1:
        words[:letters] = ["".join(words[:letters])]

    out: list[str] = []
    prefix, join = "", False
    for word in words:
        if word == "dash":
            prefix += "-"
        elif word in ("dot", "slash", "underscore"):
            mark = {"dot": ".", "slash": "/", "underscore": "_"}[word]
            # Attach to the previous word unless that word is the command or an option.
            if not prefix and len(out) > 1 and not out[-1].startswith("-") and out[-1] != "|":
                prefix = out.pop()
            prefix += mark
            join = True
        elif word == "pipe":
            out.append("|")
        elif word == "tilde":
            prefix, join = prefix + "~", True
        else:
            # "dash l a" means -la
            if (not join and len(word) == 1 and out and out[-1].startswith("-")
                    and not out[-1].startswith("--") and not prefix):
                out[-1] += word
            else:
                out.append(prefix + word)
            prefix, join = "", False
    if prefix:
        out.append(prefix)
    return " ".join(out)


LOCK_PHRASES = {"gg", "g g", "gee gee", "jeejee", "gigi", "good night", "goodnight",
                "good night julia", "lock", "lock laptop", "lock the laptop", "lock my laptop",
                "lock screen", "lock the screen"}
QUIT_PHRASES = {"quit", "exit", "stop", "goodbye", "good bye", "bye", "bye bye",
                "quit julia", "close julia", "goodbye julia", "stop julia"}
# Safe to obey by voice even without saying her name first.
NO_NAME_PHRASES = LOCK_PHRASES | {"goodbye", "good bye", "bye bye"}


class Assistant:
    def __init__(self) -> None:
        self.pending: str | None = None
        self.pending_action: str | None = None
        self.shutdown_asked = 0.0

    def say_goodbye(self) -> bool:
        """Say goodbye and return False, which stops the assistant."""
        watchdog = threading.Timer(8, shutdown)  # exit even if the audio hangs
        watchdog.daemon = True
        watchdog.start()
        speak("Goodbye Master!")
        return False

    def handle(self, source: str, command: str) -> bool:
        text = command.strip()
        key = " ".join(re.sub(r"[^a-z0-9 ]", "", text.lower()).split())

        if self.pending_action == "shutdown":
            if source == "voice":
                approved = bool(re.fullmatch(r"(?:(?:hey|ok|okay) )?julia (?:yes|confirm)(?: shut ?down)?", key))
                if not approved and not re.fullmatch(r"(?:julia )?(?:no|cancel)", key):
                    if time.monotonic() - self.shutdown_asked < 30:
                        print("(Say Julia confirm to shut down, or Julia cancel.)")
                        return True
            else:
                approved = key in {"yes", "confirm"}
            if time.monotonic() - self.shutdown_asked >= 30:
                self.pending_action = None
                speak("Shutdown confirmation expired.")
                return True
            self.pending_action = None
            if approved:
                close_laptop()
                return False
            speak("Shutdown cancelled.")
            return True

        if self.pending is not None:
            if source != "keyboard":
                print("(Type yes to run it, or anything else to cancel.)")
                return True
            pending, self.pending = self.pending, None
            if key == "yes":
                run_shell_command(pending)
                return True
            speak("Cancelled.")
            if key == "no":
                return True

        if not text:
            return True
        if key in QUIT_PHRASES:
            return self.say_goodbye()
        if key in LOCK_PHRASES:
            if lock_laptop():
                global _lock_sent_at
                _lock_sent_at = time.monotonic()
                speak("Good night Master. I'll stop listening, until you unlock.")
            return True

        if match := re.match(RUN_PATTERN, text, re.I):
            # Speech recognition adds capitals that break shell commands.
            self.pending = spoken_to_shell(match[1]) if source == "voice" else match[1]
            print(f"About to run: {self.pending}")
            speak("Type yes to confirm.")
        elif key in {"close laptop", "shut down laptop", "shutdown laptop",
                     "turn off laptop", "power off laptop", "shut down", "power off"}:
            self.pending_action = "shutdown"
            print("About to power off the laptop.")
            speak("Say Julia confirm, or type yes, to shut down the laptop.")
            self.shutdown_asked = time.monotonic()
        elif match := re.match(r"(?:search(?:\s+google)?\s+for|google)\s+(.+)", text, re.I):
            query = match[1].rstrip(".!?")
            speak(f"Searching for {query}.")
            webbrowser.open("https://www.google.com/search?q=" + quote_plus(query))
        elif match := re.match(r"(?:close|quit|kill)\s+(?:app\s+)?(.+)", text, re.I):
            close_app(match[1].rstrip(".!?"))
        elif match := re.match(r"(?:focus|switch to|bring up)\s+(?:the\s+)?(.+)", text, re.I):
            target = match[1].rstrip(".!?")
            if focus_window(target):
                speak(f"Focused {target}.")
            else:
                open_app(target)
        elif key in {"open vscode", "open vs code", "open visual studio code"}:
            open_app("code")
        elif key == "open youtube":
            if SYSTEM not in ("Darwin", "Windows") and match_desktop_app("youtube", get_desktop_apps()):
                open_app("youtube")
            else:
                speak("Opening YouTube.")
                webbrowser.open("https://www.youtube.com")
        elif match := re.match(r"open app\s+(.+)", text, re.I):
            open_app(match[1].rstrip(".!?"))
        elif match := re.match(r"(?:open|launch|start)\s+(.+)", text, re.I):
            open_app(match[1].rstrip(".!?"))
        elif key in {"help", "help me"}:
            speak(HELP)
        elif key in {"time", "the time", "what time is it", "whats the time",
                     "what is the time", "tell me the time"}:
            speak(f"It is {datetime.now():%I:%M %p}.")
        elif set(key.split()) & {"hello", "hi", "hey"}:
            speak("Hello Master! What can I do for you?")
        elif set(key.split()) & {"good morning", "good morning julia", "goodmorning"}:
            speak("Hello Master! What can I do for you?")

        else:
            speak("I don't know that one yet. Say help to hear what I can do.")
        return True


def shutdown() -> None:
    try:
        WORK_DIR.cleanup()
    finally:
        sys.stdout.flush()
        os._exit(0)


def main() -> None:
    parser = argparse.ArgumentParser(description="Julia voice assistant")
    parser.add_argument("--text", action="store_true", help="keyboard only")
    args = parser.parse_args()

    # "systemctl stop" should still close recorders and temporary files.
    signal.signal(signal.SIGTERM, lambda *_: shutdown())
    start_waves()
    speak("Hi Master! How can I help you")
    commands: queue.Queue = queue.Queue()
    listen_notification_reply(commands)
    if os.getenv("JULIA_BACKGROUND") != "1":
        threading.Thread(target=keyboard_worker, args=(commands,), daemon=True).start()
    if sr is not None and not args.text:
        threading.Thread(target=microphone_worker, args=(commands,), daemon=True).start()
    else:
        print("Type your commands.")

    assistant = Assistant()
    while True:
        try:
            if not assistant.handle(*commands.get()):
                break
        except KeyboardInterrupt:
            break
        except Exception as error:
            print(f"Something went wrong: {error}")
    shutdown()


if __name__ == "__main__":
    main()
