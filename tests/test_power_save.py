import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from core import power_hold, power_save, power_state
from core.power_save import PowerSave, activity_reason, in_window
from core.settings import settings

NIGHT = datetime(2026, 12, 4, 2, 0)  # Friday, inside the default 01:00-07:00 window
ALL_DAYS = "0,1,2,3,4,5,6"


@pytest.fixture(autouse=True)
def _reset_quiet():
    power_state.set_quiet(False)
    yield
    power_state.set_quiet(False)


@pytest.fixture
def window(monkeypatch):
    """Enable power save with a 01:00-07:00 window on every day."""
    monkeypatch.setattr(settings, "power_save_enabled", True)
    monkeypatch.setattr(settings, "power_save_start", "01:00")
    monkeypatch.setattr(settings, "power_save_end", "07:00")
    monkeypatch.setattr(settings, "power_save_days", ALL_DAYS)
    return settings


@pytest.fixture
def calls(monkeypatch):
    """Fake power_hold that records calls and what power_state reported at the time."""
    log = {"hold": 0, "restore": 0, "quiet_during_restore": []}

    async def hold_all():
        log["hold"] += 1
        return {"jellyfin": "held"}

    async def restore_all():
        log["restore"] += 1
        log["quiet_during_restore"].append(power_state.is_quiet())
        return {}

    monkeypatch.setattr(power_hold, "hold_all", hold_all)
    monkeypatch.setattr(power_hold, "restore_all", restore_all)
    return log


@pytest.fixture
def idle(monkeypatch):
    """No activity anywhere unless a test overrides it."""
    state = {"reason": None}
    monkeypatch.setattr(power_save, "activity_reason", lambda: state["reason"])
    return state


def test_window_same_day():
    assert in_window(datetime(2026, 12, 4, 2, 0), "01:00", "07:00", ALL_DAYS)
    assert not in_window(datetime(2026, 12, 4, 8, 0), "01:00", "07:00", ALL_DAYS)


def test_window_crosses_midnight():
    assert in_window(datetime(2026, 12, 4, 2, 0), "23:00", "06:00", ALL_DAYS)
    assert not in_window(datetime(2026, 12, 4, 12, 0), "23:00", "06:00", ALL_DAYS)


def test_window_start_equals_end_is_off():
    assert not in_window(datetime(2026, 12, 4, 2, 0), "03:00", "03:00", ALL_DAYS)


def test_window_days_use_start_day():
    # Friday 23:00 - 06:00: Saturday 02:00 belongs to the Friday window.
    friday_only = "4"
    assert in_window(datetime(2026, 12, 5, 2, 0), "23:00", "06:00", friday_only)
    assert not in_window(datetime(2026, 12, 5, 23, 30), "23:00", "06:00", friday_only)


async def test_tick_enters_quiet_when_idle(window, idle, calls):
    ps = PowerSave()
    await ps.tick(NIGHT - timedelta(minutes=10))
    await ps.tick(NIGHT)
    assert ps.is_quiet()
    assert power_state.is_quiet()
    assert ps.status()["held"] == {"jellyfin": "held"}
    assert calls["hold"] == 1


async def test_tick_blocked_by_activity_sets_reason(window, idle, calls):
    idle["reason"] = "download"
    ps = PowerSave()
    await ps.tick(NIGHT)
    status = ps.status()
    assert not status["quiet"]
    assert status["blocked_reason"] == "download"
    assert status["idle_minutes"] == 0


async def test_activity_during_quiet_restores(window, idle, calls):
    ps = PowerSave()
    await ps.tick(NIGHT - timedelta(minutes=10))
    await ps.tick(NIGHT)
    assert ps.is_quiet()

    idle["reason"] = "playback"
    await ps.tick(NIGHT + timedelta(minutes=1))

    assert not ps.is_quiet()
    assert ps.status()["blocked_reason"] == "playback"
    # Restore must run before quiet is cleared.
    assert calls["quiet_during_restore"][-1] is True


async def test_disable_while_quiet_restores(window, idle, calls, monkeypatch):
    ps = PowerSave()
    await ps.tick(NIGHT - timedelta(minutes=10))
    await ps.tick(NIGHT)
    assert ps.is_quiet()

    monkeypatch.setattr(settings, "power_save_enabled", False)
    await ps.tick(NIGHT + timedelta(minutes=1))

    assert not ps.is_quiet()
    assert ps.status()["blocked_reason"] is None
    assert calls["quiet_during_restore"][-1] is True


async def test_requires_ten_idle_minutes_before_quiet(window, idle, calls):
    ps = PowerSave()
    await ps.tick(NIGHT)
    await ps.tick(NIGHT + timedelta(minutes=9))
    assert not ps.is_quiet()
    assert ps.status()["idle_minutes"] == 9

    await ps.tick(NIGHT + timedelta(minutes=10))
    assert ps.is_quiet()


