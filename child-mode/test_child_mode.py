import os
import datetime as dt
import pytest
import child_mode as cm

def at(day, hh, mm):  # day: 0=pn (2026-12-07 to poniedziałek)
    return dt.datetime(2026, 12, 7 + day, hh, mm)

def test_schedule_steam():
    w = cm.parse_schedule("pn-sob 15:30-16:30; nd 15:30-19:30")
    assert cm.minutes_left(w, at(0, 15, 0)) == 0
    assert cm.minutes_left(w, at(0, 16, 25)) == 5
    assert cm.minutes_left(w, at(5, 15, 30)) == 60
    assert cm.minutes_left(w, at(6, 19, 0)) == 30
    assert cm.minutes_left(w, at(6, 19, 30)) == 0

def test_special_values_and_days():
    assert cm.parse_schedule("zawsze") is None and cm.minutes_left(None, at(0, 3, 0)) is None
    assert cm.minutes_left(cm.parse_schedule("nigdy"), at(0, 12, 0)) == 0
    w = cm.parse_schedule("pt-pn 10:00-11:00")  # przez weekend
    assert {d for x in w for d in x.days} == {4, 5, 6, 0}
    assert cm.parse_schedule("śr,pt 10:00-11:00")[0].days == frozenset({2, 4})
    with pytest.raises(ValueError):
        cm.parse_schedule("czasem 10-11")
    with pytest.raises(ValueError):
        cm.parse_schedule("xx 10:00-11:00")

def test_load_config():
    cfg = cm.load_config(cm.Path("config.ini"))
    assert cfg.user == "stef" and cfg.daily_limit == 120
    assert cm.minutes_left(cfg.hours, at(0, 19, 50)) == 10
    assert cm.minutes_left(cfg.hours, at(5, 8, 30)) == 0   # sobota od 9:00
    assert cfg.apps["firefox"] == []
    assert cfg.blocked_sites == ["tiktok.com", "example.org"]
    text = cm.dns_config_text(cfg)
    assert "server=1.1.1.3" in text and "address=/tiktok.com/#" in text

def test_rules_only_for_child():
    r4 = cm.iptables_rules(1001)
    assert all("--uid-owner" in rule and "1001" in rule for _, _, rule in r4)
    assert any("DNAT" in rule for _, _, rule in r4)
    assert not any("DNAT" in rule for _, _, rule in cm.iptables_rules(1001, ipv6=True))

def test_tick_ends_session_after_limit(monkeypatch, tmp_path):
    monkeypatch.setattr(cm, "CONFIG", cm.Path("config.ini"))
    monkeypatch.setattr(cm, "STATE", tmp_path)
    monkeypatch.setattr(cm, "DNS_CONF", tmp_path / "dns.conf")
    monkeypatch.setattr(cm, "load_config", lambda path=None: cm.Config("stef", 120, cm.parse_schedule("codziennie 08:00-20:00"), {}, True, []))
    calls = []
    monkeypatch.setattr(cm, "_run", lambda cmd, timeout=10: calls.append(cmd) or type("R", (), {"returncode": 1, "stdout": ""})())
    monkeypatch.setattr(cm, "net", lambda up, cfg=None: None)
    monkeypatch.setattr(cm, "user_logged_in", lambda u: True)
    monkeypatch.setattr(cm, "user_active", lambda u: True)
    notes = []
    monkeypatch.setattr(cm, "notify", lambda u, t, b: notes.append(t))
    ended = []
    monkeypatch.setattr(cm, "end_session", lambda u: ended.append(u))
    now = at(0, 12, 0)
    cm.usage_file(now.date()).write_text("109")
    cm.tick(now)                       # 110 -> zostało 10 min
    assert notes == ["Zostało 10 min"] and not ended
    cm.tick(now)                       # 111, ostrzeżenie tylko raz
    assert notes == ["Zostało 10 min"]
    cm.usage_file(now.date()).write_text("119")
    cm.tick(now)                       # 120 -> koniec
    assert ended == ["stef"]
    ended.clear(); cm.usage_file(now.date()).write_text("5")
    cm.tick(at(0, 21, 0))              # poza godzinami
    assert ended == ["stef"]


# --- sterowanie z telefonu ----------------------------------------------------

