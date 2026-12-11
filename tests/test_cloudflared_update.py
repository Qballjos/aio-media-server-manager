"""cloudflared updates itself inside the appliance, without a new image."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from core import cloudflared_update as cu
from core.cloudflare_tunnel import CloudflareTunnelManager
from core.installer.arch import PlatformArch, PlatformOS
from core.settings import Settings
from core.supervisor import ProcessState


def _script(version: str) -> bytes:
    return f"#!/bin/sh\necho 'cloudflared version {version} (built today)'\n".encode()


def _binary(path: Path, version: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_script(version))
    path.chmod(0o755)
    return path


class _GitHub:
    def __init__(self, version: str, *, digest: bool = True) -> None:
        asset = {"name": "cloudflared-linux-amd64", "browser_download_url": version}
        if digest:
            asset["digest"] = "sha256:" + hashlib.sha256(_script(version)).hexdigest()
        self.release = {"tag_name": version, "assets": [asset]}

    def get_latest_release(self, repo: str):
        assert repo == "cloudflare/cloudflared"
        return self.release


def _fetch(url: str, destination: Path, expected_sha256: str | None = None):
    body = _script(url)
    assert hashlib.sha256(body).hexdigest() == expected_sha256
    destination.write_bytes(body)


class _Supervisor:
    def __init__(self, state: ProcessState) -> None:
        self.state = state
        self.calls: list[str] = []

    def status(self, name: str) -> ProcessState:
        return self.state

    async def stop(self, name: str) -> None:
        self.calls.append("stop")

    async def start(self, name: str, cmd, **kwargs) -> None:
        self.calls.append(cmd[0])


@pytest.fixture
def make(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """An updater whose image ships cloudflared 2026.1.0."""
    bundled = _binary(tmp_path / "image" / "cloudflared", "2026.1.0")
    monkeypatch.setattr("shutil.which", lambda name: str(bundled))
    monkeypatch.setattr(cu, "detect_system_os", lambda: PlatformOS.LINUX)
    monkeypatch.setattr(cu, "detect_system_arch", lambda: PlatformArch.X86_64)
    monkeypatch.setattr(cu, "pause_reason", lambda: None)
    monkeypatch.setattr(cu, "is_quiet", lambda: False)
    monkeypatch.setattr(cu, "notify", lambda *args, **kwargs: [])

    def build(
        latest: str = "2026.2.0",
        *,
        state=ProcessState.STOPPED,
        digest=True,
        **overrides,
    ):
        cfg = Settings(
            config_dir=tmp_path / "config",
            download_dir=tmp_path / "dl",
            media_dir=tmp_path / "media",
            cloudflare_tunnel_token="eyJtest",
            **{"cloudflare_tunnel_enabled": True, "update_time": "00:00", **overrides},
        )
        tunnel = CloudflareTunnelManager(cfg, managed_dir=tmp_path / "managed")
        supervisor = _Supervisor(state)
        monkeypatch.setattr("core.supervisor.ProcessSupervisor.get", lambda: supervisor)
        updater = cu.CloudflaredUpdater(
            cfg, tunnel=tunnel, github=_GitHub(latest, digest=digest), fetch=_fetch
        )
        return updater, tunnel, supervisor, bundled

    return build


async def test_newer_release_replaces_the_image_copy(make):
    updater, tunnel, supervisor, _ = make("2026.2.0")
    result = await updater.tick()
    assert result == {"status": "updated", "version": "2026.2.0"}
    assert tunnel.binary_path() == str(tunnel.managed_binary)
    assert supervisor.calls == []  # a stopped tunnel stays stopped


async def test_checks_once_a_day(make):
    updater, *_ = make("2026.2.0")
    await updater.tick()
    assert (await updater.tick())["status"] == "idle"


async def test_nothing_is_downloaded_when_current(make):
    updater, tunnel, *_ = make("2026.1.0")
    assert (await updater.tick())["status"] == "current"
    assert not tunnel.managed_binary.exists()


@pytest.mark.parametrize(
    "off", ["cloudflare_tunnel_enabled", "cloudflared_auto_update"]
)
async def test_off_when_tunnel_or_updates_are_disabled(make, off):
    updater, tunnel, *_ = make(**{off: False})
    assert (await updater.tick())["status"] == "off"
    assert not tunnel.managed_binary.exists()


async def test_waits_out_quiet_hours(make, monkeypatch):
    updater, *_ = make()
    monkeypatch.setattr(cu, "is_quiet", lambda: True)
    assert (await updater.tick())["status"] == "paused"


async def test_refuses_a_release_without_a_checksum(make):
    updater, tunnel, *_ = make(digest=False)
    with pytest.raises(RuntimeError, match="checksum"):
        await updater.tick()
    assert not tunnel.managed_binary.exists()


async def test_running_tunnel_restarts_on_the_new_binary(make, monkeypatch):
    updater, tunnel, supervisor, _ = make(state=ProcessState.RUNNING)
    monkeypatch.setattr(tunnel, "_metrics_ready", lambda: True)
    supervisor.status = lambda name: (
        ProcessState.STOPPED if "stop" in supervisor.calls else ProcessState.RUNNING
    )
    await updater.tick()
    assert supervisor.calls == ["stop", str(tunnel.managed_binary)]


async def test_a_release_that_cannot_connect_is_rolled_back_and_not_retried(
    make, monkeypatch
):
    updater, tunnel, supervisor, bundled = make(state=ProcessState.RUNNING)
    ready = iter([True])  # connected before the update, never after
    monkeypatch.setattr(tunnel, "_metrics_ready", lambda: next(ready, False))
    supervisor.status = lambda name: (
        ProcessState.STOPPED
        if supervisor.calls[-1:] == ["stop"]
        else ProcessState.RUNNING
    )
    monkeypatch.setattr(cu, "_CONNECT_ATTEMPTS", 2)
    monkeypatch.setattr(cu, "_CONNECT_DELAY", 0)

    assert (await updater.tick())["status"] == "rolled_back"
    assert tunnel.binary_path() == str(bundled)
    assert supervisor.calls[-1] == str(bundled)
    assert (await updater.update())["status"] == "rejected"


def test_a_newer_image_beats_an_older_download(make):
    _, tunnel, _, bundled = make()
    _binary(tunnel.managed_binary, "2025.12.0")
    assert tunnel.binary_path() == str(bundled)


def test_turning_updates_off_returns_to_the_image_copy(make):
    _, tunnel, _, bundled = make(cloudflared_auto_update=False)
    _binary(tunnel.managed_binary, "2026.9.0")
    assert tunnel.binary_path() == str(bundled)
    assert tunnel.status()["version"] == "2026.1.0"


def test_the_switch_is_saved_through_settings(tmp_path, monkeypatch, setup_complete):
    from api.routers import settings as settings_api
    from tests.test_settings_api import _client

    client, cfg = _client(tmp_path, monkeypatch)
    monkeypatch.setattr(settings_api, "_ensure_authenticated", lambda request: None)
    resp = client.patch("/api/settings", json={"cloudflared_auto_update": False})
    assert resp.status_code == 200
    assert cfg.cloudflared_auto_update is False
    assert "cloudflared_auto_update" in (cfg.config_dir / "amm_config.json").read_text(
        encoding="utf-8"
    )
