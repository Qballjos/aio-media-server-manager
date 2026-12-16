"""
core/settings.py — Application settings via Pydantic BaseSettings.

Reads from environment variables (prefixed AMM_) and from a JSON config
file located at {config_dir}/config.json.  Environment variables take
precedence over the file.

On first run the config file is created from built-in defaults.
"""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

_DEFAULT_CONFIG_NAME = "amm_config.json"

# UI-editable keys stored in amm_config.json. Bind mounts and API bind stay env-only.
_PERSISTED_KEYS = (
    "timezone",
    "log_level",
    "puid",
    "pgid",
    "backup_retention",
    "trusted_proxies",
    "public_app_base_domain",
    "vpn_enabled",
    "vpn_enforce",
    "vpn_provider",
    "vpn_protocol",
    "vpn_config_path",
    "cloudflare_tunnel_enabled",
    "cloudflared_auto_update",
    "update_check_schedule",
    "update_apply_schedule",
    "update_time",
    "update_weekday",
    "update_day_of_month",
    "cleanup_after_update",
    "viewer_location_lookup",
    "backup_schedule",
    "backup_time",
    "backup_weekday",
    "backup_day_of_month",
    "power_save_enabled",
    "power_save_start",
    "power_save_end",
    "power_save_days",
)
# Wizard / Settings values in amm_config.json beat compose defaults such as
# AMM_VPN_ENABLED=false / AMM_CLOUDFLARE_TUNNEL_ENABLED=false, otherwise a
# restart silently turns VPN or the Cloudflare tunnel off.
_FILE_WINS_KEYS = frozenset(
    {
        "vpn_enabled",
        "vpn_enforce",
        "vpn_provider",
        "vpn_protocol",
        "vpn_config_path",
        "cloudflare_tunnel_enabled",
        "cloudflared_auto_update",
        "viewer_location_lookup",
    }
)

_PERSISTED_ENV = {
    "timezone": ("AMM_TIMEZONE",),
    "log_level": ("AMM_LOG_LEVEL",),
    "puid": ("PUID", "AMM_PUID"),
    "pgid": ("PGID", "AMM_PGID"),
    "backup_retention": ("AMM_BACKUP_RETENTION",),
    "trusted_proxies": ("AMM_TRUSTED_PROXIES",),
    "public_app_base_domain": ("AMM_PUBLIC_APP_BASE_DOMAIN",),
    "vpn_enabled": ("AMM_VPN_ENABLED",),
    "vpn_enforce": ("AMM_VPN_ENFORCE",),
    "vpn_provider": ("AMM_VPN_PROVIDER",),
    "vpn_protocol": ("AMM_VPN_PROTOCOL",),
    "vpn_config_path": ("AMM_VPN_CONFIG",),
    "cloudflare_tunnel_enabled": ("AMM_CLOUDFLARE_TUNNEL_ENABLED",),
    "cloudflared_auto_update": ("AMM_CLOUDFLARED_AUTO_UPDATE",),
    "update_check_schedule": ("AMM_UPDATE_CHECK_SCHEDULE",),
    "update_apply_schedule": ("AMM_UPDATE_APPLY_SCHEDULE",),
    "update_time": ("AMM_UPDATE_TIME",),
    "update_weekday": ("AMM_UPDATE_WEEKDAY",),
    "update_day_of_month": ("AMM_UPDATE_DAY",),
    "cleanup_after_update": ("AMM_CLEANUP_AFTER_UPDATE",),
    "viewer_location_lookup": ("AMM_VIEWER_LOCATION_LOOKUP",),
    "backup_schedule": ("AMM_BACKUP_SCHEDULE",),
    "backup_time": ("AMM_BACKUP_TIME",),
    "backup_weekday": ("AMM_BACKUP_WEEKDAY",),
    "backup_day_of_month": ("AMM_BACKUP_DAY",),
    "power_save_enabled": ("AMM_POWER_SAVE_ENABLED",),
    "power_save_start": ("AMM_POWER_SAVE_START",),
    "power_save_end": ("AMM_POWER_SAVE_END",),
    "power_save_days": ("AMM_POWER_SAVE_DAYS",),
}


_DEFAULT_APP_ID = 1000


def _app_id(name: str, value: Any) -> int:
    """PUID/PGID must never be 0: children would keep root. Fall back so the appliance still boots."""
    number = int(value)
    if number <= 0:
        logger.warning(
            "%s=%s is not allowed (UID/GID 0 would run managed services as root); using %s instead.",
            name.upper(),
            number,
            _DEFAULT_APP_ID,
        )
        return _DEFAULT_APP_ID
    return number


