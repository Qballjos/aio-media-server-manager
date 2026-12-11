"""
tests/test_supervisor_resilience.py — Tests for crash loop detection and auto-restart backoff.
"""

import asyncio
import time
import pytest
from pathlib import Path
from core.supervisor import ProcessSupervisor, ProcessState, RestartPolicy


@pytest.mark.asyncio
async def test_crash_loop_detection_and_reset(tmp_path: Path):
    supervisor = ProcessSupervisor.get()

    # Start it once (exits with code 1 immediately)
    await supervisor.start(
        name="crashing-app",
        cmd=["python3", "-c", "import sys; sys.exit(1)"],
        restart_policy=RestartPolicy.ON_FAILURE,
        log_dir=tmp_path / "logs",
    )
    entry = supervisor._entries["crashing-app"]

    # Wait for the first exit
    await asyncio.sleep(0.15)
    assert entry.state == ProcessState.FAILED
    assert len(entry.crash_timestamps) == 1

    # Simulate 4 additional crashes within the sliding window
    now = time.monotonic()
    entry.crash_timestamps = [now - 100, now - 80, now - 60, now - 40]

    # Trigger one more exit watch to hit the threshold of 5
    await supervisor.start(
        name="crashing-app",
        cmd=["python3", "-c", "import sys; sys.exit(1)"],
        restart_policy=RestartPolicy.ON_FAILURE,
        log_dir=tmp_path / "logs",
    )
    await asyncio.sleep(0.15)

    assert entry.state == ProcessState.CRASH_LOOP
    assert len(entry.crash_timestamps) >= 5

    # Verify status report
    statuses = supervisor.list_processes()
    app_status = next(s for s in statuses if s["name"] == "crashing-app")
    assert app_status["is_crash_loop"] is True
    assert app_status["recent_crashes"] >= 5

    # Reset crash loop
    supervisor.reset_crash_loop("crashing-app")
    assert entry.state == ProcessState.STOPPED
    assert len(entry.crash_timestamps) == 0

    statuses_after = supervisor.list_processes()
    app_status_after = next(s for s in statuses_after if s["name"] == "crashing-app")
    assert app_status_after["is_crash_loop"] is False
    assert app_status_after["recent_crashes"] == 0


@pytest.mark.asyncio
async def test_stop_recovers_when_wait_raises_different_loop(
    tmp_path: Path, monkeypatch
):
    supervisor = ProcessSupervisor.get()
    await supervisor.start(
        name="hang-wait-app",
        cmd=["python3", "-c", "import time; time.sleep(30)"],
        restart_policy=RestartPolicy.NEVER,
        log_dir=tmp_path / "logs",
    )
    entry = supervisor._entries["hang-wait-app"]
    pid = entry.process.pid

    async def boom():
        raise RuntimeError("Task got Future attached to a different loop")

    monkeypatch.setattr(entry.process, "wait", boom)
    await supervisor.stop("hang-wait-app", timeout=1.0)
    assert supervisor.status("hang-wait-app") == ProcessState.STOPPED
    from core.supervisor import _pid_alive

    assert not _pid_alive(pid)


@pytest.mark.asyncio
async def test_intentional_stop_is_not_an_unexpected_crash(tmp_path: Path):
    supervisor = ProcessSupervisor.get()
    await supervisor.start(
        name="clean-stop-app",
        cmd=["python3", "-c", "import time; time.sleep(30)"],
        restart_policy=RestartPolicy.NEVER,
        log_dir=tmp_path / "logs",
    )
    await supervisor.stop("clean-stop-app", timeout=2.0)
    await asyncio.sleep(0.2)
    entry = supervisor._entries["clean-stop-app"]
    assert entry.state == ProcessState.STOPPED
    assert entry.crash_timestamps == []


@pytest.mark.asyncio
async def test_await_proc_exit_when_wait_hangs_but_pid_is_dead(monkeypatch):
    from core.supervisor import _await_proc_exit

    class FakeProc:
        pid = 424242
        returncode = None

        async def wait(self):
            await asyncio.sleep(30)

    monkeypatch.setattr("core.supervisor._pid_alive", lambda pid: False)
    await _await_proc_exit(FakeProc(), 0.3)


def test_reclaim_leftover_processes(tmp_path: Path):
    import subprocess
    import sys
    import time

    from core.supervisor import reclaim_leftover_processes

    app_dir = tmp_path / "apps" / "bazarr"
    app_dir.mkdir(parents=True)
    marker = app_dir / "run-bazarr"
    marker.write_text("#!/bin/sh\n", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-c", f"import time; time.sleep(30)  # {app_dir}/main.py"]
    )
    try:
        time.sleep(0.2)
        assert proc.poll() is None
        killed = reclaim_leftover_processes([str(marker)])
        if killed == 0 and proc.poll() is None:
            pytest.skip("process listing is restricted in this environment")
        assert killed >= 1
        proc.wait(timeout=5)
        assert proc.poll() is not None
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=3)


