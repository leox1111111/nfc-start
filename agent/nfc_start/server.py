"""Serwer HTTP agenta (aiohttp)."""

from __future__ import annotations

import asyncio
import hmac
import ipaddress
import json
import logging
import socket
import time
import warnings
from collections import defaultdict, deque
from pathlib import Path

from aiohttp import web

from . import (
    __version__,
    actions,
    closer,
    control,
    desktop,
    files,
    history,
    queue,
    screenshot,
    session,
    sysinfo,
    windows,
)
from .config import Config, config_path, heartbeat_path, queue_path, setups_path, state_dir
from .setups import APP_ID_RE, ID_RE, SetupError, SetupStore, validate_setup, validate_setups

log = logging.getLogger("nfc_start.server")
# Klucze tekstowe w web.Application – zgodność z aiohttp 3.8 (Ubuntu 22.04).
warnings.filterwarnings("ignore", message=".*AppKey.*")

REQUESTS_PER_MINUTE = 60
FAILED_AUTH_LIMIT = 10
FAILED_AUTH_WINDOW = 600.0
MAX_BODY = 512 * 1024
# Telefon sprawdza, co umie agent (starsze wersje nie mają tego pola).
FEATURES = ["actions", "stop", "audio_outputs", "music", "upload", "locked", "control", "screenshot",
            "outbox", "history", "power", "system", "fs", "running", "launch", "notify", "stats", "multi_url",
            "windows"]


def is_local_address(host: str | None) -> bool:
    """Tylko sieć lokalna: adresy prywatne, link-local i loopback."""
    if not host:
        return False
    try:
        ip = ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_private or ip.is_loopback or ip.is_link_local


class RateLimiter:
    def __init__(self, per_minute: int = REQUESTS_PER_MINUTE,
                 failed_limit: int = FAILED_AUTH_LIMIT,
                 failed_window: float = FAILED_AUTH_WINDOW):
        self.per_minute = per_minute
        self.failed_limit = failed_limit
        self.failed_window = failed_window
        self.requests: dict[str, deque] = defaultdict(deque)
        self.failures: dict[str, deque] = defaultdict(deque)

    @staticmethod
    def _trim(q: deque, window: float, now: float) -> None:
        while q and now - q[0] > window:
            q.popleft()

    def allow(self, ip: str, now: float | None = None) -> bool:
        now = now if now is not None else time.monotonic()
        fq = self.failures[ip]
        self._trim(fq, self.failed_window, now)
        if len(fq) >= self.failed_limit:
            return False
        rq = self.requests[ip]
        self._trim(rq, 60.0, now)
        if len(rq) >= self.per_minute:
            return False
        rq.append(now)
        return True

    def failed(self, ip: str, now: float | None = None) -> None:
        self.failures[ip].append(now if now is not None else time.monotonic())


class TokenSource:
    """Czyta token z pliku konfiguracji, gdy plik się zmieni (np. po `nfc-start pair`)."""

    def __init__(self, path: Path):
        self.path = path
        self._mtime = -1.0
        self._config = Config()

    def config(self) -> Config:
        try:
            mtime = self.path.stat().st_mtime
        except FileNotFoundError:
            mtime = 0.0
        if mtime != self._mtime:
            self._mtime = mtime
            self._config = Config.load(self.path)
        return self._config


def _json_error(status: int, message: str) -> web.Response:
    return web.json_response({"error": message}, status=status)


@web.middleware
async def security_middleware(request: web.Request, handler):
    app = request.app
    ip = request.remote or ""
    if not is_local_address(ip):
        log.warning("Odrzucono żądanie spoza sieci lokalnej: %s %s", ip, request.path)
        return _json_error(403, "tylko sieć lokalna")
    limiter: RateLimiter = app["limiter"]
    if not limiter.allow(ip):
        log.warning("Limit żądań przekroczony: %s", ip)
        return _json_error(429, "za dużo żądań")
    token = app["tokens"].config().token
    header = request.headers.get("Authorization", "")
    given = header[7:] if header.startswith("Bearer ") else ""
    if not token or not given or not hmac.compare_digest(given.encode(), token.encode()):
        limiter.failed(ip)
        log.warning("Brak lub zły token: %s %s", ip, request.path)
        return _json_error(401, "brak autoryzacji")
    return await handler(request)


