"""Home calendar: Sonarr and Radarr releases (or HolyArrs when they are absent), linked to Jellyfin or Plex for playback."""

from __future__ import annotations

from calendar import monthrange
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any
from urllib.parse import quote

import requests

from core.homepage_shared import (
    _app_web,
    _arr_headers,
    _as_int,
    _finish_source,
    _iso_when,
    hp,
    logger,
)
from core.integrations.holyarrs import HolyarrsClient, HolyarrsError
from core.integrations.jellyfin import jellyfin_auth_headers
from core.integrations.plex import PlexClient

# HolyArrs calendar requests are cut into windows this long.
_HOLYARRS_WINDOW_DAYS = 31
# Slot states that already hold a file.
_HOLYARRS_HAVE_FILE = {"in_library", "better_wanted"}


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


def _installed(catalog: hp.ApplicationCatalog, name: str) -> bool:
    return catalog.has(name) and catalog.get(name).is_installed()


def homepage_calendar(host: str, scheme: str, start: date, end: date) -> dict[str, Any]:
    catalog = hp.ApplicationCatalog()
    running = hp._running_names()
    sonarr_notes: list[dict[str, Any]] = []
    radarr_notes: list[dict[str, Any]] = []
    holyarrs_notes: list[dict[str, Any]] = []
    # HolyArrs replaces Sonarr and Radarr; its dates only count when neither is installed.
    holyarrs_only = _installed(catalog, "holyarrs") and not (
        _installed(catalog, "sonarr") or _installed(catalog, "radarr")
    )
    with ThreadPoolExecutor(max_workers=4) as pool:
        sonarr = pool.submit(
            _collect_sonarr_calendar, catalog, running, start, end, sonarr_notes
        )
        radarr = pool.submit(
            _collect_radarr_calendar, catalog, running, start, end, radarr_notes
        )
        holyarrs = (
            pool.submit(
                _collect_holyarrs_calendar,
                catalog,
                running,
                start,
                end,
                _app_web(catalog, "holyarrs", host, scheme),
                holyarrs_notes,
            )
            if holyarrs_only
            else None
        )
        play = pool.submit(
            _collect_play_index, catalog, running, host, scheme, start, end
        )
        rows = sonarr.result() + radarr.result()
        if holyarrs is not None:
            rows += holyarrs.result()
        items = _link_calendar(rows, catalog, host, scheme, play.result())
    return {
        "items": items,
        "widgets": sonarr_notes + radarr_notes + holyarrs_notes,
    }


def _date_windows(start: date, end: date, days: int = _HOLYARRS_WINDOW_DAYS):
    """Consecutive (from, to) date pairs of at most ``days`` days covering start..end."""
    cursor = start
    while cursor <= end:
        stop = min(end, cursor + timedelta(days=days - 1))
        yield cursor, stop
        cursor = stop + timedelta(days=1)


