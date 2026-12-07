"""Interfejs GTK4: proces sesji graficznej, ekran konfiguracji i okno parowania.

`nfc-start session` startuje z autostartu po zalogowaniu. Co sekundę:
- odświeża znacznik życia (serwer wie, że okno może się pokazać),
- odbiera polecenia z kolejki i pokazuje ekran konfiguracji
  (dopiero gdy ekran nie jest zablokowany).
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from . import actions, closer, history, queue, screenshot, session, windows  # noqa: E402
from .config import Config, heartbeat_path, history_path, queue_path  # noqa: E402
from .setups import describe_step  # noqa: E402
from .updater import installed_commit  # noqa: E402

log = logging.getLogger("nfc_start.ui")
APP_ID = "io.github.leox1111111.NfcStart"

CSS = """
/* Styl cyberpunk: ciemne tło, neonowy cyjan, magenta i żółty, czcionka monospace. */
window.nfc-window, window.nfc-window > * {
  background-color: #0a0a12;
  color: #e0f7ff;
  font-family: "JetBrains Mono", "Fira Code", "DejaVu Sans Mono", monospace;
}
window.nfc-window { border: 2px solid #00f0ff; }
.nfc-tag { color: #ff2bd6; font-size: 9pt; letter-spacing: 3px; }
.nfc-title { font-size: 22pt; font-weight: 800; color: #00f0ff; letter-spacing: 2px; }
.nfc-count { font-size: 44pt; font-weight: 800; color: #fcee0a; }
.nfc-info { color: #ff2bd6; }
.nfc-step { padding: 4px 8px; border-left: 3px solid #1f2a44; }
.nfc-ok { color: #39ff14; border-left-color: #39ff14; }
.nfc-err { color: #ff3864; border-left-color: #ff3864; }
progressbar trough { background-color: #1a1a2e; min-height: 8px; border-radius: 0; }
progressbar progress { background-color: #00f0ff; min-height: 8px; border-radius: 0; }
progressbar text { color: #7a8bb0; font-size: 9pt; }
button.nfc-btn {
  background: transparent; background-image: none; box-shadow: none;
  border: 1px solid #ff2bd6; border-radius: 0; color: #ff2bd6;
  padding: 6px 16px; font-weight: 700; letter-spacing: 1px;
}
button.nfc-btn:hover { background-color: #2a0a24; }
button.nfc-btn.nfc-primary { border-color: #00f0ff; color: #0a0a12; background-color: #00f0ff; }
button.nfc-btn.nfc-primary:hover { background-color: #5ff6ff; }
button.nfc-btn:disabled { border-color: #333a55; color: #333a55; background-color: transparent; }
"""


def _install_css() -> None:
    provider = Gtk.CssProvider()
    if hasattr(provider, "load_from_string"):  # GTK >= 4.12
        provider.load_from_string(CSS)
    else:
        try:
            provider.load_from_data(CSS.encode())
        except TypeError:
            provider.load_from_data(CSS.encode(), -1)
    display = Gdk.Display.get_default()
    if display:
        Gtk.StyleContext.add_provider_for_display(
            display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def _keep_above(title: str) -> None:
    """Na X11 ustawia okno nad innymi (wmctrl). Na Waylandzie GTK4 tego nie umożliwia."""
    display = Gdk.Display.get_default()
    if display is None or "X11" not in type(display).__name__:
        return
    if shutil.which("wmctrl"):
        subprocess.Popen(["wmctrl", "-r", title, "-b", "add,above"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class ConfigWindow(Gtk.ApplicationWindow):
    """Ekran konfiguracji: nazwa setupu, lista aplikacji, odliczanie, postęp."""

    def __init__(self, app: Gtk.Application, setup: dict, countdown: int, on_done, action: str = "run"):
        super().__init__(application=app)
        self.action = action
        self.stop_mode = action == "stop"
        if self.stop_mode:
            # Zamykamy tylko to, co da się zamknąć (aplikacje i muzykę), w odwrotnej kolejności.
            setup = {**setup, "steps": [s for s in reversed(setup.get("steps", []))
                                        if s.get("kind", "app") in ("app", "music")]}
        self.setup = setup
        self.remaining = countdown
        self.on_done = on_done
        self.timer_id = 0
        self.running = False
        self.step_index = 0
        self.errors = 0
        self.closed = False
        self.cancelled = False
        self.win_title = f"NFC Start: {'koniec ' if self.stop_mode else ''}{setup['name']}"
        self.set_title(self.win_title)
        self.set_default_size(480, -1)
        self.set_resizable(False)
        self.add_css_class("nfc-window")

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(24)
        box.set_margin_bottom(24)
        box.set_margin_start(28)
        box.set_margin_end(28)
        self.set_child(box)

        tag = Gtk.Label(label="// NFC_START :: KONIEC PRACY" if self.stop_mode else "// NFC_START :: SETUP")
        tag.add_css_class("nfc-tag")
        box.append(tag)

        title = Gtk.Label(label=setup["name"].upper())
        title.add_css_class("nfc-title")
        box.append(title)

        self.count_label = Gtk.Label()
        self.count_label.add_css_class("nfc-count")
        box.append(self.count_label)

        self.info_label = Gtk.Label(label="> zamknę:" if self.stop_mode else "> uruchomię po kolei:")
        self.info_label.set_xalign(0)
        self.info_label.add_css_class("nfc-info")
        box.append(self.info_label)

        self.step_labels: list[Gtk.Label] = []
        steps = setup.get("steps", [])
        if not steps:
            box.append(Gtk.Label(label="(nic do zamknięcia)" if self.stop_mode else "(setup nie ma kroków)"))
        for i, step in enumerate(steps, start=1):
            text = f"[{i:02d}] {describe_step(step)}"
            if step.get("delay") and not self.stop_mode:
                text += f"  (po {step['delay']:g} s)"
            lbl = Gtk.Label(label=text)
            lbl.set_xalign(0)
            lbl.set_wrap(True)
            lbl.add_css_class("nfc-step")
            box.append(lbl)
            self.step_labels.append(lbl)

        self.progress = Gtk.ProgressBar()
        self.progress.set_show_text(True)
        self.progress.set_text("")
        box.append(self.progress)

        buttons = Gtk.Box(spacing=12, halign=Gtk.Align.END)
        self.cancel_btn = Gtk.Button(label="ANULUJ")
        self.cancel_btn.add_css_class("nfc-btn")
        self.cancel_btn.connect("clicked", self._on_cancel)
        self.run_btn = Gtk.Button(label="ZAMKNIJ TERAZ" if self.stop_mode else "URUCHOM TERAZ")
        self.run_btn.add_css_class("nfc-btn")
        self.run_btn.add_css_class("nfc-primary")
        self.run_btn.connect("clicked", lambda *_: self._start())
        buttons.append(self.cancel_btn)
        buttons.append(self.run_btn)
        box.append(buttons)

        key = Gtk.EventControllerKey()
        key.connect("key-pressed", self._on_key)
        self.add_controller(key)
        self.connect("close-request", self._on_close_request)
        self._update_count()

    def run_hidden(self) -> None:
        """Ekran zablokowany, tryb "w tle": bez okna i odliczania, od razu kroki."""
        self._start()

    def show_and_count(self) -> None:
        self.present()
        GLib.timeout_add(300, lambda: (_keep_above(self.win_title), False)[1])
        self.timer_id = GLib.timeout_add_seconds(1, self._tick)

    def _update_count(self) -> None:
        self.count_label.set_label(f"T-{self.remaining:02d}")
        self.progress.set_text(f"Start za {self.remaining} s")

    def _tick(self) -> bool:
        if self.running:
            return False
        self.remaining -= 1
        if self.remaining <= 0:
            self.timer_id = 0
            self._start()
            return False
        self._update_count()
        return True

    def _on_key(self, _ctrl, keyval, _code, _state) -> bool:
        if keyval == Gdk.KEY_Escape:
            self._on_cancel()
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not self.running:
            self._start()
            return True
        return False

    def _stop_timer(self) -> None:
        if self.timer_id:
            GLib.source_remove(self.timer_id)
            self.timer_id = 0

    def _on_cancel(self, *_args) -> None:
        if not self.running:
            self.cancelled = True
        self._stop_timer()
        log.info("Anulowano setup '%s'", self.setup["name"])
        self._finish()

    def _on_close_request(self, *_args) -> bool:
        self._stop_timer()
        self._finish(close=False)
        return False

    def _finish(self, close: bool = True) -> None:
        self.closed = True  # przerywa kolejne kroki
        cb, self.on_done = self.on_done, None
        if close:
            self.close()
        if cb:
            cb()

    def _start(self) -> None:
        if self.running:
            return
        self.running = True
        self._stop_timer()
        self.run_btn.set_sensitive(False)
        self.cancel_btn.set_label("ZAMKNIJ")
        self.count_label.set_label("STOP" if self.stop_mode else "START")
        self.info_label.set_label("> zamykam:" if self.stop_mode else "> uruchamiam:")
        log.info("%s setup '%s'", "Zamykam" if self.stop_mode else "Uruchamiam", self.setup["name"])
        self._next_step()

    def _next_step(self) -> bool:
        if self.closed:
            return False
        steps = self.setup.get("steps", [])
        total = max(len(steps), 1)
        if self.step_index >= len(steps):
            self.progress.set_fraction(1.0)
            self.progress.set_text("Gotowe" if not self.errors else f"Gotowe, błędy: {self.errors}")
            self.count_label.set_label("GOTOWE")
            if not self.stop_mode and self.setup.get("focus"):
                self._focus_tries = 0
                GLib.timeout_add(2500, self._focus_chosen)
            GLib.timeout_add_seconds(3 if not self.errors else 8, self._auto_close)
            return False
        step = steps[self.step_index]
        delay = float(step.get("delay") or 0)
        self.progress.set_text(f"Krok {self.step_index + 1} z {len(steps)}")
        if delay > 0 and not self.stop_mode and not step.get("_waited"):
            step["_waited"] = True
            self.step_labels[self.step_index].set_label(
                self.step_labels[self.step_index].get_label() + "  :: czekam…")
            GLib.timeout_add(int(delay * 1000), self._next_step)
            return False
        if self.stop_mode:
            ok, msg = closer.close_step(step) or (True, "pominięto")
        else:
            ok, msg = actions.run_step(step)
        label = self.step_labels[self.step_index]
        base = label.get_label().removesuffix("  :: czekam…")
        label.set_label(f"{base}  :: {('OK' if not self.stop_mode else msg.upper()) if ok else 'BŁĄD: ' + msg}")
        label.add_css_class("nfc-ok" if ok else "nfc-err")
        if not ok:
            self.errors += 1
            log.warning("Krok %s (%s) nieudany: %s", self.step_index + 1, describe_step(step), msg)
        self.step_index += 1
        self.progress.set_fraction(self.step_index / total)
        GLib.timeout_add(400, self._next_step)
        return False

    def _focus_chosen(self) -> bool:
        """Na wierzch wybrana aplikacja, reszta okien zminimalizowana. Okno może pojawić się
        z opóźnieniem (np. Firefox), więc próbujemy kilka razy."""
        self._focus_tries += 1
        try:
            ok = windows.focus_app(self.setup["focus"], minimize_others=True)
        except (windows.WindowsUnavailable, OSError) as exc:
            log.info("Na wierzchu: %s", exc)
            return False
        if ok:
            log.info("Na wierzchu: %s, reszta zminimalizowana", self.setup["focus"])
            return False
        return self._focus_tries < 6  # do ~15 s

    def _auto_close(self) -> bool:
        if self.on_done is not None:
            self._finish()
        return False


class SessionApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
        self.pending: list[dict] = []
        self.window: ConfigWindow | None = None
        self.shots_started: set[str] = set()
        self.started = False

    def do_activate(self) -> None:
        if self.started:
            return
        self.started = True
        self.hold()
        _install_css()
        log.info("Proces sesji uruchomiony")
        self._poll()
        GLib.timeout_add_seconds(1, self._poll)
        GLib.timeout_add(250, self._poll_shots)  # podgląd ekranu: szybciej niż reszta

    def _poll(self) -> bool:
        hb = heartbeat_path()
        hb.parent.mkdir(parents=True, exist_ok=True)
        hb.touch()
        if self.window is not None:
            return True
        if not self.pending:
            cfg = Config.load()
            self.pending = queue.pop_all(queue_path(), ttl_seconds=cfg.queue_ttl_hours * 3600)
        if self.pending:
            sid = session.current_session_id()
            item = self.pending[0]
            setup, action = item["setup"], item.get("action", "run")
            mode = setup.get("locked", "wait")
            if action == "quick":
                # Szybkie uruchomienie aplikacji z telefonu: bez okna i odliczania.
                self.pending.pop(0)
                self._show(setup, "run", hidden=True)
            elif not session.session_locked(sid):
                self.pending.pop(0)
                self._show(setup, action, item_id=item.get("id"))
            elif mode == "run":
                self.pending.pop(0)
                log.info("Ekran zablokowany – %s '%s' w tle, bez odblokowania", action, setup["name"])
                self._show(setup, action, hidden=True, item_id=item.get("id"))
            elif mode == "unlock":
                self.pending.pop(0)
                if session.unlock_session(sid):
                    log.info("Odblokowano ekran na czas setupu '%s'", setup["name"])
                    self._show(setup, action, relock_session=sid, item_id=item.get("id"))
                else:
                    log.warning("Nie udało się odblokować ekranu – '%s' w tle", setup["name"])
                    self._show(setup, action, hidden=True, item_id=item.get("id"))
            # mode == "wait": polecenie czeka, aż ktoś odblokuje ekran hasłem
            return True
        if not self.pending and _code_changed():
            log.info("Nowa wersja agenta – restart procesu sesji")
            os.execv(sys.executable, [sys.executable, "-m", "nfc_start", "session"])
        return True

    def _poll_shots(self) -> bool:
        for rid in screenshot.pending():
            if rid not in self.shots_started:
                self.shots_started.add(rid)
                screenshot.take(rid)
        if len(self.shots_started) > 500:
            self.shots_started.clear()
        return True

    def _show(self, setup: dict, action: str = "run", hidden: bool = False,
              relock_session: str | None = None, item_id: str | None = None) -> None:
        cfg = Config.load()

        def done():
            win, self.window = self.window, None
            if item_id and win is not None:
                state = "cancelled" if win.cancelled else ("errors" if win.errors else "done")
                try:
                    history.add(history_path(), {"id": item_id, "state": state, "errors": win.errors,
                                                 "hidden": hidden})
                except OSError:
                    pass
            if relock_session:
                def relock():
                    ok = session.lock_session(relock_session)
                    log.info("Ponowna blokada ekranu: %s", "OK" if ok else "błąd")
                    return False

                GLib.timeout_add_seconds(max(int(cfg.relock_seconds), 0), relock)

        self.window = ConfigWindow(self, setup, max(cfg.countdown_seconds, 1), done, action)
        if hidden:
            self.window.run_hidden()
        else:
            self.window.show_and_count()


_START_COMMIT = installed_commit()


def _code_changed() -> bool:
    """Po `nfc-start update` zmienia się zapisany commit – proces sesji startuje od nowa."""
    current = installed_commit()
    return bool(current) and current != _START_COMMIT


def run_session() -> int:
    return SessionApp().run([])


# --- okno parowania -------------------------------------------------------

class PairWindow(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application, payload: str, summary: str):
        super().__init__(application=app, title="NFC Start: parowanie")
        self.add_css_class("nfc-window")
        import qrcode

        qr = qrcode.QRCode(border=4, error_correction=qrcode.constants.ERROR_CORRECT_M)
        qr.add_data(payload)
        qr.make(fit=True)
        self.matrix = qr.get_matrix()

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for side in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{side}")(20)
        self.set_child(box)
        head = Gtk.Label(label="// PAROWANIE :: zeskanuj kod w aplikacji (zakładka Komputer)")
        head.add_css_class("nfc-info")
        box.append(head)
        area = Gtk.DrawingArea()
        area.set_content_width(360)
        area.set_content_height(360)
        area.set_draw_func(self._draw)
        box.append(area)
        info = Gtk.Label(label=summary)
        info.set_selectable(True)
        box.append(info)
        close = Gtk.Button(label="ZAMKNIJ")
        close.add_css_class("nfc-btn")
        close.connect("clicked", lambda *_: self.close())
        box.append(close)

    def _draw(self, _area, cr, width, height) -> None:
        n = len(self.matrix)
        side = min(width, height)
        cell = side / n
        ox, oy = (width - side) / 2, (height - side) / 2
        cr.set_source_rgb(1, 1, 1)
        cr.rectangle(ox, oy, side, side)
        cr.fill()
        cr.set_source_rgb(0, 0, 0)
        for y, row in enumerate(self.matrix):
            for x, val in enumerate(row):
                if val:
                    cr.rectangle(ox + x * cell, oy + y * cell, cell + 0.5, cell + 0.5)
        cr.fill()


def show_pair_window(payload: str, summary: str) -> int:
    app = Gtk.Application(application_id=APP_ID + ".Pair")
    def activate(a):
        _install_css()
        PairWindow(a, payload, summary).present()

    app.connect("activate", activate)
    return app.run([])
