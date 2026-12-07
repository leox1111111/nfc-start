"""Pliki konta użytkownika: usługi systemd, autostart, menu, skrypt Nautilusa.

Wywoływane przez install.sh i po każdej automatycznej aktualizacji
(`nfc-start setup-user`), więc nowe wersje mogą zmieniać te pliki bez
ponownego uruchamiania instalatora.
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
from pathlib import Path

HOME = Path.home()
SHARE = HOME / ".local/share/nfc-start"
BIN = HOME / ".local/bin/nfc-start"
UNIT_DIR = HOME / ".config/systemd/user"
UPDATE_EVERY = "1h"
EXT_UUID = "nfc-start-windows@leox1111111.github.io"
EXT_DIR = HOME / ".local/share/gnome-shell/extensions" / EXT_UUID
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


def gnome_major() -> int | None:
    try:
        out = subprocess.run(["gnome-shell", "--version"], capture_output=True, text=True,
                             timeout=10, check=False).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    digits = "".join(ch if ch.isdigit() or ch == "." else " " for ch in out).split()
    return int(digits[0].split(".")[0]) if digits else None


def extension_files(major: int) -> dict[str, str]:
    """Pliki rozszerzenia okien dla danej wersji GNOME (42–44: stary styl, 45+: moduły ES)."""
    base = Path(__file__).parent / "gnome_ext"
    service = (base / "service.js.in").read_text(encoding="utf-8")
    variant = "esm" if major >= 45 else "legacy"
    code = (base / variant / "extension.js.in").read_text(encoding="utf-8").replace("/*@@SERVICE@@*/", service)
    versions = [str(v) for v in (range(45, 51) if major >= 45 else range(42, 45))]
    if str(major) not in versions:
        versions.append(str(major))
    meta = (base / "metadata.json.in").read_text(encoding="utf-8").replace("@@VERSIONS@@", json.dumps(versions))
    return {"extension.js": code, "metadata.json": meta}


def install_extension(enable: bool = True) -> list[str]:
    """Instaluje i włącza rozszerzenie okien (działa po ponownym zalogowaniu)."""
    major = gnome_major()
    if major is None or major < 42:
        return []
    changed = [f"rozszerzenie/{n}" for n, text in extension_files(major).items() if _write(EXT_DIR / n, text)]
    if enable:
        try:
            cur = subprocess.run(["gsettings", "get", "org.gnome.shell", "enabled-extensions"],
                                 capture_output=True, text=True, timeout=5, check=False).stdout.strip()
            if EXT_UUID not in cur:
                items = [] if cur in ("@as []", "[]", "") else ast.literal_eval(cur.removeprefix("@as "))
                items.append(EXT_UUID)
                subprocess.run(["gsettings", "set", "org.gnome.shell", "enabled-extensions", str(items)],
                               capture_output=True, timeout=5, check=False)
                changed.append("rozszerzenie włączone (po ponownym zalogowaniu)")
        except (OSError, subprocess.TimeoutExpired, ValueError, SyntaxError):
            pass
    return changed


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
    changed += install_extension(enable)
    if enable:
        run = lambda *a: subprocess.run(["systemctl", "--user", *a], capture_output=True, check=False)  # noqa: E731
        run("daemon-reload")
        run("enable", "nfc-start.service")
        run("enable", "--now", "nfc-start-update.timer")
        if "nfc-start-update.timer" in changed:
            run("restart", "nfc-start-update.timer")
    return changed
