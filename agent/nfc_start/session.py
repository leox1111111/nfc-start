"""Czy użytkownik jest zalogowany graficznie (loginctl + znacznik sesji)."""

from __future__ import annotations

import getpass
import os
import subprocess
import time
from pathlib import Path

GRAPHICAL_TYPES = {"x11", "wayland", "mir"}
HEARTBEAT_MAX_AGE = 20.0


def parse_properties(text: str) -> dict[str, str]:
    props = {}
    for line in text.splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            props[key.strip()] = value.strip()
    return props


def is_graphical(props: dict[str, str]) -> bool:
    return (
        props.get("Type", "") in GRAPHICAL_TYPES
        and props.get("State", "") in {"active", "online"}
        and props.get("Remote", "no") == "no"
    )


def _loginctl(*args: str) -> str:
    try:
        out = subprocess.run(
            ["loginctl", *args], capture_output=True, text=True, timeout=5, check=False
        )
        return out.stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def graphical_sessions(user: str | None = None) -> list[str]:
    user = user or getpass.getuser()
    props = parse_properties(_loginctl("show-user", user, "-p", "Sessions"))
    result = []
    for sid in props.get("Sessions", "").split():
        sprops = parse_properties(
            _loginctl("show-session", sid, "-p", "Type", "-p", "State", "-p", "Remote")
        )
        if is_graphical(sprops):
            result.append(sid)
    return result


def session_locked(session_id: str | None) -> bool:
    if not session_id:
        return False
    props = parse_properties(_loginctl("show-session", session_id, "-p", "LockedHint"))
    return props.get("LockedHint", "no") == "yes"


def current_session_id() -> str | None:
    """Id sesji graficznej: ze zmiennej środowiska, a gdy jej brak (GNOME uruchamia
    autostart przez systemd) – pierwsza graficzna sesja użytkownika z loginctl."""
    sid = os.environ.get("XDG_SESSION_ID")
    if sid:
        return sid
    sessions = graphical_sessions()
    return sessions[0] if sessions else None


def lock_session(session_id: str | None) -> bool:
    """Blokuje ekran. logind pozwala właścicielowi sesji bez hasła."""
    if not session_id:
        return False
    return _loginctl_ok("lock-session", session_id)


def unlock_session(session_id: str | None) -> bool:
    if not session_id:
        return False
    return _loginctl_ok("unlock-session", session_id)


def _loginctl_ok(*args: str) -> bool:
    try:
        return subprocess.run(["loginctl", *args], capture_output=True, timeout=5,
                              check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def helper_alive(heartbeat: Path, now: float | None = None) -> bool:
    try:
        age = (now if now is not None else time.time()) - heartbeat.stat().st_mtime
    except FileNotFoundError:
        return False
    return age <= HEARTBEAT_MAX_AGE
