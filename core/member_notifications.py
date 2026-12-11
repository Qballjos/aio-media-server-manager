"""Media members' own notifications: their requests and support replies, nothing of the appliance.

A member ((provider, server_id, account_id), see ``api/routers/support.py``) picks which of their
events to receive and on which channels. Channels are offered only when the administrator allows
them (``members.channels`` in ``notifications.json``) and they can work:

* ``webpush`` — the member's own browsers/apps (``core.web_push`` subscriptions with an ``owner``).
* ``email`` — through the administrator's SMTP server to the member's Seerr e-mail address.
* ``ntfy`` — a topic the member picks, on the administrator's ntfy server (or ntfy.sh), no token.

Seerr reports request changes through its webhook agent (``core.integrations.seerr``), authenticated
with a random shared secret from the encrypted secret store. Logs never carry the secret, e-mail
addresses, ntfy topics or push endpoints.
"""

from __future__ import annotations

import hmac
import logging
import re
import secrets
from typing import Any

from core import notifications, web_push
from core.crypto import secret_store
from core.settings import settings

logger = logging.getLogger(__name__)

Owner = tuple[str, str, str]

EVENTS = {
    "request_available": "A request is available",
    "request_approved": "A request was approved",
    "request_declined": "A request was declined",
    "support_reply": "Support replied to a report",
}
CHANNELS = notifications.MEMBER_CHANNELS
DEFAULT_NTFY_SERVER = "https://ntfy.sh"
WEBHOOK_SECRET = "member_seerr_webhook_secret"
_NTFY_TOPIC = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_MEDIA_TYPES = ("movie", "tv")


def _media_users():
    from core.auth import auth_manager

    return auth_manager.media_users


# --------------------------------------------------------------------------- admin side


def allowed_channels() -> dict[str, bool]:
    return dict(notifications.load_config()["members"]["channels"])


def _admin_email() -> dict[str, Any]:
    return notifications.load_config()["email"]


def email_ready(cfg: dict[str, Any] | None = None) -> bool:
    cfg = cfg if cfg is not None else _admin_email()
    return bool(cfg.get("host") and cfg.get("sender"))


def ntfy_server() -> str:
    return notifications.load_config()["ntfy"].get("server") or DEFAULT_NTFY_SERVER


def admin_state(seerr_webhook: str) -> dict[str, Any]:
    return {
        "channels": allowed_channels(),
        "email_ready": email_ready(),
        "ntfy_server": ntfy_server(),
        "seerr_webhook": seerr_webhook,
    }


# --------------------------------------------------------------------------- Seerr webhook


def _webhook_secret() -> str:
    secret = (secret_store.get_secret(WEBHOOK_SECRET) or "").strip()
    if not secret:
        secret = secrets.token_urlsafe(32)
        secret_store.save_secret(WEBHOOK_SECRET, secret)
    return secret


def webhook_authorized(header: str | None) -> bool:
    secret = (secret_store.get_secret(WEBHOOK_SECRET) or "").strip()
    if not secret or not header:
        return False
    return hmac.compare_digest(
        header.strip().encode("utf-8"), f"Bearer {secret}".encode("utf-8")
    )


def ensure_seerr_webhook() -> str:
    """Provision Seerr's webhook agent; "ok", "not_connected" or "error". Never raises."""
    try:
        from core.integrations.seerr import MEMBER_WEBHOOK_PATH, ensure_member_webhook

        # Seerr runs in the same appliance and reaches the manager on loopback.
        url = f"http://127.0.0.1:{int(settings.api_port)}{MEMBER_WEBHOOK_PATH}"
        return ensure_member_webhook(url, f"Bearer {_webhook_secret()}")
    except Exception as exc:
        logger.warning("Seerr webhook provisioning failed: %s", type(exc).__name__)
        return "error"


