"""Home widgets fed by Sonarr, Radarr and Seerr, in the same shape as the HolyArrs ones."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from typing import Any

from applications.catalog import ApplicationCatalog
from core.homepage_agenda import _arr_item_url, _preferred_player
from core.homepage_holyarrs import _play_link
from core.homepage_seerr import seerr_catalog_details
from core.homepage_shared import _app_web, _arr_headers, _as_int, hp, logger

_HIST_SHOWS = 40
_HIST_MOVIES = 20
_LINK_TTL = 600
_LINKS: dict[tuple[str, Any, str], tuple[float, tuple[str, str]]] = {}
_SOON_PAGES = 26
_SOON_DAYS = 14
_ASKS_PAGE = 20
_DETAILS: dict[tuple[str, int], tuple[float, dict[str, Any]]] = {}
_AGENDA_PAGES = 13
_QUEUE_POSTER_TTL = 30
_QUEUE_POSTERS: dict[str, tuple[float, dict[str, str]]] = {}
_ARRS = ("sonarr", "radarr", "seerr")


# Home file name per cover. The small copies (poster-250, fanart-360) are what the cards use;
# "hero" is the full-size fanart for the big backdrop. The value is the Sonarr or Radarr cover type it comes from.
_COVERS = {
    "poster": "poster-250.jpg", "fanart": "fanart-360.jpg", "clearlogo": "clearlogo.png",
    "banner": "banner.jpg", "hero": "fanart.jpg",
}
_COVER_TYPES = {"poster": "poster", "fanart": "fanart", "clearlogo": "clearlogo", "banner": "banner", "hero": "fanart"}


def _art(images: Any, app: str, ident: Any) -> dict[str, str]:
    """Poster, fanart, clear logo, banner and full-size hero of a series or movie, as Home serves them, when the app has them."""
    kinds = {row.get("coverType") for row in images if isinstance(row, dict)} if isinstance(images, list) else set()
    return {
        kind: f"/api/homepage/arrs/art?app={app}&id={ident}&file={name}"
        for kind, name in _COVERS.items() if ident and _COVER_TYPES[kind] in kinds
    }


def arrs_art(app: str, ident: int, name: str) -> tuple[bytes | None, str]:
    """One small cover from Sonarr or Radarr; only the app, the id and the file names Home asks for pass."""
    if app not in ("sonarr", "radarr") or name not in _COVERS.values() or ident < 1:
        return None, ""
    plugin = ApplicationCatalog().get(app)
    if not plugin.is_installed():
        return None, ""
    body, ctype, _error = hp._fetch_bytes(
        f"http://127.0.0.1:{plugin.port}/api/v3/mediacover/{ident}/{name}", headers=_arr_headers(app, plugin.config_dir)
    )
    return (body, ctype) if body and ctype.startswith("image/") else (None, "")


def _get(name: str, path: str, params: dict[str, str] | None = None) -> Any:
    plugin = ApplicationCatalog().get(name)
    data, _error = hp._fetch_json(
        f"http://127.0.0.1:{plugin.port}{path}",
        headers=_arr_headers(name, plugin.config_dir),
        params=params,
        timeout=8,
    )
    return data


def _when(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _episodes_line(season: int, numbers: list[int]) -> str:
    numbers = sorted(set(numbers))
    if len(numbers) == 1:
        return f"Season {season} · episode {numbers[0]}"
    if len(numbers) == 2:
        return f"Season {season} · episodes {numbers[0]} and {numbers[1]}"
    return f"Season {season} · {len(numbers)} episodes"


def arrs_new(web: dict[str, str], page: int = 1) -> tuple[list[dict[str, Any]], bool]:
    """One page of imports, newest first, one card per title however many episodes or upgrades came in; and whether history is out."""
    found: dict[tuple[str, int], dict[str, Any]] = {}
    sonarr = _get("sonarr", "/api/v3/history", {
        "page": str(page), "pageSize": str(_HIST_SHOWS), "eventType": "3", "sortKey": "date", "sortDirection": "descending",
        "includeSeries": "true", "includeEpisode": "true",
    })
    for row in (sonarr or {}).get("records", []) if isinstance(sonarr, dict) else []:
        series, ep = row.get("series") or {}, row.get("episode") or {}
        if not series.get("id") or ep.get("seasonNumber") is None:
            continue
        # History is newest first, so the first row of a series fixes its place and the season it shows.
        item = found.setdefault(("tv", series["id"]), {
            "name": series.get("title") or "", "date": row.get("date") or "", "season": ep["seasonNumber"],
            "eps": [], "art": _art(series.get("images"), "sonarr", series.get("id")), "tmdb_id": series.get("tmdbId"),
            "year": series.get("year"), "open_app": "sonarr",
            "open_url": _arr_item_url("sonarr", str(series.get("titleSlug") or ""), web.get("sonarr", "")),
        })
        if ep["seasonNumber"] == item["season"]:
            item["eps"].append(ep.get("episodeNumber") or 0)
    radarr = _get("radarr", "/api/v3/history", {
        "page": str(page), "pageSize": str(_HIST_MOVIES), "eventType": "3", "sortKey": "date", "sortDirection": "descending",
        "includeMovie": "true",
    })
    for row in (radarr or {}).get("records", []) if isinstance(radarr, dict) else []:
        movie = row.get("movie") or {}
        if movie.get("id"):
            found.setdefault(("movie", movie["id"]), {
                "name": movie.get("title") or "", "date": row.get("date") or "", "season": None, "eps": [],
                "art": _art(movie.get("images"), "radarr", movie.get("id")), "tmdb_id": movie.get("tmdbId"), "year": movie.get("year"),
                "open_app": "radarr",
                "open_url": _arr_item_url("radarr", str(movie.get("titleSlug") or ""), web.get("radarr", "")),
            })
    rows = sorted(found.values(), key=lambda row: row["date"], reverse=True)
    out = []
    for row in rows:
        line = _episodes_line(row["season"], row["eps"]) if row["season"] is not None else f"Movie · {row['year'] or ''}".rstrip(" ·")
        out.append({
            "name": row["name"], "line": line, "href": "", "poster": row["art"].get("poster", ""),
            "backdrop": row["art"].get("fanart", ""), "logo": row["art"].get("clearlogo", ""),
            "banner": row["art"].get("banner", ""), "hero": row["art"].get("hero", ""),
            "date": row["date"], "tmdb_id": row["tmdb_id"], "year": row["year"], "open_url": row["open_url"], "open_app": row["open_app"],
        })
    return out, not found


def _season_total(series: dict[str, Any], season: Any) -> int:
    """How many episodes the series has in this season (0 when Sonarr does not say)."""
    for entry in series.get("seasons") or []:
        if isinstance(entry, dict) and entry.get("seasonNumber") == season:
            stats = entry.get("statistics") or {}
            return int(stats.get("totalEpisodeCount") or stats.get("episodeCount") or 0)
    return 0


def _episode_milestones(rows: list[dict[str, Any]]) -> list[str]:
    """First episode of a season or series, and last episode of a season or series, or a mid-season break."""
    marks: list[str] = []
    for row in rows:
        season, episode = row.get("seasonNumber"), row.get("episodeNumber")
        if episode == 1 and isinstance(season, int) and season > 0:
            marks.append("series-premiere" if season == 1 else "season-premiere")
        finale = row.get("finaleType")
        if finale in ("season", "series", "midseason"):
            marks.append(f"{finale}-finale")
    return list(dict.fromkeys(marks))


def arrs_calendar(web: dict[str, str], start: date, end: date) -> list[dict[str, Any]]:
    """Episodes (one item per series and day) and digital or disc releases between two dates, in time order."""
    items: list[dict[str, Any]] = []
    sonarr = _get("sonarr", "/api/v3/calendar", {
        "start": start.isoformat(), "end": f"{end.isoformat()}T23:59:59.999999Z",
        "unmonitored": "false", "includeSeries": "true",
    })
    groups: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for row in sonarr if isinstance(sonarr, list) else []:
        series = row.get("series") or {}
        if row.get("airDateUtc") and series.get("id"):
            groups.setdefault((str(row["airDateUtc"])[:10], series["id"]), []).append(row)
    for rows in groups.values():
        rows.sort(key=lambda row: row.get("airDateUtc") or "")
        first, series = rows[0], rows[0]["series"]
        numbers = sorted({row["episodeNumber"] for row in rows if isinstance(row.get("episodeNumber"), int)})
        total = _season_total(series, first.get("seasonNumber"))
        art = _art(series.get("images"), "sonarr", series.get("id"))
        items.append({
            "name": series.get("title") or "", "kind": "episode", "season": first.get("seasonNumber"),
            "episode": first.get("episodeNumber"),
            "count": len(rows),
            "episodes": numbers if len(rows) > 1 else [],
            "whole_season": bool(total and len(numbers) >= total and first.get("seasonNumber")),
            "milestones": _episode_milestones(rows),
            "episode_name": (first.get("title") or "") if len(rows) == 1 else f"{len(rows)} episodes",
            "network": series.get("network") or "", "date": first["airDateUtc"], "air_day": "", "timed": True,
            "poster": art.get("poster", ""), "image": art.get("fanart", ""), "banner": art.get("banner", ""),
            "hero": art.get("hero", ""), "tmdb_id": series.get("tmdbId"),
            "state": "in_library" if all(row.get("hasFile") for row in rows) else "",
            "href": "", "open_app": "sonarr",
            "open_url": _arr_item_url("sonarr", str(series.get("titleSlug") or ""), web.get("sonarr", "")),
        })
    radarr = _get("radarr", "/api/v3/calendar", {
        "start": start.isoformat(), "end": f"{end.isoformat()}T23:59:59.999999Z", "unmonitored": "false",
    })
    for row in radarr if isinstance(radarr, list) else []:
        releases = [(kind, str(row[key])) for kind, key in (("digital", "digitalRelease"), ("physical", "physicalRelease")) if row.get(key)]
        if not releases:
            continue
        kind, stamp = min(releases, key=lambda pair: pair[1])
        if not start.isoformat() <= stamp[:10] <= end.isoformat():
            continue
        art = _art(row.get("images"), "radarr", row.get("id"))
        items.append({
            "name": row.get("title") or "", "kind": kind, "season": None, "episode": None, "episode_name": "",
            "network": "", "date": stamp, "air_day": stamp[:10], "timed": False,
            "poster": art.get("poster", ""), "image": art.get("fanart", ""), "banner": art.get("banner", ""),
            "hero": art.get("hero", ""), "tmdb_id": row.get("tmdbId"),
            "year": row.get("year"), "state": "in_library" if row.get("hasFile") else "", "href": "", "count": 1,
            "open_app": "radarr",
            "open_url": _arr_item_url("radarr", str(row.get("titleSlug") or ""), web.get("radarr", "")),
        })
    items.sort(key=lambda item: item["date"])
    return items


def arrs_soon(web: dict[str, str], page: int = 0) -> tuple[list[dict[str, Any]], int]:
    """One two-week window (page 0 starts today), every release in it, and how many episodes and films that is."""
    start = date.today() + timedelta(days=_SOON_DAYS * page)
    items = arrs_calendar(web, start, start + timedelta(days=_SOON_DAYS - 1))
    return items, sum(item["count"] for item in items)


def arrs_queue(web: dict[str, str]) -> list[dict[str, Any]]:
    """What Sonarr and Radarr are fetching or could not import, one row per title."""
    found: dict[tuple[str, int], dict[str, Any]] = {}
    for name, kind, key, extra in (("sonarr", "tv", "series", "includeSeries"), ("radarr", "movie", "movie", "includeMovie")):
        data = _get(name, "/api/v3/queue", {"pageSize": "100", extra: "true"})
        for row in (data or {}).get("records", []) if isinstance(data, dict) else []:
            title = row.get(key) or {}
            if not title.get("id"):
                continue
            item = found.setdefault((kind, title["id"]), {
                "name": title.get("title") or "", "kind": kind, "tmdb_id": _as_int(title.get("tmdbId")),
                "poster": _art(title.get("images"), name, title["id"]).get("poster", ""), "size": 0, "left": 0, "eta": "", "problem": "",
                "open_app": name, "open_url": _arr_item_url(name, str(title.get("titleSlug") or ""), web.get(name, "")),
            })
            item["size"] += row.get("size") or 0
            item["left"] += row.get("sizeleft") or 0
            item["eta"] = item["eta"] or str(row.get("timeleft") or "")[:8]
            if row.get("trackedDownloadStatus") in ("warning", "error") or row.get("trackedDownloadState") in ("importBlocked", "importFailed"):
                messages = [m for status in row.get("statusMessages") or [] for m in status.get("messages") or []]
                item["problem"] = item["problem"] or (messages[0] if messages else row.get("errorMessage") or "Needs attention")
    out = []
    for item in found.values():
        size = item.pop("size")
        item["progress"] = (size - item.pop("left")) / size if size else None
        out.append(item)
    return out


def _queue_posters(name: str) -> dict[str, str]:
    """Poster per download id (lower case) in this app's queue; kept briefly, as the download list polls often."""
    hit = _QUEUE_POSTERS.get(name)
    if hit and time.monotonic() - hit[0] < _QUEUE_POSTER_TTL:
        return hit[1]
    key, extra = ("series", "includeSeries") if name == "sonarr" else ("movie", "includeMovie")
    posters: dict[str, str] = {}
    try:
        data = _get(name, "/api/v3/queue", {"pageSize": "500", extra: "true"})
        for row in (data or {}).get("records", []) if isinstance(data, dict) else []:
            title = row.get(key) or {}
            poster = _art(title.get("images"), name, title.get("id")).get("poster")
            if poster and row.get("downloadId"):
                posters[str(row["downloadId"]).lower()] = poster
    except Exception as exc:  # artwork must never take the download list down
        logger.debug("%s queue posters failed: %s", name, exc)
    _QUEUE_POSTERS[name] = (time.monotonic(), posters)
    return posters


