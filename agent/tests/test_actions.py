import asyncio
import signal
import sqlite3

import pytest
from aiohttp.test_utils import TestClient, TestServer

from nfc_start import actions, closer, queue
from nfc_start.closer import Proc, Targets, close_targets, matches, targets_from_exec
from nfc_start.config import Config
from nfc_start.server import create_app
from nfc_start.setups import SetupError, SetupStore, describe_step, validate_setup

SINKS = """Sink #47
\tState: RUNNING
\tName: alsa_output.pci-0000_00_1f.3.analog-stereo
\tDescription: Built-in Audio Analog Stereo
\tDriver: PipeWire

Sink #52
\tState: SUSPENDED
\tName: bluez_output.AA_BB.1
\tDescription: Słuchawki JBL
"""


def test_parse_and_match_sinks():
    sinks = actions.parse_sinks(SINKS)
    assert [s["description"] for s in sinks] == ["Built-in Audio Analog Stereo", "Słuchawki JBL"]
    assert actions.match_sink(sinks, "bluez_output.AA_BB.1")["description"] == "Słuchawki JBL"
    assert actions.match_sink(sinks, "słuchawki jbl")["name"].startswith("bluez")
    assert actions.match_sink(sinks, "analog")["name"].startswith("alsa")
    assert actions.match_sink(sinks, "hdmi") is None


@pytest.mark.parametrize("current,dark,expected", [
    ("Yaru", True, "Yaru-dark"),
    ("Yaru-blue-dark", False, "Yaru-blue"),
    ("Yaru-dark", True, "Yaru-dark"),
    ("Adwaita", True, None),
])
def test_theme_name(current, dark, expected):
    assert actions.theme_name_for(current, dark) == expected


def step(kind, arg="", **kw):
    return {"kind": kind, "arg": arg, **kw}


def test_validate_action_steps():
    s = validate_setup({"id": "a", "name": "A", "steps": [
        step("volume", 40), step("brightness", "70"), step("mute", "ignored"),
        step("theme", "dark"), step("open_folder", "~/Projekty"),
        step("music", "Ulubione", shuffle=True), step("audio_output", "JBL"),
    ]})
    kinds = [x["kind"] for x in s["steps"]]
    assert kinds == ["volume", "brightness", "mute", "theme", "open_folder", "music", "audio_output"]
    assert s["steps"][0]["arg"] == "40"
    assert s["steps"][2]["arg"] == ""
    assert s["steps"][5]["shuffle"] is True
    assert all(x["app_id"] == "" for x in s["steps"])


@pytest.mark.parametrize("bad", [
    step("volume", "150"), step("volume", "abc"), step("theme", "neon"),
    step("open_file", ""), step("music", " "), step("rm_rf", "/"),
])
def test_validate_action_steps_rejects(bad):
    with pytest.raises(SetupError):
        validate_setup({"id": "a", "name": "A", "steps": [bad]})


def test_old_setups_without_kind_still_work():
    old = {"id": "praca", "name": "Praca", "steps": [{"app_id": "code.desktop", "arg": "", "delay": 0}]}
    s = validate_setup(old)
    assert s["steps"][0]["kind"] == "app"


def test_describe_step():
    assert describe_step(step("volume", "30")) == "Głośność: 30%"
    assert describe_step(step("theme", "dark")) == "Motyw ciemny/jasny: ciemny"
    assert describe_step(step("music", "Ulubione", shuffle=True)) == "Muzyka (Leox Player): Ulubione (losowo)"
    assert describe_step({"app_id": "code.desktop", "app_name": "VS Code", "arg": "~/x"}) == "VS Code  –  ~/x"
    assert describe_step(step("mute")) == "Wycisz dźwięk"


def test_open_folder_missing(tmp_path):
    ok, msg = actions.open_folder(str(tmp_path / "brak"))
    assert not ok and "nie ma folderu" in msg


def test_leox_playlists(tmp_path):
    db = tmp_path / "library.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE playlists(id INTEGER PRIMARY KEY, name TEXT UNIQUE)")
    con.executemany("INSERT INTO playlists(name) VALUES(?)", [("Do pracy",), ("chill",), ("Ulubione",)])
    con.commit()
    con.close()
    names = actions.leox_playlists(db)
    assert names[:2] == ["Ulubione", "Miks na dziś"]
    assert names[-2:] == ["chill", "Do pracy"]
    assert names.count("Ulubione") == 1
    assert actions.leox_playlists(tmp_path / "brak.db") == actions.LEOX_VIEWS


# --- zamykanie ------------------------------------------------------------

