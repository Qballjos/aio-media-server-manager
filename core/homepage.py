"""Household homepage snapshot: launcher plus widgets from installed app APIs."""

from __future__ import annotations

import copy
import logging
import re
import secrets
import threading
import time
from calendar import monthrange
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from typing import Any, Optional
from urllib.parse import parse_qs, quote, urlparse

import requests

from applications.catalog import ApplicationCatalog
from core.app_web_url import app_launch_url, app_web_ui_url
from core.integrations.credentials import get_application_api_key
from core.integrations.jellyfin import jellyfin_auth_headers
from core.crypto import secret_store
from core.integrations.nzbget import NZBGetClient
from core.integrations.plex import PlexClient
from core.integrations.qbittorrent import QBittorrentClient
from core.install_jobs import get_job
from core.settings import settings
from core.supervisor import ProcessSupervisor
from core.vpn import VPN_TUNNELED_APPS, vpn_manager

logger = logging.getLogger(__name__)

_TIMEOUT = 2.0
_CACHE_TTL = 30.0
_LAUNCHER_SKIP = frozenset({"recyclarr", "flaresolverr"})
_LAUNCHER_CATEGORY_ORDER = (
    "media",
    "requests",
    "automation",
    "indexers",
    "downloading",
    "subtitles",
    "optimization",
    "maintenance",
)

_cache_guard = threading.Lock()
_snapshots: dict[str, "_SnapshotEntry"] = {}
_host_build_locks: dict[str, threading.Lock] = {}
_grab_guard = threading.Lock()
_grab_releases: dict[str, tuple[float, dict[str, Any]]] = {}
_GRAB_TTL = 15 * 60
_PROWLARR_SEARCH_TIMEOUT = 25.0


class _SnapshotEntry:
    __slots__ = ("snapshot", "built_at", "refreshing")

    def __init__(self, snapshot: dict[str, Any], built_at: float) -> None:
        self.snapshot = snapshot
        self.built_at = built_at
        self.refreshing = False


def month_calendar_span(today: date | None = None) -> tuple[date, date]:
    """Monday–Sunday grid covering the current month (including leading/trailing days)."""
    today = today or date.today()
    first = today.replace(day=1)
    start = first - timedelta(days=first.weekday())
    last = today.replace(day=monthrange(today.year, today.month)[1])
    end = last + timedelta(days=(6 - last.weekday()))
    return start, end


def _shift_month(value: date, delta: int) -> date:
    month = value.month - 1 + delta
    year = value.year + month // 12
    month = month % 12 + 1
    return date(year, month, 1)


def calendar_fetch_span(today: date | None = None) -> tuple[date, date]:
    """Previous month through next month, Monday–Sunday, so week/month paging has events."""
    today = today or date.today()
    first = _shift_month(today, -1)
    start = first - timedelta(days=first.weekday())
    last = _shift_month(today, 2) - timedelta(days=1)
    end = last + timedelta(days=(6 - last.weekday()))
    return start, end


def clear_homepage_snapshot_cache() -> None:
    """Drop cached Home widgets (tests, and after a Seerr request)."""
    with _cache_guard:
        _snapshots.clear()


def _cache_ident(host: str, scheme: str = "http", include_calendar: bool = True) -> str:
    h = (host or "127.0.0.1").strip() or "127.0.0.1"
    s = (scheme or "http").split(":")[0].lower() or "http"
    return f"{s}://{h}" if include_calendar else f"{s}://{h}#without-calendar"


def homepage_snapshot(host: str, *, force: bool = False, scheme: str = "http", include_calendar: bool = True) -> dict[str, Any]:
    host = (host or "127.0.0.1").strip() or "127.0.0.1"
    scheme = (scheme or "http").split(":")[0].lower() or "http"
    ident = _cache_ident(host, scheme, include_calendar)
    if force:
        with _lock_for(ident):
            return _build_and_store(host, scheme, include_calendar)

    cached = _cached_copy(ident)
    if cached is not None:
        snap, age = cached
        if age >= _CACHE_TTL:
            _schedule_refresh(host, scheme, include_calendar)
        return _with_live_launcher(snap, host, scheme)

    with _lock_for(ident):
        cached = _cached_copy(ident)
        if cached is not None:
            snap, age = cached
            if age >= _CACHE_TTL:
                _schedule_refresh(host, scheme, include_calendar)
            return _with_live_launcher(snap, host, scheme)
        # Cold miss: return launcher immediately; fill widgets in the background.
        shell = _launcher_shell(host, scheme)
        _snapshots[ident] = _SnapshotEntry(shell, time.monotonic() - _CACHE_TTL)
        _schedule_refresh(host, scheme, include_calendar)
        return copy.deepcopy(shell)


def _with_live_launcher(snapshot: dict[str, Any], host: str, scheme: str) -> dict[str, Any]:
    """Widgets may come from the cache, but tile states are cheap and must be live.

    Otherwise someone who opens Home after setup finished sees tiles frozen in
    Configuring… until the next background refresh lands.
    """
    catalog = ApplicationCatalog()
    apps = _launcher_apps(catalog, _running_names(), host, scheme=scheme)
    return {**snapshot, "apps": apps, "vpn": _vpn_block(apps)}


def _launcher_shell(host: str, scheme: str = "http") -> dict[str, Any]:
    catalog = ApplicationCatalog()
    running = _running_names()
    seerr = catalog.has("seerr") and catalog.get("seerr").is_installed()
    seerr_running = seerr and "seerr" in running
    apps = _launcher_apps(catalog, running, host, scheme=scheme)
    return {
        "apps": apps,
        "vpn": _vpn_block(apps),
        "calendar": [],
        "downloads": [],
        "recent": [],
        "requests": [],
        "trending": [],
        "seerr": {
            "available": bool(seerr_running),
            "url": (
                _web_url("seerr", _port(catalog, "seerr", 5055), host, scheme) if seerr else None
            ),
        },
        "widgets": [
            {
                "widget": "home",
                "source": "amm",
                "level": "info",
                "detail": "Loading calendar and activity…",
            }
        ],
        "partial": True,
    }


def homepage_downloads() -> dict[str, Any]:
    """Live download queues and speeds — not served from the Home snapshot cache."""
    catalog = ApplicationCatalog()
    running = _running_names()
    items, notes = _collect_download_queues(catalog, running)
    from core.downloads_pause import pause_state

    return {"downloads": items[:40], "widgets": notes, "pause": pause_state()}


