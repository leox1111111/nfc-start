#!/usr/bin/env python3
"""Tryb dziecka dla Ubuntu: limit czasu, godziny, aplikacje i strony dla jednego konta.

Działa jako root (timer systemd co minutę), więc dziecko nie może go wyłączyć.
Konfiguracja: /etc/child-mode/config.ini  ->  po zmianie: sudo child-mode apply
"""

from __future__ import annotations

import configparser
import datetime as dt
import json
import os
import pwd
import re
import shutil
import signal
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

VERSION = "2.0"
CONFIG = Path("/etc/child-mode/config.ini")
STATE = Path("/var/lib/child-mode")
DNS_CONF = Path("/etc/child-mode/dnsmasq.conf")
DNS_ADDR = "127.0.0.77"
TAG = "child-mode"
WARN_AT = (10, 5, 1)  # minuty przed końcem

DAYS = {"pn": 0, "wt": 1, "sr": 2, "śr": 2, "cz": 3, "czw": 3, "pt": 4,
        "so": 5, "sob": 5, "nd": 6, "nie": 6, "ndz": 6}
DAY_NAMES = ["pn", "wt", "śr", "czw", "pt", "sob", "nd"]


# --- harmonogramy ---------------------------------------------------------------

@dataclass(frozen=True)
class Window:
    days: frozenset[int]
    start: int  # minuty od północy
    end: int


def _parse_days(text: str) -> set[int]:
    text = text.strip().lower()
    if text in ("codziennie", "*", "wszystkie"):
        return set(range(7))
    out: set[int] = set()
    for part in text.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            if a not in DAYS or b not in DAYS:
                raise ValueError(f"nieznany dzień: {part}")
            i, j = DAYS[a], DAYS[b]
            k = i
            while True:
                out.add(k)
                if k == j:
                    break
                k = (k + 1) % 7
        elif part in DAYS:
            out.add(DAYS[part])
        else:
            raise ValueError(f"nieznany dzień: {part}")
    return out


def _parse_time(text: str) -> int:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", text.strip())
    if not m or int(m.group(1)) > 24 or int(m.group(2)) > 59:
        raise ValueError(f"zła godzina: {text}")
    return int(m.group(1)) * 60 + int(m.group(2))


def parse_schedule(text: str) -> list[Window] | None:
    """"zawsze" -> None (bez ograniczeń), "nigdy" -> [] , "pn-pt 15:00-17:00; nd 10:00-12:00"."""
    text = text.strip().lower()
    if text in ("zawsze", "tak", ""):
        return None
    if text in ("nigdy", "nie", "blokada"):
        return []
    windows = []
    for chunk in text.split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        m = re.fullmatch(r"(?:(\S+)\s+)?(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})", chunk)
        if not m:
            raise ValueError(f"nie rozumiem: '{chunk}' (wzór: pn-pt 15:00-17:00)")
        days = _parse_days(m.group(1)) if m.group(1) else set(range(7))
        windows.append(Window(frozenset(days), _parse_time(m.group(2)), _parse_time(m.group(3))))
    return windows


def minutes_left(windows: list[Window] | None, now: dt.datetime) -> int | None:
    """None = bez ograniczeń; 0 = teraz zabronione; n = ile minut do końca bieżącego okna."""
    if windows is None:
        return None
    minute = now.hour * 60 + now.minute
    best = 0
    for w in windows:
        if now.weekday() in w.days and w.start <= minute < w.end:
            best = max(best, w.end - minute)
    return best


# --- konfiguracja ---------------------------------------------------------------

@dataclass
class Config:
    user: str
    daily_limit: int                  # minuty, 0 = bez limitu
    hours: list[Window] | None        # kiedy wolno korzystać z komputera
    apps: dict[str, list[Window] | None]
    family_filter: bool
    blocked_sites: list[str]


def load_config(path: Path | None = None) -> Config:
    path = path or CONFIG
    cp = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#",))
    cp.optionxform = str
    if not cp.read(path, encoding="utf-8"):
        raise FileNotFoundError(path)
    user = cp.get("konto", "uzytkownik").strip()
    t = cp["czas"] if cp.has_section("czas") else {}
    limit = int(str(t.get("limit_dzienny", "0")).strip() or 0)
    day_keys = [k for k in t.keys() if k != "limit_dzienny"]
    hours_text = "; ".join(f"{k} {t[k].strip()}" for k in day_keys if t[k].strip())
    # Brak wpisów dni = bez ograniczeń godzinowych; wpis z pustą wartością = ten dzień bez komputera.
    hours = (parse_schedule(hours_text) if hours_text else []) if day_keys else None
    apps = {}
    if cp.has_section("aplikacje"):
        for name, rule in cp["aplikacje"].items():
            apps[name.strip().lower()] = parse_schedule(rule)
    s = cp["strony"] if cp.has_section("strony") else {}
    family = str(s.get("filtr_rodzinny", "nie")).strip().lower() in ("tak", "yes", "1", "true")
    sites = [x.strip().lower().removeprefix("www.") for x in re.split(r"[,\s]+", s.get("zablokowane", "")) if x.strip()]
    return Config(user, limit, hours, apps, family, sites)


# --- ustawienia w postaci dla aplikacji na telefonie -------------------------------

