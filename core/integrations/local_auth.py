"""Push the manager admin login into apps that have a local username/password."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from pathlib import Path
from typing import Any, Callable, Optional

import requests

from core.file_io import write_private_text
from core.install_jobs import set_wiring_progress
from core.shared_credentials import shared_admin_credentials
from core.storage import read_text_nofollow, write_text_nofollow

logger = logging.getLogger(__name__)

_DISPLAY_NAMES = {
    "qbittorrent": "qBittorrent",
    "sabnzbd": "SABnzbd",
    "nzbget": "NZBGet",
    "neutarr": "NeutArr",
}
_servarr_auth_lock = threading.Lock()


def set_servarr_forms_auth(
    base_url: str,
    api_key: Optional[str],
    username: str,
    password: str,
    *,
    name: str = "",
) -> bool:
    if not api_key:
        return False
    # Per-app startup and shared setup can reach the same auth transition together.
    with _servarr_auth_lock:
        headers = {"Content-Type": "application/json", "X-Api-Key": api_key}
        try:
            resp = requests.get(f"{base_url}/config/host", headers=headers, timeout=5.0)
            if resp.status_code != 200:
                return False
            cfg = resp.json()
            if not isinstance(cfg, dict):
                return False
            previous_method = str(cfg.get("authenticationMethod") or "").lower()
            cfg["authenticationMethod"] = "forms"
            cfg["authenticationRequired"] = "enabled"
            cfg["username"] = username
            cfg["password"] = password
            cfg["passwordConfirmation"] = password
            put = requests.put(
                f"{base_url}/config/host", headers=headers, json=cfg, timeout=8.0
            )
            ok = put.status_code in (200, 201, 202)
            if ok and name and previous_method != "forms":
                # Servarr reads the authentication method once at startup; until a
                # restart its login service rejects every password.
                restart_app_if_running(name)
            return ok
        except Exception as exc:
            logger.debug("Servarr forms auth at %s failed: %s", base_url, exc)
            return False


def apply_shared_local_logins(
    *,
    installed: Callable[[str], bool],
    port_for: Callable[[str, int], int],
    api_key_for: Callable[[str], Optional[str]],
    config_dir_for: Callable[[str], Path],
) -> list[dict[str, Any]]:
    creds = shared_admin_credentials()
    if creds is None:
        return []
    username, password = creds
    steps: list[dict[str, Any]] = []

    def progress(name: str) -> None:
        set_wiring_progress(
            f"Setting the AIO login in {_DISPLAY_NAMES.get(name, name.title())}"
        )

    if installed("qbittorrent"):
        from core.integrations.qbittorrent import apply_qbittorrent_webui_login

        progress("qbittorrent")
        ok = apply_qbittorrent_webui_login(
            config_dir_for("qbittorrent"),
            port_for("qbittorrent", 8081),
        )
        steps.append(_step("qbittorrent", "set_shared_login", ok, username))

    if installed("sabnzbd"):
        from core.integrations.sabnzbd import SABnzbdClient

        progress("sabnzbd")
        client = SABnzbdClient(
            port=port_for("sabnzbd", 8085), api_key=api_key_for("sabnzbd")
        )
        steps.append(
            _step(
                "sabnzbd",
                "set_shared_login",
                client.set_login(username, password),
                username,
            )
        )

    if installed("nzbget"):
        from core.integrations.nzbget import NZBGetClient

        progress("nzbget")
        client = NZBGetClient(port=port_for("nzbget", 6789))
        steps.append(
            _step(
                "nzbget",
                "set_shared_login",
                client.set_login(username, password),
                username,
            )
        )

    for name, prefix, fallback in (
        ("sonarr", "/api/v3", 8989),
        ("radarr", "/api/v3", 7878),
        ("lidarr", "/api/v1", 8686),
        ("prowlarr", "/api/v1", 9696),
    ):
        if not installed(name):
            continue
        progress(name)
        base = f"http://127.0.0.1:{port_for(name, fallback)}{prefix}"
        ok = set_servarr_forms_auth(
            base, api_key_for(name), username, password, name=name
        )
        steps.append(_step(name, "set_shared_login", ok, username))

    if installed("bazarr"):
        from core.integrations.bazarr import BazarrClient

        progress("bazarr")
        client = BazarrClient(
            port=port_for("bazarr", 6767), api_key=api_key_for("bazarr")
        )
        ok = client.set_ui_auth(username, password, config_dir_for("bazarr"))
        steps.append(_step("bazarr", "set_shared_login", ok, username))

    if installed("jellyfin"):
        from core.integrations.jellyfin import JellyfinClient

        progress("jellyfin")
        client = JellyfinClient(
            port=port_for("jellyfin", 8096),
            api_key=api_key_for("jellyfin"),
            config_dir=config_dir_for("jellyfin"),
        )
        steps.append(
            _step(
                "jellyfin",
                "set_shared_login",
                client.ensure_local_admin(username, password),
                username,
            )
        )

    if installed("neutarr"):
        progress("neutarr")
        steps.append(
            _step(
                "neutarr",
                "set_shared_login",
                set_neutarr_login(
                    config_dir_for("neutarr"),
                    username,
                    password,
                    port=port_for("neutarr", 9705),
                ),
                username,
            )
        )

    if installed("cleanuparr"):
        from core.integrations.cleanuparr import CleanuparrClient, CleanuparrError

        progress("cleanuparr")
        try:
            CleanuparrClient(port=port_for("cleanuparr", 11011)).ensure_admin(
                username, password
            )
            steps.append(_step("cleanuparr", "set_shared_login", True, username))
        except CleanuparrError as exc:
            steps.append(_step("cleanuparr", "set_shared_login", False, str(exc)))

    return steps


def set_neutarr_login(
    config_dir: Path, username: str, password: str, *, port: int = 9705
) -> bool:
    """Require NeutArr's login and create its first account with the manager login."""
    root = Path(config_dir)
    root.mkdir(parents=True, exist_ok=True)
    require_neutarr_login(root)
    _create_neutarr_first_user(root, username, password, port)
    return True


