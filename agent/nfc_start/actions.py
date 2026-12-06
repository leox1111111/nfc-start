"""Akcje kroków innych niż aplikacja: folder, plik, głośność, jasność, tapeta,
motyw, wyjście audio, muzyka. Każda akcja to z góry ustalone polecenie
(lista argumentów, bez powłoki) – telefon podaje tylko wartość.
"""

from __future__ import annotations

import logging
import os
import shutil
import sqlite3
import subprocess
from pathlib import Path

log = logging.getLogger("nfc_start.actions")

LEOX_BIN = Path.home() / ".local/bin/leox-player"
# Kivy trzyma dane aplikacji MuzykaApp w ~/.config/muzyka
LEOX_DB = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "muzyka" / "library.db"
LEOX_VIEWS = ["Ulubione", "Miks na dziś", "Biblioteka", "Ostatnio pobrane", "Nigdy nie grane", "Historia"]


def _run(cmd: list[str], timeout: float = 8) -> tuple[bool, str]:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except FileNotFoundError:
        return False, f"brak programu {cmd[0]}"
    except subprocess.TimeoutExpired:
        return False, f"{cmd[0]}: przekroczony czas"
    if out.returncode != 0:
        return False, (out.stderr or out.stdout).strip()[:200] or f"{cmd[0]}: kod {out.returncode}"
    return True, out.stdout


def _expand(path: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(path.strip())))


# --- folder / plik --------------------------------------------------------

def _open_default(path: Path) -> tuple[bool, str]:
    try:
        import gi

        gi.require_version("Gio", "2.0")
        from gi.repository import Gio

        Gio.AppInfo.launch_default_for_uri(path.as_uri(), None)
        return True, "otwarto"
    except Exception:  # brak GI albo błąd GLib – próbujemy xdg-open
        try:
            subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
            return True, "otwarto (xdg-open)"
        except OSError as exc:
            return False, str(exc)


def open_folder(arg: str) -> tuple[bool, str]:
    path = _expand(arg)
    if not path.is_dir():
        return False, f"nie ma folderu {path}"
    return _open_default(path)


def open_file(arg: str) -> tuple[bool, str]:
    path = _expand(arg)
    if not path.is_file():
        return False, f"nie ma pliku {path}"
    return _open_default(path)


# --- dźwięk -----------------------------------------------------------------

def set_volume(percent: int) -> tuple[bool, str]:
    percent = max(0, min(100, int(percent)))
    ok, msg = _run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{percent}%"])
    if not ok:
        ok, msg = _run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{percent / 100:.2f}"])
    return ok, f"głośność {percent}%" if ok else msg


def set_mute(mute: bool) -> tuple[bool, str]:
    ok, msg = _run(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "1" if mute else "0"])
    if not ok:
        ok, msg = _run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1" if mute else "0"])
    return ok, ("wyciszono" if mute else "dźwięk włączony") if ok else msg


def parse_sinks(text: str) -> list[dict]:
    """Parsuje `pactl list sinks` (tekst, działa też w starszych wersjach bez -f json)."""
    sinks: list[dict] = []
    current: dict | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("Sink #") or line.startswith("Ujście #"):
            current = {"name": "", "description": ""}
            sinks.append(current)
        elif current is not None and ":" in line:
            key, _, value = line.partition(":")
            key = key.strip()
            if key in ("Name", "Nazwa") and not current["name"]:
                current["name"] = value.strip()
            elif key in ("Description", "Opis") and not current["description"]:
                current["description"] = value.strip()
    return [s for s in sinks if s["name"]]


def list_audio_outputs() -> list[dict]:
    ok, out = _run(["pactl", "list", "sinks"], timeout=5)
    if not ok:
        return []
    return parse_sinks(out)


def match_sink(sinks: list[dict], wanted: str) -> dict | None:
    wanted_cf = wanted.strip().casefold()
    for test in (
        lambda s: s["name"] == wanted.strip(),
        lambda s: s["description"].casefold() == wanted_cf,
        lambda s: wanted_cf in s["description"].casefold() or wanted_cf in s["name"].casefold(),
    ):
        for s in sinks:
            if test(s):
                return s
    return None


def set_audio_output(wanted: str) -> tuple[bool, str]:
    sink = match_sink(list_audio_outputs(), wanted)
    if sink is None:
        return False, f"nie ma wyjścia audio „{wanted}”"
    ok, msg = _run(["pactl", "set-default-sink", sink["name"]])
    if not ok:
        return False, msg
    # Przenieś też to, co już gra.
    ok2, out = _run(["pactl", "list", "short", "sink-inputs"], timeout=5)
    if ok2:
        for line in out.splitlines():
            if line.split():
                _run(["pactl", "move-sink-input", line.split()[0], sink["name"]], timeout=3)
    return True, sink["description"] or sink["name"]


# --- ekran ------------------------------------------------------------------