def _collect_holyarrs_calendar(
    catalog: hp.ApplicationCatalog,
    running: set[str],
    start: date,
    end: date,
    web: str,
    notes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not hp._source_ready(catalog, running, "holyarrs", "calendar", notes):
        return []
    plugin = catalog.get("holyarrs")
    rows: list[Any] = []
    error: str | None = None
    try:
        api = HolyarrsClient(port=plugin.port)
        for window_start, window_end in _date_windows(start, end):
            payload = api.request(
                "GET",
                f"calendar?from={window_start.isoformat()}&to={window_end.isoformat()}",
                timeout=10,
            )
            dates = payload.get("dates") if isinstance(payload, dict) else None
            if not isinstance(dates, list):
                error = "unexpected calendar payload"
                break
            rows.extend(dates)
    except HolyarrsError as exc:
        error = str(exc)[:180]
    return _finish_source(
        notes,
        "calendar",
        "holyarrs",
        _parse_holyarrs_calendar(rows, web),
        error,
        "calendar is empty in this window",
    )


def _parse_holyarrs_calendar(rows: Any, web: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if not isinstance(rows, list):
        return items
    base = (web or "").rstrip("/")
    for row in rows:
        if not isinstance(row, dict):
            continue
        title = str(row.get("name") or "").strip() or "Title"
        kind = "movie" if row.get("kind") == "movie" else "episode"
        season = _as_int(row.get("season"))
        episode = _as_int(row.get("episode"))
        if kind == "movie":
            detail = str(row.get("year") or "")
        else:
            code = (
                f"S{season:02d}E{episode:02d}"
                if season is not None and episode is not None
                else ""
            )
            detail = " ".join(
                part for part in (code, str(row.get("episode_name") or "")) if part
            )
        title_id = _as_int(row.get("title_id"))
        url = f"{base}/library/{title_id}" if base and title_id else (
            f"{base}/calendar" if base else ""
        )
        items.append(
            {
                "source": "holyarrs",
                "kind": kind,
                "title": title,
                "detail": detail,
                "when": _iso_when(row.get("date")),
                "has_file": str(row.get("state") or "") in _HOLYARRS_HAVE_FILE,
                "_url": url,
                "_episode_tvdb": None,
                "_season": season,
                "_episode": episode,
                "_tmdb": _as_int(row.get("tmdb")),
                "_year": _as_int(row.get("year")),
                "_title_key": title.lower(),
            }
        )
    return items


def _collect_sonarr_calendar(
    catalog: hp.ApplicationCatalog,
    running: set[str],
    start: date,
    end: date,
    notes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not hp._source_ready(
        catalog, running, "sonarr", "calendar", notes, need_key=True
    ):
        return []
    plugin = catalog.get("sonarr")
    data, error = hp._fetch_json(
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
        ep = (
            f"S{season:02d}E{episode:02d}"
            if season is not None and episode is not None
            else ""
        )
        milestones = []
        if episode == 1 and season is not None and season > 0:
            milestones.append("series-premiere" if season == 1 else "season-premiere")
        finale_type = row.get("finaleType")
        if finale_type in ("season", "series", "midseason"):
            milestones.append(f"{finale_type}-finale")
        items.append(
            {
                "source": "sonarr",
                "kind": "episode",
                "title": title,
                "detail": " ".join(
                    part for part in (ep, row.get("title") or "") if part
                ),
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
    catalog: hp.ApplicationCatalog,
    running: set[str],
    start: date,
    end: date,
    notes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not hp._source_ready(
        catalog, running, "radarr", "calendar", notes, need_key=True
    ):
        return []
    plugin = catalog.get("radarr")
    data, error = hp._fetch_json(
        f"http://127.0.0.1:{plugin.port}/api/v3/calendar",
        headers=_arr_headers("radarr", plugin.config_dir),
        params={
            "start": start.isoformat(),
            "end": f"{end.isoformat()}T23:59:59.999999Z",
            "unmonitored": "false",
        },
    )
    return _finish_source(
        notes,
        "calendar",
        "radarr",
        [
            item
            for item in _parse_radarr_calendar(data)
            if start.isoformat() <= item["when"][:10] <= end.isoformat()
        ],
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
        # Cinema dates are never shown; use the earlier of the digital and physical releases.
        dates = [
            str(row[key])
            for key in ("digitalRelease", "physicalRelease")
            if row.get(key)
        ]
        if not dates:
            continue
        when = min(dates, key=lambda value: _iso_when(value))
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


def _preferred_player(catalog: hp.ApplicationCatalog, running: set[str]) -> str:
    """Jellyfin when it is up, otherwise Plex. One media server is the playback connection."""
    if (
        "jellyfin" in running
        and catalog.has("jellyfin")
        and catalog.get("jellyfin").is_installed()
        and hp.get_application_api_key("jellyfin", catalog.get("jellyfin").config_dir)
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
    catalog: hp.ApplicationCatalog,
    host: str,
    scheme: str,
    start: date,
    end: date,
) -> dict[str, Any]:
    plugin = catalog.get("jellyfin")
    web = hp._web_url(plugin.name, plugin.port, host, scheme)
    index = _empty_play_index("jellyfin", web)
    key = hp.get_application_api_key("jellyfin", plugin.config_dir)
    start_at = 0
    while start_at < 2000:
        data, error = hp._fetch_json(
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
                    index["movies_by_title"][
                        (title_key, _as_int(row.get("ProductionYear")))
                    ] = item_id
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
    catalog: hp.ApplicationCatalog,
    host: str,
    scheme: str,
) -> dict[str, Any]:
    plugin = catalog.get("plex")
    web = hp._web_url(plugin.name, plugin.port, host, scheme)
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
                params={
                    **params,
                    "X-Plex-Container-Start": "0",
                    "X-Plex-Container-Size": "400",
                },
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
                    index["movies_by_title"][
                        (title_key, _as_int(row.get("year")))
                    ] = item_id
    return index


def _collect_play_index(
    catalog: hp.ApplicationCatalog,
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
            item_id = index["movies_by_title"].get(
                (item.get("_title_key"), item.get("_year"))
            )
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
    catalog: hp.ApplicationCatalog,
    host: str,
    scheme: str,
    index: dict[str, Any],
) -> list[dict[str, Any]]:
    """Point each release at its *Arr page. A downloaded one also points at the media server."""
    webs = {
        name: _app_web(catalog, name, host, scheme) for name in ("sonarr", "radarr")
    }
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
            "url": str(item.get("_url") or "")
            or _arr_item_url(source, str(item.get("_slug") or ""), webs.get(source, "")),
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
