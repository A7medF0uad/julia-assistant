"""Run Julia in the background as a systemd user service.

    python service.py install     # start now and at every login
    python service.py uninstall
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

UNIT = Path.home() / ".config/systemd/user/julia.service"
SESSION = ["WAYLAND_DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE", "XDG_CURRENT_DESKTOP", "DISPLAY"]


def quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'


def unit_text(python: str, script: Path, path: str) -> str:
    return f"""[Unit]
Description=Julia voice assistant
PartOf=graphical-session.target
After=graphical-session.target

[Service]
ExecStart={quote(python)} {quote(str(script))}
Environment=JULIA_BACKGROUND=1 PYTHONUNBUFFERED=1
Environment={quote("PATH=" + path)}
Restart=on-failure
RestartSec=5
# Apps you asked her to open must stay open when she stops.
KillMode=process

[Install]
WantedBy=graphical-session.target
"""


def systemctl(*args: str) -> None:
    subprocess.run(["systemctl", "--user", *args], check=True)


def main() -> None:
    action = sys.argv[1] if len(sys.argv) > 1 else ""
    if action == "install":
        UNIT.parent.mkdir(parents=True, exist_ok=True)
        script = Path(__file__).resolve().with_name("julia.py")
        UNIT.write_text(unit_text(sys.executable, script, os.environ.get("PATH", "")))
        systemctl("import-environment", *[v for v in SESSION if v in os.environ])
        systemctl("daemon-reload")
        systemctl("enable", "julia.service")
        systemctl("restart", "julia.service")
        print("Julia is running in the background. Say 'show terminal' to watch her output.")
    elif action == "uninstall":
        subprocess.run(["systemctl", "--user", "disable", "--now", "julia.service"])
        UNIT.unlink(missing_ok=True)
        systemctl("daemon-reload")
        print("Background service removed.")
    else:
        sys.exit("Use: python service.py install | uninstall")


if __name__ == "__main__":
    main()
