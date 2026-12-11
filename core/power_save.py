"""Quiet-hours power save: window check, idle detection and the quiet state machine."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

from core import power_hold, power_state
from core.homepage_queues import homepage_downloads
from core.homepage_status import now_playing
from core.maintenance import pause_reason
from core.settings import settings
from core.update_schedule import local_now, parse_hhmm

logger = logging.getLogger(__name__)

IDLE_MINUTES = 10


def in_window(now: datetime, start: str, end: str, days: str) -> bool:
    start_min = sum(a * b for a, b in zip(parse_hhmm(start), (60, 1)))
    end_min = sum(a * b for a, b in zip(parse_hhmm(end), (60, 1)))
    if start_min == end_min:
        return False
    allowed = {int(d) for d in days.split(",") if d.strip().isdigit()}
    minute = now.hour * 60 + now.minute
    if start_min < end_min:
        return start_min <= minute < end_min and now.weekday() in allowed
    # Window crosses midnight: the part after midnight belongs to yesterday's start day.
    if minute >= start_min:
        return now.weekday() in allowed
    if minute < end_min:
        return (now.weekday() - 1) % 7 in allowed
    return False


def activity_reason() -> str | None:
    if pause_reason():
        return "maintenance"
    if any(
        int(item.get("speed_bps") or 0) > 0
        for item in homepage_downloads()["downloads"]
    ):
        return "download"
    if now_playing("127.0.0.1"):
        return "playback"
    return None


class PowerSave:
    def __init__(self) -> None:
        self._idle_since: datetime | None = None
        self._idle_minutes = 0
        self._in_window = False
        self._blocked_reason: str | None = None
        self._held: dict[str, str] = {}
        self._releases = power_hold.releases
        self._lock = asyncio.Lock()

    def is_quiet(self) -> bool:
        return power_state.is_quiet()

    async def tick(self, now: datetime | None = None) -> None:
        async with self._lock:
            await self._tick(now)

    async def _tick(self, now: datetime | None = None) -> None:
        local = local_now(settings.timezone, now=now)
        self._in_window = settings.power_save_enabled and in_window(
            local,
            settings.power_save_start,
            settings.power_save_end,
            settings.power_save_days,
        )
        power_state.set_window(self._in_window)
        self._blocked_reason = None
        if not self._in_window:
            self._idle_since = None
            self._idle_minutes = 0
            await self._leave_quiet()
            return

        try:
            reason = await asyncio.to_thread(activity_reason)
        except Exception as exc:
            logger.warning("power save activity check failed: %s", type(exc).__name__)
            reason = "maintenance"
        if reason:
            self._blocked_reason = reason
            self._idle_since = None
            self._idle_minutes = 0
            await self._leave_quiet()
            return

        if self.is_quiet():
            if power_hold.releases != self._releases:
                # A backup, restore or update put held apps back; treat it as activity and re-hold after the idle wait.
                self._blocked_reason = "maintenance"
                self._idle_since = None
                self._idle_minutes = 0
                await self._leave_quiet()
                return
            # Already quiet with no activity: nothing to restore and nothing to re-hold.
            return
        if self._idle_since is None:
            self._idle_since = local
        # Elapsed time, not wall-clock difference: a DST fall-back would otherwise go negative.
        self._idle_minutes = int(
            (local.timestamp() - self._idle_since.timestamp()) // 60
        )
        if self._idle_minutes < IDLE_MINUTES:
            await self._restore_leftovers()
            return
        self._held = await power_hold.hold_all()
        self._releases = power_hold.releases
        power_state.set_quiet(True)

    async def _leave_quiet(self) -> None:
        await self._restore_leftovers()
        power_state.set_quiet(False)

    async def _restore_leftovers(self) -> None:
        try:
            result = await power_hold.restore_all()
        except Exception as exc:
            logger.warning("power save restore failed: %s", type(exc).__name__)
            # Keep the apps we know are held and mark them failed so the next pass retries.
            self._held = {app: "failed" for app in self._held}
            return
        self._held = {app: state for app, state in result.items() if state == "failed"}

    def status(self) -> dict[str, Any]:
        return {
            "enabled": settings.power_save_enabled,
            "quiet": self.is_quiet(),
            "in_window": self._in_window,
            "blocked_reason": self._blocked_reason,
            "idle_minutes": self._idle_minutes,
            "held": dict(self._held),
            "window": {
                "start": settings.power_save_start,
                "end": settings.power_save_end,
                "days": settings.power_save_days,
            },
        }


power_save = PowerSave()


async def power_save_loop(interval: float = 60.0) -> None:
    """Run the quiet-hours tick forever. A failed tick is logged and the loop keeps going."""
    while True:
        try:
            await power_save.tick()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("power save tick failed: %s", type(exc).__name__)
        await asyncio.sleep(interval)