def add_download_posters(items: list[dict[str, Any]], running: set[str]) -> None:
    """Give download client rows the poster Sonarr or Radarr has for them; other downloads keep their title."""
    posters: dict[str, str] = {}
    if items:
        for name in ("sonarr", "radarr"):
            if name in running:
                posters.update(_queue_posters(name))
    for item in items:
        # NZBGet: the arrs know a download by the "drone" parameter, not by NZBID.
        ident = str(item.pop("arr_id", "") or item.get("download_id") or "").lower()
        if ident in posters:
            item["poster"] = posters[ident]


def _seerr_get(path: str, params: dict[str, str]) -> Any:
    plugin = ApplicationCatalog().get("seerr")
    key = hp.get_application_api_key("seerr", plugin.config_dir) or ""
    data, _error = hp._fetch_json(
        f"http://127.0.0.1:{plugin.port}/api/v1/{path}",
        headers={"Content-Type": "application/json", "X-Api-Key": key}, params=params, timeout=8,
    )
    return data


def _ask_details(kind: str, tmdb: int) -> dict[str, Any]:
    """Title, poster and release date of a request, remembered for a while: they hardly change and Home asks every minute."""
    hit = _DETAILS.get((kind, tmdb))
    if hit and time.monotonic() - hit[0] < _LINK_TTL:
        return hit[1]
    plugin = ApplicationCatalog().get("seerr")
    key = hp.get_application_api_key("seerr", plugin.config_dir) or ""
    info = seerr_catalog_details(
        f"http://127.0.0.1:{plugin.port}/api/v1", {"Content-Type": "application/json", "X-Api-Key": key}, kind, tmdb)
    if info:
        _DETAILS[(kind, tmdb)] = (time.monotonic(), info)
    return info


