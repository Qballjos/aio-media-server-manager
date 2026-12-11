"""Per-app hold and restore for quiet hours.

A hold changes one setting in an app's own API (Sonarr and Radarr RSS sync, Jellyfin library
scan triggers, Plex scheduled library updates, Bazarr subtitle schedules and searches) or in a
NeutArr hunt file (its ``enabled`` flag). The original values are written to
``power_save_held.json`` before the change, and restore puts them back. An app whose restore
fails keeps its entry, so the next restore or the startup repair tries again.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

import requests

from core.integrations.arr_app import (
    ConfigUnsupported,
    servarr_config_apply,
    servarr_config_read,
)
from core.integrations.bazarr import BazarrClient
from core.integrations.credentials import get_application_api_key
from core.integrations.hooks import patch_neutarr_file, read_neutarr_file
from core.integrations.jellyfin import jellyfin_auth_headers
from core.settings import settings
from core.storage import write_text_nofollow

logger = logging.getLogger(__name__)

STATE_FILE = "power_save_held.json"
_LOCK = threading.Lock()
_closing = False
# Counts manual release_for_maintenance() calls so power save can notice that held apps were restored.
releases = 0


class NotSupported(Exception):
    """The app's API lacks the setting this holder needs."""


def _catalog():
    from applications.catalog import ApplicationCatalog

    return ApplicationCatalog()


def _running() -> set[str]:
    from core.homepage import _running_names

    return _running_names()


# Arr apps: RssSyncInterval 0 disables the indexer RSS task and applies without a restart.
def _arr_base(plugin) -> str:
    return f"http://127.0.0.1:{plugin.port}/api/v3"


def _arr_headers(plugin) -> dict[str, str]:
    return {
        "Content-Type": "application/json",
        "X-Api-Key": get_application_api_key(plugin.name) or "",
    }


def _arr_read(plugin) -> dict[str, Any]:
    return servarr_config_read(
        _arr_base(plugin), _arr_headers(plugin), "indexer", ["rssSyncInterval"]
    )


def _arr_hold(plugin, saved: dict[str, Any]) -> None:
    servarr_config_apply(
        _arr_base(plugin), _arr_headers(plugin), "indexer", {"rssSyncInterval": 0}
    )


def _arr_restore(plugin, saved: dict[str, Any]) -> None:
    servarr_config_apply(_arr_base(plugin), _arr_headers(plugin), "indexer", saved)


# Jellyfin: the library scan trigger list is replaced as a whole, so the originals are kept verbatim.
def _jellyfin_base(plugin) -> str:
    return f"http://127.0.0.1:{plugin.port}"


def _jellyfin_headers(plugin) -> dict[str, str]:
    key = get_application_api_key("jellyfin", plugin.config_dir)
    if not key:
        raise RuntimeError("Jellyfin API key unavailable")
    return jellyfin_auth_headers(key)


def _jellyfin_read(plugin) -> dict[str, Any]:
    resp = requests.get(
        f"{_jellyfin_base(plugin)}/ScheduledTasks",
        headers=_jellyfin_headers(plugin),
        timeout=8,
    )
    resp.raise_for_status()
    rows = resp.json()
    task = None
    if isinstance(rows, list):
        task = next(
            (
                row
                for row in rows
                if isinstance(row, dict) and row.get("Key") == "RefreshLibrary"
            ),
            None,
        )
    if task is None or not isinstance(task.get("Triggers"), list):
        raise NotSupported("no library scan task")
    return {"task_id": str(task["Id"]), "triggers": task["Triggers"]}


def _jellyfin_set_triggers(plugin, saved: dict[str, Any], triggers: list) -> None:
    url = f"{_jellyfin_base(plugin)}/ScheduledTasks/{quote(saved['task_id'], safe='')}/Triggers"
    resp = requests.post(
        url, headers=_jellyfin_headers(plugin), json=triggers, timeout=8
    )
    resp.raise_for_status()


def _jellyfin_hold(plugin, saved: dict[str, Any]) -> None:
    _jellyfin_set_triggers(plugin, saved, [])


def _jellyfin_restore(plugin, saved: dict[str, Any]) -> None:
    _jellyfin_set_triggers(plugin, saved, saved["triggers"])


# Plex: only scheduled library updates; the butler maintenance window is left alone.
def _plex_client(plugin):
    from core.integrations.plex import PlexClient

    return PlexClient(port=plugin.port, config_dir=plugin.config_dir)


def _plex_read(plugin) -> dict[str, Any]:
    return _plex_client(plugin).read_prefs(["ScheduledLibraryUpdatesEnabled"])


def _plex_hold(plugin, saved: dict[str, Any]) -> None:
    _plex_client(plugin).set_prefs({"ScheduledLibraryUpdatesEnabled": False})