@pytest.mark.parametrize("exec_line,expected", [
    ("/usr/share/code/code --unity-launch %F", Targets(binaries=("code",), paths=("/usr/share/code/code",))),
    ("env BAMF_DESKTOP_FILE_HINT=/x.desktop /snap/bin/firefox %u", Targets(snap="firefox")),
    ("/usr/bin/flatpak run --branch=stable --arch=x86_64 --command=discord com.discordapp.Discord",
     Targets(flatpak="com.discordapp.Discord")),
])
def test_targets_from_exec(exec_line, expected):
    assert targets_from_exec(exec_line) == expected


def test_targets_alias_gnome_terminal():
    t = targets_from_exec("gnome-terminal --window")
    assert "gnome-terminal-server" in t.binaries


def test_matches_and_close():
    procs = [
        Proc(10, "/snap/firefox/123/usr/lib/firefox/firefox", "/snap/firefox/123/firefox", "firefox"),
        Proc(11, "/usr/share/code/code", "/usr/share/code/code", "code"),
        Proc(12, "/usr/bin/bash", "bash", "bash"),
    ]
    assert matches(procs[0], Targets(snap="firefox"))
    assert not matches(procs[2], Targets(snap="firefox"))
    killed = []
    n = close_targets(Targets(binaries=("code",)), procs, kill=lambda pid, sig: killed.append((pid, sig)))
    assert n == 1 and killed == [(11, signal.SIGTERM)]


def test_close_step_skips_non_closable():
    assert closer.close_step(step("volume", "10")) is None


# --- serwer -----------------------------------------------------------------

TOKEN = "t"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def test_stop_endpoint_and_audio(tmp_path):
    cfg = tmp_path / "config.json"
    Config(token=TOKEN).save(cfg)
    app = create_app(
        config_file=cfg, store=SetupStore(tmp_path / "s.json"), queue_file=tmp_path / "q.jsonl",
        heartbeat_file=tmp_path / "hb", list_apps=lambda: [], sessions=lambda: ["1"],
        audio_outputs=lambda: [{"name": "a", "description": "Głośniki"}],
    )
    setup = {"id": "praca", "name": "Praca", "steps": [step("volume", "20")]}

    async def go():
        async with TestClient(TestServer(app)) as c:
            r = await c.post("/stop/praca", json={"setup": setup}, headers=AUTH)
            assert r.status == 200
            outs = await (await c.get("/audio-outputs", headers=AUTH)).json()
            status = await (await c.get("/status", headers=AUTH)).json()
            music = await c.get("/music/playlists", headers=AUTH)
            return outs, status, music.status

    outs, status, music_status = asyncio.run(go())
    assert outs["outputs"][0]["description"] == "Głośniki"
    assert "stop" in status["features"]
    assert music_status == 200
    items = queue.pop_all(tmp_path / "q.jsonl")
    assert items[0]["action"] == "stop"


@pytest.mark.parametrize("arg,expected", [
    ("youtube.com", ("https://youtube.com", True)),
    ("www.youtube.com/watch?v=abc", ("https://www.youtube.com/watch?v=abc", True)),
    ("https://github.com", ("https://github.com", True)),
    ("mailto:a@b.pl", ("mailto:a@b.pl", True)),
    ("localhost:8080", ("http://localhost:8080", True)),
    ("steam://rungameid/570", ("steam://rungameid/570", True)),
    ("/etc/hosts", ("/etc/hosts", False)),
])
def test_normalize_arg(arg, expected):
    from nfc_start.launcher import normalize_arg
    assert normalize_arg(arg) == expected


def test_normalize_arg_home(monkeypatch, tmp_path):
    from nfc_start.launcher import normalize_arg
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "plan.pdf").write_text("x")
    assert normalize_arg("~/plan.pdf") == (str(tmp_path / "plan.pdf"), False)
    assert normalize_arg("plan.pdf") == (str(tmp_path / "plan.pdf"), False)
    assert normalize_arg("notatki") == (str(tmp_path / "notatki"), False)


def test_locked_modes_and_lock_step():
    base = {"id": "a", "name": "A", "steps": [step("lock", "x")]}
    s = validate_setup(base)
    assert s["locked"] == "wait"  # stare setupy: czekaj na odblokowanie
    assert s["steps"][0]["arg"] == ""
    assert describe_step(s["steps"][0]) == "Zablokuj ekran"
    for mode in ("run", "unlock"):
        assert validate_setup({**base, "locked": mode})["locked"] == mode
    with pytest.raises(SetupError):
        validate_setup({**base, "locked": "zawsze"})


def test_current_session_id(monkeypatch):
    from nfc_start import session
    monkeypatch.setenv("XDG_SESSION_ID", "7")
    assert session.current_session_id() == "7"
    monkeypatch.delenv("XDG_SESSION_ID")
    monkeypatch.setattr(session, "graphical_sessions", lambda: ["3"])
    assert session.current_session_id() == "3"
