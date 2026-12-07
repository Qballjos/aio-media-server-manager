"""Per-app hold and restore for quiet hours.

A hold changes one setting in an app's own API (Sonarr and Radarr RSS sync, Jellyfin library
scan triggers, Plex scheduled library updates). The original values are written to
``power_save_held.json`` before the change, and restore puts them back. An app whose restore
fails keeps its entry, so the next restore or the startup repair tries again.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

import requests

from core.integrations.arr_app import ConfigUnsupported, servarr_config_apply, servarr_config_read
from core.integrations.credentials import get_application_api_key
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
    return {"Content-Type": "application/json", "X-Api-Key": get_application_api_key(plugin.name) or ""}


def _arr_read(plugin) -> dict[str, Any]:
    return servarr_config_read(_arr_base(plugin), _arr_headers(plugin), "indexer", ["rssSyncInterval"])


def _arr_hold(plugin, saved: dict[str, Any]) -> None:
    servarr_config_apply(_arr_base(plugin), _arr_headers(plugin), "indexer", {"rssSyncInterval": 0})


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
    resp = requests.get(f"{_jellyfin_base(plugin)}/ScheduledTasks", headers=_jellyfin_headers(plugin), timeout=8)
    resp.raise_for_status()
    rows = resp.json()
    task = None
    if isinstance(rows, list):
        task = next((row for row in rows if isinstance(row, dict) and row.get("Key") == "RefreshLibrary"), None)
    if task is None or not isinstance(task.get("Triggers"), list):
        raise NotSupported("no library scan task")
    return {"task_id": str(task["Id"]), "triggers": task["Triggers"]}


def _jellyfin_set_triggers(plugin, saved: dict[str, Any], triggers: list) -> None:
    url = f"{_jellyfin_base(plugin)}/ScheduledTasks/{quote(saved['task_id'], safe='')}/Triggers"
    resp = requests.post(url, headers=_jellyfin_headers(plugin), json=triggers, timeout=8)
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
                    logger.warning("power save could not read %s: %s", name, type(exc).__name__)
                    results[name] = "failed"
                    continue
                state[name] = saved
                try:
                    _write_state(state)
                except Exception as exc:
                    logger.warning("power save could not save state for %s: %s", name, type(exc).__name__)
                    del state[name]
                    results[name] = "failed"
                    continue
            try:
                apply(plugin, saved)
            except Exception as exc:
                logger.warning("power save hold failed for %s: %s", name, type(exc).__name__)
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
            if name not in HOLDERS or not catalog.has(name) or not catalog.get(name).is_installed():
                del state[name]
                continue
            if name not in running:
                results[name] = "failed"
                continue
            try:
                HOLDERS[name][2](catalog.get(name), state[name])
            except Exception as exc:
                logger.warning("power save restore failed for %s: %s", name, type(exc).__name__)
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
        logger.warning("power save release before maintenance failed: %s", type(exc).__name__)


async def repair_on_startup() -> None:
    await restore_all()