TIME_RANGE = re.compile(r"^\d{1,2}:\d{2}-\d{1,2}:\d{2}$")
SITE_RE = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+$")
APP_RE = re.compile(r"^[a-z0-9][a-z0-9._+-]{0,40}$")


def read_raw(path: Path | None = None) -> dict:
    path = path or CONFIG
    cp = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#",))
    cp.optionxform = str
    if not cp.read(path, encoding="utf-8"):
        raise FileNotFoundError(path)
    t = cp["czas"] if cp.has_section("czas") else {}
    cfg = load_config(path)
    return {
        "user": cfg.user,
        "daily_limit": cfg.daily_limit,
        "hours": {k: t[k].strip() for k in t.keys() if k != "limit_dzienny"},
        "apps": dict(cp["aplikacje"].items()) if cp.has_section("aplikacje") else {},
        "family_filter": cfg.family_filter,
        "blocked_sites": cfg.blocked_sites,
    }


def validate_raw(raw: dict) -> dict:
    """Sprawdza ustawienia z telefonu. Rzuca ValueError z opisem po polsku."""
    if not isinstance(raw, dict):
        raise ValueError("oczekiwano obiektu")
    limit = raw.get("daily_limit", 0)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 0 <= limit <= 1440:
        raise ValueError("limit dzienny: 0–1440 minut")
    hours = raw.get("hours") or {}
    if not isinstance(hours, dict) or len(hours) > 7:
        raise ValueError("godziny: oczekiwano listy dni")
    clean_hours = {}
    for days, rng in hours.items():
        days = str(days).strip().lower()
        _parse_days(days)
        rng = str(rng).strip()
        if rng:
            for part in rng.split(";"):
                if not TIME_RANGE.match(part.strip()):
                    raise ValueError(f"godziny {days}: wzór 08:00-20:00")
            parse_schedule(f"{days} {rng}")
        clean_hours[days] = rng
    apps = raw.get("apps") or {}
    if not isinstance(apps, dict) or len(apps) > 30:
        raise ValueError("aplikacje: maks. 30")
    clean_apps = {}
    for name, rule in apps.items():
        name = str(name).strip().lower()
        if not APP_RE.match(name):
            raise ValueError(f"zła nazwa aplikacji: {name}")
        rule = str(rule).strip()
        parse_schedule(rule)
        clean_apps[name] = rule or "zawsze"
    sites = raw.get("blocked_sites") or []
    if not isinstance(sites, list) or len(sites) > 200:
        raise ValueError("strony: maks. 200")
    clean_sites = []
    for site in sites:
        site = str(site).strip().lower().removeprefix("https://").removeprefix("http://")
        site = site.split("/")[0].removeprefix("www.")
        if not SITE_RE.match(site):
            raise ValueError(f"zła strona: {site}")
        if site not in clean_sites:
            clean_sites.append(site)
    return {"daily_limit": limit, "hours": clean_hours, "apps": clean_apps,
            "family_filter": bool(raw.get("family_filter", True)), "blocked_sites": clean_sites}


def write_raw(raw: dict, path: Path | None = None) -> None:
    """Zapisuje ustawienia (konto zostaje to samo, co w pliku)."""
    path = path or CONFIG
    user = load_config(path).user
    v = validate_raw(raw)
    lines = [
        "# Tryb dziecka – ustawienia. Po zmianie ręcznej: sudo child-mode apply",
        "# Zapisane także z aplikacji NFC Start (zakładka Dziecko).",
        "", "[konto]", f"uzytkownik = {user}", "", "[czas]",
        "# minuty na dzień, 0 = bez limitu", f"limit_dzienny = {v['daily_limit']}",
        "# dni = godziny; pusta wartość = ten dzień bez komputera; brak wpisów = bez ograniczeń",
    ]
    lines += [f"{d} = {r}" for d, r in v["hours"].items()]
    lines += ["", "[aplikacje]", "# nazwa = zawsze | nigdy | dni i godziny"]
    lines += [f"{n} = {r}" for n, r in v["apps"].items()]
    lines += ["", "[strony]", f"filtr_rodzinny = {'tak' if v['family_filter'] else 'nie'}",
              f"zablokowane = {', '.join(v['blocked_sites'])}", ""]
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n".join(lines), encoding="utf-8")
    os.chmod(tmp, 0o644)
    load_config(tmp)  # ostatnia kontrola przed podmianą
    tmp.replace(path)


# --- sterowanie z telefonu: pauza, blokada do godziny, dodatkowe minuty ----------------

def control_path() -> Path:
    return STATE / "control.json"


