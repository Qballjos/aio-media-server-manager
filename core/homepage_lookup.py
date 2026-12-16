"""Home search across Seerr, Sonarr, Radarr and Prowlarr, and Prowlarr grabs."""

from __future__ import annotations

import secrets
import threading
import time
from typing import Any
from urllib.parse import quote

import requests

from core.homepage_seerr import seerr_media_status
from core.homepage_shared import (
    _arr_headers,
    _format_bytes,
    _http_error_detail,
    hp,
    logger,
)

_grab_guard = threading.Lock()
_grab_releases: dict[str, tuple[float, dict[str, Any]]] = {}
_GRAB_TTL = 15 * 60
_PROWLARR_SEARCH_TIMEOUT = 25.0
_PROWLARR_LIMIT = 100  # enough rows for the dashboard to filter and sort
# Newznab category ids. Games and software both live partly under PC (4000).
_PROWLARR_CATEGORIES = {
    "movies": [2000],
    "series": [5000],
    "music": [3000],
    "books": [7000],
    "games": [1000, 4050],
    "software": [4010, 4020, 4030, 4040, 4060, 4070],
    "other": [8000],
}


def clear_prowlarr_grab_cache() -> None:
    with _grab_guard:
        _grab_releases.clear()


def homepage_search(
    host: str, query: str, provider: str = "seerr", category: str = ""
) -> dict[str, Any]:
    catalog = hp.ApplicationCatalog()
    running = hp._running_names()
    term = (query or "").strip()
    if len(term) < 2:
        return {
            "query": term,
            "results": [],
            "seerr": False,
            "provider": "seerr",
            "error": None,
        }
    if (provider or "").strip().lower() in {"prowlarr", "other"}:
        return _prowlarr_search(catalog, running, term, category)
    seerr_error: str | None = None
    if (
        catalog.has("seerr")
        and catalog.get("seerr").is_installed()
        and "seerr" in running
    ):
        results, seerr_error = _seerr_search(catalog, term)
        if not seerr_error:
            return {
                "query": term,
                "results": results,
                "seerr": True,
                "provider": "seerr",
                "error": None,
            }
    results = []
    if (
        catalog.has("sonarr")
        and catalog.get("sonarr").is_installed()
        and "sonarr" in running
    ):
        results.extend(_sonarr_lookup(catalog, term))
    if (
        catalog.has("radarr")
        and catalog.get("radarr").is_installed()
        and "radarr" in running
    ):
        results.extend(_radarr_lookup(catalog, term))
    error = f"Seerr search failed ({seerr_error})" if seerr_error else None
    if (
        not results
        and not seerr_error
        and not any(
            catalog.has(name) and catalog.get(name).is_installed() and name in running
            for name in ("seerr", "sonarr", "radarr")
        )
    ):
        error = "Start Seerr, Sonarr or Radarr to search."
    return {
        "query": term,
        "results": results[:20],
        "seerr": False,
        "provider": "seerr",
        "error": error,
    }


def homepage_prowlarr_grab(token: str) -> dict[str, Any]:
    """Send one cached Prowlarr search hit to Prowlarr's download client."""
    release = _cached_release(token)
    if release is None:
        return {"ok": False, "detail": "That result expired. Search again."}
    catalog = hp.ApplicationCatalog()
    running = hp._running_names()
    if not (
        catalog.has("prowlarr")
        and catalog.get("prowlarr").is_installed()
        and "prowlarr" in running
    ):
        return {"ok": False, "detail": "Prowlarr is not installed or not running."}
    plugin = catalog.get("prowlarr")
    headers = _arr_headers("prowlarr", plugin.config_dir)
    try:
        resp = requests.post(
            f"http://127.0.0.1:{plugin.port}/api/v1/search",
            headers=headers,
            json=release,
            timeout=30.0,
        )
    except Exception as exc:
        logger.debug("Prowlarr grab failed: %s", exc)
        return {"ok": False, "detail": "Could not reach Prowlarr."}
    if resp.status_code in (200, 201, 204):
        return {"ok": True, "detail": "Sent to the download client."}
    return {"ok": False, "detail": _http_error_detail(resp, "Prowlarr")}


