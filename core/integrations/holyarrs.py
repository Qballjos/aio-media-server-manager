"""Connect HolyArrs to library folders, downloaders, media servers and Prowlarr."""

from __future__ import annotations

import time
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

    def request(self, method: str, path: str, data=None, timeout: float = 130):
        if not self.api_key:
            raise HolyarrsError("HolyArrs has no API key yet. Restart HolyArrs.")
        try:
            response = self.http.request(
                method,
                f"{self.base_url}/{path}",
                json=data,
                headers={"X-Api-Key": self.api_key},
                # Adding a Prowlarr connection waits for Prowlarr to sync.
                timeout=(3, timeout),
                allow_redirects=False,
            )
            response.raise_for_status()
            return response.json() if response.content else {}
        except (requests.RequestException, ValueError):
            # Error bodies can echo credentials; expose only the operation.
            raise HolyarrsError(f"HolyArrs could not {method} {path}.") from None

    def rows(self, path: str, key: str) -> list[dict[str, Any]]:
        return self.request("GET", path).get(key) or []

    def imports(self) -> tuple[str, set[str]]:
        """What the latest imports did.

        Returns "running", "failed" (the latest one) or "", and the apps that
        a finished import, not undone since, has brought over.
        """
        # Newest first.
        moves = self.request("GET", "migrate/moves", timeout=10).get("moves") or []
        states = [move.get("state") for move in moves]
        imported: set[str] = set()
        for move in moves:
            if move.get("state") == "done":
                # Only a single import says which apps were in it.
                one = self.request("GET", f"migrate/moves/{move['id']}", timeout=10)
                report = (one.get("move") or {}).get("report") or {}
                imported.update(report.get("apps") or [])
        if {"queued", "running"} & set(states):
            return "running", imported
        return ("failed" if states[:1] == ["failed"] else ""), imported

    def read_apps(
        self, sources: list[dict[str, str]], known: list[str] = ()
    ) -> tuple[list[int], list[dict[str, Any]]]:
        """Let HolyArrs read the old apps. Returns its snapshot ids and title counts.

        ``known`` are addresses of apps imported before, not to be read again.
        """
        ids: list[int] = []
        found = []
        # Seerr would otherwise read the Sonarr and Radarr it knows a second time.
        addresses = [source["url"] for source in sources] + list(known)
        for source in sources:
            body = {
                "kind": source["kind"],
                "url": source["url"],
                "key": source["key"],
                "allow_local_network": True,
                "skip_linked": addresses,
            }
            try:
                read = self.request("POST", "migrate/read", body, timeout=320)
            except HolyarrsError:
                raise HolyarrsError(
                    f"HolyArrs could not read {source['name']}. Check that it is running."
                ) from None
            for one in [read, *(read.get("linked") or [])]:
                # A newer read of the same app replaces the older one.
                ids = [i for i in ids if i not in (one.get("replaced") or [])]
                ids.append(one["snapshot"]["id"])
            titles = (read.get("counts") or {}).get("titles", 0)
            found.append({"name": source["name"], "titles": titles})
        return ids, found

    def plan_import(self, choices: dict[str, Any], wait: float = 300) -> str:
        """Work out the import and return the hash that starting it must repeat."""
        check = self.request("POST", "migrate/plan", {**choices, "quick": True})
        deadline = time.monotonic() + wait
        while check.get("state") == "running" and time.monotonic() < deadline:
            time.sleep(1)
            check = self.request("GET", f"migrate/checks/{check['check_id']}")
        if not check.get("plan_hash"):
            raise HolyarrsError("HolyArrs could not plan the import.")
        return check["plan_hash"]

    def start_import(self, choices: dict[str, Any], plan_hash: str) -> None:
        self.request("POST", "migrate/moves", {**choices, "plan_hash": plan_hash})

    def finish_setup(self, username: str, password: str) -> bool:
        """Close HolyArrs's own setup screen; False when it already is.

        HolyArrs only takes this from a signed-in owner, not from an API key.
        """
        if not self._session_call("GET", "auth/state").get("setup_open"):
            return False
        self._session_call(
            "POST", "auth/login", {"name": username, "password": password}
        )
        csrf = self._session_call("GET", "auth/me").get("csrf") or ""
        headers = {"X-CSRF-Token": csrf}
        self._session_call("POST", "auth/setup/done", headers=headers)
        self._session_call("POST", "auth/logout", headers=headers)
        return True

    def make_recyclarr_keys(
        self, username: str, password: str, *, replace_unknown: bool = False
    ) -> list[str]:
        """Switch on HolyArrs's Sonarr/Radarr API and keep a key for Recyclarr.

        A new key replaces the old one, so a key someone else made is left alone,
        unless replace_unknown is set (a HolyArrs AIO just set up has no one else's).
        Returns the sides that got a key now. HolyArrs only makes keys for a
        password sign-in, not for an API key.
        """
        self._session_call(
            "POST", "auth/login", {"name": username, "password": password}
        )
        csrf = self._session_call("GET", "auth/me").get("csrf") or ""
        headers = {"X-CSRF-Token": csrf}
        try:
            state = self._session_call("GET", "settings/old-app-api")
            if not state.get("enabled"):
                self._session_call(
                    "PUT", "settings/old-app-api", {"enabled": True}, headers
                )
            # side: the last four characters of its key, as "…abcd"
            keyed = {
                row["side"]: str(row["key"].get("hint") or "")[-4:]
                for row in state.get("sides", [])
                if row.get("key")
            }
            made = []
            for side in ("sonarr", "radarr"):
                name = f"holyarrs_{side}_key"
                known = (secret_store.get_secret(name) or "").endswith(
                    keyed.get(side, "?")
                )
                if side not in keyed or (replace_unknown and not known):
                    path = f"settings/old-app-api/keys/{side}"
                    key = self._session_call("POST", path, headers=headers)["key"]
                    secret_store.save_secret(name, key)
                    made.append(side)
                elif not known:
                    raise HolyarrsError(
                        f"HolyArrs already has a {side} key that AIO did not make. "
                        "Delete it in HolyArrs under Settings > API, "
                        "or put it in recyclarr.yml yourself."
                    )
            return made
        finally:
            self._session_call("POST", "auth/logout", headers=headers)

    def _session_call(self, method: str, path: str, data=None, headers=None):
        try:
            response = self.http.request(
                method,
                f"{self.base_url}/{path}",
                json=data,
                headers=headers or {},
                timeout=(3, 15),
                allow_redirects=False,
            )
            response.raise_for_status()
            return response.json() if response.content else {}
        except (requests.RequestException, ValueError):
            raise HolyarrsError(f"HolyArrs could not {method} {path}.") from None


