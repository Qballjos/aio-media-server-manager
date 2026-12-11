"""Keep cloudflared current inside the appliance, without waiting for a new image."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime
from typing import Any, Callable

from packaging.version import Version

from core.cloudflare_tunnel import (
    PROCESS_NAME,
    CloudflareTunnelManager,
    cloudflare_tunnel,
    version_of,
)
from core.installer.arch import (
    PlatformArch,
    PlatformOS,
    detect_system_arch,
    detect_system_os,
)
from core.installer.github import GitHubReleaseClient
from core.installer.installer import AppInstaller
from core.maintenance import pause_reason
from core.notifications import notify
from core.power_state import is_quiet
from core.settings import Settings, settings
from core.supervisor import ProcessState, ProcessSupervisor
from core.update_schedule import local_now, parse_hhmm, schedule_due

logger = logging.getLogger(__name__)

_REPO = "cloudflare/cloudflared"
_ASSETS = {
    PlatformArch.X86_64: "cloudflared-linux-amd64",
    PlatformArch.ARM64: "cloudflared-linux-arm64",
}
_CONNECT_ATTEMPTS = 30
_CONNECT_DELAY = 2.0


class CloudflaredUpdater:
    def __init__(
        self,
        app_settings: Settings | None = None,
        *,
        tunnel: CloudflareTunnelManager | None = None,
        github: GitHubReleaseClient | None = None,
        fetch: Callable[..., Any] | None = None,
    ) -> None:
        self.settings = app_settings or settings
        self.tunnel = tunnel or cloudflare_tunnel
        self.github = github
        self.fetch = fetch

    @property
    def state_file(self):
        return self.tunnel.managed_binary.parent / "state.json"

    def _state(self) -> dict[str, Any]:
        try:
            return json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _remember(self, **values: Any) -> None:
        self.state_file.write_text(
            json.dumps({**self._state(), **values}), encoding="utf-8"
        )

    async def tick(self) -> dict[str, Any]:
        """Check once a day, at the update time."""
        if not (
            self.settings.cloudflared_auto_update
            and self.settings.cloudflare_tunnel_enabled
        ):
            return {"status": "off"}
        if pause_reason() or is_quiet():
            return {"status": "paused"}
        hour, minute = parse_hhmm(self.settings.update_time)
        if not schedule_due(
            schedule="daily",
            last_at=self._state().get("last_at"),
            now=local_now(self.settings.timezone),
            hour=hour,
            minute=minute,
        ):
            return {"status": "idle"}
        return await self.update()

    async def update(self) -> dict[str, Any]:
        asset_name = _ASSETS.get(detect_system_arch())
        if detect_system_os() != PlatformOS.LINUX or not asset_name:
            return {"status": "unsupported"}
        managed = self.tunnel.managed_binary
        # The download lives outside /config on purpose: cloudflared runs as root, so PUID must not be able to
        # replace it. An unprivileged native install cannot create the folder and keeps its own package.
        try:
            managed.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
            self._remember(last_at=datetime.now().timestamp())
        except PermissionError:
            return {"status": "unsupported"}

        github = self.github or GitHubReleaseClient(
            token=self.settings.github_token, max_rate_limit_wait=30
        )
        release = await asyncio.to_thread(github.get_latest_release, _REPO)
        latest = str(release.get("tag_name") or "")
        current = await asyncio.to_thread(version_of, self.tunnel.binary_path())
        if current and Version(latest) <= current:
            return {"status": "current", "version": str(current)}
        if latest == self._state().get("rejected"):
            return {"status": "rejected", "version": latest}

        asset = next(
            (
                item
                for item in release.get("assets") or []
                if item.get("name") == asset_name
            ),
            None,
        )
        digest = str((asset or {}).get("digest") or "")
        if not digest.startswith("sha256:"):
            raise RuntimeError(
                f"cloudflared {latest} has no published checksum for {asset_name}; not installing it"
            )

        staged = managed.with_name("cloudflared.new")
        previous = managed.with_name("cloudflared.previous")
        fetch = self.fetch or AppInstaller().download_file
        await asyncio.to_thread(
            fetch,
            asset["browser_download_url"],
            staged,
            expected_sha256=digest.removeprefix("sha256:"),
        )
        staged.chmod(0o755)
        if await asyncio.to_thread(version_of, staged) != Version(latest):
            staged.unlink(missing_ok=True)
            raise RuntimeError(
                f"Downloaded cloudflared does not run as version {latest}"
            )

        previous.unlink(missing_ok=True)
        if managed.exists():
            os.replace(managed, previous)
        os.replace(staged, managed)

        if ProcessSupervisor.get().status(PROCESS_NAME) == ProcessState.RUNNING:
            was_connected = await asyncio.to_thread(self.tunnel._metrics_ready)
            await self._restart()
            if was_connected and not await self._connected():
                managed.unlink()
                if previous.exists():
                    os.replace(previous, managed)
                self._remember(rejected=latest)
                await self._restart()
                await asyncio.to_thread(
                    notify,
                    "update_failures",
                    "cloudflared update rolled back",
                    f"Version {latest} did not connect, so the previous version is running again.",
                    "problem",
                )
                return {"status": "rolled_back", "version": latest}

        logger.info("Updated cloudflared to %s", latest)
        await asyncio.to_thread(
            notify,
            "update_success",
            "cloudflared updated",
            f"Now running {latest}.",
            "info",
        )
        return {"status": "updated", "version": latest}

    async def _restart(self) -> None:
        await self.tunnel.stop()
        await self.tunnel.start()

    async def _connected(self) -> bool:
        for _ in range(_CONNECT_ATTEMPTS):
            if await asyncio.to_thread(self.tunnel._metrics_ready):
                return True
            await asyncio.sleep(_CONNECT_DELAY)
        return False


cloudflared_updater = CloudflaredUpdater()
