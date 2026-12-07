"""Format setupu, walidacja i zapis na dysku."""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
APP_ID_RE = re.compile(r"^[A-Za-z0-9._+-]{1,200}\.desktop$")
MAX_STEPS = 30
MAX_DELAY = 600
MAX_ARG = 2048
MAX_NAME = 100
MAX_SETUPS = 200

# Typy kroków. "app" = aplikacja z pliku .desktop (domyślny – stare setupy go nie mają).
# Pozostałe to z góry zdefiniowane akcje agenta; telefon nigdy nie wysyła poleceń powłoki.
KINDS = {
    "app": "Aplikacja",
    "open_folder": "Otwórz folder",
    "open_file": "Otwórz plik",
    "volume": "Głośność",
    "mute": "Wycisz dźwięk",
    "unmute": "Włącz dźwięk",
    "brightness": "Jasność ekranu",
    "wallpaper": "Tapeta",
    "theme": "Motyw ciemny/jasny",
    "audio_output": "Wyjście audio",
    "music": "Muzyka (Leox Player)",
    "lock": "Zablokuj ekran",
    "suspend": "Uśpij komputer",
    "poweroff": "Wyłącz komputer",
    "reboot": "Uruchom ponownie",
}
# Co robić, gdy ekran komputera jest zablokowany:
# wait – czekać na odblokowanie hasłem; run – uruchomić za ekranem blokady (bez odblokowania);
# unlock – odblokować na czas setupu i zablokować z powrotem.
LOCKED_MODES = {"wait", "run", "unlock"}
PATH_KINDS = {"open_folder", "open_file", "wallpaper"}
PERCENT_KINDS = {"volume", "brightness"}
THEMES = {"dark", "light"}


def _validate_arg(kind: str, arg: str, n: int) -> str:
    if kind in PATH_KINDS | {"audio_output", "music"} and not arg.strip():
        raise SetupError(f"krok {n}: brak wartości dla akcji {KINDS[kind]}")
    if kind in PERCENT_KINDS:
        if not arg.strip().isdigit() or not 0 <= int(arg) <= 100:
            raise SetupError(f"krok {n}: wartość 0–100")
        return str(int(arg))
    if kind == "theme" and arg not in THEMES:
        raise SetupError(f"krok {n}: motyw dark albo light")
    if kind in {"mute", "unmute", "lock", "suspend", "poweroff", "reboot"}:
        return ""
    return arg.strip()


def describe_step(step: dict) -> str:
    """Opis kroku do ekranu konfiguracji."""
    kind = step.get("kind", "app")
    arg = step.get("arg", "")
    if kind == "app":
        text = step.get("app_name") or step.get("app_id", "?")
        lines = arg.splitlines()
        if len(lines) > 1:
            return f"{text}  –  {len(lines)} adresy: {lines[0]}…"
        return f"{text}  –  {arg}" if arg else text
    label = KINDS.get(kind, kind)
    if kind in PERCENT_KINDS:
        return f"{label}: {arg}%"
    if kind == "theme":
        return f"{label}: {'ciemny' if arg == 'dark' else 'jasny'}"
    if kind == "music":
        return f"{label}: {arg}" + (" (losowo)" if step.get("shuffle") else "")
    return f"{label}: {arg}" if arg else label


class SetupError(ValueError):
    pass


