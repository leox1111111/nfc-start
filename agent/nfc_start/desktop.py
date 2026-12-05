"""Odczyt zainstalowanych aplikacji z plików .desktop (bez GTK, łatwe do testów)."""

from __future__ import annotations

import configparser
import os
from dataclasses import dataclass
from pathlib import Path

ARG_CODES = ("%u", "%U", "%f", "%F")


@dataclass(frozen=True)
class DesktopApp:
    id: str
    name: str
    icon: str
    accepts_arg: bool
    path: str

    def to_json(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "icon": self.icon,
            "accepts_arg": self.accepts_arg,
        }


def application_dirs() -> list[Path]:
    """Katalogi applications/ wg specyfikacji XDG + snap + flatpak.

    Kolejność ma znaczenie: pierwszy znaleziony plik o danym id wygrywa
    (katalog użytkownika przesłania systemowe).
    """
    home = Path.home()
    data_home = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share")
    data_dirs = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    dirs = [data_home / "applications"]
    dirs += [Path(d) / "applications" for d in data_dirs.split(":") if d]
    dirs += [
        home / ".local/share/flatpak/exports/share/applications",
        Path("/var/lib/flatpak/exports/share/applications"),
        Path("/var/lib/snapd/desktop/applications"),
    ]
    seen: set[Path] = set()
    unique = []
    for d in dirs:
        if d not in seen:
            seen.add(d)
            unique.append(d)
    return unique


def desktop_id(base: Path, file: Path) -> str:
    """Id wg specyfikacji: ścieżka względna z '/' zamienionym na '-'."""
    return str(file.relative_to(base)).replace(os.sep, "-")


def _localized(entry: configparser.SectionProxy, key: str, langs: list[str]) -> str:
    for lang in langs:
        value = entry.get(f"{key}[{lang}]")
        if value:
            return value
    return entry.get(key, "")


def _langs() -> list[str]:
    raw = os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "pl_PL.UTF-8"
    raw = raw.split(".")[0].split("@")[0]
    out = [raw]
    if "_" in raw:
        out.append(raw.split("_")[0])
    return out


def parse_desktop_file(path: Path, app_id: str, langs: list[str] | None = None) -> DesktopApp | None:
    """Zwraca aplikację albo None, jeśli wpis ma być ukryty."""
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str  # klucze z rozróżnieniem wielkości liter
    try:
        parser.read(path, encoding="utf-8")
    except (configparser.Error, UnicodeDecodeError, OSError):
        return None
    if "Desktop Entry" not in parser:
        return None
    entry = parser["Desktop Entry"]
    if entry.get("Type", "Application") != "Application":
        return None
    if entry.get("NoDisplay", "false").lower() == "true":
        return None
    if entry.get("Hidden", "false").lower() == "true":
        return None
    exec_line = entry.get("Exec", "")
    if not exec_line:
        return None
    name = _localized(entry, "Name", langs if langs is not None else _langs())
    if not name:
        return None
    return DesktopApp(
        id=app_id,
        name=name,
        icon=entry.get("Icon", ""),
        accepts_arg=any(code in exec_line for code in ARG_CODES),
        path=str(path),
    )


def list_apps(dirs: list[Path] | None = None, langs: list[str] | None = None) -> list[DesktopApp]:
    found: dict[str, DesktopApp | None] = {}
    for base in dirs if dirs is not None else application_dirs():
        if not base.is_dir():
            continue
        for file in sorted(base.rglob("*.desktop")):
            app_id = desktop_id(base, file)
            if app_id in found:
                continue  # przesłonięty przez wcześniejszy katalog
            found[app_id] = parse_desktop_file(file, app_id, langs)
    apps = [a for a in found.values() if a is not None]
    return sorted(apps, key=lambda a: a.name.casefold())


def find_app(app_id: str, dirs: list[Path] | None = None) -> DesktopApp | None:
    for app in list_apps(dirs):
        if app.id == app_id:
            return app
    return None
