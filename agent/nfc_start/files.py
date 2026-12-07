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


def notify_text(title: str, body: str) -> None:
    if not shutil.which("notify-send"):
        return
    try:
        subprocess.Popen(["notify-send", "-a", "NFC Start", title, body],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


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


# --- pliki z komputera na telefon (skrzynka nadawcza) ------------------------

def outbox_dir() -> Path:
    from .config import state_dir

    return state_dir() / "outbox"


def outbox_add(sources: list[Path], folder: Path | None = None) -> list[dict]:
    """Kopiuje pliki do skrzynki; telefon pobierze je przy najbliższym połączeniu."""
    import time
    import uuid

    folder = folder or outbox_dir()
    added = []
    for src in sources:
        src = Path(src)
        if not src.is_file():
            raise FileNotFoundError(str(src))
        fid = uuid.uuid4().hex[:16]
        dest_dir = folder / fid
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / safe_filename(src.name)
        try:
            os.link(src, dest)  # bez kopiowania, jeśli ten sam dysk
        except OSError:
            shutil.copy2(src, dest)
        (dest_dir / ".time").write_text(str(time.time()))
        added.append({"id": fid, "name": dest.name, "size": dest.stat().st_size})
    return added


def outbox_list(folder: Path | None = None) -> list[dict]:
    folder = folder or outbox_dir()
    items = []
    if not folder.is_dir():
        return items
    for d in sorted(folder.iterdir()):
        if not d.is_dir():
            continue
        files = [f for f in d.iterdir() if f.is_file() and not f.name.startswith(".")]
        if not files:
            continue
        try:
            t = float((d / ".time").read_text())
        except (OSError, ValueError):
            t = d.stat().st_mtime
        items.append({"id": d.name, "name": files[0].name, "size": files[0].stat().st_size, "time": t})
    return sorted(items, key=lambda i: i["time"])


def outbox_path(fid: str, folder: Path | None = None) -> Path | None:
    if not re.fullmatch(r"[0-9a-f]{16}", fid or ""):
        return None
    d = (folder or outbox_dir()) / fid
    if not d.is_dir():
        return None
    files = [f for f in d.iterdir() if f.is_file() and not f.name.startswith(".")]
    return files[0] if files else None


def outbox_remove(fid: str, folder: Path | None = None) -> bool:
    path = outbox_path(fid, folder)
    if path is None:
        return False
    shutil.rmtree(path.parent, ignore_errors=True)
    return True


# --- przeglądanie plików komputera (tylko odczyt, tylko katalog domowy) ------------

class OutsideHome(ValueError):
    pass


def home_path(rel: str, home: Path | None = None) -> Path:
    """Ścieżka względem katalogu domowego. Nie wychodzi poza niego (także przez dowiązania)."""
    home = (home or Path.home()).resolve()
    target = (home / (rel or "").lstrip("/")).resolve()
    if target != home and home not in target.parents:
        raise OutsideHome(rel)
    return target


def list_dir(rel: str, show_hidden: bool = False, home: Path | None = None) -> dict:
    home = (home or Path.home()).resolve()
    folder = home_path(rel, home)
    if not folder.is_dir():
        raise NotADirectoryError(rel)
    entries = []
    for p in folder.iterdir():
        if not show_hidden and p.name.startswith("."):
            continue
        try:
            st = p.stat()
            is_dir = p.is_dir()
            resolved = p.resolve()
        except OSError:
            continue
        if resolved != home and home not in resolved.parents:
            continue  # dowiązanie prowadzące poza katalog domowy
        entries.append({"name": p.name, "dir": is_dir, "size": 0 if is_dir else st.st_size,
                        "mtime": st.st_mtime})
    entries.sort(key=lambda e: (not e["dir"], e["name"].casefold()))
    rel_out = str(folder.relative_to(home)) if folder != home else ""
    return {"path": rel_out, "entries": entries}
