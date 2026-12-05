from pathlib import Path

from nfc_start.desktop import desktop_id, list_apps, parse_desktop_file


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


FIREFOX = """[Desktop Entry]
Type=Application
Name=Firefox Web Browser
Name[pl]=Przeglądarka Firefox
Exec=firefox %u
Icon=firefox

[Desktop Action new-window]
Name=New Window
Exec=firefox --new-window %u
"""


def test_parse_localized_name_and_arg(tmp_path):
    f = write(tmp_path / "firefox.desktop", FIREFOX)
    app = parse_desktop_file(f, "firefox.desktop", langs=["pl_PL", "pl"])
    assert app is not None
    assert app.name == "Przeglądarka Firefox"
    assert app.icon == "firefox"
    assert app.accepts_arg is True


def test_parse_falls_back_to_default_name(tmp_path):
    f = write(tmp_path / "firefox.desktop", FIREFOX)
    app = parse_desktop_file(f, "firefox.desktop", langs=["de_DE", "de"])
    assert app.name == "Firefox Web Browser"


def test_hidden_entries_are_skipped(tmp_path):
    nodisplay = write(tmp_path / "a.desktop", "[Desktop Entry]\nType=Application\nName=A\nExec=a\nNoDisplay=true\n")
    hidden = write(tmp_path / "b.desktop", "[Desktop Entry]\nType=Application\nName=B\nExec=b\nHidden=true\n")
    link = write(tmp_path / "c.desktop", "[Desktop Entry]\nType=Link\nName=C\nURL=https://x\n")
    noexec = write(tmp_path / "d.desktop", "[Desktop Entry]\nType=Application\nName=D\n")
    for f in (nodisplay, hidden, link, noexec):
        assert parse_desktop_file(f, f.name, langs=[]) is None


def test_broken_file_is_ignored(tmp_path):
    f = write(tmp_path / "bad.desktop", "to nie jest plik ini\n[[[")
    assert parse_desktop_file(f, "bad.desktop", langs=[]) is None


def test_no_arg_codes(tmp_path):
    f = write(tmp_path / "term.desktop", "[Desktop Entry]\nType=Application\nName=Terminal\nExec=gnome-terminal\n")
    assert parse_desktop_file(f, "term.desktop", langs=[]).accepts_arg is False


def test_desktop_id_from_subdirectory(tmp_path):
    base = tmp_path / "applications"
    f = base / "kde" / "konsole.desktop"
    assert desktop_id(base, f) == "kde-konsole.desktop"


def test_list_apps_user_dir_overrides_system_and_sorts(tmp_path):
    user = tmp_path / "user"
    system = tmp_path / "system"
    write(system / "code.desktop", "[Desktop Entry]\nType=Application\nName=VS Code\nExec=code %F\n")
    write(user / "code.desktop", "[Desktop Entry]\nType=Application\nName=Code (moja)\nExec=code\n")
    write(system / "discord.desktop", "[Desktop Entry]\nType=Application\nName=Discord\nExec=discord\n")
    write(user / "hidden.desktop", "[Desktop Entry]\nType=Application\nName=X\nExec=x\nNoDisplay=true\n")
    apps = list_apps([user, system, tmp_path / "missing"], langs=[])
    assert [a.id for a in apps] == ["code.desktop", "discord.desktop"]
    assert apps[0].name == "Code (moja)"
    assert apps[0].to_json() == {"id": "code.desktop", "name": "Code (moja)", "icon": "", "accepts_arg": False}