def load_control() -> dict:
    try:
        data = json.loads(control_path().read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_control(data: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    tmp = control_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    tmp.replace(control_path())


def bonus_today(ctl: dict, day: dt.date) -> int:
    return int((ctl.get("bonus") or {}).get(day.isoformat(), 0))


def add_bonus(minutes: int, day: dt.date | None = None) -> int:
    day = day or dt.date.today()
    ctl = load_control()
    bonus = {k: v for k, v in (ctl.get("bonus") or {}).items() if k >= (day - dt.timedelta(days=7)).isoformat()}
    bonus[day.isoformat()] = max(-1440, min(1440, int(bonus.get(day.isoformat(), 0)) + int(minutes)))
    ctl["bonus"] = bonus
    save_control(ctl)
    return bonus[day.isoformat()]


def block_until(ts: float | None) -> None:
    ctl = load_control()
    if ts is None:
        ctl.pop("block_until", None)
    else:
        ctl["block_until"] = float(ts)
    save_control(ctl)


def set_paused(paused: bool) -> None:
    ctl = load_control()
    ctl["paused"] = bool(paused)
    save_control(ctl)


def parse_until(text: str, now: dt.datetime) -> dt.datetime:
    """"21:30" -> dziś 21:30 (albo jutro, jeśli ta godzina już minęła)."""
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", text.strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ValueError("godzina w formacie 21:30")
    t = now.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
    return t if t > now else t + dt.timedelta(days=1)


# --- konto i sesje ---------------------------------------------------------------

def _run(cmd: list[str], timeout: float = 10) -> subprocess.CompletedProcess:
    """Bez wyjątków: brak programu albo przekroczony czas = kod błędu."""
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return subprocess.CompletedProcess(cmd, 127, "", str(exc))


def user_active(user: str) -> bool:
    """Czy dziecko siedzi teraz przy komputerze (sesja na pierwszym planie, nie zablokowana)."""
    out = _run(["loginctl", "show-user", user, "-p", "State", "-p", "Sessions"]).stdout
    props = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    if props.get("State") != "active":
        return False
    for sid in props.get("Sessions", "").split():
        s = _run(["loginctl", "show-session", sid, "-p", "Active", "-p", "LockedHint"]).stdout
        sp = dict(line.split("=", 1) for line in s.splitlines() if "=" in line)
        if sp.get("Active") == "yes" and sp.get("LockedHint") != "yes":
            return True
    return False


def user_logged_in(user: str) -> bool:
    out = _run(["loginctl", "show-user", user, "-p", "State", "--value"]).stdout.strip()
    return out in ("active", "online")


def notify(user: str, title: str, body: str) -> None:
    """Powiadomienie na ekranie dziecka (wymaga demona powiadomień: GNOME, mako, dunst...)."""
    try:
        uid = pwd.getpwnam(user).pw_uid
    except KeyError:
        return
    bus = f"/run/user/{uid}/bus"
    if not os.path.exists(bus) or not shutil.which("notify-send"):
        return
    _run(["runuser", "-u", user, "--", "env", f"DBUS_SESSION_BUS_ADDRESS=unix:path={bus}",
          "notify-send", "-u", "critical", "-a", "Tryb dziecka", title, body])


def end_session(user: str) -> None:
    _run(["loginctl", "terminate-user", user])


# --- licznik czasu ------------------------------------------------------------------

def usage_file(day: dt.date) -> Path:
    return STATE / f"usage-{day.isoformat()}"


def read_usage(day: dt.date) -> int:
    try:
        return int(usage_file(day).read_text().strip() or 0)
    except (OSError, ValueError):
        return 0


def add_usage(day: dt.date, minutes: int = 1) -> int:
    total = read_usage(day) + minutes
    STATE.mkdir(parents=True, exist_ok=True)
    usage_file(day).write_text(str(total))
    os.chmod(usage_file(day), 0o644)
    return total


def cleanup_usage(keep_days: int = 31) -> None:
    cutoff = dt.date.today() - dt.timedelta(days=keep_days)
    for f in STATE.glob("usage-*"):
        try:
            if dt.date.fromisoformat(f.name[6:]) < cutoff:
                f.unlink()
        except ValueError:
            pass


def warned(key: str) -> bool:
    return (STATE / f"warned-{key}").exists()


def mark_warned(key: str) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    (STATE / f"warned-{key}").touch()


def clear_old_warnings(today: dt.date) -> None:
    for f in STATE.glob("warned-*"):
        if today.isoformat() not in f.name:
            f.unlink(missing_ok=True)


# --- aplikacje ------------------------------------------------------------------------

def app_paths(name: str) -> list[str]:
    """Gdzie leży aplikacja: snap, flatpak, zwykły program. Blokujemy katalog/plik przez ACL."""
    paths = []
    if Path(f"/snap/{name}").is_dir():
        paths.append(f"/snap/{name}")
    for root in ("/var/lib/flatpak/app",):
        if Path(root).is_dir():
            paths += [str(p) for p in Path(root).iterdir() if name in p.name.lower()]
    for cand in (shutil.which(name), f"/usr/games/{name}", f"/usr/bin/{name}"):
        if cand and os.path.exists(cand) and not os.path.realpath(cand).startswith("/snap/") \
                and os.path.realpath(cand) != "/usr/bin/snap":
            paths.append(os.path.realpath(cand))
    if name == "steam":
        paths += [p for p in ("/usr/lib/steam", "/usr/games/steam") if os.path.exists(p)]
    return sorted(set(paths))


def acl_denied(path: str, user: str) -> bool:
    out = _run(["getfacl", "-cp", path]).stdout
    return f"user:{user}:---" in out


def set_acl(path: str, user: str, deny: bool) -> None:
    if deny:
        _run(["setfacl", "-m", f"u:{user}:---", path])
    else:
        _run(["setfacl", "-x", f"u:{user}", path])


def kill_app(user: str, name: str, paths: list[str]) -> int:
    """Zamyka procesy aplikacji należące do dziecka (także pobrane do katalogu domowego, np. Steam)."""
    try:
        uid = pwd.getpwnam(user).pw_uid
    except KeyError:
        return 0
    killed = 0
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            if proc.stat().st_uid != uid:
                continue
            exe = os.path.realpath(proc / "exe")
            cmd = (proc / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").lower()
        except OSError:
            continue
        hit = any(exe.startswith(p) for p in paths) or os.path.basename(exe).lower().startswith(name) \
            or f"/{name}" in cmd.split(" ")[0] or (name == "steam" and "steam" in exe.lower())
        if hit:
            try:
                os.kill(int(proc.name), signal.SIGTERM)
                killed += 1
            except OSError:
                pass
    return killed


# --- strony (DNS tylko dla konta dziecka) ---------------------------------------------

def dns_config_text(cfg: Config) -> str:
    upstream = ["1.1.1.3", "1.0.0.3"] if cfg.family_filter else ["1.1.1.1", "9.9.9.9"]
    lines = [
        "# Wygenerowane przez child-mode – edytuj /etc/child-mode/config.ini",
        f"listen-address={DNS_ADDR}", "bind-interfaces", "port=53", "no-resolv", "no-hosts",
        "cache-size=1000",
    ]
    lines += [f"server={u}" for u in upstream]
    for site in cfg.blocked_sites:
        lines.append(f"address=/{site}/#")
    return "\n".join(lines) + "\n"


def iptables_rules(uid: int, ipv6: bool = False) -> list[tuple[str, str, list[str]]]:
    """(tabela, łańcuch, reguła). Dotyczą tylko procesów konta dziecka (--uid-owner)."""
    c = ["-m", "comment", "--comment", TAG]
    own = ["-m", "owner", "--uid-owner", str(uid)]
    rules = []
    for proto in ("udp", "tcp"):
        if ipv6:
            # IPv6: zewnętrzny DNS zablokowany, system wróci do IPv4 (przekierowanego niżej)
            rules.append(("filter", "OUTPUT", [*own, "-p", proto, "--dport", "53", "!", "-d", "::1",
                                               "-j", "REJECT", *c]))
        else:
            rules.append(("nat", "OUTPUT", [*own, "-p", proto, "--dport", "53",
                                            "-j", "DNAT", "--to-destination", f"{DNS_ADDR}:53", *c]))
    # DNS-over-TLS omijałby filtr
    rules.append(("filter", "OUTPUT", [*own, "-p", "tcp", "--dport", "853", "-j", "REJECT", *c]))
    return rules


def net(up: bool, cfg: Config | None = None) -> None:
    cfg = cfg or load_config()
    uid = pwd.getpwnam(cfg.user).pw_uid
    for ipt, v6 in (("iptables", False), ("ip6tables", True)):
        if not shutil.which(ipt):
            continue
        for table, chain, rule in iptables_rules(uid, v6):
            while _run([ipt, "-w", "-t", table, "-D", chain, *rule]).returncode == 0:
                pass  # usuń wszystkie stare kopie reguły
            if up:
                _run([ipt, "-w", "-t", table, "-A", chain, *rule])


# --- jeden krok (co minutę) -------------------------------------------------------------

def tick(now: dt.datetime | None = None) -> None:
    now = now or dt.datetime.now()
    cfg = load_config()
    today = now.date()
    STATE.mkdir(parents=True, exist_ok=True)
    clear_old_warnings(today)
    ctl = load_control()

    # Pauza z telefonu: wszystkie blokady zdjęte, nic nie jest liczone ani wymuszane.
    if ctl.get("paused"):
        if not ctl.get("pause_applied"):
            for name in cfg.apps:
                for p in app_paths(name):
                    set_acl(p, cfg.user, deny=False)
            net(False, cfg)
            ctl["pause_applied"] = True
            save_control(ctl)
        return
    if ctl.get("pause_applied"):
        ctl["pause_applied"] = False
        save_control(ctl)
        net(True, cfg)

    # Strony: odśwież konfigurację DNS, gdy zmieniła się lista.
    text = dns_config_text(cfg)
    if not DNS_CONF.exists() or DNS_CONF.read_text() != text:
        DNS_CONF.write_text(text)
        _run(["systemctl", "restart", "child-mode-dns.service"])
        net(True, cfg)

    # Aplikacje: blokada ACL poza dozwolonymi godzinami + zamknięcie działających.
    for name, windows in cfg.apps.items():
        left = minutes_left(windows, now)
        allowed = left is None or left > 0
        paths = app_paths(name)
        for p in paths:
            if acl_denied(p, cfg.user) == allowed:
                set_acl(p, cfg.user, deny=not allowed)
        if not allowed:
            if kill_app(cfg.user, name, paths):
                notify(cfg.user, f"{name}: koniec czasu", "Ta aplikacja jest teraz niedostępna.")
        elif left is not None and left in WARN_AT and not warned(f"{today}-{name}-{left}"):
            mark_warned(f"{today}-{name}-{left}")
            notify(cfg.user, f"{name} zamknie się za {left} min", "Zapisz, co robisz.")

    if not user_logged_in(cfg.user):
        return

    active = user_active(cfg.user)
    used = add_usage(today) if active else read_usage(today)
    blocked = float(ctl.get("block_until") or 0) > now.timestamp()
    left_hours = 0 if blocked else minutes_left(cfg.hours, now)
    limit = cfg.daily_limit + bonus_today(ctl, today) if cfg.daily_limit > 0 else 0
    left_limit = None if cfg.daily_limit <= 0 else max(limit - used, 0)
    candidates = [x for x in (left_hours, left_limit) if x is not None]
    if not candidates:
        return
    left = min(candidates)
    if left <= 0:
        if blocked:
            until = dt.datetime.fromtimestamp(float(ctl["block_until"])).strftime("%H:%M")
            why = f"Komputer jest zablokowany do {until}."
        elif left_limit == 0:
            why = "Skończył się dzisiejszy limit."
        else:
            why = "To nie są godziny korzystania z komputera."
        notify(cfg.user, "Koniec czasu przy komputerze", why)
        end_session(cfg.user)
    elif left in WARN_AT and active and not warned(f"{today}-session-{left}"):
        mark_warned(f"{today}-session-{left}")
        notify(cfg.user, f"Zostało {left} min", "Potem nastąpi wylogowanie. Zapisz, co robisz.")


# --- raport -----------------------------------------------------------------------------

def describe(windows: list[Window] | None) -> str:
    if windows is None:
        return "zawsze"
    if not windows:
        return "zablokowana"
    parts = []
    for w in windows:
        days = ",".join(DAY_NAMES[d] for d in sorted(w.days))
        parts.append(f"{days} {w.start // 60:02d}:{w.start % 60:02d}-{w.end // 60:02d}:{w.end % 60:02d}")
    return "; ".join(parts)


def status(now: dt.datetime | None = None) -> str:
    now = now or dt.datetime.now()
    cfg = load_config()
    used = read_usage(now.date())
    lines = [f"Konto: {cfg.user}", f"Dziś przy komputerze: {used} min"]
    if cfg.daily_limit:
        lines.append(f"Limit dzienny: {cfg.daily_limit} min, zostało: {max(cfg.daily_limit - used, 0)} min")
    lines.append(f"Godziny: {describe(cfg.hours)}")
    for name, w in cfg.apps.items():
        left = minutes_left(w, now)
        state = "dostępna" if left is None or left > 0 else "zablokowana teraz"
        lines.append(f"  {name}: {describe(w)}  ->  {state}  ({', '.join(app_paths(name)) or 'nie znaleziono'})")
    lines.append(f"Filtr rodzinny stron: {'tak' if cfg.family_filter else 'nie'}")
    lines.append(f"Zablokowane strony: {', '.join(cfg.blocked_sites) or '-'}")
    week = [read_usage(now.date() - dt.timedelta(days=i)) for i in range(6, -1, -1)]
    lines.append("Ostatnie 7 dni (min): " + " ".join(str(x) for x in week))
    return "\n".join(lines)


def status_dict(now: dt.datetime | None = None) -> dict:
    """Stan dla aplikacji na telefonie."""
    now = now or dt.datetime.now()
    cfg = load_config()
    ctl = load_control()
    today = now.date()
    used = read_usage(today)
    bonus = bonus_today(ctl, today)
    limit = cfg.daily_limit + bonus if cfg.daily_limit > 0 else 0
    until = float(ctl.get("block_until") or 0)
    left_hours = minutes_left(cfg.hours, now)
    apps = []
    for name, w in cfg.apps.items():
        left = minutes_left(w, now)
        apps.append({"name": name, "rule": describe(w), "allowed_now": left is None or left > 0,
                     "found": bool(app_paths(name))})
    return {
        "version": VERSION,
        "user": cfg.user,
        "logged_in": user_logged_in(cfg.user),
        "active": user_active(cfg.user),
        "used_today": used,
        "daily_limit": cfg.daily_limit,
        "bonus_today": bonus,
        "remaining": None if cfg.daily_limit <= 0 else max(limit - used, 0),
        "in_hours": left_hours is None or left_hours > 0,
        "paused": bool(ctl.get("paused")),
        "block_until": until if until > now.timestamp() else None,
        "apps": apps,
        "week": [read_usage(today - dt.timedelta(days=i)) for i in range(6, -1, -1)],
    }


# --- serwer dla aplikacji NFC Start (zakładka Dziecko) ------------------------------------

API_CONF = Path("/etc/child-mode/api.json")
API_PORT = 8766


def api_config() -> dict:
    try:
        return json.loads(API_CONF.read_text())
    except (OSError, ValueError):
        return {}


def api_new_token() -> dict:
    import secrets

    conf = {"token": secrets.token_urlsafe(32), "port": api_config().get("port", API_PORT)}
    API_CONF.parent.mkdir(parents=True, exist_ok=True)
    tmp = API_CONF.with_suffix(".tmp")
    tmp.write_text(json.dumps(conf))
    os.chmod(tmp, 0o600)  # tylko root – konto dziecka nie odczyta tokenu
    tmp.replace(API_CONF)
    return conf


def is_local(ip: str) -> bool:
    import ipaddress

    try:
        a = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return False
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped:
        a = a.ipv4_mapped
    return a.is_private or a.is_loopback or a.is_link_local


def handle_api(method: str, path: str, body: dict | None, now: dt.datetime | None = None) -> tuple[int, dict]:
    """Logika serwera bez warstwy HTTP (łatwa do testów). Zwraca (kod, odpowiedź)."""
    now = now or dt.datetime.now()
    try:
        if method == "GET" and path == "/status":
            return 200, status_dict(now)
        if method == "GET" and path == "/config":
            return 200, read_raw()
        if method == "PUT" and path == "/config":
            write_raw(body or {})
            apply_now()
            return 200, read_raw()
        if method == "POST" and path == "/bonus":
            total = add_bonus(int((body or {}).get("minutes", 0)), now.date())
            tick(now)
            return 200, {"bonus_today": total}
        if method == "POST" and path == "/block":
            b = body or {}
            if b.get("clear"):
                block_until(None)
            elif b.get("minutes"):
                block_until((now + dt.timedelta(minutes=max(1, min(int(b["minutes"]), 1440)))).timestamp())
            else:
                block_until(parse_until(str(b.get("until", "")), now).timestamp())
            tick(now)
            return 200, status_dict(now)
        if method == "POST" and path == "/pause":
            set_paused(bool((body or {}).get("paused")))
            tick(now)
            return 200, status_dict(now)
        if method == "POST" and path == "/logout":
            cfg = load_config()
            notify(cfg.user, "Wylogowanie", "Rodzic zakończył sesję.")
            end_session(cfg.user)
            return 200, {"ok": True}
    except (ValueError, KeyError, configparser.Error) as exc:
        return 400, {"error": str(exc)}
    return 404, {"error": "nie ma takiego adresu"}


def apply_now() -> None:
    cfg = load_config()
    DNS_CONF.write_text(dns_config_text(cfg))
    _run(["systemctl", "restart", "child-mode-dns.service"])
    if not load_control().get("paused"):
        net(True, cfg)
    tick()


def serve() -> None:
    import hmac
    import threading
    import time
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    lock = threading.Lock()
    fails: dict[str, list[float]] = {}

    class Handler(BaseHTTPRequestHandler):
        server_version = "child-mode"

        def _send(self, code: int, data: dict) -> None:
            raw = json.dumps(data, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _handle(self, method: str) -> None:
            ip = self.client_address[0]
            if not is_local(ip):
                return self._send(403, {"error": "tylko sieć lokalna"})
            now = time.time()
            recent = [t for t in fails.get(ip, []) if now - t < 600]
            if len(recent) >= 10:
                return self._send(429, {"error": "za dużo prób"})
            token = api_config().get("token", "")
            given = self.headers.get("Authorization", "").removeprefix("Bearer ")
            if not token or not hmac.compare_digest(given.encode(), token.encode()):
                fails[ip] = recent + [now]
                return self._send(401, {"error": "brak autoryzacji"})
            body = None
            length = int(self.headers.get("Content-Length") or 0)
            if length:
                if length > 64 * 1024:
                    return self._send(413, {"error": "za duże"})
                try:
                    body = json.loads(self.rfile.read(length))
                except ValueError:
                    return self._send(400, {"error": "zły JSON"})
            with lock:  # jedna zmiana naraz
                code, data = handle_api(method, self.path.split("?")[0], body)
            self._send(code, data)

        def do_GET(self):  # noqa: N802
            self._handle("GET")

        def do_PUT(self):  # noqa: N802
            self._handle("PUT")

        def do_POST(self):  # noqa: N802
            self._handle("POST")

        def log_message(self, *args):
            pass

    if not api_config().get("token"):
        api_new_token()
    port = int(api_config().get("port", API_PORT))
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


def local_ip() -> str:
    import socket

    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def pair(new_token: bool = False) -> str:
    """Kod do zeskanowania w aplikacji NFC Start (zakładka Dziecko)."""
    import socket
    from urllib.parse import urlencode

    conf = api_new_token() if new_token or not api_config().get("token") else api_config()
    uri = "nfcstart://child?" + urlencode({
        "h": local_ip(), "p": conf.get("port", API_PORT), "t": conf["token"],
        "n": socket.gethostname(), "u": load_config().user,
    })
    if shutil.which("qrencode"):
        subprocess.run(["qrencode", "-t", "ANSIUTF8", uri], check=False)
    return uri


# --- sprzątanie starych skryptów ------------------------------------------------------------

SCAN_DIRS = ["/etc/cron.d", "/etc/cron.daily", "/etc/cron.hourly", "/etc/systemd/system",
             "/usr/local/bin", "/usr/local/sbin", "/etc/profile.d", "/etc/sudoers.d"]
OWN_MARK = "child-mode"


SKEL = Path("/etc/skel")
SHELL_FILES = [".bashrc", ".profile", ".bash_profile", ".bash_login", ".bash_aliases", ".bash_logout",
               ".zshrc", ".zprofile", ".zshenv", ".inputrc", ".config/fish/config.fish"]
SYSTEM_BIN = ["/usr/bin", "/bin", "/usr/sbin", "/sbin", "/usr/games", "/snap/bin", "/usr/local/bin"]


def find_account(user: str, home: Path | None = None, skel: Path | None = None,
                 system_bin: list[str] | None = None) -> dict[str, list[str]]:
    """Skrypty w samym koncie dziecka, które nie muszą wspominać jego nazwy:
    zmienione pliki startowe terminala, autostart, usługi konta, podstawione polecenia."""
    home = home or Path(pwd.getpwnam(user).pw_dir)
    skel = skel or SKEL
    found: dict[str, list[str]] = {"terminal": [], "konto": []}
    for rel in SHELL_FILES:
        f = home / rel
        if not f.is_file() and not f.is_symlink():
            continue
        default = skel / rel
        try:
            same = default.is_file() and f.read_bytes() == default.read_bytes()
        except OSError:
            same = False
        if not same:
            found["terminal"].append(str(f))
    auto = home / ".config/autostart"
    if auto.is_dir():
        found["konto"] += sorted(str(p) for p in auto.iterdir()
                                 if (p.is_file() or p.is_symlink()) and not _normal_autostart(p))
    units = home / ".config/systemd/user"
    if units.is_dir():
        # snap.* tworzy sam system (snapd) – to nie są stare skrypty
        found["konto"] += sorted(str(p) for p in units.rglob("*")
                                 if (p.is_file() or p.is_symlink()) and not p.name.startswith("snap."))
    names_in_system = set()
    for b in system_bin if system_bin is not None else SYSTEM_BIN:
        if Path(b).is_dir():
            names_in_system |= {p.name for p in Path(b).iterdir()}
    bin_dir = home / "bin"
    if bin_dir.is_dir():
        found["konto"] += sorted(str(p) for p in bin_dir.iterdir() if p.is_file() or p.is_symlink())
    local_bin = home / ".local/bin"
    if local_bin.is_dir():
        # tylko te, które podszywają się pod prawdziwe polecenia (np. sudo, ls, apt)
        found["konto"] += sorted(str(p) for p in local_bin.iterdir()
                                 if (p.is_file() or p.is_symlink()) and p.name in names_in_system)
    return found


def _normal_autostart(p: Path) -> bool:
    """Autostart zwykłego programu zainstalowanego w systemie (np. Remmina), a nie skryptu."""
    try:
        text = p.read_text(errors="replace")
    except OSError:
        return False
    exe = next((ln.split("=", 1)[1].split() for ln in text.splitlines() if ln.startswith("Exec=")), [])
    if not exe or Path(exe[0]).name in ("sh", "bash", "zsh", "dash", "python3", "python", "env"):
        return False
    real = shutil.which(exe[0])
    return bool(real) and os.path.realpath(real).startswith(("/usr/", "/snap/", "/opt/"))


def _unlock(path: str) -> None:
    """Stare skrypty mogły zablokować plik przed zmianą (chattr +i)."""
    _run(["chattr", "-i", "-a", path])


def find_old(user: str) -> dict[str, list[str]]:
    """Znajduje wcześniejsze skrypty i reguły dotyczące konta dziecka (bez trybu dziecka)."""
    found: dict[str, list[str]] = {"pliki": [], "linie": [], "acl": [], "crontab": []}
    pat = re.compile(rf"\b{re.escape(user)}\b")
    homes = [Path(p.pw_dir) for p in pwd.getpwall() if p.pw_dir.startswith("/home/")]
    candidates: list[Path] = []
    for d in SCAN_DIRS:
        if Path(d).is_dir():
            candidates += [p for p in Path(d).rglob("*") if p.is_file() and not p.is_symlink()]
    for h in homes:
        if h.is_dir():
            candidates += [p for p in h.glob("*.sh")] + [p for p in h.glob("*/*.sh")]
            auto = h / ".config/autostart"
            if auto.is_dir():
                candidates += list(auto.glob("*.desktop"))
    for p in candidates:
        if OWN_MARK in str(p):
            continue
        try:
            if p.stat().st_size > 512_000:
                continue
            text = p.read_text(errors="replace")
        except OSError:
            continue
        if pat.search(text) and OWN_MARK not in text:
            found["pliki"].append(str(p))
    for f in ("/etc/security/time.conf", "/etc/crontab"):
        try:
            for line in Path(f).read_text(errors="replace").splitlines():
                if pat.search(line) and not line.lstrip().startswith("#"):
                    found["linie"].append(f"{f}: {line.strip()}")
        except OSError:
            pass
    for who in ("root", user):
        out = _run(["crontab", "-l", "-u", who]).stdout
        for line in out.splitlines():
            if line.strip() and not line.lstrip().startswith("#") and (who == user or pat.search(line)):
                found["crontab"].append(f"{who}: {line.strip()}")
    for base in ("/snap", "/usr/bin", "/usr/games", "/usr/lib", "/opt", "/var/lib/flatpak/app"):
        if not Path(base).is_dir():
            continue
        out = _run(["getfacl", "-R", "-s", "-p", base], timeout=60).stdout
        current = None
        for line in out.splitlines():
            if line.startswith("# file: "):
                current = line[8:]
            elif current and line.startswith(f"user:{user}:"):
                found["acl"].append(current)
    # blokady ustawione przez sam tryb dziecka nie są „starymi” regułami
    try:
        own = {q for name in load_config().apps for q in app_paths(name)}
    except (OSError, configparser.Error, ValueError, KeyError):
        own = set()
    found["acl"] = sorted(set(found["acl"]) - own)
    try:
        acct = find_account(user)
    except KeyError:
        acct = {"terminal": [], "konto": []}
    found["terminal"] = acct["terminal"]
    found["konto"] = [f for f in acct["konto"] if f not in found["pliki"]]
    found["pliki"] = [f for f in found["pliki"] if f not in found["konto"] and f not in found["terminal"]]
    return found


def cleanup(user: str, assume_yes: bool = False) -> None:
    found = find_old(user)
    total = sum(len(v) for v in found.values())
    if not total:
        print("Nie znaleziono wcześniejszych skryptów ani reguł dla konta", user)
        return
    print(f"Znalezione wcześniejsze ustawienia dla konta {user}:")
    labels = {"terminal": "terminal – zastąpię domyślnym", "konto": "konto"}
    for kind, items in found.items():
        for it in items:
            print(f"  [{labels.get(kind, kind)}] {it}")
    if not assume_yes:
        ans = input("Przenieść je do kopii zapasowej i wyłączyć? [t/N] ").strip().lower()
        if ans not in ("t", "tak", "y"):
            print("Pominięto sprzątanie.")
            return
    backup = Path("/var/backups") / f"child-mode-stare-{dt.datetime.now():%Y%m%d-%H%M%S}"
    backup.mkdir(parents=True, exist_ok=True)
    restore = []
    for f in found["pliki"] + found.get("konto", []):
        p = Path(f)
        if not p.exists() and not p.is_symlink():
            continue
        if p.suffix in (".service", ".timer") and "/.config/systemd/user" not in f:
            _run(["systemctl", "disable", "--now", p.name])
        _unlock(f)
        dest = backup / f.lstrip("/").replace("/", "__")
        shutil.move(f, dest)
        restore.append(f"mv '{dest}' '{f}'")
    try:
        pw = pwd.getpwnam(user)
    except KeyError:
        pw = None
    for f in found.get("terminal", []):
        p = Path(f)
        _unlock(f)
        dest = backup / f.lstrip("/").replace("/", "__")
        shutil.move(f, dest)
        restore.append(f"mv '{dest}' '{f}'")
        default = SKEL / p.relative_to(Path(pw.pw_dir)) if pw else None
        if default is not None and default.is_file():
            shutil.copy2(default, p)
            os.chown(p, pw.pw_uid, pw.pw_gid)
    for f in ("/etc/security/time.conf", "/etc/crontab"):
        lines_for = [x for x in found["linie"] if x.startswith(f + ":")]
        if lines_for:
            shutil.copy2(f, backup / f.lstrip("/").replace("/", "__"))
            pat = re.compile(rf"\b{re.escape(user)}\b")
            kept = [ln for ln in Path(f).read_text().splitlines()
                    if not (pat.search(ln) and not ln.lstrip().startswith("#"))]
            Path(f).write_text("\n".join(kept) + "\n")
    if found["crontab"]:
        for who in ("root", user):
            out = _run(["crontab", "-l", "-u", who]).stdout
            if not out.strip():
                continue
            (backup / f"crontab-{who}").write_text(out)
            pat = re.compile(rf"\b{re.escape(user)}\b")
            kept = [ln for ln in out.splitlines()
                    if ln.lstrip().startswith("#") or not ln.strip() or (who != user and not pat.search(ln))]
            subprocess.run(["crontab", "-u", who, "-"], input="\n".join(kept) + "\n", text=True, check=False)
    for path in found["acl"]:
        set_acl(path, user, deny=False)
        restore.append(f"setfacl -m u:{user}:--- '{path}'")
    if Path("/etc/systemd/system").is_dir():
        _run(["systemctl", "daemon-reload"])
    if found.get("terminal") or found.get("konto"):
        print(f"Konto {user}: pliki startowe terminala przywrócone do domyślnych. "
              f"Zmiany zadziałają po ponownym zalogowaniu {user}.")
    (backup / "PRZYWROC.txt").write_text(
        "Polecenia przywracające (uruchom jako root):\n" + "\n".join(restore) + "\n"
        "Kopie linii z crontab/time.conf są w tym folderze.\n")
    print(f"Gotowe. Kopia zapasowa: {backup}")


# --- wejście ------------------------------------------------------------------------------------

def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "status"
    if cmd == "status":
        print(status())
        return 0
    if os.geteuid() != 0:
        print("Uruchom przez sudo.", file=sys.stderr)
        return 1
    if cmd == "tick":
        tick()
    elif cmd == "apply":
        cfg = load_config()
        DNS_CONF.write_text(dns_config_text(cfg))
        _run(["systemctl", "restart", "child-mode-dns.service"])
        net(True, cfg)
        tick()
        print(status())
    elif cmd == "net-up":
        net(True)
    elif cmd == "net-down":
        net(False)
    elif cmd == "cleanup":
        cleanup(load_config().user, assume_yes="--tak" in argv)
    elif cmd == "unblock-all":
        cfg = load_config()
        for name in cfg.apps:
            for p in app_paths(name):
                set_acl(p, cfg.user, deny=False)
        net(False, cfg)
    elif cmd in ("pause", "resume"):
        set_paused(cmd == "pause")
        tick()
        print("Blokady wyłączone (pauza)." if cmd == "pause" else "Blokady znowu działają.")
    elif cmd == "serve":
        serve()
    elif cmd == "pair":
        uri = pair(new_token="--nowy" in argv)
        print("Zeskanuj kod w aplikacji NFC Start: zakładka Dziecko -> Połącz.")
        print("Albo wklej ręcznie:", uri)
        print("Nowy kod (stare telefony tracą dostęp): sudo child-mode pair --nowy")
    elif cmd == "check":
        load_config()
        print("Konfiguracja poprawna.")
    else:
        print("Polecenia: status | pause | resume | apply | pair | cleanup | check   (sudo child-mode ...)")
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except (ValueError, KeyError, configparser.Error, FileNotFoundError) as exc:
        print(f"Błąd konfiguracji: {exc}", file=sys.stderr)
        sys.exit(2)