async def _apps_cached(app: web.Application) -> list[desktop.DesktopApp]:
    now = time.monotonic()
    cache: dict = app["cache"]
    if "apps" in cache and now - cache["apps_time"] < 30:
        return cache["apps"]
    apps = await asyncio.get_running_loop().run_in_executor(None, app["list_apps"])
    cache.update(apps=apps, apps_time=now)
    return apps


async def get_apps(request: web.Request) -> web.Response:
    apps = await _apps_cached(request.app)
    return web.json_response({"apps": [a.to_json() for a in apps]})


async def get_setups(request: web.Request) -> web.Response:
    return web.json_response(request.app["store"].load())


async def put_setups(request: web.Request) -> web.Response:
    try:
        data = await request.json()
        setups = validate_setups(data)
    except (ValueError, SetupError) as exc:
        return _json_error(400, str(exc))
    doc = request.app["store"].save(setups)
    log.info("Zsynchronizowano setupy: %d", len(setups))
    return web.json_response(doc)


def _status(app: web.Application) -> dict:
    sessions = app["sessions"]()
    return {
        "version": __version__,
        "hostname": socket.gethostname(),
        "logged_in": bool(sessions),
        "helper_running": session.helper_alive(app["heartbeat"]),
        "queued": len(queue.peek(app["queue"])),
        "features": FEATURES,
    }


async def get_status(request: web.Request) -> web.Response:
    status = await asyncio.get_running_loop().run_in_executor(None, _status, request.app)
    return web.json_response(status)


async def _command(request: web.Request, action: str) -> web.Response:
    setup_id = request.match_info["setup_id"]
    if not ID_RE.match(setup_id):
        return _json_error(400, "nieprawidłowe id")
    store: SetupStore = request.app["store"]
    source = "app"
    if request.can_read_body:
        try:
            body = await request.json()
        except ValueError:
            return _json_error(400, "nieprawidłowy JSON")
        if isinstance(body, dict):
            source = str(body.get("source", "app"))[:20]
            if body.get("setup") is not None:
                try:
                    setup = validate_setup(body["setup"])
                except SetupError as exc:
                    return _json_error(400, str(exc))
                if setup["id"] != setup_id:
                    return _json_error(400, "id w adresie i w treści się różnią")
                store.upsert(setup)
    setup = store.get(setup_id)
    if setup is None:
        return _json_error(404, "nie ma takiego setupu – zsynchronizuj setupy")
    item = queue.push(request.app["queue"], setup, source=source, action=action)
    history.add(request.app["history"], {"id": item["id"], "state": "received", "setup": setup["name"],
                                         "setup_id": setup["id"], "action": action, "source": source})
    status = await asyncio.get_running_loop().run_in_executor(None, _status, request.app)
    log.info("Polecenie %s '%s' (%s), zalogowany=%s",
             action, setup["name"], source, status["logged_in"])
    return web.json_response({
        "status": "shown" if status["logged_in"] and status["helper_running"] else "queued",
        **status,
    })


async def post_run(request: web.Request) -> web.Response:
    return await _command(request, "run")


async def post_stop(request: web.Request) -> web.Response:
    return await _command(request, "stop")


async def post_upload(request: web.Request) -> web.Response:
    """Plik z telefonu: POST /upload?name=<nazwa>, treść = surowe bajty pliku."""
    name = files.safe_filename(request.query.get("name", ""))
    length = request.content_length
    max_size = request.app["max_upload"]
    if length is not None and length > max_size:
        return _json_error(413, "plik za duży")
    folder = request.app["upload_dir"]()
    folder.mkdir(parents=True, exist_ok=True)
    target = files.unique_path(folder, name)
    part = target.with_name(target.name + ".part")
    written = 0
    try:
        with open(part, "wb") as fh:
            async for chunk in request.content.iter_chunked(256 * 1024):
                written += len(chunk)
                if written > max_size:
                    raise ValueError("plik za duży")
                fh.write(chunk)
        if length is not None and written != length:
            raise ConnectionError(f"przerwane przesyłanie ({written} z {length} B)")
        target = files.unique_path(folder, name)  # mógł powstać w międzyczasie
        part.rename(target)
    except ValueError as exc:
        part.unlink(missing_ok=True)
        return _json_error(413, str(exc))
    except (ConnectionError, OSError, asyncio.CancelledError) as exc:
        part.unlink(missing_ok=True)
        log.warning("Nieudane odbieranie %s: %s", name, exc)
        if isinstance(exc, asyncio.CancelledError):
            raise
        return _json_error(500, f"nie zapisano pliku: {exc}")
    log.info("Odebrano plik %s (%d B)", target, written)
    files.notify_received([target])
    return web.json_response({"saved": str(target), "name": target.name, "size": written})


