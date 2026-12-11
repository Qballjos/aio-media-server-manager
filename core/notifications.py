"""Notifications: the manager's own events (apps, VPN, Cloudflare tunnel, updates, disk, backups,
security, resources) sent to Discord, e-mail, a generic webhook, ntfy, Gotify, Pushover, Telegram
and browser push.

Settings live in ``config/notifications.json``; every token, password or URL that embeds a token
lives in the encrypted secret store and is only reported to the UI as ``<field>_saved``.

Routing, in order:

* ``events`` (global) switches an event off for every channel.
* Each channel has its own ``events`` list (default: all) and a ``min_level``:
  ``"all"`` sends info, problems and recoveries; ``"problems"`` sends only problems and their
  ``"ok"`` recoveries (every ``ok`` message is a recovery), dropping plain ``info``.
* Problems always go out immediately. Info and recoveries are held in the digest queue
  (``notifications_digest.json``) while quiet hours are on, or always when a daily/weekly digest is
  chosen. The queue is sent as one message per channel at the digest time (weekly: Mondays), or —
  with the digest off — as soon as quiet hours end.

A loop compares the appliance state every minute and sends a message when something changes (an
app starts crash-looping or stops on its own, the VPN drops, a disk fills up or goes missing, an
update appears, backups go stale, the CPU runs hot), and again when it recovers.
"""

from __future__ import annotations

import asyncio
import html
import json
import logging
import re
import smtplib
import ssl
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

import requests

from core.crypto import secret_store
from core.power_state import scaled
from core.settings import settings

logger = logging.getLogger(__name__)

CONFIG_NAME = "notifications.json"
STATE_NAME = "notifications_state.json"
DIGEST_NAME = "notifications_digest.json"
DISCORD_SECRET = "notify_discord_webhook"
SMTP_PASSWORD_SECRET = "notify_smtp_password"

EVENTS = {
    "apps": "An app keeps crashing, fails to start or stops on its own, and when it recovers",
    "vpn": "The VPN tunnel goes down or comes back",
    "tunnel": "The Cloudflare tunnel disconnects or reconnects",
    "updates": "A new appliance image or app update is available",
    "update_success": "An app or the appliance was updated, or a restore completed",
    "update_failures": "An application update or update check fails",
    "disk": "A storage volume crosses the configured threshold or goes missing",
    "backups": "A backup, transfer or restore test fails",
    "backup_stale": "No backup has succeeded for the configured number of days",
    "security": "Failed sign-ins and lockouts, a new passkey, or two-factor sign-in turned off",
    "resources": "CPU or memory stays above 90%, or the system runs hotter than 85 °C",
}
LEVELS = ("info", "ok", "problem")
MIN_LEVELS = ("all", "problems")
DIGEST_MODES = ("off", "daily", "weekly")
SECURITY = ("starttls", "ssl", "none")
DISK_ALERT_PERCENT = 90.0
DISK_CLEAR_PERCENT = 85.0
CHECK_SECONDS = 60
# A VPN or tunnel must be down for this many checks in a row before it is reported (reconnects are
# normal). Configurable as ``down_checks``; this is the default.
DOWN_CHECKS = 2
# CPU/memory/temperature must stay over the limit this many checks in a row (5 minutes).
RESOURCE_CHECKS = 5
RESOURCE_LIMITS = {  # key: (label, alert at, recovered below, unit)
    "cpu_percent": ("CPU", 90.0, 80.0, "%"),
    "memory_percent": ("Memory", 90.0, 80.0, "%"),
    "temperature": ("Temperature", 85.0, 80.0, " °C"),
}
DIGEST_MAX_ITEMS = 200
MEMBER_CHANNELS = ("webpush", "email", "ntfy")
_STORAGE_LABELS = {
    "config_dir": "Config",
    "download_dir": "Downloads",
    "media_dir": "Media",
}

_DISCORD_WEBHOOK = re.compile(
    r"^https://(?:(?:ptb|canary)\.)?(?:discord\.com|discordapp\.com)/api/webhooks/\d+/[A-Za-z0-9_-]+$"
)
_EMAIL = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$")
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_NTFY_TOPIC = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_TOKEN = re.compile(r"^[A-Za-z0-9._-]{6,200}$")
_PUSHOVER_KEY = re.compile(r"^[A-Za-z0-9]{30}$")
_TELEGRAM_TOKEN = re.compile(r"^\d{3,20}:[A-Za-z0-9_-]{20,80}$")
_TELEGRAM_CHAT = re.compile(r"^(-?\d{1,20}|@[A-Za-z][A-Za-z0-9_]{4,31})$")
_COLORS = {"problem": 0xE5484D, "ok": 0x30A46C, "info": 0x0A6CFF}
_STATUS = {"problem": "Action needed", "ok": "Resolved", "info": "Information"}
_STATUS_DOT = {"problem": "\U0001f534", "ok": "\U0001f7e2", "info": "\U0001f535"}
_CATEGORIES = {
    "apps": "Applications",
    "vpn": "VPN",
    "tunnel": "Cloudflare tunnel",
    "updates": "Updates",
    "update_success": "Updates",
    "update_failures": "Updates",
    "disk": "Storage",
    "backups": "Backups",
    "backup_stale": "Backups",
    "security": "Security",
    "resources": "System resources",
    "test": "Test",
    "digest": "Digest",
}
_URL = re.compile(r"https?://[^\s<>\"']+")
_NTFY_PRIORITY = {"problem": 4, "ok": 3, "info": 2}
_GOTIFY_PRIORITY = {"problem": 8, "ok": 5, "info": 3}
_PUSHOVER_PRIORITY = {"problem": 1, "ok": 0, "info": -1}


# --------------------------------------------------------------------------- validation helpers


def _port(value: Any) -> int:
    try:
        port = int(value)
    except (TypeError, ValueError):
        return 587
    return port if 1 <= port <= 65535 else 587


def parse_recipients(value: str | list[str]) -> list[str]:
    """Comma/space/semicolon separated addresses; raises ValueError naming the first bad one."""
    parts = value if isinstance(value, list) else re.split(r"[\s,;]+", value or "")
    out: list[str] = []
    for part in (p.strip() for p in parts):
        if not part:
            continue
        if not _EMAIL.match(part):
            raise ValueError(f"'{part}' is not an e-mail address.")
        if part not in out:
            out.append(part)
    if len(out) > 10:
        raise ValueError("Use at most 10 recipients.")
    return out


def validate_webhook(url: str) -> str:
    url = (url or "").strip()
    if not _DISCORD_WEBHOOK.match(url):
        raise ValueError(
            "Use a Discord webhook URL (https://discord.com/api/webhooks/…)."
        )
    return url


def _http_url(value: Any, what: str) -> str:
    """An http(s) URL with a host. LAN addresses are allowed: Gotify/ntfy/webhooks often run at home."""
    url = str(value or "").strip()
    parts = urlsplit(url)
    if (
        len(url) > 500
        or parts.scheme not in ("http", "https")
        or not parts.hostname
        or re.search(r"\s", url)
    ):
        raise ValueError(f"{what} must be an http:// or https:// address.")
    return url