def arrs_asks(web: dict[str, str], queue: list[dict[str, Any]], page: int = 1) -> tuple[list[dict[str, Any]], int, bool]:
    """One page of Seerr's requests, with how far each has come, the number waiting for you, and whether Seerr is out.

    The first page starts with every request that waits for a decision. A title that is not out yet says so
    instead of showing a stuck bar."""
    results: list[dict[str, Any]] = []
    waiting = 0
    if page == 1:
        pending = _seerr_get("request", {"take": "50", "skip": "0", "filter": "pending", "sort": "added"})
        results = (pending or {}).get("results", []) if isinstance(pending, dict) else []
        waiting = len(results)
    data = _seerr_get("request", {"take": str(_ASKS_PAGE), "skip": str((page - 1) * _ASKS_PAGE), "filter": "all", "sort": "added"})
    listed = (data or {}).get("results", []) if isinstance(data, dict) else []
    rows, seen, ids = [], set(), set()
    for row in results + listed:
        media = row.get("media") or {}
        ident = (media.get("mediaType"), media.get("tmdbId"))
        # Declined requests are not progress, and two people asking for one title see it once,
        # except that every decision still waiting on you stays.
        if row.get("status") == 3 or not ident[1] or row.get("id") in ids or (ident in seen and row.get("status") != 1):
            continue
        ids.add(row.get("id"))
        seen.add(ident)
        rows.append(row)
    progress = {(row["kind"], row["tmdb_id"]): row["progress"] for row in queue if row["tmdb_id"] and not row["problem"]}
    kinds = ["tv" if row["media"]["mediaType"] == "tv" else "movie" for row in rows]
    with ThreadPoolExecutor(max_workers=6) as pool:
        details = list(pool.map(lambda pair: _ask_details(pair[0], int(pair[1]["media"]["tmdbId"])), zip(kinds, rows)))
    out = []
    now = datetime.now(timezone.utc).date().isoformat()
    for row, kind, info in zip(rows, kinds, details):
        media = row["media"]
        tmdb = int(media["tmdbId"])
        done = row.get("status") == 5 or media.get("status") == 5
        release = (info.get("release") or "")[:10]
        pct = progress.get((kind, tmdb))
        state = "available" if done else "asked" if row.get("status") == 1 else (
            "unreleased" if release > now and pct is None else "approved")
        who = row.get("requestedBy") or {}
        out.append({
            "id": row.get("id"), "name": info.get("title") or f"{kind} {tmdb}", "kind": kind, "state": state,
            "state_label": "", "asked_by": who.get("displayName") or who.get("username") or "",
            "poster": info.get("poster") or "", "progress": None if done else pct, "release": release if state == "unreleased" else "",
            "tmdb_id": tmdb,
            "open_url": f"{web.get('seerr', '')}/{kind}/{tmdb}" if web.get("seerr") else "", "open_app": "seerr",
        })
    return out, waiting, not listed


