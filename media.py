"""Play music from ~/Music/cliamp and open folders or files by name."""
from __future__ import annotations

import difflib
import os
import re
import shutil
import subprocess
import time
import unicodedata
from pathlib import Path

MUSIC_DIR = Path.home() / "Music/cliamp"
AUDIO = {".webm", ".mp4", ".mka", ".m4b", ".aiff", ".aif", ".mp3", ".flac", ".wav", ".ogg", ".opus", ".m4a", ".aac", ".wma"}
# Too big to search inside. They can still be opened by their own name.
SKIP_INSIDE = {".cache", ".git", "node_modules", "__pycache__", ".venv", "Trash",
               ".steam", ".cargo", ".rustup", ".npm"}
ANY_SONG = {"", "music", "songs", "something", "a song", "some music", "my music"}
CONTROLS = {"pause": "pause", "pause music": "pause", "resume": "play", "resume music": "play",
            "next song": "next", "next track": "next", "previous song": "prev",
            "previous track": "prev", "stop music": "stop", "stop the music": "stop",
            "normal speed": "speed 1", "slow down": "speed 0.8", "speed up": "speed 1.25"}


def normalize(text: str) -> str:
    """".julia_contacts" and "julia contacts" compare as equal."""
    # Drop accents, so "jhene" matches "Jhené".
    text = "".join(c for c in unicodedata.normalize("NFKD", text.casefold())
                   if not unicodedata.combining(c))
    return " ".join(re.sub(r"[\W_]+", " ", text).split())


def music_dir() -> Path:
    """MUSIC_DIR, also accepting different capitals such as ~/Music/Cliamp."""
    parent = MUSIC_DIR.parent
    if not MUSIC_DIR.is_dir() and parent.is_dir():
        for child in parent.iterdir():
            if child.is_dir() and child.name.casefold() == MUSIC_DIR.name.casefold():
                return child
    return MUSIC_DIR


def all_songs() -> list[Path]:
    """Every audio file, following linked folders."""
    return sorted(Path(root, f) for root, _, files in os.walk(music_dir(), followlinks=True)
                  for f in files if Path(f).suffix.lower() in AUDIO)


def find_songs(query: str) -> list[Path]:
    """Songs matching a song, artist or folder name. Empty query means everything."""
    songs = all_songs()
    wanted = normalize(query)
    if wanted in ANY_SONG:
        return songs
    names = {s: normalize(str(s.relative_to(music_dir()).with_suffix(""))) for s in songs}
    words = wanted.split()
    matches = [s for s in songs if all(w in names[s] for w in words)]
    if matches:
        return matches
    # Forgive a misheard letter or two.
    stems = {normalize(re.sub(r"^\d+\W*", "", s.stem)): s for s in songs}
    return [stems[n] for n in difflib.get_close_matches(wanted, list(stems), n=1, cutoff=0.6)]


def playing() -> bool:
    """True only while music is audibly playing, not just because cliamp is open."""
    if not running() or not shutil.which("cliamp"):
        return False
    try:
        result = subprocess.run(["cliamp", "status", "--json"], capture_output=True,
                                text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return False
    return bool(re.search(r'"(?:state|status)"\s*:\s*"playing"|"playing"\s*:\s*true',
                          result.stdout, re.I))


def running() -> bool:
    if not shutil.which("pgrep"):
        return False
    return subprocess.run(["pgrep", "-x", "cliamp"], capture_output=True, timeout=3).returncode == 0


def control(action: str) -> bool:
    if not shutil.which("cliamp"):
        return False
    try:
        return subprocess.run(["cliamp", *action.split()], capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def play(songs: list[Path], shuffle: bool, launch) -> bool:
    """Replace any running player with one playing these songs in the background."""
    if not shutil.which("cliamp"):
        return False
    if running():
        subprocess.run(["pkill", "-x", "cliamp"], capture_output=True, timeout=3)
        time.sleep(0.5)
    args = ["--auto-play", *(["--shuffle"] if shuffle else []), *map(str, songs)]
    return launch(["cliamp", "--daemon", *args]) or launch(["xdg-terminal-exec", "cliamp", *args])


# Folders full of program files: their matches go last.
LIBRARY = {"anaconda3", "miniconda3", "site-packages", "node_modules", "pkgs", ".gradle",
           ".pub-cache", ".local", ".config", ".netbeans", ".gemini"}


def find_paths(name: str, folders: bool = True) -> list[Path]:
    """Folders (or files) under your home with this name, hidden ones included."""
    wanted = normalize(re.sub(r"^dot\s+", "", name.strip(), flags=re.I))
    if not wanted:
        return []
    home = Path.home()
    plural = {wanted, wanted + "s", wanted.removesuffix("s")}  # "download" -> Downloads
    found: list[tuple[tuple, Path]] = []
    for root, dirs, files in os.walk(home):
        for entry in (dirs if folders else files):
            candidate = normalize(entry if folders else Path(entry).stem)
            exact = candidate in plural or normalize(entry) in plural
            if exact or (len(wanted) >= 3 and wanted in candidate):
                path = Path(root, entry)
                parents = path.relative_to(home).parts[:-1]
                rank = (any(p in LIBRARY for p in parents), not exact,
                        any(p.startswith(".") for p in parents), len(parents), str(path))
                found.append((rank, path))
        dirs[:] = [d for d in dirs if d not in SKIP_INSIDE]
    return [path for _, path in sorted(found)]


# Short forms, also accepted without her name while music plays.
CONTROLS.update({"next": "next", "skip": "next", "skip song": "next", "next one": "next",
                 "prev": "prev", "previous": "prev", "last song": "prev", "go back": "prev",
                 "continue": "play", "continue music": "play"})