@pytest.fixture
def env(monkeypatch, tmp_path):
    cfgfile = tmp_path / "config.ini"
    cfgfile.write_text(cm.Path("config.ini").read_text())
    monkeypatch.setattr(cm, "CONFIG", cfgfile)
    monkeypatch.setattr(cm, "STATE", tmp_path / "state")
    monkeypatch.setattr(cm, "DNS_CONF", tmp_path / "dns.conf")
    monkeypatch.setattr(cm, "API_CONF", tmp_path / "api.json")
    real_load = cm.load_config
    monkeypatch.setattr(cm, "load_config", lambda path=None: real_load(path or cfgfile))
    calls = {"net": [], "end": [], "acl": [], "notify": []}
    monkeypatch.setattr(cm, "_run", lambda cmd, timeout=10: type("R", (), {"returncode": 1, "stdout": ""})())
    monkeypatch.setattr(cm, "net", lambda up, cfg=None: calls["net"].append(up))
    monkeypatch.setattr(cm, "end_session", lambda u: calls["end"].append(u))
    monkeypatch.setattr(cm, "notify", lambda u, t, b: calls["notify"].append(t))
    monkeypatch.setattr(cm, "set_acl", lambda p, u, deny: calls["acl"].append((p, deny)))
    monkeypatch.setattr(cm, "app_paths", lambda name: [f"/snap/{name}"])
    monkeypatch.setattr(cm, "acl_denied", lambda p, u: False)
    monkeypatch.setattr(cm, "kill_app", lambda u, n, p: 0)
    monkeypatch.setattr(cm, "user_logged_in", lambda u: True)
    monkeypatch.setattr(cm, "user_active", lambda u: True)
    return cfgfile, calls


def test_raw_roundtrip(env):
    cfgfile, _ = env
    raw = cm.read_raw(cfgfile)
    assert raw["daily_limit"] == 120 and raw["hours"]["pn-pt"] == "08:00-20:00"
    assert raw["apps"]["steam"] == "pn-sob 15:30-16:30; nd 15:30-19:30"
    raw["daily_limit"] = 90
    raw["hours"] = {"pn-pt": "14:00-19:00", "sob": "", "nd": "10:00-12:00"}
    raw["apps"]["minecraft"] = "sob,nd 10:00-12:00"
    raw["blocked_sites"] = ["https://www.YouTube.com/watch", "tiktok.com"]
    cm.write_raw(raw, cfgfile)
    cfg = cm.load_config(cfgfile)
    assert cfg.user == "stef" and cfg.daily_limit == 90
    assert cm.minutes_left(cfg.hours, at(5, 12, 0)) == 0      # sobota pusta = bez komputera
    assert cm.minutes_left(cfg.hours, at(6, 11, 0)) == 60
    assert cfg.blocked_sites == ["youtube.com", "tiktok.com"]
    assert "minecraft" in cfg.apps


@pytest.mark.parametrize("bad", [
    {"daily_limit": -5}, {"daily_limit": "dużo"}, {"hours": {"pn-pt": "8-20"}},
    {"hours": {"xx": "08:00-20:00"}}, {"apps": {"rm -rf": "nigdy"}}, {"apps": {"steam": "kiedyś"}},
    {"blocked_sites": ["nie strona"]},
])
def test_validate_raw_rejects(bad):
    with pytest.raises(ValueError):
        cm.validate_raw({"daily_limit": 60, **bad})


def test_bonus_block_pause_in_tick(env):
    _, calls = env
    now = at(0, 12, 0)
    cm.usage_file(now.date()).parent.mkdir(parents=True, exist_ok=True)
    cm.usage_file(now.date()).write_text("119")
    cm.add_bonus(30, now.date())
    cm.tick(now)                                   # 120 z 150 – nie wylogowuje
    assert calls["end"] == []
    cm.block_until((now + cm.dt.timedelta(minutes=30)).timestamp())
    cm.tick(now)                                   # blokada od teraz – wylogowanie
    assert calls["end"] == ["stef"]
    cm.block_until(None)
    cm.set_paused(True)
    calls["end"].clear()
    cm.usage_file(now.date()).write_text("999")
    cm.tick(now)                                   # pauza: nic nie wymusza, zdejmuje blokady
    assert calls["end"] == [] and calls["net"][-1] is False
    assert all(deny is False for _, deny in calls["acl"][-2:])
    cm.set_paused(False)
    cm.tick(now)
    assert calls["net"][-1] is True and calls["end"] == ["stef"]


def test_parse_until():
    now = at(0, 20, 0)
    assert cm.parse_until("21:30", now) == now.replace(hour=21, minute=30)
    assert cm.parse_until("07:00", now).day == now.day + 1
    with pytest.raises(ValueError):
        cm.parse_until("25:00", now)


def test_handle_api(env):
    now = at(0, 15, 0)
    code, st = cm.handle_api("GET", "/status", None, now)
    assert code == 200 and st["user"] == "stef" and st["remaining"] == 120
    assert {a["name"]: a["allowed_now"] for a in st["apps"]} == {"firefox": False, "steam": False}
    code, cfg = cm.handle_api("GET", "/config", None, now)
    cfg["daily_limit"] = 60
    assert cm.handle_api("PUT", "/config", cfg, now)[1]["daily_limit"] == 60
    assert cm.handle_api("PUT", "/config", {"daily_limit": -1}, now)[0] == 400
    assert cm.handle_api("POST", "/bonus", {"minutes": 15}, now)[1]["bonus_today"] == 15
    code, st = cm.handle_api("POST", "/block", {"until": "16:00"}, now)
    assert st["block_until"] == now.replace(hour=16).timestamp()
    assert cm.handle_api("POST", "/block", {"clear": True}, now)[1]["block_until"] is None
    assert cm.handle_api("POST", "/pause", {"paused": True}, now)[1]["paused"] is True
    assert cm.handle_api("POST", "/block", {"until": "zaraz"}, now)[0] == 400
    assert cm.handle_api("GET", "/nic", None, now)[0] == 404


