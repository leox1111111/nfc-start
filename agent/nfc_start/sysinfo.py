"""Stan komputera: bateria, temperatura, procesor, pamięć, dysk (z /proc i /sys, bez dodatkowych pakietów)."""

from __future__ import annotations

import os
import shutil
import socket
import time
from pathlib import Path


def _read(path: Path | str) -> str:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ""


def cpu_percent(sample: float = 0.3, stat: str = "/proc/stat") -> float | None:
    def snap():
        parts = _read(stat).splitlines()[0].split()[1:] if _read(stat) else []
        vals = [int(x) for x in parts]
        if len(vals) < 4:
            return None
        idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
        return idle, sum(vals)

    a = snap()
    if a is None:
        return None
    time.sleep(sample)
    b = snap()
    if b is None or b[1] == a[1]:
        return None
    return round(100 * (1 - (b[0] - a[0]) / (b[1] - a[1])), 1)


def memory(meminfo: str = "/proc/meminfo") -> dict | None:
    info = {}
    for line in _read(meminfo).splitlines():
        key, _, rest = line.partition(":")
        if rest.strip():
            info[key] = int(rest.split()[0]) * 1024
    if "MemTotal" not in info:
        return None
    avail = info.get("MemAvailable", info.get("MemFree", 0))
    return {"total": info["MemTotal"], "used": info["MemTotal"] - avail}


def disk(path: str = "/") -> dict:
    u = shutil.disk_usage(path)
    return {"total": u.total, "used": u.used, "free": u.free}


def battery(root: str = "/sys/class/power_supply") -> dict | None:
    base = Path(root)
    if not base.is_dir():
        return None
    for dev in sorted(base.iterdir()):
        if _read(dev / "type") == "Battery" and _read(dev / "capacity"):
            return {"percent": int(_read(dev / "capacity")), "status": _read(dev / "status") or "Unknown"}
    return None


def temperature(root: str = "/sys/class/thermal") -> float | None:
    """Najwyższa temperatura spośród stref procesora (°C)."""
    best = None
    base = Path(root)
    if base.is_dir():
        for zone in base.glob("thermal_zone*"):
            raw = _read(zone / "temp")
            if raw.lstrip("-").isdigit():
                t = int(raw) / 1000
                if 0 < t < 125:
                    best = t if best is None else max(best, t)
    return round(best, 1) if best is not None else None


def uptime() -> int | None:
    raw = _read("/proc/uptime")
    return int(float(raw.split()[0])) if raw else None


def snapshot() -> dict:
    load = os.getloadavg() if hasattr(os, "getloadavg") else (0, 0, 0)
    return {
        "hostname": socket.gethostname(),
        "cpu_percent": cpu_percent(),
        "cpu_count": os.cpu_count(),
        "load": [round(x, 2) for x in load],
        "memory": memory(),
        "disk": disk("/"),
        "home_disk": disk(str(Path.home())),
        "battery": battery(),
        "temperature": temperature(),
        "uptime": uptime(),
    }
