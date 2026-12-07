import asyncio
import os

import pytest
from aiohttp.test_utils import TestClient, TestServer

from nfc_start import closer, files, history, queue, sysinfo
from nfc_start.config import Config
from nfc_start.desktop import DesktopApp
from nfc_start.server import create_app
from nfc_start.setups import SetupStore, describe_step, validate_setup


def test_multi_url_step():
    s = validate_setup({"id": "a", "name": "A", "steps": [
        {"app_id": "firefox.desktop", "app_name": "Firefox", "arg": " youtube.com \n\n github.com "}]})
    assert s["steps"][0]["arg"] == "youtube.com\ngithub.com"
    assert describe_step(s["steps"][0]) == "Firefox  –  2 adresy: youtube.com…"


def test_sysinfo_parsers(tmp_path):
    (tmp_path / "meminfo").write_text("MemTotal:  8000 kB\nMemFree: 1000 kB\nMemAvailable: 3000 kB\n")
    assert sysinfo.memory(str(tmp_path / "meminfo")) == {"total": 8000 * 1024, "used": 5000 * 1024}
    bat = tmp_path / "ps" / "BAT0"
    bat.mkdir(parents=True)
    (bat / "type").write_text("Battery")
    (bat / "capacity").write_text("76")
    (bat / "status").write_text("Charging")
    assert sysinfo.battery(str(tmp_path / "ps")) == {"percent": 76, "status": "Charging"}
    z = tmp_path / "th" / "thermal_zone0"
    z.mkdir(parents=True)
    (z / "temp").write_text("54250")
    assert sysinfo.temperature(str(tmp_path / "th")) == 54.2
    snap = sysinfo.snapshot()
    assert "disk" in snap and snap["disk"]["total"] > 0


def test_home_browser(tmp_path):
    home = tmp_path / "home"
    (home / "Dokumenty").mkdir(parents=True)
    (home / "Dokumenty" / "plan.pdf").write_bytes(b"x" * 10)
    (home / ".ukryty").write_text("x")
    (tmp_path / "sekret.txt").write_text("nie")
    os.symlink(tmp_path / "sekret.txt", home / "link")
    listing = files.list_dir("", home=home)
    names = [e["name"] for e in listing["entries"]]
    assert names == ["Dokumenty"]  # bez ukrytych i bez dowiązania poza dom
    assert ".ukryty" in [e["name"] for e in files.list_dir("", True, home)["entries"]]
    assert files.list_dir("Dokumenty", home=home)["entries"][0]["size"] == 10
    for bad in ("../sekret.txt", "/../../etc", "link"):
        with pytest.raises(files.OutsideHome):
            files.home_path(bad, home)


def test_running_apps(tmp_path):
    d = tmp_path / "code.desktop"
    d.write_text("[Desktop Entry]\nType=Application\nName=Code\nExec=/usr/share/code/code %F\n")
    apps = [DesktopApp("code.desktop", "Code", "code", True, str(d))]
    procs = [closer.Proc(5, "/usr/share/code/code", "/usr/share/code/code", "code")]
    assert closer.running_apps(apps, procs)[0]["processes"] == 1
    assert closer.running_apps(apps, []) == []


def test_stats():
    items = [
        {"time": 1000, "setup": "Gry", "setup_id": "g", "action": "run", "state": "done"},
        {"time": 1000 + 3600, "setup": "Gry", "setup_id": "g", "action": "stop", "state": "done"},
        {"time": 5000, "setup": "Nauka", "setup_id": "n", "action": "run", "state": "done"},
        {"time": 6000, "setup": "Nauka", "setup_id": "n", "action": "run", "state": "cancelled"},
    ]
    st = history.stats(items, days=7, now=10000)
    assert st["setups"][0] == {"setup": "Gry", "runs": 1, "stops": 1, "minutes": 60}
    assert st["setups"][1]["runs"] == 1


TOKEN = "t"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def test_new_endpoints(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "Muzyka").mkdir(parents=True)
    (home / "Muzyka" / "a.mp3").write_bytes(b"ID3")
    cfg = tmp_path / "config.json"
    Config(token=TOKEN).save(cfg)
    notes = []
    monkeypatch.setattr(files, "notify_text", lambda t, b: notes.append((t, b)))
    app = create_app(
        config_file=cfg, store=SetupStore(tmp_path / "s.json"), queue_file=tmp_path / "q.jsonl",
        heartbeat_file=tmp_path / "hb", list_apps=lambda: [], sessions=lambda: ["1"],
        state=tmp_path / "state", home=home, running=lambda: [{"id": "code.desktop", "name": "Code"}],
    )

    async def go():
        async with TestClient(TestServer(app)) as c:
            fs = await (await c.get("/fs", params={"path": "Muzyka"}, headers=AUTH)).json()
            dl = await (await c.get("/fs/download", params={"path": "Muzyka/a.mp3"}, headers=AUTH)).read()
            esc = await c.get("/fs", params={"path": "../.."}, headers=AUTH)
            run = await (await c.get("/apps/running", headers=AUTH)).json()
            launch = await c.post("/launch/firefox.desktop", json={"arg": "youtube.com"}, headers=AUTH)
            bad = await c.post("/launch/rm%20-rf", headers=AUTH)
            note = await c.post("/notify", json={"app": "Discord", "title": "Ola", "text": "hej"}, headers=AUTH)
            system = await (await c.get("/system", headers=AUTH)).json()
            stats = await (await c.get("/stats", headers=AUTH)).json()
            return fs, dl, esc.status, run, launch.status, bad.status, note.status, system, stats

    fs, dl, esc, run, launch, bad, note, system, stats = asyncio.run(go())
    assert fs["entries"][0]["name"] == "a.mp3" and dl == b"ID3" and esc == 403
    assert run["apps"][0]["id"] == "code.desktop"
    assert launch == 200 and bad == 400
    item = queue.pop_all(tmp_path / "q.jsonl")[0]
    assert item["action"] == "quick" and item["setup"]["steps"][0]["arg"] == "youtube.com"
    assert note == 200 and notes == [("Discord: Ola", "hej")]
    assert "memory" in system and stats["setups"] == []