def handle_seerr_webhook(payload: dict[str, Any]) -> None:
    """Turn one Seerr webhook call into a notification for the member who made the request."""
    try:
        from core.integrations.seerr import MEMBER_WEBHOOK_EVENTS, local_seerr_client

        event = MEMBER_WEBHOOK_EVENTS.get(str(payload.get("notification_type") or ""))
        request_id = str(payload.get("request_id") or "")
        if not event or not request_id.isdigit():
            return
        client = local_seerr_client()
        if client is None:
            return
        with client:
            owner = client.request_owner(int(request_id))
        if owner is None:
            return
        subject = str(payload.get("subject") or "").strip()[:200] or "Your request"
        media_type, tmdb = str(payload.get("media_type") or ""), str(
            payload.get("tmdb_id") or ""
        )
        url = (
            f"/#/home?media={media_type}:{tmdb}"
            if media_type in _MEDIA_TYPES and tmdb.isdigit()
            else "/#/home"
        )
        title, body = {
            "request_available": (
                f"{subject} is available",
                "Your request is ready to watch.",
            ),
            "request_approved": (
                f"{subject} was approved",
                "Your request was approved and is on its way.",
            ),
            "request_declined": (
                f"{subject} was declined",
                "Your request was declined.",
            ),
        }[event]
        notify_member(owner, event, title, body, url)
    except Exception as exc:
        logger.warning("Seerr webhook not handled: %s", type(exc).__name__)


# --------------------------------------------------------------------------- member preferences


def _prefs(owner: Owner) -> dict[str, Any]:
    raw = _media_users().notification_prefs(owner)
    events = raw.get("events") if isinstance(raw.get("events"), dict) else {}
    ntfy = raw.get("ntfy") if isinstance(raw.get("ntfy"), dict) else {}
    topic = str(ntfy.get("topic") or "")
    return {
        "events": {key: bool(events.get(key, True)) for key in EVENTS},
        "webpush": bool(raw.get("webpush", True)),
        "email": bool(raw.get("email", False)),
        "ntfy": {
            "enabled": bool(ntfy.get("enabled")),
            "topic": topic if _NTFY_TOPIC.match(topic) else "",
        },
    }


def member_email(owner: Owner) -> str:
    """The member's Seerr e-mail address, or "" when unknown or invalid."""
    try:
        from core.integrations.seerr import local_seerr_client

        client = local_seerr_client()
        if client is None:
            return ""
        with client:
            address = client.member_email(*owner)
    except Exception:
        return ""
    return address if notifications._EMAIL.match(address) else ""


def mask_email(address: str) -> str:
    local, _, domain = address.partition("@")
    return f"{local[:1]}***@{domain}"


def state(owner: Owner, email: str | None = None) -> dict[str, Any]:
    prefs = _prefs(owner)
    allowed = allowed_channels()
    channels: dict[str, Any] = {}
    if allowed.get("webpush"):
        channels["webpush"] = {"available": True, "enabled": prefs["webpush"]}
    if allowed.get("email"):
        address = (
            (member_email(owner) if email is None else email) if email_ready() else ""
        )
        channels["email"] = {
            "available": bool(address),
            "enabled": prefs["email"] and bool(address),
        }
        if address:
            channels["email"]["address"] = mask_email(address)
    if allowed.get("ntfy"):
        channels["ntfy"] = {"available": True, **prefs["ntfy"], "server": ntfy_server()}
    devices = web_push.list_subscriptions(owner) if allowed.get("webpush") else []
    return {
        "events": [{"key": key, "label": label} for key, label in EVENTS.items()],
        "channels": channels,
        "prefs": prefs["events"],
        "push": {
            "public_key": web_push.public_key() if allowed.get("webpush") else "",
            "devices": [
                {"id": d["id"], "label": d["label"], "created": d["created"]}
                for d in devices
            ],
        },
    }


def update(owner: Owner, body: dict[str, Any]) -> dict[str, Any]:
    """Apply a PUT body; raises ValueError (shown to the member) on invalid input."""
    prefs = _prefs(owner)
    allowed = allowed_channels()
    for key, value in (body.get("prefs") or {}).items():
        if key in EVENTS:
            prefs["events"][key] = bool(value)
    if body.get("webpush") is not None:
        prefs["webpush"] = bool(body["webpush"].get("enabled"))
    address = None
    if body.get("email") is not None:
        enabled = bool(body["email"].get("enabled"))
        if enabled:
            address = (
                member_email(owner) if allowed.get("email") and email_ready() else ""
            )
            if not address:
                raise ValueError("E-mail is not available for your account.")
        prefs["email"] = enabled
    if body.get("ntfy") is not None:
        ntfy = body["ntfy"]
        topic = str(
            ntfy.get("topic")
            if ntfy.get("topic") is not None
            else prefs["ntfy"]["topic"]
        ).strip()
        if topic and not _NTFY_TOPIC.match(topic):
            raise ValueError(
                "An ntfy topic uses letters, numbers, - and _ only (up to 64)."
            )
        enabled = bool(ntfy.get("enabled"))
        if enabled and not allowed.get("ntfy"):
            raise ValueError("ntfy is not available.")
        if enabled and not topic:
            raise ValueError("Add an ntfy topic to turn ntfy on.")
        prefs["ntfy"] = {"enabled": enabled, "topic": topic}
    _media_users().set_notification_prefs(owner, prefs)
    return state(owner, email=address)


