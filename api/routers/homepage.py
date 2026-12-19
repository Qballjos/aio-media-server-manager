"""Household homepage API — launcher and widgets, no process controls."""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field

from api.routers.media_users import _client as _seerr_client
from core.auth import auth_manager
from core.cinema import admin_titles
from core.integrations.streaming import ADMIN_STREAMING_ACCOUNT, streaming_availability
from core.tv_devices import is_tv_request
from core.debug_access import require_local_or_session
from core.homepage import (
    clear_homepage_snapshot_cache,
    homepage_art,
    homepage_calendar,
    homepage_downloads,
    homepage_prowlarr_grab,
    homepage_recent,
    homepage_resume,
    homepage_request,
    homepage_request_options,
    homepage_search,
    homepage_snapshot,
    homepage_title,
    homepage_trending,
    homepage_trending_top,
)
from core.homepage_arrs import (
    arrs_art,
    homepage_arrs,
    homepage_arrs_agenda,
    homepage_arrs_asks,
    homepage_arrs_new,
    homepage_arrs_soon,
)
from core.title_art import title_logo
from core.homepage_holyarrs import holyarrs_art, homepage_holyarrs, homepage_holyarrs_page
from core.integrations.holyarrs import HolyarrsError
from core.homepage_other import homepage_other_downloads
from core.homepage_status import homepage_status
from core.integrations.seerr import sync_seerr_external_links

router = APIRouter(prefix="/api/homepage", tags=["Homepage"])


class HomepageRequestBody(BaseModel):
    mediaType: str = Field(min_length=2)
    mediaId: int
    seasons: Any | None = None
    serverId: int | None = None
    profileId: int | None = None
    rootFolder: str | None = None
    languageProfileId: int | None = None
    tags: list[int] | None = None


class RequestChoiceBody(BaseModel):
    """What the admin changed on a pending request before approving it."""

    model_config = ConfigDict(extra="forbid")

    serverId: int | None = None
    profileId: int | None = None
    rootFolder: str | None = None
    tags: list[int] | None = None


class HomepageGrabBody(BaseModel):
    token: str = Field(min_length=8)


def _ensure_authenticated(request: Request) -> None:
    if not auth_manager.setup_required():
        auth_manager.authenticate_request(request)


@router.get("", summary="Household homepage snapshot")
async def get_homepage(
    request: Request, refresh: bool = False, include_calendar: bool = True
) -> dict[str, Any]:
    _ensure_authenticated(request)
    host = request.url.hostname or "127.0.0.1"
    scheme = request.url.scheme or "http"
    # Seerr's links to Radarr/Sonarr/Jellyfin need the address the browser uses; fire and forget.
    if not is_tv_request(request):
        asyncio.get_running_loop().run_in_executor(
            None, sync_seerr_external_links, host
        )
    return await asyncio.to_thread(
        homepage_snapshot,
        host,
        force=refresh,
        scheme=scheme,
        include_calendar=include_calendar,
    )


@router.get("/calendar", summary="Admin calendar date range")
async def get_homepage_calendar(
    request: Request,
    response: Response,
    start: date,
    days: Annotated[int, Query(ge=1, le=42)] = 7,
) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    end = start + timedelta(days=min(days - 1, (date.max - start).days))
    response.headers["Cache-Control"] = "private, no-store"
    return await asyncio.to_thread(
        homepage_calendar,
        request.url.hostname or "127.0.0.1",
        request.url.scheme,
        start,
        end,
    )


@router.get("/downloads", summary="Live download queues")
async def get_homepage_downloads(request: Request) -> dict[str, Any]:
    _ensure_authenticated(request)
    return await asyncio.to_thread(homepage_downloads)


@router.get(
    "/resume", summary="Continue watching without exporting Jellyfin credentials"
)
async def get_homepage_resume(request: Request) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    return await asyncio.to_thread(homepage_resume)


@router.get("/other-downloads", summary="Downloads that are not films or series")
async def get_homepage_other_downloads(request: Request) -> dict[str, Any]:
    _ensure_authenticated(request)
    return await asyncio.to_thread(homepage_other_downloads)


