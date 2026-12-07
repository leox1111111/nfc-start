"""Okna na pulpicie: lista, pokazanie, minimalizacja.

GNOME na Waylandzie nie pozwala zwykłym programom ruszać cudzych okien, więc
używamy własnego rozszerzenia GNOME Shell (org.nfcstart.Windows na szynie sesji).
Na X11 wystarczą wmctrl i xdotool.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess

log = logging.getLogger("nfc_start.windows")

BUS_NAME = "org.nfcstart.Windows"
OBJ_PATH = "/org/nfcstart/Windows"
IFACE = "org.nfcstart.Windows"


class WindowsUnavailable(RuntimeError):
    pass


# --- GNOME (rozszerzenie) ---------------------------------------------------------

def _dbus(method: str, args=None, signature: str | None = None):
    try:
        import gi

        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
    except (ImportError, ValueError) as exc:
        raise WindowsUnavailable("brak python3-gi") from exc
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        params = GLib.Variant(signature, args) if signature else None
        res = bus.call_sync(BUS_NAME, OBJ_PATH, IFACE, method, params, None,
                            Gio.DBusCallFlags.NONE, 3000, None)
    except Exception as exc:  # GLib.Error: brak rozszerzenia albo sesji
        raise WindowsUnavailable(str(exc)) from exc
    return res.unpack()[0]


def _gnome_available() -> bool:
    try:
        _dbus("List")
        return True
    except WindowsUnavailable:
        return False


# --- X11 (wmctrl) ----------------------------------------------------------------

def parse_wmctrl(text: str) -> list[dict]:
    """`wmctrl -lx`: 0x03a00007  0 firefox.Firefox  host  Tytuł okna"""
    out = []
    for line in text.splitlines():
        parts = line.split(None, 4)
        if len(parts) < 4 or parts[1] == "-1":  # -1 = panele, pulpit
            continue
        wm_class = parts[2].split(".")[-1] if "." in parts[2] else parts[2]
        out.append({"id": int(parts[0], 16), "title": parts[4] if len(parts) > 4 else "",
                    "wm_class": wm_class, "app_id": "", "minimized": False, "focused": False})
    return out


def _x11_list() -> list[dict]:
    if not shutil.which("wmctrl"):
        raise WindowsUnavailable("brak wmctrl")
    res = subprocess.run(["wmctrl", "-lx"], capture_output=True, text=True, timeout=5, check=False)
    if res.returncode != 0:
        raise WindowsUnavailable(res.stderr.strip() or "wmctrl nie działa (to nie jest X11?)")
    return parse_wmctrl(res.stdout)


def _x11_focus(wid: int) -> bool:
    return subprocess.run(["wmctrl", "-i", "-a", hex(wid)], capture_output=True, check=False).returncode == 0


def _x11_minimize(wid: int) -> bool:
    if not shutil.which("xdotool"):
        return False
    return subprocess.run(["xdotool", "windowminimize", str(wid)], capture_output=True, check=False).returncode == 0


# --- wspólne API -----------------------------------------------------------------

HINT = ("Okna wymagają rozszerzenia „NFC Start – okna”. Jest instalowane automatycznie – "
        "wyloguj się i zaloguj ponownie, żeby GNOME je wczytał.")


def list_windows() -> list[dict]:
    try:
        return json.loads(_dbus("List"))
    except WindowsUnavailable:
        pass
    try:
        return _x11_list()
    except (WindowsUnavailable, OSError, subprocess.TimeoutExpired) as exc:
        raise WindowsUnavailable(HINT) from exc


def focus(wid: int, minimize_others: bool = False) -> bool:
    try:
        return bool(_dbus("Focus", (int(wid), bool(minimize_others)), "(ub)"))
    except WindowsUnavailable:
        pass
    if minimize_others:
        for w in _x11_list():
            if w["id"] != wid:
                _x11_minimize(w["id"])
    return _x11_focus(wid)


def minimize(wid: int) -> bool:
    try:
        return bool(_dbus("Minimize", (int(wid),), "(u)"))
    except WindowsUnavailable:
        return _x11_minimize(wid)


def match_app(windows: list[dict], app_id: str) -> list[dict]:
    """Okna aplikacji: po id pliku .desktop (GNOME) albo po klasie okna (X11)."""
    exact = [w for w in windows if w.get("app_id") == app_id]
    if exact:
        return exact
    stem = app_id.removesuffix(".desktop").lower()
    # firefox_firefox.desktop (snap) -> "firefox", org.gnome.Terminal.desktop -> "terminal"
    keys = {stem, stem.split("_")[-1], stem.split(".")[-1]}
    return [w for w in windows if w.get("wm_class", "").lower() in keys]


def focus_app(app_id: str, minimize_others: bool = True) -> bool:
    """Pokazuje okna aplikacji z setupu; pozostałe minimalizuje."""
    try:
        return bool(_dbus("FocusApp", (app_id, bool(minimize_others)), "(sb)"))
    except WindowsUnavailable:
        pass
    wins = _x11_list()
    mine = match_app(wins, app_id)
    if not mine:
        return False
    if minimize_others:
        for w in wins:
            if w not in mine:
                _x11_minimize(w["id"])
    return _x11_focus(mine[-1]["id"])