@pytest.mark.asyncio
@pytest.mark.parametrize("app", ["qbittorrent", "shelfmark"])
async def test_supervisor_refuses_tunneled_app_when_vpn_blocks(
    tmp_path: Path, monkeypatch, app
):
    from core.vpn import VpnIsolationError

    def refuse(name: str) -> None:
        if name == app:
            raise VpnIsolationError(f"Refusing {name}")

    monkeypatch.setattr("core.vpn.vpn_manager.assert_can_start_tunneled_app", refuse)
    supervisor = ProcessSupervisor.get()
    with pytest.raises(VpnIsolationError):
        await supervisor.start(
            name=app,
            cmd=["python3", "-c", "import time; time.sleep(30)"],
            restart_policy=RestartPolicy.NEVER,
            log_dir=tmp_path / "logs",
        )
    assert supervisor.status(app) == ProcessState.STOPPED
    supervisor.forget(app)


@pytest.mark.asyncio
async def test_restart_watcher_does_not_bring_qbittorrent_back_off_vpn(
    tmp_path: Path, monkeypatch
):
    from core.vpn import VpnIsolationError

    # Keep the dummy process on the test runner's UID; identity has separate coverage.
    monkeypatch.setattr(
        "core.process_identity.prepare_process_identity", lambda _name, _env: {}
    )

    supervisor = ProcessSupervisor.get()
    await supervisor.start(
        name="qbittorrent",
        cmd=["python3", "-c", "import time; time.sleep(30)"],
        restart_policy=RestartPolicy.ON_FAILURE,
        log_dir=tmp_path / "logs",
    )

    def refuse(_name: str) -> None:
        raise VpnIsolationError("blocked")

    monkeypatch.setattr("core.vpn.vpn_manager.assert_can_start_tunneled_app", refuse)
    await supervisor.stop("qbittorrent")
    entry = supervisor._entries["qbittorrent"]
    entry.state = ProcessState.FAILED
    entry.exit_code = 1
    entry.next_restart_at = 0
    await asyncio.sleep(1.5)
    assert entry.state == ProcessState.STOPPED
    supervisor.forget("qbittorrent")


@pytest.mark.asyncio
async def test_restart_watcher_isolates_spawn_failure(monkeypatch):
    from core.supervisor import ProcessEntry, ProcessSpec

    supervisor = ProcessSupervisor.get()
    broken = ProcessEntry(
        ProcessSpec("broken", ["missing"]), state=ProcessState.FAILED, exit_code=1
    )
    healthy = ProcessEntry(
        ProcessSpec("healthy", ["valid"]), state=ProcessState.FAILED, exit_code=1
    )
    monkeypatch.setattr(supervisor, "_entries", {"broken": broken, "healthy": healthy})
    monkeypatch.setattr(supervisor, "_shutting_down", False)
    ticks = 0

    async def tick(_delay):
        nonlocal ticks
        ticks += 1
        if ticks == 2:
            supervisor._shutting_down = True

    async def start(entry):
        if entry is broken:
            raise OSError("spawn failed")
        entry.state = ProcessState.RUNNING

    monkeypatch.setattr("core.supervisor.asyncio.sleep", tick)
    monkeypatch.setattr(supervisor, "_do_start", start)
    await supervisor._restart_watcher()
    assert broken.state == ProcessState.FAILED
    assert broken.restart_attempts == 1
    assert broken.next_restart_at > time.monotonic()
    assert healthy.state == ProcessState.RUNNING


@pytest.mark.parametrize(
    ("line", "stream", "expected"),
    [
        ("INFO:settings_manager:Configured apps", "stderr", 20),
        ("[2026-11-13] [123] [INFO] Starting gunicorn", "stderr", 20),
        ("2026-11-13 INF Registered connection", "stderr", 20),
        ("[Note] Ready for connections", "stderr", 20),
        ("ERROR:connection failed", "stdout", 40),
        ("\x1b[31mERROR\x1b[0m:connection failed", "stderr", 40),
        ("WARNING:restricted method", "stderr", 30),
        ("unstructured failure details", "stderr", 30),
    ],
)
def test_child_log_level_respects_explicit_severity(line, stream, expected):
    from core.supervisor import _child_log_level

    assert _child_log_level(line, stream) == expected


@pytest.mark.asyncio
async def test_shutdown_restores_power_save_before_stopping_apps(monkeypatch):
    import signal
    from unittest.mock import MagicMock

    from core import power_hold
    from core.supervisor import ProcessEntry, ProcessSpec

    supervisor = ProcessSupervisor.get()
    entry = ProcessEntry(ProcessSpec("jellyfin", ["valid"]), state=ProcessState.RUNNING)
    order = []

    async def restore():
        order.append("restore")
        return {}

    async def do_stop(item, timeout=None):
        order.append("stop")

    monkeypatch.setattr(supervisor, "_entries", {"jellyfin": entry})
    monkeypatch.setattr(supervisor, "_start_order", ["jellyfin"])
    monkeypatch.setattr(supervisor, "_shutting_down", False)
    monkeypatch.setattr(supervisor, "_do_stop", do_stop)
    monkeypatch.setattr(power_hold, "restore_for_shutdown", restore)
    monkeypatch.setattr("core.supervisor.asyncio.get_event_loop", lambda: MagicMock())
    await supervisor._shutdown(signal.SIGTERM)
    assert order == ["restore", "stop"]