@router.get("/status", summary="Now playing, storage, server and attention for Home")
async def get_homepage_status(request: Request) -> dict[str, Any]:
    # Host metrics: closed before setup like /api/system/info, unlike the rest of Home.
    require_local_or_session(request)
    host = request.url.hostname or "127.0.0.1"
    scheme = request.url.scheme or "http"
    return await asyncio.to_thread(homepage_status, host, scheme)


@router.get("/title-logo", summary="Logo art for a title, from Radarr or Sonarr")
async def get_title_logo(
    request: Request, mediaType: str = "", mediaId: int = Query(0, ge=0)
) -> dict[str, str]:
    _ensure_authenticated(request)
    return {"logo": await asyncio.to_thread(title_logo, mediaType, mediaId)}


@router.get("/title", summary="Overview, ratings and trailer for one Seerr title")
async def get_homepage_title(
    request: Request,
    response: Response,
    mediaType: str = "",
    mediaId: int = Query(0, ge=0),
) -> dict[str, Any]:
    _ensure_authenticated(request)
    host = request.url.hostname or "127.0.0.1"
    scheme = request.url.scheme or "http"
    result = await asyncio.to_thread(homepage_title, host, scheme, mediaType, mediaId)
    if not result.get("ok"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=result.get("detail")
        )
    providers = result.pop("watchProviders", None)
    if not auth_manager.setup_required():
        preference = await asyncio.to_thread(
            auth_manager.media_users.streaming, ADMIN_STREAMING_ACCOUNT
        )
        result["streaming"] = streaming_availability(providers, preference)
        response.headers["Cache-Control"] = "private, no-store"
    return result


@router.get("/trending", summary="Another page of Seerr's trending titles")
async def get_homepage_trending(
    request: Request, page: int = Query(2, ge=1, le=500)
) -> dict[str, Any]:
    _ensure_authenticated(request)
    host = request.url.hostname or "127.0.0.1"
    scheme = request.url.scheme or "http"
    return await asyncio.to_thread(homepage_trending, host, page, scheme)


@router.get("/trending/top", summary="This week's top ten films and series from Seerr")
async def get_homepage_trending_top(request: Request, response: Response) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    response.headers["Cache-Control"] = "private, no-store"
    return await asyncio.to_thread(
        homepage_trending_top,
        request.url.hostname or "127.0.0.1",
        request.url.scheme or "http",
    )


@router.get(
    "/recent", summary="Another page of Jellyfin's shows and movies, newest first"
)
async def get_homepage_recent(
    request: Request,
    page: int = Query(1, ge=1, le=500),
    mediaType: Literal["", "movie", "tv"] = "",
) -> dict[str, Any]:
    _ensure_authenticated(request)
    host = request.url.hostname or "127.0.0.1"
    scheme = request.url.scheme or "http"
    return await asyncio.to_thread(homepage_recent, host, page, scheme, mediaType)


@router.get("/cinema", summary="Newest titles with artwork for the Cinema header")
async def get_homepage_cinema(request: Request, response: Response) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    response.headers["Cache-Control"] = "private, no-store"
    host = request.url.hostname or "127.0.0.1"
    return {"items": await asyncio.to_thread(admin_titles, host, request.url.scheme or "http")}


@router.get("/art", summary="Poster or backdrop image for Home rails")
async def homepage_artwork(
    request: Request,
    source: str = "",
    item_id: str = "",
    image: Literal["Primary", "Backdrop", "Thumb", "Logo"] = "Primary",
    fillWidth: int = Query(240, ge=1, le=3840),
    fillHeight: int = Query(360, ge=1, le=2160),
) -> Response:
    _ensure_authenticated(request)
    body, content_type = await asyncio.to_thread(
        homepage_art, source, item_id, image, fillWidth, fillHeight
    )
    if not body:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Artwork not found"
        )
    return Response(content=body, media_type=content_type or "image/jpeg")


@router.get("/holyarrs", summary="New titles, upcoming episodes and requests from HolyArrs")
async def get_homepage_holyarrs(request: Request, response: Response) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    response.headers["Cache-Control"] = "private, no-store"
    return await asyncio.to_thread(
        homepage_holyarrs, request.url.hostname or "127.0.0.1", request.url.scheme or "http"
    )


