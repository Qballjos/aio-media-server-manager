"""Public branding read + authenticated title/image management."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from core.auth import auth_manager
from core import branding as branding_mod

router = APIRouter(prefix="/api/branding", tags=["Branding"])


class BrandingPatch(BaseModel):
    title: Optional[str] = Field(default=None, max_length=branding_mod.MAX_TITLE_LEN)
    header_logo_only: Optional[bool] = None
    accent_color: Optional[str] = Field(default=None, max_length=16)
    login_message: Optional[str] = Field(
        default=None, max_length=branding_mod.MAX_LOGIN_MESSAGE_LEN
    )


def _ensure_authenticated(request: Request) -> str:
    if auth_manager.setup_required():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Setup required."
        )
    return auth_manager.authenticate_request(request)


@router.get("", summary="Public branding (title and image URLs)")
async def get_branding() -> dict:
    return branding_mod.public_branding()


@router.get("/file/{slot}", summary="Serve a custom branding image")
async def get_branding_file(slot: str):
    if slot not in branding_mod.SLOTS:
        raise HTTPException(status_code=404, detail="Unknown branding slot.")
    resolved = branding_mod.file_for_slot(slot)
    if resolved is None:
        raise HTTPException(status_code=404, detail="No custom image for this slot.")
    path, mime = resolved
    return FileResponse(
        path,
        media_type=mime,
        headers={"Cache-Control": "public, max-age=86400"},
    )


# Safari stores a favicon only when the response is cacheable, and it ignores a redirect.
# A new upload changes the `?v=` on the link, so this hour-long cache still updates immediately.
_ICON_CACHE = "public, max-age=3600"


@router.get(
    "/icon/{kind}",
    summary="The tab or home-screen icon: the custom favicon, else the default",
)
async def get_app_icon(kind: str):
    try:
        path, mime = branding_mod.resolve_app_icon(kind)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path, media_type=mime, headers={"Cache-Control": _ICON_CACHE})


@router.get(
    "/manifest.webmanifest",
    summary="PWA manifest with the configured title and favicon",
)
async def get_web_manifest():
    return JSONResponse(
        branding_mod.web_manifest(),
        media_type="application/manifest+json",
        headers={"Cache-Control": "no-cache"},
    )


@router.patch("", summary="Update brand title and/or accent color")
async def patch_branding(body: BrandingPatch, request: Request) -> dict:
    _ensure_authenticated(request)
    if all(
        value is None
        for value in (
            body.title,
            body.header_logo_only,
            body.accent_color,
            body.login_message,
        )
    ):
        raise HTTPException(status_code=400, detail="No branding fields to update.")
    if body.title is not None or body.header_logo_only is not None:
        branding_mod.set_title(body.title, header_logo_only=body.header_logo_only)
    if body.accent_color is not None:
        try:
            branding_mod.set_accent(body.accent_color)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if body.login_message is not None:
        branding_mod.set_login_message(body.login_message)
    return branding_mod.public_branding()


async def _read_capped(request: Request, limit: int) -> bytes:
    """Read the body but stop at `limit` bytes, so an oversized upload never sits in memory."""
    too_large = HTTPException(
        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        detail=f"Image must be at most {limit // (1024 * 1024)} MB.",
    )
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise too_large
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > limit:
            raise too_large
    return bytes(data)


@router.put("/{slot}", summary="Upload a branding image")
async def put_branding_image(slot: str, request: Request) -> dict:
    _ensure_authenticated(request)
    if slot not in branding_mod.SLOTS:
        raise HTTPException(status_code=404, detail="Unknown branding slot.")
    data = await _read_capped(request, branding_mod.MAX_BYTES)
    try:
        return branding_mod.save_slot(slot, data)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("/{slot}", summary="Reset a branding image to the default")
async def delete_branding_image(slot: str, request: Request) -> dict:
    _ensure_authenticated(request)
    if slot not in branding_mod.SLOTS:
        raise HTTPException(status_code=404, detail="Unknown branding slot.")
    try:
        return branding_mod.clear_slot(slot)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