def _prowlarr_search(
    catalog: hp.ApplicationCatalog, running: set[str], term: str, category: str = ""
) -> dict[str, Any]:
    if not (
        catalog.has("prowlarr")
        and catalog.get("prowlarr").is_installed()
        and "prowlarr" in running
    ):
        return {
            "query": term,
            "results": [],
            "seerr": False,
            "provider": "prowlarr",
            "error": "Start Prowlarr to search other releases.",
        }
    plugin = catalog.get("prowlarr")
    params: dict[str, Any] = {
        "query": term,
        "type": "search",
        "limit": _PROWLARR_LIMIT,
        "offset": 0,
    }
    if category in _PROWLARR_CATEGORIES:
        params["categories"] = _PROWLARR_CATEGORIES[category]
    data, error = hp._fetch_json(
        f"http://127.0.0.1:{plugin.port}/api/v1/search",
        headers=_arr_headers("prowlarr", plugin.config_dir),
        params=params,
        timeout=_PROWLARR_SEARCH_TIMEOUT,
    )
    if error:
        return {
            "query": term,
            "results": [],
            "seerr": False,
            "provider": "prowlarr",
            "error": f"Prowlarr search failed ({error})",
        }
    rows = data if isinstance(data, list) else None
    if rows is None and isinstance(data, dict):
        rows = data.get("releases") or data.get("results")
    items: list[dict[str, Any]] = []
    if isinstance(rows, list):
        for row in rows:
            if not isinstance(row, dict):
                continue
            title = str(row.get("title") or "").strip()
            guid = str(row.get("guid") or "").strip()
            if not title or not guid:
                continue
            token = _remember_release(row)
            protocol = str(row.get("protocol") or "").lower()
            items.append(
                {
                    "source": "prowlarr",
                    "token": token,
                    "title": title,
                    "detail": _prowlarr_detail(row),
                    "protocol": protocol,
                    "indexer": str(row.get("indexer") or ""),
                    # Only these numbers: the raw row has download links with keys in them.
                    "size": _whole(row.get("size")),
                    "seeders": _whole(row.get("seeders")),
                    "age": _whole(row.get("age")),
                    "can_request": True,
                }
            )
            if len(items) >= _PROWLARR_LIMIT:
                break
    return {
        "query": term,
        "results": items,
        "seerr": False,
        "provider": "prowlarr",
        "error": None,
    }


def _whole(value: Any) -> int | None:
    try:
        return max(int(value), 0)
    except (TypeError, ValueError, OverflowError):
        return None


def _score(value: Any) -> float | None:
    try:
        score = round(float(value), 1)
    except (TypeError, ValueError):
        return None
    return score if 0 < score <= 10 else None


def _prowlarr_detail(row: dict[str, Any]) -> str:
    parts: list[str] = []
    indexer = str(row.get("indexer") or "").strip()
    if indexer:
        parts.append(indexer)
    size = _format_bytes(row.get("size"))
    if size:
        parts.append(size)
    protocol = str(row.get("protocol") or "").lower()
    if protocol == "torrent":
        try:
            seeders = int(row.get("seeders"))
        except (TypeError, ValueError):
            seeders = None
        if seeders is not None:
            parts.append(f"{seeders} seeders")
    if protocol:
        parts.append("Usenet" if protocol == "usenet" else "Torrent")
    return " · ".join(parts)


def _remember_release(release: dict[str, Any]) -> str:
    token = secrets.token_urlsafe(16)
    now = time.monotonic()
    with _grab_guard:
        expired = [
            key
            for key, (stored, _row) in _grab_releases.items()
            if now - stored > _GRAB_TTL
        ]
        for key in expired:
            _grab_releases.pop(key, None)
        _grab_releases[token] = (now, release)
    return token


def _cached_release(token: str) -> dict[str, Any] | None:
    now = time.monotonic()
    with _grab_guard:
        stored = _grab_releases.get((token or "").strip())
        if not stored:
            return None
        at, release = stored
        if now - at > _GRAB_TTL:
            _grab_releases.pop((token or "").strip(), None)
            return None
        return release