def subscribe_push(owner: Owner, subscription: dict, label: str) -> None:
    if not allowed_channels().get("webpush"):
        raise ValueError("Browser push is not available.")
    web_push.subscribe(subscription, label, owner=owner)


def unsubscribe_push(owner: Owner, target: str) -> None:
    web_push.unsubscribe(target, owner=owner)


# --------------------------------------------------------------------------- sending


def _absolute(url: str) -> str:
    """The link on the manager's public hostname, or "" when that is not known."""
    try:
        from core.public_hostnames import MANAGER_KEY, load_hostnames

        host = str(
            (load_hostnames().get(MANAGER_KEY) or {}).get("last_published") or ""
        ).strip()
    except Exception:
        return ""
    return f"https://{host}{url}" if host and url else ""


def _send(
    owner: Owner,
    channel: str,
    event: str,
    title: str,
    body: str,
    url: str,
    email: str = "",
) -> None:
    link = _absolute(url)
    text = f"{body}\n\n{link}" if link else body
    if channel == "webpush":
        web_push.send_all(
            title, body, "info", owner=owner, url=url or None, tag=f"amm-{event}"
        )
    elif channel == "email":
        cfg = _admin_email()
        address = email or member_email(owner)
        if not email_ready(cfg) or not address:
            raise ValueError("E-mail is not available for your account.")
        notifications.send_email(
            title, text, {"email": {**cfg, "recipients": [address]}}
        )
    elif channel == "ntfy":
        topic = _prefs(owner)["ntfy"]["topic"]
        if not topic:
            raise ValueError("Add an ntfy topic first.")
        notifications.send_ntfy(
            {"server": ntfy_server(), "topic": topic}, title, text, "info", event
        )
    else:
        raise ValueError("Unknown channel.")


def _granted(owner: Owner) -> bool:
    return _media_users().version(*owner) is not None


def notify_member(
    owner: Owner, event: str, title: str, body: str, url: str = ""
) -> list[str]:
    """Send ``event`` to the member's enabled, allowed channels. Never raises; returns the failures."""
    failures: list[str] = []
    try:
        if event not in EVENTS or not _granted(owner):
            return []
        prefs = _prefs(owner)
        if not prefs["events"][event]:
            return []
        allowed = allowed_channels()
        wanted = [
            name
            for name, on in (
                ("webpush", prefs["webpush"]),
                ("email", prefs["email"]),
                ("ntfy", prefs["ntfy"]["enabled"]),
            )
            if on and allowed.get(name)
        ]
        for channel in wanted:
            try:
                _send(owner, channel, event, title, body, url)
            except RuntimeError as exc:
                if channel == "webpush" and "No devices" in str(exc):
                    continue
                failures.append(channel)
                logger.warning(
                    "Member notification '%s' via %s not sent: %s",
                    event,
                    channel,
                    type(exc).__name__,
                )
            except Exception as exc:
                failures.append(channel)
                logger.warning(
                    "Member notification '%s' via %s not sent: %s",
                    event,
                    channel,
                    type(exc).__name__,
                )
    except Exception as exc:  # callers rely on this never raising
        logger.warning("Member notification '%s' failed: %s", event, type(exc).__name__)
        return ["all"]
    return failures


def send_test(owner: Owner, channel: str) -> None:
    """Send a test through one of the member's channels; raises with a message for the member."""
    if channel not in CHANNELS or not allowed_channels().get(channel):
        raise ValueError("That channel is not available.")
    try:
        _send(
            owner,
            channel,
            "test",
            "Test notification",
            "Notifications for your account arrive here.",
            "/#/home",
        )
    except RuntimeError as exc:
        if channel == "webpush" and "No devices" not in str(exc):
            # The member picks the push endpoint: never echo statuses or network errors back to them.
            logger.warning("Member test push failed: %s", exc)
            raise ValueError("Push delivery failed.") from None
        raise ValueError(str(exc)) from None
    except ValueError as exc:
        raise ValueError(str(exc)) from None
    except Exception as exc:
        raise ValueError(f"Could not send ({type(exc).__name__}).") from None
