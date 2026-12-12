"""Home widgets fed by HolyArrs: what arrived, what is coming and the requests."""

from __future__ import annotations

import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor, wait
from datetime import date, timedelta
from typing import Any
from urllib.parse import quote

import requests

from applications.catalog import ApplicationCatalog
from core.homepage_agenda import _details_url, _preferred_player
from core.homepage_shared import _app_web, hp
from core.integrations.jellyfin import jellyfin_auth_headers
from core.integrations.plex import PlexClient
from core.integrations.holyarrs import HolyarrsClient, HolyarrsError

_TIMEOUT = 10
_ART = "/api/v1/artwork/"
_TMDB = "https://image.tmdb.org/"
_NEW_MAX = 12
_SOON_MAX = 10
_ASKS_MAX = 8
_SOON_DAYS = 14
# Slot states that already hold a file.
_HAVE_FILE = {"in_library", "better_wanted"}
# A found title's link lasts longer than a miss, which may appear once Plex or Jellyfin has the title.
_LINK_TTL_FOUND = 600
_LINK_TTL_MISSING = 120
# How long one request waits for its play links; a link still unresolved then is answered without one.
_LINK_BUDGET = 1.5
# key -> (checked at, (url, app), found). Shared by every request, as Home asks again every minute.
_LINKS: dict[tuple, tuple[float, tuple[str, str], bool]] = {}
_LINK_JOBS: dict[tuple, Future] = {}
_LINK_LOCK = threading.Lock()
_LINK_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="holyarrs-link")
_PLEX_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="holyarrs-plex")


def _poster(path: Any) -> str:
    """HolyArrs serves its own posters behind its key, so the browser gets them through us; TMDB ones are public."""
    if isinstance(path, str) and path.startswith(_TMDB):
        return path
    if isinstance(path, str) and path.startswith(_ART) and ".." not in path:
        return f"/api/homepage/holyarrs/art?path={path}"
    return ""


def _title(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": row.get("name") or "",
        "line": row.get("line") or "",
        "href": row.get("href") or "",
        "poster": _poster(row.get("poster")),
        "backdrop": row.get("backdrop") or "",
        "logo": row.get("logo") or "",
    }


def _soon(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": row.get("name") or "",
        "kind": row.get("kind") or "",
        "season": row.get("season"),
        "episode": row.get("episode"),
        "episode_name": row.get("episode_name") or "",
        "network": row.get("network") or "",
        "date": row.get("date") or "",
        "air_day": row.get("air_day") or "",
        "timed": bool(row.get("timed")),
        "poster": _poster(row.get("poster")),
        "image": row.get("still") or row.get("backdrop") or "",
        "title_id": row.get("title_id"),
        "tmdb_id": row.get("tmdb"),
        "state": row.get("state") or "",
        "href": f"/library/{row['title_id']}" if row.get("title_id") else "/calendar",
    }


def _ask(row: dict[str, Any]) -> dict[str, Any]:
    download = row.get("download") or {}
    who = row.get("asked_by") or {}
    return {
        "id": row.get("id"),
        "name": row.get("name") or "",
        "kind": row.get("kind") or "",
        "state": row.get("state") or "",
        "state_label": row.get("state_label") or "",
        "asked_by": who.get("name") or "",
        "poster": _poster(row.get("poster")),
        "progress": download.get("progress"),
        "eta": download.get("eta"),
        "phase": download.get("phase") or "",
        "title_id": row.get("title_id"),
    }


class _LinkContext:
    """What one request needs to open its titles, resolved once for all of them."""

    def __init__(self, catalog: ApplicationCatalog, player: str, web: str, host: str, scheme: str) -> None:
        self.catalog = catalog
        self.player = player
        self.web = web
        self.host = host
        self.scheme = scheme
        self.machine: Future | None = None


def _link_context(host: str, scheme: str) -> _LinkContext:
    catalog = ApplicationCatalog()
    player = _preferred_player(catalog, hp._running_names())
    web = _app_web(catalog, player, host, scheme) if player else ""
    return _LinkContext(catalog, player, web, host, scheme)


