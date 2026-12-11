"""Failure injection for double-failure recovery paths with daemon apps, the restart watcher and update checks."""

import asyncio
import threading
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core.installer.github import GitHubRateLimitError
from core.settings import Settings
from core.supervisor import (
    ProcessEntry,
    ProcessSpec,
    ProcessState,
    ProcessSupervisor,
    RestartPolicy,
)
from core.update_schedule import UpdateScheduler
from core.vpn import VpnIsolationError
from tests.test_updater import _setup


def _daemon(tmp_path, monkeypatch, install):
    updater, plugin = _setup(tmp_path, install)
    plugin.manifest.daemon = True
    plugin.start_command = lambda: ["demo"]
    plugin.working_directory = lambda: plugin.install_dir
    plugin.extra_env = lambda: {}
    supervisor = SimpleNamespace(
        status=lambda _name: SimpleNamespace(value="running"),
        stop=AsyncMock(),
        start=AsyncMock(),
    )
    monkeypatch.setattr("core.updater.ProcessSupervisor.get", lambda: supervisor)
    monkeypatch.setattr("core.notifications.notify", lambda *_args, **_kwargs: None)
    return updater, plugin, supervisor


async def test_daemon_start_failure_then_failed_binary_restore_keeps_copy_and_skips_restart(
    tmp_path, monkeypatch
):
    updater, plugin, supervisor = _daemon(
        tmp_path, monkeypatch, lambda: SimpleNamespace(version="2")
    )
    supervisor.start.side_effect = OSError("new version would not start")

    def move(*_args):
        raise OSError("move failed")

    monkeypatch.setattr("core.updater.shutil.move", move)
    result = await updater.update(plugin)
    assert result["status"] == "rollback_failed"
    assert result["recovery"] == {
        "binary": False,
        "configuration": True,
        "process": False,
    }
    # The unrestored binary must not be started again.
    assert supervisor.start.await_count == 1
    assert (
        plugin.install_dir.parent / ".demo.pre-update" / "old.txt"
    ).read_text() == "old"
    assert result["recovery_install"]


@pytest.mark.parametrize("restart_fails", [False, True])
async def test_daemon_failed_snapshot_restarts_old_version_and_reports_restart_failure(
    tmp_path, monkeypatch, restart_fails
):
    updater, plugin, supervisor = _daemon(
        tmp_path, monkeypatch, lambda: pytest.fail("install must not run")
    )

    def snapshot(_name):
        raise OSError("disk full")

    monkeypatch.setattr(updater.backups, "snapshot_application", snapshot)
    if restart_fails:
        supervisor.start.side_effect = OSError("spawn failed")
    with pytest.raises(OSError, match="disk full"):
        await updater.update(plugin)
    supervisor.start.assert_awaited_once()
    assert (plugin.install_dir / "old.txt").read_text() == "old"
    assert not (plugin.install_dir.parent / ".demo.pre-update").exists()
    from core.install_jobs import get_job

    job = get_job("demo")
    assert job["status"] == "failed"
    assert ("restart failed: spawn failed" in job["message"]) == restart_fails


async def test_vpn_refusal_after_update_is_not_retried_off_vpn(tmp_path, monkeypatch):
    updater, plugin, supervisor = _daemon(
        tmp_path, monkeypatch, lambda: SimpleNamespace(version="2")
    )
    supervisor.start.side_effect = VpnIsolationError("tunnel down")
    monkeypatch.setattr(
        updater,
        "_wait_healthy",
        lambda _plugin: pytest.fail("no health check without a start"),
    )
    result = await updater.update(plugin)
    assert result["status"] == "updated"
    assert result["healthy"] is False
    assert "tunnel down" in result["start_error"]
    supervisor.start.assert_awaited_once()


async def test_restart_watcher_handles_vpn_refusal_and_spawn_failure_in_one_pass(
    monkeypatch,
):
    supervisor = ProcessSupervisor.get()

    def failed(name):
        return ProcessEntry(
            ProcessSpec(name, [name], restart_policy=RestartPolicy.ALWAYS),
            state=ProcessState.FAILED,
            exit_code=1,
        )

    tunneled, broken, healthy = (
        failed("qbittorrent"),
        failed("broken"),
        failed("healthy"),
    )
    monkeypatch.setattr(
        supervisor, "_entries", {e.spec.name: e for e in (tunneled, broken, healthy)}
    )
    monkeypatch.setattr(supervisor, "_shutting_down", False)
    ticks = 0

    async def tick(_delay):
        nonlocal ticks
        ticks += 1
        if ticks == 2:
            supervisor._shutting_down = True

    started = []

    async def start(entry):
        started.append(entry.spec.name)
        if entry is tunneled:
            raise VpnIsolationError("blocked")
        if entry is broken:
            raise FileNotFoundError("missing executable")
        entry.state = ProcessState.RUNNING

    monkeypatch.setattr("core.supervisor.asyncio.sleep", tick)
    monkeypatch.setattr(supervisor, "_do_start", start)
    await supervisor._restart_watcher()
    assert started == ["qbittorrent", "broken", "healthy"]
    assert tunneled.state == ProcessState.STOPPED
    assert tunneled.process is None
    assert broken.state == ProcessState.FAILED
    assert broken.next_restart_at > time.monotonic()
    assert healthy.state == ProcessState.RUNNING


@pytest.mark.parametrize(
    "error", [RuntimeError("GitHub down"), GitHubRateLimitError("quota")]
)
async def test_slow_failing_update_check_keeps_event_loop_responsive(
    tmp_path, monkeypatch, error
):
    scheduler = UpdateScheduler(Settings(config_dir=tmp_path))
    monkeypatch.setattr("core.update_schedule.pause_reason", lambda: None)
    started, release = threading.Event(), threading.Event()

    def check():
        started.set()
        assert release.wait(3)
        raise error

    monkeypatch.setattr(scheduler, "check_installed", check)
    task = asyncio.create_task(scheduler.tick(force_check=True))
    try:
        for _ in range(100):
            if started.is_set():
                break
            await asyncio.sleep(0.01)
        assert started.is_set()
        assert not task.done()
    finally:
        release.set()
    with pytest.raises(type(error)):
        await task
    # The operation lock is released after a failure, so the next check can run.
    monkeypatch.setattr(scheduler, "check_installed", lambda: {"available": []})
    assert (await scheduler.tick(force_check=True))["status"] == "checked"


async def test_scheduler_loop_survives_failing_checks(monkeypatch):
    from core import update_schedule
    from core.backup_jobs import backup_jobs

    failures = iter([GitHubRateLimitError("quota"), RuntimeError("boom")])
    calls = 0

    async def tick(**_kwargs):
        nonlocal calls
        calls += 1
        raise next(failures)

    real_sleep = asyncio.sleep
    sleeps = 0

    async def sleep(_delay):
        nonlocal sleeps
        sleeps += 1
        if sleeps > 2:
            raise asyncio.CancelledError
        await real_sleep(0)

    notes = []
    monkeypatch.setattr(update_schedule.scheduler, "tick", tick)
    monkeypatch.setattr(backup_jobs, "tick", AsyncMock())
    monkeypatch.setattr(
        "core.notifications.notify", lambda *args, **_kwargs: notes.append(args[1])
    )
    monkeypatch.setattr(asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        await update_schedule.scheduler_loop()
    assert calls == 2
    assert notes == ["Update check failed", "Update check failed"]
