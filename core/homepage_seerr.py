"""Home Seerr rows: requests, trending, title details and request submission."""

from __future__ import annotations

import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlparse

import requests

from core.homepage_shared import (
    _TIMEOUT,
    _as_int,
    _finish_source,
    _http_error_detail,
    hp,
    logger,
)


def homepage_title(
    host: str, scheme: str, media_type: str, media_id: int
) -> dict[str, Any]:
    """Overview, ratings, seasons and trailer for one Seerr title, for the title card."""
    catalog = hp.ApplicationCatalog()
    running = hp._running_names()
    media_type = str(media_type or "").strip().lower()
    if media_type in {"series", "show", "tv"}:
        media_type = "tv"
    if media_type not in {"movie", "tv"} or int(media_id or 0) <= 0:
        return {"ok": False, "detail": "Unknown title."}
    if not (
        catalog.has("seerr")
        and catalog.get("seerr").is_installed()
        and "seerr" in running
    ):
        return {"ok": False, "detail": "Seerr is not installed or not running."}
    plugin = catalog.get("seerr")
    headers = {
        "Content-Type": "application/json",
        "X-Api-Key": hp.get_application_api_key("seerr", plugin.config_dir) or "",
    }
    kind = "tv" if media_type == "tv" else "movie"
    base = f"http://127.0.0.1:{plugin.port}/api/v1/{kind}/{int(media_id)}"
    # Ratings scrape Rotten Tomatoes and IMDb and can sit open long after the title itself is back.
    # Leaving the pool without waiting means that scrape cannot hold the dialog response.
    pool = ThreadPoolExecutor(max_workers=2)
    try:
        fut_detail = pool.submit(hp._fetch_json, base, headers=headers, timeout=6)
        # Films have Rotten Tomatoes and IMDb together; series only have Rotten Tomatoes, not nested.
        ratings_path = "ratingscombined" if kind == "movie" else "ratings"
        fut_ratings = pool.submit(
            hp._fetch_json, f"{base}/{ratings_path}", headers=headers, timeout=3
        )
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
        detail = (
            f"Seerr did not return this title ({error})."
            if error
            else "Seerr did not return this title."
        )
        return {"ok": False, "detail": detail}
    poster = data.get("posterPath") or ""
    year = str(data.get("releaseDate") or data.get("firstAirDate") or "")[:4]
    vote_count = _as_int(data.get("voteCount"))
    path = f"tv/{int(media_id)}" if media_type == "tv" else f"movie/{int(media_id)}"
    status = seerr_media_status(data)
    ratings = ratings if isinstance(ratings, dict) else {}
    rt = ratings.get("rt") if kind == "movie" else ratings
    rt = rt if isinstance(rt, dict) else {}
    imdb = ratings.get("imdb") if isinstance(ratings.get("imdb"), dict) else {}
    backdrop = data.get("backdropPath") or ""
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
        "backdrop": f"https://image.tmdb.org/t/p/w1280{backdrop}" if backdrop else "",
        "genres": [
            str(genre["name"])
            for genre in data.get("genres") or []
            if isinstance(genre, dict) and genre.get("name")
        ][:4],
        "runtime": _as_int(data.get("runtime")) if media_type == "movie" else 0,
        "endYear": str(data.get("lastAirDate") or "")[:4],
        "continuing": bool(data.get("inProduction")),
        "seasons": _season_rows(data) if media_type == "tv" else [],
        "url": f"{hp._web_url(plugin.name, plugin.port, host, scheme)}/{path}",
        "status": status,
        "can_request": status in {"missing", "partial", "deleted"},
    }