def _link_for(row: dict[str, Any], host: str, scheme: str) -> tuple[str, str]:
    """Where a title opens in the media server; remembered for a while, as Home asks every minute."""
    key = (row["name"], row.get("tmdb_id"), host)
    hit = _LINKS.get(key)
    if hit and time.monotonic() - hit[0] < _LINK_TTL:
        return hit[1]
    link = _play_link({"name": row["name"], "tmdb_id": row.get("tmdb_id"), "year": row.get("year")}, host, scheme)
    _LINKS[key] = (time.monotonic(), link)
    return link


def _add_links(rows: list[dict[str, Any]], host: str, scheme: str) -> None:
    with ThreadPoolExecutor(max_workers=6) as pool:
        links = list(pool.map(lambda row: _link_for(row, host, scheme), rows))
    for row, (url, app) in zip(rows, links):
        if url:
            row["play_url"], row["play_app"] = url, app


def _web_urls(catalog: ApplicationCatalog, host: str, scheme: str) -> dict[str, str]:
    return {name: _app_web(catalog, name, host, scheme) for name in _ARRS if catalog.get(name).is_installed()}


def homepage_arrs_new(host: str = "127.0.0.1", scheme: str = "http", page: int = 2) -> dict[str, Any]:
    """A later page of what was just added, for the rail that loads as it scrolls."""
    items, done = arrs_new(_web_urls(ApplicationCatalog(), host, scheme), page)
    _add_links(items, host, scheme)
    return {"items": items, "done": done}


