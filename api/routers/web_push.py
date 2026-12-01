"""Settings → Notifications → Web Push: subscribe browsers and the installed app."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from core import web_push
from core.auth import auth_manager

router = APIRouter(prefix="/api/notifications/webpush", tags=["Notifications"])


class SubscriptionKeys(BaseModel):
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)


class Subscription(BaseModel):
    endpoint: str = Field(max_length=1024)
    keys: SubscriptionKeys


class SubscribeBody(BaseModel):
    subscription: Subscription
    label: str = Field(default="", max_length=80)


class UnsubscribeBody(BaseModel):
    id: str | None = Field(default=None, max_length=64)
    endpoint: str | None = Field(default=None, max_length=1024)


@router.get("", summary="Web Push public key and subscribed devices")
async def get_web_push(request: Request) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    key = await asyncio.to_thread(web_push.public_key)
    return {"public_key": key, "subscriptions": web_push.list_subscriptions()}


@router.post("/subscriptions", summary="Subscribe this browser to Web Push")
async def subscribe(body: SubscribeBody, request: Request) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    try:
        web_push.subscribe(body.subscription.model_dump(), body.label)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"subscriptions": web_push.list_subscriptions()}


@router.delete("/subscriptions", summary="Remove a Web Push subscription")
async def unsubscribe(body: UnsubscribeBody, request: Request) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    target = body.endpoint or body.id
    if not target:
        raise HTTPException(status_code=422, detail="Give an id or endpoint")
    web_push.unsubscribe(target)
    return {"subscriptions": web_push.list_subscriptions()}


@router.post("/test", summary="Send a test push to every subscribed device")
async def test_push(request: Request) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    try:
        await asyncio.to_thread(web_push.send_test)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Could not send: {exc}") from exc
    return {"ok": True, "subscriptions": web_push.list_subscriptions()}
