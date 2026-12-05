"""Kolejka poleceń w pliku JSON Lines z blokadą fcntl.

Serwer (usługa systemd) dopisuje polecenia, a proces sesji graficznej
(autostart) je odbiera i pokazuje ekran konfiguracji. Dzięki temu
polecenie wysłane przed zalogowaniem czeka w pliku do zalogowania.
"""

from __future__ import annotations

import fcntl
import json
import os
import time
import uuid
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def _locked(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield fd
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def push(path: Path, setup: dict, source: str = "nfc", now: float | None = None,
         action: str = "run") -> dict:
    """Dopisuje polecenie (run = uruchom, stop = koniec pracy). Zwraca zapisany wpis."""
    item = {
        "id": uuid.uuid4().hex,
        "action": action,
        "created": now if now is not None else time.time(),
        "source": source,
        "setup": setup,
    }
    line = (json.dumps(item, ensure_ascii=False) + "\n").encode("utf-8")
    with _locked(path) as fd:
        os.lseek(fd, 0, os.SEEK_END)
        os.write(fd, line)
        os.fsync(fd)
    return item


def _read_all(fd: int) -> bytes:
    os.lseek(fd, 0, os.SEEK_SET)
    chunks = []
    while True:
        chunk = os.read(fd, 65536)
        if not chunk:
            break
        chunks.append(chunk)
    return b"".join(chunks)


def _parse(raw: bytes) -> list[dict]:
    items = []
    for line in raw.decode("utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue  # uszkodzona linia – pomijamy
        if isinstance(item, dict) and isinstance(item.get("setup"), dict):
            items.append(item)
    return items


def pop_all(path: Path, ttl_seconds: float | None = None, now: float | None = None) -> list[dict]:
    """Odbiera i usuwa wszystkie polecenia. Pomija przeterminowane."""
    if not path.exists():
        return []
    now = now if now is not None else time.time()
    with _locked(path) as fd:
        items = _parse(_read_all(fd))
        os.ftruncate(fd, 0)
    if ttl_seconds is not None:
        items = [i for i in items if now - float(i.get("created", 0)) <= ttl_seconds]
    return items


def peek(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with _locked(path) as fd:
        return _parse(_read_all(fd))