async def post_control(request: web.Request) -> web.Response:
    try:
        msg = await request.json()
    except ValueError:
        return _json_error(400, "nieprawidłowy JSON")
    if not isinstance(msg, dict):
        return _json_error(400, "oczekiwano obiektu")
    ok, text = await asyncio.get_running_loop().run_in_executor(None, request.app["control"], msg)
    if msg.get("t") == "power":
        log.info("Pilot: zasilanie %s -> %s", msg.get("c"), text)
    return web.json_response({"ok": ok, "message": text}, status=200 if ok else 409)


async def control_ws(request: web.Request) -> web.WebSocketResponse:
    """Touchpad i klawiatura: wiele małych poleceń bez nawiązywania połączenia za każdym razem."""
    ws = web.WebSocketResponse(heartbeat=20, max_msg_size=64 * 1024)
    await ws.prepare(request)
    log.info("Pilot połączony: %s", request.remote)
    loop = asyncio.get_running_loop()
    async for msg in ws:
        if msg.type != web.WSMsgType.TEXT:
            continue
        try:
            data = json.loads(msg.data)
        except ValueError:
            continue
        if not isinstance(data, dict):
            continue
        ok, text = await loop.run_in_executor(None, request.app["control"], data)
        if not ok:
            await ws.send_json({"ok": False, "message": text})
    log.info("Pilot rozłączony: %s", request.remote)
    return ws


async def get_screenshot(request: web.Request) -> web.StreamResponse:
    folder = request.app["shots"]
    if not session.helper_alive(request.app["heartbeat"]):
        return _json_error(409, "nikt nie jest zalogowany – zrzut niedostępny")
    screenshot.cleanup(folder)
    rid = screenshot.request(folder)
    for _ in range(100):  # do 25 s
        await asyncio.sleep(0.25)
        res = screenshot.result(rid, folder)
        if res is None:
            continue
        kind, value = res
        if kind == "err":
            return _json_error(500, str(value))
        data = value.read_bytes()
        value.unlink(missing_ok=True)
        width = request.query.get("width", "")
        if width.isdigit():
            small = await asyncio.get_running_loop().run_in_executor(
                None, screenshot.shrink, data, int(width))
            if small is not None:
                return web.Response(body=small, content_type="image/jpeg")
        return web.Response(body=data, content_type="image/png")
    (folder / f"{rid}.req").unlink(missing_ok=True)
    return _json_error(504, "komputer nie zrobił zrzutu w czasie")


async def get_outbox(request: web.Request) -> web.Response:
    return web.json_response({"files": files.outbox_list(request.app["outbox"])})


async def get_outbox_file(request: web.Request) -> web.StreamResponse:
    path = files.outbox_path(request.match_info["fid"], request.app["outbox"])
    if path is None:
        return _json_error(404, "nie ma takiego pliku")
    return web.FileResponse(path, headers={"Content-Type": "application/octet-stream"})


async def delete_outbox_file(request: web.Request) -> web.Response:
    ok = files.outbox_remove(request.match_info["fid"], request.app["outbox"])
    return web.json_response({"ok": ok}, status=200 if ok else 404)


async def get_history(request: web.Request) -> web.Response:
    try:
        limit = int(request.query.get("limit", "100"))
    except ValueError:
        limit = 100
    return web.json_response({"history": history.read(request.app["history"], limit)})


