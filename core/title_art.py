"""The title's logo art, from Radarr or Sonarr. Seerr does not have it."""

from __future__ import annotations

import threading
import time
from typing import Any

from core.homepage_shared import _arr_headers, hp

_TTL = 24 * 3600
_MAX_CACHED = 500
_guard = threading.Lock()
_cache: dict[tuple[str, int], tuple[float, str]] = {}


def title_logo(media_type: str, media_id: int) -> str:
    """An https address of the logo, or "" when there is none or nobody to ask."""
    if media_type not in {"movie", "tv"} or media_id <= 0:
        return ""
    key = (media_type, media_id)
    with _guard:
        cached = _cache.get(key)
    if cached and time.monotonic() - cached[0] < _TTL:
        return cached[1]
    logo = _look_up(media_type, media_id)
    if logo is None:  # could not ask: try again next time
        return ""
    with _guard:
        if len(_cache) >= _MAX_CACHED:
            _cache.clear()
        _cache[key] = (time.monotonic(), logo)
    return logo


def _look_up(media_type: str, media_id: int) -> str | None:
    catalog = hp.ApplicationCatalog()
    running = hp._running_names()

    def ask(name: str, path: str, params: dict[str, Any] | None = None) -> Any:
        if not (
            catalog.has(name)
            and catalog.get(name).is_installed()
            and name in running
        ):
            return None
        plugin = catalog.get(name)
        data, _error = hp._fetch_json(
            f"http://127.0.0.1:{plugin.port}{path}",
            headers=_arr_headers(name, plugin.config_dir),
            params=params,
            timeout=8,
        )
        return data

    if media_type == "movie":
        found = ask("radarr", "/api/v3/movie/lookup/tmdb", {"tmdbId": media_id})
    else:
        # Sonarr knows series by their TVDB id, which Seerr can tell.
        series = ask("seerr", f"/api/v1/tv/{media_id}")
        if not isinstance(series, dict):
            return None
        tvdb = (series.get("externalIds") or {}).get("tvdbId")
        if not tvdb:
            return ""
        matches = ask("sonarr", "/api/v3/series/lookup", {"term": f"tvdb:{tvdb}"})
        if not isinstance(matches, list):
            return None
        found = matches[0] if matches else {}
    if not isinstance(found, dict):
        return None
    for image in found.get("images") or []:
        if isinstance(image, dict) and str(image.get("coverType")).lower() == "clearlogo":
            url = str(image.get("remoteUrl") or "")
            if url.startswith("https://"):
                return url
    return ""