@router.get("/arrs", summary="New titles, upcoming episodes and requests from Sonarr, Radarr and Seerr")
async def get_homepage_arrs(request: Request, response: Response) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    response.headers["Cache-Control"] = "private, no-store"
    return await asyncio.to_thread(
        homepage_arrs, request.url.hostname or "127.0.0.1", request.url.scheme or "http"
    )


@router.get("/arrs/agenda", summary="A later four weeks of the Sonarr and Radarr agenda")
async def get_homepage_arrs_agenda(request: Request, page: int = Query(1, ge=1, le=13)) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    return await asyncio.to_thread(
        homepage_arrs_agenda, request.url.hostname or "127.0.0.1", request.url.scheme or "http", page
    )


@router.get("/arrs/soon", summary="A later two weeks of what is coming up in Sonarr and Radarr")
async def get_homepage_arrs_soon(request: Request, page: int = Query(1, ge=1, le=26)) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    return await asyncio.to_thread(
        homepage_arrs_soon, request.url.hostname or "127.0.0.1", request.url.scheme or "http", page
    )


@router.get("/arrs/new", summary="A later page of what was just added in Sonarr and Radarr")
async def get_homepage_arrs_new(request: Request, page: int = Query(2, ge=1, le=500)) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    return await asyncio.to_thread(
        homepage_arrs_new, request.url.hostname or "127.0.0.1", request.url.scheme or "http", page
    )


@router.get("/arrs/asks", summary="A later page of the Seerr requests")
async def get_homepage_arrs_asks(request: Request, page: int = Query(2, ge=1, le=500)) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    return await asyncio.to_thread(
        homepage_arrs_asks, request.url.hostname or "127.0.0.1", request.url.scheme or "http", page
    )


@router.get("/arrs/art", summary="A small cover from Sonarr or Radarr for the Home widgets")
async def get_homepage_arrs_art(
    request: Request,
    app: Literal["sonarr", "radarr"],
    id: int = Query(..., ge=1),
    file: Literal["poster-250.jpg", "fanart-360.jpg", "clearlogo.png", "banner.jpg", "fanart.jpg"] = "poster-250.jpg",
) -> Response:
    auth_manager.authenticate_request(request)
    body, content_type = await asyncio.to_thread(arrs_art, app, id, file)
    if not body:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artwork not found")
    return Response(content=body, media_type=content_type, headers={"Cache-Control": "private, max-age=86400"})


@router.get("/holyarrs/art", summary="A HolyArrs poster for Home")
async def get_homepage_holyarrs_art(request: Request, path: str = "") -> Response:
    auth_manager.authenticate_request(request)
    body, content_type = await asyncio.to_thread(holyarrs_art, path)
    if not body:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artwork not found")
    return Response(content=body, media_type=content_type, headers={"Cache-Control": "private, max-age=3600"})


@router.get("/holyarrs/{kind}", summary="A later page of a HolyArrs widget: new, soon or asks")
async def get_homepage_holyarrs_page(
    request: Request,
    kind: Literal["new", "soon", "asks"],
    page: int = Query(1, ge=1, le=500),
) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    try:
        return await asyncio.to_thread(
            homepage_holyarrs_page, kind, page, request.url.hostname or "127.0.0.1", request.url.scheme or "http"
        )
    except HolyarrsError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "HolyArrs is not answering") from exc


@router.get("/search", summary="Search Seerr or Prowlarr")
async def search_homepage(
    request: Request, q: str = "", provider: str = "seerr", category: str = ""
) -> dict[str, Any]:
    _ensure_authenticated(request)
    host = request.url.hostname or "127.0.0.1"
    return await asyncio.to_thread(homepage_search, host, q, provider, category)


def _request_options(media_type: str, media_id: int | None) -> dict[str, Any]:
    options = homepage_request_options(media_type)
    if options.get("ok", True) and media_type == "tv" and media_id is not None:
        options["seasons"] = _request_options_for_series(media_id)
    return options


def _request_options_for_series(media_id: int) -> list[int]:
    with _seerr_client() as seerr:
        return seerr.admin_requestable_seasons(media_id)


@router.get(
    "/request-options",
    summary="Seasons, folders and quality profiles for a Seerr request",
)
async def request_options(
    request: Request,
    response: Response,
    mediaType: str = "movie",
    mediaId: int | None = Query(None, gt=0),
) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    response.headers["Cache-Control"] = "private, no-store"
    return await asyncio.to_thread(_request_options, mediaType, mediaId)


