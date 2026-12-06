"""Historia uruchomień: kto, kiedy, który setup i jak się skończył (JSON Lines)."""

from __future__ import annotations

import fcntl
import json
import os
import time
from pathlib import Path

MAX_LINES = 2000


def add(path: Path, entry: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"time": time.time(), **entry}, ensure_ascii=False) + "\n"
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.write(fd, line.encode("utf-8"))
        # Przycinanie co jakiś czas, żeby plik nie rósł bez końca.
        if os.fstat(fd).st_size > MAX_LINES * 400:
            os.lseek(fd, 0, os.SEEK_SET)
            lines = os.read(fd, os.fstat(fd).st_size).decode("utf-8", "replace").splitlines()[-MAX_LINES // 2:]
            os.ftruncate(fd, 0)
            os.lseek(fd, 0, os.SEEK_SET)
            os.write(fd, ("\n".join(lines) + "\n").encode("utf-8"))
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def read(path: Path, limit: int = 100) -> list[dict]:
    """Wpisy złączone po id polecenia, najnowsze pierwsze.

    Serwer zapisuje "received", proces sesji dopisuje wynik ("done", "errors", "cancelled").
    """
    if not path.exists():
        return []
    merged: dict[str, dict] = {}
    order: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        key = e.get("id") or f"_{len(order)}"
        if key not in merged:
            merged[key] = {}
            order.append(key)
        state = merged[key]
        if e.get("state") == "received":
            state.update(e)
        else:
            state.update({k: v for k, v in e.items() if k not in ("time",)})
            state["finished"] = e.get("time")
    items = [merged[k] for k in order if "setup" in merged[k]]
    return list(reversed(items))[: max(1, min(limit, 500))]