async def test_activity_blip_resets_idle_clock(window, idle, calls):
    ps = PowerSave()
    await ps.tick(NIGHT)
    idle["reason"] = "download"
    await ps.tick(NIGHT + timedelta(minutes=5))
    idle["reason"] = None
    await ps.tick(NIGHT + timedelta(minutes=6))
    await ps.tick(NIGHT + timedelta(minutes=12))
    assert not ps.is_quiet()
    await ps.tick(NIGHT + timedelta(minutes=16))
    assert ps.is_quiet()


async def test_seeding_item_is_not_activity(window, calls, monkeypatch):
    monkeypatch.setattr(power_save, "pause_reason", lambda: None)
    monkeypatch.setattr(power_save, "now_playing", lambda host: [])
    monkeypatch.setattr(
        power_save,
        "homepage_downloads",
        lambda: {"downloads": [{"speed_bps": 0, "status": "seeding"}]},
    )
    assert activity_reason() is None


def test_scaled_returns_quiet_value_only_when_quiet():
    assert power_state.scaled(60.0, 300.0) == 60.0
    power_state.set_quiet(True)
    assert power_state.scaled(60.0, 300.0) == 300.0


async def test_failed_restore_marks_known_apps_failed(window, idle, calls, monkeypatch):
    ps = PowerSave()
    ps._held = {"jellyfin": "held", "sonarr": "held"}

    async def broken():
        raise RuntimeError("api down")

    monkeypatch.setattr(power_hold, "restore_all", broken)
    idle["reason"] = "playback"
    await ps.tick(NIGHT)
    assert ps.status()["held"] == {"jellyfin": "failed", "sonarr": "failed"}


async def test_activity_check_error_counts_as_maintenance(window, calls, monkeypatch):
    def broken():
        raise RuntimeError("probe failed")

    monkeypatch.setattr(power_save, "activity_reason", broken)
    ps = PowerSave()
    await ps.tick(NIGHT - timedelta(minutes=10))
    await ps.tick(NIGHT)
    assert not ps.is_quiet()
    assert ps.status()["blocked_reason"] == "maintenance"


async def test_quiet_survives_dst_fall_back(window, idle, calls, monkeypatch):
    # 2026-11-01 in New York: 01:20 EDT is 05:20 UTC, and 01:10 EST is 06:10 UTC (second 01:xx hour).
    monkeypatch.setattr(settings, "timezone", "America/New_York")
    ps = PowerSave()
    await ps.tick(datetime(2026, 11, 1, 5, 20, tzinfo=timezone.utc))
    await ps.tick(datetime(2026, 11, 1, 5, 35, tzinfo=timezone.utc))
    assert ps.is_quiet()
    restores_before = calls["restore"]

    await ps.tick(datetime(2026, 11, 1, 6, 10, tzinfo=timezone.utc))
    assert ps.is_quiet()
    assert calls["restore"] == restores_before


async def test_power_save_loop_survives_a_failed_tick(monkeypatch):
    ticks = {"count": 0}
    sleeps = {"count": 0}

    async def tick():
        ticks["count"] += 1
        if ticks["count"] == 1:
            raise RuntimeError("boom")

    async def sleep(delay):
        assert delay == 60.0
        sleeps["count"] += 1
        if sleeps["count"] == 2:
            raise asyncio.CancelledError

    monkeypatch.setattr(power_save.power_save, "tick", tick)
    monkeypatch.setattr(power_save.asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        await power_save.power_save_loop()
    assert ticks["count"] == 2


async def test_manual_release_while_quiet_reholds_after_idle(window, idle, calls):
    ps = PowerSave()
    await ps.tick(NIGHT - timedelta(minutes=10))
    await ps.tick(NIGHT)
    assert ps.is_quiet()

    # A manual backup or update releases held apps through power_hold.
    await power_hold.release_for_maintenance()
    await ps.tick(NIGHT + timedelta(minutes=1))
    assert not ps.is_quiet()
    assert ps.status()["blocked_reason"] == "maintenance"
    assert not power_state.is_quiet()

    # Idle clock restarts, so the apps are held again only after the idle wait.
    await ps.tick(NIGHT + timedelta(minutes=2))
    await ps.tick(NIGHT + timedelta(minutes=11))
    assert not ps.is_quiet()
    await ps.tick(NIGHT + timedelta(minutes=12))
    assert ps.is_quiet()
    assert calls["hold"] == 2


async def test_tick_publishes_window_state(window, idle, calls):
    ps = PowerSave()
    await ps.tick(NIGHT)
    assert power_state.window_active() is True
    await ps.tick(datetime(2026, 12, 4, 12, 0))
    assert power_state.window_active() is False