def set_brightness(percent: int) -> tuple[bool, str]:
    percent = max(1, min(100, int(percent)))  # 0 często wygasza ekran całkowicie
    ok, msg = _run(["brightnessctl", "--quiet", "set", f"{percent}%"])
    if not ok:
        ok, msg = _run([
            "gdbus", "call", "--session", "--dest", "org.gnome.SettingsDaemon.Power",
            "--object-path", "/org/gnome/SettingsDaemon/Power",
            "--method", "org.freedesktop.DBus.Properties.Set",
            "org.gnome.SettingsDaemon.Power.Screen", "Brightness", f"<int32 {percent}>",
        ])
    return ok, f"jasność {percent}%" if ok else f"nie udało się zmienić jasności ({msg})"


def _gsettings(schema: str, key: str, value: str) -> tuple[bool, str]:
    return _run(["gsettings", "set", schema, key, value])


def _gsettings_get(schema: str, key: str) -> str:
    ok, out = _run(["gsettings", "get", schema, key])
    return out.strip().strip("'") if ok else ""


def set_wallpaper(arg: str) -> tuple[bool, str]:
    path = _expand(arg)
    if not path.is_file():
        return False, f"nie ma pliku {path}"
    uri = path.as_uri()
    ok, msg = _gsettings("org.gnome.desktop.background", "picture-uri", uri)
    if ok:
        _gsettings("org.gnome.desktop.background", "picture-uri-dark", uri)
    return ok, "tapeta zmieniona" if ok else msg


def theme_name_for(current: str, dark: bool) -> str | None:
    """Wariant motywu Yaru: Yaru-blue <-> Yaru-blue-dark. Inne motywy bez zmian."""
    if not current.startswith("Yaru"):
        return None
    base = current.removesuffix("-dark")
    return f"{base}-dark" if dark else base


def set_theme(arg: str) -> tuple[bool, str]:
    dark = arg == "dark"
    ok, msg = _gsettings("org.gnome.desktop.interface", "color-scheme", "prefer-dark" if dark else "default")
    if not ok:
        return False, msg
    new_theme = theme_name_for(_gsettings_get("org.gnome.desktop.interface", "gtk-theme"), dark)
    if new_theme:
        _gsettings("org.gnome.desktop.interface", "gtk-theme", new_theme)
    return True, "motyw ciemny" if dark else "motyw jasny"


# --- muzyka (Leox Player) ---------------------------------------------------

def leox_installed() -> bool:
    return LEOX_BIN.exists() or shutil.which("leox-player") is not None


def leox_playlists(db: Path | None = None) -> list[str]:
    """Widoki specjalne + playlisty z bazy Leox Player (tylko odczyt)."""
    db = db or LEOX_DB
    names = list(LEOX_VIEWS)
    if db.exists():
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2)
            try:
                rows = con.execute("SELECT name FROM playlists ORDER BY name COLLATE NOCASE").fetchall()
            finally:
                con.close()
            names += [r[0] for r in rows if r[0] and r[0] not in names]
        except sqlite3.Error as exc:
            log.warning("Nie odczytano playlist Leox Player: %s", exc)
    return names


def play_music(playlist: str, shuffle: bool = False) -> tuple[bool, str]:
    exe = str(LEOX_BIN) if LEOX_BIN.exists() else shutil.which("leox-player")
    if not exe:
        return False, "brak Leox Player (zainstaluj go na komputerze)"
    cmd = [exe, "--playlist", playlist] + (["--shuffle"] if shuffle else [])
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as exc:
        return False, str(exc)
    return True, f"gram „{playlist}”"


# --- wybór akcji ------------------------------------------------------------

def execute(step: dict) -> tuple[bool, str]:
    kind = step.get("kind", "app")
    arg = step.get("arg", "")
    try:
        if kind == "open_folder":
            return open_folder(arg)
        if kind == "open_file":
            return open_file(arg)
        if kind == "volume":
            return set_volume(int(arg))
        if kind == "mute":
            return set_mute(True)
        if kind == "unmute":
            return set_mute(False)
        if kind == "brightness":
            return set_brightness(int(arg))
        if kind == "wallpaper":
            return set_wallpaper(arg)
        if kind == "theme":
            return set_theme(arg)
        if kind == "audio_output":
            return set_audio_output(arg)
        if kind == "music":
            return play_music(arg, bool(step.get("shuffle")))
        if kind in ("suspend", "poweroff", "reboot"):
            from . import control

            return control.power(kind)
        if kind == "lock":
            from . import session

            ok = session.lock_session(session.current_session_id())
            return ok, "ekran zablokowany" if ok else "nie udało się zablokować ekranu"
    except (ValueError, OSError) as exc:
        return False, str(exc)
    return False, f"nieznana akcja {kind}"


def run_step(step: dict) -> tuple[bool, str]:
    """Jeden krok setupu: aplikacja albo akcja."""
    if step.get("kind", "app") == "app":
        from . import launcher

        return launcher.launch(step["app_id"], step.get("arg", ""))
    return execute(step)