def _collect_download_queues(
    catalog: ApplicationCatalog,
    running: set[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    sab_notes: list[dict[str, Any]] = []
    nzb_notes: list[dict[str, Any]] = []
    qbit_notes: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        fut_sab = pool.submit(_collect_sabnzbd_queue, catalog, running, sab_notes)
        fut_nzb = pool.submit(_collect_nzbget_queue, catalog, running, nzb_notes)
        fut_qbit = pool.submit(_collect_qbittorrent_queue, catalog, running, qbit_notes)
        items.extend(fut_sab.result())
        items.extend(fut_nzb.result())
        items.extend(fut_qbit.result())
    return items, sab_notes + nzb_notes + qbit_notes


def _lock_for(host: str) -> threading.Lock:
    with _cache_guard:
        lock = _host_build_locks.get(host)
        if lock is None:
            lock = threading.Lock()
            _host_build_locks[host] = lock
        return lock


def _cached_copy(host: str) -> tuple[dict[str, Any], float] | None:
    with _cache_guard:
        entry = _snapshots.get(host)
        if entry is None:
            return None
        age = time.monotonic() - entry.built_at
        return copy.deepcopy(entry.snapshot), age


def _schedule_refresh(host: str, scheme: str = "http", include_calendar: bool = True) -> None:
    ident = _cache_ident(host, scheme, include_calendar)
    with _cache_guard:
        entry = _snapshots.get(ident)
        if entry is None or entry.refreshing:
            return
        entry.refreshing = True
    threading.Thread(
        target=_refresh_snapshot,
        args=(host, scheme, include_calendar),
        name=f"homepage-refresh-{ident}",
        daemon=True,
    ).start()


def _refresh_snapshot(host: str, scheme: str = "http", include_calendar: bool = True) -> None:
    ident = _cache_ident(host, scheme, include_calendar)
    try:
        with _lock_for(ident):
            _build_and_store(host, scheme, include_calendar)
    except Exception as exc:
        logger.debug("Homepage background refresh failed: %s", exc)
        with _cache_guard:
            entry = _snapshots.get(ident)
            if entry is not None:
                entry.refreshing = False


_WIDGET_LISTS = ("calendar", "recent", "requests", "trending")


def _keep_last_good(snapshot: dict[str, Any], previous: dict[str, Any] | None) -> list[str]:
    """A widget whose source failed (a timeout on a busy host) keeps its last good items
    instead of turning into "Nothing recently added". Returns the widgets still waiting."""
    failed = {note.get("widget") for note in snapshot.get("widgets") or [] if note.get("state") == "error"}
    waiting: list[str] = []
    for widget in _WIDGET_LISTS:
        if snapshot.get(widget) or widget not in failed:
            continue
        if previous and previous.get(widget):
            snapshot[widget] = previous[widget]
        else:
            waiting.append(widget)
    return waiting


def _build_and_store(host: str, scheme: str = "http", include_calendar: bool = True) -> dict[str, Any]:
    ident = _cache_ident(host, scheme, include_calendar)
    snapshot = _build_homepage_snapshot(host, scheme, include_calendar=include_calendar)
    with _cache_guard:
        entry = _snapshots.get(ident)
        previous = entry.snapshot if entry is not None else None
    snapshot["waiting"] = _keep_last_good(snapshot, previous)
    # A widget still waiting on a source is fetched again on the next poll, not after the TTL.
    built_at = time.monotonic() - (_CACHE_TTL if snapshot["waiting"] else 0)
    with _cache_guard:
        _snapshots[ident] = _SnapshotEntry(snapshot, built_at)
    return copy.deepcopy(snapshot)


def homepage_calendar(host: str, scheme: str, start: date, end: date) -> dict[str, Any]:
    catalog = ApplicationCatalog()
    running = _running_names()
    sonarr_notes: list[dict[str, Any]] = []
    radarr_notes: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        sonarr = pool.submit(_collect_sonarr_calendar, catalog, running, start, end, sonarr_notes)
        radarr = pool.submit(_collect_radarr_calendar, catalog, running, start, end, radarr_notes)
        play = pool.submit(_collect_play_index, catalog, running, host, scheme, start, end)
        items = _link_calendar(sonarr.result() + radarr.result(), catalog, host, scheme, play.result())
    return {"items": items, "widgets": sonarr_notes + radarr_notes}


def _build_homepage_snapshot(host: str, scheme: str = "http", *, include_calendar: bool = True) -> dict[str, Any]:
    catalog = ApplicationCatalog()
    running = _running_names()
    start, end = calendar_fetch_span()
    notes: list[dict[str, Any]] = []

    apps = _launcher_apps(catalog, running, host, scheme=scheme)

    calendar: list[dict[str, Any]] = []
    downloads: list[dict[str, Any]] = []
    recent: list[dict[str, Any]] = []
    requests_row: list[dict[str, Any]] = []
    trending: list[dict[str, Any]] = []

    sonarr_notes: list[dict[str, Any]] = []
    radarr_notes: list[dict[str, Any]] = []
    jelly_notes: list[dict[str, Any]] = []
    plex_notes: list[dict[str, Any]] = []
    seerr_notes: list[dict[str, Any]] = []
    trending_notes: list[dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=10) as pool:
        if include_calendar:
            fut_sonarr = pool.submit(_collect_sonarr_calendar, catalog, running, start, end, sonarr_notes)
            fut_radarr = pool.submit(_collect_radarr_calendar, catalog, running, start, end, radarr_notes)
            fut_play = pool.submit(_collect_play_index, catalog, running, host, scheme, start, end)
        fut_downloads = pool.submit(_collect_download_queues, catalog, running)
        fut_jelly = pool.submit(_collect_jellyfin_recent, catalog, running, jelly_notes, host, scheme)
        fut_plex = pool.submit(_collect_plex_recent, catalog, running, plex_notes, host, scheme)
        fut_seerr = pool.submit(_collect_seerr_requests, catalog, running, seerr_notes, host, scheme)
        fut_trending = pool.submit(_collect_seerr_trending, catalog, running, trending_notes, host, scheme)
        if include_calendar:
            calendar.extend(fut_sonarr.result())
            calendar.extend(fut_radarr.result())
            calendar = _link_calendar(calendar, catalog, host, scheme, fut_play.result())
        dl_items, dl_notes = fut_downloads.result()
        downloads.extend(dl_items)
        recent.extend(fut_jelly.result())
        recent.extend(fut_plex.result())
        requests_row.extend(fut_seerr.result())
        trending.extend(fut_trending.result())

    calendar.sort(key=lambda item: (item.get("when") or "", item.get("title") or ""))
    recent.sort(key=_when_sort_key, reverse=True)
    notes.extend(sonarr_notes)
    notes.extend(radarr_notes)
    notes.extend(dl_notes)
    notes.extend(jelly_notes)
    notes.extend(plex_notes)
    notes.extend(seerr_notes)
    notes.extend(trending_notes)

    seerr = catalog.has("seerr") and catalog.get("seerr").is_installed()
    seerr_running = seerr and "seerr" in running
    if not seerr:
        _note(notes, "search", "seerr", "skipped", "not installed")
    elif not seerr_running:
        _note(notes, "search", "seerr", "skipped", "stopped")
    else:
        key = get_application_api_key("seerr", catalog.get("seerr").config_dir)
        if key:
            _note(notes, "search", "seerr", "ok", "ready for search and requests")
        else:
            _note(notes, "search", "seerr", "error", "running but no API key yet")

    return {
        "apps": apps,
        "vpn": _vpn_block(apps),
        "calendar": calendar[:400],
        "downloads": downloads[:40],
        "recent": recent[:24],
        "requests": requests_row,
        "trending": trending[:20],
        "seerr": {
            "available": bool(seerr_running),
            "url": (
                _web_url("seerr", _port(catalog, "seerr", 5055), host, scheme) if seerr else None
            ),
        },
        "widgets": notes,
    }


def clear_prowlarr_grab_cache() -> None:
    with _grab_guard:
        _grab_releases.clear()


def homepage_search(host: str, query: str, provider: str = "seerr") -> dict[str, Any]:
    catalog = ApplicationCatalog()
    running = _running_names()
    term = (query or "").strip()
    if len(term) < 2:
        return {"query": term, "results": [], "seerr": False, "provider": "seerr", "error": None}
    if (provider or "").strip().lower() in {"prowlarr", "other"}:
        return _prowlarr_search(catalog, running, term)
    seerr_error: str | None = None
    if catalog.has("seerr") and catalog.get("seerr").is_installed() and "seerr" in running:
        results, seerr_error = _seerr_search(catalog, term)
        if not seerr_error:
            return {"query": term, "results": results, "seerr": True, "provider": "seerr", "error": None}
    results = []
    if catalog.has("sonarr") and catalog.get("sonarr").is_installed() and "sonarr" in running:
        results.extend(_sonarr_lookup(catalog, term))
    if catalog.has("radarr") and catalog.get("radarr").is_installed() and "radarr" in running:
        results.extend(_radarr_lookup(catalog, term))
    error = f"Seerr search failed ({seerr_error})" if seerr_error else None
    if not results and not seerr_error and not any(
        catalog.has(name) and catalog.get(name).is_installed() and name in running
        for name in ("seerr", "sonarr", "radarr")
    ):
        error = "Start Seerr, Sonarr or Radarr to search."
    return {"query": term, "results": results[:20], "seerr": False, "provider": "seerr", "error": error}


def homepage_title(host: str, scheme: str, media_type: str, media_id: int) -> dict[str, Any]:
    """Overview, ratings and trailer for one Seerr title. Home opens this when a trending tile is clicked."""
    catalog = ApplicationCatalog()
    running = _running_names()
    media_type = str(media_type or "").strip().lower()
    if media_type in {"series", "show", "tv"}:
        media_type = "tv"
    if media_type not in {"movie", "tv"} or int(media_id or 0) <= 0:
        return {"ok": False, "detail": "Unknown title."}
    if not (catalog.has("seerr") and catalog.get("seerr").is_installed() and "seerr" in running):
        return {"ok": False, "detail": "Seerr is not installed or not running."}
    plugin = catalog.get("seerr")
    headers = {
        "Content-Type": "application/json",
        "X-Api-Key": get_application_api_key("seerr", plugin.config_dir) or "",
    }
    kind = "tv" if media_type == "tv" else "movie"
    base = f"http://127.0.0.1:{plugin.port}/api/v1/{kind}/{int(media_id)}"
    # Ratings scrape Rotten Tomatoes and IMDb and can sit open long after the title itself is back.
    # Leaving the pool without waiting means that scrape cannot hold the dialog response.
    pool = ThreadPoolExecutor(max_workers=2)
    try:
        fut_detail = pool.submit(_fetch_json, base, headers=headers, timeout=6)
        fut_ratings = pool.submit(_fetch_json, f"{base}/ratings", headers=headers, timeout=3)
        try:
            data, error = fut_detail.result(timeout=7)
        except TimeoutError:
            data, error = None, "timed out after 6s"
        try:
            ratings, _ratings_error = fut_ratings.result(timeout=3)
        except TimeoutError:
            ratings = None
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    if not isinstance(data, dict):
        detail = f"Seerr did not return this title ({error})." if error else "Seerr did not return this title."
        return {"ok": False, "detail": detail}
    poster = data.get("posterPath") or ""
    year = str(data.get("releaseDate") or data.get("firstAirDate") or "")[:4]
    vote_count = _as_int(data.get("voteCount"))
    path = f"tv/{int(media_id)}" if media_type == "tv" else f"movie/{int(media_id)}"
    status = seerr_media_status(data)
    rt = ratings.get("rt") if isinstance(ratings, dict) and isinstance(ratings.get("rt"), dict) else {}
    imdb = ratings.get("imdb") if isinstance(ratings, dict) and isinstance(ratings.get("imdb"), dict) else {}
    return {
        "ok": True,
        "watchProviders": data.get("watchProviders"),
        "title": data.get("title") or data.get("name") or "",
        "overview": " ".join(str(data.get("overview") or "").split())[:4000],
        "year": year,
        "mediaType": media_type,
        "mediaId": int(media_id),
        "poster": f"https://image.tmdb.org/t/p/w342{poster}" if poster else "",
        "voteAverage": _score_10(data.get("voteAverage")) if vote_count else None,
        "imdb": _score_10(imdb.get("criticsScore")),
        "rtCritics": _score_percent(rt.get("criticsScore")),
        "rtAudience": _score_percent(rt.get("audienceScore")),
        "trailer": _seerr_trailer(data.get("relatedVideos")),
        "url": f"{_web_url(plugin.name, plugin.port, host, scheme)}/{path}",
        "status": status,
        "can_request": status in {"missing", "partial", "deleted"},
    }


def _score_10(value: Any) -> float | None:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if num < 0 or num > 10:
        return None
    return round(num, 1)


def _score_percent(value: Any) -> int | None:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if num < 0 or num > 100:
        return None
    return int(round(num))


_YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{6,32}$")


def _youtube_id(video: dict[str, Any]) -> str:
    key = str(video.get("key") or "").strip()
    site = str(video.get("site") or "YouTube").strip().lower()
    if site in {"", "youtube"} and _YOUTUBE_ID.match(key):
        return key
    url = str(video.get("url") or "").strip()
    if not url:
        return ""
    try:
        parsed = urlparse(url)
    except ValueError:
        return ""
    host = parsed.netloc.lower().removeprefix("www.")
    if host == "youtu.be":
        ident = parsed.path.strip("/").split("/")[0]
    elif host in {"youtube.com", "m.youtube.com", "youtube-nocookie.com"}:
        ident = (parse_qs(parsed.query).get("v") or [""])[0]
        if not ident and parsed.path.startswith("/embed/"):
            parts = [part for part in parsed.path.split("/") if part]
            ident = parts[1] if len(parts) > 1 else ""
    else:
        return ""
    return ident if _YOUTUBE_ID.match(ident) else ""


def _seerr_trailer(videos: Any) -> str:
    """The official YouTube trailer Seerr attached, else the first trailer, else a teaser."""
    if not isinstance(videos, list):
        return ""
    ranked: list[tuple[int, str]] = []
    for video in videos:
        if not isinstance(video, dict):
            continue
        ident = _youtube_id(video)
        if not ident:
            continue
        kind = str(video.get("type") or "").strip().lower()
        name = str(video.get("name") or "").strip().lower()
        if kind == "trailer" and "official" in name:
            rank = 0
        elif kind == "trailer":
            rank = 1
        elif kind == "teaser":
            rank = 2
        else:
            rank = 3
        ranked.append((rank, ident))
    if not ranked:
        return ""
    ranked.sort(key=lambda item: item[0])
    return f"https://www.youtube.com/watch?v={ranked[0][1]}"


def homepage_trending(host: str, page: int, scheme: str = "http") -> dict[str, Any]:
    """A further page of Seerr's trending titles; Home's rail loads these as it scrolls."""
    notes: list[dict[str, Any]] = []
    items = _collect_seerr_trending(ApplicationCatalog(), _running_names(), notes, host, scheme, page)
    error = next((note["detail"] for note in notes if note["state"] == "error"), None)
    return {"page": page, "items": items, "error": error}


def homepage_recent(host: str, page: int, scheme: str = "http", media_type: str = "") -> dict[str, Any]:
    """Every Jellyfin show and movie, newest first, a page at a time; Home's rail loads these as it scrolls."""
    notes: list[dict[str, Any]] = []
    items = _collect_jellyfin_titles(ApplicationCatalog(), _running_names(), notes, host, scheme, page, media_type)
    error = next((note["detail"] for note in notes if note["state"] == "error"), None)
    return {"page": page, "items": items, "error": error}


def homepage_request(payload: dict[str, Any]) -> dict[str, Any]:
    catalog = ApplicationCatalog()
    running = _running_names()
    if not (catalog.has("seerr") and catalog.get("seerr").is_installed() and "seerr" in running):
        return {"ok": False, "detail": "Seerr is not installed or not running."}
    media_type = str(payload.get("mediaType") or payload.get("media_type") or "").strip().lower()
    if media_type in {"series", "show", "tv"}:
        media_type = "tv"
    if media_type not in {"movie", "tv"}:
        return {"ok": False, "detail": "mediaType must be movie or tv."}
    media_id = payload.get("mediaId") or payload.get("tmdbId") or payload.get("id")
    try:
        media_id = int(media_id)
    except (TypeError, ValueError):
        return {"ok": False, "detail": "mediaId is required."}
    body: dict[str, Any] = {"mediaId": media_id, "mediaType": media_type}
    seasons = payload.get("seasons")
    if media_type == "tv":
        body["seasons"] = seasons if seasons is not None else "all"
    for key in ("serverId", "profileId", "languageProfileId"):
        raw = payload.get(key)
        if raw is None or raw == "":
            continue
        try:
            body[key] = int(raw)
        except (TypeError, ValueError):
            continue
    root_folder = str(payload.get("rootFolder") or "").strip()
    if root_folder:
        body["rootFolder"] = root_folder
    plugin = catalog.get("seerr")
    key = get_application_api_key("seerr", plugin.config_dir)
    headers = {"Content-Type": "application/json"}
    if key:
        headers["X-Api-Key"] = key
    try:
        resp = requests.post(
            f"http://127.0.0.1:{plugin.port}/api/v1/request",
            headers=headers,
            json=body,
            timeout=_TIMEOUT,
        )
        if resp.status_code in (200, 201):
            clear_homepage_snapshot_cache()
            return {"ok": True, "detail": "Request submitted."}
        return {"ok": False, "detail": _http_error_detail(resp, "Seerr")}
    except Exception as exc:
        logger.debug("Seerr request failed: %s", exc)
        return {"ok": False, "detail": "Could not reach Seerr."}


def homepage_request_options(media_type: str) -> dict[str, Any]:
    """Folders and quality profiles Seerr can use for one request.

    A popup is needed when more than one server, folder, or profile would apply.
    """
    media_type = str(media_type or "").strip().lower()
    if media_type in {"series", "show", "tv"}:
        media_type = "tv"
    empty = {"ok": True, "needsChoice": False, "servers": [], "mediaType": media_type}
    if media_type not in {"movie", "tv"}:
        return {**empty, "ok": False, "detail": "mediaType must be movie or tv."}
    catalog = ApplicationCatalog()
    running = _running_names()
    if not (catalog.has("seerr") and catalog.get("seerr").is_installed() and "seerr" in running):
        return {**empty, "ok": False, "detail": "Seerr is not installed or not running."}
    plugin = catalog.get("seerr")
    headers = {"Content-Type": "application/json"}
    key = get_application_api_key("seerr", plugin.config_dir)
    if key:
        headers["X-Api-Key"] = key
    service = "radarr" if media_type == "movie" else "sonarr"
    rows, error = _fetch_json(
        f"http://127.0.0.1:{plugin.port}/api/v1/service/{service}",
        headers=headers,
        timeout=8.0,
    )
    if error or not isinstance(rows, list):
        return empty
    servers: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict) or row.get("id") is None:
            continue
        detail, _detail_error = _fetch_json(
            f"http://127.0.0.1:{plugin.port}/api/v1/service/{service}/{row['id']}",
            headers=headers,
            timeout=8.0,
        )
        source = detail if isinstance(detail, dict) else row
        folders = []
        for folder in source.get("rootFolders") or []:
            if isinstance(folder, dict) and str(folder.get("path") or "").strip():
                folders.append({"path": str(folder["path"]).strip()})
        servers.append(
            {
                "id": int(row["id"]),
                "name": str(row.get("name") or service.title()),
                "isDefault": bool(row.get("isDefault")),
                "is4k": bool(row.get("is4k")),
                "profileId": row.get("activeProfileId"),
                "rootFolder": str(row.get("activeDirectory") or ""),
                "languageProfileId": row.get("activeLanguageProfileId"),
                "profiles": _named_options(source.get("profiles")),
                "folders": folders,
                "languages": _named_options(source.get("languageProfiles")),
            }
        )
    servers.sort(key=lambda item: (not item["isDefault"], item["name"].lower()))
    return {**empty, "needsChoice": _request_needs_choice(servers), "servers": servers}


def homepage_prowlarr_grab(token: str) -> dict[str, Any]:
    """Send one cached Prowlarr search hit to Prowlarr's download client."""
    release = _cached_release(token)
    if release is None:
        return {"ok": False, "detail": "That result expired. Search again."}
    catalog = ApplicationCatalog()
    running = _running_names()
    if not (catalog.has("prowlarr") and catalog.get("prowlarr").is_installed() and "prowlarr" in running):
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


_SICK_STATES = frozenset({"crash_loop", "failed", "rollback_failed"})


def _running_names() -> set[str]:
    try:
        supervisor = ProcessSupervisor.get()
        return {item["name"] for item in supervisor.list_processes() if item.get("state") == "running"}
    except Exception:
        return set()


def _process_states() -> dict[str, dict[str, Any]]:
    try:
        supervisor = ProcessSupervisor.get()
        return {item["name"]: item for item in supervisor.list_processes()}
    except Exception:
        return {}


def _launcher_apps(
    catalog: ApplicationCatalog,
    running: set[str],
    host: str,
    processes: dict[str, dict[str, Any]] | None = None,
    *,
    scheme: str = "http",
) -> list[dict[str, Any]]:
    states = processes if processes is not None else _process_states()
    vpn_waiting = bool(settings.vpn_enabled) and not vpn_manager.tunneled_apps_allowed()
    apps: list[dict[str, Any]] = []
    for plugin in catalog.all_plugins():
        if plugin.name in _LAUNCHER_SKIP or not plugin.manifest.daemon:
            continue
        job = get_job(plugin.name) or {}
        if not plugin.is_installed() and job.get("status") not in {"queued", "installing", "configuring", "failed", "rollback_failed"}:
            continue
        proc = states.get(plugin.name) or {}
        state = str(proc.get("state") or ("running" if plugin.name in running else "stopped"))
        sick = bool(proc.get("is_crash_loop")) or state in _SICK_STATES
        tile_state, label = _launcher_state(plugin.name, plugin.name in running, sick, vpn_waiting)
        apps.append(
            {
                "name": plugin.name,
                "display_name": plugin.manifest.display_name,
                "category": plugin.manifest.category.value,
                "port": plugin.port,
                "running": plugin.name in running,
                "sick": sick,
                "state": tile_state,
                "state_label": label,
                "progress_message": job.get("message", ""),
                "progress_updated_at": job.get("updated_at"),
                "url": app_launch_url(plugin.name, _web_url(plugin.name, plugin.port, host, scheme)),
            }
        )
    order = {name: index for index, name in enumerate(_LAUNCHER_CATEGORY_ORDER)}
    apps.sort(
        key=lambda item: (
            order.get(item["category"], len(order)),
            item["display_name"].lower(),
        )
    )
    return apps


_STATE_LABELS = {
    "running": "",
    "unhealthy": "Unhealthy",
    "installing": "Installing…",
    "updating": "Updating…",
    "configuring": "Configuring…",
    "waiting_for_vpn": "Waiting for VPN",
    "stopped": "Stopped",
    "failed": "Setup failed",
    "rollback_failed": "Recovery incomplete",
}


def _launcher_state(name: str, running: bool, sick: bool, vpn_waiting: bool) -> tuple[str, str]:
    """Why a launcher tile cannot be opened right now, with its label."""
    job = (get_job(name) or {}).get("status")
    if sick:
        state = "unhealthy"
    elif job in {"queued", "installing"}:
        state = "installing"
    elif job == "updating":
        state = "updating"
    elif job == "configuring":
        # The process may already run, but the post-install wiring is still busy.
        state = "configuring"
    elif job in {"failed", "rollback_failed"}:
        state = job
    elif running:
        state = "running"
    elif vpn_waiting and name in VPN_TUNNELED_APPS:
        state = "waiting_for_vpn"
    else:
        state = "stopped"
    return state, _STATE_LABELS[state]


def _vpn_block(apps: list[dict[str, Any]]) -> dict[str, Any]:
    """Tell Home why tunneled apps wait while the VPN switch is on but the tunnel is down."""
    if not settings.vpn_enabled:
        return {"enabled": False, "tunnel_up": True, "waiting": [], "last_error": ""}
    status = vpn_manager.status()
    return {
        "enabled": True,
        "tunnel_up": bool(status.get("tunnel_up")),
        "waiting": [app["name"] for app in apps if app.get("state") == "waiting_for_vpn"],
        "last_error": str(status.get("last_error") or ""),
    }


def _web_url(app_name: str, port: int, host: str, scheme: str = "http") -> str:
    return app_web_ui_url(
        app_name=app_name,
        port=port,
        hostname=host,
        scheme=scheme,
    )


def _port(catalog: ApplicationCatalog, name: str, fallback: int) -> int:
    if catalog.has(name):
        return catalog.get(name).port
    return fallback


def _arr_headers(name: str, config_dir) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    key = get_application_api_key(name, config_dir)
    if key:
        headers["X-Api-Key"] = key
    return headers


def _note(
    notes: list[dict[str, Any]],
    widget: str,
    source: str,
    state: str,
    detail: str,
    *,
    count: int = 0,
) -> None:
    notes.append(
        {
            "widget": widget,
            "source": source,
            "state": state,
            "detail": detail,
            "count": count,
        }
    )


def _source_ready(
    catalog: ApplicationCatalog,
    running: set[str],
    name: str,
    widget: str,
    notes: list[dict[str, Any]],
    *,
    need_key: bool = False,
) -> bool:
    if not catalog.has(name) or not catalog.get(name).is_installed():
        _note(notes, widget, name, "skipped", "not installed")
        return False
    if name not in running:
        _note(notes, widget, name, "skipped", "stopped")
        return False
    if need_key and not get_application_api_key(name, catalog.get(name).config_dir):
        _note(notes, widget, name, "error", "running but no API key yet")
        return False
    return True


def _iso_when(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    return text


def _when_sort_key(item: dict[str, Any]) -> float:
    text = str(item.get("when") or "").strip()
    if not text:
        return 0.0
    if text.isdigit() and len(text) >= 9:
        try:
            return float(text)
        except ValueError:
            return 0.0
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _get_json(url: str, *, headers: Optional[dict[str, str]] = None, params: Optional[dict[str, Any]] = None) -> Any:
    data, _error = _fetch_json(url, headers=headers, params=params)
    return data


def _fetch_json(
    url: str,
    *,
    headers: Optional[dict[str, str]] = None,
    params: Optional[dict[str, Any]] = None,
    timeout: float | None = None,
) -> tuple[Any, str | None]:
    try:
        resp = requests.get(url, headers=headers or {}, params=params, timeout=timeout or _TIMEOUT)
        if resp.status_code == 200:
            return resp.json(), None
        return None, f"HTTP {resp.status_code}"
    except requests.Timeout:
        return None, f"timed out after {int(timeout or _TIMEOUT)}s"
    except Exception as exc:
        logger.debug("Homepage GET %s failed: %s", url, exc)
        return None, str(exc)[:180]


def _fetch_bytes(
    url: str,
    *,
    headers: Optional[dict[str, str]] = None,
    params: Optional[dict[str, Any]] = None,
) -> tuple[bytes | None, str, str | None]:
    try:
        resp = requests.get(url, headers=headers or {}, params=params, timeout=_TIMEOUT)
        if resp.status_code != 200 or not resp.content:
            return None, "", f"HTTP {resp.status_code}"
        ctype = (resp.headers.get("Content-Type") or "image/jpeg").split(";")[0].strip()
        return resp.content, ctype or "image/jpeg", None
    except Exception as exc:
        logger.debug("Homepage image GET %s failed: %s", url, exc)
        return None, "", str(exc)[:180]


def homepage_art(
    source: str, item_id: str, image: str = "Primary", fill_width: int = 240, fill_height: int = 360
) -> tuple[bytes | None, str]:
    """Artwork for poster rails and TV cards; callers select a bounded shape through the API."""
    catalog = ApplicationCatalog()
    running = _running_names()
    ident = (item_id or "").strip()
    if not ident:
        return None, ""
    if source == "jellyfin" and catalog.has("jellyfin") and "jellyfin" in running:
        plugin = catalog.get("jellyfin")
        key = get_application_api_key("jellyfin", plugin.config_dir)
        base = f"http://127.0.0.1:{plugin.port}/Items/{quote(ident, safe='')}/Images/"
        body, ctype, error = _fetch_bytes(
            base + image,
            headers=jellyfin_auth_headers(key),
            params={"fillWidth": str(fill_width), "fillHeight": str(fill_height), "quality": "90"},
        )
        if error == "HTTP 404" and image != "Primary":
            # Keep a full-resolution poster when this title has no landscape art.
            body, ctype, _error = _fetch_bytes(
                base + "Primary",
                headers=jellyfin_auth_headers(key),
                params={"maxWidth": str(fill_width), "quality": "90"},
            )
        return body, ctype
    if source == "plex" and catalog.has("plex") and "plex" in running:
        plugin = catalog.get("plex")
        client = PlexClient(port=plugin.port, config_dir=plugin.config_dir)
        body, ctype, _err = _fetch_bytes(
            f"{client.base_url}/library/metadata/{quote(ident, safe='')}/{'art' if image == 'Backdrop' else 'thumb'}",
            headers=client._headers(),
            params={"width": str(fill_width), "height": str(fill_height)},
        )
        return body, ctype
    return None, ""


def _finish_source(
    notes: list[dict[str, Any]],
    widget: str,
    source: str,
    items: list[dict[str, Any]],
    error: str | None,
    empty_detail: str,
) -> list[dict[str, Any]]:
    if error:
        _note(notes, widget, source, "error", error)
        return []
    if not items:
        _note(notes, widget, source, "empty", empty_detail)
        return []
    _note(notes, widget, source, "ok", f"{len(items)} item(s)", count=len(items))
    return items


def _collect_sonarr_calendar(
    catalog: ApplicationCatalog,
    running: set[str],
    start: date,
    end: date,
    notes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not _source_ready(catalog, running, "sonarr", "calendar", notes, need_key=True):
        return []
    plugin = catalog.get("sonarr")
    data, error = _fetch_json(
        f"http://127.0.0.1:{plugin.port}/api/v3/calendar",
        headers=_arr_headers("sonarr", plugin.config_dir),
        params={
            "start": start.isoformat(),
            "end": f"{end.isoformat()}T23:59:59.999999Z",
            "unmonitored": "false",
            "includeSeries": "true",
        },
    )
    return _finish_source(
        notes,
        "calendar",
        "sonarr",
        _parse_sonarr_calendar(data),
        error or (None if isinstance(data, list) else "unexpected calendar payload"),
        "calendar is empty in this window",
    )


def _parse_sonarr_calendar(data: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if not isinstance(data, list):
        return items
    for row in data:
        if not isinstance(row, dict):
            continue
        series = row.get("series") if isinstance(row.get("series"), dict) else {}
        title = series.get("title") or row.get("title") or "Episode"
        season = _as_int(row.get("seasonNumber"))
        episode = _as_int(row.get("episodeNumber"))
        ep = f"S{season:02d}E{episode:02d}" if season is not None and episode is not None else ""
        milestones = []
        if episode == 1 and season is not None and season > 0:
            milestones.append("series-premiere" if season == 1 else "season-premiere")
        finale_type = row.get("finaleType")
        if finale_type in ("season", "series"):
            milestones.append(f"{finale_type}-finale")
        items.append(
            {
                "source": "sonarr",
                "kind": "episode",
                "title": title,
                "detail": " ".join(part for part in (ep, row.get("title") or "") if part),
                "when": _iso_when(row.get("airDateUtc") or row.get("airDate")),
                "has_file": bool(row.get("hasFile")),
                "milestones": milestones,
                "_slug": str(series.get("titleSlug") or "").strip(),
                "_tvdb": _as_int(series.get("tvdbId")),
                "_episode_tvdb": _as_int(row.get("tvdbId")),
                "_season": season,
                "_episode": episode,
                "_title_key": str(title).strip().lower(),
            }
        )
    return items


def _collect_radarr_calendar(
    catalog: ApplicationCatalog,
    running: set[str],
    start: date,
    end: date,
    notes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not _source_ready(catalog, running, "radarr", "calendar", notes, need_key=True):
        return []
    plugin = catalog.get("radarr")
    data, error = _fetch_json(
        f"http://127.0.0.1:{plugin.port}/api/v3/calendar",
        headers=_arr_headers("radarr", plugin.config_dir),
        params={"start": start.isoformat(), "end": f"{end.isoformat()}T23:59:59.999999Z", "unmonitored": "false"},
    )
    return _finish_source(
        notes,
        "calendar",
        "radarr",
        [item for item in _parse_radarr_calendar(data) if start.isoformat() <= item["when"][:10] <= end.isoformat()],
        error or (None if isinstance(data, list) else "unexpected calendar payload"),
        "calendar is empty in this window",
    )


def _parse_radarr_calendar(data: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if not isinstance(data, list):
        return items
    for row in data:
        if not isinstance(row, dict):
            continue
        # Only the digital release counts; cinema and physical dates are not shown.
        when = row.get("digitalRelease")
        if not when:
            continue
        title = row.get("title") or "Movie"
        items.append(
            {
                "source": "radarr",
                "kind": "movie",
                "title": title,
                "detail": str(row.get("year") or ""),
                "when": _iso_when(when),
                "has_file": bool(row.get("hasFile")),
                "_slug": str(row.get("titleSlug") or "").strip(),
                "_tmdb": _as_int(row.get("tmdbId")),
                "_year": _as_int(row.get("year")),
                "_title_key": str(title).strip().lower(),
            }
        )
    return items


def _app_web(catalog: ApplicationCatalog, name: str, host: str, scheme: str) -> str:
    if not catalog.has(name):
        return ""
    return _web_url(name, catalog.get(name).port, host, scheme)


def _arr_item_url(source: str, slug: str, web: str) -> str:
    """Sonarr series page or Radarr movie page. The app root still opens when the slug is missing."""
    base = (web or "").rstrip("/")
    if not base:
        return ""
    if source == "sonarr" and slug:
        return f"{base}/series/{quote(slug, safe='')}"
    if source == "radarr" and slug:
        return f"{base}/movie/{quote(slug, safe='')}"
    return base


def _details_url(app: str, web: str, item_id: str) -> str:
    if not item_id or not web:
        return ""
    ident = quote(str(item_id), safe="")
    base = web.rstrip("/")
    if app == "jellyfin":
        return f"{base}/web/#/details?id={ident}"
    if app == "plex":
        return f"{base}/web/index.html#!/server/library/metadata/{ident}"
    return ""


def _provider_int(ids: Any, *names: str) -> int | None:
    if not isinstance(ids, dict):
        return None
    folded = {str(key).lower(): value for key, value in ids.items()}
    for name in names:
        num = _as_int(folded.get(name.lower()))
        if num:
            return num
    return None


def _empty_play_index(app: str, web: str) -> dict[str, Any]:
    return {
        "app": app,
        "home": web,
        "episodes": {},
        "by_code": {},
        "movies": {},
        "movies_by_title": {},
    }


def _preferred_player(catalog: ApplicationCatalog, running: set[str]) -> str:
    """Jellyfin when it is up, otherwise Plex. One media server is the playback connection."""
    if (
        "jellyfin" in running
        and catalog.has("jellyfin")
        and catalog.get("jellyfin").is_installed()
        and get_application_api_key("jellyfin", catalog.get("jellyfin").config_dir)
    ):
        return "jellyfin"
    if "plex" in running and catalog.has("plex") and catalog.get("plex").is_installed():
        return "plex"
    return ""


def _remember_episode(
    index: dict[str, Any],
    *,
    item_id: str,
    series_id: str,
    episode_tvdb: int | None,
    title_key: str,
    season: int | None,
    episode: int | None,
) -> None:
    if not item_id:
        return
    pair = (item_id, series_id)
    if episode_tvdb:
        index["episodes"][episode_tvdb] = pair
    if title_key and season is not None and episode is not None:
        index["by_code"][(title_key, season, episode)] = pair


def _jellyfin_play_index(
    catalog: ApplicationCatalog,
    host: str,
    scheme: str,
    start: date,
    end: date,
) -> dict[str, Any]:
    plugin = catalog.get("jellyfin")
    web = _web_url(plugin.name, plugin.port, host, scheme)
    index = _empty_play_index("jellyfin", web)
    key = get_application_api_key("jellyfin", plugin.config_dir)
    start_at = 0
    while start_at < 2000:
        data, error = _fetch_json(
            f"http://127.0.0.1:{plugin.port}/Items",
            headers=jellyfin_auth_headers(key),
            params={
                "Recursive": "true",
                "IncludeItemTypes": "Episode,Movie",
                "Fields": "ProviderIds,ParentIndexNumber,IndexNumber,SeriesName,ProductionYear",
                "MinPremiereDate": start.isoformat(),
                "MaxPremiereDate": end.isoformat(),
                "StartIndex": str(start_at),
                "Limit": "200",
            },
            timeout=4,
        )
        rows = data.get("Items") if isinstance(data, dict) else None
        if error or not isinstance(rows, list):
            break
        for row in rows:
            if not isinstance(row, dict):
                continue
            item_id = str(row.get("Id") or "")
            kind = str(row.get("Type") or "")
            ids = row.get("ProviderIds")
            if kind == "Episode":
                _remember_episode(
                    index,
                    item_id=item_id,
                    series_id=str(row.get("SeriesId") or ""),
                    episode_tvdb=_provider_int(ids, "Tvdb"),
                    title_key=str(row.get("SeriesName") or "").strip().lower(),
                    season=_as_int(row.get("ParentIndexNumber")),
                    episode=_as_int(row.get("IndexNumber")),
                )
            elif kind == "Movie" and item_id:
                tmdb = _provider_int(ids, "Tmdb")
                if tmdb:
                    index["movies"][tmdb] = item_id
                title_key = str(row.get("Name") or "").strip().lower()
                if title_key:
                    index["movies_by_title"][(title_key, _as_int(row.get("ProductionYear")))] = item_id
        if len(rows) < 200:
            break
        start_at += 200
    return index


def _plex_guid_ids(row: dict[str, Any]) -> dict[str, int]:
    found: dict[str, int] = {}
    guids: list[Any] = []
    raw = row.get("Guid")
    if isinstance(raw, list):
        guids.extend(raw)
    elif isinstance(raw, dict):
        guids.append(raw)
    if isinstance(row.get("guid"), str):
        guids.append({"id": row["guid"]})
    for entry in guids:
        text = entry.get("id") if isinstance(entry, dict) else str(entry or "")
        if "://" not in text:
            continue
        scheme, _, rest = text.partition("://")
        if "/" in rest:
            continue
        kind = scheme.rsplit(".", 1)[-1].lower()
        num = _as_int(rest)
        if num and kind in {"tvdb", "tmdb"}:
            found.setdefault(kind, num)
    return found


def _plex_rows(payload: Any) -> list[dict[str, Any]]:
    container = payload.get("MediaContainer") if isinstance(payload, dict) else None
    rows = container.get("Metadata") if isinstance(container, dict) else None
    if isinstance(rows, dict):
        return [rows]
    if isinstance(rows, list):
        return [row for row in rows if isinstance(row, dict)]
    return []


def _plex_play_index(
    catalog: ApplicationCatalog,
    host: str,
    scheme: str,
) -> dict[str, Any]:
    plugin = catalog.get("plex")
    web = _web_url(plugin.name, plugin.port, host, scheme)
    index = _empty_play_index("plex", web)
    client = PlexClient(port=plugin.port, config_dir=plugin.config_dir)
    queries = (
        {"type": "4", "includeGuids": "1", "sort": "originallyAvailableAt:desc"},
        {"type": "1", "includeGuids": "1", "sort": "originallyAvailableAt:desc"},
    )
    for params in queries:
        try:
            resp = requests.get(
                f"{client.base_url}/library/all",
                headers=client._headers(),
                params={**params, "X-Plex-Container-Start": "0", "X-Plex-Container-Size": "400"},
                timeout=4,
            )
            payload = resp.json() if resp.status_code == 200 else None
        except Exception as exc:
            logger.debug("Plex library lookup failed: %s", exc)
            continue
        for row in _plex_rows(payload):
            item_id = str(row.get("ratingKey") or "")
            kind = str(row.get("type") or "")
            guids = _plex_guid_ids(row)
            if kind == "episode":
                _remember_episode(
                    index,
                    item_id=item_id,
                    series_id=str(row.get("grandparentRatingKey") or ""),
                    episode_tvdb=guids.get("tvdb"),
                    title_key=str(row.get("grandparentTitle") or "").strip().lower(),
                    season=_as_int(row.get("parentIndex")),
                    episode=_as_int(row.get("index")),
                )
            elif kind == "movie" and item_id:
                if guids.get("tmdb"):
                    index["movies"][guids["tmdb"]] = item_id
                title_key = str(row.get("title") or "").strip().lower()
                if title_key:
                    index["movies_by_title"][(title_key, _as_int(row.get("year")))] = item_id
    return index


def _collect_play_index(
    catalog: ApplicationCatalog,
    running: set[str],
    host: str,
    scheme: str,
    start: date,
    end: date,
) -> dict[str, Any]:
    """Titles already in Jellyfin or Plex, so an available calendar item can open there."""
    player = _preferred_player(catalog, running)
    if player == "jellyfin":
        return _jellyfin_play_index(catalog, host, scheme, start, end)
    if player == "plex":
        return _plex_play_index(catalog, host, scheme)
    return {}


def _match_play(item: dict[str, Any], index: dict[str, Any]) -> tuple[str, str]:
    """(item url, series url). Empty when this title is not in the media server library."""
    app = str(index.get("app") or "")
    web = str(index.get("home") or "")

    def link(item_id: str) -> str:
        return _details_url(app, web, item_id)

    if item.get("kind") == "movie":
        tmdb = item.get("_tmdb")
        item_id = index["movies"].get(tmdb) if tmdb else None
        if not item_id:
            item_id = index["movies_by_title"].get((item.get("_title_key"), item.get("_year")))
        url = link(item_id or "")
        return url, url
    episode_tvdb = item.get("_episode_tvdb")
    hit = index["episodes"].get(episode_tvdb) if episode_tvdb else None
    if not hit:
        season, episode = item.get("_season"), item.get("_episode")
        if season is not None and episode is not None:
            hit = index["by_code"].get((item.get("_title_key"), season, episode))
    if not hit:
        return "", ""
    item_id, series_id = hit
    episode_url = link(item_id)
    series_url = link(series_id) if series_id else episode_url
    return episode_url, series_url


def _link_calendar(
    items: list[dict[str, Any]],
    catalog: ApplicationCatalog,
    host: str,
    scheme: str,
    index: dict[str, Any],
) -> list[dict[str, Any]]:
    """Point each release at its *Arr page. A downloaded one also points at the media server."""
    webs = {name: _app_web(catalog, name, host, scheme) for name in ("sonarr", "radarr")}
    play_app = str(index.get("app") or "")
    home = str(index.get("home") or "")
    linked: list[dict[str, Any]] = []
    for item in items:
        source = str(item.get("source") or "")
        row: dict[str, Any] = {
            "source": source,
            "kind": item.get("kind") or "",
            "title": item.get("title") or "",
            "detail": item.get("detail") or "",
            "when": item.get("when") or "",
            "has_file": bool(item.get("has_file")),
            "url": _arr_item_url(source, str(item.get("_slug") or ""), webs.get(source, "")),
        }
        if item.get("milestones"):
            row["milestones"] = item["milestones"]
        if row["has_file"] and play_app and home:
            play_url, series_url = _match_play(item, index)
            row["play_app"] = play_app
            row["play_url"] = play_url or home
            if series_url:
                row["series_play_url"] = series_url
        linked.append(row)
    return linked


def _collect_sabnzbd_queue(
    catalog: ApplicationCatalog,
    running: set[str],
    notes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not _source_ready(catalog, running, "sabnzbd", "downloads", notes, need_key=True):
        return []
    plugin = catalog.get("sabnzbd")
    key = get_application_api_key("sabnzbd", plugin.config_dir) or ""
    data, error = _fetch_json(
        f"http://127.0.0.1:{plugin.port}/api",
        params={"mode": "queue", "output": "json", "apikey": key},
    )
    queue = data.get("queue") if isinstance(data, dict) else None
    slots = queue.get("slots") if isinstance(queue, dict) else None
    overall = _speed_bps(queue.get("kbpersec") if isinstance(queue, dict) else None, unit="kb")
    items: list[dict[str, Any]] = []
    if isinstance(slots, list):
        for row in slots:
            if not isinstance(row, dict):
                continue
            status = str(row.get("status") or "")
            speed = _speed_bps(row.get("kbpersec"), unit="kb")
            if speed <= 0 and status.lower() in {"downloading", "grabbing", "fetching"}:
                speed = overall
            items.append(
                {
                    "source": "sabnzbd",
                    "download_id": str(row.get("nzo_id") or ""),
                    "title": row.get("filename") or row.get("name") or "Download",
                    "status": status,
                    "progress": _pct(row.get("percentage")),
                    "speed_bps": speed,
                    "eta": str(row.get("timeleft") or "").strip(),
                }
            )
    payload_error = None if isinstance(data, dict) else "unexpected queue payload"
    return _finish_source(
        notes,
        "downloads",
        "sabnzbd",
        items,
        error or payload_error,
        "queue is empty",
    )


def _collect_nzbget_queue(
    catalog: ApplicationCatalog,
    running: set[str],
    notes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not _source_ready(catalog, running, "nzbget", "downloads", notes):
        return []
    plugin = catalog.get("nzbget")
    client = NZBGetClient(port=plugin.port)
    try:
        groups = client._call("listgroups")
        error = None
    except Exception as exc:
        logger.debug("NZBGet queue failed: %s", exc)
        groups = None
        error = str(exc)[:180]
    overall = 0
    if groups:
        try:
            status_row = client._call("status")
        except Exception:
            status_row = None
        if isinstance(status_row, dict):
            overall = _speed_bps(status_row.get("DownloadRate"))
    items: list[dict[str, Any]] = []
    if isinstance(groups, list):
        for row in groups:
            if not isinstance(row, dict):
                continue
            remaining = float(row.get("RemainingSizeMB") or 0)
            total = float(row.get("FileSizeMB") or 0) or 1.0
            status = str(row.get("Status") or "")
            speed = overall if "DOWNLOAD" in status.upper() else 0
            items.append(
                {
                    "source": "nzbget",
                    "download_id": str(row.get("NZBID") or ""),
                    "title": row.get("NZBName") or "Download",
                    "status": status,
                    "progress": max(0, min(100, int(round(100 * (1.0 - remaining / total))))),
                    "speed_bps": speed,
                    "eta": "",
                }
            )
    elif groups is None and not error:
        error = "could not read NZBGet queue"
    return _finish_source(notes, "downloads", "nzbget", items, error, "queue is empty")


def _collect_qbittorrent_queue(
    catalog: ApplicationCatalog,
    running: set[str],
    notes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not _source_ready(catalog, running, "qbittorrent", "downloads", notes):
        return []
    plugin = catalog.get("qbittorrent")
    client = QBittorrentClient(port=plugin.port)
    if not (client.app_accessible() or client.login()):
        return _finish_source(notes, "downloads", "qbittorrent", [], "WebUI login failed", "queue is empty")
    try:
        resp = client.session.get(f"{client.base_url}/torrents/info", timeout=_TIMEOUT)
        if resp.status_code != 200:
            return _finish_source(
                notes, "downloads", "qbittorrent", [], f"HTTP {resp.status_code}", "queue is empty"
            )
        rows = resp.json()
    except Exception as exc:
        logger.debug("qBittorrent torrents failed: %s", exc)
        return _finish_source(notes, "downloads", "qbittorrent", [], str(exc)[:180], "queue is empty")
    items: list[dict[str, Any]] = []
    if isinstance(rows, list):
        for row in rows:
            if not isinstance(row, dict):
                continue
            if float(row.get("progress") or 0) >= 1:
                continue  # finished; qBittorrent 5 calls it stoppedUP, 4 called it pausedUP
            state = str(row.get("state") or "")
            items.append(
                {
                    "source": "qbittorrent",
                    "download_id": str(row.get("hash") or ""),
                    "title": row.get("name") or "Torrent",
                    "status": _QBIT_STATUS.get(state, state),
                    "progress": int(round(float(row.get("progress") or 0) * 100)),
                    "speed_bps": _speed_bps(row.get("dlspeed")),
                    "eta": _eta_from_seconds(row.get("eta")),
                }
            )
    error = None if isinstance(rows, list) else "unexpected torrents payload"
    return _finish_source(notes, "downloads", "qbittorrent", items, error, "no active torrents")


_QBIT_STATUS = {
    "downloading": "Downloading",
    "forcedDL": "Downloading",
    "metaDL": "Fetching metadata",
    "forcedMetaDL": "Fetching metadata",
    "stalledDL": "Stalled",
    "queuedDL": "Queued",
    "checkingDL": "Checking",
    "checkingResumeData": "Checking",
    "allocating": "Allocating",
    "pausedDL": "Paused",
    "stoppedDL": "Paused",
    "moving": "Moving",
    "missingFiles": "Missing files",
    "error": "Error",
}


_RECENT_FIELDS = ("source", "title", "detail", "when", "poster", "url")
_JELLYFIN_RECENT_PAGE = 200
_JELLYFIN_RECENT_MAX = 2000
_JELLYFIN_TITLES_PAGE = 20


def _as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _season_label(season: int | None) -> str:
    if season is None:
        return "Season"
    if int(season) == 0:
        return "Specials"
    return f"Season {int(season):02d}"


def _public_recent(item: dict[str, Any]) -> dict[str, Any]:
    public = {key: item.get(key) or "" for key in _RECENT_FIELDS}
    # The rail drops a title it already shows when a later page brings it again.
    public["id"] = item.get("_series_id") or item.get("_id") or ""
    kind = item.get("_kind")
    public["mediaType"] = "tv" if kind in ("season", "episode", "show") else "movie" if kind == "movie" else ""
    return public


def _episode_numbers(items: list[dict[str, Any]]) -> list[int]:
    nums = sorted({num for item in items if (num := _as_int(item.get("_episode"))) is not None})
    return nums


def _is_full_season_add(items: list[dict[str, Any]]) -> bool:
    nums = _episode_numbers(items)
    if len(nums) < 2:
        return False
    child = next((count for item in items if (count := _as_int(item.get("_child_count"))) is not None), None)
    contiguous = nums == list(range(nums[0], nums[-1] + 1))
    starts_at_one = nums[0] == 1
    unique = len(nums)
    if child is not None and child >= 2 and unique >= child and starts_at_one:
        return True
    if starts_at_one and contiguous and unique >= 3:
        return True
    return False


def _relink(item: dict[str, Any], target_id: str) -> str:
    """The item's own URL, pointed at another Jellyfin/Plex item (its season or series)."""
    url = item.get("url") or ""
    if not target_id:
        return url
    if item.get("source") == "jellyfin" and "/details?id=" in url:
        return url.rsplit("id=", 1)[0] + f"id={quote(target_id, safe='')}"
    if item.get("source") == "plex" and "/metadata/" in url:
        return url.rsplit("/metadata/", 1)[0] + f"/metadata/{quote(target_id, safe='')}"
    return url


def _series_tile(group: list[dict[str, Any]]) -> dict[str, Any]:
    newest = max(group, key=_when_sort_key)
    episodes = [item for item in group if item.get("_kind") == "episode"]
    if len(group) == 1 and episodes:
        return _public_recent(newest)  # one new episode keeps its S01E05 line
    tile = _public_recent(newest)
    seasons = sorted({season for item in group if (season := _as_int(item.get("_season"))) is not None})
    # Numbers alongside the English detail let the dashboard translate the line.
    if len(seasons) > 1:
        tile["seasonCount"] = len(seasons)
        tile["detail"] = f"{len(seasons)} seasons"
        tile["url"] = _relink(newest, str(newest.get("_series_id") or ""))
        return tile
    native = next((item for item in group if item.get("_kind") == "season"), None)
    label = _season_label(seasons[0] if seasons else None)
    count = len(_episode_numbers(episodes))
    whole = native is not None or _is_full_season_add(episodes)
    tile["detail"] = label if whole or count < 2 else f"{label} · {count} episodes"
    if seasons:
        tile["seasonNumber"] = seasons[0]
    if not whole and count >= 2:
        tile["episodeCount"] = count
    if native:
        tile["url"] = native.get("url") or tile["url"]
    else:
        tile["url"] = _relink(newest, next((str(e["_season_id"]) for e in episodes if e.get("_season_id")), ""))
    return tile


def collapse_recent_series(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One tile per series: its new seasons and episodes fold into one; movies stay as they are."""
    series: dict[tuple[str, str], list[dict[str, Any]]] = {}
    public: list[dict[str, Any]] = []
    for item in items:
        if item.get("_kind") in ("season", "episode"):
            key = (str(item.get("source") or ""), str(item.get("_series_id") or item.get("title") or ""))
            series.setdefault(key, []).append(item)
        else:
            public.append(_public_recent(item))
    public.extend(_series_tile(group) for group in series.values())
    public.sort(key=_when_sort_key, reverse=True)
    return public


def _jellyfin_recent_row(row: dict[str, Any], web: str) -> dict[str, Any]:
    kind = str(row.get("Type") or "")
    item_id = str(row.get("Id") or "")
    series_id = str(row.get("SeriesId") or "")
    if kind == "Season":
        season = _as_int(row.get("IndexNumber"))
        poster_id = series_id or item_id
        return {
            "source": "jellyfin",
            "title": row.get("SeriesName") or row.get("Name") or "Series",
            "detail": _season_label(season),
            "when": str(row.get("DateCreated") or "")[:16],
            "poster": f"/api/homepage/art?source=jellyfin&item_id={quote(poster_id, safe='')}" if poster_id else "",
            "url": f"{web}/web/#/details?id={quote(item_id, safe='')}" if item_id else "",
            "_kind": "season",
            "_series_id": series_id,
            "_season": season,
            "_season_id": item_id,
            "_child_count": _as_int(row.get("ChildCount") or row.get("RecursiveItemCount")),
        }
    if kind == "Episode":
        season = _as_int(row.get("ParentIndexNumber"))
        episode = _as_int(row.get("IndexNumber"))
        ep = f"S{season:02d}E{episode:02d}" if season is not None and episode is not None else ""
        poster_id = series_id or item_id
        return {
            "source": "jellyfin",
            "title": row.get("SeriesName") or row.get("Name") or "Episode",
            "detail": " ".join(part for part in (ep, row.get("Name") or "") if part),
            "when": str(row.get("DateCreated") or "")[:16],
            "poster": f"/api/homepage/art?source=jellyfin&item_id={quote(poster_id, safe='')}" if poster_id else "",
            "url": f"{web}/web/#/details?id={quote(item_id, safe='')}" if item_id else "",
            "_kind": "episode",
            "_series_id": series_id,
            "_season": season,
            "_episode": episode,
            "_season_id": str(row.get("ParentId") or ""),
            "_child_count": _as_int(row.get("ChildCount")),
        }
    poster_id = item_id
    return {
        "source": "jellyfin",
        "title": row.get("Name") or "Movie",
        "detail": str(row.get("ProductionYear") or "Movie"),
        "when": str(row.get("DateCreated") or "")[:16],
        "poster": f"/api/homepage/art?source=jellyfin&item_id={quote(poster_id, safe='')}" if poster_id else "",
        "url": f"{web}/web/#/details?id={quote(item_id, safe='')}" if item_id else "",
        "_kind": "show" if kind == "Series" else "movie",
        "_id": item_id,
    }


def homepage_resume() -> dict[str, Any]:
    """Jellyfin resume/next-up through AIO; only display metadata leaves the manager."""
    catalog = ApplicationCatalog()
    key = secret_store.get_secret("jellyfin_api_key")
    if not key or not catalog.has("jellyfin") or "jellyfin" not in _running_names():
        return {"items": []}
    plugin = catalog.get("jellyfin")
    base = f"http://127.0.0.1:{plugin.port}"
    headers = jellyfin_auth_headers(key)
    users, error = _fetch_json(base + "/Users", headers=headers)
    if error or not isinstance(users, list):
        return {"items": []}
    buckets = []
    fields = {"Id", "Name", "Type", "SeriesName", "SeriesId", "ParentIndexNumber", "IndexNumber", "ProductionYear"}
    for user in users[:16]:
        user_id = str(user.get("Id", "")) if isinstance(user, dict) else ""
        if not re.fullmatch(r"[a-fA-F0-9-]{32,36}", user_id):
            continue
        rows = []
        for path in (f"/Users/{user_id}/Items/Resume", "/Shows/NextUp"):
            data, error = _fetch_json(base + path, headers=headers, params={"userId": user_id, "Limit": 24, "Fields": "ProductionYear,SeriesName"})
            if error:
                break
            for row in (data.get("Items", []) if isinstance(data, dict) else []):
                if isinstance(row, dict):
                    rows.append({name: row[name] for name in fields if name in row})
        if rows:
            buckets.append(rows)
        if error:
            break
    seen, result = set(), []
    for rows in sorted(buckets, key=len, reverse=True):
        for row in rows:
            item_id = row.get("Id")
            if isinstance(item_id, str) and item_id not in seen:
                seen.add(item_id)
                result.append(row)
                if len(result) == 40:
                    return {"items": result}
    return {"items": result}


def _collect_jellyfin_recent(
    catalog: ApplicationCatalog,
    running: set[str],
    notes: list[dict[str, Any]],
    host: str,
    scheme: str = "http",
    *,
    read_only: bool = False,
) -> list[dict[str, Any]]:
    if not _source_ready(catalog, running, "jellyfin", "recent", notes, need_key=not read_only):
        return []
    plugin = catalog.get("jellyfin")
    key = secret_store.get_secret("jellyfin_api_key") if read_only else get_application_api_key("jellyfin", plugin.config_dir)
    if read_only and not key:
        _note(notes, "recent", "jellyfin", "error", "stored API key unavailable")
        return []
    web = _web_url(plugin.name, plugin.port, host, scheme)
    items: list[dict[str, Any]] = []
    data, error = None, None
    # A whole series added at once fills page after page with its episodes; keep paging until
    # there are enough tiles. ponytail: capped at _JELLYFIN_RECENT_MAX rows (10 requests).
    for start in range(0, min(_JELLYFIN_RECENT_MAX, 2 * _JELLYFIN_RECENT_PAGE) if read_only else _JELLYFIN_RECENT_MAX, _JELLYFIN_RECENT_PAGE):
        page, page_error = _fetch_json(
            f"http://127.0.0.1:{plugin.port}/Items",
            headers=jellyfin_auth_headers(key),
            params={
                "Recursive": "true",
                "SortBy": "DateCreated",
                "SortOrder": "Descending",
                "IncludeItemTypes": "Movie,Episode,Season",
                "StartIndex": str(start),
                "Limit": str(_JELLYFIN_RECENT_PAGE),
                "Fields": "DateCreated,PrimaryImageAspectRatio,SeriesName,ChildCount,RecursiveItemCount,IndexNumber,ParentIndexNumber",
            },
        )
        if start and page_error:
            break  # a later page failing keeps what the earlier ones found
        data, error = page, page_error
        rows = data.get("Items") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            break
        items.extend(_jellyfin_recent_row(row, web) for row in rows if isinstance(row, dict))
        if len(rows) < _JELLYFIN_RECENT_PAGE or len(collapse_recent_series(items)) >= 20:
            break
    items = collapse_recent_series(items)[:20]
    payload_error = None if isinstance(data, dict) else "unexpected items payload"
    if error in ("HTTP 401", "HTTP 403"):
        error = f"{error} — Jellyfin rejected the API key; paste a new one in Settings → Homepage"
    return _finish_source(
        notes,
        "recent",
        "jellyfin",
        items,
        error or payload_error,
        "library returned no recently added items",
    )


def _collect_jellyfin_titles(
    catalog: ApplicationCatalog,
    running: set[str],
    notes: list[dict[str, Any]],
    host: str,
    scheme: str = "http",
    page: int = 1,
    media_type: str = "",
) -> list[dict[str, Any]]:
    """One tile per show or movie, by when it entered the library (a show's episodes don't count)."""
    if not _source_ready(catalog, running, "jellyfin", "recent", notes, need_key=True):
        return []
    plugin = catalog.get("jellyfin")
    data, error = _fetch_json(
        f"http://127.0.0.1:{plugin.port}/Items",
        headers=jellyfin_auth_headers(get_application_api_key("jellyfin", plugin.config_dir)),
        params={
            "Recursive": "true",
            # DateLastContentAdded would follow a show's newest episode, but movies lack it and sort by name.
            "SortBy": "DateCreated,SortName",
            "SortOrder": "Descending",
            "IncludeItemTypes": "Movie" if media_type == "movie" else "Series" if media_type == "tv" else "Series,Movie",
            "StartIndex": str((page - 1) * _JELLYFIN_TITLES_PAGE),
            "Limit": str(_JELLYFIN_TITLES_PAGE),
            "Fields": "DateCreated,ProductionYear",
        },
    )
    rows = data.get("Items") if isinstance(data, dict) else None
    web = _web_url(plugin.name, plugin.port, host, scheme)
    items = [_public_recent(_jellyfin_recent_row(row, web)) for row in rows or [] if isinstance(row, dict)]
    return _finish_source(
        notes,
        "recent",
        "jellyfin",
        items,
        error or (None if isinstance(rows, list) else "unexpected items payload"),
        "no more titles",
    )


def _collect_plex_recent(
    catalog: ApplicationCatalog,
    running: set[str],
    notes: list[dict[str, Any]],
    host: str,
    scheme: str = "http",
) -> list[dict[str, Any]]:
    if not _source_ready(catalog, running, "plex", "recent", notes):
        return []
    plugin = catalog.get("plex")
    client = PlexClient(port=plugin.port, config_dir=plugin.config_dir)
    try:
        resp = requests.get(
            f"{client.base_url}/library/recentlyAdded",
            headers=client._headers(),
            timeout=_TIMEOUT,
        )
        if resp.status_code != 200:
            return _finish_source(notes, "recent", "plex", [], f"HTTP {resp.status_code}", "")
        payload = resp.json()
    except Exception as exc:
        logger.debug("Plex recently added failed: %s", exc)
        return _finish_source(notes, "recent", "plex", [], str(exc)[:180], "")
    container = payload.get("MediaContainer") if isinstance(payload, dict) else None
    rows = container.get("Metadata") if isinstance(container, dict) else None
    items: list[dict[str, Any]] = []
    if isinstance(rows, list):
        for row in rows[:100]:
            if not isinstance(row, dict):
                continue
            kind = str(row.get("type") or "")
            item_key = str(row.get("ratingKey") or "")
            if kind == "season":
                series_id = str(row.get("parentRatingKey") or "")
                season = _as_int(row.get("index"))
                poster_id = series_id or item_key
                items.append(
                    {
                        "source": "plex",
                        "title": row.get("parentTitle") or row.get("title") or "Series",
                        "detail": _season_label(season),
                        "when": str(row.get("addedAt") or row.get("originallyAvailableAt") or ""),
                        "poster": f"/api/homepage/art?source=plex&item_id={quote(poster_id, safe='')}" if poster_id else "",
                        "url": f"{_web_url(plugin.name, plugin.port, host, scheme)}/web/index.html#!/server/library/metadata/{quote(item_key, safe='')}" if item_key else "",
                        "_kind": "season",
                        "_series_id": series_id,
                        "_season": season,
                        "_season_id": item_key,
                        "_child_count": _as_int(row.get("leafCount")),
                    }
                )
                continue
            if kind == "episode":
                series_id = str(row.get("grandparentRatingKey") or "")
                season = _as_int(row.get("parentIndex"))
                episode = _as_int(row.get("index"))
                ep = f"S{season:02d}E{episode:02d}" if season is not None and episode is not None else ""
                poster_id = series_id or item_key
                items.append(
                    {
                        "source": "plex",
                        "title": row.get("grandparentTitle") or row.get("title") or "Episode",
                        "detail": " ".join(part for part in (ep, row.get("title") or "") if part),
                        "when": str(row.get("addedAt") or row.get("originallyAvailableAt") or ""),
                        "poster": f"/api/homepage/art?source=plex&item_id={quote(poster_id, safe='')}" if poster_id else "",
                        "url": f"{_web_url(plugin.name, plugin.port, host, scheme)}/web/index.html#!/server/library/metadata/{quote(item_key, safe='')}" if item_key else "",
                        "_kind": "episode",
                        "_series_id": series_id,
                        "_season": season,
                        "_episode": episode,
                        "_season_id": str(row.get("parentRatingKey") or ""),
                        "_child_count": _as_int(row.get("parentLeafCount") or row.get("leafCount")),
                    }
                )
                continue
            poster_id = str(row.get("grandparentRatingKey") or item_key)
            items.append(
                {
                    "source": "plex",
                    "title": row.get("title") or "Item",
                    "detail": str(row.get("year") or kind),
                    "when": str(row.get("addedAt") or row.get("originallyAvailableAt") or ""),
                    "poster": f"/api/homepage/art?source=plex&item_id={quote(poster_id, safe='')}" if poster_id else "",
                    "url": f"{_web_url(plugin.name, plugin.port, host, scheme)}/web/index.html#!/server/library/metadata/{quote(item_key, safe='')}" if item_key else "",
                    "_kind": "movie" if kind == "movie" else kind or "movie",
                }
            )
    items = collapse_recent_series(items)[:20]
    error = None if isinstance(payload, dict) else "unexpected recently added payload"
    return _finish_source(
        notes,
        "recent",
        "plex",
        items,
        error,
        "library returned no recently added items",
    )


def _collect_seerr_requests(
    catalog: ApplicationCatalog,
    running: set[str],
    notes: list[dict[str, Any]],
    host: str,
    scheme: str = "http",
) -> list[dict[str, Any]]:
    if not _source_ready(catalog, running, "seerr", "requests", notes, need_key=True):
        return []
    plugin = catalog.get("seerr")
    key = get_application_api_key("seerr", plugin.config_dir) or ""
    headers = {"Content-Type": "application/json", "X-Api-Key": key}
    data, error = _fetch_json(
        f"http://127.0.0.1:{plugin.port}/api/v1/request",
        headers=headers,
        # ponytail: one big page; paginate if a household ever passes 500 requests
        params={"take": "500", "skip": "0", "filter": "all", "sort": "added"},
    )
    rows = data.get("results") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return _finish_source(
            notes,
            "requests",
            "seerr",
            [],
            error or (None if isinstance(data, dict) else "unexpected request payload"),
            "no requests yet",
        )
    cutoff = datetime.now().astimezone() - timedelta(days=_REQUEST_DONE_DAYS)
    rows = [row for row in rows if isinstance(row, dict) and _seerr_request_visible(row, cutoff)]
    items = _seerr_request_cards(plugin, headers, rows, host, scheme)
    return _finish_source(
        notes,
        "requests",
        "seerr",
        items,
        error,
        "no requests yet",
    )


def _collect_seerr_trending(
    catalog: ApplicationCatalog,
    running: set[str],
    notes: list[dict[str, Any]],
    host: str,
    scheme: str = "http",
    page: int = 1,
) -> list[dict[str, Any]]:
    if not _source_ready(catalog, running, "seerr", "trending", notes, need_key=True):
        return []
    plugin = catalog.get("seerr")
    key = get_application_api_key("seerr", plugin.config_dir) or ""
    headers = {"Content-Type": "application/json", "X-Api-Key": key}
    data, error = _fetch_json(
        f"http://127.0.0.1:{plugin.port}/api/v1/discover/trending",
        headers=headers,
        params={"page": str(page), "mediaType": "all", "timeWindow": "week"},
    )
    rows = data.get("results") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return _finish_source(
            notes,
            "trending",
            "seerr",
            [],
            error or (None if isinstance(data, dict) else "unexpected trending payload"),
            "no trending titles",
        )
    items = _seerr_trending_cards(plugin, rows, host, scheme)
    return _finish_source(
        notes,
        "trending",
        "seerr",
        items,
        error,
        "no trending titles",
    )


def _seerr_trending_cards(plugin: Any, rows: list[Any], host: str, scheme: str = "http") -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        media_type = str(row.get("mediaType") or "").lower()
        if media_type not in {"movie", "tv"}:
            continue
        try:
            media_id = int(row.get("id") or 0)
        except (TypeError, ValueError):
            media_id = 0
        if media_id <= 0:
            continue
        ident = (media_type, media_id)
        if ident in seen:
            continue
        seen.add(ident)
        title = row.get("title") or row.get("name") or f"{media_type} {media_id}"
        poster = row.get("posterPath") or ""
        backdrop = row.get("backdropPath") or ""
        year = str(row.get("releaseDate") or row.get("firstAirDate") or "")[:4]
        status = seerr_media_status(row)
        path = f"tv/{media_id}" if media_type == "tv" else f"movie/{media_id}"
        vote_count = _as_int(row.get("voteCount"))
        items.append(
            {
                "source": "seerr",
                "title": title,
                "detail": year or ("TV" if media_type == "tv" else "Movie"),
                "overview": " ".join(str(row.get("overview") or "").split())[:4000],
                "voteAverage": _score_10(row.get("voteAverage")) if vote_count else None,
                "poster": f"https://image.tmdb.org/t/p/w185{poster}" if poster else "",
                "backdrop": f"https://image.tmdb.org/t/p/w1280{backdrop}" if backdrop else "",
                "url": f"{_web_url(plugin.name, plugin.port, host, scheme)}/{path}",
                "mediaType": media_type,
                "mediaId": media_id,
                "status": status,
                "can_request": status in {"missing", "partial", "deleted"},
            }
        )
        if len(items) >= 20:
            break
    return items


_REQUEST_DONE_DAYS = 30


def _seerr_request_visible(row: dict[str, Any], cutoff: datetime) -> bool:
    """Unfinished requests stay; available or declined ones drop off after 30 days."""
    if row.get("status") == 1:  # Pending decisions remain visible even if another request made the title available.
        return True
    media = row.get("media") if isinstance(row.get("media"), dict) else {}
    if seerr_media_status(media) != "available" and row.get("status") != 3:  # 3 = declined
        return True
    # updatedAt is when Seerr marked the request completed/declined.
    stamp = str(row.get("updatedAt") or row.get("createdAt") or "")
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")) >= cutoff
    except (TypeError, ValueError):  # unparseable or naive stamp
        return False


def _seerr_request_cards(
    plugin: Any,
    headers: dict[str, str],
    rows: list[Any],
    host: str,
    scheme: str = "http",
) -> list[dict[str, Any]]:
    jobs: list[tuple[dict[str, Any], str, int]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        media = row.get("media") if isinstance(row.get("media"), dict) else {}
        media_type = str(media.get("mediaType") or row.get("type") or "movie").lower()
        if media_type in {"tv", "series", "tvshow"}:
            media_type = "tv"
        else:
            media_type = "movie"
        try:
            tmdb_id = int(media.get("tmdbId") or 0)
        except (TypeError, ValueError):
            tmdb_id = 0
        if tmdb_id:
            jobs.append((row, media_type, tmdb_id))

    details: dict[tuple[str, int], dict[str, Any]] = {}
    if jobs:
        with ThreadPoolExecutor(max_workers=6) as pool:
            futs = {
                pool.submit(_seerr_media_details, plugin, headers, media_type, tmdb_id): (media_type, tmdb_id)
                for _row, media_type, tmdb_id in jobs
            }
            for fut in as_completed(futs):
                key = futs[fut]
                try:
                    details[key] = fut.result() or {}
                except Exception:
                    details[key] = {}

    items: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for row, media_type, tmdb_id in jobs:
        ident = (media_type, tmdb_id)
        request_id = row.get("id")
        pending = type(request_id) is int and request_id > 0 and row.get("status") == 1
        if not pending:
            if ident in seen:
                continue
            seen.add(ident)
        info = details.get(ident) or {}
        who = row.get("requestedBy") if isinstance(row.get("requestedBy"), dict) else {}
        requester = who.get("displayName") or who.get("username") or ""
        title = info.get("title") or f"{media_type} {tmdb_id}"
        path = f"tv/{tmdb_id}" if media_type == "tv" else f"movie/{tmdb_id}"
        media = row.get("media") if isinstance(row.get("media"), dict) else {}
        items.append(
            {
                "source": "seerr",
                "title": title,
                "detail": requester,
                "poster": info.get("poster") or "",
                "url": f"{_web_url(plugin.name, plugin.port, host, scheme)}/{path}",
                "mediaType": media_type,
                "mediaId": tmdb_id,
                "requestId": request_id,
                "requestStatus": row.get("status"),
                "status": seerr_media_status(media),
            }
        )
    return items


def _seerr_media_details(
    plugin: Any,
    headers: dict[str, str],
    media_type: str,
    tmdb_id: int,
) -> dict[str, Any]:
    return seerr_catalog_details(f"http://127.0.0.1:{plugin.port}/api/v1", headers, media_type, tmdb_id)


def seerr_catalog_details(base_url: str, headers: dict[str, str], media_type: str, tmdb_id: int) -> dict:
    data, _error = _fetch_json(
        f"{base_url}/{media_type}/{tmdb_id}",
        headers=headers,
        timeout=2.0,
    )
    if not isinstance(data, dict):
        return {}
    poster = data.get("posterPath") or ""
    title = data.get("title") or data.get("name") or ""
    original = data.get("originalTitle") or data.get("originalName") or ""
    if title and title == original and str(data.get("originalLanguage") or "en") != "en":
        # TMDB had no translation for Seerr's language and fell back to the original
        # (often Japanese or Korean); an English title is easier to recognise.
        english, _error = _fetch_json(
            f"{base_url}/{media_type}/{tmdb_id}",
            headers=headers,
            params={"language": "en"},
            timeout=2.0,
        )
        if isinstance(english, dict):
            title = english.get("title") or english.get("name") or title
    return {
        "seasonCounts": {
            row["seasonNumber"]: row.get("episodeCount")
            for row in (data.get("seasons") or [])
            if isinstance(row, dict) and type(row.get("seasonNumber")) is int and row["seasonNumber"] >= 0
        },
        "title": title,
        "poster": f"https://image.tmdb.org/t/p/w185{poster}" if poster else "",
    }


_SEERR_MEDIA_STATUS = {2: "requested", 3: "requested", 4: "partial", 5: "available", 7: "deleted"}


def seerr_media_status(row: dict[str, Any]) -> str:
    """Map Seerr/Overseerr media availability codes to homepage status keys.

    Accepts discover rows (``mediaInfo.status``), media payloads (``status``),
    or request ``media`` objects.
    """
    info = row.get("mediaInfo") if isinstance(row.get("mediaInfo"), dict) else None
    raw = info.get("status") if info is not None else row.get("status")
    try:
        code = int(raw) if raw is not None else 0
    except (TypeError, ValueError):
        code = 0
    status = _SEERR_MEDIA_STATUS.get(code)
    if status:
        return status
    media = info if info is not None else row
    # Seerr can reset deleted media to UNKNOWN while retaining its library history.
    # UNKNOWN alone is not proof that this is a new, unrequested title.
    if media.get("mediaAddedAt"):
        return "deleted"
    if media.get("hasActiveRequest") or any(
        isinstance(request, dict) and request.get("status") in (1, 2, 4, 5)
        for request in (media.get("requests") or [])
    ):
        return "requested"
    return "missing"


def _prowlarr_search(catalog: ApplicationCatalog, running: set[str], term: str) -> dict[str, Any]:
    if not (catalog.has("prowlarr") and catalog.get("prowlarr").is_installed() and "prowlarr" in running):
        return {
            "query": term,
            "results": [],
            "seerr": False,
            "provider": "prowlarr",
            "error": "Start Prowlarr to search other releases.",
        }
    plugin = catalog.get("prowlarr")
    data, error = _fetch_json(
        f"http://127.0.0.1:{plugin.port}/api/v1/search",
        headers=_arr_headers("prowlarr", plugin.config_dir),
        params={"query": term, "type": "search", "limit": 20, "offset": 0},
        timeout=_PROWLARR_SEARCH_TIMEOUT,
    )
    if error:
        return {"query": term, "results": [], "seerr": False, "provider": "prowlarr", "error": f"Prowlarr search failed ({error})"}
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
                    "can_request": True,
                }
            )
            if len(items) >= 20:
                break
    return {"query": term, "results": items, "seerr": False, "provider": "prowlarr", "error": None}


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


def _format_bytes(raw: Any) -> str:
    try:
        size = float(raw)
    except (TypeError, ValueError):
        return ""
    if size >= 1_073_741_824:
        return f"{size / 1_073_741_824:.1f} GB"
    if size >= 1_048_576:
        return f"{size / 1_048_576:.0f} MB"
    return ""


def _remember_release(release: dict[str, Any]) -> str:
    token = secrets.token_urlsafe(16)
    now = time.monotonic()
    with _grab_guard:
        expired = [key for key, (stored, _row) in _grab_releases.items() if now - stored > _GRAB_TTL]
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


def _named_options(rows: Any) -> list[dict[str, Any]]:
    options: list[dict[str, Any]] = []
    if not isinstance(rows, list):
        return options
    for row in rows:
        if not isinstance(row, dict) or row.get("id") is None:
            continue
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        try:
            options.append({"id": int(row["id"]), "name": name})
        except (TypeError, ValueError):
            continue
    return options


def _request_needs_choice(servers: list[dict[str, Any]]) -> bool:
    if len(servers) > 1:
        return True
    for server in servers:
        if len(server.get("profiles") or []) > 1:
            return True
        if len(server.get("folders") or []) > 1:
            return True
        if len(server.get("languages") or []) > 1:
            return True
    return False


def _http_error_detail(resp: requests.Response, name: str) -> str:
    message = ""
    try:
        payload = resp.json()
    except Exception:
        payload = None
    if isinstance(payload, dict):
        message = str(payload.get("message") or payload.get("error") or "").strip()
    elif isinstance(payload, list) and payload:
        message = str(payload[0]).strip()
    if message:
        return message[:300]
    return f"{name} returned HTTP {resp.status_code}."


def _seerr_search(catalog: ApplicationCatalog, term: str) -> tuple[list[dict[str, Any]], str | None]:
    plugin = catalog.get("seerr")
    key = get_application_api_key("seerr", plugin.config_dir)
    if not key:
        return [], "no Seerr API key; add one in Settings → Integrations"
    headers = {"Content-Type": "application/json", "X-Api-Key": key}
    # Seerr rejects '+' for spaces and unescaped reserved characters in the query.
    data, error = _fetch_json(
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
                "can_request": status in {"missing", "partial", "deleted"},
            }
        )
        if len(items) >= 20:
            break
    return items, None


def _sonarr_lookup(catalog: ApplicationCatalog, term: str) -> list[dict[str, Any]]:
    plugin = catalog.get("sonarr")
    data = _get_json(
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


def _radarr_lookup(catalog: ApplicationCatalog, term: str) -> list[dict[str, Any]]:
    plugin = catalog.get("radarr")
    data = _get_json(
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


def _pct(value: Any) -> int:
    try:
        return max(0, min(100, int(round(float(value)))))
    except (TypeError, ValueError):
        return 0


def _speed_bps(value: Any, *, unit: str = "bytes") -> int:
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return 0
    if amount <= 0:
        return 0
    if unit == "kb":
        amount *= 1000
    return int(round(amount))


def _eta_from_seconds(value: Any) -> str:
    try:
        secs = int(value)
    except (TypeError, ValueError):
        return ""
    if secs < 0 or secs > 7 * 24 * 3600:
        return ""
    hours, rem = divmod(secs, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    if minutes:
        return f"{minutes}m {seconds:02d}s"
    return f"{seconds}s"
