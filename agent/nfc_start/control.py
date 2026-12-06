"""Pilot: mysz i klawiatura (uinput), muzyka (MPRIS/playerctl), głośność, zasilanie.

Mysz i klawiatura działają przez wirtualne urządzenie /dev/uinput (X11 i Wayland).
install.sh dodaje regułę udev z TAG+="uaccess": dostęp ma tylko użytkownik
zalogowany przy komputerze, nie inni użytkownicy systemu.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import threading

log = logging.getLogger("nfc_start.control")

MAX_MOVE = 400     # px na jedno zdarzenie
MAX_SCROLL = 20
MAX_TEXT = 500

# Znaki US + polskie znaki przez prawy Alt (układ "polski programisty").
_SHIFTED = {
    "!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8", "(": "9", ")": "0",
    "_": "MINUS", "+": "EQUAL", "{": "LEFTBRACE", "}": "RIGHTBRACE", "|": "BACKSLASH", ":": "SEMICOLON",
    '"': "APOSTROPHE", "<": "COMMA", ">": "DOT", "?": "SLASH", "~": "GRAVE",
}
_PLAIN = {
    " ": "SPACE", "-": "MINUS", "=": "EQUAL", "[": "LEFTBRACE", "]": "RIGHTBRACE", "\\": "BACKSLASH",
    ";": "SEMICOLON", "'": "APOSTROPHE", ",": "COMMA", ".": "DOT", "/": "SLASH", "`": "GRAVE",
    "\n": "ENTER", "\t": "TAB",
}
_POLISH = {"ą": "A", "ć": "C", "ę": "E", "ł": "L", "ń": "N", "ó": "O", "ś": "S", "ź": "X", "ż": "Z"}

NAMED_KEYS = {
    "enter": "ENTER", "backspace": "BACKSPACE", "esc": "ESC", "tab": "TAB", "space": "SPACE",
    "up": "UP", "down": "DOWN", "left": "LEFT", "right": "RIGHT", "home": "HOME", "end": "END",
    "pageup": "PAGEUP", "pagedown": "PAGEDOWN", "delete": "DELETE", "super": "LEFTMETA",
    "f11": "F11", "f5": "F5", "playpause": "PLAYPAUSE", "nextsong": "NEXTSONG", "previoussong": "PREVIOUSSONG",
}
# Skróty: lista klawiszy wciskanych razem.
SHORTCUTS = {
    "alt_tab": ["LEFTALT", "TAB"],
    "alt_f4": ["LEFTALT", "F4"],
    "ctrl_c": ["LEFTCTRL", "C"],
    "ctrl_v": ["LEFTCTRL", "V"],
    "ctrl_z": ["LEFTCTRL", "Z"],
    "ctrl_w": ["LEFTCTRL", "W"],
    "ctrl_t": ["LEFTCTRL", "T"],
    "super": ["LEFTMETA"],
}


def char_to_keys(ch: str) -> tuple[list[str], str] | None:
    """Znak -> (modyfikatory, klawisz) jako nazwy KEY_*. None = nieobsługiwany."""
    if "a" <= ch <= "z":
        return [], ch.upper()
    if "A" <= ch <= "Z":
        return ["LEFTSHIFT"], ch
    if ch.isdigit() and ch.isascii():
        return [], ch
    if ch in _PLAIN:
        return [], _PLAIN[ch]
    if ch in _SHIFTED:
        return ["LEFTSHIFT"], _SHIFTED[ch]
    low = ch.lower()
    if low in _POLISH:
        mods = ["RIGHTALT"] + (["LEFTSHIFT"] if ch != low else [])
        return mods, _POLISH[low]
    return None


class VirtualInput:
    """Leniwie tworzone urządzenia uinput: mysz i klawiatura."""

    def __init__(self):
        self._lock = threading.Lock()
        self._mouse = None
        self._kbd = None

    def _ecodes(self):
        from evdev import ecodes

        return ecodes

    def _devices(self):
        if self._mouse is None:
            from evdev import UInput

            e = self._ecodes()
            self._mouse = UInput(
                {e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE],
                 e.EV_REL: [e.REL_X, e.REL_Y, e.REL_WHEEL, e.REL_HWHEEL]},
                name="NFC Start mysz",
            )
            keys = [v for k, v in e.ecodes.items() if k.startswith("KEY_") and isinstance(v, int) and v < 0x2ff]
            self._kbd = UInput({e.EV_KEY: sorted(set(keys))}, name="NFC Start klawiatura")
        return self._mouse, self._kbd

    def close(self) -> None:
        with self._lock:
            for dev in (self._mouse, self._kbd):
                if dev is not None:
                    dev.close()
            self._mouse = self._kbd = None

    def move(self, dx: int, dy: int) -> None:
        dx = max(-MAX_MOVE, min(MAX_MOVE, int(dx)))
        dy = max(-MAX_MOVE, min(MAX_MOVE, int(dy)))
        with self._lock:
            mouse, _ = self._devices()
            e = self._ecodes()
            mouse.write(e.EV_REL, e.REL_X, dx)
            mouse.write(e.EV_REL, e.REL_Y, dy)
            mouse.syn()

    def scroll(self, dy: int, dx: int = 0) -> None:
        dy = max(-MAX_SCROLL, min(MAX_SCROLL, int(dy)))
        dx = max(-MAX_SCROLL, min(MAX_SCROLL, int(dx)))
        with self._lock:
            mouse, _ = self._devices()
            e = self._ecodes()
            if dy:
                mouse.write(e.EV_REL, e.REL_WHEEL, dy)
            if dx:
                mouse.write(e.EV_REL, e.REL_HWHEEL, dx)
            mouse.syn()

    def click(self, button: str = "left", double: bool = False) -> None:
        with self._lock:
            mouse, _ = self._devices()
            e = self._ecodes()
            code = {"left": e.BTN_LEFT, "right": e.BTN_RIGHT, "middle": e.BTN_MIDDLE}.get(button, e.BTN_LEFT)
            for _ in range(2 if double else 1):
                mouse.write(e.EV_KEY, code, 1)
                mouse.syn()
                mouse.write(e.EV_KEY, code, 0)
                mouse.syn()

    def button(self, button: str, down: bool) -> None:
        """Przytrzymanie przycisku (przeciąganie)."""
        with self._lock:
            mouse, _ = self._devices()
            e = self._ecodes()
            code = {"left": e.BTN_LEFT, "right": e.BTN_RIGHT}.get(button, e.BTN_LEFT)
            mouse.write(e.EV_KEY, code, 1 if down else 0)
            mouse.syn()

    def combo(self, names: list[str]) -> None:
        with self._lock:
            _, kbd = self._devices()
            e = self._ecodes()
            codes = [getattr(e, f"KEY_{n}") for n in names]
            for c in codes:
                kbd.write(e.EV_KEY, c, 1)
            kbd.syn()
            for c in reversed(codes):
                kbd.write(e.EV_KEY, c, 0)
            kbd.syn()

    def text(self, text: str) -> int:
        """Wpisuje tekst. Zwraca liczbę pominiętych znaków."""
        skipped = 0
        for ch in text[:MAX_TEXT]:
            keys = char_to_keys(ch)
            if keys is None:
                skipped += 1
                continue
            mods, key = keys
            self.combo(mods + [key])
        return skipped


_input = VirtualInput()


def _run(cmd: list[str], timeout: float = 5) -> tuple[bool, str]:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except FileNotFoundError:
        return False, f"brak programu {cmd[0]}"
    except subprocess.TimeoutExpired:
        return False, "przekroczony czas"
    return out.returncode == 0, (out.stderr or out.stdout).strip()[:200]


def media(cmd: str) -> tuple[bool, str]:
    """play-pause / next / previous / stop – przez MPRIS, a gdy brak odtwarzacza: klawisz multimedialny."""
    if cmd not in {"play-pause", "next", "previous", "stop"}:
        return False, "nieznane polecenie"
    if shutil.which("playerctl"):
        ok, msg = _run(["playerctl", cmd])
        if ok:
            return True, "OK"
    key = {"play-pause": "PLAYPAUSE", "next": "NEXTSONG", "previous": "PREVIOUSSONG", "stop": "STOPCD"}[cmd]
    try:
        _input.combo([key])
        return True, "klawisz multimedialny"
    except Exception as exc:  # brak uinput
        return False, f"brak odtwarzacza i uinput ({exc})"


def volume_step(direction: str) -> tuple[bool, str]:
    arg = {"up": "+5%", "down": "-5%"}.get(direction)
    if direction == "mute":
        return _run(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle"])
    if arg is None:
        return False, "nieznane polecenie"
    return _run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", arg])


POWER = {
    "suspend": ["systemctl", "suspend"],
    "poweroff": ["systemctl", "poweroff"],
    "reboot": ["systemctl", "reboot"],
}


def power(action: str) -> tuple[bool, str]:
    if action == "lock":
        from . import session

        ok = session.lock_session(session.current_session_id())
        return ok, "zablokowano" if ok else "nie udało się zablokować"
    cmd = POWER.get(action)
    if cmd is None:
        return False, "nieznane polecenie"
    ok, msg = _run(cmd, timeout=10)
    return ok, "OK" if ok else (msg or "brak uprawnień (czy ktoś jest zalogowany?)")


def handle(msg: dict, inp: VirtualInput | None = None) -> tuple[bool, str]:
    """Jedno polecenie pilota (z POST /control albo WebSocketu)."""
    inp = inp or _input
    t = msg.get("t")
    try:
        if t == "move":
            inp.move(msg.get("dx", 0), msg.get("dy", 0))
        elif t == "scroll":
            inp.scroll(msg.get("dy", 0), msg.get("dx", 0))
        elif t == "click":
            inp.click(str(msg.get("b", "left")), bool(msg.get("double")))
        elif t == "button":
            inp.button(str(msg.get("b", "left")), bool(msg.get("down")))
        elif t == "key":
            name = NAMED_KEYS.get(str(msg.get("k", "")))
            if name is None:
                return False, "nieznany klawisz"
            inp.combo([name])
        elif t == "shortcut":
            keys = SHORTCUTS.get(str(msg.get("k", "")))
            if keys is None:
                return False, "nieznany skrót"
            inp.combo(keys)
        elif t == "text":
            skipped = inp.text(str(msg.get("s", "")))
            return True, f"pominięto znaki: {skipped}" if skipped else "OK"
        elif t == "media":
            return media(str(msg.get("c", "")))
        elif t == "volume":
            return volume_step(str(msg.get("c", "")))
        elif t == "power":
            return power(str(msg.get("c", "")))
        else:
            return False, "nieznane polecenie"
    except (ImportError, OSError) as exc:
        log.warning("Pilot: brak dostępu do /dev/uinput: %s", exc)
        return False, "brak dostępu do myszy/klawiatury – uruchom ponownie install.sh i zaloguj się"
    return True, "OK"
