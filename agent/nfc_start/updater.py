"""Automatyczna aktualizacja agenta z GitHuba (`nfc-start update`, timer systemd).

Kod jest pobierany do ~/.local/share/nfc-start/repo, a pakiet nfc_start
podmieniany w ~/.local/share/nfc-start. Setupy i token (w ~/.config/nfc-start)
zostają bez zmian – nowe wersje czytają stary format setupów.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path

log = logging.getLogger("nfc_start.updater")

REPO_URL = "https://github.com/leox1111111/nfc-start.git"
BRANCH = "main"
SHARE = Path.home() / ".local/share/nfc-start"
REPO = SHARE / "repo"
COMMIT_FILE = SHARE / "installed-commit"
REQUIRED_PACKAGES = [
    "python3-gi", "python3-gi-cairo", "gir1.2-gtk-4.0", "python3-aiohttp", "python3-qrcode",
    "wmctrl", "libglib2.0-bin", "git", "pulseaudio-utils", "brightnessctl", "libnotify-bin",
    "python3-evdev", "playerctl", "python3-pil",
]


def installed_commit() -> str:
    try:
        return COMMIT_FILE.read_text().strip()
    except OSError:
        return ""


def _git(*args: str, timeout: float = 120) -> str:
    out = subprocess.run(["git", *args], capture_output=True, text=True, timeout=timeout, check=True)
    return out.stdout.strip()


def missing_packages(packages: list[str] | None = None) -> list[str]:
    missing = []
    for pkg in packages or REQUIRED_PACKAGES:
        res = subprocess.run(["dpkg-query", "-W", "-f=${Status}", pkg],
                             capture_output=True, text=True, check=False)
        if "install ok installed" not in res.stdout:
            missing.append(pkg)
    return missing


def _notify(text: str) -> None:
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "NFC Start", text], check=False)


def install_package_dir(src: Path, dest_parent: Path) -> None:
    """Podmienia katalog nfc_start atomowo (kopia obok + zamiana nazw)."""
    dest = dest_parent / "nfc_start"
    tmp = dest_parent / "nfc_start.new"
    old = dest_parent / "nfc_start.old"
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(src, tmp, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.rmtree(old, ignore_errors=True)
    if dest.exists():
        dest.rename(old)
    tmp.rename(dest)
    shutil.rmtree(old, ignore_errors=True)


def update(force: bool = False) -> int:
    try:
        if (REPO / ".git").is_dir():
            _git("-C", str(REPO), "fetch", "-q", "--depth", "1", "origin", BRANCH)
            _git("-C", str(REPO), "reset", "-q", "--hard", f"origin/{BRANCH}")
        else:
            SHARE.mkdir(parents=True, exist_ok=True)
            _git("clone", "-q", "--depth", "1", "--branch", BRANCH, REPO_URL, str(REPO))
        new = _git("-C", str(REPO), "rev-parse", "HEAD")
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("Aktualizacja: brak dostępu do GitHuba (%s)", exc)
        print(f"Nie udało się pobrać aktualizacji: {exc}")
        return 1

    if new == installed_commit() and not force:
        print(f"Agent aktualny ({new[:7]}).")
        return 0

    install_package_dir(REPO / "agent" / "nfc_start", SHARE)
    COMMIT_FILE.write_text(new + "\n")
    log.info("Zaktualizowano agenta do %s", new[:7])
    print(f"Zaktualizowano do {new[:7]}.")

    missing = missing_packages()
    if missing:
        msg = ("Nowa wersja potrzebuje pakietów: " + " ".join(missing)
               + ". Uruchom: sudo apt install " + " ".join(missing))
        log.warning(msg)
        print(msg)
        _notify(msg)

    # Serwer startuje od nowa; proces sesji sam wykryje nowe pliki i się przeładuje.
    subprocess.run(["systemctl", "--user", "restart", "nfc-start.service"], check=False)
    return 0
