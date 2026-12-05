"""Adresy zapisywane na chipie: nfcstart://run/<id_setupu>."""

from __future__ import annotations

from urllib.parse import urlsplit

from .setups import ID_RE

SCHEME = "nfcstart"


def build_run_uri(setup_id: str) -> str:
    if not ID_RE.match(setup_id):
        raise ValueError("nieprawidłowe id setupu")
    return f"{SCHEME}://run/{setup_id}"


def parse_run_uri(uri: str) -> str | None:
    """Zwraca id setupu albo None, jeśli adres nie pasuje."""
    try:
        parts = urlsplit(uri.strip())
    except ValueError:
        return None
    if parts.scheme.lower() != SCHEME or parts.netloc.lower() != "run":
        return None
    setup_id = parts.path.strip("/")
    if not ID_RE.match(setup_id):
        return None
    return setup_id
