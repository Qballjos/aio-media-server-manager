"""Home recently added and continue watching rows from Jellyfin and Plex, plus artwork."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

import requests

from core.crypto import secret_store
from core.homepage_shared import (
    _TIMEOUT,
    _as_int,
    _finish_source,
    _note,
    _when_sort_key,
    hp,
    logger,
)
from core.integrations.jellyfin import jellyfin_auth_headers
from core.integrations.plex import PlexClient


def homepage_recent(
    host: str, page: int, scheme: str = "http", media_type: str = ""
) -> dict[str, Any]:
    """Every Jellyfin show and movie, newest first, a page at a time; Home's rail loads these as it scrolls."""
    notes: list[dict[str, Any]] = []
    items = _collect_jellyfin_titles(
        hp.ApplicationCatalog(),
        hp._running_names(),
        notes,
        host,
        scheme,
        page,
        media_type,
    )
    error = next((note["detail"] for note in notes if note["state"] == "error"), None)
    return {"page": page, "items": items, "error": error}


def homepage_art(
    source: str,
    item_id: str,
    image: str = "Primary",
    fill_width: int = 240,
    fill_height: int = 360,
) -> tuple[bytes | None, str]:
    """Artwork for poster rails and TV cards; callers select a bounded shape through the API."""
    catalog = hp.ApplicationCatalog()
    running = hp._running_names()
    ident = (item_id or "").strip()
    if not ident:
        return None, ""
    if source == "jellyfin" and catalog.has("jellyfin") and "jellyfin" in running:
        plugin = catalog.get("jellyfin")
        key = hp.get_application_api_key("jellyfin", plugin.config_dir)
        base = f"http://127.0.0.1:{plugin.port}/Items/{quote(ident, safe='')}/Images/"
        body, ctype, error = hp._fetch_bytes(
            base + image,
            headers=jellyfin_auth_headers(key),
            params={
                "fillWidth": str(fill_width),
                "fillHeight": str(fill_height),
                "quality": "90",
            },
        )
        if error == "HTTP 404" and image in ("Backdrop", "Thumb"):
            # Keep a full-resolution poster when this title has no landscape art.
            body, ctype, _error = hp._fetch_bytes(
                base + "Primary",
                headers=jellyfin_auth_headers(key),
                params={"maxWidth": str(fill_width), "quality": "90"},
            )
        return body, ctype
    if source == "plex" and catalog.has("plex") and "plex" in running:
        plugin = catalog.get("plex")
        client = PlexClient(port=plugin.port, config_dir=plugin.config_dir)
        kind = {"Backdrop": "art", "Logo": "clearLogo"}.get(image, "thumb")
        path = f"/library/metadata/{quote(ident, safe='')}/{kind}"
        url = f"{client.base_url}{path}"
        params = {"width": str(fill_width), "height": str(fill_height)}
        if image == "Backdrop" and fill_width <= 256:
            # Plex ignores a size on the picture itself; its transcoder makes the thumbnail.
            url = f"{client.base_url}/photo/:/transcode"
            params = {"url": path, "minSize": "1", **params}
        body, ctype, _err = hp._fetch_bytes(url, headers=client._headers(), params=params)
        return body, ctype
    return None, ""


_RECENT_FIELDS = ("source", "title", "detail", "when", "poster", "url")
_JELLYFIN_RECENT_PAGE = 200
_JELLYFIN_RECENT_MAX = 2000
_JELLYFIN_TITLES_PAGE = 20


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
    public["mediaType"] = (
        "tv"
        if kind in ("season", "episode", "show")
        else "movie" if kind == "movie" else ""
    )
    return public


def _episode_numbers(items: list[dict[str, Any]]) -> list[int]:
    nums = sorted(
        {num for item in items if (num := _as_int(item.get("_episode"))) is not None}
    )
    return nums


def _is_full_season_add(items: list[dict[str, Any]]) -> bool:
    nums = _episode_numbers(items)
    if len(nums) < 2:
        return False
    child = next(
        (
            count
            for item in items
            if (count := _as_int(item.get("_child_count"))) is not None
        ),
        None,
    )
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
        tile = _public_recent(
            newest
        )  # one new episode keeps its "S01E05 Name" detail for the tooltip
        season, episode = _as_int(newest.get("_season")), _as_int(
            newest.get("_episode")
        )
        if season is not None and episode is not None:
            tile["seasonNumber"], tile["episodeFrom"], tile["episodeTo"] = (
                season,
                episode,
                episode,
            )
        return tile
    tile = _public_recent(newest)
    seasons = sorted(
        {
            season
            for item in group
            if (season := _as_int(item.get("_season"))) is not None
        }
    )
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
        numbers = _episode_numbers(episodes)
        tile["episodeCount"] = count
        tile["episodeFrom"], tile["episodeTo"] = numbers[0], numbers[-1]
    if native:
        tile["url"] = native.get("url") or tile["url"]
    else:
        tile["url"] = _relink(
            newest,
            next((str(e["_season_id"]) for e in episodes if e.get("_season_id")), ""),
        )
    return tile