def _server_url(value: Any, what: str) -> str:
    return _http_url(value, what).rstrip("/")


def _matching(pattern: re.Pattern[str], message: str) -> Callable[[Any], str]:
    def check(value: Any) -> str:
        text = str(value or "").strip()
        if not pattern.match(text):
            raise ValueError(message)
        return text

    return check


def _hhmm(value: Any, default: str) -> str:
    text = str(value or "").strip()
    return text if _HHMM.match(text) else default


def _event_list(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return list(EVENTS)
    return [key for key in EVENTS if key in value]


# --------------------------------------------------------------------------- channel registry


@dataclass(frozen=True)
class Secret:
    field: str  # name in the form / channel config handed to send()
    key: str  # secret store key
    saved: str  # flag reported to the UI
    validate: Callable[[Any], str]


@dataclass(frozen=True)
class Channel:
    label: str
    defaults: dict[str, Any]
    # clean(raw) -> validated plain (non-secret) fields; raises ValueError.
    clean: Callable[[dict[str, Any]], dict[str, Any]]
    # require(cfg incl. resolved secrets) -> raises ValueError when it cannot be switched on.
    require: Callable[[dict[str, Any]], None]
    # send(cfg incl. resolved secrets, subject, body, level, event); raises on failure.
    send: Callable[[dict[str, Any], str, str, str, str], None]
    secrets: tuple[Secret, ...] = field(default_factory=tuple)


def _clean_email(raw: dict[str, Any]) -> dict[str, Any]:
    security = raw.get("security") or "starttls"
    if security not in SECURITY:
        raise ValueError("Security must be STARTTLS, SSL/TLS or none.")
    sender = str(raw.get("sender") or "").strip()[:200]
    if sender and not _EMAIL.match(sender):
        raise ValueError("The sender must be an e-mail address.")
    return {
        "host": str(raw.get("host") or "").strip()[:253],
        "port": _port(raw.get("port", 587)),
        "security": security,
        "username": str(raw.get("username") or "").strip()[:200],
        "sender": sender,
        "recipients": parse_recipients(raw.get("recipients") or []),
    }


def _require_email(cfg: dict[str, Any]) -> None:
    if not cfg.get("host"):
        raise ValueError("Add the SMTP server to turn e-mail on.")
    if not cfg.get("recipients"):
        raise ValueError("Add at least one recipient to turn e-mail on.")


def _clean_ntfy(raw: dict[str, Any]) -> dict[str, Any]:
    topic = str(raw.get("topic") or "").strip()
    if topic and not _NTFY_TOPIC.match(topic):
        raise ValueError(
            "An ntfy topic uses letters, numbers, - and _ only (up to 64)."
        )
    return {
        "server": _server_url(
            raw.get("server") or "https://ntfy.sh", "The ntfy server"
        ),
        "topic": topic,
    }


def _clean_gotify(raw: dict[str, Any]) -> dict[str, Any]:
    server = str(raw.get("server") or "").strip()
    return {"server": _server_url(server, "The Gotify server") if server else ""}


def _clean_telegram(raw: dict[str, Any]) -> dict[str, Any]:
    chat = str(raw.get("chat_id") or "").strip()
    if chat and not _TELEGRAM_CHAT.match(chat):
        raise ValueError(
            "Use a numeric Telegram chat ID (for example 123456789 or -1001234567890) or @channelname."
        )
    return {"chat_id": chat}


def _needs(*fields: tuple[str, str]) -> Callable[[dict[str, Any]], None]:
    def check(cfg: dict[str, Any]) -> None:
        for name, message in fields:
            if not cfg.get(name):
                raise ValueError(message)

    return check


def _no_fields(_raw: dict[str, Any]) -> dict[str, Any]:
    return {}


CHANNELS: dict[str, Channel] = {
    "discord": Channel(
        label="Discord",
        defaults={},
        clean=_no_fields,
        require=_needs(
            ("webhook_url", "Add a Discord webhook URL to turn Discord on.")
        ),
        send=lambda c, s, b, lvl, e: send_discord(
            s, b, lvl, c.get("webhook_url"), event=e
        ),
        secrets=(
            Secret("webhook_url", DISCORD_SECRET, "webhook_saved", validate_webhook),
        ),
    ),
    "email": Channel(
        label="E-mail",
        defaults={
            "host": "",
            "port": 587,
            "security": "starttls",
            "username": "",
            "sender": "",
            "recipients": [],
        },
        clean=_clean_email,
        require=_require_email,
        send=lambda c, s, b, lvl, e: send_email(
            s, b, {"email": c}, c.get("password"), level=lvl, event=e
        ),
        secrets=(
            Secret(
                "password",
                SMTP_PASSWORD_SECRET,
                "password_saved",
                lambda v: str(v)[:300],
            ),
        ),
    ),
    "webhook": Channel(
        label="Webhook",
        defaults={},
        clean=_no_fields,
        require=_needs(("url", "Add a webhook URL to turn the webhook on.")),
        send=lambda c, s, b, lvl, e: send_webhook(c, s, b, lvl, e),
        secrets=(
            Secret(
                "url",
                "notify_webhook_url",
                "url_saved",
                lambda v: _http_url(v, "The webhook URL"),
            ),
        ),
    ),
    "ntfy": Channel(
        label="ntfy",
        defaults={"server": "https://ntfy.sh", "topic": ""},
        clean=_clean_ntfy,
        require=_needs(("topic", "Add an ntfy topic to turn ntfy on.")),
        send=lambda c, s, b, lvl, e: send_ntfy(c, s, b, lvl, e),
        secrets=(
            Secret(
                "token",
                "notify_ntfy_token",
                "token_saved",
                _matching(_TOKEN, "That does not look like an ntfy access token."),
            ),
        ),
    ),
    "gotify": Channel(
        label="Gotify",
        defaults={"server": ""},
        clean=_clean_gotify,
        require=_needs(
            ("server", "Add the Gotify server to turn Gotify on."),
            ("token", "Add a Gotify app token to turn Gotify on."),
        ),
        send=lambda c, s, b, lvl, e: send_gotify(c, s, b, lvl, e),
        secrets=(
            Secret(
                "token",
                "notify_gotify_token",
                "token_saved",
                _matching(_TOKEN, "That does not look like a Gotify app token."),
            ),
        ),
    ),
    "pushover": Channel(
        label="Pushover",
        defaults={},
        clean=_no_fields,
        require=_needs(
            ("user_key", "Add your Pushover user key to turn Pushover on."),
            ("app_token", "Add a Pushover app token to turn Pushover on."),
        ),
        send=lambda c, s, b, lvl, e: send_pushover(c, s, b, lvl, e),
        secrets=(
            Secret(
                "user_key",
                "notify_pushover_user",
                "user_key_saved",
                _matching(
                    _PUSHOVER_KEY, "A Pushover user key is 30 letters and numbers."
                ),
            ),
            Secret(
                "app_token",
                "notify_pushover_token",
                "app_token_saved",
                _matching(
                    _PUSHOVER_KEY, "A Pushover app token is 30 letters and numbers."
                ),
            ),
        ),
    ),
    "telegram": Channel(
        label="Telegram",
        defaults={"chat_id": ""},
        clean=_clean_telegram,
        require=_needs(
            ("bot_token", "Add a Telegram bot token to turn Telegram on."),
            ("chat_id", "Add a Telegram chat ID to turn Telegram on."),
        ),
        send=lambda c, s, b, lvl, e: send_telegram(c, s, b, lvl, e),
        secrets=(
            Secret(
                "bot_token",
                "notify_telegram_token",
                "bot_token_saved",
                _matching(
                    _TELEGRAM_TOKEN,
                    "That does not look like a Telegram bot token (123456:ABC…).",
                ),
            ),
        ),
    ),
    "webpush": Channel(
        label="Browser push",
        defaults={},
        clean=_no_fields,
        require=lambda _c: None,
        send=lambda _c, s, b, lvl, _e: send_webpush(s, b, lvl),
    ),
}


# --------------------------------------------------------------------------- settings


def _config_path() -> Path:
    return Path(settings.config_dir) / CONFIG_NAME


def _channel_default(name: str) -> dict[str, Any]:
    base = {"enabled": False, "events": list(EVENTS), "min_level": "all"}
    base.update(json.loads(json.dumps(CHANNELS[name].defaults)))
    return base


def _default_config() -> dict[str, Any]:
    config: dict[str, Any] = {name: _channel_default(name) for name in CHANNELS}
    config.update(
        {
            "disk_alert_percent": 90,
            "disk_clear_percent": 85,
            "events": {key: True for key in EVENTS},
            "quiet_hours": {"enabled": False, "start": "22:00", "end": "07:00"},
            "digest": "off",
            "digest_time": "08:00",
            "down_checks": DOWN_CHECKS,
            "backup_stale_days": 7,
        }
    )
    return config


def _webpush_active() -> bool:
    try:
        from core import web_push

        return bool(web_push.list_subscriptions())
    except Exception:
        return False


def _load_channel(name: str, raw: Any) -> dict[str, Any]:
    out = _channel_default(name)
    if not isinstance(raw, dict):
        return out
    out["enabled"] = bool(raw.get("enabled"))
    out["events"] = _event_list(raw.get("events"))
    out["min_level"] = (
        raw.get("min_level") if raw.get("min_level") in MIN_LEVELS else "all"
    )
    if (
        name == "email"
    ):  # older files may hold addresses that no longer validate: drop just those
        raw = {
            **raw,
            "recipients": [
                r
                for r in (raw.get("recipients") or [])
                if isinstance(r, str) and _EMAIL.match(r)
            ][:10],
        }
    try:
        out.update(CHANNELS[name].clean(raw))
    except ValueError:
        # A hand-edited or older file with one bad field: keep what is valid, never fail to load.
        for key, default in CHANNELS[name].defaults.items():
            try:
                out[key] = CHANNELS[name].clean(
                    {**CHANNELS[name].defaults, key: raw.get(key, default)}
                )[key]
            except (ValueError, KeyError):
                out[key] = default
    return out


def load_config() -> dict[str, Any]:
    config = _default_config()
    try:
        data = json.loads(_config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    for name in CHANNELS:
        config[name] = _load_channel(name, data.get(name))
    # Browser push is on exactly when a device is subscribed (managed in WebPushSettings.vue).
    config["webpush"]["enabled"] = _webpush_active()
    events = data.get("events") or {}
    config["events"] = {key: bool(events.get(key, True)) for key in EVENTS}
    alert = data.get("disk_alert_percent", 90)
    clear = data.get("disk_clear_percent", 85)
    if (
        isinstance(alert, (int, float))
        and isinstance(clear, (int, float))
        and 1 <= clear < alert <= 99
    ):
        config.update(disk_alert_percent=alert, disk_clear_percent=clear)
    quiet = data.get("quiet_hours") if isinstance(data.get("quiet_hours"), dict) else {}
    config["quiet_hours"] = {
        "enabled": bool(quiet.get("enabled")),
        "start": _hhmm(quiet.get("start"), "22:00"),
        "end": _hhmm(quiet.get("end"), "07:00"),
    }
    config["digest"] = (
        data.get("digest") if data.get("digest") in DIGEST_MODES else "off"
    )
    config["digest_time"] = _hhmm(data.get("digest_time"), "08:00")
    down = data.get("down_checks", DOWN_CHECKS)
    config["down_checks"] = (
        down if isinstance(down, int) and 1 <= down <= 30 else DOWN_CHECKS
    )
    stale = data.get("backup_stale_days", 7)
    config["backup_stale_days"] = (
        stale if isinstance(stale, int) and 0 <= stale <= 365 else 7
    )
    members = data.get("members") if isinstance(data.get("members"), dict) else {}
    allowed = (
        members.get("channels") if isinstance(members.get("channels"), dict) else {}
    )
    # Which channels media members may use for their own alerts (core/member_notifications.py).
    config["members"] = {
        "channels": {key: bool(allowed.get(key, True)) for key in MEMBER_CHANNELS}
    }
    return config


def save_member_channels(channels: dict[str, bool]) -> dict[str, bool]:
    """Store which channels media members may use; keys not given keep their saved value."""
    config = load_config()
    current = config["members"]["channels"]
    current.update(
        {key: bool(value) for key, value in channels.items() if key in MEMBER_CHANNELS}
    )
    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return current


def _saved_secret(secret: Secret) -> str:
    return (secret_store.get_secret(secret.key) or "").strip()


def _secret_change(secret: Secret, value: Any) -> str | None:
    """``None`` keeps the saved secret (returns None), ``""`` removes it (returns ""), else the validated value."""
    if value is None:
        return None
    return secret.validate(value) if str(value).strip() else ""


# The field that says where a channel's secret is sent. A saved secret is never reused for a new one.
_HOST_FIELDS = {"email": "host", "ntfy": "server", "gotify": "server"}


def _guard_moved_secrets(
    name: str,
    cfg: dict[str, Any],
    given: dict[str, Any] | None,
    saved_cfg: dict[str, Any],
    *,
    blank_reuses: bool,
) -> None:
    """Raise when ``cfg`` points at another host than ``saved_cfg`` while a saved secret would be reused.

    ``blank_reuses``: a blank form value falls back to the saved secret (tests) instead of removing it (saves).
    """
    host_field = _HOST_FIELDS.get(name)
    if not host_field:
        return
    new_host = str(cfg.get(host_field) or "").strip().rstrip("/").lower()
    old_host = str(saved_cfg.get(host_field) or "").strip().rstrip("/").lower()
    if not new_host or new_host == old_host:
        return
    for secret in CHANNELS[name].secrets:
        value = (given or {}).get(secret.field)
        reused = value is None or (blank_reuses and not str(value).strip())
        if reused and _saved_secret(secret):
            raise ValueError(
                f"The {CHANNELS[name].label} server changed. Enter the {secret.field.replace('_', ' ')} again."
            )


def _resolved(
    name: str, cfg: dict[str, Any], overrides: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Channel config with its secrets filled in: a non-blank override wins over the saved value."""
    out = dict(cfg)
    for secret in CHANNELS[name].secrets:
        given = (overrides or {}).get(secret.field)
        out[secret.field] = (
            secret.validate(given)
            if given not in (None, "") and str(given).strip()
            else _saved_secret(secret)
        )
    return out


def _clean_channel_settings(name: str, raw: dict[str, Any]) -> dict[str, Any]:
    min_level = raw.get("min_level") or "all"
    if min_level not in MIN_LEVELS:
        raise ValueError("Choose all messages or problems only.")
    out = {
        "enabled": bool(raw.get("enabled")),
        "events": _event_list(raw.get("events")),
        "min_level": min_level,
    }
    out.update(CHANNELS[name].clean(raw))
    return out


def save_config(
    *,
    discord_enabled: bool | None = None,
    webhook_url: str | None = None,
    email: dict[str, Any] | None = None,
    smtp_password: str | None = None,
    events: dict[str, bool] | None = None,
    disk_alert_percent: float = 90,
    disk_clear_percent: float = 85,
    channels: dict[str, dict[str, Any]] | None = None,
    quiet_hours: dict[str, Any] | None = None,
    digest: str | None = None,
    digest_time: str | None = None,
    down_checks: int | None = None,
    backup_stale_days: int | None = None,
) -> dict[str, Any]:
    """Validate and store.

    ``channels`` maps a channel name to its settings (plain fields plus its secret fields). Channels
    that are not given keep what is saved. For a secret ``None`` keeps the saved one and ``""``
    removes it. The older ``discord_enabled``/``webhook_url``/``email``/``smtp_password`` keywords
    still set Discord and e-mail. ``None`` for the global options keeps them.
    """
    if not 1 <= disk_clear_percent < disk_alert_percent <= 99:
        raise ValueError(
            "Recovery threshold must be lower than the warning threshold (1–99%)."
        )
    given: dict[str, dict[str, Any]] = {
        k: dict(v) for k, v in (channels or {}).items() if k in CHANNELS
    }
    if discord_enabled is not None or webhook_url is not None:
        given.setdefault("discord", {}).update(
            enabled=bool(discord_enabled), webhook_url=webhook_url
        )
    if email is not None or smtp_password is not None:
        given.setdefault("email", {}).update(email or {})
        given["email"].setdefault("password", smtp_password)

    config = load_config()
    cleaned: dict[str, dict[str, Any]] = {}
    for name, raw in given.items():
        cleaned[name] = _clean_channel_settings(name, raw)
        if "events" not in raw:
            cleaned[name]["events"] = config[name]["events"]
    for name, cfg in cleaned.items():
        _guard_moved_secrets(name, cfg, given[name], config[name], blank_reuses=False)
    # Validate every secret before storing any, then check what each enabled channel needs.
    changes = [
        (s, _secret_change(s, raw.get(s.field)))
        for name, raw in given.items()
        for s in CHANNELS[name].secrets
    ]
    for secret, value in changes:
        if value:
            secret_store.save_secret(secret.key, value)
        elif value == "":
            secret_store.delete_secret(secret.key)
    for name, cfg in cleaned.items():
        if cfg["enabled"]:
            CHANNELS[name].require(_resolved(name, cfg))
        config[name] = cfg

    if events is not None:
        config["events"] = {key: bool(events.get(key, True)) for key in EVENTS}
    config.update(
        disk_alert_percent=disk_alert_percent, disk_clear_percent=disk_clear_percent
    )
    if quiet_hours is not None:
        start, end = str(quiet_hours.get("start") or ""), str(
            quiet_hours.get("end") or ""
        )
        if not (_HHMM.match(start) and _HHMM.match(end)):
            raise ValueError("Use HH:MM for the quiet hours.")
        config["quiet_hours"] = {
            "enabled": bool(quiet_hours.get("enabled")),
            "start": start,
            "end": end,
        }
    if digest is not None:
        if digest not in DIGEST_MODES:
            raise ValueError("The digest is off, daily or weekly.")
        config["digest"] = digest
    if digest_time is not None:
        if not _HHMM.match(digest_time):
            raise ValueError("Use HH:MM for the digest time.")
        config["digest_time"] = digest_time
    if down_checks is not None:
        if not 1 <= int(down_checks) <= 30:
            raise ValueError("The down delay is 1 to 30 minutes.")
        config["down_checks"] = int(down_checks)
    if backup_stale_days is not None:
        if not 0 <= int(backup_stale_days) <= 365:
            raise ValueError("Backup age is 0 (off) to 365 days.")
        config["backup_stale_days"] = int(backup_stale_days)

    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return public_config()


def _webhook() -> str:
    return (secret_store.get_secret(DISCORD_SECRET) or "").strip()


def public_config() -> dict[str, Any]:
    """The settings for the UI: secrets are only reported as present, never returned."""
    config = load_config()
    for name, channel in CHANNELS.items():
        for secret in channel.secrets:
            config[name][secret.saved] = bool(_saved_secret(secret))
    config["event_labels"] = EVENTS
    return config


def any_channel_enabled(config: dict[str, Any] | None = None) -> bool:
    config = config or load_config()
    return any(config[name]["enabled"] for name in CHANNELS)


# --------------------------------------------------------------------------- sending


def _instance_name() -> str:
    try:
        from core import branding

        return branding.public_branding().get("title") or "AIO Media Server Manager"
    except Exception:
        return "AIO Media Server Manager"


def _post(label: str, url: str, **kwargs: Any) -> requests.Response:
    """POST without redirects. Errors never include the URL: several channels carry a token in it."""
    try:
        res = requests.post(url, timeout=10, allow_redirects=False, **kwargs)
    except requests.RequestException as exc:
        raise RuntimeError(f"Could not reach {label} ({type(exc).__name__}).") from None
    if res.status_code >= 300:
        raise RuntimeError(f"{label} answered HTTP {res.status_code}.")
    return res


def _status(level: str) -> str:
    return _STATUS.get(level, _STATUS["info"])


def _category(event: str) -> str:
    return _CATEGORIES.get(event, event.replace("_", " ").capitalize())


def _footer(level: str, event: str) -> str:
    parts = [_status(level)]
    if event:
        parts.append(_category(event))
    return " · ".join(parts)


def _sent_at() -> str:
    try:
        return _local_now().strftime("%a %d %b %Y, %H:%M %Z").strip()
    except Exception:
        return datetime.now(timezone.utc).strftime("%a %d %b %Y, %H:%M UTC")


def _html_text(text: str) -> str:
    """Escaped text with clickable links and line breaks kept."""
    escaped = html.escape(text)
    linked = _URL.sub(
        lambda m: f'<a href="{m.group(0)}" style="color:#0a6cff;text-decoration:none">{m.group(0)}</a>',
        escaped,
    )
    return linked.replace("\n", "<br>")


def _email_html(subject: str, body: str, level: str, event: str) -> str:
    color = f"#{_COLORS.get(level, _COLORS['info']):06x}"
    instance = html.escape(_instance_name())
    paragraphs = "".join(
        f'<p style="margin:0 0 14px;font-size:15px;line-height:1.55;color:#30343b">{_html_text(chunk.strip())}</p>'
        for chunk in body.split("\n\n")
        if chunk.strip()
    )
    meta = html.escape(_footer(level, event))
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(subject)}</title></head>
<body style="margin:0;padding:0;background:#f4f5f7;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f4f5f7;padding:32px 16px">
<tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px">
<tr><td style="padding:0 4px 12px;font-size:13px;font-weight:600;letter-spacing:.02em;color:#5f6670">{instance}</td></tr>
<tr><td style="background:#ffffff;border:1px solid #e3e5e8;border-top:4px solid {color};border-radius:8px;padding:28px 28px 14px">
<div style="margin:0 0 10px;font-size:12px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:{color}">{meta}</div>
<h1 style="margin:0 0 16px;font-size:20px;line-height:1.3;font-weight:600;color:#111418">{html.escape(subject)}</h1>
{paragraphs}
</td></tr>
<tr><td style="padding:14px 4px 0;font-size:12px;line-height:1.5;color:#8a9099">Sent by {instance} on {html.escape(_sent_at())}.</td></tr>
</table>
</td></tr>
</table>
</body></html>"""


def send_discord(
    subject: str,
    body: str,
    level: str = "info",
    url: str | None = None,
    *,
    event: str = "",
) -> None:
    url = url or _webhook()
    if not url:
        raise ValueError("No Discord webhook saved.")
    embed = {
        "author": {"name": _instance_name()[:256]},
        "title": subject[:256],
        "description": body[:4000],
        "color": _COLORS.get(level, _COLORS["info"]),
        "footer": {"text": _footer(level, event)[:2048]},
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    payload = {
        "username": _instance_name()[:80],
        "embeds": [embed],
        "allowed_mentions": {"parse": []},
    }
    # ponytail: no redirects — the URL is pinned to Discord by validate_webhook.
    _post("Discord", url, json=payload)


def send_email(
    subject: str,
    body: str,
    config: dict[str, Any] | None = None,
    password: str | None = None,
    *,
    level: str = "info",
    event: str = "",
) -> None:
    email = (config or load_config())["email"]
    if not email["host"] or not email["recipients"]:
        raise ValueError("Set the SMTP server and at least one recipient first.")
    message = EmailMessage()
    message["Subject"] = f"[{_instance_name()}] {subject}"
    message["From"] = email["sender"] or email["username"] or email["recipients"][0]
    message["To"] = ", ".join(email["recipients"])
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = make_msgid(
        domain=str(message["From"]).rpartition("@")[2].strip("> ") or None
    )
    message.set_content(
        f"{subject}\n\n{body}\n\n--\nSent by {_instance_name()} on {_sent_at()}.\n"
    )
    message.add_alternative(_email_html(subject, body, level, event), subtype="html")
    if password is None or password == "":
        password = secret_store.get_secret(SMTP_PASSWORD_SECRET) or ""
    context = ssl.create_default_context()
    if email["security"] == "ssl":
        client: smtplib.SMTP = smtplib.SMTP_SSL(
            email["host"], email["port"], timeout=15, context=context
        )
    else:
        client = smtplib.SMTP(email["host"], email["port"], timeout=15)
    with client:
        if email["security"] == "starttls":
            client.starttls(context=context)
        if email["username"]:
            client.login(email["username"], password)
        client.send_message(message)


def send_webhook(
    cfg: dict[str, Any], subject: str, body: str, level: str, event: str
) -> None:
    if not cfg.get("url"):
        raise ValueError("No webhook URL saved.")
    payload = {
        "title": subject[:256],
        "message": body[:4000],
        "level": level,
        "event": event,
        "instance": _instance_name(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    _post("The webhook", cfg["url"], json=payload)


def send_ntfy(
    cfg: dict[str, Any], subject: str, body: str, level: str, event: str
) -> None:
    if not cfg.get("topic"):
        raise ValueError("No ntfy topic set.")
    # JSON publishing keeps non-ASCII titles out of HTTP headers.
    payload = {
        "topic": cfg["topic"],
        "title": f"{_instance_name()}: {subject}"[:250],
        "message": body[:4000],
        "priority": _NTFY_PRIORITY.get(level, 3),
        "tags": [
            {"problem": "warning", "ok": "white_check_mark"}.get(
                level, "information_source"
            ),
            event,
        ],
    }
    headers = {"Authorization": f"Bearer {cfg['token']}"} if cfg.get("token") else {}
    _post("ntfy", cfg.get("server") or "https://ntfy.sh", json=payload, headers=headers)


def send_gotify(
    cfg: dict[str, Any], subject: str, body: str, level: str, _event: str
) -> None:
    if not cfg.get("server") or not cfg.get("token"):
        raise ValueError("Set the Gotify server and app token first.")
    payload = {
        "title": subject[:250],
        "message": body[:4000],
        "priority": _GOTIFY_PRIORITY.get(level, 5),
    }
    _post(
        "Gotify",
        f"{cfg['server']}/message",
        json=payload,
        headers={"X-Gotify-Key": cfg["token"]},
    )


def send_pushover(
    cfg: dict[str, Any], subject: str, body: str, level: str, _event: str
) -> None:
    if not cfg.get("user_key") or not cfg.get("app_token"):
        raise ValueError("Set the Pushover user key and app token first.")
    data = {
        "token": cfg["app_token"],
        "user": cfg["user_key"],
        "title": subject[:250],
        "message": body[:1024],
        "priority": _PUSHOVER_PRIORITY.get(level, 0),
        "timestamp": int(time.time()),
    }
    _post("Pushover", "https://api.pushover.net/1/messages.json", data=data)


def send_telegram(
    cfg: dict[str, Any], subject: str, body: str, level: str, event: str
) -> None:
    if not cfg.get("bot_token") or not cfg.get("chat_id"):
        raise ValueError("Set the Telegram bot token and chat ID first.")
    dot = _STATUS_DOT.get(level, _STATUS_DOT["info"])
    footer = html.escape(f"{_instance_name()} · {_footer(level, event)}")
    # Trim the body before escaping so the cut never splits an HTML entity.
    text = f"{dot} <b>{html.escape(subject[:250])}</b>\n\n{html.escape(body[:3500])}\n\n<i>{footer}</i>"
    payload = {
        "chat_id": cfg["chat_id"],
        "text": text,
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
    }
    _post(
        "Telegram",
        f"https://api.telegram.org/bot{cfg['bot_token']}/sendMessage",
        json=payload,
    )


def send_webpush(subject: str, body: str, level: str) -> None:
    """Browser push lives in ``core.web_push``: ``send_all(subject, body, level)`` to every subscription."""
    try:
        from core import web_push
    except ImportError:
        raise RuntimeError("Browser push is not available in this version.") from None
    web_push.send_all(subject, body, level)


def _wants(cfg: dict[str, Any], event: str, level: str) -> bool:
    if event not in cfg.get("events", EVENTS):
        return False
    return not (cfg.get("min_level") == "problems" and level == "info")


def _dispatch(
    config: dict[str, Any], event: str, subject: str, body: str, level: str
) -> list[str]:
    failures: list[str] = []
    for name, channel in CHANNELS.items():
        cfg = config[name]
        if not cfg.get("enabled") or not _wants(cfg, event, level):
            continue
        try:
            channel.send(_resolved(name, cfg), subject, body, level, event)
        except Exception as exc:
            failures.append(f"{channel.label}: {exc}")
    for failure in failures:
        logger.warning("Notification '%s' not sent — %s", subject, failure)
    return failures


def notify(event: str, subject: str, body: str, level: str = "info") -> list[str]:
    """Send to every enabled channel that wants ``event``. Never raises; returns the failures.

    Problems go out immediately. Info and recoveries wait in the digest during quiet hours or when
    a digest is chosen.
    """
    try:
        record_incident(event, subject, body, level)
        config = load_config()
        if not config["events"].get(event, False):
            return []
        if level != "problem" and _hold_for_digest(config, _local_now()):
            _queue_digest(event, subject, body, level)
            return []
        return _dispatch(config, event, subject, body, level)
    except Exception as exc:  # callers rely on this never raising
        logger.warning("Notification '%s' failed: %s", subject, exc)
        return [str(exc)]


def send_test(channel: str, form: dict[str, Any] | None = None) -> None:
    """Send a test through ``channel`` using the form's unsaved values; blank secrets use the saved ones."""
    if channel not in CHANNELS:
        raise ValueError("Unknown channel.")
    if form is None:
        cfg = load_config()[channel]
    else:
        cfg = _clean_channel_settings(channel, {**form, "enabled": True})
        _guard_moved_secrets(
            channel, cfg, form, load_config()[channel], blank_reuses=True
        )
    resolved = _resolved(channel, cfg, form)
    CHANNELS[channel].require(resolved)
    subject = "Test notification"
    body = "Notifications from this appliance arrive here. You can change what is sent in Settings → Notifications."
    CHANNELS[channel].send(resolved, subject, body, "info", "test")


_history_lock = threading.RLock()


def incident_history() -> list[dict[str, Any]]:
    with _history_lock:
        try:
            value = json.loads(
                (Path(settings.config_dir) / "incidents.json").read_text()
            )
            return value[-100:] if isinstance(value, list) else []
        except (OSError, ValueError):
            return []


def record_incident(event: str, subject: str, body: str, level: str) -> None:
    from core.log_redactor import redact_log_line

    with _history_lock:
        rows = incident_history()
        rows.append(
            {
                "at": time.time(),
                "event": event,
                "level": level,
                "subject": redact_log_line(subject)[:200],
                "body": redact_log_line(body)[:2000],
            }
        )
        path = Path(settings.config_dir) / "incidents.json"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(rows[-100:]))
            temporary.replace(path)
        except OSError:
            logger.warning("Could not store incident history")


# --------------------------------------------------------------------------- quiet hours + digest


_digest_lock = threading.RLock()


def _local_now(now: datetime | None = None) -> datetime:
    from core.update_schedule import local_now

    return local_now(getattr(settings, "timezone", "") or "UTC", now=now)


def _minutes(hhmm: str) -> int:
    hour, minute = hhmm.split(":")
    return int(hour) * 60 + int(minute)


def in_quiet_hours(quiet: dict[str, Any], local: datetime) -> bool:
    """True inside [start, end) local time; a window like 22:00–07:00 wraps midnight. start == end is off."""
    if not quiet.get("enabled"):
        return False
    start, end, now = (
        _minutes(quiet["start"]),
        _minutes(quiet["end"]),
        local.hour * 60 + local.minute,
    )
    if start == end:
        return False
    return start <= now < end if start < end else now >= start or now < end


def _hold_for_digest(config: dict[str, Any], local: datetime) -> bool:
    return config["digest"] != "off" or in_quiet_hours(config["quiet_hours"], local)


def _digest_path() -> Path:
    return Path(settings.config_dir) / DIGEST_NAME


def _load_digest() -> dict[str, Any]:
    try:
        data = json.loads(_digest_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    items = data.get("items")
    return {
        "items": items if isinstance(items, list) else [],
        "last_sent_at": data.get("last_sent_at"),
    }


def _save_digest(state: dict[str, Any]) -> None:
    path = _digest_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(state), encoding="utf-8")
        temporary.replace(path)
    except OSError as exc:
        logger.warning("Could not store the notification digest: %s", exc)


def _queue_digest(event: str, subject: str, body: str, level: str) -> None:
    with _digest_lock:
        state = _load_digest()
        state["items"] = (
            state["items"]
            + [
                {
                    "at": time.time(),
                    "event": event,
                    "level": level,
                    "subject": subject[:200],
                    "body": body[:1000],
                }
            ]
        )[-DIGEST_MAX_ITEMS:]
        _save_digest(state)


def _last_due(config: dict[str, Any], local: datetime) -> datetime:
    """The latest scheduled digest moment at or before ``local`` (weekly digests go out on Mondays)."""
    hour, minute = (int(x) for x in config["digest_time"].split(":"))
    due = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if due > local:
        due -= timedelta(days=1)
    if config["digest"] == "weekly":
        due -= timedelta(days=due.weekday())
    return due


def _digest_message(items: list[dict[str, Any]], *, quiet: bool) -> tuple[str, str]:
    lines = []
    for item in items:
        stamp = _local_now(
            datetime.fromtimestamp(float(item.get("at") or 0), tz=timezone.utc)
        ).strftime("%a %H:%M")
        lines.append(f"• {stamp} — {item.get('subject', '')}")
    title = "While quiet hours were on" if quiet else "Notification digest"
    count = f"{len(items)} message{'s' if len(items) != 1 else ''}"
    return f"{title}: {count}", "\n".join(lines)[:3800]


def _send_digest(
    config: dict[str, Any], items: list[dict[str, Any]], *, quiet: bool
) -> list[str]:
    failures: list[str] = []
    for name, channel in CHANNELS.items():
        cfg = config[name]
        if not cfg.get("enabled"):
            continue
        mine = [
            i
            for i in items
            if config["events"].get(i.get("event"), False)
            and _wants(cfg, i.get("event", ""), i.get("level", "info"))
        ]
        if not mine:
            continue
        subject, body = _digest_message(mine, quiet=quiet)
        try:
            channel.send(_resolved(name, cfg), subject, body, "info", "digest")
        except Exception as exc:
            failures.append(f"{channel.label}: {exc}")
    for failure in failures:
        logger.warning("Notification digest not sent — %s", failure)
    return failures


def digest_tick(now: datetime | None = None) -> bool:
    """Send the queued messages when due. Returns True when a digest went out."""
    config = load_config()
    local = _local_now(now)
    with _digest_lock:
        state = _load_digest()
        items = state["items"]
        if config["digest"] == "off":
            # Only quiet hours queue anything: send it once they end.
            if not items or in_quiet_hours(config["quiet_hours"], local):
                return False
            _save_digest({"items": [], "last_sent_at": local.timestamp()})
            _send_digest(config, items, quiet=True)
            return True
        last = state.get("last_sent_at")
        if not isinstance(last, (int, float)):
            _save_digest({"items": items, "last_sent_at": local.timestamp()})
            return False
        if last >= _last_due(config, local).timestamp():
            return False
        _save_digest({"items": [], "last_sent_at": local.timestamp()})
    if not items:
        return False
    _send_digest(config, items, quiet=False)
    return True


# --------------------------------------------------------------------------- watching


def _temperature() -> float | None:
    try:
        import psutil

        readings = psutil.sensors_temperatures()  # Linux/FreeBSD only
    except (AttributeError, OSError, ImportError, RuntimeError):
        return None
    values = [
        r.current
        for entries in (readings or {}).values()
        for r in entries
        if r.current and 0 < r.current < 150
    ]
    return max(values) if values else None


def _last_backup_at() -> float | None:
    """Newest successful backup: the backup job state or the newest archive, whichever is later."""
    from core.backup_jobs import backup_jobs

    times: list[float] = []
    try:
        last = backup_jobs.public_status().get("last_backup_at")
        if isinstance(last, (int, float)):
            times.append(float(last))
    except Exception as exc:
        logger.debug("notifications: backup status failed: %s", exc)
    try:
        newest = backup_jobs.manager.list_backups()[:1]
        if newest and isinstance(newest[0].get("created_at"), (int, float)):
            times.append(float(newest[0]["created_at"]))
    except Exception as exc:
        logger.debug("notifications: backup list failed: %s", exc)
    if times:
        return max(times)
    try:  # never backed up: count from the end of setup
        from core.wizard import wizard_engine

        return wizard_engine.completed_at()
    except Exception:
        return None


def snapshot(*, disks: bool = True) -> dict[str, Any]:
    """The facts the loop compares: sick, running and self-stopped apps, VPN/tunnel up, pending
    updates; with ``disks`` (the full check) also full and missing disks (a test write per data
    path), CPU/memory/temperature and backup age."""
    from core.cloudflare_tunnel import cloudflare_tunnel
    from core.supervisor import ProcessSupervisor
    from core.vpn import vpn_manager

    config = load_config()
    snap: dict[str, Any] = {
        "sick_apps": {},
        "running_apps": [],
        "stopped_apps": [],
        "vpn_up": None,
        "tunnel_up": None,
        "updates": [],
        "full_disks": {},
        "missing_disks": [],
    }
    try:
        for item in ProcessSupervisor.get().list_processes():
            state = item.get("state")
            if state in {"crash_loop", "failed"}:
                snap["sick_apps"][item["name"]] = state
            elif state == "running":
                snap["running_apps"].append(item["name"])
            elif state == "stopped" and item.get("pid") is not None:
                # The supervisor drops the process handle (pid None) when it stops an app itself
                # (user stop, uninstall, shutdown). A stopped app that still reports a pid exited on
                # its own and was not restarted (for example a clean exit under "on_failure").
                snap["stopped_apps"].append(item["name"])
    except Exception as exc:
        logger.debug("notifications: process list failed: %s", exc)
    if settings.vpn_enabled:
        try:
            snap["vpn_up"] = bool(vpn_manager.status().get("tunnel_up"))
        except Exception:
            snap["vpn_up"] = None
    if settings.cloudflare_tunnel_enabled:
        try:
            snap["tunnel_up"] = bool(cloudflare_tunnel.status().get("connected"))
        except Exception:
            snap["tunnel_up"] = None
    try:
        from core.update_schedule import scheduler

        status = scheduler.public_status()
        names = [
            f"{a.get('display_name') or a.get('name')} {a.get('latest_version') or ''}".strip()
            for a in status.get("available") or []
        ]
        appliance = status.get("appliance") or {}
        if appliance.get("update_available"):
            names.append("Appliance image")
        snap["updates"] = sorted(names)
    except Exception as exc:
        logger.debug("notifications: update status failed: %s", exc)
    snap.update(
        {
            key: config[key]
            for key in (
                "disk_alert_percent",
                "disk_clear_percent",
                "down_checks",
                "backup_stale_days",
            )
        }
    )
    if not disks:
        return snap
    try:
        import psutil

        from core.storage import StorageManager

        for key, info in StorageManager(settings).validate_all().items():
            label = _STORAGE_LABELS.get(key, key)
            if info.exists:
                snap["full_disks"][label] = psutil.disk_usage(str(info.path)).percent
            else:
                snap["missing_disks"].append(label)
    except Exception as exc:
        logger.debug("notifications: disk check failed: %s", exc)
    try:
        import psutil

        snap["cpu_percent"] = psutil.cpu_percent(
            interval=None
        )  # since the previous check
        snap["memory_percent"] = psutil.virtual_memory().percent
    except Exception as exc:
        logger.debug("notifications: resource check failed: %s", exc)
    snap["temperature"] = _temperature()
    if config["backup_stale_days"]:
        last = _last_backup_at()
        snap["backup_age_days"] = (
            None if last is None else max(0.0, (time.time() - last) / 86400)
        )
    return snap


class Watcher:
    """Turns two snapshots into messages. Kept free of I/O so the transitions are easy to test."""

    def __init__(self, notified_updates: list[str] | None = None) -> None:
        self.sick: set[str] = set()
        self.running: set[str] = set()
        self.stopped: set[str] = set()
        self.down_counts = {"vpn": 0, "tunnel": 0}
        self.reported_down = {"vpn": False, "tunnel": False}
        self.full: set[str] = set()
        self.missing: set[str] = set()
        self.hot_counts = {key: 0 for key in RESOURCE_LIMITS}
        self.hot: set[str] = set()
        self.backup_stale = False
        self.notified_updates = list(notified_updates or [])

    def messages(self, snap: dict[str, Any]) -> list[tuple[str, str, str, str]]:
        out: list[tuple[str, str, str, str]] = []
        self._apps(snap, out)
        self._links(snap, out)

        updates = list(snap.get("updates") or [])
        new = [u for u in updates if u not in self.notified_updates]
        if new:
            out.append(
                (
                    "updates",
                    "Updates available",
                    "New versions are ready:\n"
                    + "\n".join(f"• {u}" for u in new)
                    + "\nSee Settings → Updates.",
                    "info",
                )
            )
        self.notified_updates = updates

        self._disks(snap, out)
        self._resources(snap, out)
        self._backups(snap, out)
        return out

    def _apps(self, snap: dict[str, Any], out: list[tuple[str, str, str, str]]) -> None:
        sick_now = dict(snap.get("sick_apps") or {})
        has_running = "running_apps" in snap
        running_now = set(snap.get("running_apps") or [])
        for name in sorted(set(sick_now) - self.sick):
            what = (
                "keeps crashing"
                if sick_now[name] == "crash_loop"
                else "failed to start"
            )
            out.append(
                (
                    "apps",
                    f"{name} {what}",
                    f"{name} {what}. Open Catalog for its logs, or restart it there.",
                    "problem",
                )
            )
        for name in sorted(self.sick - set(sick_now)):
            if not has_running or name in running_now:
                out.append(
                    (
                        "apps",
                        f"{name} is running again",
                        f"{name} recovered and is running.",
                        "ok",
                    )
                )
        self.sick = set(sick_now)

        # Only a running → stopped-on-its-own change is reported, never an app found stopped at start.
        stopped_now = set(snap.get("stopped_apps") or [])
        for name in sorted((stopped_now - self.stopped) & self.running):
            out.append(
                (
                    "apps",
                    f"{name} stopped unexpectedly",
                    f"{name} exited on its own and was not restarted. Start it again from Catalog.",
                    "problem",
                )
            )
        for name in sorted(self.stopped - stopped_now):
            if name in running_now:
                out.append(
                    (
                        "apps",
                        f"{name} is running again",
                        f"{name} recovered and is running.",
                        "ok",
                    )
                )
        self.stopped = (self.stopped | (stopped_now & self.running)) & stopped_now
        self.running = running_now

    def _links(
        self, snap: dict[str, Any], out: list[tuple[str, str, str, str]]
    ) -> None:
        down_checks = snap.get("down_checks") or DOWN_CHECKS
        for key, label, event in (
            ("vpn_up", "VPN", "vpn"),
            ("tunnel_up", "Cloudflare tunnel", "tunnel"),
        ):
            up = snap.get(key)
            if up is None:
                continue
            if up:
                if self.reported_down[event]:
                    out.append(
                        (
                            event,
                            f"{label} is back",
                            f"The {label} is connected again.",
                            "ok",
                        )
                    )
                self.down_counts[event] = 0
                self.reported_down[event] = False
                continue
            self.down_counts[event] += 1
            if self.down_counts[event] >= down_checks and not self.reported_down[event]:
                body = (
                    "The VPN tunnel is down, so the apps that only download through it are stopped until it reconnects."
                    if event == "vpn"
                    else "The Cloudflare tunnel is not connected, so your public addresses are unreachable."
                )
                out.append((event, f"{label} is down", body, "problem"))
                self.reported_down[event] = True

    def _disks(
        self, snap: dict[str, Any], out: list[tuple[str, str, str, str]]
    ) -> None:
        missing_now = set(snap.get("missing_disks") or [])
        for label in sorted(missing_now - self.missing):
            out.append(
                (
                    "disk",
                    f"{label} storage is missing — is the share mounted?",
                    f"The {label} folder cannot be found. If it lives on a network share or another disk, check that it is mounted.",
                    "problem",
                )
            )
        for label in sorted(self.missing - missing_now):
            out.append(
                (
                    "disk",
                    f"{label} storage is back",
                    f"The {label} folder is available again.",
                    "ok",
                )
            )
        self.missing = missing_now

        for label, percent in sorted((snap.get("full_disks") or {}).items()):
            if (
                percent >= snap.get("disk_alert_percent", DISK_ALERT_PERCENT)
                and label not in self.full
            ):
                out.append(
                    (
                        "disk",
                        f"{label} storage is {percent:.0f}% full",
                        f"The {label} volume is {percent:.0f}% full. Free some space before downloads and imports start failing.",
                        "problem",
                    )
                )
                self.full.add(label)
            elif (
                percent < snap.get("disk_clear_percent", DISK_CLEAR_PERCENT)
                and label in self.full
            ):
                self.full.discard(label)
                out.append(
                    (
                        "disk",
                        f"{label} storage recovered",
                        f"The {label} volume is now {percent:.0f}% full.",
                        "ok",
                    )
                )

    def _resources(
        self, snap: dict[str, Any], out: list[tuple[str, str, str, str]]
    ) -> None:
        for key, (label, alert, clear, unit) in RESOURCE_LIMITS.items():
            value = snap.get(key)
            if not isinstance(value, (int, float)):
                continue
            if value > alert:
                self.hot_counts[key] += 1
                if self.hot_counts[key] >= RESOURCE_CHECKS and key not in self.hot:
                    self.hot.add(key)
                    out.append(
                        (
                            "resources",
                            f"{label} is high: {value:.0f}{unit}",
                            f"{label} has stayed above {alert:.0f}{unit} for {RESOURCE_CHECKS} minutes (now {value:.0f}{unit}). Check Home for the app using it.",
                            "problem",
                        )
                    )
                continue
            self.hot_counts[key] = 0
            if key in self.hot and value < clear:
                self.hot.discard(key)
                out.append(
                    (
                        "resources",
                        f"{label} is back to normal",
                        f"{label} is now {value:.0f}{unit}.",
                        "ok",
                    )
                )

    def _backups(
        self, snap: dict[str, Any], out: list[tuple[str, str, str, str]]
    ) -> None:
        days = snap.get("backup_stale_days") or 0
        age = snap.get("backup_age_days")
        if not days or not isinstance(age, (int, float)):
            return
        if age >= days and not self.backup_stale:
            self.backup_stale = True
            out.append(
                (
                    "backup_stale",
                    f"No backup for {age:.0f} days",
                    f"The last successful backup is {age:.0f} days old. Run one from Settings → Backups, or check why scheduled backups fail.",
                    "problem",
                )
            )
        elif age < days and self.backup_stale:
            self.backup_stale = False
            out.append(
                (
                    "backup_stale",
                    "Backups are up to date",
                    "A backup succeeded again.",
                    "ok",
                )
            )


def _state_path() -> Path:
    return Path(settings.config_dir) / STATE_NAME


def _load_notified_updates() -> list[str]:
    try:
        data = json.loads(_state_path().read_text(encoding="utf-8"))
        return [u for u in data.get("notified_updates") or [] if isinstance(u, str)]
    except (OSError, ValueError, AttributeError):
        return []


def _save_notified_updates(updates: list[str]) -> None:
    try:
        _state_path().write_text(
            json.dumps({"notified_updates": updates, "saved_at": int(time.time())}),
            encoding="utf-8",
        )
    except OSError as exc:
        logger.debug("notifications: could not save state: %s", exc)


async def notifications_loop() -> None:
    """Every minute: compare the appliance state, send what changed, and send the digest when due."""
    watcher = Watcher(_load_notified_updates())
    await asyncio.sleep(CHECK_SECONDS)  # let apps, VPN and tunnel come up first
    while True:
        try:
            snap = await asyncio.to_thread(snapshot)
            before = list(watcher.notified_updates)
            for event, subject, body, level in watcher.messages(snap):
                await asyncio.to_thread(notify, event, subject, body, level)
            if watcher.notified_updates != before:
                await asyncio.to_thread(
                    _save_notified_updates, watcher.notified_updates
                )
        except Exception as exc:  # the loop must survive anything
            logger.warning("Notifications check failed: %s", exc)
        try:
            await asyncio.to_thread(digest_tick)
        except Exception as exc:
            logger.warning("Notification digest failed: %s", exc)
        await asyncio.sleep(scaled(CHECK_SECONDS, 300))