class Settings(BaseSettings):
    """All runtime-configurable parameters for the AIO Media Manager."""

    model_config = SettingsConfigDict(
        env_prefix="AMM_",
        env_file=".env",
        env_file_encoding="utf-8",
        # Don't crash on unknown env vars
        extra="ignore",
        # Allow mutation after construction (useful for tests)
        frozen=False,
        populate_by_name=True,
    )

    # ------------------------------------------------------------------
    # Storage paths
    # ------------------------------------------------------------------
    config_dir: Path = Field(
        default=Path("/config"),
        description="Directory for app config files and logs.",
        validation_alias="AMM_CONFIG_DIR",
    )
    download_dir: Path = Field(
        default=Path("/downloads"),
        description="Root download directory.",
        validation_alias="AMM_DOWNLOAD_DIR",
    )
    media_dir: Path = Field(
        default=Path("/media"),
        description="Root media library directory.",
        validation_alias="AMM_MEDIA_DIR",
    )
    cache_dir: Path | None = Field(
        default=None,
        description="Cache directory for downloaded archives. Defaults to {config_dir}/cache.",
        validation_alias="AMM_CACHE_DIR",
    )
    install_dir: Path | None = Field(
        default=None,
        description="Installation directory for managed applications. Defaults to {config_dir}/apps.",
        validation_alias="AMM_INSTALL_DIR",
    )

    # ------------------------------------------------------------------
    # External APIs / Integrations
    # ------------------------------------------------------------------
    github_token: str | None = Field(
        default=None,
        description="Optional GitHub personal access token to avoid API rate limits (60/hr -> 5000/hr).",
        validation_alias="GITHUB_TOKEN",
    )

    # ------------------------------------------------------------------
    # User / Permissions
    # ------------------------------------------------------------------
    puid: int = Field(
        default=_DEFAULT_APP_ID,
        description="UID for child processes and file ownership.",
        validation_alias="PUID",
    )
    pgid: int = Field(
        default=_DEFAULT_APP_ID,
        description="GID for child processes and file ownership.",
        validation_alias="PGID",
    )

    # ------------------------------------------------------------------
    # API server
    # ------------------------------------------------------------------
    api_host: str = Field(default="0.0.0.0", description="Bind address for FastAPI.")
    api_port: int = Field(default=8080, description="Port for FastAPI.")

    # ------------------------------------------------------------------
    # Logging
    # ------------------------------------------------------------------
    log_level: str = Field(
        default="INFO",
        description="Root log level.",
        validation_alias="AMM_LOG_LEVEL",
    )
    timezone: str = Field(
        default_factory=lambda: os.environ.get("TZ") or "UTC",
        description="IANA timezone for logs and schedules.",
        validation_alias="AMM_TIMEZONE",
    )

    # ------------------------------------------------------------------
    # Backups
    # ------------------------------------------------------------------
    backup_dir: Path | None = Field(
        default=None,
        description="Backup destination. Defaults to /backups when that is a mounted volume, else {config_dir}/backups.",
        validation_alias="AMM_BACKUP_DIR",
    )
    backup_retention: int = Field(
        default=7,
        description="Number of full configuration backups to retain.",
        validation_alias="AMM_BACKUP_RETENTION",
    )
    backup_schedule: str = Field(
        default="daily", validation_alias="AMM_BACKUP_SCHEDULE"
    )
    backup_time: str = Field(default="03:30", validation_alias="AMM_BACKUP_TIME")
    backup_weekday: int = Field(
        default=0,
        description="ISO weekday for weekly backups (0=Monday … 6=Sunday).",
        validation_alias="AMM_BACKUP_WEEKDAY",
    )
    backup_day_of_month: int = Field(
        default=1, ge=1, le=28, validation_alias="AMM_BACKUP_DAY"
    )

    # ------------------------------------------------------------------
    # Reverse proxy (optional)
    # ------------------------------------------------------------------
    preflight_min_free_mb: int = Field(
        default=512,
        ge=1,
        description="Minimum free MiB before installing/updating applications.",
    )

    secure_cookies: bool = Field(
        default=False,
        description="Require HTTPS for manager session cookies (AMM_SECURE_COOKIES).",
    )

    trusted_proxies: str = Field(
        default="",
        description="Comma-separated proxy IPs/CIDRs. Empty disables forwarded-header trust.",
        validation_alias="AMM_TRUSTED_PROXIES",
    )
    public_app_base_domain: str = Field(
        default="",
        description=(
            "DNS zone for Catalog Open UI links when not on the LAN "
            "(e.g. example.com → https://sonarr.example.com). "
            "Empty = derive from the current hostname on HTTPS."
        ),
        validation_alias="AMM_PUBLIC_APP_BASE_DOMAIN",
    )
    root_path: str = Field(
        default="",
        description="Optional URL prefix when served behind a reverse proxy subpath.",
        validation_alias="AMM_ROOT_PATH",
    )

    # ------------------------------------------------------------------
    # Cloudflare Tunnel (optional remotely managed cloudflared)
    # ------------------------------------------------------------------
    cloudflare_tunnel_enabled: bool = Field(
        default=False,
        validation_alias="AMM_CLOUDFLARE_TUNNEL_ENABLED",
    )
    cloudflared_auto_update: bool = Field(
        default=True,
        description="Download new cloudflared releases daily while the tunnel is enabled.",
        validation_alias="AMM_CLOUDFLARED_AUTO_UPDATE",
    )
    cloudflare_tunnel_token: str = Field(
        default="",
        description="Tunnel token from the Cloudflare dashboard. Prefer the token file.",
        validation_alias="AMM_CLOUDFLARE_TUNNEL_TOKEN",
    )
    cloudflare_tunnel_token_file: Path | None = Field(
        default=None,
        validation_alias="AMM_CLOUDFLARE_TUNNEL_TOKEN_FILE",
    )
    cloudflare_tunnel_metrics_addr: str = Field(
        default="127.0.0.1:2000",
        validation_alias="AMM_CLOUDFLARE_TUNNEL_METRICS",
    )

    # ------------------------------------------------------------------
    # VPN (torrent traffic only)
    # ------------------------------------------------------------------
    vpn_enabled: bool = Field(default=False, validation_alias="AMM_VPN_ENABLED")
    vpn_enforce: bool = Field(
        default=False,
        description="Always on while VPN is enabled: block qBittorrent/Prowlarr off-tunnel.",
        validation_alias="AMM_VPN_ENFORCE",
    )
    vpn_provider: str = Field(default="privadovpn", validation_alias="AMM_VPN_PROVIDER")
    vpn_protocol: str = Field(default="wireguard", validation_alias="AMM_VPN_PROTOCOL")
    vpn_config_path: Path | None = Field(
        default=None, validation_alias="AMM_VPN_CONFIG"
    )

    # ------------------------------------------------------------------
    # Scheduled catalog updates
    # ------------------------------------------------------------------
    update_check_schedule: str = Field(
        default="off", validation_alias="AMM_UPDATE_CHECK_SCHEDULE"
    )
    update_apply_schedule: str = Field(
        default="off", validation_alias="AMM_UPDATE_APPLY_SCHEDULE"
    )
    update_time: str = Field(default="04:00", validation_alias="AMM_UPDATE_TIME")
    update_weekday: int = Field(
        default=0,
        description="ISO weekday for weekly checks (0=Monday … 6=Sunday).",
        validation_alias="AMM_UPDATE_WEEKDAY",
    )
    update_day_of_month: int = Field(
        default=1, ge=1, le=28, validation_alias="AMM_UPDATE_DAY"
    )
    cleanup_after_update: bool = Field(
        default=False,
        description="Delete an app's pre-update settings snapshot once its update succeeded.",
        validation_alias="AMM_CLEANUP_AFTER_UPDATE",
    )
    viewer_location_lookup: bool = Field(
        default=False,
        description="Send remote viewers' addresses to ipwho.is to show their city on Home.",
        validation_alias="AMM_VIEWER_LOCATION_LOOKUP",
    )

    # ------------------------------------------------------------------
    # Power save (quiet hours)
    # ------------------------------------------------------------------
    power_save_enabled: bool = Field(
        default=False, validation_alias="AMM_POWER_SAVE_ENABLED"
    )
    power_save_start: str = Field(
        default="01:00", validation_alias="AMM_POWER_SAVE_START"
    )
    power_save_end: str = Field(default="07:00", validation_alias="AMM_POWER_SAVE_END")
    power_save_days: str = Field(
        default="0,1,2,3,4,5,6",
        description="Comma list of weekday numbers (Monday=0) the power save window starts on.",
        validation_alias="AMM_POWER_SAVE_DAYS",
    )

    # ------------------------------------------------------------------
    # Validators
    # ------------------------------------------------------------------

    @field_validator("puid", "pgid", mode="before")
    @classmethod
    def _positive_id(cls, v: Any, info: Any) -> int:
        return _app_id(info.field_name, v)

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalise_log_level(cls, v: Any) -> str:
        level = str(v).upper()
        valid = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if level not in valid:
            raise ValueError(f"log_level must be one of {valid}, got {v!r}.")
        return level

    @field_validator("backup_schedule", mode="before")
    @classmethod
    def _backup_sched(cls, v: Any) -> str:
        item = str(v or "off").strip().lower()
        return item if item in {"off", "daily", "weekly", "monthly"} else "off"

    @field_validator("update_check_schedule", mode="before")
    @classmethod
    def _check_sched(cls, v: Any) -> str:
        item = str(v or "off").strip().lower()
        return item if item in {"off", "daily", "weekly", "monthly"} else "off"

    @field_validator("update_apply_schedule", mode="before")
    @classmethod
    def _apply_sched(cls, v: Any) -> str:
        item = str(v or "off").strip().lower()
        return item if item in {"off", "same", "daily", "weekly", "monthly"} else "off"

    @field_validator("power_save_start", "power_save_end", mode="before")
    @classmethod
    def _power_save_hhmm(cls, v: Any, info: Any) -> str:
        fallback = "01:00" if info.field_name == "power_save_start" else "07:00"
        text = str(v or fallback).strip()
        match = re.match(r"^([01]\d|2[0-3]):([0-5]\d)$", text)
        return text if match else fallback

    @field_validator("power_save_days", mode="before")
    @classmethod
    def _power_save_days(cls, v: Any) -> str:
        text = str(v or "").replace(" ", "")
        return text if re.match(r"^[0-6](,[0-6])*$", text) else "0,1,2,3,4,5,6"

    @field_validator("update_time", "backup_time", mode="before")
    @classmethod
    def _update_hhmm(cls, v: Any, info: Any) -> str:
        fallback = "03:30" if info.field_name == "backup_time" else "04:00"
        text = str(v or fallback).strip()
        match = re.match(r"^(\d{1,2}):(\d{2})$", text)
        if not match:
            return fallback
        hour = min(23, max(0, int(match.group(1))))
        minute = min(59, max(0, int(match.group(2))))
        return f"{hour:02d}:{minute:02d}"

    @model_validator(mode="after")
    def _resolve_paths(self) -> "Settings":
        """Expand user-home shortcuts and make all paths absolute."""
        self.config_dir = self.config_dir.expanduser().resolve()
        self.download_dir = self.download_dir.expanduser().resolve()
        self.media_dir = self.media_dir.expanduser().resolve()
        if self.cache_dir is None:
            self.cache_dir = self.config_dir / "cache"
        else:
            self.cache_dir = self.cache_dir.expanduser().resolve()
        if self.install_dir is None:
            self.install_dir = self.config_dir / "apps"
        else:
            self.install_dir = self.install_dir.expanduser().resolve()
        if self.backup_dir is None:
            mounted = Path("/backups")
            self.backup_dir = (
                mounted if os.path.ismount(mounted) else self.config_dir / "backups"
            )
        else:
            self.backup_dir = self.backup_dir.expanduser().resolve()
        if self.backup_retention < 1:
            raise ValueError("backup_retention must be at least 1.")
        if self.vpn_config_path is None:
            self.vpn_config_path = self.config_dir / "vpn" / "wg0.conf"
        else:
            self.vpn_config_path = self.vpn_config_path.expanduser().resolve()
        if self.cloudflare_tunnel_token_file is None:
            self.cloudflare_tunnel_token_file = (
                self.config_dir / "cloudflare" / "tunnel.token"
            )
        else:
            self.cloudflare_tunnel_token_file = (
                self.cloudflare_tunnel_token_file.expanduser().resolve()
            )
        self.cloudflare_tunnel_token = (self.cloudflare_tunnel_token or "").strip()
        self.vpn_protocol = str(self.vpn_protocol).lower()
        if self.vpn_protocol not in {"wireguard", "openvpn"}:
            raise ValueError("vpn_protocol must be 'wireguard' or 'openvpn'.")
        self.update_weekday = int(self.update_weekday) % 7
        self.backup_weekday = int(self.backup_weekday) % 7
        return self

    # ------------------------------------------------------------------
    # Config-file persistence
    # ------------------------------------------------------------------

    @property
    def config_file(self) -> Path:
        return self.config_dir / _DEFAULT_CONFIG_NAME

    def as_serialisable_dict(self) -> dict:
        """Return a JSON-serialisable representation (paths as strings)."""
        return {
            "config_dir": str(self.config_dir),
            "download_dir": str(self.download_dir),
            "media_dir": str(self.media_dir),
            "cache_dir": str(self.cache_dir),
            "install_dir": str(self.install_dir),
            "backup_dir": str(self.backup_dir),
            "backup_retention": self.backup_retention,
            "puid": self.puid,
            "pgid": self.pgid,
            "api_host": self.api_host,
            "api_port": self.api_port,
            "log_level": self.log_level,
            "timezone": self.timezone,
            "github_token_configured": bool(self.github_token),
            "trusted_proxies": self.trusted_proxies,
            "public_app_base_domain": self.public_app_base_domain,
            "root_path": self.root_path,
            "vpn_enabled": self.vpn_enabled,
            "vpn_enforce": self.vpn_enforce,
            "vpn_provider": self.vpn_provider,
            "vpn_protocol": self.vpn_protocol,
            "vpn_config_path": (
                str(self.vpn_config_path) if self.vpn_config_path else ""
            ),
            "cloudflare_tunnel_enabled": self.cloudflare_tunnel_enabled,
            "cloudflared_auto_update": self.cloudflared_auto_update,
            "update_check_schedule": self.update_check_schedule,
            "update_apply_schedule": self.update_apply_schedule,
            "update_time": self.update_time,
            "update_weekday": self.update_weekday,
            "update_day_of_month": self.update_day_of_month,
            "cleanup_after_update": self.cleanup_after_update,
            "viewer_location_lookup": self.viewer_location_lookup,
            "backup_schedule": self.backup_schedule,
            "backup_time": self.backup_time,
            "backup_weekday": self.backup_weekday,
            "backup_day_of_month": self.backup_day_of_month,
            "power_save_enabled": self.power_save_enabled,
            "power_save_start": self.power_save_start,
            "power_save_end": self.power_save_end,
            "power_save_days": self.power_save_days,
        }

    def save(self) -> None:
        """Persist current settings to the config JSON file."""
        self.config_dir.mkdir(parents=True, exist_ok=True)
        with self.config_file.open("w", encoding="utf-8") as fh:
            json.dump(self.as_serialisable_dict(), fh, indent=2)
        logger.debug("Settings saved to %s", self.config_file)

    def apply_timezone(self) -> None:
        """Apply timezone to the process for logs and local clocks."""
        tz = (self.timezone or "UTC").strip() or "UTC"
        self.timezone = tz
        os.environ["TZ"] = tz
        if hasattr(__import__("time"), "tzset"):
            import time

            time.tzset()

    def _load_persisted(self) -> None:
        if not self.config_file.is_file():
            return
        try:
            data = json.loads(self.config_file.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("Could not read %s: %s", self.config_file, exc)
            return
        if not isinstance(data, dict):
            return
        for key in _PERSISTED_KEYS:
            if key not in data:
                continue
            if key not in _FILE_WINS_KEYS and any(
                os.environ.get(name) for name in _PERSISTED_ENV.get(key, ())
            ):
                continue
            value = data[key]
            if key == "vpn_config_path" and value:
                value = Path(value).expanduser()
            if key in ("puid", "pgid"):
                try:
                    value = _app_id(key, value)
                except (TypeError, ValueError) as exc:
                    logger.warning("Ignoring persisted %s: %s", key, exc)
                    continue
            try:
                setattr(self, key, value)
            except Exception as exc:
                logger.warning("Ignoring persisted %s: %s", key, exc)

    def initialise(self) -> None:
        """
        Create config_dir and write the default config file if needed.

        Call this explicitly during application startup — NOT at import time,
        so that importing core.settings on a dev machine without /config
        doesn't raise an OSError.
        """
        try:
            self.config_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            logger.warning("Could not create config_dir %s: %s", self.config_dir, exc)
            return
        if not self.config_file.exists():
            self.save()
            logger.info("Created default config file at %s", self.config_file)
        else:
            self._load_persisted()
        self.apply_timezone()

    @classmethod
    def load_or_create(cls) -> "Settings":
        """
        Instantiate settings from environment + .env file.
        Directory creation is deferred — call instance.initialise() during startup.
        """
        return cls()


# Module-level singleton — import this everywhere.
settings: Settings = Settings.load_or_create()
