"""A media member's own notifications (requests, support replies), and Seerr's webhook into them."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from pydantic import BaseModel, Field

from api.routers.web_push import Subscription
from core import member_notifications as members
from core.auth import RateLimiter, auth_manager
from core.support import Owner

router = APIRouter(prefix="/api/me/notifications", tags=["Member notifications"])
WEBHOOK_MAX_BYTES = 16 * 1024
# Test sends reach outside services (and the member's chosen push endpoint): 5 per member per 10 minutes.
_test_limiter = RateLimiter(window_seconds=600, max_attempts=5)


class Toggle(BaseModel):
    enabled: bool = False


class NtfyBody(Toggle):
    topic: str | None = Field(default=None, max_length=64)


class PrefsBody(BaseModel):
    prefs: dict[str, bool] | None = None
    email: Toggle | None = None
    ntfy: NtfyBody | None = None
    webpush: Toggle | None = None


class PushBody(BaseModel):
    subscription: Subscription
    label: str = Field(default="", max_length=80)


class RemovePushBody(BaseModel):
    id: str | None = Field(default=None, max_length=64)
    endpoint: str | None = Field(default=None, max_length=1024)


class TestBody(BaseModel):
    channel: Literal["webpush", "email", "ntfy"]


def _member(request: Request) -> Owner:
    auth_manager.authenticate_member_request(request)
    return request.state.media_account


@router.get("", summary="My notification settings")
async def get_mine(request: Request, response: Response) -> dict[str, Any]:
    owner = _member(request)
    response.headers["Cache-Control"] = "no-store"
    return await asyncio.to_thread(members.state, owner)


@router.put("", summary="Save my notification settings")
async def put_mine(body: PrefsBody, request: Request) -> dict[str, Any]:
    owner = _member(request)
    try:
        return await asyncio.to_thread(
            members.update, owner, body.model_dump(exclude_none=True)
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/push", summary="Subscribe this browser to my notifications")
async def add_push(body: PushBody, request: Request) -> dict[str, Any]:
    owner = _member(request)
    try:
        await asyncio.to_thread(
            members.subscribe_push, owner, body.subscription.model_dump(), body.label
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return await asyncio.to_thread(members.state, owner)


@router.delete("/push", summary="Remove one of my push devices")
async def remove_push(body: RemovePushBody, request: Request) -> dict[str, Any]:
    owner = _member(request)
    target = body.endpoint or body.id
    if not target:
        raise HTTPException(status_code=422, detail="Give an id or endpoint")
    await asyncio.to_thread(members.unsubscribe_push, owner, target)
    return await asyncio.to_thread(members.state, owner)


@router.post("/test", summary="Send me a test notification")
async def test_mine(body: TestBody, request: Request) -> dict[str, Any]:
    owner = _member(request)
    if not _test_limiter.allow("|".join(owner)):
        raise HTTPException(
            status_code=429,
            detail="Too many test messages. Try again in a few minutes.",
        )
    try:
        await asyncio.to_thread(members.send_test, owner, body.channel)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"ok": True}


@router.post("/seerr-webhook", include_in_schema=False)
async def seerr_webhook(
    request: Request, background: BackgroundTasks
) -> dict[str, Any]:
    """Called by the appliance's Seerr; authenticated by the shared secret, not a session."""
    if not members.webhook_authorized(request.headers.get("Authorization")):
        raise HTTPException(status_code=401, detail="Not authorized.")
    raw = await request.body()
    if len(raw) > WEBHOOK_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Payload too large.")
    try:
        payload = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid JSON.") from None
    if isinstance(payload, dict):
        # Answer Seerr at once; looking up the requester and sending happen afterwards.
        background.add_task(members.handle_seerr_webhook, payload)
    return {"ok": True}