def _season_rows(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Every season of a series with its state. Specials only count when there is nothing else."""
    info = data.get("mediaInfo") if isinstance(data.get("mediaInfo"), dict) else {}
    held = {
        row.get("seasonNumber"): row.get("status")
        for row in info.get("seasons") or []
        if isinstance(row, dict)
    }
    pending: set[int] = set()
    approved: set[int] = set()
    for request in info.get("requests") or []:
        if not isinstance(request, dict) or request.get("is4k"):
            continue
        target = {1: pending, 2: approved}.get(request.get("status"))
        if target is not None:
            target.update(
                row.get("seasonNumber")
                for row in request.get("seasons") or []
                if isinstance(row, dict)
            )
    rows = []
    for season in data.get("seasons") or []:
        if not isinstance(season, dict) or type(season.get("seasonNumber")) is not int:
            continue
        number = season["seasonNumber"]
        media = held.get(number)
        if media == 5:
            state = "library"
        elif media == 4:
            state = "partial"
        elif media == 3 or number in approved:
            state = "coming"
        elif media == 2 or number in pending:
            state = "requested"
        else:
            state = ""
        rows.append(
            {
                "number": number,
                "year": str(season.get("airDate") or "")[:4],
                "episodes": _as_int(season.get("episodeCount")),
                "state": state,
            }
        )
    return [row for row in rows if row["number"] > 0] or rows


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
    items = _collect_seerr_trending(
        hp.ApplicationCatalog(), hp._running_names(), notes, host, scheme, page
    )
    error = next((note["detail"] for note in notes if note["state"] == "error"), None)
    return {"page": page, "items": items, "error": error}


_TOP_COUNT = 10
_TOP_MAX_PAGES = 5
_IN_LIBRARY = {"available", "partial"}


def homepage_trending_top(
    host: str, scheme: str = "http", *, links: bool = True
) -> dict[str, list[dict[str, Any]]]:
    """This week's top ten films and top ten series from Seerr, in rank order, whatever their status.

    With ``links``, titles already in the library get ``play_url``/``play_app`` where the media server has them.
    Anything that fails leaves the lists as far as they got, never an error.
    """
    empty: dict[str, list[dict[str, Any]]] = {"movie": [], "tv": []}
    catalog = hp.ApplicationCatalog()
    running = hp._running_names()
    if not hp._source_ready(catalog, running, "seerr", "top10", [], need_key=True):
        return empty
    plugin = catalog.get("seerr")
    key = hp.get_application_api_key("seerr", plugin.config_dir) or ""
    headers = {"Content-Type": "application/json", "X-Api-Key": key}
    found: dict[str, list[dict[str, Any]]] = {"movie": [], "tv": []}
    seen: set[tuple[str, int]] = set()
    for page in range(1, _TOP_MAX_PAGES + 1):
        data, error = hp._fetch_json(
            f"http://127.0.0.1:{plugin.port}/api/v1/discover/trending",
            headers=headers,
            params={"page": str(page), "mediaType": "all", "timeWindow": "week"},
        )
        rows = data.get("results") if isinstance(data, dict) else None
        if error or not isinstance(rows, list) or not rows:
            break
        for row in rows:
            card = _trending_card(plugin, row, host, scheme)
            if card is None or len(found[card["mediaType"]]) >= _TOP_COUNT:
                continue
            ident = (card["mediaType"], card["mediaId"])
            if ident in seen:
                continue
            seen.add(ident)
            found[card["mediaType"]].append(card)
        if all(len(cards) >= _TOP_COUNT for cards in found.values()):
            break
    if links:
        _add_top_links(found, host, scheme)
    return found


def _add_top_links(
    found: dict[str, list[dict[str, Any]]], host: str, scheme: str
) -> None:
    """Media server links for the titles in the library. A failed lookup just leaves a title without one."""
    from core.homepage_holyarrs import _play_link

    jobs = [
        card
        for cards in found.values()
        for card in cards
        if card["status"] in _IN_LIBRARY
    ]
    if not jobs:
        return

    def lookup(card: dict[str, Any]) -> tuple[str, str]:
        year = str(card.get("detail") or "")
        row = {
            "name": card["title"],
            "tmdb_id": card["mediaId"],
            "year": int(year) if year.isdigit() else None,
        }
        try:
            return _play_link(row, host, scheme)
        except Exception as exc:  # fail soft: the title simply has no link
            logger.debug("Top 10 media server link failed: %s", exc)
            return "", ""

    with ThreadPoolExecutor(max_workers=6) as pool:
        links = list(pool.map(lookup, jobs))
    for card, (url, app) in zip(jobs, links):
        if url:
            card["play_url"], card["play_app"] = url, app


def homepage_request(payload: dict[str, Any]) -> dict[str, Any]:
    catalog = hp.ApplicationCatalog()
    running = hp._running_names()
    if not (
        catalog.has("seerr")
        and catalog.get("seerr").is_installed()
        and "seerr" in running
    ):
        return {"ok": False, "detail": "Seerr is not installed or not running."}
    media_type = (
        str(payload.get("mediaType") or payload.get("media_type") or "").strip().lower()
    )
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
    # An empty list is a choice too: it removes the server's default tags.
    if isinstance(payload.get("tags"), list):
        body["tags"] = payload["tags"]
    plugin = catalog.get("seerr")
    key = hp.get_application_api_key("seerr", plugin.config_dir)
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
            hp.clear_homepage_snapshot_cache()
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
    catalog = hp.ApplicationCatalog()
    running = hp._running_names()
    if not (
        catalog.has("seerr")
        and catalog.get("seerr").is_installed()
        and "seerr" in running
    ):
        return {
            **empty,
            "ok": False,
            "detail": "Seerr is not installed or not running.",
        }
    plugin = catalog.get("seerr")
    headers = {"Content-Type": "application/json"}
    key = hp.get_application_api_key("seerr", plugin.config_dir)
    if key:
        headers["X-Api-Key"] = key
    service = "radarr" if media_type == "movie" else "sonarr"
    rows, error = hp._fetch_json(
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
        detail, _detail_error = hp._fetch_json(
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
                "activeTags": row.get("activeTags") or [],
                "tags": [
                    {"id": tag["id"], "name": str(tag.get("label") or "")}
                    for tag in source.get("tags") or []
                    if isinstance(tag, dict) and type(tag.get("id")) is int and tag.get("label")
                ],
                "languages": _named_options(source.get("languageProfiles")),
            }
        )
    servers.sort(key=lambda item: (not item["isDefault"], item["name"].lower()))
    return {**empty, "needsChoice": _request_needs_choice(servers), "servers": servers}


def _collect_seerr_requests(
    catalog: hp.ApplicationCatalog,
    running: set[str],
    notes: list[dict[str, Any]],
    host: str,
    scheme: str = "http",
) -> list[dict[str, Any]]:
    if not hp._source_ready(
        catalog, running, "seerr", "requests", notes, need_key=True
    ):
        return []
    plugin = catalog.get("seerr")
    key = hp.get_application_api_key("seerr", plugin.config_dir) or ""
    headers = {"Content-Type": "application/json", "X-Api-Key": key}
    data, error = hp._fetch_json(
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
    rows = [
        row
        for row in rows
        if isinstance(row, dict) and _seerr_request_visible(row, cutoff)
    ]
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
    catalog: hp.ApplicationCatalog,
    running: set[str],
    notes: list[dict[str, Any]],
    host: str,
    scheme: str = "http",
    page: int = 1,
) -> list[dict[str, Any]]:
    if not hp._source_ready(
        catalog, running, "seerr", "trending", notes, need_key=True
    ):
        return []
    plugin = catalog.get("seerr")
    key = hp.get_application_api_key("seerr", plugin.config_dir) or ""
    headers = {"Content-Type": "application/json", "X-Api-Key": key}
    data, error = hp._fetch_json(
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
            error
            or (None if isinstance(data, dict) else "unexpected trending payload"),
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


def _trending_card(
    plugin: Any, row: Any, host: str, scheme: str = "http"
) -> dict[str, Any] | None:
    """One Seerr trending row as a Home card; None for anything that is not a film or series."""
    if not isinstance(row, dict):
        return None
    media_type = str(row.get("mediaType") or "").lower()
    if media_type not in {"movie", "tv"}:
        return None
    try:
        media_id = int(row.get("id") or 0)
    except (TypeError, ValueError):
        media_id = 0
    if media_id <= 0:
        return None
    title = row.get("title") or row.get("name") or f"{media_type} {media_id}"
    poster = row.get("posterPath") or ""
    backdrop = row.get("backdropPath") or ""
    year = str(row.get("releaseDate") or row.get("firstAirDate") or "")[:4]
    status = seerr_media_status(row)
    path = f"tv/{media_id}" if media_type == "tv" else f"movie/{media_id}"
    vote_count = _as_int(row.get("voteCount"))
    return {
        "source": "seerr",
        "title": title,
        "detail": year or ("TV" if media_type == "tv" else "Movie"),
        "overview": " ".join(str(row.get("overview") or "").split())[:4000],
        "voteAverage": (
            _score_10(row.get("voteAverage")) if vote_count else None
        ),
        "poster": f"https://image.tmdb.org/t/p/w185{poster}" if poster else "",
        "backdrop": (
            f"https://image.tmdb.org/t/p/w1280{backdrop}" if backdrop else ""
        ),
        "url": f"{hp._web_url(plugin.name, plugin.port, host, scheme)}/{path}",
        "mediaType": media_type,
        "mediaId": media_id,
        "status": status,
        "can_request": status in {"missing", "partial", "deleted"},
    }


def _seerr_trending_cards(
    plugin: Any, rows: list[Any], host: str, scheme: str = "http"
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for row in rows:
        card = _trending_card(plugin, row, host, scheme)
        if card is None:
            continue
        ident = (card["mediaType"], card["mediaId"])
        if ident in seen:
            continue
        seen.add(ident)
        items.append(card)
        if len(items) >= 20:
            break
    return items


_REQUEST_DONE_DAYS = 30


def _seerr_request_visible(row: dict[str, Any], cutoff: datetime) -> bool:
    """Unfinished requests stay; available or declined ones drop off after 30 days."""
    if (
        row.get("status") == 1
    ):  # Pending decisions remain visible even if another request made the title available.
        return True
    media = row.get("media") if isinstance(row.get("media"), dict) else {}
    if (
        seerr_media_status(media) != "available" and row.get("status") != 3
    ):  # 3 = declined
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
                pool.submit(
                    _seerr_media_details, plugin, headers, media_type, tmdb_id
                ): (media_type, tmdb_id)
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
        choice = {}
        if pending:
            # What the admin sees, and may change, before approving.
            choice = {
                "seasons": sorted(
                    season["seasonNumber"]
                    for season in row.get("seasons") or []
                    if isinstance(season, dict)
                    and type(season.get("seasonNumber")) is int
                ),
                "serverId": row.get("serverId"),
                "profileId": row.get("profileId"),
                "rootFolder": row.get("rootFolder") or "",
                "tags": row.get("tags"),
                "is4k": bool(row.get("is4k")),
                "createdAt": row.get("createdAt") or "",
            }
        items.append(
            {
                **choice,
                "source": "seerr",
                "title": title,
                "detail": requester,
                "poster": info.get("poster") or "",
                "url": f"{hp._web_url(plugin.name, plugin.port, host, scheme)}/{path}",
                "mediaType": media_type,
                "mediaId": tmdb_id,
                "requestId": request_id,
                "requestStatus": row.get("status"),
                "status": seerr_media_status(media),
            }
        )
    return items


_DETAILS_TTL = 600.0
# (plugin port, media type, tmdb id) -> (stored at, details). Only titled results are kept.
_DETAILS_CACHE: dict[tuple[Any, str, int], tuple[float, dict[str, Any]]] = {}


def _seerr_media_details(
    plugin: Any,
    headers: dict[str, str],
    media_type: str,
    tmdb_id: int,
) -> dict[str, Any]:
    key = (plugin.port, media_type, tmdb_id)
    now = time.monotonic()
    hit = _DETAILS_CACHE.get(key)
    if hit and now - hit[0] < _DETAILS_TTL:
        return hit[1]
    details = seerr_catalog_details(
        f"http://127.0.0.1:{plugin.port}/api/v1", headers, media_type, tmdb_id
    )
    if details.get("title"):
        _DETAILS_CACHE[key] = (now, details)
    return details


def seerr_catalog_details(
    base_url: str, headers: dict[str, str], media_type: str, tmdb_id: int
) -> dict:
    data, _error = hp._fetch_json(
        f"{base_url}/{media_type}/{tmdb_id}",
        headers=headers,
        timeout=2.0,
    )
    if not isinstance(data, dict):
        return {}
    poster = data.get("posterPath") or ""
    title = data.get("title") or data.get("name") or ""
    original = data.get("originalTitle") or data.get("originalName") or ""
    if (
        title
        and title == original
        and str(data.get("originalLanguage") or "en") != "en"
    ):
        # TMDB had no translation for Seerr's language and fell back to the original
        # (often Japanese or Korean); an English title is easier to recognise.
        english, _error = hp._fetch_json(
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
            if isinstance(row, dict)
            and type(row.get("seasonNumber")) is int
            and row["seasonNumber"] >= 0
        },
        "title": title,
        "poster": f"https://image.tmdb.org/t/p/w185{poster}" if poster else "",
        "release": data.get("releaseDate") or data.get("firstAirDate") or "",
    }


_SEERR_MEDIA_STATUS = {
    2: "requested",
    3: "requested",
    4: "partial",
    5: "available",
    7: "deleted",
}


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
        if server.get("tags"):
            return True
    return False
