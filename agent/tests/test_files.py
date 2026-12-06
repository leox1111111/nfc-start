import asyncio

import pytest
from aiohttp.test_utils import TestClient, TestServer

from nfc_start.config import Config
from nfc_start.files import safe_filename, unique_path
from nfc_start.server import create_app
from nfc_start.setups import SetupStore


@pytest.mark.parametrize("raw,expected", [
    ("zdjęcie.jpg", "zdjęcie.jpg"),
    ("../../etc/passwd", "passwd"),
    ("C:\\Users\\a\\plik.pdf", "plik.pdf"),
    (".bashrc", "bashrc"),
    ("a:b*c?.txt", "a_b_c_.txt"),
    ("", "plik"),
    ("...", "plik"),
    ("x" * 300 + ".mp4", "x" * 176 + ".mp4"),
])
def test_safe_filename(raw, expected):
    assert safe_filename(raw) == expected


def test_unique_path(tmp_path):
    assert unique_path(tmp_path, "a.jpg") == tmp_path / "a.jpg"
    (tmp_path / "a.jpg").write_text("1")
    (tmp_path / "a (1).jpg").write_text("2")
    assert unique_path(tmp_path, "a.jpg") == tmp_path / "a (2).jpg"
    (tmp_path / "README").write_text("x")
    assert unique_path(tmp_path, "README") == tmp_path / "README (1)"


TOKEN = "t"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def make(tmp_path, max_upload=10_000):
    cfg = tmp_path / "config.json"
    Config(token=TOKEN).save(cfg)
    dest = tmp_path / "Pobrane" / "NFC Start"
    app = create_app(
        config_file=cfg, store=SetupStore(tmp_path / "s.json"), queue_file=tmp_path / "q.jsonl",
        heartbeat_file=tmp_path / "hb", list_apps=lambda: [], sessions=lambda: [],
        upload_dir=lambda: dest, max_upload=max_upload,
    )
    return app, dest


def test_upload_saves_file(tmp_path, monkeypatch):
    monkeypatch.setattr("nfc_start.files.notify_received", lambda paths: None)
    app, dest = make(tmp_path)

    async def go():
        async with TestClient(TestServer(app)) as c:
            r1 = await c.post("/upload", params={"name": "../wakacje.jpg"}, data=b"abc" * 100, headers=AUTH)
            r2 = await c.post("/upload", params={"name": "wakacje.jpg"}, data=b"xyz", headers=AUTH)
            r3 = await c.post("/upload", params={"name": "duzy.bin"}, data=b"0" * 20_000, headers=AUTH)
            r4 = await c.post("/upload", params={"name": "x.txt"}, data=b"x")
            return (await r1.json(), await r2.json(), r3.status, r4.status)

    j1, j2, s3, s4 = asyncio.run(go())
    assert j1["name"] == "wakacje.jpg" and j1["size"] == 300
    assert j2["name"] == "wakacje (1).jpg"
    assert (dest / "wakacje.jpg").read_bytes() == b"abc" * 100
    assert s3 == 413 and s4 == 401
    assert not list(dest.glob("*.part")) and not (dest / "duzy.bin").exists()
