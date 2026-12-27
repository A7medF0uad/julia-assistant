"""Call people through your Android phone using adb.

Bluetooth carries the call audio; adb (USB or Wireless debugging) starts the call.
Contacts are read from the phone and are not saved on the laptop.
"""
from __future__ import annotations

import difflib
import json
import quopri
import re
import shlex
import shutil
import subprocess
from pathlib import Path

# Optional spoken names, e.g. {"mom": "ماما", "ali": "Ali Hassan FCDS"}
ALIASES = Path.home() / ".julia_contacts.json"
WHATSAPP_CALL = "vnd.android.cursor.item/vnd.com.whatsapp.voip.call"


class PhoneError(Exception):
    pass


# Exported from the phone's Contacts app. Used instead of adb when present.
VCF = Path.home() / ".julia_contacts.vcf"
TELEPHONY = "org.pipewire.Telephony"


def _busctl(*args: str) -> str | None:
    try:
        result = subprocess.run(["busctl", "--user", *args], capture_output=True,
                                text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        print(result.stderr.strip())
        return None
    return result.stdout


def bluetooth_phone() -> str | None:
    """D-Bus path of a phone connected for Bluetooth calls, if any."""
    tree = _busctl("tree", "--list", TELEPHONY) or ""
    found = re.search(r"^/org/pipewire/Telephony/ag\d+$", tree, re.M)
    return found[0] if found else None


def read_vcf(text: str) -> list[tuple[str, str]]:
    """(name, number) pairs from a vCard export, including encoded Arabic names."""
    text = re.sub(r"=\r?\n", "", text)   # quoted-printable soft line breaks
    text = re.sub(r"\r?\n[ \t]", "", text)  # folded lines
    entries, name = [], ""
    for line in text.splitlines():
        head, _, value = line.partition(":")
        field = head.split(";")[0].split(".")[-1].upper()
        if field == "FN":
            if "QUOTED-PRINTABLE" in head.upper():
                value = quopri.decodestring(value.encode()).decode("utf-8", "replace")
            name = value.strip()
        elif field == "TEL" and name:
            number = re.sub(r"[^+\d]", "", value)
            if number:
                entries.append((name, number))
        elif field == "END":
            name = ""
    return list(dict.fromkeys(entries))


def adb(*args: str) -> str:
    """Run a command on the phone."""
    if not shutil.which("adb"):
        raise PhoneError("adb isn't installed.")
    command = " ".join(shlex.quote(a) for a in args)  # the phone's shell re-reads it
    try:
        result = subprocess.run(["adb", "shell", command], capture_output=True, text=True,
                                errors="replace", timeout=20)
    except (OSError, subprocess.SubprocessError) as error:
        raise PhoneError("The phone didn't answer.") from error
    output = result.stdout + result.stderr
    if result.returncode != 0 or re.search(r"^(Error|java\.lang\.\w*Exception)", output, re.M):
        print(output.strip())
        raise PhoneError("I couldn't reach your phone. Check the adb connection.")
    return output


def _query(uri: str, columns: str, where: str = "") -> list[tuple[str, str]]:
    """Return (name, value) pairs from the phone's contacts."""
    args = ["content", "query", "--uri", uri, "--projection", f"display_name:{columns}"]
    if where:
        args += ["--where", where]
    pattern = rf"^Row: \d+ display_name=(.*), {columns}=(.*)$"
    return [(n.strip(), v.strip()) for n, v in re.findall(pattern, adb(*args), re.M)]


def contacts(app: str) -> list[tuple[str, str]]:
    if app == "whatsapp":
        return _query("content://com.android.contacts/data", "_id",
                      f"mimetype='{WHATSAPP_CALL}'")
    if VCF.exists():
        return read_vcf(VCF.read_text("utf-8", errors="replace"))
    rows = _query("content://com.android.contacts/data/phones", "data1")
    cleaned = [(name, re.sub(r"[^+\d]", "", number)) for name, number in rows]
    return list(dict.fromkeys((n, v) for n, v in cleaned if v))


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^\w ]", " ", text.casefold()).split())


def find(said: str, entries: list[tuple[str, str]]) -> tuple[bool, list[tuple[str, str]]]:
    """Return (exact, matches). Anything not exact should be confirmed."""
    try:
        aliases = {_norm(k): v for k, v in json.loads(ALIASES.read_text("utf-8")).items()}
    except (OSError, ValueError, AttributeError):
        aliases = {}
    wanted = _norm(aliases.get(_norm(said), said))
    exact = [e for e in entries if _norm(e[0]) == wanted]
    if exact:
        return True, exact
    partial = [e for e in entries if wanted and set(wanted.split()) <= set(_norm(e[0]).split())]
    if partial:
        return False, partial
    close = difflib.get_close_matches(wanted, [_norm(n) for n, _ in entries], n=3, cutoff=0.75)
    return False, [e for e in entries if _norm(e[0]) in close]


def call(app: str, value: str) -> None:
    if app == "whatsapp":
        adb("am", "start", "-a", "android.intent.action.VIEW",
            "-d", f"content://com.android.contacts/data/{value}",
            "-t", WHATSAPP_CALL, "-p", "com.whatsapp")
        return
    gateway = bluetooth_phone()
    if gateway is None:  # no Bluetooth calling: try adb instead
        adb("am", "start", "-a", "android.intent.action.CALL", "-d", f"tel:{value}")
    elif _busctl("call", TELEPHONY, gateway, f"{TELEPHONY}.AudioGateway1",
                 "Dial", "s", value) is None:
        raise PhoneError("Your phone refused the Bluetooth call.")


def hang_up() -> None:
    gateway = bluetooth_phone()
    if gateway and _busctl("call", TELEPHONY, gateway,
                           f"{TELEPHONY}.AudioGateway1", "HangupAll") is not None:
        return
    adb("input", "keyevent", "KEYCODE_ENDCALL")