def _plex_restore(plugin, saved: dict[str, Any]) -> None:
    _plex_client(plugin).set_prefs(saved)


# Prowlarr has no setting to hold, so reading always reports it as unsupported.
def _prowlarr_read(plugin) -> dict[str, Any]:
    raise NotSupported("Prowlarr has no setting to hold")


# Bazarr: "Manually" and 876000 (never) stop its scheduled subtitle scans and searches. Restore
# puts the originals back, then runs the jobs that the window skipped, if they would be due.
BAZARR_NEVER = 876000
_BAZARR_READ = {
    "sonarr": ["full_update", "full_update_day", "full_update_hour"],
    "radarr": ["full_update", "full_update_day", "full_update_hour"],
    "general": [
        "wanted_search_frequency",
        "wanted_search_frequency_movie",
        "upgrade_frequency",
    ],
}
_BAZARR_SCAN_TASKS = {
    "sonarr": "series_full_scan_subtitles",
    "radarr": "movies_full_scan_subtitles",
}
_BAZARR_INTERVAL_TASKS = {
    "general.wanted_search_frequency": "wanted_search_missing_subtitles_series",
    "general.wanted_search_frequency_movie": "wanted_search_missing_subtitles_movies",
    "general.upgrade_frequency": "upgrade_subtitles",
}


def _bazarr_client(plugin) -> BazarrClient:
    return BazarrClient(
        port=plugin.port, api_key=get_application_api_key("bazarr", plugin.config_dir)
    )


def _bazarr_read(plugin) -> dict[str, Any]:
    return _bazarr_client(plugin).read_settings(_BAZARR_READ)


def _bazarr_hold(plugin, saved: dict[str, Any]) -> None:
    values: dict[str, Any] = {
        "sonarr.full_update": "Manually",
        "radarr.full_update": "Manually",
    }
    values.update({key: BAZARR_NEVER for key in _BAZARR_INTERVAL_TASKS})
    _bazarr_client(plugin).write_settings(values)


def _as_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _bazarr_scan_due(saved: dict[str, Any], section: str, now: datetime) -> bool:
    from core.power_save import in_window

    hour = _as_int(saved.get(f"{section}.full_update_hour"))
    mode = saved.get(f"{section}.full_update")
    if hour is None or not 0 <= hour <= 23:
        return False
    if mode == "Weekly":
        if _as_int(saved.get(f"{section}.full_update_day")) != now.weekday():
            return False
    elif mode != "Daily":
        return False
    scan_at = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    return in_window(
        scan_at,
        settings.power_save_start,
        settings.power_save_end,
        settings.power_save_days,
    )


def _in_quiet_window() -> bool:
    # Computed here: the startup repair restores before the first tick has set any window flag.
    from core.power_save import in_window
    from core.update_schedule import local_now

    return settings.power_save_enabled and in_window(
        local_now(settings.timezone),
        settings.power_save_start,
        settings.power_save_end,
        settings.power_save_days,
    )


def _bazarr_catch_up(client: BazarrClient, saved: dict[str, Any]) -> None:
    from core.update_schedule import local_now

    now = local_now(settings.timezone)
    tasks = [
        task
        for section, task in _BAZARR_SCAN_TASKS.items()
        if _bazarr_scan_due(saved, section, now)
    ]
    for key, task in _BAZARR_INTERVAL_TASKS.items():
        freq = _as_int(saved.get(key))
        if freq is not None and freq >= 24 and freq != BAZARR_NEVER:
            tasks.append(task)
    for task in tasks:
        try:
            client.run_task(task)
        except Exception as exc:
            logger.warning(
                "power save catch-up %s failed: %s", task, type(exc).__name__
            )


def _bazarr_restore(plugin, saved: dict[str, Any]) -> None:
    client = _bazarr_client(plugin)
    client.write_settings(saved)
    if not _in_quiet_window():
        _bazarr_catch_up(client, saved)


# NeutArr: each hunt file has an "enabled" flag. A file without the key counts as enabled.
_NEUTARR_FILES = ("sonarr.json", "radarr.json", "lidarr.json")


def _neutarr_read(plugin) -> dict[str, Any]:
    saved: dict[str, Any] = {}
    for name in _NEUTARR_FILES:
        try:
            saved[name] = read_neutarr_file(Path(plugin.config_dir), name).get(
                "enabled", True
            )
        except FileNotFoundError:
            continue
    if not saved:
        raise NotSupported("no NeutArr hunt files")
    return saved


def _neutarr_hold(plugin, saved: dict[str, Any]) -> None:
    for name in saved:
        patch_neutarr_file(Path(plugin.config_dir), name, {"enabled": False})


