"""Draft WhatsApp messages in ZapZap. Nothing is sent until you say so."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from urllib.parse import quote

COUNTRY = os.getenv("JULIA_COUNTRY_CODE", "20")  # Egypt
REQUEST = re.compile(
    r"(?:send (?:a )?(?:whats ?app (?:message )?|message )to|message|text|whats ?app) "
    r"(.+?)(?: on whats ?app)?,? (?:saying|say|that says)[ ,:]+(.+)", re.I)


def international(number: str) -> str:
    """WhatsApp links need digits only, starting with the country code."""
    digits = re.sub(r"\D", "", number)
    if number.strip().startswith("+"):
        return digits
    if digits.startswith("00"):
        return digits[2:]
    if digits.startswith("0"):
        return COUNTRY + digits[1:]
    return digits


def link(number: str, message: str) -> str:
    return f"whatsapp://send?phone={international(number)}&text={quote(message)}"


def open_draft(number: str, message: str, launch) -> bool:
    url = link(number, message)
    if shutil.which("zapzap"):
        return launch(["zapzap", url])
    if shutil.which("flatpak") and subprocess.run(
            ["flatpak", "info", "com.rtosta.zapzap"], capture_output=True).returncode == 0:
        return launch(["flatpak", "run", "com.rtosta.zapzap", url])
    return launch(["xdg-open", url])


def press_send() -> str | None:
    """Press Enter, but only inside WhatsApp. Returns a problem, or None."""
    try:
        out = subprocess.run(["hyprctl", "activewindow", "-j"], capture_output=True,
                             text=True, timeout=5).stdout
        cls = str(json.loads(out).get("class", "")).lower()
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return "I can't tell which window is focused."
    if "zapzap" not in cls and "whatsapp" not in cls:
        return "Click the WhatsApp window first, then say Julia send."
    if not shutil.which("wtype"):
        return "Install wtype so I can press Enter."
    sent = subprocess.run(["wtype", "-k", "Return"], timeout=5).returncode == 0
    return None if sent else "I couldn't press Enter."
