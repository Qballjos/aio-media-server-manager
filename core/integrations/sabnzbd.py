"""
core/integrations/sabnzbd.py — SABnzbd REST API Client.

Configures categories (e.g. 'sonarr' with relative dir 'tv', 'radarr' with 'movies')
to ensure completed Usenet downloads are placed into expected folders.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Optional

import requests

from core.file_io import write_private_text
from core.library_layout import LibraryLayout
from core.storage import chmod_nofollow, read_text_nofollow

logger = logging.getLogger(__name__)

_JUNK_SERVER_NAMES = frozenset(
    {
        "host",
        "port",
        "username",
        "password",
        "connections",
        "ssl",
        "enable",
        "displayname",
        "name",
    }
)

_INI_KEY = re.compile(r"(?im)^api_key\s*=\s*[\"']?([0-9a-zA-Z]{16,})[\"']?")
_INI_USER = re.compile(r"(?im)^username\s*=\s*[\"']?([^\"'\n#]*?)[\"']?\s*$")
_INI_PASS = re.compile(r"(?im)^password\s*=\s*[\"']?([^\"'\n#]*?)[\"']?\s*$")


def read_sabnzbd_ini(config_dir: Path | None) -> dict[str, str]:
    """Read API key and login from sabnzbd.ini (quoted or plain)."""
    result = {"api_key": "", "username": "", "password": ""}
    if not config_dir:
        return result
    path = Path(config_dir) / "sabnzbd.ini"
    if not path.is_file():
        return result
    try:
        text = read_text_nofollow(path)
    except OSError:
        return result
    key = _INI_KEY.search(text)
    if key:
        result["api_key"] = key.group(1).strip()
    user = _INI_USER.search(text)
    if user:
        result["username"] = user.group(1).strip()
    password = _INI_PASS.search(text)
    if password:
        result["password"] = password.group(1).strip()
    return result


def _ini_int(value: object, default: int) -> int:
    try:
        return int(str(value).strip())
    except ValueError:
        return default


def read_sabnzbd_ini_server(config_dir: Path | None) -> dict[str, Any] | None:
    """The first enabled news server in sabnzbd.ini; the API only shows its password as stars."""
    if not config_dir:
        return None
    try:
        text = read_text_nofollow(Path(config_dir) / "sabnzbd.ini")
    except OSError:
        return None
    blocks: list[dict[str, str]] = []
    in_servers = False
    for line in text.splitlines():
        stripped = line.strip()
        if in_servers and stripped.startswith("[["):
            blocks.append({"_name": stripped.strip("[]").strip().lower()})
        elif stripped.startswith("["):
            in_servers = stripped.lower() == "[servers]"
        elif in_servers and blocks and "=" in stripped:
            key, _, value = stripped.partition("=")
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            blocks[-1][key.strip().lower()] = value
    for block in blocks:
        host = block.get("host", "").strip()
        if (
            not host
            or block["_name"] in _JUNK_SERVER_NAMES
            or block.get("enable", "1") == "0"
        ):
            continue
        return {
            "host": host,
            "port": _ini_int(block.get("port"), 563),
            "ssl": block.get("ssl", "1") != "0",
            "username": block.get("username", ""),
            "password": block.get("password", ""),
            "connections": _ini_int(block.get("connections"), 8),
        }
    return None


class SABnzbdClient:
    def __init__(
        self, host: str = "127.0.0.1", port: int = 8085, api_key: Optional[str] = None
    ):
        self.base_url = f"http://{host}:{port}/api"
        self.api_key = api_key

    def _request(
        self, mode: str, extra_params: Optional[dict[str, Any]] = None
    ) -> dict[str, Any]:
        params = {"mode": mode, "output": "json"}
        if self.api_key:
            params["apikey"] = self.api_key
        if extra_params:
            params.update(extra_params)

        try:
            resp = requests.get(self.base_url, params=params, timeout=5.0)
            resp.raise_for_status()
            return resp.json() if resp.content else {}
        except Exception as exc:
            logger.debug("SABnzbd API %s request error: %s", mode, exc)
            return {"status": False, "error": str(exc)}

    def get_misc_config(self, keys: list[str]) -> dict[str, Any]:
        data = self._request("get_config", {"section": "misc"})
        misc = (
            (data.get("config") or {}).get("misc") if isinstance(data, dict) else None
        )
        if not isinstance(misc, dict) or data.get("status") is False:
            raise RuntimeError("SABnzbd get_config failed")
        return {key: misc.get(key) for key in keys}

    def set_misc_config(self, values: dict[str, Any]) -> None:
        for key, value in values.items():
            data = self._request(
                "set_config", {"section": "misc", "keyword": key, "value": value}
            )
            if data.get("status") is False:
                raise RuntimeError(f"SABnzbd set_config {key} failed")

    def get_categories(self) -> list[str]:
        """Fetch list of existing category names."""
        data = self._request("get_cats")
        raw = data.get("categories", [])
        if isinstance(raw, dict):
            raw = raw.get("categories") or raw.get("value") or []
        if not isinstance(raw, list):
            return []
        return [str(item).strip() for item in raw if str(item).strip()]

    def has_category(self, name: str) -> bool:
        want = (name or "").strip().lower()
        if not want:
            return False
        return want in {
            item.lower() for item in self.get_categories() if item not in {"*", ""}
        }

    def add_category(self, name: str, dir_path: str = "") -> bool:
        """Create or update a category (SABnzbd 5: set_config on the categories section)."""
        want = (name or "").strip().lower()
        if not want:
            return False
        if self.has_category(want):
            logger.info("SABnzbd category '%s' already exists.", want)
            return True
        params = {"section": "categories", "name": want, "dir": dir_path or ""}
        res = self._request("set_config", params)
        if self.has_category(want):
            logger.info("Added SABnzbd category '%s' -> '%s'", want, dir_path)
            return True
        logger.warning(
            "SABnzbd category '%s' was not created (%s).",
            want,
            res.get("error") or res.get("status"),
        )
        return False

    def set_folders(self, complete_dir: str, incomplete_dir: str) -> bool:
        """Point SABnzbd at the appliance complete and incomplete directories."""
        complete_ok = self._request(
            "set_config",
            {"section": "misc", "keyword": "complete_dir", "value": complete_dir},
        )
        incomplete_ok = self._request(
            "set_config",
            {"section": "misc", "keyword": "download_dir", "value": incomplete_dir},
        )
        return bool(complete_ok.get("status", False)) and bool(
            incomplete_ok.get("status", False)
        )

    def set_login(self, username: str, password: str) -> bool:
        user_ok = self._request(
            "set_config", {"section": "misc", "keyword": "username", "value": username}
        )
        pass_ok = self._request(
            "set_config", {"section": "misc", "keyword": "password", "value": password}
        )
        return bool(user_ok.get("status", False)) and bool(pass_ok.get("status", False))

    def add_news_server(
        self,
        *,
        host: str,
        port: int = 563,
        username: str = "",
        password: str = "",
        ssl: bool = True,
        connections: int = 8,
        displayname: str = "",
        update: bool = False,
    ) -> bool:
        """Add a single Usenet server (one set_config, never per-field rows).

        With update=True an existing server for the host is rewritten (new password,
        connections, …); otherwise an existing one is left alone.
        """
        host = (host or "").strip()
        if not host:
            return False
        name = (displayname or host).strip()
        self._remove_accidental_servers()
        if self._has_news_server(host) and not update:
            logger.info("SABnzbd already has Usenet server for '%s'.", host)
            return True
        # Do not pass `keyword` — SABnzbd treats it as the server identity.
        res = self._request(
            "set_config",
            {
                "section": "servers",
                "name": name,
                "host": host,
                "port": str(int(port) or 563),
                "username": username or "",
                "password": password or "",
                "connections": str(max(1, int(connections) or 8)),
                "ssl": "1" if ssl else "0",
                "enable": "1",
                "displayname": name,
            },
        )
        ok = bool(res.get("status", False)) or self._has_news_server(host)
        if ok:
            logger.info("Configured SABnzbd Usenet server '%s'.", name)
        else:
            logger.warning(
                "SABnzbd Usenet server '%s' was not saved (%s).",
                name,
                res.get("error") or res,
            )
        return ok

    def list_servers(self) -> list[dict[str, Any]]:
        data = self._request("get_config", {"section": "servers"})
        rows = _server_dicts(data)
        seen: set[str] = set()
        unique: list[dict[str, Any]] = []
        for item in rows:
            ident = str(
                item.get("name") or item.get("displayname") or item.get("host") or ""
            )
            if ident in seen:
                continue
            seen.add(ident)
            unique.append(item)
        return unique

    def remove_news_server(self, host: str) -> bool:
        """Delete the server for a host (by name or host); True when none is left."""
        want = (host or "").strip().lower()
        if not want:
            return True
        for item in self.list_servers():
            if want in (
                str(item.get("host") or "").strip().lower(),
                str(item.get("name") or "").strip().lower(),
            ):
                self._request(
                    "del_config",
                    {"section": "servers", "keyword": str(item.get("name") or host)},
                )
        return not self._has_news_server(host)

    def _has_news_server(self, host: str) -> bool:
        want = host.strip().lower()
        for item in self.list_servers():
            if str(item.get("host") or "").strip().lower() == want:
                return True
            if str(item.get("name") or "").strip().lower() == want:
                return True
        return False

    def remove_accidental_servers(self, config_dir: Path | None = None) -> int:
        """Drop servers created by the old per-keyword set_config loop (named host, port, ssl, …)."""
        removed = 0
        for item in self.list_servers():
            ident = str(item.get("name") or item.get("displayname") or "").strip()
            if ident.lower() not in _JUNK_SERVER_NAMES:
                continue
            self._request("del_config", {"section": "servers", "keyword": ident})
            self._request("del_config", {"section": "servers", "name": ident})
            logger.info("Removed extra SABnzbd server entry '%s'.", ident)
            removed += 1
        if config_dir:
            removed += strip_junk_servers_ini(Path(config_dir) / "sabnzbd.ini")
        return removed

    def _remove_accidental_servers(self) -> None:
        self.remove_accidental_servers()


def _server_dicts(obj: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if isinstance(obj, dict):
        keys = {str(key).lower() for key in obj}
        if "host" in keys or (
            "name" in keys
            and ("ssl" in keys or "connections" in keys or "displayname" in keys)
        ):
            found.append(obj)
        else:
            for value in obj.values():
                found.extend(_server_dicts(value))
    elif isinstance(obj, list):
        for value in obj:
            found.extend(_server_dicts(value))
    return found


def strip_junk_servers_ini(path: Path) -> int:
    """Remove [[host]] / [[ssl]] leftover server blocks from sabnzbd.ini."""
    if not path.is_file():
        return 0
    text = read_text_nofollow(path)
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    in_servers = False
    skip = False
    removed = 0
    for line in lines:
        stripped = line.strip()
        if stripped.lower() == "[servers]":
            in_servers = True
            skip = False
            out.append(line)
            continue
        if stripped.startswith("[") and not stripped.startswith("[["):
            in_servers = False
            skip = False
        if in_servers and stripped.startswith("[[") and stripped.endswith("]]"):
            name = stripped[2:-2].strip().lower()
            skip = name in _JUNK_SERVER_NAMES
            if skip:
                removed += 1
                continue
        if skip:
            continue
        out.append(line)
    if removed:
        write_private_text(path, "".join(out))
        logger.info("Stripped %s extra Usenet server block(s) from %s", removed, path)
    return removed


def _ini_value(value: object) -> str:
    text = str(value)
    if any(ch in text for ch in " #\t=\"'[]"):
        return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return text


# No loopback: SABnzbd always trusts it and logs a warning when it is listed.
_LOCAL_RANGES = "10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"


def sabnzbd_work_dir(layout: LibraryLayout) -> Path:
    """SABnzbd's own folder, or the old shared one while it still holds SABnzbd jobs.

    A queued or failed job can only resume or retry from the folder it started in.
    """
    if any(layout.incomplete.glob("*/__ADMIN__")):
        return layout.incomplete
    return layout.incomplete_usenet


def write_bootstrap_ini(
    path: Path,
    *,
    port: int,
    complete_dir: str,
    incomplete_dir: str,
    username: str = "",
    password: str = "",
    usenet: dict | None = None,
    api_key: str | None = None,
) -> Path:
    """Write a first-start sabnzbd.ini so the API and Usenet server exist before the web wizard."""
    import secrets

    path = Path(path)
    if path.exists() or path.is_symlink():
        # SABnzbd (PUID) owns this file; never chmod or write through a link it planted.
        chmod_nofollow(path, 0o600)
        return path
    key = (api_key or secrets.token_hex(16)).strip()
    lines = [
        "[misc]",
        f"host = 0.0.0.0",
        f"port = {int(port) or 8085}",
        "auto_browser = 0",
        "check_new_rel = 0",
        "helpful_warnings = 0",
        f"complete_dir = {_ini_value(complete_dir)}",
        f"download_dir = {_ini_value(incomplete_dir)}",
        f"api_key = {key}",
        f"nzb_key = {secrets.token_hex(16)}",
        # Cloudflare / reverse-proxy Host headers need whitelist entries; inet_exposure=5
        # allows the UI from outside while still requiring login when username is set.
        "inet_exposure = 5" if username else "inet_exposure = 4",
        "host_whitelist = localhost,127.0.0.1,::1",
        f"local_ranges = {_LOCAL_RANGES}",
    ]
    if username:
        lines.append(f"username = {_ini_value(username)}")
    if password:
        lines.append(f"password = {_ini_value(password)}")
    lines.extend(
        [
            "",
            "[categories]",
            "[[sonarr]]",
            "order = 0",
            "pp = 3",
            "priority = 0",
            "dir = tv",
            "[[radarr]]",
            "order = 1",
            "pp = 3",
            "priority = 0",
            "dir = movies",
            "[[anime]]",
            "order = 2",
            "pp = 3",
            "priority = 0",
            "dir = anime",
            "[[lidarr]]",
            "order = 3",
            "pp = 3",
            "priority = 0",
            "dir = music",
        ]
    )
    server = usenet or {}
    host = str(server.get("host") or "").strip()
    if host:
        name = host
        ssl = "1" if server.get("ssl", True) else "0"
        connections = max(1, int(server.get("connections") or 8))
        port_n = int(server.get("port") or 563)
        lines.extend(
            [
                "",
                "[servers]",
                f"[[{name}]]",
                "enable = 1",
                f"name = {_ini_value(name)}",
                f"displayname = {_ini_value(name)}",
                f"host = {_ini_value(host)}",
                f"port = {port_n}",
                f"username = {_ini_value(server.get('username') or '')}",
                f"password = {_ini_value(server.get('password') or '')}",
                f"connections = {connections}",
                f"ssl = {ssl}",
                "ssl_verify = 2",
                "priority = 0",
            ]
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    write_private_text(path, "\n".join(lines) + "\n")
    return path


_MISC_KEY_RE = re.compile(r"(?im)^([A-Za-z0-9_]+)\s*=")


def _sabnzbd_public_hostnames() -> list[str]:
    """Hostnames SABnzbd should accept when published via Cloudflare."""
    hosts: list[str] = ["localhost", "127.0.0.1", "::1"]
    try:
        from core.public_hostnames import load_hostnames, subdomain_for
        from core.settings import settings as live

        base = (live.public_app_base_domain or "").strip().strip(".").lower()
        entry = load_hostnames().get("sabnzbd") or {}
        sub = (
            subdomain_for("sabnzbd")
            or str(entry.get("subdomain") or "").strip().lower()
        )
        if base and sub:
            hosts.append(f"{sub}.{base}")
        last = str(entry.get("last_published") or "").strip().lower()
        if last:
            host = last.split("://", 1)[-1].split("/", 1)[0].strip().strip(".")
            if host:
                hosts.append(host)
        # Also accept bare LAN-style names operators may use.
        if sub:
            hosts.append(sub)
    except Exception as exc:
        logger.debug(
            "Could not read SABnzbd public hostnames (%s: %s)", type(exc).__name__, exc
        )
    # Preserve order, drop empties/dupes.
    seen: set[str] = set()
    out: list[str] = []
    for item in hosts:
        name = (item or "").strip().lower()
        if not name or name in seen:
            continue
        seen.add(name)
        out.append(name)
    return out


def _set_misc_ini_value(text: str, key: str, value: str) -> tuple[str, bool]:
    """Set or insert a [misc] key. Returns (new_text, changed)."""
    key_l = key.lower()
    lines = text.splitlines()
    in_misc = False
    found = False
    changed = False
    out: list[str] = []
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].strip().lower()
            if in_misc and not found:
                out.append(f"{key} = {value}")
                found = True
                changed = True
            in_misc = section == "misc"
            out.append(line)
            continue
        if in_misc and not found:
            match = _MISC_KEY_RE.match(line)
            if match and match.group(1).lower() == key_l:
                new_line = f"{key} = {value}"
                if stripped != new_line:
                    changed = True
                out.append(new_line)
                found = True
                continue
        out.append(line)
        if idx == len(lines) - 1 and in_misc and not found:
            out.append(f"{key} = {value}")
            found = True
            changed = True
    if not found:
        out = ["[misc]", f"{key} = {value}", ""] + out
        changed = True
    ending = "\n" if text.endswith("\n") or not text else ""
    return "\n".join(out) + ending, changed


def ensure_sabnzbd_public_access(
    config_dir: Path | None, *, api_key: str | None = None, port: int = 8085
) -> bool:
    """Allow Cloudflare/public Host access without the access-denied page.

    Sets ``inet_exposure`` so external clients can reach the UI (login still
    required when a username is configured) and merges published hostnames into
    ``host_whitelist``.
    """
    if not config_dir:
        return False
    path = Path(config_dir) / "sabnzbd.ini"
    if path.is_symlink() or not path.is_file():
        return False
    chmod_nofollow(path, 0o600)
    try:
        text = read_text_nofollow(path)
    except OSError:
        return False

    parsed = read_sabnzbd_ini(config_dir)
    has_login = bool(parsed.get("username"))
    exposure = "5" if has_login else "4"
    whitelist = ",".join(_sabnzbd_public_hostnames())

    changed = False
    for key, value in (
        ("inet_exposure", exposure),
        ("host_whitelist", whitelist),
        ("local_ranges", _LOCAL_RANGES),
    ):
        text, key_changed = _set_misc_ini_value(text, key, value)
        changed = changed or key_changed

    if changed:
        try:
            write_private_text(path, text)
            logger.info(
                "Updated SABnzbd public access (inet_exposure=%s, host_whitelist=%s)",
                exposure,
                whitelist,
            )
        except OSError as exc:
            logger.warning("Could not write SABnzbd public-access settings: %s", exc)
            return False

    # Live-apply when SABnzbd is already running so Cloudflare works without a restart.
    key = (api_key or parsed.get("api_key") or "").strip()
    if key:
        client = SABnzbdClient(port=int(port) or 8085, api_key=key)
        client._request(
            "set_config",
            {"section": "misc", "keyword": "inet_exposure", "value": exposure},
        )
        client._request(
            "set_config",
            {"section": "misc", "keyword": "host_whitelist", "value": whitelist},
        )
        client._request(
            "set_config",
            {"section": "misc", "keyword": "local_ranges", "value": _LOCAL_RANGES},
        )
    return changed
