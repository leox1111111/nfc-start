"""Serwer HTTP agenta (aiohttp)."""

from __future__ import annotations

import asyncio
import hmac
import ipaddress
import logging
import socket
import time
import warnings
from collections import defaultdict, deque
from pathlib import Path

from aiohttp import web

from . import __version__, actions, desktop, files, queue, session
from .config import Config, config_path, heartbeat_path, queue_path, setups_path
from .setups import ID_RE, SetupError, SetupStore, validate_setup, validate_setups

log = logging.getLogger("nfc_start.server")
# Klucze tekstowe w web.Application – zgodność z aiohttp 3.8 (Ubuntu 22.04).
warnings.filterwarnings("ignore", message=".*AppKey.*")

REQUESTS_PER_MINUTE = 60
FAILED_AUTH_LIMIT = 10
FAILED_AUTH_WINDOW = 600.0
MAX_BODY = 512 * 1024
# Telefon sprawdza, co umie agent (starsze wersje nie mają tego pola).
FEATURES = ["actions", "stop", "audio_outputs", "music", "upload"]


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
    queue.push(request.app["queue"], setup, source=source, action=action)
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
    app.router.add_get("/apps", get_apps)
    app.router.add_get("/setups", get_setups)
    app.router.add_put("/setups", put_setups)
    app.router.add_post("/run/{setup_id}", post_run)
    app.router.add_post("/stop/{setup_id}", post_stop)
    app.router.add_get("/audio-outputs", get_audio_outputs)
    app.router.add_post("/upload", post_upload)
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
