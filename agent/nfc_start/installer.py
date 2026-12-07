"""Pliki konta użytkownika: usługi systemd, autostart, menu, skrypt Nautilusa.

Wywoływane przez install.sh i po każdej automatycznej aktualizacji
(`nfc-start setup-user`), więc nowe wersje mogą zmieniać te pliki bez
ponownego uruchamiania instalatora.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

HOME = Path.home()
SHARE = HOME / ".local/share/nfc-start"
BIN = HOME / ".local/bin/nfc-start"
UNIT_DIR = HOME / ".config/systemd/user"
UPDATE_EVERY = "1h"
PATH_LINE = 'export PATH="$HOME/.local/bin:$PATH"  # NFC Start'


def _write(path: Path, text: str, mode: int = 0o644) -> bool:
    """Zapisuje tylko przy zmianie. Zwraca True, jeśli plik się zmienił."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if path.read_text(encoding="utf-8") == text:
            return False
    except OSError:
        pass
    path.write_text(text, encoding="utf-8")
    os.chmod(path, mode)
    return True


def launcher_text() -> str:
    return (
        "#!/bin/sh\n"
        f'export PYTHONPATH="{SHARE}${{PYTHONPATH:+:$PYTHONPATH}}"\n'
        'exec /usr/bin/python3 -m nfc_start "$@"\n'
    )


def units() -> dict[str, str]:
    return {
        "nfc-start.service": f"""[Unit]
Description=NFC Start - agent (serwer HTTP)
After=default.target

[Service]
Type=simple
ExecStart={BIN} serve
Restart=on-failure
RestartSec=3
NoNewPrivileges=true

[Install]
WantedBy=default.target
""",
        "nfc-start-update.service": f"""[Unit]
Description=NFC Start - aktualizacja agenta z GitHuba

[Service]
Type=oneshot
ExecStart={BIN} update
""",
        "nfc-start-update.timer": f"""[Unit]
Description=NFC Start - sprawdzanie aktualizacji

[Timer]
OnBootSec=2min
OnUnitActiveSec={UPDATE_EVERY}
RandomizedDelaySec=5min
Persistent=true

[Install]
WantedBy=timers.target
""",
    }


def desktop_files() -> dict[Path, tuple[str, int]]:
    return {
        HOME / ".config/autostart/nfc-start-session.desktop": (f"""[Desktop Entry]
Type=Application
Name=NFC Start (sesja)
Comment=Pokazuje ekran konfiguracji po poleceniu z telefonu
Exec={BIN} session
NoDisplay=true
X-GNOME-Autostart-enabled=true
X-GNOME-Autostart-Delay=2
""", 0o644),
        HOME / ".local/share/applications/nfc-start-pair.desktop": (f"""[Desktop Entry]
Type=Application
Name=NFC Start - parowanie telefonu
Comment=Pokazuje kod QR do sparowania aplikacji na telefonie
Exec={BIN} pair
Icon=nfc
Terminal=false
Categories=Utility;
""", 0o644),
        HOME / ".local/share/nautilus/scripts/Wyślij na telefon (NFC Start)": (f"""#!/bin/sh
# Prawy klik na plikach -> Skrypty -> Wyślij na telefon (NFC Start)
exec "{BIN}" send "$@"
""", 0o755),
    }


def ensure_zsh_path() -> bool:
    """zsh nie dodaje ~/.local/bin do PATH sam z siebie (bash robi to w ~/.profile)."""
    zshrc = HOME / ".zshrc"
    if not zshrc.exists():
        return False
    text = zshrc.read_text(encoding="utf-8", errors="replace")
    if ".local/bin" in text:
        return False
    with zshrc.open("a", encoding="utf-8") as fh:
        fh.write("\n" + PATH_LINE + "\n")
    return True


def setup_user(enable: bool = True) -> list[str]:
    """Tworzy lub odświeża pliki. Zwraca listę zmienionych."""
    changed = []
    if _write(BIN, launcher_text(), 0o755):
        changed.append(str(BIN))
    for name, text in units().items():
        if _write(UNIT_DIR / name, text):
            changed.append(name)
    for path, (text, mode) in desktop_files().items():
        if _write(path, text, mode):
            changed.append(path.name)
    if ensure_zsh_path():
        changed.append(".zshrc (PATH)")
    if enable:
        run = lambda *a: subprocess.run(["systemctl", "--user", *a], capture_output=True, check=False)  # noqa: E731
        run("daemon-reload")
        run("enable", "nfc-start.service")
        run("enable", "--now", "nfc-start-update.timer")
        if "nfc-start-update.timer" in changed:
            run("restart", "nfc-start-update.timer")
    return changed