def wire_holyarrs(
    api: HolyarrsClient,
    *,
    folders: list[tuple[str, str]],
    downloaders: list[dict[str, Any]],
    media_servers: list[dict[str, Any]],
    prowlarr: dict[str, str] | None,
    removed_servers: list[tuple[str, str]] = (),
    subtitle_languages: list[str] = (),
) -> list[dict[str, Any]]:
    """Add whatever is missing. Choices the user already made are left as they are.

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

    def attempt(action: str, label: str, run) -> None:
        """Run an extra setup action; report it only when it changed something."""
        try:
            if run():
                steps.append(_step(action, True, label))
        except HolyarrsError as exc:
            steps.append(_step(action, False, str(exc)))

    for row in api.rows("downloaders", "downloaders"):
        if row.get("kind") in ("qbittorrent", "sabnzbd") and row.get("category"):
            attempt(
                "add_download_category",
                str(row.get("name")),
                lambda row=row: _make_category(api, row),
            )

    servers = []
    for row in api.rows("media-servers", "media_servers"):
        # Only the entry AIO added itself, for an app that is uninstalled now.
        if (row.get("name"), row.get("url")) in removed_servers:
            attempt(
                "remove_media_server",
                str(row.get("name")),
                lambda row=row: api.request("DELETE", f"media-servers/{row['id']}")
                is not None,
            )
        else:
            servers.append(row)

    have = {row.get("kind") for row in servers}
    for server in media_servers:
        if server["kind"] not in have:
            add(
                "add_media_server",
                "media-servers",
                {**server, "allow_local_network": True, "enabled": True},
            )

    reachable = {server["kind"] for server in media_servers}
    for row in api.rows("media-servers", "media_servers"):
        if row.get("kind") in reachable and row.get("id") is not None:
            attempt(
                "select_libraries",
                str(row.get("name")),
                lambda row=row: _select_libraries(api, row["id"]),
            )

    if subtitle_languages:
        attempt(
            "set_subtitle_languages",
            ", ".join(subtitle_languages),
            lambda: _set_subtitle_languages(api, subtitle_languages),
        )

    if prowlarr and not any(
        row.get("kind") == "prowlarr" for row in api.rows("bridges", "bridges")
    ):
        # new_keys: an earlier attempt that was cut off leaves keys behind, and
        # without this HolyArrs refuses every later one.
        body = {"kind": "prowlarr", "new_keys": True, **prowlarr}
        add("connect_prowlarr", "bridges", body)

    return steps


def _make_category(api: HolyarrsClient, downloader: dict[str, Any]) -> bool:
    """Create the category HolyArrs sends downloads to, if the app lacks it."""
    path = f"downloaders/{downloader['id']}"
    found = api.request("GET", f"{path}/categories")
    if not found.get("listed") or downloader["category"] in found["categories"]:
        return False
    api.request("POST", f"{path}/category", {"name": downloader["category"]})
    return True


def _select_libraries(api: HolyarrsClient, server_id: int) -> bool:
    """Turn on every library, unless some are picked already."""
    path = f"media-servers/{server_id}/libraries"
    libraries = api.rows(path, "libraries")
    if not libraries or any(library.get("on") for library in libraries):
        return False
    keys = [library["key"] for library in libraries]
    api.request("PUT", path, {"keys": keys, "scan": True})
    return True


def _set_subtitle_languages(api: HolyarrsClient, languages: list[str]) -> bool:
    if api.request("GET", "settings/subtitles").get("languages"):
        return False
    wanted = [{"language": code, "hearing_impaired": "normal"} for code in languages]
    api.request("PUT", "settings/subtitles", {"languages": wanted})
    return True


def _step(action: str, ok: bool, detail: str) -> dict[str, Any]:
    return {
        "target": "holyarrs",
        "action": action,
        "status": "success" if ok else "failed",
        "detail": detail,
    }
