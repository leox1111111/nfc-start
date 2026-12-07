import asyncio
import json
import shutil
import subprocess

import pytest
from aiohttp.test_utils import TestClient, TestServer

from nfc_start import installer, windows
from nfc_start.config import Config
from nfc_start.server import create_app
from nfc_start.setups import SetupError, SetupStore, validate_setup

WMCTRL = """0x02200003 -1 gnome-shell.Gnome-shell  laptop gnome-shell
0x03a00007  0 Navigator.firefox  laptop YouTube — Mozilla Firefox
0x04000004  0 code.Code  laptop main.py - Visual Studio Code
"""


def test_parse_wmctrl_and_match():
    wins = windows.parse_wmctrl(WMCTRL)
    assert [w["id"] for w in wins] == [0x03a00007, 0x04000004]  # bez paneli (-1)
    assert wins[0]["wm_class"] == "firefox" and wins[0]["title"].startswith("YouTube")
    assert windows.match_app(wins, "firefox_firefox.desktop")[0]["wm_class"] == "firefox"
    assert windows.match_app(wins, "code.desktop")[0]["id"] == 0x04000004
    gnome = [{"id": 1, "app_id": "org.gnome.Terminal.desktop", "wm_class": "Gnome-terminal"}]
    assert windows.match_app(gnome, "org.gnome.Terminal.desktop") == gnome


def test_gnome_backend_used_first(monkeypatch):
    calls = []

    def fake_dbus(method, args=None, signature=None):
        calls.append((method, args, signature))
        if method == "List":
            return json.dumps([{"id": 7, "title": "Firefox", "app_id": "firefox.desktop"}])
        return True

    monkeypatch.setattr(windows, "_dbus", fake_dbus)
    assert windows.list_windows()[0]["id"] == 7
    assert windows.focus_app("firefox.desktop") is True
    assert windows.focus(7, True) and windows.minimize(7)
    assert ("FocusApp", ("firefox.desktop", True), "(sb)") in calls
    assert ("Focus", (7, True), "(ub)") in calls


def test_unavailable_gives_hint(monkeypatch):
    def no_dbus(*a, **k):
        raise windows.WindowsUnavailable("brak")

    monkeypatch.setattr(windows, "_dbus", no_dbus)
    monkeypatch.setattr(windows.shutil, "which", lambda name: None)
    with pytest.raises(windows.WindowsUnavailable, match="wyloguj"):
        windows.list_windows()


@pytest.mark.parametrize("major,variant_marker,versions", [
    (46, "export default class", '"45"'),
    (42, "function init()", '"42"'),
    (50, "export default class", '"50"'),
])
def test_extension_files(major, variant_marker, versions, tmp_path):
    files = installer.extension_files(major)
    assert variant_marker in files["extension.js"]
    assert "class WindowsService" in files["extension.js"]
    meta = json.loads(files["metadata.json"])
    assert meta["uuid"] == installer.EXT_UUID and str(major) in meta["shell-version"]
    if shutil.which("node"):
        js = tmp_path / ("e.mjs" if major >= 45 else "e.js")
        js.write_text(files["extension.js"])
        assert subprocess.run(["node", "--check", str(js)], capture_output=True).returncode == 0


def test_install_extension_enables(tmp_path, monkeypatch):
    monkeypatch.setattr(installer, "EXT_DIR", tmp_path / "ext")
    monkeypatch.setattr(installer, "gnome_major", lambda: 46)
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        out = "['ubuntu-dock@ubuntu.com']" if cmd[:2] == ["gsettings", "get"] else ""
        return subprocess.CompletedProcess(cmd, 0, out, "")

    monkeypatch.setattr(installer.subprocess, "run", fake_run)
    changed = installer.install_extension()
    assert (tmp_path / "ext" / "extension.js").exists()
    assert any("włączone" in c for c in changed)
    setcmd = [c for c in calls if c[:2] == ["gsettings", "set"]][0]
    assert installer.EXT_UUID in setcmd[-1] and "ubuntu-dock@ubuntu.com" in setcmd[-1]


def test_setup_focus_field():
    base = {"id": "a", "name": "A", "steps": []}
    assert validate_setup(base)["focus"] == ""
    assert validate_setup({**base, "focus": "firefox_firefox.desktop"})["focus"] == "firefox_firefox.desktop"
    with pytest.raises(SetupError):
        validate_setup({**base, "focus": "rm -rf /"})


def test_window_endpoints(tmp_path, monkeypatch):
    cfg = tmp_path / "config.json"
    Config(token="t").save(cfg)
    auth = {"Authorization": "Bearer t"}
    calls = []
    monkeypatch.setattr(windows, "list_windows", lambda: [{"id": 5, "title": "Firefox"}])
    monkeypatch.setattr(windows, "focus", lambda wid, others=False: calls.append(("focus", wid, others)) or True)
    monkeypatch.setattr(windows, "minimize", lambda wid: calls.append(("min", wid)) or True)
    app = create_app(config_file=cfg, store=SetupStore(tmp_path / "s.json"), queue_file=tmp_path / "q.jsonl",
                     heartbeat_file=tmp_path / "hb", list_apps=lambda: [], sessions=lambda: [],
                     state=tmp_path / "state")

    async def go():
        async with TestClient(TestServer(app)) as c:
            lst = await (await c.get("/windows", headers=auth)).json()
            a = await c.post("/windows/5/only", headers=auth)
            b = await c.post("/windows/5/minimize", headers=auth)
            bad = await c.post("/windows/x/focus", headers=auth)
            return lst, a.status, b.status, bad.status

    lst, a, b, bad = asyncio.run(go())
    assert lst["windows"][0]["id"] == 5 and a == 200 and b == 200 and bad == 400
    assert calls == [("focus", 5, True), ("min", 5)]
