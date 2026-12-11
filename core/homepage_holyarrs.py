"""Home widgets fed by HolyArrs: what arrived, what is coming and the requests."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from applications.catalog import ApplicationCatalog
from core.integrations.holyarrs import HolyarrsClient, HolyarrsError

_TIMEOUT = 10
_ART = "/api/v1/artwork/"
_TMDB = "https://image.tmdb.org/"
_NEW_MAX = 12
_SOON_MAX = 10
_ASKS_MAX = 8
_SOON_DAYS = 14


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


def holyarrs_installed(catalog: ApplicationCatalog | None = None) -> bool:
    return (catalog or ApplicationCatalog()).get("holyarrs").is_installed()


def homepage_holyarrs() -> dict[str, Any]:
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
        out["new"] = [_title(row) for row in news[:_NEW_MAX]]
    except HolyarrsError:
        out["available"] = False
    try:
        end = today + timedelta(days=_SOON_DAYS)
        dates = api.request("GET", f"calendar?from={today}&to={end}", timeout=_TIMEOUT)
        rows = sorted(dates.get("dates") or [], key=lambda row: row.get("date") or "")
        out["soon"] = [_soon(row) for row in rows[:_SOON_MAX]]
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
