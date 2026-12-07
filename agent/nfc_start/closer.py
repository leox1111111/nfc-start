"""Koniec pracy: zamykanie aplikacji uruchomionych przez setup.

Na Waylandzie aplikacja nie może zamknąć cudzego okna, więc agent wysyła
SIGTERM do procesów użytkownika, które pasują do pliku .desktop (program
z linii Exec, snap, flatpak). Programy zapisują stan jak przy zwykłym
zamknięciu (np. Firefox, VS Code).
"""

from __future__ import annotations

import logging
import os
import shlex
import shutil
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("nfc_start.closer")

# Programy, które po starcie przekazują pracę innemu procesowi.
ALIASES = {
    "gnome-terminal": ["gnome-terminal-server"],
    "nautilus": ["nautilus"],
}


@dataclass(frozen=True)
class Targets:
    binaries: tuple[str, ...] = ()      # nazwy programów (basename)
    paths: tuple[str, ...] = ()         # pełne ścieżki (realpath)
    snap: str = ""                      # nazwa snapa
    flatpak: str = ""                   # id flatpaka

    @property
    def empty(self) -> bool:
        return not (self.binaries or self.paths or self.snap or self.flatpak)


def targets_from_exec(exec_line: str) -> Targets:
    try:
        tokens = shlex.split(exec_line)
    except ValueError:
        tokens = exec_line.split()
    tokens = [t for t in tokens if not t.startswith("%")]
    while tokens and (tokens[0] == "env" or ("=" in tokens[0] and not tokens[0].startswith("/"))):
        tokens.pop(0)
    if not tokens:
        return Targets()
    prog = tokens[0]
    name = os.path.basename(prog)
    if name == "flatpak" and "run" in tokens:
        rest = [t for t in tokens[tokens.index("run") + 1:] if not t.startswith("-")]
        return Targets(flatpak=rest[0] if rest else "")
    if prog.startswith("/snap/bin/") or name == "snap":
        snap = name if name != "snap" else (tokens[2] if len(tokens) > 2 and tokens[1] == "run" else "")
        return Targets(snap=snap.split(".")[0])
    binaries = [name] + ALIASES.get(name, [])
    resolved = shutil.which(prog) if "/" not in prog else prog
    paths = (os.path.realpath(resolved),) if resolved else ()
    return Targets(binaries=tuple(binaries), paths=paths)


@dataclass(frozen=True)
class Proc:
    pid: int
    exe: str
    argv0: str
    comm: str


def matches(proc: Proc, t: Targets) -> bool:
    if t.snap and proc.exe.startswith(f"/snap/{t.snap}/"):
        return True
    if t.paths and proc.exe in t.paths:
        return True
    base0 = os.path.basename(proc.argv0)
    exe_base = os.path.basename(proc.exe)
    for b in t.binaries:
        if b in (base0, exe_base) or proc.comm == b[:15]:
            return True
    return False


def user_processes() -> list[Proc]:
    uid, me = os.getuid(), os.getpid()
    procs = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid == me:
            continue
        try:
            if entry.stat().st_uid != uid:
                continue
            exe = os.path.realpath(entry / "exe")
            argv = (entry / "cmdline").read_bytes().split(b"\0")
            comm = (entry / "comm").read_text().strip()
        except OSError:
            continue
        procs.append(Proc(pid, exe, argv[0].decode(errors="replace") if argv else "", comm))
    return procs


def close_targets(t: Targets, procs: list[Proc] | None = None, kill=os.kill) -> int:
    """Wysyła SIGTERM. Zwraca liczbę procesów."""
    if t.flatpak:
        try:
            subprocess.run(["flatpak", "kill", t.flatpak], capture_output=True, timeout=5, check=False)
            return 1
        except (OSError, subprocess.TimeoutExpired):
            return 0
    count = 0
    for p in procs if procs is not None else user_processes():
        if matches(p, t):
            try:
                kill(p.pid, signal.SIGTERM)
                count += 1
            except ProcessLookupError:
                pass
            except PermissionError:
                log.warning("Brak uprawnień do zamknięcia %s", p.pid)
    return count


def close_app(app_id: str) -> tuple[bool, str]:
    from .desktop import find_app

    app = find_app(app_id)
    if app is None:
        return False, "nie znaleziono aplikacji"
    import configparser

    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    parser.read(app.path, encoding="utf-8")
    targets = targets_from_exec(parser["Desktop Entry"].get("Exec", ""))
    if targets.empty:
        return False, "nie rozpoznano programu"
    n = close_targets(targets)
    return True, "zamknięto" if n else "nie była uruchomiona"


def close_step(step: dict) -> tuple[bool, str] | None:
    """Zamyka to, co krok uruchomił. None = krok nie ma czego zamykać."""
    kind = step.get("kind", "app")
    if kind == "app":
        return close_app(step["app_id"])
    if kind == "music":
        n = close_leox()
        return True, "zatrzymano muzykę" if n else "muzyka nie grała"
    return None


LEOX_APP_DIR = Path.home() / ".local/share/leox-player/app"


def close_leox(kill=os.kill) -> int:
    """Leox Player: python main.py z katalogu aplikacji + jego mpv (gniazdo leox-mpv-*)."""
    app_dir = os.path.realpath(LEOX_APP_DIR)
    uid, count = os.getuid(), 0
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if entry.stat().st_uid != uid:
                continue
            cmdline = (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
            cwd = os.path.realpath(entry / "cwd")
        except OSError:
            continue
        if ("main.py" in cmdline and cwd == app_dir) or "leox-mpv-" in cmdline:
            try:
                kill(int(entry.name), signal.SIGTERM)
                count += 1
            except (ProcessLookupError, PermissionError):
                pass
    return count


def running_apps(apps=None, procs: list[Proc] | None = None) -> list[dict]:
    """Aplikacje z menu, które mają teraz uruchomione procesy."""
    import configparser

    from .desktop import list_apps

    procs = procs if procs is not None else user_processes()
    out = []
    for app in apps if apps is not None else list_apps():
        parser = configparser.ConfigParser(interpolation=None, strict=False)
        parser.optionxform = str
        try:
            parser.read(app.path, encoding="utf-8")
            targets = targets_from_exec(parser["Desktop Entry"].get("Exec", ""))
        except (configparser.Error, KeyError, OSError, UnicodeDecodeError):
            continue
        if targets.empty or targets.flatpak:
            continue
        n = sum(1 for p in procs if matches(p, targets))
        if n:
            out.append({**app.to_json(), "processes": n})
    return out
