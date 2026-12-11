"""
core/integrations/credentials.py — Discover and store API credentials for managed applications.

Checks SecretStore first, then falls back to parsing application config files
(e.g., config.xml for *Arr apps, sabnzbd.ini for SABnzbd), and persists discovered
keys into SecretStore.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from pathlib import Path
from typing import Optional

from core.crypto import secret_store
from core.settings import settings
from core.storage import read_text_nofollow

logger = logging.getLogger(__name__)


def get_application_api_key(
    app_name: str, app_config_dir: Optional[Path] = None
) -> Optional[str]:
    """
    Retrieve API key for a given application from the live config file, then SecretStore.
    """
    secret_key_name = f"{app_name.lower()}_api_key"
    cfg_dir = app_config_dir or (settings.config_dir / app_name.lower())
    if app_name.lower() == "jellyfin":
        stored = secret_store.get_secret(secret_key_name)
        if stored:
            return stored
    if not cfg_dir.exists() and app_name.lower() not in {
        "sabnzbd",
        "jellyfin",
        "seerr",
    }:
        stored = secret_store.get_secret(secret_key_name)
        return stored

    api_key: Optional[str] = None

    # Servarr apps (*arr): config.xml contains <ApiKey>...</ApiKey>
    arr_config = cfg_dir / "config.xml"
    if arr_config.exists():
        try:
            content = read_text_nofollow(arr_config)
            match = re.search(r"<ApiKey>([a-fA-F0-9]{32,})</ApiKey>", content)
            if match:
                api_key = match.group(1)
        except Exception as e:
            logger.debug("Could not read %s: %s", arr_config, e)

    # SABnzbd: prefer the live ini over a stale secret-store copy (SAB regenerates keys).
    if app_name.lower() == "sabnzbd":
        from core.integrations.sabnzbd import read_sabnzbd_ini

        parsed = read_sabnzbd_ini(
            cfg_dir if cfg_dir.exists() else settings.config_dir / "sabnzbd"
        )
        if parsed.get("api_key"):
            api_key = parsed["api_key"]

    seerr_dir = cfg_dir if cfg_dir.exists() else settings.config_dir / "seerr"
    if app_name.lower() == "seerr" and not api_key:
        from core.integrations.seerr import read_seerr_api_key

        api_key = read_seerr_api_key(seerr_dir)

    if app_name.lower() == "bazarr" and not api_key:
        api_key = _read_bazarr_api_key(
            cfg_dir if cfg_dir.exists() else settings.config_dir / "bazarr"
        )

    # Fallback: secret store (after disk so regenerated SAB keys win).
    if not api_key:
        stored = secret_store.get_secret(secret_key_name)
        if stored:
            return stored

    if not api_key and app_name.lower() == "seerr":
        from core.integrations.seerr import discover_seerr_api_key

        api_key = discover_seerr_api_key(seerr_dir)

    if not api_key and app_name.lower() == "jellyfin":
        from core.integrations.jellyfin import discover_jellyfin_api_key

        api_key = discover_jellyfin_api_key(cfg_dir if cfg_dir.exists() else None)

    if api_key:
        # Only write when it changed: this runs on every poll and each save fsyncs the store.
        if secret_store.get_secret(secret_key_name) != api_key:
            secret_store.save_secret(secret_key_name, api_key)
        return api_key

    return None


def _read_bazarr_api_key(config_dir: Path) -> Optional[str]:
    yaml_path = Path(config_dir) / "config" / "config.yaml"
    if not yaml_path.is_file():
        return None
    try:
        content = read_text_nofollow(yaml_path)
    except OSError:
        return None
    in_auth = False
    for line in content.splitlines():
        if line == "auth:":
            in_auth = True
            continue
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if in_auth:
            if not line.startswith("  "):
                break
            match = re.fullmatch(r"  apikey:[ \t]*([A-Za-z0-9]+)[ \t]*", line)
            if match:
                return match.group(1)
    return None


# Apps that write an API key to disk after first boot. Flaresolverr / qBittorrent / Plex do not.
APPS_WITH_FILE_API_KEYS = frozenset(
    {"sonarr", "radarr", "lidarr", "prowlarr", "sabnzbd", "bazarr", "seerr"}
)


async def wait_for_application_api_key(
    app_name: str, timeout: float = 90.0
) -> Optional[str]:
    """Poll config.xml / secret store until the app has generated an API key.

    Discovery may sign in to the app or even restart it (Jellyfin), so it runs in
    a worker thread; on the supervisor's loop those restarts cannot be awaited.
    """
    if app_name not in APPS_WITH_FILE_API_KEYS:
        return await asyncio.to_thread(get_application_api_key, app_name)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        key = await asyncio.to_thread(get_application_api_key, app_name)
        if key:
            return key
        await asyncio.sleep(1.5)
    return await asyncio.to_thread(get_application_api_key, app_name)


def set_application_api_key(app_name: str, api_key: str) -> None:
    """Store an application's API key into the encrypted SecretStore."""
    secret_key_name = f"{app_name.lower()}_api_key"
    secret_store.save_secret(secret_key_name, api_key)