@router.post("/request", summary="Submit a Seerr request")
async def request_media(request: Request, body: HomepageRequestBody) -> dict[str, Any]:
    _ensure_authenticated(request)
    payload = body.model_dump()
    if is_tv_request(request):
        payload = {key: payload[key] for key in ("mediaType", "mediaId", "seasons")}
    elif body.mediaType == "tv" and isinstance(body.seasons, list):
        if (
            not body.seasons
            or len(body.seasons) > 100
            or any(type(season) is not int or season < 0 for season in body.seasons)
        ):
            raise HTTPException(422, "Select valid seasons for a series request.")
        options = await asyncio.to_thread(_request_options_for_series, body.mediaId)
        if not set(body.seasons).issubset(options):
            raise HTTPException(
                409,
                {
                    "message": "Some seasons can no longer be requested.",
                    "seasons": options,
                },
            )
        payload["seasons"] = sorted(set(body.seasons))
    result = await asyncio.to_thread(homepage_request, payload)
    if not result.get("ok"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=result.get("detail")
        )
    return result


def _apply_request_choice(client, request_id: int, choice: dict) -> None:
    """Write the chosen quality and folder to a pending request. Only Seerr's own options are accepted."""
    current = client.request_detail(request_id)
    if current.get("status") != 1:
        raise HTTPException(409, "This request has already been handled.")
    media_type = current.get("type") or (current.get("media") or {}).get("mediaType")
    servers = [
        server
        for server in homepage_request_options(media_type).get("servers") or []
        if server["is4k"] == bool(current.get("is4k"))
    ]
    wanted = choice.get("serverId", current.get("serverId"))
    if wanted is None:
        server = next((one for one in servers if one["isDefault"]), None)
    else:
        server = next((one for one in servers if one["id"] == wanted), None)
    if server is None:
        raise HTTPException(422, "That server is not available for this request.")
    # A profile or folder stored on the request only means something on the same server.
    same = current.get("serverId") == server["id"]
    profile = choice.get("profileId") or (same and current.get("profileId")) or server.get("profileId")
    folder = choice.get("rootFolder") or (same and current.get("rootFolder")) or server.get("rootFolder")
    if "profileId" in choice and profile not in [one["id"] for one in server["profiles"]]:
        raise HTTPException(422, "Choose a quality profile from the list.")
    if "rootFolder" in choice and folder not in [one["path"] for one in server["folders"]]:
        raise HTTPException(422, "Choose a folder from the list.")
    tags = choice.get("tags", current.get("tags") if same else None)
    if "tags" in choice and not set(tags) <= {one["id"] for one in server.get("tags") or []}:
        raise HTTPException(422, "Choose tags from the list.")
    # Seerr replaces these fields with what is sent, so everything unchanged goes back with it.
    body = {
        "mediaType": media_type,
        "serverId": server["id"],
        "profileId": profile or None,
        "rootFolder": folder or None,
        "languageProfileId": current.get("languageProfileId") if same else None,
        "tags": tags,
    }
    if media_type == "tv":
        body["seasons"] = [
            season["seasonNumber"] for season in current.get("seasons") or []
        ]
    client.update_request(
        request_id, {key: value for key, value in body.items() if value is not None}
    )


@router.post("/requests/{request_id}/{action}")
def review_media_request(
    request: Request,
    request_id: Annotated[int, Path(gt=0)],
    action: Literal["approve", "decline"],
    body: RequestChoiceBody | None = None,
):
    auth_manager.authenticate_request(request)
    choice = body.model_dump(exclude_none=True) if body else {}
    with _seerr_client() as client:
        if action == "approve" and choice:
            # A failed change raises here, so nothing is approved with other settings than chosen.
            _apply_request_choice(client, request_id, choice)
        client.review_request(request_id, action)
    clear_homepage_snapshot_cache()
    return {"ok": True}


@router.post("/grab", summary="Send a Prowlarr search result to a download client")
async def grab_release(request: Request, body: HomepageGrabBody) -> dict[str, Any]:
    _ensure_authenticated(request)
    result = await asyncio.to_thread(homepage_prowlarr_grab, body.token)
    if not result.get("ok"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=result.get("detail")
        )
    return result