def _seerr_search(
    catalog: hp.ApplicationCatalog, term: str
) -> tuple[list[dict[str, Any]], str | None]:
    plugin = catalog.get("seerr")
    key = hp.get_application_api_key("seerr", plugin.config_dir)
    if not key:
        return [], "no Seerr API key; add one in Settings → Integrations"
    headers = {"Content-Type": "application/json", "X-Api-Key": key}
    # Seerr rejects '+' for spaces and unescaped reserved characters in the query.
    data, error = hp._fetch_json(
        f"http://127.0.0.1:{plugin.port}/api/v1/search?query={quote(term, safe='')}&page=1",
        headers=headers,
    )
    if error:
        if error in ("HTTP 401", "HTTP 403"):
            error = f"{error}: Seerr rejected the API key"
        return [], error
    rows = data.get("results") if isinstance(data, dict) else None
    items: list[dict[str, Any]] = []
    if not isinstance(rows, list):
        return items, "unexpected search payload"
    for row in rows:
        if not isinstance(row, dict):
            continue
        media_type = str(row.get("mediaType") or "").lower()
        if media_type not in {"movie", "tv"}:
            continue
        title = row.get("title") or row.get("name") or "Title"
        poster = row.get("posterPath")
        status = seerr_media_status(row)
        items.append(
            {
                "source": "seerr",
                "mediaType": media_type,
                "mediaId": row.get("id"),
                "title": title,
                "year": row.get("releaseDate") or row.get("firstAirDate") or "",
                "poster": f"https://image.tmdb.org/t/p/w154{poster}" if poster else "",
                "status": status,
                "voteAverage": _score(row.get("voteAverage")),
                "can_request": status in {"missing", "partial", "deleted"},
            }
        )
        if len(items) >= 20:
            break
    return items, None


def _sonarr_lookup(catalog: hp.ApplicationCatalog, term: str) -> list[dict[str, Any]]:
    plugin = catalog.get("sonarr")
    data = hp._get_json(
        f"http://127.0.0.1:{plugin.port}/api/v3/series/lookup",
        headers=_arr_headers("sonarr", plugin.config_dir),
        params={"term": term},
    )
    items: list[dict[str, Any]] = []
    if not isinstance(data, list):
        return items
    for row in data[:10]:
        if not isinstance(row, dict):
            continue
        items.append(
            {
                "source": "sonarr",
                "mediaType": "tv",
                "mediaId": row.get("tvdbId"),
                "title": row.get("title") or "Series",
                "year": str(row.get("year") or ""),
                "poster": row.get("remotePoster") or "",
                "status": _sonarr_status(row),
                "can_request": False,
            }
        )
    return items


def _radarr_lookup(catalog: hp.ApplicationCatalog, term: str) -> list[dict[str, Any]]:
    plugin = catalog.get("radarr")
    data = hp._get_json(
        f"http://127.0.0.1:{plugin.port}/api/v3/movie/lookup",
        headers=_arr_headers("radarr", plugin.config_dir),
        params={"term": term},
    )
    items: list[dict[str, Any]] = []
    if not isinstance(data, list):
        return items
    for row in data[:10]:
        if not isinstance(row, dict):
            continue
        items.append(
            {
                "source": "radarr",
                "mediaType": "movie",
                "mediaId": row.get("tmdbId"),
                "title": row.get("title") or "Movie",
                "year": str(row.get("year") or ""),
                "poster": row.get("remotePoster") or "",
                "status": _radarr_status(row),
                "can_request": False,
            }
        )
    return items


def _sonarr_status(row: dict[str, Any]) -> str:
    if not row.get("id"):
        return "missing"
    stats = row.get("statistics") if isinstance(row.get("statistics"), dict) else {}
    try:
        percent = float(stats.get("percentOfEpisodes") or 0)
    except (TypeError, ValueError):
        percent = 0.0
    if percent >= 100:
        return "available"
    return "partial" if percent > 0 else "monitored"


def _radarr_status(row: dict[str, Any]) -> str:
    if not row.get("id"):
        return "missing"
    return "available" if row.get("hasFile") else "monitored"
