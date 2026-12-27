# Julia: a voice assistant for Omarchy

Julia is a Python voice and keyboard assistant for Omarchy (Arch Linux + Hyprland). She opens and
closes apps, types what you dictate, locks your screen, runs terminal commands after you confirm,
calls contacts through your Android phone and answers questions with a local AI model.

## Screenshots
![Julia's edge glow and caption](docs/glow.png)

![A voice conversation with Julia](docs/demo.png)

## Contents
1. [How it works](#how-it-works)
2. [julia.py vs assistant.py](#juliapy-vs-assistantpy)
3. [Installation](#installation)
4. [Running](#running)
5. [Commands](#commands)
6. [Phone calls](#phone-calls)
7. [Settings](#settings)
8. [What Julia cannot do](#what-julia-cannot-do)
9. [Privacy and safety](#privacy-and-safety)
10. [Troubleshooting](#troubleshooting)
11. [Project files](#project-files)

## How it works
1. **Listen.** After a soft chime, the microphone records one phrase (up to 20 seconds).
2. **Transcribe.** Google recognizes it when online; local Whisper takes over when Google is unreachable.
3. **Show.** Your words type out on screen over a blue glow at the screen edges.
4. **Route.** The phrase is matched against built-in commands. In `julia.py`, anything unrecognized
   goes to a local Ollama model.
5. **Act and reply.** Julia does the task and answers aloud (Edge TTS, then Piper, then espeak),
   with a caption and a desktop notification.
6. **Pause when locked.** The microphone closes while the screen is locked. After unlocking she
   says "Welcome back Master!".

Typed commands skip steps 1 and 2.

## julia.py vs assistant.py
`assistant.py` is the core. `julia.py` imports it and adds more features. **Run `julia.py`.**

| Feature | assistant.py | julia.py |
|---|:-:|:-:|
| Open and close apps, search, time | ✅ | ✅ |
| Lock and shut down | ✅ | ✅ |
| Shell commands | typed `yes` | typed `yes` or "Julia confirm" |
| Glow, captions, interrupting, offline recognition | ✅ | ✅ |
| Dictation and word deletion | ❌ | ✅ |
| Weather, status, briefing, timers, notes, clipboard | ❌ | ✅ |
| Phone and WhatsApp calls | ❌ | ✅ |
| AI answers | ❌ | ✅ |
| Wake name handling | ❌ | ✅ |

## Installation

### Step 1: system packages
    sudo pacman -S --needed gtk4 gtk4-layer-shell python-gobject python-cairo \
        portaudio mpv wtype wl-clipboard espeak-ng libnotify

### Step 2: get the code and Python packages
    git clone https://github.com/A7medF0uad/julia-assistant.git
    cd julia-assistant
    pip install -r requirements.txt

### Step 3: offline voice and recognition (optional)
These live in a separate Python 3.13 environment. Run while online:

    mise exec python@3.13 -- python -m venv ~/.local/share/julia-voice
    ~/.local/share/julia-voice/bin/pip install piper-tts faster-whisper
    ~/.local/share/julia-voice/bin/python -m piper.download_voices en_US-amy-medium --data-dir ~/.local/share/julia-voice
    ~/.local/share/julia-voice/bin/python stt_worker.py --download

### Step 4: AI answers (optional)
    sudo pacman -S --needed ollama
    sudo systemctl enable --now ollama
    ollama pull llama3.2:1b

## Running
    python julia.py                      # voice and keyboard
    python julia.py --text               # keyboard only
    JULIA_STT=offline python julia.py    # never send your voice to Google
    python edge_waves.py --demo          # preview the glow
    python -m unittest                   # tests

## Commands
Saying "Julia" first is optional for most commands.

### Apps
| Say | Result |
|---|---|
| "open Firefox", "launch btop", "start nvim" | Opens an app or terminal tool |
| "open terminal / browser / editor / files" | Opens your default app |
| "open WhatsApp" | Opens ZapZap |
| "open YouTube", "open menu" | Opens YouTube or the Omarchy menu |
| "close VS Code", "quit Firefox", "close this window" | Asks the app's windows to close |
| "list apps", "refresh apps" | Shows or rescans installed apps |

### Typing (click where the text should go first)
| Say | Result |
|---|---|
| "insert see you tomorrow" or "type ..." | Types the words; does not press Enter |
| "backspace", "backspace three" | Deletes one or several words (up to 20) |
| "copy meeting at five" | Copies the words to the clipboard |

### Information and reminders
| Say | Result |
|---|---|
| "what time is it" | The time |
| "status" | Free disk space, battery and load |
| "weather", "briefing" | Weather; or time, weather and status together |
| "search for decision trees" | Opens a Google search |
| "set a timer for 5 minutes" | Seconds, minutes or hours; lost if Julia quits |
| "note buy milk", "read my notes" | Saves a note; reads the last five |

### Laptop
| Say | Result |
|---|---|
| "GG", "good night", "lock the screen" | Locks; Julia stays running with the mic off |
| "shut down", "close laptop" | Powers off after you **type** `yes` |
| "run ls dash la", then "Julia confirm" | Runs a shell command (60-second limit) |
| "goodbye" or "Julia stop" | Quits |

When dictating commands, "dash", "dot", "slash", "underscore", "pipe" and "tilde" become symbols.

### Interrupting
Say "no", "stop", "wait", "enough", "quiet", "cancel" or "never mind" while she talks.
Headphones work best.

## Phone calls
| Say | Needs |
|---|---|
| "call Mona on phone", "hang up" | Bluetooth calling or adb |
| "call Mona on WhatsApp" | adb |

**Bluetooth (SIM calls).** Pair the phone, enable "Calls" for the laptop and check that
`busctl --user tree org.pipewire.Telephony` lists `/ag0` or similar. Export your contacts from the
phone as a `.vcf` file and save it as `~/.julia_contacts.vcf`.

**adb (WhatsApp).** Install `android-tools`, enable USB or Wireless debugging on the phone and check
`adb devices`.

Nicknames go in `~/.julia_contacts.json`:

    {"mom": "Name exactly as saved"}

A call is confirmed first if the name is only a partial match or you did not say "Julia".

## Settings
| Variable | Default | Meaning |
|---|---|---|
| `JULIA_STT` | (online first) | `offline` uses only Whisper |
| `JULIA_WHISPER` | `base.en` | Whisper model, for example `tiny.en` |
| `JULIA_SPEED` | `1.4` | Speaking speed; `1.0` is normal |
| `JULIA_VOICE` | `en_US-amy-medium` | Piper voice |
| `JULIA_MODEL` | `llama3.2:1b` | Ollama model |
| `JULIA_CITY` | `Alexandria` | Weather location |
| `JULIA_NEEDS_NAME` | (off) | `1` requires "Julia" before voice commands |

## What Julia cannot do
- Understand speech in languages other than English reliably
- Transcribe live while you are still speaking
- Wake from a low-power wake-word detector (she records and transcribes whole phrases)
- Edit code or files on request
- Read or send messages, or make video calls
- Run on the phone itself
- Run interactive commands or type a `sudo` password
- Run while the script is closed (there is no background service yet)
- Close every app: some web apps and Flatpaks may not match

## Privacy and safety
- Online, your audio goes to Google and Julia's replies go to Microsoft (Edge TTS).
- The weather command contacts wttr.in.
- Commands work without the wake name, so videos or other people can trigger them.
  Use `JULIA_NEEDS_NAME=1` to reduce this.
- Check a shell command on screen before confirming it.
- USB and Wireless debugging give the computer broad control of your phone. Turn them off when unused.
- Do not commit contacts or notes; `.gitignore` excludes the usual files.

## Troubleshooting
| Problem | Try |
|---|---|
| No glow | `/usr/bin/python3 edge_waves.py --demo` and read the error |
| Not listening offline | Check `stt_worker.py` exists and the model was downloaded |
| Robotic voice | Install `edge-tts` and `mpv`, or set up Piper |
| Nothing is typed | Install `wtype` and click in a text field first |
| Phone not reached | `adb devices`, or the `busctl` check above |
| ALSA warnings at start | Usually harmless if `Listening…` appears |

## Project files
| File | Purpose |
|---|---|
| `julia.py` | Main program: Julia's extra commands |
| `assistant.py` | Core: microphone, voices, apps, lock, shell |
| `phone.py` | Contacts and calls |
| `edge_waves.py` | Screen-edge glow and captions |
| `stt_worker.py` | Offline Whisper recognition |
| `test_*.py` | Unit tests (they use stand-ins, not real hardware) |

## Status
This is a personal project. The unit tests do not prove that the microphone, screen lock, window
control or phone calls work on your machine.

## License
MIT. See [LICENSE](LICENSE).