def require_neutarr_login(config_dir: Path) -> None:
    """Turn off NeutArr's local-address bypass.

    The Cloudflare tunnel connects from 127.0.0.1, so the bypass would let any
    internet visitor in without a login.
    """
    general = Path(config_dir) / "general.json"
    if not general.is_file():
        return  # NeutArr's own default requires a login
    try:
        data = json.loads(read_text_nofollow(general))
    except json.JSONDecodeError:
        return
    if not isinstance(data, dict) or not data.get("local_access_bypass"):
        return
    data["local_access_bypass"] = False
    if data.get("auth_mode") == "local_bypass":
        data["auth_mode"] = "login"
    write_text_nofollow(general, json.dumps(data, indent=2) + "\n")
    logger.info("Turned off NeutArr's local-address login bypass")


def _create_neutarr_first_user(
    config_dir: Path, username: str, password: str, port: int
) -> bool:
    """Complete NeutArr's first-run setup; the token file only exists while no user does."""
    token = read_neutarr_setup_token(config_dir)
    if not token:
        return False
    try:
        resp = requests.post(
            f"http://127.0.0.1:{port}/api/auth/setup",
            json={
                "username": username,
                "password": password,
                "confirm_password": password,
                "setup_token": token,
            },
            timeout=8.0,
        )
    except requests.RequestException as exc:
        logger.debug("NeutArr first-user setup failed: %s", exc)
        return False
    if resp.status_code not in (200, 201):
        logger.warning("NeutArr first-user setup returned HTTP %s", resp.status_code)
        return False
    return True


def read_neutarr_setup_token(config_dir: Path) -> str | None:
    """Return NeutArr's generated first-run token while setup is still pending."""
    path = Path(config_dir) / ".setup-token"
    try:
        token = read_text_nofollow(path).strip()
    except OSError:
        return None
    return token or None


