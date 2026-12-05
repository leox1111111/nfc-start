"""Czy użytkownik jest zalogowany graficznie (loginctl + znacznik sesji)."""

from __future__ import annotations

import getpass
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


def helper_alive(heartbeat: Path, now: float | None = None) -> bool:
    try:
        age = (now if now is not None else time.time()) - heartbeat.stat().st_mtime
    except FileNotFoundError:
        return False
    return age <= HEARTBEAT_MAX_AGE