def collapse_recent_series(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One tile per series: its new seasons and episodes fold into one; movies stay as they are."""
    series: dict[tuple[str, str], list[dict[str, Any]]] = {}
    public: list[dict[str, Any]] = []
    for item in items:
        if item.get("_kind") in ("season", "episode"):
            key = (
                str(item.get("source") or ""),
                str(item.get("_series_id") or item.get("title") or ""),
            )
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
            "poster": (
                f"/api/homepage/art?source=jellyfin&item_id={quote(poster_id, safe='')}"
                if poster_id
                else ""
            ),
            "url": (
                f"{web}/web/#/details?id={quote(item_id, safe='')}" if item_id else ""
            ),
            "_kind": "season",
            "_series_id": series_id,
            "_season": season,
            "_season_id": item_id,
            "_child_count": _as_int(
                row.get("ChildCount") or row.get("RecursiveItemCount")
            ),
        }
    if kind == "Episode":
        season = _as_int(row.get("ParentIndexNumber"))
        episode = _as_int(row.get("IndexNumber"))
        ep = (
            f"S{season:02d}E{episode:02d}"
            if season is not None and episode is not None
            else ""
        )
        poster_id = series_id or item_id
        return {
            "source": "jellyfin",
            "title": row.get("SeriesName") or row.get("Name") or "Episode",
            "detail": " ".join(part for part in (ep, row.get("Name") or "") if part),
            "when": str(row.get("DateCreated") or "")[:16],
            "poster": (
                f"/api/homepage/art?source=jellyfin&item_id={quote(poster_id, safe='')}"
                if poster_id
                else ""
            ),
            "url": (
                f"{web}/web/#/details?id={quote(item_id, safe='')}" if item_id else ""
            ),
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
        "poster": (
            f"/api/homepage/art?source=jellyfin&item_id={quote(poster_id, safe='')}"
            if poster_id
            else ""
        ),
        "url": f"{web}/web/#/details?id={quote(item_id, safe='')}" if item_id else "",
        "_kind": "show" if kind == "Series" else "movie",
        "_id": item_id,
    }


def homepage_resume() -> dict[str, Any]:
    """Jellyfin resume/next-up through AIO; only display metadata leaves the manager."""
    catalog = hp.ApplicationCatalog()
    key = secret_store.get_secret("jellyfin_api_key")
    if not key or not catalog.has("jellyfin") or "jellyfin" not in hp._running_names():
        return {"items": []}
    plugin = catalog.get("jellyfin")
    base = f"http://127.0.0.1:{plugin.port}"
    headers = jellyfin_auth_headers(key)
    users, error = hp._fetch_json(base + "/Users", headers=headers)
    if error or not isinstance(users, list):
        return {"items": []}
    buckets = []
    fields = {
        "Id",
        "Name",
        "Type",
        "SeriesName",
        "SeriesId",
        "ParentIndexNumber",
        "IndexNumber",
        "ProductionYear",
    }
    for user in users[:16]:
        user_id = str(user.get("Id", "")) if isinstance(user, dict) else ""
        if not re.fullmatch(r"[a-fA-F0-9-]{32,36}", user_id):
            continue
        rows = []
        for path in (f"/Users/{user_id}/Items/Resume", "/Shows/NextUp"):
            data, error = hp._fetch_json(
                base + path,
                headers=headers,
                params={
                    "userId": user_id,
                    "Limit": 24,
                    "Fields": "ProductionYear,SeriesName",
                },
            )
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
    catalog: hp.ApplicationCatalog,
    running: set[str],
    notes: list[dict[str, Any]],
    host: str,
    scheme: str = "http",
    *,
    read_only: bool = False,
) -> list[dict[str, Any]]:
    if not hp._source_ready(
        catalog, running, "jellyfin", "recent", notes, need_key=not read_only
    ):
        return []
    plugin = catalog.get("jellyfin")
    key = (
        secret_store.get_secret("jellyfin_api_key")
        if read_only
        else hp.get_application_api_key("jellyfin", plugin.config_dir)
    )
    if read_only and not key:
        _note(notes, "recent", "jellyfin", "error", "stored API key unavailable")
        return []
    web = hp._web_url(plugin.name, plugin.port, host, scheme)
    items: list[dict[str, Any]] = []
    data, error = None, None
    # A whole series added at once fills page after page with its episodes; keep paging until
    # there are enough tiles. ponytail: capped at _JELLYFIN_RECENT_MAX rows (10 requests).
    for start in range(
        0,
        (
            min(_JELLYFIN_RECENT_MAX, 2 * _JELLYFIN_RECENT_PAGE)
            if read_only
            else _JELLYFIN_RECENT_MAX
        ),
        _JELLYFIN_RECENT_PAGE,
    ):
        page, page_error = hp._fetch_json(
            f"http://127.0.0.1:{plugin.port}/Items",
            headers=jellyfin_auth_headers(key),
            params={
                "Recursive": "true",
                "SortBy": "DateCreated",
                "SortOrder": "Descending",
                "IncludeItemTypes": "Movie,Episode,Season",
                "IsMissing": "false",  # Jellyfin's placeholder episodes get a fresh DateCreated on every refresh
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
        items.extend(
            _jellyfin_recent_row(row, web)
            for row in rows
            if isinstance(row, dict) and row.get("LocationType") != "Virtual"
        )
        if (
            len(rows) < _JELLYFIN_RECENT_PAGE
            or len(collapse_recent_series(items)) >= 20
        ):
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
    catalog: hp.ApplicationCatalog,
    running: set[str],
    notes: list[dict[str, Any]],
    host: str,
    scheme: str = "http",
    page: int = 1,
    media_type: str = "",
) -> list[dict[str, Any]]:
    """One tile per show or movie, by when it entered the library (a show's episodes don't count)."""
    if not hp._source_ready(
        catalog, running, "jellyfin", "recent", notes, need_key=True
    ):
        return []
    plugin = catalog.get("jellyfin")
    data, error = hp._fetch_json(
        f"http://127.0.0.1:{plugin.port}/Items",
        headers=jellyfin_auth_headers(
            hp.get_application_api_key("jellyfin", plugin.config_dir)
        ),
        params={
            "Recursive": "true",
            # DateLastContentAdded would follow a show's newest episode, but movies lack it and sort by name.
            "SortBy": "DateCreated,SortName",
            "SortOrder": "Descending",
            "IncludeItemTypes": (
                "Movie"
                if media_type == "movie"
                else "Series" if media_type == "tv" else "Series,Movie"
            ),
            "StartIndex": str((page - 1) * _JELLYFIN_TITLES_PAGE),
            "Limit": str(_JELLYFIN_TITLES_PAGE),
            "Fields": "DateCreated,ProductionYear",
        },
    )
    rows = data.get("Items") if isinstance(data, dict) else None
    web = hp._web_url(plugin.name, plugin.port, host, scheme)
    items = [
        _public_recent(_jellyfin_recent_row(row, web))
        for row in rows or []
        if isinstance(row, dict)
    ]
    return _finish_source(
        notes,
        "recent",
        "jellyfin",
        items,
        error or (None if isinstance(rows, list) else "unexpected items payload"),
        "no more titles",
    )


def _collect_plex_recent(
    catalog: hp.ApplicationCatalog,
    running: set[str],
    notes: list[dict[str, Any]],
    host: str,
    scheme: str = "http",
) -> list[dict[str, Any]]:
    if not hp._source_ready(catalog, running, "plex", "recent", notes):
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
            return _finish_source(
                notes, "recent", "plex", [], f"HTTP {resp.status_code}", ""
            )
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
                        "when": str(
                            row.get("addedAt") or row.get("originallyAvailableAt") or ""
                        ),
                        "poster": (
                            f"/api/homepage/art?source=plex&item_id={quote(poster_id, safe='')}"
                            if poster_id
                            else ""
                        ),
                        "url": (
                            f"{hp._web_url(plugin.name, plugin.port, host, scheme)}/web/index.html#!/server/library/metadata/{quote(item_key, safe='')}"
                            if item_key
                            else ""
                        ),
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
                ep = (
                    f"S{season:02d}E{episode:02d}"
                    if season is not None and episode is not None
                    else ""
                )
                poster_id = series_id or item_key
                items.append(
                    {
                        "source": "plex",
                        "title": row.get("grandparentTitle")
                        or row.get("title")
                        or "Episode",
                        "detail": " ".join(
                            part for part in (ep, row.get("title") or "") if part
                        ),
                        "when": str(
                            row.get("addedAt") or row.get("originallyAvailableAt") or ""
                        ),
                        "poster": (
                            f"/api/homepage/art?source=plex&item_id={quote(poster_id, safe='')}"
                            if poster_id
                            else ""
                        ),
                        "url": (
                            f"{hp._web_url(plugin.name, plugin.port, host, scheme)}/web/index.html#!/server/library/metadata/{quote(item_key, safe='')}"
                            if item_key
                            else ""
                        ),
                        "_kind": "episode",
                        "_series_id": series_id,
                        "_season": season,
                        "_episode": episode,
                        "_season_id": str(row.get("parentRatingKey") or ""),
                        "_child_count": _as_int(
                            row.get("parentLeafCount") or row.get("leafCount")
                        ),
                    }
                )
                continue
            poster_id = str(row.get("grandparentRatingKey") or item_key)
            items.append(
                {
                    "source": "plex",
                    "title": row.get("title") or "Item",
                    "detail": str(row.get("year") or kind),
                    "when": str(
                        row.get("addedAt") or row.get("originallyAvailableAt") or ""
                    ),
                    "poster": (
                        f"/api/homepage/art?source=plex&item_id={quote(poster_id, safe='')}"
                        if poster_id
                        else ""
                    ),
                    "url": (
                        f"{hp._web_url(plugin.name, plugin.port, host, scheme)}/web/index.html#!/server/library/metadata/{quote(item_key, safe='')}"
                        if item_key
                        else ""
                    ),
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