def validate_setup(data: object) -> dict:
    """Sprawdza i normalizuje jeden setup. Rzuca SetupError."""
    if not isinstance(data, dict):
        raise SetupError("setup musi być obiektem")
    sid = data.get("id")
    if not isinstance(sid, str) or not ID_RE.match(sid):
        raise SetupError("nieprawidłowe id setupu")
    name = data.get("name")
    if not isinstance(name, str) or not name.strip() or len(name) > MAX_NAME:
        raise SetupError("nieprawidłowa nazwa setupu")
    steps_raw = data.get("steps", [])
    if not isinstance(steps_raw, list) or len(steps_raw) > MAX_STEPS:
        raise SetupError("nieprawidłowa lista kroków")
    steps = []
    for i, step in enumerate(steps_raw):
        if not isinstance(step, dict):
            raise SetupError(f"krok {i + 1}: musi być obiektem")
        kind = step.get("kind") or "app"
        if kind not in KINDS:
            raise SetupError(f"krok {i + 1}: nieznany typ kroku '{kind}'")
        app_id = step.get("app_id") or ""
        if kind == "app" and (not isinstance(app_id, str) or not APP_ID_RE.match(app_id) or ".." in app_id):
            raise SetupError(f"krok {i + 1}: nieprawidłowe app_id")
        if kind != "app":
            app_id = ""
        arg = step.get("arg") or ""
        if isinstance(arg, (int, float)) and not isinstance(arg, bool):
            arg = str(int(arg))
        if not isinstance(arg, str) or len(arg) > MAX_ARG or "\0" in arg:
            raise SetupError(f"krok {i + 1}: nieprawidłowy argument")
        if "\n" in arg and (kind != "app" or len(arg.splitlines()) > 20):
            raise SetupError(f"krok {i + 1}: kilka linii tylko dla aplikacji (maks. 20 adresów)")
        if kind == "app":
            arg = "\n".join(x.strip() for x in arg.splitlines() if x.strip())
        if kind != "app":
            arg = _validate_arg(kind, arg, i + 1)
        delay = step.get("delay", 0) or 0
        if isinstance(delay, bool) or not isinstance(delay, (int, float)) or not 0 <= delay <= MAX_DELAY:
            raise SetupError(f"krok {i + 1}: opóźnienie 0–{MAX_DELAY} s")
        app_name = step.get("app_name") or ""
        if not isinstance(app_name, str):
            app_name = ""
        steps.append({
            "kind": kind,
            "app_id": app_id,
            "app_name": app_name[:MAX_NAME],
            "arg": arg,
            "delay": float(delay),
            "shuffle": bool(step.get("shuffle", False)) if kind == "music" else False,
        })
    updated = data.get("updated_at", 0)
    if not isinstance(updated, (int, float)) or isinstance(updated, bool):
        updated = 0
    focus = data.get("focus") or ""
    if focus and (not isinstance(focus, str) or not APP_ID_RE.match(focus)):
        raise SetupError("pole focus: id pliku .desktop")
    locked = data.get("locked") or "wait"
    if locked not in LOCKED_MODES:
        raise SetupError("pole locked: wait, run albo unlock")
    return {"id": sid, "name": name.strip(), "steps": steps, "updated_at": updated, "locked": locked,
            "focus": focus}


def validate_setups(data: object) -> list[dict]:
    if isinstance(data, dict):
        data = data.get("setups")
    if not isinstance(data, list) or len(data) > MAX_SETUPS:
        raise SetupError("oczekiwano listy setupów")
    result = [validate_setup(s) for s in data]
    ids = [s["id"] for s in result]
    if len(ids) != len(set(ids)):
        raise SetupError("powtórzone id setupu")
    return result


class SetupStore:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            setups = validate_setups(data.get("setups", []))
            return {"updated_at": data.get("updated_at", 0), "setups": setups}
        except (FileNotFoundError, json.JSONDecodeError, SetupError, AttributeError):
            return {"updated_at": 0, "setups": []}

    def save(self, setups: list[dict]) -> dict:
        doc = {"updated_at": time.time(), "setups": setups}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self.path)
        return doc

    def get(self, setup_id: str) -> dict | None:
        for s in self.load()["setups"]:
            if s["id"] == setup_id:
                return s
        return None

    def upsert(self, setup: dict) -> None:
        setups = [s for s in self.load()["setups"] if s["id"] != setup["id"]]
        setups.append(setup)
        self.save(setups)
