"""Uruchamianie aplikacji wyłącznie po id pliku .desktop (Gio.DesktopAppInfo).

Telefon nigdy nie przesyła poleceń powłoki – tylko id aplikacji
i opcjonalny argument przekazywany jako jeden adres/plik (bez powłoki).
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
from pathlib import Path

log = logging.getLogger("nfc_start.launcher")

_SCHEME_SHORT = re.compile(r"^(mailto|tel|magnet|steam|spotify|discord|zoommtg|about):", re.I)
_HOST = re.compile(r"^(www\.)?[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(:\d+)?([/?#].*)?$")


def normalize_arg(arg: str) -> tuple[str, bool]:
    """Zwraca (wartość, czy_adres). "youtube.com" -> https://youtube.com,
    "~/plan.pdf" -> /home/leo/plan.pdf. Względne ścieżki liczone od katalogu domowego,
    nie od folderu, z którego uruchomiono agenta."""
    arg = arg.strip()
    if "://" in arg or _SCHEME_SHORT.match(arg):
        return arg, True
    if arg.startswith(("/", "~", "./", "../")):
        return os.path.expanduser(arg), False
    home_path = Path.home() / arg
    if home_path.exists():
        return str(home_path), False
    if _HOST.match(arg):
        return "https://" + arg, True
    if re.match(r"^localhost(:\d+)?([/?#].*)?$", arg):
        return "http://" + arg, True
    return str(home_path), False


def launch(app_id: str, arg: str = "") -> tuple[bool, str]:
    """Zwraca (sukces, komunikat)."""
    try:
        import gi

        gi.require_version("Gio", "2.0")
        from gi.repository import Gio
    except (ImportError, ValueError):
        return _launch_gtk_launch(app_id, arg)

    try:
        info = Gio.DesktopAppInfo.new(app_id)
    except TypeError:  # PyGObject: "constructor returned NULL" dla nieistniejącego id
        info = None
    if info is None:
        return False, "nie znaleziono aplikacji"
    try:
        context = None
        try:
            gi.require_version("Gdk", "4.0")
            from gi.repository import Gdk

            display = Gdk.Display.get_default()
            if display is not None:
                context = display.get_app_launch_context()
        except (ImportError, ValueError):
            pass
        if arg:
            # Kilka adresów (każdy w osobnej linii) = kilka kart w jednym uruchomieniu.
            values = [normalize_arg(a) for a in arg.splitlines() if a.strip()]
            if info.supports_uris():
                uris = [v if is_uri else Gio.File.new_for_path(v).get_uri() for v, is_uri in values]
                ok = info.launch_uris(uris, context)
            elif info.supports_files() and not any(is_uri for _, is_uri in values):
                ok = info.launch([Gio.File.new_for_path(v) for v, _ in values], context)
            else:
                ok = info.launch([], context)
                log.info("%s nie przyjmuje argumentów – pominięto '%s'", app_id, arg)
        else:
            ok = info.launch([], context)
    except Exception as exc:  # GLib.Error i inne
        log.exception("Błąd uruchamiania %s", app_id)
        return False, str(exc)
    return bool(ok), "uruchomiono" if ok else "nie udało się uruchomić"


def _launch_gtk_launch(app_id: str, arg: str) -> tuple[bool, str]:
    cmd = ["gtk-launch", app_id.removesuffix(".desktop")]
    if arg:
        cmd += [normalize_arg(a)[0] for a in arg.splitlines() if a.strip()]
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError as exc:
        return False, str(exc)
    return True, "uruchomiono (gtk-launch)"
