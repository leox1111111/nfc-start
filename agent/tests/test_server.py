import asyncio

import pytest
from aiohttp.test_utils import TestClient, TestServer

from nfc_start import queue
from nfc_start.config import Config
from nfc_start.desktop import DesktopApp
from nfc_start.server import RateLimiter, create_app, is_local_address
from nfc_start.setups import SetupStore

TOKEN = "sekretny-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
SETUP = {"id": "praca", "name": "Praca", "steps": [{"app_id": "code.desktop", "delay": 0}]}


def make_app(tmp_path, logged_in=True, limiter=None):
    cfg = tmp_path / "config.json"
    Config(token=TOKEN).save(cfg)
    return create_app(
        config_file=cfg,
        store=SetupStore(tmp_path / "setups.json"),
        queue_file=tmp_path / "queue.jsonl",
        heartbeat_file=tmp_path / "hb",
        list_apps=lambda: [DesktopApp("code.desktop", "VS Code", "code", True, "/x")],
        sessions=lambda: ["2"] if logged_in else [],
        limiter=limiter,
    )


def run(coro_fn, app):
    async def inner():
        async with TestClient(TestServer(app)) as client:
            return await coro_fn(client)
    return asyncio.run(inner())


def test_rejects_without_token(tmp_path):
    async def go(c):
        r1 = await c.get("/status")
        r2 = await c.get("/status", headers={"Authorization": "Bearer zly"})
        return r1.status, r2.status
    assert run(go, make_app(tmp_path)) == (401, 401)


def test_apps_and_status(tmp_path):
    async def go(c):
        apps = await (await c.get("/apps", headers=AUTH)).json()
        status = await (await c.get("/status", headers=AUTH)).json()
        return apps, status
    apps, status = run(go, make_app(tmp_path))
    assert apps["apps"][0]["id"] == "code.desktop"
    assert status["logged_in"] is True
    assert status["queued"] == 0


def test_setups_sync_and_run(tmp_path):
    async def go(c):
        r = await c.put("/setups", json={"setups": [SETUP]}, headers=AUTH)
        assert r.status == 200
        got = await (await c.get("/setups", headers=AUTH)).json()
        assert got["setups"][0]["name"] == "Praca"
        r = await c.post("/run/praca", headers=AUTH)
        return r.status, await r.json()
    status, body = run(go, make_app(tmp_path, logged_in=False))
    assert status == 200
    assert body["status"] == "queued"
    items = queue.pop_all(tmp_path / "queue.jsonl")
    assert items[0]["setup"]["id"] == "praca"


def test_run_with_inline_setup_and_404(tmp_path):
    async def go(c):
        r404 = await c.post("/run/brak", headers=AUTH)
        ok = await c.post("/run/praca", json={"source": "nfc", "setup": SETUP}, headers=AUTH)
        mismatch = await c.post("/run/inny", json={"setup": SETUP}, headers=AUTH)
        return r404.status, ok.status, mismatch.status
    assert run(go, make_app(tmp_path)) == (404, 200, 400)
    assert queue.pop_all(tmp_path / "queue.jsonl")[0]["source"] == "nfc"


def test_invalid_setups_rejected(tmp_path):
    async def go(c):
        r = await c.put("/setups", json={"setups": [{"id": "x", "name": "x",
                                                     "steps": [{"app_id": "sh -c 'rm'"}]}]}, headers=AUTH)
        return r.status
    assert run(go, make_app(tmp_path)) == 400


def test_rate_limit_after_failed_auth(tmp_path):
    limiter = RateLimiter(per_minute=100, failed_limit=3)

    async def go(c):
        for _ in range(3):
            await c.get("/status")
        r = await c.get("/status", headers=AUTH)
        return r.status
    assert run(go, make_app(tmp_path, limiter=limiter)) == 429


def test_rate_limiter_window():
    rl = RateLimiter(per_minute=2)
    assert rl.allow("1", now=0)
    assert rl.allow("1", now=1)
    assert not rl.allow("1", now=2)
    assert rl.allow("1", now=61.5)


@pytest.mark.parametrize("ip,ok", [
    ("192.168.1.5", True), ("10.0.0.2", True), ("172.20.1.1", True),
    ("127.0.0.1", True), ("::1", True), ("fe80::1%wlan0", True),
    ("::ffff:192.168.0.3", True), ("8.8.8.8", False), ("2a00:1450::1", False),
    ("", False), ("nonsense", False),
])
def test_is_local_address(ip, ok):
    assert is_local_address(ip) is ok