def bazarr_password_hash(password: str) -> str:
    """Bazarr compares login against MD5 hex of the password, not SHA-256."""
    return hashlib.md5(password.encode("utf-8")).hexdigest()


def bazarr_config_yaml(config_dir: Path) -> Path:
    return Path(config_dir) / "config" / "config.yaml"


def patch_bazarr_auth_yaml(config_path: Path, username: str, password: str) -> bool:
    hashed = bazarr_password_hash(password)
    path = Path(config_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = read_text_nofollow(path) if path.is_file() else ""
    updated = _rewrite_bazarr_auth_block(text, username, hashed)
    if updated != text:
        write_private_text(path, updated)
        return True
    return False


def _bazarr_auth_values(text: str) -> dict[str, str]:
    """Current auth block as key → value, quotes stripped (Bazarr rewrites the file in its own style)."""
    values: dict[str, str] = {}
    in_block = False
    for line in text.splitlines():
        if re.match(r"^auth:\s*$", line):
            in_block = True
            continue
        if in_block:
            if line and not line[0].isspace():
                break
            key, sep, value = line.strip().partition(":")
            if sep:
                values[key.strip()] = value.strip().strip("'\"")
    return values


def _rewrite_bazarr_auth_block(text: str, username: str, hashed: str) -> str:
    current = _bazarr_auth_values(text)
    if (
        current.get("type") == "form"
        and current.get("username") == username
        and current.get("password") == hashed
    ):
        return text  # already the shared login; rewriting would only restart Bazarr
    user_line = f"  username: {json.dumps(username)}"
    pass_line = f"  password: {hashed}"
    type_line = "  type: form"
    lines = text.splitlines()
    start = next(
        (i for i, line in enumerate(lines) if re.match(r"^auth:\s*$", line)), None
    )
    if start is None:
        extra = ["auth:", type_line, user_line, pass_line]
        if not text.strip():
            return "---\n" + "\n".join(extra) + "\n"
        body = text if text.endswith("\n") else text + "\n"
        return body + "\n".join(extra) + "\n"

    end = len(lines)
    for index in range(start + 1, len(lines)):
        line = lines[index]
        if line and not line[0].isspace() and not line.startswith("#"):
            end = index
            break
    block = lines[start:end]
    replaced = {"username": False, "password": False, "type": False}
    new_block = [block[0]]
    for line in block[1:]:
        stripped = line.lstrip(" \t")
        if stripped.startswith("username:"):
            new_block.append(user_line)
            replaced["username"] = True
        elif stripped.startswith("password:"):
            new_block.append(pass_line)
            replaced["password"] = True
        elif stripped.startswith("type:"):
            new_block.append(type_line)
            replaced["type"] = True
        else:
            new_block.append(line)
    if not replaced["type"]:
        new_block.insert(1, type_line)
    if not replaced["username"]:
        new_block.append(user_line)
    if not replaced["password"]:
        new_block.append(pass_line)
    result = "\n".join(lines[:start] + new_block + lines[end:])
    if text.endswith("\n") or not result.endswith("\n"):
        result = result.rstrip("\n") + "\n"
    return result


def restart_app_if_running(name: str) -> None:
    """Restart a managed app so a login change takes effect; no-op when it is not running."""
    try:
        from core.supervisor import ProcessSupervisor

        supervisor = ProcessSupervisor.get()
        if supervisor.status(name).value != "running":
            return
        supervisor.run_coroutine_sync(supervisor.restart(name), timeout=90.0)
    except Exception as exc:
        logger.debug("%s restart after login change skipped: %s", name, exc)


def restart_bazarr_if_running() -> None:
    restart_app_if_running("bazarr")


def _step(target: str, action: str, ok: bool, detail: str) -> dict[str, Any]:
    return {
        "target": target,
        "action": action,
        "status": "success" if ok else "warning",
        "detail": detail,
    }