def _ask_links(asks: list[dict[str, Any]], host: str, scheme: str) -> None:
    """A request that is ready opens where you watch it."""
    _add_links([ask for ask in asks if ask["state"] == "available"], host, scheme)


def homepage_arrs_asks(host: str = "127.0.0.1", scheme: str = "http", page: int = 2) -> dict[str, Any]:
    """A later page of the requests, for the list that loads as it scrolls."""
    catalog = ApplicationCatalog()
    web = _web_urls(catalog, host, scheme)
    items, _waiting, done = arrs_asks(web, [], page)
    _ask_links(items, host, scheme)
    return {"items": items, "done": done}


def homepage_arrs_agenda(host: str = "127.0.0.1", scheme: str = "http", page: int = 1) -> dict[str, Any]:
    """A later four-week window of the agenda, counted from this Monday, for the strip that loads as it scrolls."""
    catalog = ApplicationCatalog()
    web = {name: _app_web(catalog, name, host, scheme) for name in ("sonarr", "radarr") if catalog.get(name).is_installed()}
    monday = date.today() - timedelta(days=date.today().weekday())
    start = monday + timedelta(days=28 * page)
    return {"items": arrs_calendar(web, start, start + timedelta(days=27)), "done": page >= _AGENDA_PAGES}


def homepage_arrs_soon(host: str = "127.0.0.1", scheme: str = "http", page: int = 1) -> dict[str, Any]:
    """A later two weeks of what is coming up, for the list that loads as it scrolls."""
    catalog = ApplicationCatalog()
    web = {name: _app_web(catalog, name, host, scheme) for name in ("sonarr", "radarr") if catalog.get(name).is_installed()}
    items, _total = arrs_soon(web, page)
    return {"items": items, "done": page >= _SOON_PAGES}