def _plex_client(catalog: ApplicationCatalog) -> PlexClient:
    plugin = catalog.get("plex")
    return PlexClient(port=plugin.port, config_dir=plugin.config_dir)


def _plex_machine(catalog: ApplicationCatalog) -> str:
    client = _plex_client(catalog)
    try:
        ident = requests.get(f"{client.base_url}/identity", headers=client._headers(), timeout=4).json()
        return (ident.get("MediaContainer") or {}).get("machineIdentifier") or ""
    except Exception:
        return ""


def _plex_machine_future(ctx: _LinkContext) -> Future:
    """Plex's machine id, asked once per request. Started before any title waits on it."""
    with _LINK_LOCK:
        if ctx.machine is None:
            ctx.machine = _PLEX_POOL.submit(_plex_machine, ctx.catalog)
        return ctx.machine


def _plex_link(row: dict[str, Any], web: str, ctx: _LinkContext) -> str:
    """The title's page in Plex's web app; '' when Plex does not have it."""
    client = _plex_client(ctx.catalog)
    name = (row.get("name") or "").casefold()
    year = row.get("year")
    try:
        found = requests.get(
            f"{client.base_url}/hubs/search",
            headers=client._headers(),
            params={"query": row.get("name") or "", "limit": "10"},
            timeout=4,
        ).json()
    except Exception:
        return ""
    machine = _plex_machine_future(ctx).result()
    hubs = (found.get("MediaContainer") or {}).get("Hub") or []
    for hub in hubs if isinstance(hubs, list) else []:
        for item in hub.get("Metadata") or []:
            if item.get("type") not in ("movie", "show"):
                continue
            same_year = not (year and item.get("year")) or year == item.get("year")
            if (item.get("title") or "").casefold() == name and same_year and machine:
                key = quote(f"/library/metadata/{item.get('ratingKey')}", safe="")
                return f"{web.rstrip('/')}/web/index.html#!/server/{machine}/details?key={key}"
    return ""


def _play_link(
    row: dict[str, Any], host: str, scheme: str, ctx: _LinkContext | None = None
) -> tuple[str, str]:
    """Where a ready title opens: its page in Jellyfin, else Jellyfin or Plex itself. ('', '') without a media server."""
    ctx = ctx or _link_context(host, scheme)
    if not ctx.player:
        return "", ""
    catalog, web, player = ctx.catalog, ctx.web, ctx.player
    if player == "jellyfin":
        plugin = catalog.get("jellyfin")
        data, _error = hp._fetch_json(
            f"http://127.0.0.1:{plugin.port}/Items",
            headers=jellyfin_auth_headers(
                hp.get_application_api_key("jellyfin", plugin.config_dir)
            ),
            params={
                "Recursive": "true",
                "IncludeItemTypes": "Movie,Series",
                "SearchTerm": row.get("name") or "",
                "Fields": "ProviderIds,ProductionYear",
                "Limit": "10",
            },
            timeout=4,
        )
        found = data.get("Items") if isinstance(data, dict) else None
        tmdb = str(row.get("tmdb_id") or "")
        name = (row.get("name") or "").casefold()
        year = row.get("year")
        for item in found if isinstance(found, list) else []:
            ids = {str(k).lower(): str(v) for k, v in (item.get("ProviderIds") or {}).items()}
            # A TMDB match is exact; without a TMDB id the name must match, and the year when both know it.
            same_year = not (year and item.get("ProductionYear")) or year == item.get("ProductionYear")
            if (tmdb and ids.get("tmdb") == tmdb) or (
                not tmdb and (item.get("Name") or "").casefold() == name and same_year
            ):
                return _details_url("jellyfin", web, str(item.get("Id") or "")) or web, player
    if player == "plex":
        return _plex_link(row, web, ctx) or web, player
    return web, player


def _link_key(row: dict[str, Any], ctx: _LinkContext) -> tuple:
    return (ctx.player, ctx.host, ctx.scheme, row.get("name") or "", row.get("tmdb_id"), row.get("year"))


