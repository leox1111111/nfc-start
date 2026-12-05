"""Adres IP i MAC komputera w sieci lokalnej, dane do kodu QR."""

from __future__ import annotations

import socket
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit


def local_ip() -> str:
    """IP interfejsu, przez który idzie ruch na zewnątrz (pakiet nie jest wysyłany)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def default_interface() -> str | None:
    try:
        out = subprocess.run(["ip", "route", "get", "192.0.2.1"], capture_output=True,
                             text=True, timeout=3, check=False).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    parts = out.split()
    if "dev" in parts:
        return parts[parts.index("dev") + 1]
    return None


def mac_address(iface: str | None = None) -> str:
    iface = iface or default_interface()
    if not iface:
        return ""
    try:
        mac = Path(f"/sys/class/net/{iface}/address").read_text().strip()
    except OSError:
        return ""
    return "" if mac == "00:00:00:00:00:00" else mac


def pairing_uri(ip: str, port: int, token: str, name: str, mac: str = "") -> str:
    params = {"h": ip, "p": str(port), "t": token, "n": name}
    if mac:
        params["m"] = mac
    return "nfcstart://pair?" + urlencode(params)


def parse_pairing_uri(uri: str) -> dict | None:
    parts = urlsplit(uri)
    if parts.scheme != "nfcstart" or parts.netloc != "pair":
        return None
    q = {k: v[0] for k, v in parse_qs(parts.query).items()}
    if not q.get("h") or not q.get("t") or not q.get("p", "").isdigit():
        return None
    return {"host": q["h"], "port": int(q["p"]), "token": q["t"],
            "name": q.get("n", ""), "mac": q.get("m", "")}
