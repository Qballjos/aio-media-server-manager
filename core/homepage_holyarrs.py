"""Home widgets fed by HolyArrs: what arrived, what is coming and the requests."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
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


def _plex_link(row: dict[str, Any], web: str, catalog: ApplicationCatalog) -> str:
    """The title's page in Plex's web app; '' when Plex does not have it."""
    plugin = catalog.get("plex")
    client = PlexClient(port=plugin.port, config_dir=plugin.config_dir)
    name = (row.get("name") or "").casefold()
    year = row.get("year")
    try:
        found = requests.get(
            f"{client.base_url}/hubs/search",
            headers=client._headers(),
            params={"query": row.get("name") or "", "limit": "10"},
            timeout=4,
        ).json()
        ident = requests.get(
            f"{client.base_url}/identity", headers=client._headers(), timeout=4
        ).json()
    except Exception:
        return ""
    machine = (ident.get("MediaContainer") or {}).get("machineIdentifier") or ""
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


def _play_link(row: dict[str, Any], host: str, scheme: str) -> tuple[str, str]:
    """Where a ready title opens: its page in Jellyfin, else Jellyfin or Plex itself. ('', '') without a media server."""
    catalog = ApplicationCatalog()
    player = _preferred_player(catalog, hp._running_names())
    if not player:
        return "", ""
    web = _app_web(catalog, player, host, scheme)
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
        return _plex_link(row, web, catalog) or web, player
    return web, player


def holyarrs_installed(catalog: ApplicationCatalog | None = None) -> bool:
    return (catalog or ApplicationCatalog()).get("holyarrs").is_installed()


def homepage_holyarrs(host: str = "127.0.0.1", scheme: str = "http") -> dict[str, Any]:
    """The three HolyArrs widgets in one answer; a part HolyArrs cannot give stays empty."""
    plugin = ApplicationCatalog().get("holyarrs")
    if not plugin.is_installed():
        return {"available": False, "new": [], "soon": [], "asks": [], "waiting": 0}
    api = HolyarrsClient(port=plugin.port)
    today = date.today()
    out: dict[str, Any] = {"available": True, "new": [], "soon": [], "asks": [], "waiting": 0}
    try:
        home = api.request("GET", "home", timeout=_TIMEOUT)
        # A new season is news too, when nothing new has been added.
        news = home.get("arrived") or home.get("new_seasons") or []
        shown = news[:_NEW_MAX]
        out["new"] = [_title(row) for row in shown]
        # Titles that arrived are in the library, so they open where you watch them.
        with ThreadPoolExecutor(max_workers=4) as pool:
            links = list(pool.map(lambda row: _play_link(row, host, scheme), shown))
        for item, (url, app) in zip(out["new"], links):
            if url:
                item["play_url"], item["play_app"] = url, app
    except HolyarrsError:
        out["available"] = False
    try:
        end = today + timedelta(days=_SOON_DAYS)
        dates = api.request("GET", f"calendar?from={today}&to={end}", timeout=_TIMEOUT)
        rows = sorted(dates.get("dates") or [], key=lambda row: row.get("date") or "")
        out["soon"] = [_soon(row) for row in rows[:_SOON_MAX]]
        # An episode that is already in the library opens where you watch it.
        for item in out["soon"]:
            if item["state"] in _HAVE_FILE:
                item["play_url"], item["play_app"] = _play_link(
                    {"name": item["name"], "tmdb_id": item["tmdb_id"]}, host, scheme
                )
    except HolyarrsError:
        pass
    try:
        asks = api.request("GET", "asks?limit=40", timeout=_TIMEOUT)
        rows = []
        seen = set()
        for row in asks.get("asks") or []:
            # Two people can ask for the same title; Home shows it once.
            key = (row.get("kind"), row.get("title_id") or row.get("name"))
            if row.get("state") == "turned_down" or key in seen:
                continue
            seen.add(key)
            rows.append(row)
        out["waiting"] = sum(1 for row in rows if row.get("state") == "asked")
        out["asks"] = [_ask(row) for row in rows[:_ASKS_MAX]]
        for shown, row in zip(out["asks"], rows[:_ASKS_MAX]):
            if row.get("state") == "available":
                shown["play_url"], shown["play_app"] = _play_link(row, host, scheme)
    except HolyarrsError:
        pass
    return out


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
