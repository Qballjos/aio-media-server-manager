"""Scheduled catalog update checks."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

from core.maintenance import begin_install, end_install, pause_reason
from core.settings import Settings
from core.supervisor import ProcessState
from core.update_schedule import UpdateScheduler, schedule_due
from core.updater import _is_newer


def test_schedule_due_daily_after_slot():
    tz = ZoneInfo("UTC")
    now = datetime(2026, 9, 24, 5, 0, tzinfo=tz)
    assert (
        schedule_due(schedule="daily", last_at=None, now=now, hour=4, minute=0) is True
    )
    last = datetime(2026, 9, 24, 4, 1, tzinfo=tz).timestamp()
    assert (
        schedule_due(schedule="daily", last_at=last, now=now, hour=4, minute=0) is False
    )
    before = datetime(2026, 9, 24, 3, 0, tzinfo=tz)
    assert (
        schedule_due(schedule="daily", last_at=None, now=before, hour=4, minute=0)
        is False
    )


def test_schedule_due_weekly_and_off():
    tz = ZoneInfo("UTC")
    thursday = datetime(2026, 9, 24, 12, 0, tzinfo=tz)  # weekday 3
    assert schedule_due(
        schedule="weekly", last_at=None, now=thursday, hour=4, minute=0, weekday=3
    )
    assert not schedule_due(
        schedule="weekly", last_at=None, now=thursday, hour=4, minute=0, weekday=0
    )
    assert not schedule_due(
        schedule="off", last_at=None, now=thursday, hour=4, minute=0
    )


def test_is_newer_versions():
    assert _is_newer("v2.0.0", "1.9.0") is True
    assert _is_newer("1.9.0", "2.0.0") is False
    assert _is_newer("1.0.0", "1.0.0") is False


def test_check_skips_missing_and_crash_loop(tmp_path: Path):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        install_dir=tmp_path / "apps",
    )
    cfg.initialise()
    sched = UpdateScheduler(app_settings=cfg)
    plugin = MagicMock()
    plugin.name = "sonarr"
    plugin.is_installed.return_value = False
    crash = MagicMock()
    crash.name = "radarr"
    crash.is_installed.return_value = True
    supervisor = MagicMock()
    supervisor.status.return_value = ProcessState.CRASH_LOOP
    catalog = MagicMock()
    catalog.all_plugins.return_value = [plugin, crash]
    with (
        patch("core.update_schedule.ApplicationCatalog", return_value=catalog),
        patch("core.update_schedule.ProcessSupervisor.get", return_value=supervisor),
        patch(
            "core.update_schedule.check_appliance_image",
            return_value={
                "name": "aio-media-server-manager",
                "update_available": False,
            },
        ),
        patch.object(sched.updater, "update_available") as check,
    ):
        result = sched.check_installed()
    check.assert_not_called()
    reasons = {row["name"]: row["reason"] for row in result["skipped"]}
    assert reasons["sonarr"] == "not_installed"
    assert reasons["radarr"] == "crash_loop"
    assert result["available"] == []


def test_pause_during_install_and_wizard():
    begin_install()
    try:
        assert pause_reason() in {"install", "wizard"}
    finally:
        end_install()


@pytest.mark.asyncio
async def test_tick_paused_when_wizard_open(tmp_path: Path, monkeypatch):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        install_dir=tmp_path / "apps",
        update_check_schedule="daily",
    )
    cfg.initialise()
    monkeypatch.setattr("core.update_schedule.pause_reason", lambda: "wizard")
    sched = UpdateScheduler(app_settings=cfg)
    report = await sched.tick()
    assert report["status"] == "paused"
    assert report["reason"] == "wizard"


def test_public_status_notify_enabled(tmp_path: Path):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        install_dir=tmp_path / "apps",
        update_check_schedule="off",
    )
    cfg.initialise()
    sched = UpdateScheduler(app_settings=cfg)
    assert sched.public_status()["notify_enabled"] is False
    cfg.update_check_schedule = "daily"
    assert sched.public_status()["notify_enabled"] is True
    assert sched.public_status()["appliance"]["kind"] == "appliance"


def test_check_includes_appliance_update(tmp_path: Path):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        install_dir=tmp_path / "apps",
    )
    cfg.initialise()
    sched = UpdateScheduler(app_settings=cfg)
    catalog = MagicMock()
    catalog.all_plugins.return_value = []
    appliance = {
        "name": "aio-media-server-manager",
        "kind": "appliance",
        "update_available": True,
        "latest_version": "abc1234",
        "apply_hint": "pull",
    }
    with (
        patch("core.update_schedule.ApplicationCatalog", return_value=catalog),
        patch("core.update_schedule.ProcessSupervisor.get", return_value=MagicMock()),
        patch("core.update_schedule.check_appliance_image", return_value=appliance),
    ):
        result = sched.check_installed()
    assert result["available"] == [appliance]
    assert result["appliance"]["update_available"] is True


@pytest.mark.asyncio
async def test_apply_skips_appliance(tmp_path: Path):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        install_dir=tmp_path / "apps",
    )
    cfg.initialise()
    sched = UpdateScheduler(app_settings=cfg)
    appliance = {
        "name": "aio-media-server-manager",
        "kind": "appliance",
        "update_available": True,
        "apply_hint": "docker pull ghcr.io/qballjos/aio-media-server-manager:latest",
    }
    sched.save_state({**sched.load_state(), "available": [appliance]})
    catalog = MagicMock()
    catalog.has.return_value = False
    with (
        patch("core.update_schedule.ApplicationCatalog", return_value=catalog),
        patch("core.update_schedule.ProcessSupervisor.get", return_value=MagicMock()),
        patch.object(sched, "_refresh_github"),
        patch.object(sched.updater, "update") as apply_update,
    ):
        result = await sched.apply_available()
    apply_update.assert_not_called()
    assert result["results"][0]["reason"] == "appliance_host_pull"
    assert sched.load_state()["available"][0]["kind"] == "appliance"


def test_a_manual_update_leaves_the_update_list(tmp_path: Path):
    cfg = Settings(
        config_dir=tmp_path / "config",
        install_dir=tmp_path / "apps",
        update_check_schedule="daily",
    )
    sched = UpdateScheduler(app_settings=cfg)
    state = sched.load_state()
    state["available"] = [
        {"name": "sonarr", "kind": "catalog", "latest_version": "4.0.10"},
        {"name": "radarr", "kind": "catalog", "latest_version": "5.1"},
        {"name": "bazarr", "kind": "catalog", "latest_version": "1.5"},
    ]
    sched.save_state(state)

    sched.forget_applied("sonarr", {"name": "sonarr", "status": "updated"})
    sched.forget_applied("radarr", {"name": "radarr", "status": "rolled_back"})
    sched.forget_applied(
        "bazarr", {"name": "bazarr", "status": "skipped", "reason": "already_current"}
    )
    assert [item["name"] for item in sched.public_status()["available"]] == ["radarr"]


def _quiet_scheduler(tmp_path: Path, monkeypatch) -> UpdateScheduler:
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        install_dir=tmp_path / "apps",
        update_check_schedule="daily",
        update_apply_schedule="off",
        update_time="23:30",
        timezone="UTC",
    )
    cfg.initialise()
    monkeypatch.setattr("core.update_schedule.pause_reason", lambda: None)
    return UpdateScheduler(app_settings=cfg)


def _set_clock(monkeypatch, when: datetime) -> None:
    monkeypatch.setattr("core.update_schedule.local_now", lambda tz, *, now=None: when)


@pytest.mark.asyncio
async def test_scheduled_update_tick_defers_in_quiet_mode(tmp_path: Path, monkeypatch):
    from core import power_state

    sched = _quiet_scheduler(tmp_path, monkeypatch)
    _set_clock(monkeypatch, datetime(2026, 12, 4, 23, 45, tzinfo=ZoneInfo("UTC")))
    monkeypatch.setattr(power_state, "_quiet", True)
    with patch.object(sched, "check_installed", return_value={}) as check:
        report = await sched.tick()
    check.assert_not_called()
    assert report == {"status": "paused", "reason": "power_save"}
    assert (
        json.loads(sched.state_file.read_text(encoding="utf-8"))["deferred_check"]
        is True
    )


@pytest.mark.asyncio
async def test_deferred_update_check_runs_after_window(tmp_path: Path, monkeypatch):
    from core import power_state

    sched = _quiet_scheduler(tmp_path, monkeypatch)
    utc = ZoneInfo("UTC")
    # Last check ran the previous evening, before the 23:30 slot of Dec 3.
    sched.save_state(
        {
            **sched.load_state(),
            "last_check_at": datetime(2026, 12, 3, 23, 40, tzinfo=utc).timestamp(),
        }
    )

    _set_clock(monkeypatch, datetime(2026, 12, 4, 23, 45, tzinfo=utc))
    monkeypatch.setattr(power_state, "_quiet", True)
    with patch.object(sched, "check_installed", return_value={}):
        await sched.tick()

    # Morning of Dec 5 is before that day's slot, so only the deferred flag makes the check due.
    morning = datetime(2026, 12, 5, 7, 30, tzinfo=utc)
    assert not schedule_due(
        schedule="daily",
        last_at=sched.load_state()["last_check_at"],
        now=morning,
        hour=23,
        minute=30,
    )
    _set_clock(monkeypatch, morning)
    monkeypatch.setattr(power_state, "_quiet", False)
    with patch.object(sched, "check_installed", return_value={}) as check:
        report = await sched.tick()
    check.assert_called_once()
    assert report["status"] == "checked"
    assert "deferred_check" not in json.loads(
        sched.state_file.read_text(encoding="utf-8")
    )


@pytest.mark.asyncio
async def test_force_check_runs_in_quiet_mode(tmp_path: Path, monkeypatch):
    from core import power_state

    sched = _quiet_scheduler(tmp_path, monkeypatch)
    _set_clock(monkeypatch, datetime(2026, 12, 4, 23, 45, tzinfo=ZoneInfo("UTC")))
    monkeypatch.setattr(power_state, "_quiet", True)
    with patch.object(sched, "check_installed", return_value={}) as check:
        report = await sched.tick(force_check=True)
    check.assert_called_once()
    assert report["status"] == "checked"


@pytest.mark.asyncio
async def test_scheduled_update_waits_for_window_end_not_quiet_end(
    tmp_path: Path, monkeypatch
):
    from core import power_state

    sched = _quiet_scheduler(tmp_path, monkeypatch)
    utc = ZoneInfo("UTC")
    sched.save_state(
        {
            **sched.load_state(),
            "last_check_at": datetime(2026, 12, 3, 23, 40, tzinfo=utc).timestamp(),
        }
    )

    _set_clock(monkeypatch, datetime(2026, 12, 4, 23, 45, tzinfo=utc))
    power_state.set_quiet(True)
    power_state.set_window(True)
    with patch.object(sched, "check_installed", return_value={}) as check:
        await sched.tick()
    check.assert_not_called()

    power_state.set_quiet(False)
    with patch.object(sched, "check_installed", return_value={}) as check:
        report = await sched.tick()
    check.assert_not_called()
    assert report == {"status": "paused", "reason": "power_save"}

    power_state.set_window(False)
    _set_clock(monkeypatch, datetime(2026, 12, 5, 7, 30, tzinfo=utc))
    with patch.object(sched, "check_installed", return_value={}) as check:
        report = await sched.tick()
    check.assert_called_once()
    assert report["status"] == "checked"


@pytest.mark.asyncio
async def test_manual_check_in_quiet_mode_does_not_start_scheduled_apply(
    tmp_path: Path, monkeypatch
):
    from unittest.mock import AsyncMock

    from core import power_state

    sched = _quiet_scheduler(tmp_path, monkeypatch)
    monkeypatch.setattr(sched.settings, "update_apply_schedule", "daily")
    _set_clock(monkeypatch, datetime(2026, 12, 4, 23, 45, tzinfo=ZoneInfo("UTC")))
    power_state.set_quiet(True)
    apply = AsyncMock(return_value={"results": []})
    with (
        patch.object(sched, "check_installed", return_value={}) as check,
        patch.object(sched, "_apply_available", new=apply),
    ):
        report = await sched.tick(force_check=True)
    check.assert_called_once()
    apply.assert_not_called()
    assert report["status"] == "checked"
    assert (
        json.loads(sched.state_file.read_text(encoding="utf-8"))["deferred_apply"]
        is True
    )