def test_http_server(env, monkeypatch):
    import json, threading, time, urllib.request, urllib.error, socket
    conf = cm.api_new_token()
    assert oct(cm.API_CONF.stat().st_mode & 0o777) == "0o600"
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    cm.API_CONF.write_text(json.dumps({**conf, "port": port}))
    threading.Thread(target=cm.serve, daemon=True).start()
    time.sleep(0.5)
    def req(method, path, body=None, token=conf["token"]):
        r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                   data=json.dumps(body).encode() if body is not None else None,
                                   headers={"Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(r, timeout=5) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    assert req("GET", "/status")[0] == 200
    assert req("GET", "/status", token="zly")[0] == 401
    assert req("POST", "/bonus", {"minutes": 30})[1]["bonus_today"] == 30
    for _ in range(10):
        req("GET", "/status", token="zly")
    assert req("GET", "/status")[0] == 429   # po 10 złych tokenach blokada IP


def test_find_and_clean_account(tmp_path, monkeypatch):
    home = tmp_path / "home" / "stef"
    skel = tmp_path / "skel"
    sysbin = tmp_path / "usrbin"
    for d in (home / ".config/autostart", home / ".config/systemd/user/default.target.wants",
              home / "bin", home / ".local/bin", skel, sysbin):
        d.mkdir(parents=True)
    (skel / ".bashrc").write_text("# domyslny\n")
    (skel / ".profile").write_text("# profil\n")
    (home / ".bashrc").write_text("# domyslny\nalias ls='echo zablokowane'\nexit\n")   # zmieniony
    (home / ".profile").write_text("# profil\n")                                       # taki sam
    (home / ".bash_aliases").write_text("alias sudo=false\n")                          # brak w skel
    (home / ".config/autostart/blokada.desktop").write_text("[Desktop Entry]\nExec=blok.sh\n")
    (home / ".config/systemd/user/blok.service").write_text("[Service]\n")
    (home / ".config/systemd/user/snap.firmware-updater.timer").write_text("")          # systemowy – zostaje
    (home / ".config/autostart/remmina-applet.desktop").write_text("[Desktop Entry]\nExec=ls\n")  # zwykły program
    (home / ".config/systemd/user/default.target.wants/blok.service").symlink_to(home / ".config/systemd/user/blok.service")
    (home / "bin/firefox").write_text("#!/bin/sh\necho nie\n")
    (sysbin / "sudo").write_text("")
    (home / ".local/bin/sudo").write_text("#!/bin/sh\nexit 1\n")                       # podszywa się
    (home / ".local/bin/yt-dlp").write_text("#!/usr/bin/python3\n")                    # zwykły program – zostaje
    found = cm.find_account("stef", home, skel, [str(sysbin)])
    assert sorted(found["terminal"]) == sorted([str(home / ".bashrc"), str(home / ".bash_aliases")])
    assert str(home / ".local/bin/sudo") in found["konto"]
    assert str(home / ".local/bin/yt-dlp") not in found["konto"]
    assert str(home / "bin/firefox") in found["konto"]
    assert str(home / ".config/autostart/blokada.desktop") in found["konto"]
    assert not any("snap." in f or "remmina" in f for f in found["konto"])

    # sprzątanie: tylko konto (bez skanowania systemu)
    monkeypatch.setattr(cm, "SKEL", skel)
    monkeypatch.setattr(cm, "find_old", lambda user: {"pliki": [], "linie": [], "acl": [], "crontab": [], **found})
    monkeypatch.setattr(cm.pwd, "getpwnam", lambda u: type("P", (), {"pw_dir": str(home), "pw_uid": os.getuid(),
                                                                       "pw_gid": os.getgid()})())
    monkeypatch.setattr(cm, "_run", lambda cmd, timeout=10: type("R", (), {"returncode": 0, "stdout": ""})())
    backups = tmp_path / "backups"
    real_path = cm.Path
    monkeypatch.setattr(cm, "Path", lambda *a: real_path(str(backups)) if a == ("/var/backups",) else real_path(*a))
    cm.cleanup("stef", assume_yes=True)
    assert (home / ".bashrc").read_text() == "# domyslny\n"          # przywrócony domyślny
    assert not (home / ".bash_aliases").exists()                       # brak w skel – tylko usunięty
    assert not (home / ".local/bin/sudo").exists() and (home / ".local/bin/yt-dlp").exists()
    assert not (home / ".config/autostart/blokada.desktop").exists()
    restore = next(backups.glob("child-mode-stare-*/PRZYWROC.txt")).read_text()
    assert ".bash_aliases" in restore and "blokada.desktop" in restore