def homepage_arrs(host: str = "127.0.0.1", scheme: str = "http") -> dict[str, Any]:
    """The three widgets in one answer; a part whose app is missing or silent stays empty."""
    catalog = ApplicationCatalog()
    have = {name: catalog.get(name).is_installed() for name in _ARRS}
    out: dict[str, Any] = {"available": any(have.values()), "new": [], "soon": [], "asks": [], "waiting": 0, "links": {}, "queue": [], "counts": {}, "agenda": []}
    if not out["available"]:
        return out
    web = {name: _app_web(catalog, name, host, scheme) for name in _ARRS if have[name]}
    player = _preferred_player(catalog, hp._running_names())
    if player:
        web[player] = _app_web(catalog, player, host, scheme)
    arr_home = web.get("sonarr") or web.get("radarr") or ""
    out["links"] = {
        "new": {"url": web.get(player, "") or arr_home, "app": player or ("sonarr" if web.get("sonarr") else "radarr")},
        "soon": {"url": f"{web.get('sonarr') or web.get('radarr') or ''}/calendar", "app": "sonarr" if web.get("sonarr") else "radarr"},
        "asks": {"url": web.get("seerr", ""), "app": "seerr"},
    }
    if have["sonarr"] or have["radarr"]:
        out["new"], _done = arrs_new(web)
        out["soon"], upcoming = arrs_soon(web)
        # Four weeks from this Monday, for the agenda.
        monday = date.today() - timedelta(days=date.today().weekday())
        out["agenda"] = arrs_calendar(web, monday, monday + timedelta(days=27))
        out["queue"] = arrs_queue(web)
        today = date.today()
        out["counts"] = {"imported": sum(1 for row in out["new"] if (_when(row["date"]) or datetime.min.replace(tzinfo=timezone.utc)).astimezone().date() == today), "upcoming": upcoming}
        # Anything in the library opens where you watch it.
        _add_links(out["new"] + [item for item in out["soon"] if item["state"] == "in_library"], host, scheme)
    if have["seerr"]:
        out["asks"], out["waiting"], _done = arrs_asks(web, out.get("queue", []))
        counted, _error = hp._fetch_json(
            f"http://127.0.0.1:{ApplicationCatalog().get('seerr').port}/api/v1/request/count",
            headers={"X-Api-Key": hp.get_application_api_key("seerr", ApplicationCatalog().get("seerr").config_dir) or ""}, timeout=4)
        out.setdefault("counts", {})["running"] = (counted or {}).get("approved", 0) if isinstance(counted, dict) else 0
        _ask_links(out["asks"], host, scheme)
    return out
