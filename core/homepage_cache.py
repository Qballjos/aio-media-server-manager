"""Home snapshot assembly and its per-host cache with background refresh."""

from __future__ import annotations

import copy
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from core.homepage_agenda import (
    _collect_play_index,
    _collect_radarr_calendar,
    _collect_sonarr_calendar,
    _link_calendar,
    calendar_fetch_span,
)
from core.homepage_launcher import _launcher_apps, _launcher_shell, _vpn_block
from core.homepage_media import _collect_jellyfin_recent, _collect_plex_recent
from core.homepage_queues import _collect_download_queues
from core.homepage_seerr import _collect_seerr_requests, _collect_seerr_trending
from core.homepage_shared import _note, _port, _when_sort_key, hp, logger

_CACHE_TTL = 30.0
_cache_guard = threading.Lock()
_snapshots: dict[str, "_SnapshotEntry"] = {}
_host_build_locks: dict[str, threading.Lock] = {}


class _SnapshotEntry:
    __slots__ = ("snapshot", "built_at", "refreshing")

    def __init__(self, snapshot: dict[str, Any], built_at: float) -> None:
        self.snapshot = snapshot
        self.built_at = built_at
        self.refreshing = False


def clear_homepage_snapshot_cache() -> None:
    """Drop cached Home widgets (tests, and after a Seerr request)."""
    with _cache_guard:
        _snapshots.clear()


def _cache_ident(host: str, scheme: str = "http", include_calendar: bool = True) -> str:
    h = (host or "127.0.0.1").strip() or "127.0.0.1"
    s = (scheme or "http").split(":")[0].lower() or "http"
    return f"{s}://{h}" if include_calendar else f"{s}://{h}#without-calendar"


def homepage_snapshot(
    host: str,
    *,
    force: bool = False,
    scheme: str = "http",
    include_calendar: bool = True,
) -> dict[str, Any]:
    host = (host or "127.0.0.1").strip() or "127.0.0.1"
    scheme = (scheme or "http").split(":")[0].lower() or "http"
    ident = _cache_ident(host, scheme, include_calendar)
    if force:
        with _lock_for(ident):
            return _build_and_store(host, scheme, include_calendar)

    cached = _cached_copy(ident)
    if cached is not None:
        return _serve_cached(cached, host, scheme, include_calendar)

    with _lock_for(ident):
        cached = _cached_copy(ident)
        if cached is not None:
            return _serve_cached(cached, host, scheme, include_calendar)
        # Cold miss: return launcher immediately; fill widgets in the background.
        shell = _launcher_shell(host, scheme)
        _snapshots[ident] = _SnapshotEntry(shell, time.monotonic() - hp._CACHE_TTL)
        _schedule_refresh(host, scheme, include_calendar)
        return copy.deepcopy(shell)


def _serve_cached(
    cached: tuple[dict[str, Any], float], host: str, scheme: str, include_calendar: bool
) -> dict[str, Any]:
    """Answer from the cache at once. Old data starts a rebuild and is marked ``stale``,
    so the browser asks again shortly instead of at its next poll."""
    snap, age = cached
    if age >= hp._CACHE_TTL:
        _schedule_refresh(host, scheme, include_calendar)
        snap["stale"] = True
    return _with_live_launcher(snap, host, scheme)


def _with_live_launcher(
    snapshot: dict[str, Any], host: str, scheme: str
) -> dict[str, Any]:
    """Widgets may come from the cache, but tile states are cheap and must be live.

    Otherwise someone who opens Home after setup finished sees tiles frozen in
    Configuring… until the next background refresh lands.
    """
    catalog = hp.ApplicationCatalog()
    apps = _launcher_apps(catalog, hp._running_names(), host, scheme=scheme)
    return {**snapshot, "apps": apps, "vpn": _vpn_block(apps)}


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


def _schedule_refresh(
    host: str, scheme: str = "http", include_calendar: bool = True
) -> None:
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


def _refresh_snapshot(
    host: str, scheme: str = "http", include_calendar: bool = True
) -> None:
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


def _keep_last_good(
    snapshot: dict[str, Any], previous: dict[str, Any] | None
) -> list[str]:
    """A widget whose source failed (a timeout on a busy host) keeps its last good items
    instead of turning into "Nothing recently added". Returns the widgets still waiting.
    """
    failed = {
        note.get("widget")
        for note in snapshot.get("widgets") or []
        if note.get("state") == "error"
    }
    waiting: list[str] = []
    for widget in _WIDGET_LISTS:
        if snapshot.get(widget) or widget not in failed:
            continue
        if previous and previous.get(widget):
            snapshot[widget] = previous[widget]
        else:
            waiting.append(widget)
    return waiting


def _build_and_store(
    host: str, scheme: str = "http", include_calendar: bool = True
) -> dict[str, Any]:
    ident = _cache_ident(host, scheme, include_calendar)
    snapshot = _build_homepage_snapshot(host, scheme, include_calendar=include_calendar)
    with _cache_guard:
        entry = _snapshots.get(ident)
        previous = entry.snapshot if entry is not None else None
    snapshot["waiting"] = _keep_last_good(snapshot, previous)
    # A widget still waiting on a source is fetched again on the next poll, not after the TTL.
    built_at = time.monotonic() - (hp._CACHE_TTL if snapshot["waiting"] else 0)
    with _cache_guard:
        _snapshots[ident] = _SnapshotEntry(snapshot, built_at)
    return copy.deepcopy(snapshot)


def _build_homepage_snapshot(
    host: str, scheme: str = "http", *, include_calendar: bool = True
) -> dict[str, Any]:
    catalog = hp.ApplicationCatalog()
    running = hp._running_names()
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
            fut_sonarr = pool.submit(
                _collect_sonarr_calendar, catalog, running, start, end, sonarr_notes
            )
            fut_radarr = pool.submit(
                _collect_radarr_calendar, catalog, running, start, end, radarr_notes
            )
            fut_play = pool.submit(
                _collect_play_index, catalog, running, host, scheme, start, end
            )
        fut_downloads = pool.submit(_collect_download_queues, catalog, running)
        fut_jelly = pool.submit(
            _collect_jellyfin_recent, catalog, running, jelly_notes, host, scheme
        )
        fut_plex = pool.submit(
            _collect_plex_recent, catalog, running, plex_notes, host, scheme
        )
        fut_seerr = pool.submit(
            _collect_seerr_requests, catalog, running, seerr_notes, host, scheme
        )
        fut_trending = pool.submit(
            _collect_seerr_trending, catalog, running, trending_notes, host, scheme
        )
        if include_calendar:
            calendar.extend(fut_sonarr.result())
            calendar.extend(fut_radarr.result())
            calendar = _link_calendar(
                calendar, catalog, host, scheme, fut_play.result()
            )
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
        key = hp.get_application_api_key("seerr", catalog.get("seerr").config_dir)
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
                hp._web_url("seerr", _port(catalog, "seerr", 5055), host, scheme)
                if seerr
                else None
            ),
        },
        "widgets": notes,
    }
