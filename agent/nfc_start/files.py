"""Odbieranie plików z telefonu: bezpieczne nazwy, folder docelowy, powiadomienie."""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path

log = logging.getLogger("nfc_start.files")

MAX_UPLOAD = 4 * 1024**3  # 4 GB na plik
MAX_NAME = 180
_BAD = re.compile(r'[\x00-\x1f/\\:*?"<>|]')


def downloads_dir() -> Path:
    """Folder Pobrane wg ustawień użytkownika (np. ~/Pobrane po polsku)."""
    try:
        out = subprocess.run(["xdg-user-dir", "DOWNLOAD"], capture_output=True, text=True,
                             timeout=3, check=False).stdout.strip()
        if out and out != str(Path.home()):
            return Path(out)
    except (OSError, subprocess.TimeoutExpired):
        pass
    for name in ("Pobrane", "Downloads"):
        if (Path.home() / name).is_dir():
            return Path.home() / name
    return Path.home() / "Downloads"


def upload_dir(configured: str = "") -> Path:
    if configured:
        return Path(os.path.expanduser(configured))
    return downloads_dir() / "NFC Start"


def safe_filename(name: str) -> str:
    """Tylko nazwa pliku: bez folderów, znaków sterujących i ukrytych plików."""
    name = unicodedata.normalize("NFC", name or "")
    name = name.replace("\\", "/").split("/")[-1]
    name = _BAD.sub("_", name).strip().strip(".")
    if not name:
        name = "plik"
    if len(name) > MAX_NAME:
        stem, dot, ext = name.rpartition(".")
        if dot and len(ext) <= 10:
            name = stem[: MAX_NAME - len(ext) - 1] + "." + ext
        else:
            name = name[:MAX_NAME]
    return name


def unique_path(folder: Path, name: str) -> Path:
    """zdjecie.jpg -> zdjecie (1).jpg, jeśli plik już istnieje."""
    target = folder / name
    if not target.exists():
        return target
    stem, dot, ext = name.rpartition(".")
    if not dot or not stem:
        stem, ext = name, ""
    for i in range(1, 10000):
        candidate = folder / (f"{stem} ({i}).{ext}" if ext else f"{stem} ({i})")
        if not candidate.exists():
            return candidate
    raise FileExistsError(name)


def notify_received(paths: list[Path]) -> None:
    """Powiadomienie na pulpicie (gdy użytkownik jest zalogowany)."""
    if not paths or not shutil.which("notify-send"):
        return
    text = paths[0].name if len(paths) == 1 else f"{len(paths)} pliki"
    try:
        subprocess.Popen(
            ["notify-send", "-i", "document-save", "-a", "NFC Start",
             "Odebrano z telefonu", f"{text}\n{paths[0].parent}"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except OSError:
        pass
