"""Uruchamianie aplikacji wyłącznie po id pliku .desktop (Gio.DesktopAppInfo).

Telefon nigdy nie przesyła poleceń powłoki – tylko id aplikacji
i opcjonalny argument przekazywany jako jeden adres/plik (bez powłoki).
"""

from __future__ import annotations

import logging
import subprocess

log = logging.getLogger("nfc_start.launcher")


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
            if info.supports_uris():
                uri = arg if "://" in arg else Gio.File.new_for_commandline_arg(arg).get_uri()
                ok = info.launch_uris([uri], context)
            elif info.supports_files():
                ok = info.launch([Gio.File.new_for_commandline_arg(arg)], context)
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
        cmd.append(arg)
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError as exc:
        return False, str(exc)
    return True, "uruchomiono (gtk-launch)"