def _resolve_link(key: tuple, row: dict[str, Any], ctx: _LinkContext) -> tuple[str, str]:
    """Look one title up and remember the answer. Runs in the pool, so a slow media server only delays its own title."""
    try:
        url, app = _play_link(row, ctx.host, ctx.scheme, ctx)
    except Exception:
        url, app = "", ""
    found = bool(url) and url != ctx.web
    with _LINK_LOCK:
        _LINKS[key] = (time.monotonic(), (url, app), found)
        _LINK_JOBS.pop(key, None)
    return url, app


def _play_links(rows: list[dict[str, Any]], host: str, scheme: str) -> list[tuple[str, str]]:
    """Where each row opens. Cached titles answer at once; the rest resolve in parallel within _LINK_BUDGET.
    A title still unresolved at the deadline gets no link now, and its lookup finishes in the background to fill the cache."""
    ctx = _link_context(host, scheme)
    out: list[tuple[str, str]] = [("", "")] * len(rows)
    if not ctx.player:
        return out
    now = time.monotonic()
    jobs: dict[int, Future] = {}
    for index, row in enumerate(rows):
        key = _link_key(row, ctx)
        hit = _LINKS.get(key)
        if hit and now - hit[0] < (_LINK_TTL_FOUND if hit[2] else _LINK_TTL_MISSING):
            out[index] = hit[1]
            continue
        if ctx.player == "plex":
            _plex_machine_future(ctx)
        with _LINK_LOCK:
            job = _LINK_JOBS.get(key)
            if job is None:
                job = _LINK_POOL.submit(_resolve_link, key, row, ctx)
                _LINK_JOBS[key] = job
        jobs[index] = job
    if jobs:
        wait(set(jobs.values()), timeout=_LINK_BUDGET)
    for index, job in jobs.items():
        if job.done() and job.exception() is None:
            out[index] = job.result()
    return out


def holyarrs_installed(catalog: ApplicationCatalog | None = None) -> bool:
    return (catalog or ApplicationCatalog()).get("holyarrs").is_installed()


_SOON_PAGES = 26
_ASKS_FETCH = 40
_ASKS_FETCH_MAX = 500


def _new_page(api: HolyarrsClient, page: int, host: str, scheme: str) -> tuple[list[dict[str, Any]], bool]:
    """One slice of what arrived; a later page slices the same list HolyArrs gives Home."""
    home = api.request("GET", "home", timeout=_TIMEOUT)
    # A new season is news too, when nothing new has been added.
    news = home.get("arrived") or home.get("new_seasons") or []
    start = (page - 1) * _NEW_MAX
    shown = news[start : start + _NEW_MAX]
    items = [_title(row) for row in shown]
    # Titles that arrived are in the library, so they open where you watch them.
    _attach_play_links(items, shown, host, scheme)
    return items, not shown


def _attach_play_links(items: list[dict[str, Any]], rows: list[dict[str, Any]], host: str, scheme: str) -> None:
    """Look up where each row opens within one time budget; a row without a link in time keeps none."""
    if not items:
        return
    links = _play_links(rows, host, scheme)
    for item, (url, app) in zip(items, links):
        if url:
            item["play_url"], item["play_app"] = url, app


def _soon_page(api: HolyarrsClient, page: int, host: str, scheme: str) -> tuple[list[dict[str, Any]], bool]:
    """The releases in one two-week window; page 1 is the next two weeks, each later page the two weeks after."""
    start = date.today() + timedelta(days=_SOON_DAYS * (page - 1))
    end = start + timedelta(days=_SOON_DAYS)
    dates = api.request("GET", f"calendar?from={start}&to={end}", timeout=_TIMEOUT)
    rows = sorted(dates.get("dates") or [], key=lambda row: row.get("date") or "")
    items = [_soon(row) for row in rows[:_SOON_MAX]]
    # An episode that is already in the library opens where you watch it.
    have = [item for item in items if item["state"] in _HAVE_FILE]
    _attach_play_links(
        have,
        [{"name": item["name"], "tmdb_id": item["tmdb_id"]} for item in have],
        host,
        scheme,
    )
    return items, page >= _SOON_PAGES or not rows


