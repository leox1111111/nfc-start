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


def stats(items: list[dict], days: int = 7, now: float | None = None) -> dict:
    """Ile razy uruchamiano setupy i jak długo trwały (od startu do Koniec pracy)."""
    now = now or time.time()
    since = now - days * 86400
    per: dict[str, dict] = {}
    open_runs: dict[str, float] = {}
    for e in sorted(items, key=lambda x: x.get("time", 0)):
        t = e.get("time", 0)
        if t < since or e.get("state") == "cancelled":
            continue
        key = e.get("setup_id") or e.get("setup", "?")
        row = per.setdefault(key, {"setup": e.get("setup", "?"), "runs": 0, "stops": 0, "minutes": 0.0})
        if e.get("action") == "stop":
            row["stops"] += 1
            start = open_runs.pop(key, None)
            if start is not None and t - start < 24 * 3600:
                row["minutes"] += (t - start) / 60
        else:
            row["runs"] += 1
            open_runs[key] = t
    rows = sorted(per.values(), key=lambda r: (-r["minutes"], -r["runs"]))
    for r in rows:
        r["minutes"] = round(r["minutes"])
    return {"days": days, "setups": rows}
