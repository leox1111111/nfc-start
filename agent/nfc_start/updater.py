"""Automatyczna aktualizacja agenta z GitHuba (`nfc-start update`, timer systemd).

Kod jest pobierany do ~/.local/share/nfc-start/repo, a pakiet nfc_start
podmieniany w ~/.local/share/nfc-start. Setupy i token (w ~/.config/nfc-start)
zostają bez zmian – nowe wersje czytają stary format setupów.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

log = logging.getLogger("nfc_start.updater")

REPO_URL = "https://github.com/leox1111111/nfc-start.git"
BRANCH = "main"
SHARE = Path.home() / ".local/share/nfc-start"
REPO = SHARE / "repo"
COMMIT_FILE = SHARE / "installed-commit"
CHECK_FILE = SHARE / "last-check"


def required_packages() -> list[str]:
    """Lista z agent/packages.txt (pobranej wersji), a gdy jej brak – wbudowana."""
    for path in (REPO / "agent" / "packages.txt", SHARE / "packages.txt"):
        try:
            names = [ln.split("#")[0].strip() for ln in path.read_text().splitlines()]
            names = [n for n in names if n]
            if names:
                return names
        except OSError:
            continue
    return ["python3-gi", "python3-gi-cairo", "gir1.2-gtk-4.0", "python3-aiohttp", "python3-qrcode", "git"]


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
    for pkg in packages or required_packages():
        res = subprocess.run(["dpkg-query", "-W", "-f=${Status}", pkg],
                             capture_output=True, text=True, check=False)
        if "install ok installed" not in res.stdout:
            missing.append(pkg)
    return missing


def _notify(text: str) -> None:
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "NFC Start", text], check=False)


def install_package_dir(src: Path, dest_parent: Path) -> None:
    """Podmienia katalog nfc_start (kopia obok + zamiana nazw). Poprzednia wersja zostaje
    jako nfc_start.prev – do cofnięcia, gdy nowa nie wystartuje."""
    dest = dest_parent / "nfc_start"
    tmp = dest_parent / "nfc_start.new"
    prev = dest_parent / "nfc_start.prev"
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(src, tmp, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.rmtree(prev, ignore_errors=True)
    if dest.exists():
        dest.rename(prev)
    tmp.rename(dest)


def rollback(dest_parent: Path) -> bool:
    dest = dest_parent / "nfc_start"
    prev = dest_parent / "nfc_start.prev"
    if not prev.is_dir():
        return False
    shutil.rmtree(dest, ignore_errors=True)
    prev.rename(dest)
    return True


def smoke_test(agent_dir: Path) -> tuple[bool, str]:
    """Czy nowy kod w ogóle się uruchamia (import serwera i polecenie --version)."""
    env = {**os.environ, "PYTHONPATH": str(agent_dir)}
    try:
        res = subprocess.run(
            [sys.executable, "-c", "import nfc_start.server, nfc_start.cli; print(nfc_start.__version__)"],
            capture_output=True, text=True, timeout=60, env=env, check=False,
            cwd=str(agent_dir),  # inaczej Python mógłby wczytać nfc_start z bieżącego katalogu
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    if res.returncode != 0:
        return False, (res.stderr or res.stdout).strip()[-300:]
    return True, res.stdout.strip()


def _service_active(wait: float = 4.0) -> bool:
    time.sleep(wait)
    res = subprocess.run(["systemctl", "--user", "is-active", "nfc-start.service"],
                         capture_output=True, text=True, check=False)
    return res.stdout.strip() == "active"


def update(force: bool = False) -> int:
    CHECK_FILE.parent.mkdir(parents=True, exist_ok=True)
    CHECK_FILE.write_text(str(time.time()))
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

    ok, version = smoke_test(REPO / "agent")
    if not ok:
        log.error("Nowa wersja %s nie przechodzi testu startu – pomijam: %s", new[:7], version)
        print(f"Nowa wersja nie uruchamia się – zostaje obecna. ({version})")
        return 1

    old_commit = installed_commit()
    install_package_dir(REPO / "agent" / "nfc_start", SHARE)
    if (REPO / "agent" / "packages.txt").exists():
        shutil.copy2(REPO / "agent" / "packages.txt", SHARE / "packages.txt")

    # Usługi, autostart, menu plików – z nowego kodu (mogły się zmienić).
    env = {**os.environ, "PYTHONPATH": str(SHARE)}
    subprocess.run([sys.executable, "-m", "nfc_start", "setup-user"], env=env,
                   capture_output=True, timeout=60, check=False)
    subprocess.run(["systemctl", "--user", "restart", "nfc-start.service"], check=False)

    if not _service_active():
        log.error("Po aktualizacji do %s usługa nie działa – cofam", new[:7])
        if rollback(SHARE):
            subprocess.run(["systemctl", "--user", "restart", "nfc-start.service"], check=False)
            _notify("Aktualizacja nie powiodła się – przywrócono poprzednią wersję.")
        return 1

    # Proces sesji (okno setupu) sam wykryje nowy commit i przeładuje się.
    COMMIT_FILE.write_text(new + "\n")
    log.info("Zaktualizowano agenta: %s -> %s (%s)", old_commit[:7], new[:7], version)
    print(f"Zaktualizowano do {version} ({new[:7]}).")

    missing = missing_packages()
    if missing:
        if Path("/usr/local/sbin/nfc-start-deps").exists():
            msg = f"Zaktualizowano do {version}. Doinstalowuję pakiety: {' '.join(missing)}"
        else:
            msg = (f"Zaktualizowano do {version}, ale brakuje pakietów. Uruchom raz: "
                   f"sudo apt install {' '.join(missing)}")
        log.warning(msg)
        _notify(msg)
    else:
        _notify(f"Zaktualizowano do wersji {version}.")
    return 0