def _neutarr_restore(plugin, saved: dict[str, Any]) -> None:
    for name, enabled in saved.items():
        patch_neutarr_file(Path(plugin.config_dir), name, {"enabled": enabled})


def _no_change(plugin, saved: dict[str, Any]) -> None:
    return None


Holder = tuple[
    Callable[[Any], dict[str, Any]],
    Callable[[Any, dict[str, Any]], None],
    Callable[[Any, dict[str, Any]], None],
]

HOLDERS: dict[str, Holder] = {
    "sonarr": (_arr_read, _arr_hold, _arr_restore),
    "radarr": (_arr_read, _arr_hold, _arr_restore),
    "jellyfin": (_jellyfin_read, _jellyfin_hold, _jellyfin_restore),
    "plex": (_plex_read, _plex_hold, _plex_restore),
    "prowlarr": (_prowlarr_read, _no_change, _no_change),
    "bazarr": (_bazarr_read, _bazarr_hold, _bazarr_restore),
    "neutarr": (_neutarr_read, _neutarr_hold, _neutarr_restore),
}


def _state_path() -> Path:
    return Path(settings.config_dir) / STATE_FILE


def _load_state() -> dict[str, Any] | None:
    """The saved originals by app; None when the file exists but cannot be read."""
    try:
        data = json.loads(_state_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        logger.warning("power save state file unreadable")
        return None
    if not isinstance(data, dict):
        logger.warning("power save state file unreadable")
        return None
    return data


def _write_state(state: dict[str, Any]) -> None:
    path = _state_path()
    if not state:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_nofollow(path, json.dumps(state, sort_keys=True), mode=0o600)


def _hold_all_sync() -> dict[str, str]:
    with _LOCK:
        if _closing:
            return {}
        state = _load_state()
        if state is None:
            return {"state_file": "failed"}
        catalog = _catalog()
        running = _running()
        results: dict[str, str] = {}
        for name, (read, apply, _restore) in HOLDERS.items():
            if _closing:
                break
            if not catalog.has(name):
                continue
            plugin = catalog.get(name)
            if not plugin.is_installed() or name not in running:
                continue
            if name in state:
                # Already held by an earlier pass: keep the first originals, only re-apply.
                saved = state[name]
            else:
                try:
                    saved = read(plugin)
                except (NotSupported, ConfigUnsupported):
                    results[name] = "unsupported"
                    continue
                except Exception as exc:
                    logger.warning(
                        "power save could not read %s: %s", name, type(exc).__name__
                    )
                    results[name] = "failed"
                    continue
                state[name] = saved
                try:
                    _write_state(state)
                except Exception as exc:
                    logger.warning(
                        "power save could not save state for %s: %s",
                        name,
                        type(exc).__name__,
                    )
                    del state[name]
                    results[name] = "failed"
                    continue
            try:
                apply(plugin, saved)
            except Exception as exc:
                logger.warning(
                    "power save hold failed for %s: %s", name, type(exc).__name__
                )
                results[name] = "failed"
            else:
                results[name] = "held"
        return results


def _restore_all_sync() -> dict[str, str]:
    with _LOCK:
        state = _load_state()
        if state is None:
            return {"state_file": "failed"}
        if not state:
            _write_state({})
            return {}
        catalog = _catalog()
        running = _running()
        results: dict[str, str] = {}
        for name in list(state):
            if (
                name not in HOLDERS
                or not catalog.has(name)
                or not catalog.get(name).is_installed()
            ):
                del state[name]
                continue
            if name not in running:
                results[name] = "failed"
                continue
            try:
                HOLDERS[name][2](catalog.get(name), state[name])
            except Exception as exc:
                logger.warning(
                    "power save restore failed for %s: %s", name, type(exc).__name__
                )
                results[name] = "failed"
                continue
            del state[name]
            results[name] = "restored"
        _write_state(state)
        return results


async def hold_all() -> dict[str, str]:
    return await asyncio.to_thread(_hold_all_sync)


async def restore_all() -> dict[str, str]:
    return await asyncio.to_thread(_restore_all_sync)


async def restore_for_shutdown() -> dict[str, str]:
    """Stop any further holds, then restore everything that is held.

    Does not take _LOCK here: a hold in progress holds it, and waiting for it on the event loop
    would stall shutdown past its time cap. restore_all takes the lock inside its worker thread.
    """
    global _closing
    _closing = True
    return await restore_all()


async def release_for_maintenance() -> None:
    """Put held apps back before a backup, restore or update touches their data. Never blocks the action."""
    global releases
    releases += 1
    try:
        await restore_all()
    except Exception as exc:
        logger.warning(
            "power save release before maintenance failed: %s", type(exc).__name__
        )


async def repair_on_startup() -> None:
    await restore_all()
