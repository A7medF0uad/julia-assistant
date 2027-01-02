"""Data science and pentest helpers. Everything here is local; nothing scans a target."""
from __future__ import annotations

import csv
import hashlib
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import assistant as a
import media

PROJECTS = Path.home() / "Projects"
ENGAGEMENTS = Path.home() / "Pentest"
SCOPE = """# {name}

- Written authorisation: TODO
- In scope: TODO
- Out of scope: TODO
- Testing window: TODO
"""


def _run(*cmd: str) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _say(text: str) -> None:
    print(text)
    a.speak(text)


def _slug(name: str) -> str:
    return re.sub(r"[^\w-]+", "-", name.lower()).strip("-")


def resources() -> str:
    memory = dict(re.findall(r"(\w+):\s+(\d+)", Path("/proc/meminfo").read_text()))
    parts = [f"{int(memory['MemAvailable']) / 1e6:.1f} gigabytes of memory free",
             f"{shutil.disk_usage(Path.home()).free / 1e9:.0f} gigabytes of disk free"]
    if shutil.which("nvidia-smi"):
        if gpu := _run("nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"):
            parts.append(f"GPU at {gpu.splitlines()[0]} percent")
    return ", ".join(parts) + "."


def describe(path: Path) -> str:
    with path.open(newline="", encoding="utf-8", errors="replace") as file:
        reader = csv.reader(file)
        header = next(reader, [])
        rows, missing = 0, [0] * len(header)
        for row in reader:
            rows += 1
            for i in range(len(header)):
                missing[i] += i >= len(row) or not row[i].strip()
    gaps = [f"{name} {count}" for name, count in zip(header, missing) if count]
    print("Columns:", ", ".join(header))
    return (f"{path.name}: {rows} rows, {len(header)} columns. "
            + ("Missing values: " + ", ".join(gaps[:5]) if gaps else "No missing values") + ".")


def new_folder(root: Path, name: str, folders: tuple, readme: str, text: str) -> None:
    path = root / _slug(name)
    if not _slug(name) or path.exists():
        return _say("That name is empty or already taken.")
    for folder in folders:
        (path / folder).mkdir(parents=True)
    (path / readme).write_text(text, "utf-8")
    _say(f"Created {path.name}.")


def latest_engagement() -> Path | None:
    found = [p for p in ENGAGEMENTS.glob("*") if p.is_dir()]
    return max(found, key=lambda p: (p / "scope.md").stat().st_mtime
               if (p / "scope.md").exists() else 0, default=None)


def handle(clean: str) -> bool:
    """Returns False if the phrase isn't one of these commands."""
    key = " ".join(clean.lower().replace(",", " ").split())
    if key in {"system resources", "check resources"}:
        _say(resources())
    elif m := re.fullmatch(r"(?:describe|profile) (?:the )?(?:data ?set|csv|data) (.+)", key):
        found = [p for p in media.find_paths(m[1], folders=False) if p.suffix.lower() == ".csv"]
        _say(describe(found[0]) if found else f"I couldn't find a CSV called {m[1]}.")
    elif m := re.fullmatch(r"new (?:data )?project (.+)", key):
        new_folder(PROJECTS, m[1], ("data", "notebooks", "src"), "README.md",
                   f"# {m[1]}\n\nTODO: goal, data source, results.\n")
    elif m := re.fullmatch(r"new engagement (.+)", key):
        new_folder(ENGAGEMENTS, m[1], ("scans", "evidence"), "scope.md", SCOPE.format(name=m[1]))
    elif m := re.match(r"(?:add )?finding[ :,]+(.+)", clean, re.I):
        if folder := latest_engagement():
            with (folder / "findings.md").open("a", encoding="utf-8") as file:
                file.write(f"- {datetime.now():%Y-%m-%d %H:%M} {m[1]}\n")
            _say(f"Added to {folder.name}.")
        else:
            _say("Say new engagement and a name first.")
    elif key in {"my ip", "what's my ip", "ip address"}:
        _say(_run("ip", "-brief", "-4", "address") or "I couldn't read the addresses.")
    elif key in {"open ports", "listening ports"}:
        ports = sorted({int(p) for p in re.findall(r":(\d+)\s+\S+:\*", _run("ss", "-tuln"))})
        _say(f"Listening ports: {', '.join(map(str, ports))}." if ports else "No listening ports found.")
    elif key == "vpn status":
        links = re.findall(r"^((?:tun|wg|tailscale|proton)\S*)", _run("ip", "-brief", "link"), re.M)
        _say(f"VPN interface present: {', '.join(links)}." if links else "I see no VPN interface.")
    elif m := re.fullmatch(r"hash (?:the )?file (.+)", key):
        found = media.find_paths(m[1], folders=False)
        if found:
            with found[0].open("rb") as file:
                digest = hashlib.file_digest(file, "sha256").hexdigest()
            print(f"SHA-256 {found[0]}: {digest}")
            a.speak("The hash is on screen.")
        else:
            a.speak(f"I couldn't find {m[1]}.")
    else:
        return False
    return True