def _asks_rows(api: HolyarrsClient, page: int) -> tuple[list[dict[str, Any]], int, bool]:
    """Deduplicated, not-turned-down requests up to the page's end; how many wait for a decision; whether HolyArrs ran out."""
    fetch = min(_ASKS_FETCH * page, _ASKS_FETCH_MAX)
    asks = api.request("GET", f"asks?limit={fetch}", timeout=_TIMEOUT)
    raw = asks.get("asks") or []
    rows: list[dict[str, Any]] = []
    seen = set()
    for row in raw:
        # Two people can ask for the same title; Home shows it once.
        key = (row.get("kind"), row.get("title_id") or row.get("name"))
        if row.get("state") == "turned_down" or key in seen:
            continue
        seen.add(key)
        rows.append(row)
    waiting = sum(1 for row in rows if row.get("state") == "asked")
    return rows, waiting, len(raw) < fetch


def _asks_page(api: HolyarrsClient, page: int, host: str, scheme: str) -> tuple[list[dict[str, Any]], bool, int]:
    rows, waiting, ran_out = _asks_rows(api, page)
    start = (page - 1) * _ASKS_MAX
    shown = rows[start : start + _ASKS_MAX]
    items = [_ask(row) for row in shown]
    ready = [(item, row) for item, row in zip(items, shown) if row.get("state") == "available"]
    _attach_play_links([item for item, _row in ready], [row for _item, row in ready], host, scheme)
    return items, ran_out and start + _ASKS_MAX >= len(rows), waiting


def holyarrs_installed(catalog: ApplicationCatalog | None = None) -> bool:
    return (catalog or ApplicationCatalog()).get("holyarrs").is_installed()


def homepage_holyarrs(host: str = "127.0.0.1", scheme: str = "http") -> dict[str, Any]:
    """The three HolyArrs widgets in one answer; a part HolyArrs cannot give stays empty."""
    plugin = ApplicationCatalog().get("holyarrs")
    if not plugin.is_installed():
        return {"available": False, "new": [], "soon": [], "asks": [], "waiting": 0}
    api = HolyarrsClient(port=plugin.port)
    out: dict[str, Any] = {"available": True, "new": [], "soon": [], "asks": [], "waiting": 0}
    try:
        out["new"], _done = _new_page(api, 1, host, scheme)
    except HolyarrsError:
        out["available"] = False
    try:
        out["soon"], _done = _soon_page(api, 1, host, scheme)
    except HolyarrsError:
        pass
    try:
        out["asks"], _done, out["waiting"] = _asks_page(api, 1, host, scheme)
    except HolyarrsError:
        pass
    return out


HOLYARRS_FEEDS = ("new", "soon", "asks")


def homepage_holyarrs_page(kind: str, page: int, host: str = "127.0.0.1", scheme: str = "http") -> dict[str, Any]:
    """One later page of a HolyArrs widget ('new', 'soon' or 'asks'). Raises HolyarrsError when HolyArrs cannot answer."""
    plugin = ApplicationCatalog().get("holyarrs")
    if not plugin.is_installed():
        return {"items": [], "done": True}
    api = HolyarrsClient(port=plugin.port)
    if kind == "new":
        items, done = _new_page(api, page, host, scheme)
    elif kind == "soon":
        items, done = _soon_page(api, page, host, scheme)
    else:
        items, done, _waiting = _asks_page(api, page, host, scheme)
    return {"items": items, "done": done or not items}


def holyarrs_art(path: str) -> tuple[bytes | None, str]:
    """One HolyArrs poster, and only a poster: the path is checked before it is fetched."""
    plugin = ApplicationCatalog().get("holyarrs")
    if not plugin.is_installed() or not path.startswith(_ART) or ".." in path:
        return None, ""
    api = HolyarrsClient(port=plugin.port)
    if not api.api_key:
        return None, ""
    try:
        response = api.http.request(
            "GET",
            f"http://127.0.0.1:{int(plugin.port)}{path}",
            headers={"X-Api-Key": api.api_key},
            timeout=(3, _TIMEOUT),
            allow_redirects=False,
        )
        response.raise_for_status()
    except Exception:
        return None, ""
    kind = response.headers.get("Content-Type", "")
    return (response.content, kind) if kind.startswith("image/") else (None, "")
