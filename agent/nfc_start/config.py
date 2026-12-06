"""Ścieżki i konfiguracja agenta (token, port)."""

from __future__ import annotations

import json
import os
import secrets
from dataclasses import asdict, dataclass
from pathlib import Path

DEFAULT_PORT = 8765


def _xdg(var: str, default: str) -> Path:
    value = os.environ.get(var)
    return Path(value) if value else Path.home() / default


def config_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config") / "nfc-start"


def state_dir() -> Path:
    return _xdg("XDG_STATE_HOME", ".local/state") / "nfc-start"


def config_path() -> Path:
    return config_dir() / "config.json"


def setups_path() -> Path:
    return config_dir() / "setups.json"


def queue_path() -> Path:
    return state_dir() / "queue.jsonl"


def heartbeat_path() -> Path:
    return state_dir() / "session.heartbeat"


def history_path() -> Path:
    return state_dir() / "history.jsonl"


def log_path() -> Path:
    return state_dir() / "agent.log"


def new_token() -> str:
    """Losowy token: 32 bajty, zakodowany URL-safe."""
    return secrets.token_urlsafe(32)


@dataclass
class Config:
    token: str = ""
    port: int = DEFAULT_PORT
    # Ile godzin polecenie może czekać w kolejce na zalogowanie.
    queue_ttl_hours: float = 12.0
    countdown_seconds: int = 5
    # Folder na pliki z telefonu; puste = ~/Pobrane/NFC Start (wg xdg-user-dir).
    upload_dir: str = ""
    # Tryb "odblokuj na chwilę": po ilu sekundach od zamknięcia okna setupu zablokować ekran.
    relock_seconds: int = 5

    @classmethod
    def load(cls, path: Path | None = None) -> Config:
        path = path or config_path()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return cls()
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)

    def save(self, path: Path | None = None) -> None:
        path = path or config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(path)

    def ensure_token(self) -> bool:
        """Tworzy token, jeśli go nie ma. Zwraca True, gdy powstał nowy."""
        if self.token:
            return False
        self.token = new_token()
        return True
