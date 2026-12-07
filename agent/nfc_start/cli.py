"""Polecenie `nfc-start`."""

from __future__ import annotations

import argparse
import json
import logging
import socket
import sys
from logging.handlers import RotatingFileHandler

from . import __version__, desktop, queue, session
from .config import Config, heartbeat_path, log_path, queue_path, setups_path, state_dir
from .setups import SetupStore
from .updater import installed_commit
from .uri import parse_run_uri


def setup_logging(verbose: bool = False) -> None:
    state_dir().mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [
        RotatingFileHandler(log_path(), maxBytes=1_000_000, backupCount=3, encoding="utf-8"),
    ]
    if verbose or sys.stderr.isatty():
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def cmd_serve(args) -> int:
    from .server import serve

    serve(host=args.host, port=args.port)
    return 0


def cmd_session(_args) -> int:
    from .ui import run_session

    return run_session()


def cmd_pair(args) -> int:
    from . import netinfo

    cfg = Config.load()
    if args.new_token:
        cfg.token = ""
    if cfg.ensure_token() or args.new_token:
        cfg.save()
    ip = args.ip or netinfo.local_ip()
    mac = netinfo.mac_address()
    name = socket.gethostname()
    payload = netinfo.pairing_uri(ip, cfg.port, cfg.token, name, mac)
    summary = f"Komputer: {name}\nAdres: {ip}:{cfg.port}\nMAC: {mac or 'nieznany'}"
    try:
        import qrcode

        qr = qrcode.QRCode(border=2)
        qr.add_data(payload)
        qr.make(fit=True)
        qr.print_ascii(invert=True)
    except ImportError:
        print("(brak modułu qrcode – zainstaluj python3-qrcode)")
    print(summary)
    print("Ręcznie w aplikacji: wklej adres poniżej")
    print(payload)
    if not args.no_window:
        try:
            from .ui import show_pair_window

            show_pair_window(payload, summary)
        except Exception as exc:  # brak ekranu / GTK
            print(f"(nie pokazano okna: {exc})")
    return 0


def cmd_run(args) -> int:
    """Lokalny test bez telefonu: wstawia setup do kolejki (run albo stop)."""
    setup_id = parse_run_uri(args.target) or args.target
    setup = SetupStore(setups_path()).get(setup_id)
    if setup is None:
        print(f"Nie ma setupu '{setup_id}'. Zsynchronizuj setupy z telefonu.", file=sys.stderr)
        return 1
    action = getattr(args, "action", "run")
    queue.push(queue_path(), setup, source="cli", action=action)
    print(f"Dodano do kolejki ({action}): {setup['name']}")
    return 0


def cmd_send(args) -> int:
    """Pliki z komputera na telefon: telefon pobierze je przy najbliższym połączeniu."""
    from pathlib import Path

    from . import files

    try:
        added = files.outbox_add([Path(p) for p in args.files])
    except FileNotFoundError as exc:
        print(f"Nie ma pliku: {exc}", file=sys.stderr)
        return 1
    names = ", ".join(a["name"] for a in added)
    print(f"Czeka na telefon: {names}")
    files.notify_text("Wyślę na telefon", f"{names}\nTelefon pobierze pliki, gdy otworzysz NFC Start "
                                          "albo w ciągu 15 minut przy tej samej sieci Wi-Fi.")
    return 0


def cmd_setup_user(_args) -> int:
    from .installer import setup_user

    changed = setup_user()
    print("Zaktualizowano: " + ", ".join(changed) if changed else "Pliki konta aktualne.")
    return 0


def cmd_update(args) -> int:
    from .updater import update

    return update(force=args.force)


def _last_check() -> str:
    import datetime as dt

    from .updater import CHECK_FILE

    try:
        return dt.datetime.fromtimestamp(float(CHECK_FILE.read_text())).strftime("%Y-%m-%d %H:%M")
    except (OSError, ValueError):
        return "nigdy"


def cmd_status(_args) -> int:
    cfg = Config.load()
    print(json.dumps({
        "version": __version__,
        "commit": installed_commit()[:7],
        "last_update_check": _last_check(),
        "port": cfg.port,
        "paired": bool(cfg.token),
        "graphical_sessions": session.graphical_sessions(),
        "helper_running": session.helper_alive(heartbeat_path()),
        "queued": len(queue.peek(queue_path())),
        "setups": len(SetupStore(setups_path()).load()["setups"]),
    }, indent=2, ensure_ascii=False))
    return 0


def cmd_apps(_args) -> int:
    for app in desktop.list_apps():
        print(f"{app.id:50} {app.name}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nfc-start", description="Agent NFC Start")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("serve", help="serwer HTTP (usługa systemd)")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int)
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("session", help="proces sesji graficznej (autostart)")
    p.set_defaults(func=cmd_session)

    p = sub.add_parser("pair", help="pokaż kod QR do sparowania telefonu")
    p.add_argument("--new-token", action="store_true", help="wygeneruj nowy token")
    p.add_argument("--ip", help="wymuś adres IP w kodzie QR")
    p.add_argument("--no-window", action="store_true", help="tylko terminal")
    p.set_defaults(func=cmd_pair)

    p = sub.add_parser("run", help="uruchom setup lokalnie (id lub nfcstart://run/<id>)")
    p.add_argument("target")
    p.set_defaults(func=cmd_run, action="run")

    p = sub.add_parser("stop", help="koniec pracy: zamknij aplikacje setupu")
    p.add_argument("target")
    p.set_defaults(func=cmd_run, action="stop")

    p = sub.add_parser("send", help="wyślij pliki na telefon")
    p.add_argument("files", nargs="+")
    p.set_defaults(func=cmd_send)

    p = sub.add_parser("update", help="pobierz najnowszą wersję agenta z GitHuba")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_update)

    sub.add_parser("setup-user", help="odśwież usługi, autostart i menu (po aktualizacji)").set_defaults(
        func=cmd_setup_user)

    sub.add_parser("status", help="stan agenta").set_defaults(func=cmd_status)
    sub.add_parser("apps", help="lista aplikacji").set_defaults(func=cmd_apps)

    args = parser.parse_args(argv)
    setup_logging(args.verbose)
    return args.func(args)
