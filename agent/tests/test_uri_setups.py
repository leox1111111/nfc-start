import pytest

from nfc_start.netinfo import pairing_uri, parse_pairing_uri
from nfc_start.session import is_graphical, parse_properties
from nfc_start.setups import SetupError, SetupStore, validate_setup, validate_setups
from nfc_start.uri import build_run_uri, parse_run_uri


@pytest.mark.parametrize("uri,expected", [
    ("nfcstart://run/abc-123", "abc-123"),
    ("NFCSTART://RUN/abc_1", "abc_1"),
    ("nfcstart://run/abc/", "abc"),
    ("  nfcstart://run/x  ", "x"),
    ("nfcstart://run/", None),
    ("nfcstart://run/../etc", None),
    ("nfcstart://run/a b", None),
    ("nfcstart://pair/abc", None),
    ("https://run/abc", None),
    ("nfcstart://run/" + "a" * 65, None),
    ("", None),
])
def test_parse_run_uri(uri, expected):
    assert parse_run_uri(uri) == expected


def test_build_run_uri_roundtrip():
    assert parse_run_uri(build_run_uri("praca-1")) == "praca-1"
    with pytest.raises(ValueError):
        build_run_uri("zły/id")


def good_setup(**kw):
    data = {
        "id": "praca",
        "name": " Praca ",
        "steps": [
            {"app_id": "firefox_firefox.desktop", "app_name": "Firefox", "arg": "https://example.com", "delay": 2},
            {"app_id": "code.desktop"},
        ],
    }
    data.update(kw)
    return data


def test_validate_setup_normalizes():
    s = validate_setup(good_setup())
    assert s["name"] == "Praca"
    assert s["steps"][1] == {"kind": "app", "app_id": "code.desktop", "app_name": "", "arg": "", "delay": 0.0,
                             "shuffle": False}


@pytest.mark.parametrize("bad", [
    {"id": "a/b"},
    {"name": ""},
    {"steps": "x"},
    {"steps": [{"app_id": "rm -rf /"}]},
    {"steps": [{"app_id": "../../x.desktop"}]},
    {"steps": [{"app_id": "a.desktop", "delay": -1}]},
    {"steps": [{"app_id": "a.desktop", "delay": 9999}]},
    {"steps": [{"app_id": "a.desktop", "delay": True}]},
    {"steps": [{"app_id": "a.desktop", "arg": "a\x00b"}]},
    {"steps": [{"kind": "volume", "arg": "1\n2"}]},
    {"steps": [{"app_id": "a.desktop", "arg": "\n".join(["x"] * 21)}]},
])
def test_validate_setup_rejects(bad):
    with pytest.raises(SetupError):
        validate_setup(good_setup(**bad))


def test_validate_setups_duplicates():
    with pytest.raises(SetupError):
        validate_setups([good_setup(), good_setup()])
    assert len(validate_setups({"setups": [good_setup()]})) == 1


def test_store_roundtrip(tmp_path):
    store = SetupStore(tmp_path / "setups.json")
    assert store.load()["setups"] == []
    store.upsert(validate_setup(good_setup()))
    store.upsert(validate_setup(good_setup(name="Nowa nazwa")))
    assert len(store.load()["setups"]) == 1
    assert store.get("praca")["name"] == "Nowa nazwa"
    assert store.get("brak") is None


def test_pairing_uri_roundtrip():
    uri = pairing_uri("192.168.1.10", 8765, "tok_en-1", "laptop", "aa:bb:cc:dd:ee:ff")
    assert parse_pairing_uri(uri) == {
        "host": "192.168.1.10", "port": 8765, "token": "tok_en-1",
        "name": "laptop", "mac": "aa:bb:cc:dd:ee:ff",
    }
    assert parse_pairing_uri("nfcstart://run/x") is None


def test_session_properties():
    props = parse_properties("Type=wayland\nState=active\nRemote=no\n")
    assert is_graphical(props)
    assert not is_graphical(parse_properties("Type=tty\nState=active\nRemote=no"))
    assert not is_graphical(parse_properties("Type=x11\nState=closing\nRemote=no"))
