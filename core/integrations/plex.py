"""Plex helpers for libraries and transcode temp directory."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Optional
from xml.etree import ElementTree as ET

import requests
from core.storage import read_text_nofollow, write_text_nofollow

logger = logging.getLogger(__name__)


class PlexClient:
    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 32400,
        token: Optional[str] = None,
        config_dir: Optional[Path] = None,
    ) -> None:
        self.base_url = f"http://{host}:{port}"
        self.config_dir = Path(config_dir) if config_dir else None
        self.token = token or (self._read_token() if self.config_dir else None)

    def _prefs_file(self) -> Optional[Path]:
        if self.config_dir is None:
            return None
        for candidate in (
            self.config_dir / "Preferences.xml",
            self.config_dir / "Plex Media Server" / "Preferences.xml",
        ):
            if candidate.is_file():
                return candidate
        return None

    def _read_token(self) -> Optional[str]:
        prefs = self._prefs_file()
        if prefs is None:
            return None
        try:
            text = read_text_nofollow(prefs)
            match = re.search(r'PlexOnlineToken="([^"]+)"', text)
            return match.group(1) if match else None
        except OSError:
            return None

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["X-Plex-Token"] = self.token
        return headers

    def claim(self, claim_token: str) -> Optional[bool]:
        """Link this server to the account behind a plex.tv/claim code.

        The native Plex binary ignores PLEX_CLAIM (only Plex's own Docker image
        reads it), so the code is handed to the running server. None means Plex
        did not answer, so the code is still unused.
        """
        try:
            resp = requests.post(
                f"{self.base_url}/myplex/claim",
                params={"token": claim_token},
                headers={"Accept": "application/json"},
                timeout=30.0,
            )
        except requests.RequestException:
            # The exception text holds the URL, and with it the code.
            return None
        if resp.status_code != 200:
            logger.warning("Plex refused the claim code (%s).", resp.status_code)
            return False
        self.token = self._read_token()
        return True

    def set_transcoder_temp_directory(self, path: str) -> bool:
        xml_ok = self._write_prefs_transcode(path)
        api_ok = False
        try:
            resp = requests.put(
                f"{self.base_url}/:/prefs",
                headers=self._headers(),
                params={"TranscoderTempDirectory": path},
                timeout=5.0,
            )
            api_ok = resp.status_code in (200, 204)
        except Exception as exc:
            logger.debug("Plex set transcoder temp API error: %s", exc)
        return xml_ok or api_ok

    def add_library(self, name: str, section_type: str, location: str) -> bool:
        agent = {
            "movie": "tv.plex.agents.movie",
            "show": "tv.plex.agents.series",
            "artist": "tv.plex.agents.music",
        }.get(section_type, "tv.plex.agents.none")
        # The tv.plex.agents.* agents only take their own scanners; the old
        # "... Scanner" names are refused.
        scanner = {
            "movie": "Plex Movie",
            "show": "Plex TV Series",
            "artist": "Plex Music",
        }.get(section_type, "Plex Movie")
        try:
            existing = requests.get(
                f"{self.base_url}/library/sections",
                headers=self._headers(),
                timeout=5.0,
            )
            if existing.status_code == 200:
                payload = existing.json()
                dirs = payload.get("MediaContainer", {}).get("Directory", [])
                if isinstance(dirs, dict):
                    dirs = [dirs]
                for item in dirs:
                    if item.get("title") == name:
                        return True
            resp = requests.post(
                f"{self.base_url}/library/sections",
                headers=self._headers(),
                params={
                    "name": name,
                    "type": section_type,
                    "agent": agent,
                    "scanner": scanner,
                    "language": "en-US",
                    "location": location,
                },
                timeout=8.0,
            )
            return resp.status_code in (200, 201)
        except Exception as exc:
            logger.debug("Plex add_library error: %s", exc)
            return False

    def _write_prefs_transcode(self, path: str) -> bool:
        prefs = self._prefs_file()
        if prefs is None:
            return False
        try:
            # Plex (PUID) owns Preferences.xml: read and replace it without following links.
            root = ET.fromstring(read_text_nofollow(prefs))
            root.set("TranscoderTempDirectory", path)
            body = ET.tostring(root, encoding="utf-8", xml_declaration=True).decode(
                "utf-8"
            )
            write_text_nofollow(prefs, body)
            return True
        except Exception as exc:
            logger.debug("Plex Preferences.xml update error: %s", exc)
            return False

    def read_prefs(self, keys: list[str]) -> dict[str, object]:
        """Current server preferences; a missing key means this Plex lacks the setting."""
        from core.integrations.arr_app import ConfigUnsupported

        resp = requests.get(
            f"{self.base_url}/:/prefs", headers=self._headers(), timeout=5.0
        )
        resp.raise_for_status()
        settings = resp.json().get("MediaContainer", {}).get("Setting", [])
        by_id = {
            item.get("id"): item.get("value")
            for item in settings
            if isinstance(item, dict)
        }
        missing = [key for key in keys if key not in by_id]
        if missing:
            raise ConfigUnsupported(f"Plex has no setting {', '.join(missing)}")
        return {key: by_id[key] for key in keys}

    def set_prefs(self, values: dict[str, object]) -> None:
        params = {
            key: (int(value) if isinstance(value, bool) else value)
            for key, value in values.items()
        }
        resp = requests.put(
            f"{self.base_url}/:/prefs",
            headers=self._headers(),
            params=params,
            timeout=8.0,
        )
        if resp.status_code not in (200, 204):
            raise RuntimeError(f"Plex preference update failed ({resp.status_code})")

    def plex_pass(self) -> bool | None:
        """True or False when the account is known; None when it cannot be read."""
        if not self.token:
            return None
        try:
            resp = requests.get(
                f"{self.base_url}/myplex/account", headers=self._headers(), timeout=8.0
            )
            if resp.status_code != 200:
                return None
            account = resp.json().get("MyPlex", {})
            value = account.get("subscriptionActive")
            if value is None:
                return None
            return str(value).lower() in ("1", "true")
        except Exception as exc:
            logger.debug("Plex account read error: %s", exc)
            return None
