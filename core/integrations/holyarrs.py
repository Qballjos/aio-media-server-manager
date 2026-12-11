"""Connect HolyArrs to library folders, downloaders, media servers and Prowlarr."""

from __future__ import annotations

from typing import Any

import requests

from core.crypto import secret_store


class HolyarrsError(RuntimeError):
    pass


class HolyarrsClient:
    def __init__(self, port: int = 6262, api_key: str | None = None, http=None):
        self.base_url = f"http://127.0.0.1:{int(port)}/api/v1"
        self.http = http or requests.Session()
        self.api_key = api_key or secret_store.get_secret("holyarrs_api_key")

    def request(self, method: str, path: str, data=None):
        if not self.api_key:
            raise HolyarrsError("HolyArrs has no API key yet. Restart HolyArrs.")
        try:
            response = self.http.request(
                method,
                f"{self.base_url}/{path}",
                json=data,
                headers={"X-Api-Key": self.api_key},
                # Adding a Prowlarr connection waits for Prowlarr to sync.
                timeout=(3, 130),
                allow_redirects=False,
            )
            response.raise_for_status()
            return response.json() if response.content else {}
        except (requests.RequestException, ValueError):
            # Error bodies can echo credentials; expose only the operation.
            raise HolyarrsError(f"HolyArrs could not {method} {path}.") from None

    def rows(self, path: str, key: str) -> list[dict[str, Any]]:
        return self.request("GET", path).get(key) or []


def wire_holyarrs(
    api: HolyarrsClient,
    *,
    folders: list[tuple[str, str]],
    downloaders: list[dict[str, Any]],
    media_servers: list[dict[str, Any]],
    prowlarr: dict[str, str] | None,
) -> list[dict[str, Any]]:
    """Add whatever is missing. Entries the user already has are left as they are.

    Raises HolyarrsError when HolyArrs itself does not accept our key.
    """
    paths = {row.get("path") for row in api.rows("library-folders", "library_folders")}
    steps = []

    def add(action: str, path: str, body: dict[str, Any]) -> None:
        try:
            api.request("POST", path, body)
            label = body.get("name") or body.get("path") or body.get("kind")
            steps.append(_step(action, True, str(label)))
        except HolyarrsError as exc:
            steps.append(_step(action, False, str(exc)))

    for path, kind in folders:
        if path not in paths:
            add("add_library_folder", "library-folders", {"path": path, "kind": kind})

    have = {row.get("kind") for row in api.rows("downloaders", "downloaders")}
    for downloader in downloaders:
        if downloader["kind"] not in have:
            add(
                "add_download_client",
                "downloaders",
                {**downloader, "allow_local_network": True},
            )

    have = {row.get("kind") for row in api.rows("media-servers", "media_servers")}
    for server in media_servers:
        if server["kind"] not in have:
            add(
                "add_media_server",
                "media-servers",
                {**server, "allow_local_network": True, "enabled": True},
            )

    if prowlarr and not any(
        row.get("kind") == "prowlarr" for row in api.rows("bridges", "bridges")
    ):
        add("connect_prowlarr", "bridges", {"kind": "prowlarr", **prowlarr})

    return steps


def _step(action: str, ok: bool, detail: str) -> dict[str, Any]:
    return {
        "target": "holyarrs",
        "action": action,
        "status": "success" if ok else "failed",
        "detail": detail,
    }
