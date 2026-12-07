from datetime import datetime, timedelta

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
