"""Remove the apps HolyArrs imported, keeping each title on its Recyclarr profile.

HolyArrs answers the Sonarr and Radarr API, so the same calls read the profile a
title had and set it again.
"""

from __future__ import annotations

import asyncio
import logging

import requests

from applications.catalog import ApplicationCatalog
from core.crypto import secret_store
from core.integrations.holyarrs import HolyarrsClient, HolyarrsError
from core.recyclarr import recyclarr_targets, run_sync
from core.shared_credentials import shared_admin_credentials
from core.uninstall import uninstall_application

logger = logging.getLogger(__name__)

# side: (list of titles, ids both apps may share, name of the id list when editing)
_TITLES = {
    "sonarr": ("series", ("tvdbId", "tmdbId"), "seriesIds"),
    "radarr": ("movie", ("tmdbId",), "movieIds"),
}
# The most titles one edit takes.
_BATCH = 500


def _call(method: str, url: str, key: str, path: str, data=None, http=requests):
    response = http.request(
        method,
        f"{url}/api/v3/{path}",
        json=data,
        headers={"X-Api-Key": key},
        timeout=(3, 120),
        allow_redirects=False,
    )
    response.raise_for_status()
    return response.json()


def title_profiles(side: str, url: str, key: str, http=requests) -> dict[tuple, str]:
    """The quality profile name of every title, by each id both apps may know it by."""
    titles, id_fields, _ = _TITLES[side]
    names = {
        p["id"]: p["name"] for p in _call("GET", url, key, "qualityprofile", http=http)
    }
    return {
        (field, row[field]): names[row["qualityProfileId"]]
        for row in _call("GET", url, key, titles, http=http)
        if row.get("qualityProfileId") in names
        for field in id_fields
        if row.get(field)
    }


def set_title_profiles(
    side: str, url: str, key: str, wanted: dict[tuple, str], http=requests
) -> int:
    """Give titles the profile of the same name again. Returns how many changed."""
    titles, id_fields, id_list = _TITLES[side]
    profiles = {
        p["name"].lower(): p["id"]
        for p in _call("GET", url, key, "qualityprofile", http=http)
    }
    moves: dict[int, list[int]] = {}
    for row in _call("GET", url, key, titles, http=http):
        had = next(
            (
                wanted[(field, row[field])]
                for field in id_fields
                if (field, row.get(field)) in wanted
            ),
            "",
        )
        target = profiles.get(had.lower())
        if target and row.get("qualityProfileId") != target:
            moves.setdefault(target, []).append(row["id"])
    for target, ids in moves.items():
        for start in range(0, len(ids), _BATCH):
            body = {id_list: ids[start : start + _BATCH], "qualityProfileId": target}
            _call("PUT", url, key, f"{titles}/editor", body, http=http)
    return sum(len(ids) for ids in moves.values())


async def remove_old_apps(
    catalog: ApplicationCatalog, client: HolyarrsClient, names: list[str]
) -> dict[str, object]:
    """Uninstall ``names``. With Recyclarr, sync its profiles to HolyArrs afterwards.

    Raises HolyarrsError, with nothing removed, when the profiles could not be
    kept. Returns what was removed, how many titles got their profile back, and
    a warning when the profiles need a look.
    """
    recyclarr = catalog.get("recyclarr").is_installed()
    sides = [side for side in _TITLES if recyclarr and side in names]
    before: dict[str, dict[tuple, str]] = {}

    if sides:
        # Everything that can fail goes first: removing cannot be undone.
        shared = shared_admin_credentials()
        if shared:
            await asyncio.to_thread(client.make_recyclarr_keys, *shared)
        targets = recyclarr_targets(catalog)
        for side in sides:
            label = catalog.get(side).manifest.display_name
            if not secret_store.get_secret(f"holyarrs_{side}_key"):
                raise HolyarrsError(
                    "Recyclarr is not connected to HolyArrs yet. Nothing was removed."
                )
            try:
                before[side] = await asyncio.to_thread(
                    title_profiles,
                    side,
                    targets[f"{side}_url"],
                    targets[f"{side}_key"],
                )
            except (requests.RequestException, ValueError, KeyError):
                raise HolyarrsError(
                    f"Could not read the profiles from {label}. Check that it is "
                    "running. Nothing was removed."
                ) from None

    for name in names:
        await uninstall_application(
            catalog.get(name),
            remove_application=True,
            remove_config=True,
            remove_data=True,
        )

    moved = 0
    problems: list[str] = []
    if sides:
        result = await asyncio.to_thread(run_sync)
        if not result.get("ok"):
            problems.append(f"Recyclarr sync failed: {result.get('detail')}")
        targets = recyclarr_targets(catalog)
        for side, wanted in before.items():
            try:
                moved += await asyncio.to_thread(
                    set_title_profiles,
                    side,
                    targets[f"{side}_url"],
                    targets[f"{side}_key"],
                    wanted,
                )
            except (requests.RequestException, ValueError, KeyError):
                problems.append(f"Could not set the profiles of the {side} titles.")

    for problem in problems:
        logger.warning("Removing old apps: %s", problem)
    return {"removed": names, "titles_moved": moved, "warning": " ".join(problems)}
