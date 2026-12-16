"""Adds the city of remote viewers to Now playing rows. Off unless the owner switches it on."""

from __future__ import annotations

import logging
import time
from typing import Any
from urllib.parse import quote

import requests

from core.settings import settings

logger = logging.getLogger(__name__)

_LOOKUP_URL = "https://ipwho.is/"
_TIMEOUT = 2.0
_KEEP = 24 * 3600
_KEEP_FAILURE = 3600
_MAX_ENTRIES = 256
# address -> (expires, place)
_cache: dict[str, tuple[float, str]] = {}

# At DEBUG level urllib3 logs each request line, which here is the viewer's address.
logging.getLogger("urllib3.connectionpool").addFilter(
    lambda record: "ipwho.is" not in record.getMessage()
)


def _place(ip: str) -> str:
    now = time.monotonic()
    cached = _cache.get(ip)
    if cached and cached[0] > now:
        return cached[1]
    place = ""
    try:
        data = requests.get(_LOOKUP_URL + quote(ip, safe=":"), timeout=_TIMEOUT).json()
        if data.get("success"):
            place = ", ".join(str(data[key]) for key in ("city", "country") if data.get(key))
    except Exception as exc:
        # The exception text holds the URL, and with it the address.
        logger.debug("Viewer location lookup failed: %s", type(exc).__name__)
    while len(_cache) >= _MAX_ENTRIES:
        _cache.pop(next(iter(_cache)), None)
    _cache[ip] = (now + (_KEEP if place else _KEEP_FAILURE), place)
    return place


def add_places(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if settings.viewer_location_lookup:
        for row in rows:
            if row.get("location") == "remote" and row.get("ip"):
                row["place"] = _place(row["ip"])
    return rows