async def get_system(request: web.Request) -> web.Response:
    data = await asyncio.get_running_loop().run_in_executor(None, sysinfo.snapshot)
    return web.json_response(data)


async def get_fs(request: web.Request) -> web.Response:
    rel = request.query.get("path", "")
    hidden = request.query.get("hidden") == "1"
    try:
        data = await asyncio.get_running_loop().run_in_executor(
            None, lambda: files.list_dir(rel, hidden, request.app["home"]))
    except files.OutsideHome:
        return _json_error(403, "tylko katalog domowy")
    except (NotADirectoryError, FileNotFoundError):
        return _json_error(404, "nie ma takiego folderu")
    except PermissionError:
        return _json_error(403, "brak dostępu")
    return web.json_response(data)


async def get_fs_download(request: web.Request) -> web.StreamResponse:
    try:
        path = files.home_path(request.query.get("path", ""), request.app["home"])
    except files.OutsideHome:
        return _json_error(403, "tylko katalog domowy")
    if not path.is_file():
        return _json_error(404, "nie ma takiego pliku")
    log.info("Telefon pobiera plik %s", path)
    return web.FileResponse(path, headers={"Content-Type": "application/octet-stream"})


async def get_running(request: web.Request) -> web.Response:
    data = await asyncio.get_running_loop().run_in_executor(None, request.app["running"])
    return web.json_response({"apps": data})


async def post_close_app(request: web.Request) -> web.Response:
    app_id = request.match_info["app_id"]
    if not APP_ID_RE.match(app_id):
        return _json_error(400, "nieprawidłowe id")
    ok, msg = await asyncio.get_running_loop().run_in_executor(None, closer.close_app, app_id)
    return web.json_response({"ok": ok, "message": msg}, status=200 if ok else 409)


async def post_launch(request: web.Request) -> web.Response:
    """Szybkie uruchomienie jednej aplikacji z telefonu (bez okna z odliczaniem)."""
    app_id = request.match_info["app_id"]
    if not APP_ID_RE.match(app_id):
        return _json_error(400, "nieprawidłowe id")
    arg = ""
    if request.can_read_body:
        try:
            body = await request.json()
            arg = str(body.get("arg", ""))[:2048] if isinstance(body, dict) else ""
        except ValueError:
            pass
    try:
        setup = validate_setup({"id": "szybkie", "name": "Szybkie uruchomienie", "locked": "run",
                                "steps": [{"kind": "app", "app_id": app_id, "arg": arg}]})
    except SetupError as exc:
        return _json_error(400, str(exc))
    queue.push(request.app["queue"], setup, source="app", action="quick")
    return web.json_response({"ok": True})


async def post_notify(request: web.Request) -> web.Response:
    """Powiadomienie z telefonu wyświetlane na komputerze."""
    try:
        body = await request.json()
    except ValueError:
        return _json_error(400, "nieprawidłowy JSON")
    if not isinstance(body, dict):
        return _json_error(400, "oczekiwano obiektu")
    app_name = str(body.get("app", "Telefon"))[:60]
    title = str(body.get("title", ""))[:200]
    text = str(body.get("text", ""))[:1000]
    if not title and not text:
        return _json_error(400, "puste powiadomienie")
    files.notify_text(f"{app_name}: {title}" if title else app_name, text)
    return web.json_response({"ok": True})


async def get_stats(request: web.Request) -> web.Response:
    try:
        days = max(1, min(int(request.query.get("days", "7")), 90))
    except ValueError:
        days = 7
    items = history.read(request.app["history"], 500)
    return web.json_response(history.stats(items, days))


async def get_windows(request: web.Request) -> web.Response:
    try:
        data = await asyncio.get_running_loop().run_in_executor(None, windows.list_windows)
    except windows.WindowsUnavailable as exc:
        return _json_error(409, str(exc))
    return web.json_response({"windows": data})


