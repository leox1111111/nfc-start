import asyncio
import threading
import time

import pytest
from aiohttp.test_utils import TestClient, TestServer

from nfc_start import control, files, history, screenshot
from nfc_start.config import Config
from nfc_start.server import create_app
from nfc_start.setups import SetupStore, validate_setup


@pytest.mark.parametrize("ch,expected", [
    ("a", ([], "A")), ("Q", (["LEFTSHIFT"], "Q")), ("7", ([], "7")), (" ", ([], "SPACE")),
    ("!", (["LEFTSHIFT"], "1")), ("ż", (["RIGHTALT"], "Z")), ("Ł", (["RIGHTALT", "LEFTSHIFT"], "L")),
    ("\n", ([], "ENTER")), ("€", None),
])
def test_char_to_keys(ch, expected):
    assert control.char_to_keys(ch) == expected


class FakeInput:
    def __init__(self):
        self.calls = []

    def move(self, dx, dy):
        self.calls.append(("move", dx, dy))

    def scroll(self, dy, dx=0):
        self.calls.append(("scroll", dy, dx))

    def click(self, b, double=False):
        self.calls.append(("click", b, double))

    def button(self, b, down):
        self.calls.append(("button", b, down))

    def combo(self, names):
        self.calls.append(("combo", tuple(names)))

    def text(self, s):
        self.calls.append(("text", s))
        return 0


def test_handle_dispatch():
    inp = FakeInput()
    assert control.handle({"t": "move", "dx": 5, "dy": -3}, inp)[0]
    assert control.handle({"t": "click", "b": "right"}, inp)[0]
    assert control.handle({"t": "key", "k": "enter"}, inp)[0]
    assert control.handle({"t": "shortcut", "k": "alt_tab"}, inp)[0]
    assert not control.handle({"t": "key", "k": "rm -rf"}, inp)[0]
    assert not control.handle({"t": "power", "c": "format_disk"}, inp)[0]
    assert not control.handle({"t": "zly"}, inp)[0]
    assert ("combo", ("LEFTALT", "TAB")) in inp.calls
    assert ("combo", ("ENTER",)) in inp.calls


def test_power_steps_validate():
    s = validate_setup({"id": "a", "name": "A", "steps": [{"kind": "suspend", "arg": "x"}]})
    assert s["steps"][0] == {"kind": "suspend", "app_id": "", "app_name": "", "arg": "", "delay": 0.0,
                             "shuffle": False}


def test_history_merge(tmp_path):
    h = tmp_path / "history.jsonl"
    history.add(h, {"id": "1", "state": "received", "setup": "Praca", "action": "run", "source": "nfc"})
    history.add(h, {"id": "2", "state": "received", "setup": "Gry", "action": "run", "source": "app"})
    history.add(h, {"id": "1", "state": "errors", "errors": 1})
    items = history.read(h)
    assert [i["setup"] for i in items] == ["Gry", "Praca"]
    assert items[1]["state"] == "errors" and items[1]["errors"] == 1 and "finished" in items[1]
    assert items[0]["state"] == "received"


def test_outbox(tmp_path):
    src = tmp_path / "notatki.txt"
    src.write_text("abc")
    box = tmp_path / "outbox"
    added = files.outbox_add([src], box)
    listing = files.outbox_list(box)
    assert listing[0]["name"] == "notatki.txt" and listing[0]["size"] == 3
    assert files.outbox_path(added[0]["id"], box).read_text() == "abc"
    assert files.outbox_path("../../etc", box) is None
    assert files.outbox_remove(added[0]["id"], box)
    assert files.outbox_list(box) == []
    with pytest.raises(FileNotFoundError):
        files.outbox_add([tmp_path / "brak"], box)


TOKEN = "t"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def make_app(tmp_path, handler):
    cfg = tmp_path / "config.json"
    Config(token=TOKEN).save(cfg)
    return create_app(
        config_file=cfg, store=SetupStore(tmp_path / "s.json"), queue_file=tmp_path / "q.jsonl",
        heartbeat_file=tmp_path / "hb", list_apps=lambda: [], sessions=lambda: ["1"],
        control_handler=handler, state=tmp_path / "state",
    )


def test_control_ws_outbox_history(tmp_path):
    got = []

    def handler(msg):
        got.append(msg)
        return (msg.get("t") != "bad"), "OK"

    app = make_app(tmp_path, handler)
    src = tmp_path / "plik.pdf"
    src.write_bytes(b"%PDF")
    files.outbox_add([src], tmp_path / "state" / "outbox")

    async def go():
        async with TestClient(TestServer(app)) as c:
            r = await c.post("/control", json={"t": "media", "c": "next"}, headers=AUTH)
            assert r.status == 200
            ws = await c.ws_connect("/control/ws", headers=AUTH)
            await ws.send_json({"t": "move", "dx": 1, "dy": 2})
            await ws.send_json({"t": "bad"})
            err = await ws.receive_json(timeout=5)
            await ws.close()
            unauth = await c.get("/control/ws")
            listing = await (await c.get("/outbox", headers=AUTH)).json()
            fid = listing["files"][0]["id"]
            body = await (await c.get(f"/outbox/{fid}", headers=AUTH)).read()
            deleted = await c.delete(f"/outbox/{fid}", headers=AUTH)
            await c.post("/run/praca", json={"setup": {"id": "praca", "name": "Praca", "steps": []}}, headers=AUTH)
            hist = await (await c.get("/history", headers=AUTH)).json()
            return err, unauth.status, body, deleted.status, hist

    err, unauth_status, body, del_status, hist = asyncio.run(go())
    assert {"t": "move", "dx": 1, "dy": 2} in got
    assert err["ok"] is False
    assert unauth_status == 401
    assert body == b"%PDF" and del_status == 200
    assert hist["history"][0]["setup"] == "Praca"


def test_screenshot_roundtrip(tmp_path):
    app = make_app(tmp_path, lambda m: (True, "OK"))
    (tmp_path / "hb").touch()
    shots = tmp_path / "state" / "shots"
    stop = threading.Event()

    def fake_helper():  # udaje proces sesji: odpowiada na .req plikiem .png
        while not stop.is_set():
            for rid in screenshot.pending(shots):
                img = tmp_path / "x.png"
                img.write_bytes(b"\x89PNG fake")
                screenshot._finish(rid, img, folder=shots)
            time.sleep(0.05)

    t = threading.Thread(target=fake_helper, daemon=True)
    t.start()

    async def go():
        async with TestClient(TestServer(app)) as c:
            r = await c.get("/screenshot", headers=AUTH)
            return r.status, r.content_type, await r.read()

    try:
        status, ctype, data = asyncio.run(go())
    finally:
        stop.set()
    assert status == 200 and ctype == "image/png" and data.startswith(b"\x89PNG")
    assert not list(shots.glob("*.png"))
