import subprocess
import sys

import pytest

from nfc_start import installer, updater


@pytest.fixture
def fake_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    share = home / ".local/share/nfc-start"
    monkeypatch.setattr(installer, "HOME", home)
    monkeypatch.setattr(installer, "SHARE", share)
    monkeypatch.setattr(installer, "BIN", home / ".local/bin/nfc-start")
    monkeypatch.setattr(installer, "UNIT_DIR", home / ".config/systemd/user")
    return home


def test_setup_user_writes_and_is_idempotent(fake_home):
    (fake_home).mkdir(parents=True)
    (fake_home / ".zshrc").write_text("# moj zsh\n")
    changed = installer.setup_user(enable=False)
    assert "nfc-start-update.timer" in changed and ".zshrc (PATH)" in changed
    timer = (fake_home / ".config/systemd/user/nfc-start-update.timer").read_text()
    assert "OnUnitActiveSec=1h" in timer
    script = fake_home / ".local/share/nautilus/scripts/Wyślij na telefon (NFC Start)"
    assert script.stat().st_mode & 0o111
    assert installer.setup_user(enable=False) == []  # druga rozmowa: nic do zmiany
    assert (fake_home / ".zshrc").read_text().count(".local/bin") == 1


def make_agent(root, version="9.9.9", broken=False):
    pkg = root / "agent" / "nfc_start"
    src = __import__("pathlib").Path(updater.__file__).parent
    import shutil
    shutil.copytree(src, pkg, ignore=shutil.ignore_patterns("__pycache__"))
    text = (pkg / "__init__.py").read_text().replace(__import__("nfc_start").__version__, version)
    (pkg / "__init__.py").write_text(text)
    if broken:
        (pkg / "server.py").write_text("raise RuntimeError('zepsute')\n")
    (root / "agent" / "packages.txt").write_text("python3\n")
    return root / "agent"


def test_smoke_test(tmp_path):
    ok, version = updater.smoke_test(make_agent(tmp_path / "a", "1.2.3"))
    assert ok and version == "1.2.3"
    ok, msg = updater.smoke_test(make_agent(tmp_path / "b", broken=True))
    assert not ok and "zepsute" in msg


def setup_update(tmp_path, monkeypatch, *, broken=False, service_ok=True):
    share = tmp_path / "share"
    repo = share / "repo"
    make_agent(repo, "2.0.0", broken=broken)
    (share / "nfc_start").mkdir(parents=True)
    (share / "nfc_start" / "__init__.py").write_text('__version__ = "1.0.0"\n')
    monkeypatch.setattr(updater, "SHARE", share)
    monkeypatch.setattr(updater, "REPO", repo)
    monkeypatch.setattr(updater, "COMMIT_FILE", share / "installed-commit")
    monkeypatch.setattr(updater, "CHECK_FILE", share / "last-check")
    (repo / ".git").mkdir()
    monkeypatch.setattr(updater, "_git", lambda *a, **k: "abc1234def" if "rev-parse" in a else "")
    monkeypatch.setattr(updater, "_service_active", lambda wait=4.0: service_ok)
    monkeypatch.setattr(updater, "missing_packages", lambda packages=None: [])
    notes = []
    monkeypatch.setattr(updater, "_notify", notes.append)
    real_run = subprocess.run
    monkeypatch.setattr(updater.subprocess, "run",
                        lambda cmd, *a, **k: real_run(cmd, *a, **k) if cmd[0] == sys.executable and "-c" in cmd
                        else subprocess.CompletedProcess(cmd, 0, "", ""))
    return share, notes


def test_update_installs_new_version(tmp_path, monkeypatch):
    share, notes = setup_update(tmp_path, monkeypatch)
    assert updater.update() == 0
    assert '"2.0.0"' in (share / "nfc_start" / "__init__.py").read_text()
    assert updater.installed_commit() == "abc1234def"
    assert notes == ["Zaktualizowano do wersji 2.0.0."]
    assert updater.update() == 0  # drugi raz: już aktualne


def test_update_rolls_back_when_service_fails(tmp_path, monkeypatch):
    share, notes = setup_update(tmp_path, monkeypatch, service_ok=False)
    assert updater.update() == 1
    assert '"1.0.0"' in (share / "nfc_start" / "__init__.py").read_text()
    assert updater.installed_commit() == ""
    assert "przywrócono" in notes[0]


def test_update_skips_broken_version(tmp_path, monkeypatch):
    share, notes = setup_update(tmp_path, monkeypatch, broken=True)
    assert updater.update() == 1
    assert '"1.0.0"' in (share / "nfc_start" / "__init__.py").read_text()