async def post_window(request: web.Request) -> web.Response:
    """POST /windows/<id>/focus | only | minimize"""
    try:
        wid = int(request.match_info["wid"])
    except ValueError:
        return _json_error(400, "nieprawidłowe id okna")
    what = request.match_info["what"]
    loop = asyncio.get_running_loop()
    try:
        if what == "minimize":
            ok = await loop.run_in_executor(None, windows.minimize, wid)
        elif what in ("focus", "only"):
            ok = await loop.run_in_executor(None, windows.focus, wid, what == "only")
        else:
            return _json_error(404, "nieznana akcja")
    except windows.WindowsUnavailable as exc:
        return _json_error(409, str(exc))
    return web.json_response({"ok": ok}, status=200 if ok else 409)


async def get_audio_outputs(request: web.Request) -> web.Response:
    outputs = await asyncio.get_running_loop().run_in_executor(None, request.app["audio_outputs"])
    return web.json_response({"outputs": outputs})


async def get_music(request: web.Request) -> web.Response:
    def collect():
        return {"installed": actions.leox_installed(), "playlists": actions.leox_playlists()}

    return web.json_response(await asyncio.get_running_loop().run_in_executor(None, collect))


def create_app(
    *,
    config_file: Path | None = None,
    store: SetupStore | None = None,
    queue_file: Path | None = None,
    heartbeat_file: Path | None = None,
    list_apps=None,
    sessions=None,
    limiter: RateLimiter | None = None,
    audio_outputs=None,
    upload_dir=None,
    max_upload: int = files.MAX_UPLOAD,
    control_handler=None,
    state: Path | None = None,
    home: Path | None = None,
    running=None,
) -> web.Application:
    app = web.Application(middlewares=[security_middleware], client_max_size=MAX_BODY)
    app["tokens"] = TokenSource(config_file or config_path())
    app["store"] = store or SetupStore(setups_path())
    app["queue"] = queue_file or queue_path()
    app["heartbeat"] = heartbeat_file or heartbeat_path()
    app["list_apps"] = list_apps or desktop.list_apps
    app["sessions"] = sessions or session.graphical_sessions
    app["limiter"] = limiter or RateLimiter()
    app["cache"] = {}
    app["audio_outputs"] = audio_outputs or actions.list_audio_outputs
    app["upload_dir"] = upload_dir or (lambda: files.upload_dir(app["tokens"].config().upload_dir))
    app["max_upload"] = max_upload
    app["control"] = control_handler or control.handle
    base = state or state_dir()
    app["history"] = base / "history.jsonl"
    app["shots"] = base / "shots"
    app["outbox"] = base / "outbox"
    app["home"] = home or Path.home()
    app["running"] = running or closer.running_apps
    app.router.add_get("/apps", get_apps)
    app.router.add_get("/setups", get_setups)
    app.router.add_put("/setups", put_setups)
    app.router.add_post("/run/{setup_id}", post_run)
    app.router.add_post("/stop/{setup_id}", post_stop)
    app.router.add_get("/audio-outputs", get_audio_outputs)
    app.router.add_post("/upload", post_upload)
    app.router.add_post("/control", post_control)
    app.router.add_get("/control/ws", control_ws)
    app.router.add_get("/screenshot", get_screenshot)
    app.router.add_get("/outbox", get_outbox)
    app.router.add_get("/outbox/{fid}", get_outbox_file)
    app.router.add_delete("/outbox/{fid}", delete_outbox_file)
    app.router.add_get("/history", get_history)
    app.router.add_get("/system", get_system)
    app.router.add_get("/fs", get_fs)
    app.router.add_get("/fs/download", get_fs_download)
    app.router.add_get("/apps/running", get_running)
    app.router.add_post("/apps/{app_id}/close", post_close_app)
    app.router.add_post("/launch/{app_id}", post_launch)
    app.router.add_post("/notify", post_notify)
    app.router.add_get("/stats", get_stats)
    app.router.add_get("/windows", get_windows)
    app.router.add_post("/windows/{wid}/{what}", post_window)
    app.router.add_get("/music/playlists", get_music)
    app.router.add_get("/status", get_status)
    return app


def serve(host: str = "0.0.0.0", port: int | None = None) -> None:
    cfg = Config.load()
    if cfg.ensure_token():
        cfg.save()
        log.info("Utworzono nowy token – sparuj telefon: nfc-start pair")
    web.run_app(create_app(), host=host, port=port or cfg.port, print=None,
                access_log=None)
