"""Scheduled catalog update checks and applies."""

from __future__ import annotations

import json
import asyncio
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from applications.catalog import ApplicationCatalog
from core.appliance_update import (
    APPLIANCE_NAME,
    _same_commit,
    check_appliance_image,
    running_appliance_identity,
)
from core.installer.github import GitHubRateLimitError, GitHubReleaseClient
from core.maintenance import pause_reason, update_in_progress
from core.power_state import is_quiet, window_active
from core.settings import Settings, settings
from core.supervisor import ProcessState, ProcessSupervisor
from core.updater import ApplicationUpdater

logger = logging.getLogger(__name__)

CHECK_SCHEDULES = frozenset({"off", "daily", "weekly", "monthly"})
APPLY_SCHEDULES = CHECK_SCHEDULES | {"same"}
_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})$")
_STATE_NAME = "update_schedule.json"


def _empty_state() -> dict[str, Any]:
    return {
        "last_check_at": None,
        "last_apply_at": None,
        "last_error": "",
        "available": [],
        "last_results": [],
        "appliance": running_appliance_identity(),
    }


def _zone(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo((tz_name or "UTC").strip() or "UTC")
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def local_now(tz_name: str, *, now: datetime | None = None) -> datetime:
    if now is not None:
        if now.tzinfo is None:
            return now.replace(tzinfo=_zone(tz_name))
        return now.astimezone(_zone(tz_name))
    return datetime.now(_zone(tz_name))


def parse_hhmm(value: str) -> tuple[int, int]:
    match = _TIME_RE.match((value or "04:00").strip())
    if not match:
        return 4, 0
    hour = min(23, max(0, int(match.group(1))))
    minute = min(59, max(0, int(match.group(2))))
    return hour, minute


def normalize_check_schedule(value: str) -> str:
    item = str(value or "off").strip().lower()
    return item if item in CHECK_SCHEDULES else "off"


def normalize_apply_schedule(value: str) -> str:
    item = str(value or "off").strip().lower()
    return item if item in APPLY_SCHEDULES else "off"


def schedule_due(
    *,
    schedule: str,
    last_at: float | None,
    now: datetime,
    hour: int,
    minute: int,
    weekday: int = 0,
    day_of_month: int = 1,
) -> bool:
    kind = normalize_check_schedule(schedule)
    if kind == "off":
        return False
    today_slot = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if now < today_slot:
        return False
    if kind == "weekly" and now.weekday() != int(weekday) % 7:
        return False
    if kind == "monthly" and now.day != max(1, min(28, int(day_of_month))):
        return False
    if last_at is None:
        return True
    last = datetime.fromtimestamp(last_at, tz=now.tzinfo)
    return last < today_slot


class UpdateScheduler:
    def __init__(self, app_settings: Settings | None = None) -> None:
        self.settings = app_settings or settings
        self.updater = ApplicationUpdater(app_settings=self.settings)
        self._operation_lock = asyncio.Lock()

    @property
    def state_file(self) -> Path:
        return Path(self.settings.config_dir) / _STATE_NAME

    def load_state(self) -> dict[str, Any]:
        if not self.state_file.is_file():
            return _empty_state()
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
        except Exception:
            return _empty_state()
        if not isinstance(data, dict):
            data = {}
        data.setdefault("last_check_at", None)
        data.setdefault("last_apply_at", None)
        data.setdefault("last_error", "")
        data.setdefault("available", [])
        data.setdefault("last_results", [])
        data.setdefault("appliance", running_appliance_identity())
        return data

    def save_state(self, data: dict[str, Any]) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def note_appliance_image(self) -> bool:
        """After the host recreated the container on a new image, report it once."""
        if not self.state_file.is_file():
            return False
        state = self.load_state()
        stored = (
            state.get("appliance") if isinstance(state.get("appliance"), dict) else {}
        )
        previous = str(stored.get("running_sha") or "")
        current = running_appliance_identity()
        running = str(current.get("running_sha") or "")
        if not previous or not running or _same_commit(previous, running):
            return False
        state["appliance"] = {
            **stored,
            **{k: current[k] for k in ("installed_version", "running_sha", "channel")},
        }
        self.save_state(state)
        from core.notifications import notify

        notify(
            "update_success",
            "Appliance updated",
            f"Now running {current['installed_version']}.",
            "info",
        )
        return True

    @staticmethod
    def _applied(outcome: dict[str, Any] | None) -> bool:
        """Updated, or found already current: either way the app no longer belongs in the update list."""
        if not outcome:
            return False
        return outcome.get("status") == "updated" or (
            outcome.get("status") == "skipped"
            and outcome.get("reason") == "already_current"
        )

    def forget_applied(self, name: str, outcome: dict[str, Any]) -> None:
        """Drop an app updated by hand (Catalog, Settings → Updates) from the list, as a scheduled apply does."""
        if not self._applied(outcome):
            return
        state = self.load_state()
        state["available"] = [
            item for item in state.get("available") or [] if item.get("name") != name
        ]
        self.save_state(state)

    def _refresh_github(self) -> None:
        from core.crypto import secret_store

        token = self.settings.github_token or secret_store.get_secret("github_token")
        self.updater.github = GitHubReleaseClient(token=token, max_rate_limit_wait=30)

    def public_status(self) -> dict[str, Any]:
        state = self.load_state()
        hour, minute = parse_hhmm(self.settings.update_time)
        now = local_now(self.settings.timezone)
        paused = pause_reason()
        check = normalize_check_schedule(self.settings.update_check_schedule)
        apply = normalize_apply_schedule(self.settings.update_apply_schedule)
        apply_kind = check if apply == "same" else apply
        available, appliance = self._sanitize_available(
            state.get("available") or [],
            state.get("appliance") or running_appliance_identity(),
        )
        return {
            "check_schedule": check,
            "apply_schedule": apply,
            "time": f"{hour:02d}:{minute:02d}",
            "weekday": int(self.settings.update_weekday) % 7,
            "day_of_month": max(1, min(28, int(self.settings.update_day_of_month))),
            "timezone": self.settings.timezone,
            "paused": bool(paused),
            "paused_reason": paused,
            "check_due": schedule_due(
                schedule=check,
                last_at=state.get("last_check_at"),
                now=now,
                hour=hour,
                minute=minute,
                weekday=self.settings.update_weekday,
                day_of_month=self.settings.update_day_of_month,
            ),
            "apply_due": schedule_due(
                schedule=apply_kind,
                last_at=state.get("last_apply_at"),
                now=now,
                hour=hour,
                minute=minute,
                weekday=self.settings.update_weekday,
                day_of_month=self.settings.update_day_of_month,
            ),
            "last_check_at": state.get("last_check_at"),
            "last_apply_at": state.get("last_apply_at"),
            "last_error": state.get("last_error") or "",
            "available": available,
            "appliance": appliance,
            "notify_enabled": check != "off",
        }

    def _sanitize_available(
        self,
        available: list[dict[str, Any]],
        appliance: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Drop stale appliance notices after the host already pulled that SHA."""
        running = str(running_appliance_identity().get("running_sha") or "")
        cleaned: list[dict[str, Any]] = []
        for item in available:
            if not isinstance(item, dict):
                continue
            if item.get("kind") == "appliance":
                latest = str(item.get("latest_sha") or "")
                if running and latest and _same_commit(running, latest):
                    continue
            cleaned.append(item)
        appliance_out = (
            dict(appliance)
            if isinstance(appliance, dict)
            else running_appliance_identity()
        )
        latest = str(appliance_out.get("latest_sha") or "")
        if running and latest and _same_commit(running, latest):
            appliance_out["update_available"] = False
        return cleaned, appliance_out

    def _skip_reason(self, plugin, supervisor: ProcessSupervisor) -> str | None:
        if not plugin.is_installed():
            return "not_installed"
        if supervisor.status(plugin.name) == ProcessState.CRASH_LOOP:
            return "crash_loop"
        return None

    def check_installed(self) -> dict[str, Any]:
        self._refresh_github()
        catalog = ApplicationCatalog(app_settings=self.settings)
        supervisor = ProcessSupervisor.get()
        available: list[dict[str, Any]] = []
        skipped: list[dict[str, str]] = []
        now_ts = datetime.now().timestamp()
        try:
            for plugin in catalog.all_plugins():
                reason = self._skip_reason(plugin, supervisor)
                if reason:
                    skipped.append({"name": plugin.name, "reason": reason})
                    continue
                info = self.updater.update_available(plugin)
                if info.get("update_available"):
                    info["kind"] = "catalog"
                    info["display_name"] = plugin.manifest.display_name
                    available.append(info)
        except GitHubRateLimitError as exc:
            state = self.load_state()
            state["last_error"] = str(exc)
            state["last_check_at"] = now_ts
            self.save_state(state)
            raise
        appliance = check_appliance_image(self.updater.github)
        if appliance.get("update_available"):
            available.append(appliance)
        state = self.load_state()
        state["last_check_at"] = now_ts
        state["last_error"] = ""
        state["available"] = available
        state["appliance"] = appliance
        self.save_state(state)
        return {
            "checked_at": now_ts,
            "available": available,
            "skipped": skipped,
            "appliance": appliance,
        }

    async def apply_available(self, names: list[str] | None = None) -> dict[str, Any]:
        async with self._operation_lock:
            return await self._apply_available(names)

    async def _apply_available(self, names: list[str] | None = None) -> dict[str, Any]:
        self._refresh_github()
        catalog = ApplicationCatalog(app_settings=self.settings)
        supervisor = ProcessSupervisor.get()
        wanted = {item.lower() for item in names} if names else None
        state = self.load_state()
        targets = state.get("available") or []
        results: list[dict[str, Any]] = []
        with update_in_progress():
            from core.power_hold import release_for_maintenance

            await release_for_maintenance()
            for item in targets:
                name = item.get("name")
                if not name or (wanted is not None and str(name).lower() not in wanted):
                    continue
                if (
                    item.get("kind") == "appliance"
                    or str(name).lower() == APPLIANCE_NAME
                ):
                    results.append(
                        {
                            "name": name,
                            "status": "skipped",
                            "reason": "appliance_host_pull",
                            "detail": item.get("apply_hint"),
                        }
                    )
                    continue
                if not catalog.has(name):
                    continue
                plugin = catalog.get(name)
                reason = self._skip_reason(plugin, supervisor)
                if reason:
                    results.append(
                        {"name": name, "status": "skipped", "reason": reason}
                    )
                    continue
                current = await asyncio.to_thread(self.updater.update_available, plugin)
                if not current.get("update_available"):
                    results.append(
                        {"name": name, "status": "skipped", "reason": "already_current"}
                    )
                    continue
                outcome = await self.updater.update(plugin)
                results.append(outcome)
        still_available = []
        for item in targets:
            name = item.get("name")
            match = next((row for row in results if row.get("name") == name), None)
            if self._applied(match):
                continue
            still_available.append(item)
        state = self.load_state()
        state["last_apply_at"] = datetime.now().timestamp()
        state["last_results"] = results
        state["available"] = still_available
        self.save_state(state)
        return {"applied_at": state["last_apply_at"], "results": results}

    async def tick(
        self, *, force_check: bool = False, force_apply: bool = False
    ) -> dict[str, Any]:
        async with self._operation_lock:
            return await self._tick(force_check=force_check, force_apply=force_apply)

    def _set_deferred(self, **flags: bool) -> None:
        # Only ever sets True. A fresh load keeps fields written by a concurrent check or apply.
        state = self.load_state()
        state.update(flags)
        self.save_state(state)

    def _clear_deferred(self, key: str) -> None:
        state = self.load_state()
        if state.pop(key, None) is not None:
            self.save_state(state)

    async def _tick(
        self, *, force_check: bool = False, force_apply: bool = False
    ) -> dict[str, Any]:
        paused = pause_reason()
        if paused and not force_check:
            return {"status": "paused", "reason": paused}
        hour, minute = parse_hhmm(self.settings.update_time)
        now = local_now(self.settings.timezone)
        state = self.load_state()
        check = normalize_check_schedule(self.settings.update_check_schedule)
        apply = normalize_apply_schedule(self.settings.update_apply_schedule)
        apply_kind = check if apply == "same" else apply
        due_check = schedule_due(
            schedule=check,
            last_at=state.get("last_check_at"),
            now=now,
            hour=hour,
            minute=minute,
            weekday=self.settings.update_weekday,
            day_of_month=self.settings.update_day_of_month,
        )
        due_apply = apply_kind != "off" and schedule_due(
            schedule=apply_kind,
            last_at=state.get("last_apply_at"),
            now=now,
            hour=hour,
            minute=minute,
            weekday=self.settings.update_weekday,
            day_of_month=self.settings.update_day_of_month,
        )
        deferred_check = check != "off" and bool(state.get("deferred_check"))
        deferred_apply = apply_kind != "off" and bool(state.get("deferred_apply"))
        # A job deferred during quiet hours runs after the window ends, not at the first non-quiet tick.
        held = is_quiet() or (window_active() and (deferred_check or deferred_apply))
        if not (force_check or force_apply):
            if held:
                flags = {
                    key: True
                    for key, due in (
                        ("deferred_check", due_check),
                        ("deferred_apply", due_apply),
                    )
                    if due
                }
                if flags:
                    self._set_deferred(**flags)
                return {"status": "paused", "reason": "power_save"}
            due_check = due_check or deferred_check
            due_apply = due_apply or deferred_apply
        elif held and not force_apply:
            # A manual check must not start a scheduled apply during quiet hours.
            if due_apply:
                self._set_deferred(deferred_apply=True)
            due_apply = False
        ran_check = False
        report: dict[str, Any] = {"status": "idle"}
        if force_check or due_check:
            self._clear_deferred("deferred_check")
            report.update(await asyncio.to_thread(self.check_installed))
            ran_check = True
            report["status"] = "checked"
        should_apply = force_apply or due_apply
        if should_apply:
            if paused:
                return {"status": "paused", "reason": paused, **report}
            self._clear_deferred("deferred_apply")
            if not ran_check and not (self.load_state().get("available") or []):
                report.update(await asyncio.to_thread(self.check_installed))
            applied = await self._apply_available()
            report["apply"] = applied
            report["status"] = (
                "applied" if applied.get("results") else report.get("status", "checked")
            )
        return report


scheduler = UpdateScheduler()


async def scheduler_loop() -> None:
    import asyncio

    from core.backup_jobs import backup_jobs

    try:
        await asyncio.to_thread(scheduler.note_appliance_image)
    except Exception:
        logger.exception("Appliance image change check failed")
    while True:
        await asyncio.sleep(60)
        try:
            await backup_jobs.tick()
        except Exception:
            logger.exception("Scheduled backup tick failed")
        try:
            from core.cloudflared_update import cloudflared_updater

            await cloudflared_updater.tick()
        except Exception:
            logger.exception("cloudflared update failed")
            from core.notifications import notify

            await asyncio.to_thread(
                notify,
                "update_failures",
                "cloudflared update failed",
                "The current version keeps running. See the appliance log.",
                "problem",
            )
        try:
            await scheduler.tick()
        except GitHubRateLimitError as exc:
            logger.warning("Scheduled update check hit GitHub rate limit: %s", exc)
            from core.notifications import notify

            await asyncio.to_thread(
                notify,
                "update_failures",
                "Update check failed",
                "GitHub API quota is exhausted. See Settings → Updates.",
                "problem",
            )
        except Exception:
            logger.exception("Scheduled update tick failed")
            from core.notifications import notify

            await asyncio.to_thread(
                notify,
                "update_failures",
                "Update check failed",
                "Open Settings → Updates to review the failure.",
                "problem",
            )
