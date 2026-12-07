"""Zrzut ekranu na żądanie telefonu.

Serwer (usługa systemd) nie ma dostępu do ekranu, więc zostawia plik
`<id>.req` w ~/.local/state/nfc-start/shots/. Proces sesji graficznej robi
zrzut i zapisuje `<id>.png` (albo `<id>.err` z opisem błędu).
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from urllib.parse import unquote, urlparse

log = logging.getLogger("nfc_start.screenshot")


def shots_dir() -> Path:
    from .config import state_dir

    return state_dir() / "shots"


# --- strona serwera -----------------------------------------------------------

def request(folder: Path | None = None) -> str:
    folder = folder or shots_dir()
    folder.mkdir(parents=True, exist_ok=True)
    rid = uuid.uuid4().hex
    (folder / f"{rid}.req").write_text(str(time.time()))
    return rid


def result(rid: str, folder: Path | None = None) -> tuple[str, Path | str] | None:
    """("png", ścieżka) | ("err", opis) | None (jeszcze nie gotowe)."""
    folder = folder or shots_dir()
    png = folder / f"{rid}.png"
    err = folder / f"{rid}.err"
    if png.exists():
        return "png", png
    if err.exists():
        text = err.read_text(errors="replace")
        err.unlink(missing_ok=True)
        return "err", text
    return None


def cleanup(folder: Path | None = None, max_age: float = 300) -> None:
    folder = folder or shots_dir()
    if not folder.is_dir():
        return
    now = time.time()
    for f in folder.iterdir():
        try:
            if now - f.stat().st_mtime > max_age:
                f.unlink()
        except OSError:
            pass


# --- strona procesu sesji -----------------------------------------------------

def pending(folder: Path | None = None) -> list[str]:
    folder = folder or shots_dir()
    if not folder.is_dir():
        return []
    return [f.stem for f in folder.glob("*.req")]


def _finish(rid: str, src: Path | None, error: str = "", folder: Path | None = None) -> None:
    folder = folder or shots_dir()
    (folder / f"{rid}.req").unlink(missing_ok=True)
    if src is not None and src.exists():
        tmp = folder / f"{rid}.png.tmp"
        shutil.move(str(src), tmp)
        tmp.rename(folder / f"{rid}.png")
        log.info("Zrzut ekranu gotowy (%s)", rid[:8])
    else:
        (folder / f"{rid}.err").write_text(error or "nie udało się zrobić zrzutu")
        log.warning("Zrzut ekranu nieudany: %s", error)


def _fallback(rid: str, folder: Path) -> None:
    """Gdy portal nie działa: narzędzia z linii poleceń (głównie X11)."""
    out = folder / f"{rid}.capture.png"
    for cmd in (["gnome-screenshot", "-f", str(out)], ["grim", str(out)],
                ["import", "-window", "root", str(out)]):
        if shutil.which(cmd[0]):
            try:
                subprocess.run(cmd, timeout=15, capture_output=True, check=False)
            except (OSError, subprocess.TimeoutExpired):
                continue
            if out.exists() and out.stat().st_size > 0:
                _finish(rid, out, folder=folder)
                return
    _finish(rid, None, "brak dostępu do ekranu (portal i narzędzia zawiodły)", folder)


def take(rid: str, folder: Path | None = None) -> None:
    """Zrzut przez xdg-desktop-portal (działa na Waylandzie). Asynchronicznie w pętli GLib."""
    folder = folder or shots_dir()
    try:
        from gi.repository import Gio, GLib
    except ImportError:
        _fallback(rid, folder)
        return
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except Exception:
        _fallback(rid, folder)
        return
    token = "nfcstart" + rid[:12]
    sender = bus.get_unique_name()[1:].replace(".", "_")
    handle = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"
    state = {"sub": 0, "done": False}

    def on_response(_conn, _sender, _path, _iface, _signal, params):
        if state["done"]:
            return
        state["done"] = True
        bus.signal_unsubscribe(state["sub"])
        code, results = params.unpack()
        uri = results.get("uri") if code == 0 else None
        if uri:
            _finish(rid, Path(unquote(urlparse(uri).path)), folder=folder)
        else:
            log.info("Portal odmówił zrzutu (kod %s) – próbuję inaczej", code)
            _fallback(rid, folder)

    state["sub"] = bus.signal_subscribe(
        "org.freedesktop.portal.Desktop", "org.freedesktop.portal.Request", "Response",
        handle, None, Gio.DBusSignalFlags.NO_MATCH_RULE, on_response,
    )

    def on_called(conn, res):
        try:
            conn.call_finish(res)
        except Exception as exc:
            if not state["done"]:
                state["done"] = True
                bus.signal_unsubscribe(state["sub"])
                log.info("Portal zrzutu niedostępny (%s)", exc)
                _fallback(rid, folder)

    def on_timeout():
        if not state["done"]:
            state["done"] = True
            bus.signal_unsubscribe(state["sub"])
            _fallback(rid, folder)
        return False

    options = {"handle_token": GLib.Variant("s", token), "interactive": GLib.Variant("b", False)}
    bus.call(
        "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
        "org.freedesktop.portal.Screenshot", "Screenshot",
        GLib.Variant("(sa{sv})", ("", options)), GLib.VariantType("(o)"),
        Gio.DBusCallFlags.NONE, 15000, None, on_called,
    )
    GLib.timeout_add_seconds(20, on_timeout)


def shrink(png: bytes, width: int) -> bytes | None:
    """Mniejszy JPEG do podglądu na żywo (wymaga python3-pil; bez niego zwraca None)."""
    try:
        import io

        from PIL import Image
    except ImportError:
        return None
    width = max(320, min(width, 2560))
    img = Image.open(io.BytesIO(png)).convert("RGB")
    if img.width > width:
        img = img.resize((width, round(img.height * width / img.width)))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=70)
    return out.getvalue()
