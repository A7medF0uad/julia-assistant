# Julia: a voice assistant for Omarchy

Julia is a Python voice and keyboard assistant for Omarchy (Arch Linux + Hyprland). She controls
apps and windows, types what you dictate, plays music, places calls, records your screen, has
work modes for data science and security work, and answers questions with a local AI model.

## Screenshots
![Julia's edge glow and caption](docs/glow.png)

![A voice conversation with Julia](docs/demo.png)

## Contents
1. [How it works](#how-it-works)
2. [julia.py vs assistant.py](#juliapy-vs-assistantpy)
3. [Install](#install)
4. [Run](#run)
5. [First run checklist](#first-run-checklist)
6. [Using Julia](#using-julia)
7. [Commands](#commands)
8. [Modes](#modes)
9. [Phone and WhatsApp](#phone-and-whatsapp)
10. [Settings](#settings)
11. [Limits](#limits)
12. [Privacy and safety](#privacy-and-safety)
13. [Troubleshooting](#troubleshooting)
14. [Files](#files)

## How it works
1. **Listen.** A soft chime plays, then the microphone records one phrase (up to 20 seconds). About one second of silence ends it.
2. **Transcribe.** Google recognizes it when online. Local Whisper takes over when Google fails, or always with `JULIA_STT=offline`.
3. **Show.** Your words appear on screen while you speak, over a blue glow at the screen edges.
4. **Route.** The phrase is matched against built-in commands.
5. **Think.** Anything else goes to a local Ollama model, if it starts like a question, you said "Julia", or you typed it.
6. **Reply.** She answers aloud (Edge TTS, then Piper, then espeak), with a caption and a desktop notification.
7. **Pause when locked.** The microphone closes while the screen is locked. After unlocking she says "Welcome back Master!".

Typed commands skip the first three steps.

## julia.py vs assistant.py
`assistant.py` is the core. `julia.py` imports it and adds everything else. **Run `julia.py`.**

| Feature | assistant.py | julia.py |
|---|:-:|:-:|
| Open, focus and close apps, search, time | ✅ | ✅ |
| Lock, shut down, shell commands | ✅ | ✅ |
| Glow, captions, live text, interrupting, offline recognition | ✅ | ✅ |
| Dictation, reading aloud, music, files, text bar | ❌ | ✅ |
| Timers, notes, tasks, capture, system controls | ❌ | ✅ |
| Calls and WhatsApp messages | ❌ | ✅ |
| Modes, routines, data and security helpers | ❌ | ✅ |
| AI answers, wake name, personality | ❌ | ✅ |

## Install
System packages:

    sudo pacman -S --needed gtk4 gtk4-layer-shell python-gobject python-cairo portaudio mpv \
        wtype wl-clipboard espeak-ng libnotify grim slurp tesseract tesseract-data-eng \
        gpu-screen-recorder brightnessctl android-tools

Code and Python packages:

    git clone https://github.com/A7medF0uad/julia-assistant.git
    cd julia-assistant
    pip install -r requirements.txt

Offline recognition, natural offline voice and live text (optional, run while online):

    mise exec python@3.13 -- python -m venv ~/.local/share/julia-voice
    ~/.local/share/julia-voice/bin/pip install piper-tts faster-whisper
    ~/.local/share/julia-voice/bin/python -m piper.download_voices en_US-amy-medium --data-dir ~/.local/share/julia-voice
    ~/.local/share/julia-voice/bin/python stt_worker.py --download

AI answers (optional):

    sudo pacman -S --needed ollama
    sudo systemctl enable --now ollama
    ollama pull llama3.2:1b

Music needs `cliamp` with songs in `~/Music/cliamp`. WhatsApp messages use ZapZap.

## Run
    python julia.py                      # voice and keyboard
    python julia.py --text               # keyboard only
    JULIA_STT=offline python julia.py    # speech stays on the laptop
    python service.py install            # background, starts at login
    python service.py uninstall
    python -m unittest                   # tests

Use either the background service or a terminal, not both.
Manage the service with `systemctl --user status|stop|restart julia`.

## First run checklist
Run `python julia.py`, wait for `Listening…`, then try these in order.

| Step | Say | What should happen | If it doesn't |
|---|---|---|---|
| 1 | "Julia, what time is it" | She says the time | Check your microphone |
| 2 | "run doctor" | Lists missing tools | Install what it names |
| 3 | "open Firefox", then "close Firefox" | Window opens and closes | Check `hyprctl clients` |
| 4 | "take a screenshot" | File in `~/Pictures/Screenshots` | Install `grim` |
| 5 | "play music", then "stop music" | A song plays and stops | Check `~/Music/cliamp` |
| 6 | "what is Python" | A short AI answer | Start Ollama and pull the model |
| 7 | "GG", then unlock | Mic off, then a welcome back | Read the terminal output |

## Using Julia

### The wake name
- Most commands work without "Julia". Common mishearings such as "Julie" or "Yulia" also count.
- Confirmations always need it by voice: "Julia confirm", "Julia send".
- Use it while music plays, during a voice note, and to chat with something that isn't a question.
- `JULIA_NEEDS_NAME=1` requires it for commands.

### Confirmations
| Action | How to approve | Expires after |
|---|---|---|
| Shell command | "Julia confirm", or type `yes` | 30 seconds |
| Shutdown | "Julia confirm", or type `yes` | 30 seconds |
| Unsure call | "Julia confirm" | 30 seconds |
| WhatsApp draft | "Julia send" | 2 minutes |

### Typing to her
Type in her terminal, or say "text mode" for a command bar in the middle of the screen. The bar hides
while each command runs, comes back afterwards and closes with Esc. Voice commands wait while it is open.

### Interrupting
Say "no", "stop", "wait", "enough", "quiet", "cancel" or "never mind" while she talks.
Headphones work best, because the microphone otherwise hears her own voice.

### Background service
`python service.py install` starts her now and at every login. She has no terminal then, so say
"show your terminal" to follow her output and "hide your terminal" to close it. After "goodbye"
she stays off until the next login or `systemctl --user start julia`.

## Commands
Saying "Julia" first is optional for most commands.

### Apps, windows and workspaces
| Say | Result |
|---|---|
| "open Firefox", "launch btop" | Opens an app or terminal tool |
| "open terminal", "open browser", "open editor", "open files" | Default apps |
| "open WhatsApp", "open YouTube", "open menu" | ZapZap, YouTube, Omarchy menu |
| "close VS Code", "close this window" | Asks windows to close |
| "focus Firefox" | Jumps to an open window |
| "go to workspace 2", "open workspace 2" | Switches workspace |
| "move to workspace 3" | Moves the active window |
| "toggle floating", "toggle fullscreen" | Changes the active window |
| "list apps", "refresh apps" | Lists or rescans apps |

### Files and music
| Say | Result |
|---|---|
| "open folder config", "open julia folder" | Finds folders, hidden ones included |
| "open file notes" | Opens a file by name |
| "play music", "play Kendrick", "shuffle" | Plays from `~/Music/cliamp` |
| "pause", "resume", "stop music" | Playback |
| "next", "skip", "prev", "previous song" | Changes song |
| "slow down", "normal speed", "speed up" | Playback speed |

While music plays, other commands need "Julia" so lyrics don't trigger them.

### Typing and reading
| Say | Result |
|---|---|
| "insert see you tomorrow", "type hello" | Types into the focused window, without Enter |
| "backspace", "backspace three" | Deletes words |
| "copy meeting at five" | Copies to the clipboard |
| "read this", "read the screen" | Reads the focused window aloud |
| "read selection", "read my clipboard" | Reads highlighted or copied text |
| "text mode" | Command bar that stays until Esc |

### AI
Ask any question. With text highlighted, say "summarize this", "explain this error", "fix this"
or "translate this". The answer is copied to the clipboard.

### Capture
"screenshot", "screenshot window", "screenshot area", "record screen", "record screen with mic",
"take a voice note", "stop recording".

Screenshots are also copied to the clipboard. Screen recordings include Julia's glow and captions.

Files go to `~/Pictures/Screenshots`, `~/Videos/Recordings` and `~/Documents/VoiceNotes`.

### Productivity
| Say | Result |
|---|---|
| "set a timer for five minutes", "remind me in ten minutes to stretch" | Saved reminders |
| "focus", "list timers", "cancel timers" | 25-minute session and timer control |
| "note buy milk", "read my notes", "search notes for milk" | Notes |
| "add task revise", "my tasks", "done task one" | To-do list |
| "daily log finished the report", "scratchpad an idea" | Logs |
| "calculate 12 times 8" | Calculator |
| "status report" | Time, battery, tasks, next reminder |
| (automatic) | Battery warnings at 20% and 10% |
| "briefing", "weather", "status", "what time is it" | Information |
| "search for decision trees" | Google search |
| "git status" | Status of Julia's own folder |

### Laptop
| Say | Result |
|---|---|
| "volume up", "volume down", "mute", "unmute" | Sound |
| "mute for 5 minutes", "mute mic for 5 minutes" | Timed mute of speakers or microphone |
| "brightness up", "brightness down" | Screen |
| "GG", "good night", "lock the screen" | Locks |
| "shut down", then "Julia confirm" | Powers off |
| "run ls dash la", then "Julia confirm" | Shell command, 60-second limit |

In spoken commands, "dash", "dot", "slash", "underscore", "pipe" and "tilde" become symbols.
She reads the first few lines of the output aloud and prints the rest.

### Julia herself
"help", "repeat that", "run doctor", "clear history", "pause julia for 10 minutes", "wake up",
"show your terminal", "hide your terminal", "rick mode", "normal mode", "goodbye", "Julia stop".
Say "no", "stop", "wait" or "enough" while she talks to interrupt.

## Modes
Say "end mode" to undo a mode. "list modes" and "what mode" also work.

| Mode | Effect |
|---|---|
| study | No notifications, name required, 25-minute timer |
| meeting, movie | No notifications, music paused, captions only, name required |
| night | Brightness 25%, volume 30% |
| battery saver | Brightness 30%, music paused |
| quiet | Captions only |
| data | Opens VS Code, no notifications |
| training | Laptop stays awake, no notifications, captions only |
| pentest | Opens a terminal, name required, captions only, offline recognition |
| report | Like pentest without the terminal, with a 45-minute timer |

### Data science commands
"system resources", "describe data sales" (rows, columns, missing values of a CSV),
"new project churn" (creates `~/Projects/churn`).

### Security commands
"new engagement home lab" (creates `~/Pentest/home-lab` with a scope file), "finding ...",
"my ip", "open ports", "vpn status", "hash file firmware".
Julia has no built-in scanning commands. Test only systems you are authorised to test.

### Routines
Your own phrase can run several commands. Save as `~/.julia_routines.json`:

    {"work mode": ["go to workspace 2", "open VS Code", "play music"]}

Steps that run shell commands, confirm or send are skipped.

## Phone and WhatsApp
| Say | Needs |
|---|---|
| "call Mona on phone", "hang up" | Bluetooth calling or adb |
| "call Mona on WhatsApp" | adb (USB or Wireless debugging) |
| "message Mona saying I'm on my way", then "Julia send" | ZapZap and saved contacts |

**Bluetooth (SIM calls).** Pair the phone, enable "Calls" for the laptop, then check that
`busctl --user tree org.pipewire.Telephony` lists `/ag0` or similar.

**adb (WhatsApp calls).** Enable Developer options and USB or Wireless debugging on the phone,
accept the prompt and check that `adb devices` lists it.

**Matching names.** An exact name calls straight away if you said "Julia". A partial or unclear name
is confirmed first, and several matches are read out so you can choose.

Export your phone contacts to `~/.julia_contacts.vcf`. Nicknames go in `~/.julia_contacts.json`:

    {"mom": "Name exactly as saved"}

Check the draft before saying "Julia send".

## Settings
| Variable | Default | Meaning |
|---|---|---|
| `JULIA_STT` | online first | `offline` uses only Whisper |
| `JULIA_WHISPER` | `base.en` | Whisper model |
| `JULIA_LIVE` | on | `0` turns live text off |
| `JULIA_SPEED` | `1.4` | Voice speed |
| `JULIA_VOICE` | `en_US-amy-medium` | Piper voice |
| `JULIA_MODEL` | `llama3.2:1b` | Ollama model |
| `JULIA_PERSONALITY` | Rick-style | `normal` for a friendly one |
| `JULIA_NEEDS_NAME` | off | `1` requires "Julia" |
| `JULIA_READ_ONLINE` | off | `1` reads screen text with the online voice |
| `JULIA_CITY` | `Alexandria` | Weather |
| `JULIA_COUNTRY_CODE` | `20` | For WhatsApp numbers |

## Limits
Julia cannot read your messages or notifications, make video calls, edit code by herself, handle
Arabic speech reliably, use a low-power wake word, run on the phone, save plain voice notes as text,
restore window sessions or undo actions. The small AI model can be wrong.

## Privacy and safety
- Online, your speech goes to Google and replies to Microsoft (Edge TTS). Weather uses wttr.in.
- Turn pentest mode on before saying anything sensitive.
- Without the name requirement, videos or other people can trigger commands.
- Check shell commands on screen before confirming.
- USB and Wireless debugging give broad control of your phone. Turn them off when unused.
- Never commit contacts, notes or engagement folders.

## Troubleshooting
| Problem | Try |
|---|---|
| Missing feature or tool | "run doctor" |
| Not listening offline | Check `stt_worker.py` exists and the model is downloaded |
| Mic stops | Read the output; `systemctl --user restart julia` |
| Robotic voice | Install `edge-tts` and `mpv`, or set up Piper |
| Nothing is typed | Install `wtype` and click in a text field first |
| Music sounds fast | `cliamp speed 1` |
| Phone not reached | `adb devices`, or the `busctl` check above |
| Background output | `journalctl --user -u julia -n 50` |
| No glow | `/usr/bin/python3 edge_waves.py --demo` |
| Poor recognition | Full phrases, mic close, raise its volume |
| Two Julias | `pgrep -af "julia.py"` |
| ALSA or GTK theme warnings | Harmless if `Listening…` appears |

## Files
| File | Purpose |
|---|---|
| `julia.py`, `assistant.py` | Main program and core |
| `skills.py`, `tools.py`, `extras.py` | Commands, capture, reminders, reports |
| `modes.py`, `work.py` | Modes, data and security helpers |
| `personality.py` | Her character |
| `media.py`, `reader.py`, `phone.py`, `messaging.py` | Music and files, reading, calls, messages |
| `edge_waves.py`, `textbar.py` | Glow and command bar |
| `stt_worker.py`, `service.py` | Offline recognition, background service |
| `tests/` | Unit tests with stand-ins |
| `docs/` | Screenshots |

## Status
A personal project. The tests do not prove that microphone, lock, window, phone or recording
features work on a particular machine.

## License
TODO: choose a license.
