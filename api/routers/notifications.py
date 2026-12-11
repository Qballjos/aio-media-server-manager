"""Settings → Notifications: channels (Discord, e-mail, webhook, ntfy, Gotify, Pushover, Telegram,
browser push), per-channel routing, quiet hours and the digest for the manager's own events.
"""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from core import member_notifications
from core import notifications as notifications_mod
from core.auth import auth_manager

router = APIRouter(prefix="/api/notifications", tags=["Notifications"])

# Secret fields: None keeps the saved value, "" removes it.
Secret = str | None


class ChannelBody(BaseModel):
    enabled: bool = False
    events: list[str] | None = Field(
        default=None, max_length=50
    )  # None keeps the saved list
    min_level: Literal["all", "problems"] = "all"


class DiscordBody(ChannelBody):
    webhook_url: Secret = Field(default=None, max_length=300)


class EmailBody(ChannelBody):
    host: str = Field(default="", max_length=253)
    port: int = Field(default=587, ge=1, le=65535)
    security: Literal["starttls", "ssl", "none"] = "starttls"
    username: str = Field(default="", max_length=200)
    password: Secret = Field(default=None, max_length=300)
    sender: str = Field(default="", max_length=200)
    recipients: str = Field(default="", max_length=2000)


class WebhookBody(ChannelBody):
    url: Secret = Field(default=None, max_length=500)


class NtfyBody(ChannelBody):
    server: str = Field(default="https://ntfy.sh", max_length=500)
    topic: str = Field(default="", max_length=64)
    token: Secret = Field(default=None, max_length=200)


class GotifyBody(ChannelBody):
    server: str = Field(default="", max_length=500)
    token: Secret = Field(default=None, max_length=200)


class PushoverBody(ChannelBody):
    user_key: Secret = Field(default=None, max_length=50)
    app_token: Secret = Field(default=None, max_length=50)


class TelegramBody(ChannelBody):
    bot_token: Secret = Field(default=None, max_length=120)
    chat_id: str = Field(default="", max_length=40)


class QuietHoursBody(BaseModel):
    enabled: bool = False
    start: str = Field(default="22:00", max_length=5)
    end: str = Field(default="07:00", max_length=5)


class NotificationsBody(BaseModel):
    discord: DiscordBody = DiscordBody()
    email: EmailBody = EmailBody()
    # Newer channels and options: left out (None) keeps what is saved, so older clients do not reset them.
    webhook: WebhookBody | None = None
    ntfy: NtfyBody | None = None
    gotify: GotifyBody | None = None
    pushover: PushoverBody | None = None
    telegram: TelegramBody | None = None
    webpush: ChannelBody | None = None
    events: dict[str, bool] = {}
    disk_alert_percent: float = Field(default=90, ge=2, le=99)
    disk_clear_percent: float = Field(default=85, ge=1, le=98)
    quiet_hours: QuietHoursBody | None = None
    digest: Literal["off", "daily", "weekly"] | None = None
    digest_time: str | None = Field(default=None, max_length=5)
    down_checks: int | None = Field(default=None, ge=1, le=30)
    backup_stale_days: int | None = Field(default=None, ge=0, le=365)


class MemberChannelsBody(BaseModel):
    channels: dict[Literal["webpush", "email", "ntfy"], bool] = {}


class TestBody(BaseModel):
    channel: Literal[
        "discord",
        "email",
        "webhook",
        "ntfy",
        "gotify",
        "pushover",
        "telegram",
        "webpush",
    ]
    # The form's current, unsaved values for that channel; blank secrets fall back to the saved ones.
    settings: dict[str, Any] | None = None


@router.get("", summary="Notification channels and events")
async def get_notifications(request: Request) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    return notifications_mod.public_config()


@router.put("", summary="Save notification channels and events")
async def put_notifications(
    body: NotificationsBody, request: Request
) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    channels: dict[str, dict[str, Any]] = {}
    for name in notifications_mod.CHANNELS:
        value = getattr(body, name)
        if value is not None:
            channels[name] = value.model_dump(exclude_none=False)
            if value.events is None:
                channels[name].pop("events")
    try:
        return notifications_mod.save_config(
            channels=channels,
            events=body.events,
            disk_alert_percent=body.disk_alert_percent,
            disk_clear_percent=body.disk_clear_percent,
            quiet_hours=body.quiet_hours.model_dump() if body.quiet_hours else None,
            digest=body.digest,
            digest_time=body.digest_time,
            down_checks=body.down_checks,
            backup_stale_days=body.backup_stale_days,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/test", summary="Send a test notification to one channel")
async def test_notification(body: TestBody, request: Request) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    form = None
    if body.settings is not None:
        # Only plain values; strings are capped so a test cannot carry an oversized payload.
        form = {
            k: (v[:2000] if isinstance(v, str) else v)
            for k, v in list(body.settings.items())[:30]
        }
    try:
        await asyncio.to_thread(notifications_mod.send_test, body.channel, form)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Could not send: {exc}") from exc
    return {"ok": True}


@router.get("/history", summary="Recent incidents")
async def history(request: Request) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    return {"incidents": notifications_mod.incident_history()}


@router.get("/members", summary="Channels media members may use for their own alerts")
async def get_member_channels(request: Request) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    status = await asyncio.to_thread(member_notifications.ensure_seerr_webhook)
    return member_notifications.admin_state(status)


@router.put("/members", summary="Choose the channels media members may use")
async def put_member_channels(
    body: MemberChannelsBody, request: Request
) -> dict[str, Any]:
    auth_manager.authenticate_request(request)
    notifications_mod.save_member_channels(dict(body.channels))
    status = await asyncio.to_thread(member_notifications.ensure_seerr_webhook)
    return member_notifications.admin_state(status)
