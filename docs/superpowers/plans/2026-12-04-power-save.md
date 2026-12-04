# Power Save (Quiet Hours) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A quiet-hours mode that slows the manager's loops, defers scheduled updates and backups, and holds the managed apps' periodic jobs while the appliance is idle.

**Architecture:** One new module `core/power_save.py` owns the window maths, the idle check and the enter/leave state machine, driven by one asyncio loop started next to the existing loops in `api/app.py`. App holds live in `core/power_hold.py` as small per-app hold/restore pairs, with originals saved to a state file so a crash is repaired on startup. A new `api/routers/power_save.py` exposes status, and a Settings card edits the schedule.

**Tech Stack:** Python, FastAPI, pytest, Ruff, Vue 3, vue-i18n.

**Spec:** `docs/superpowers/specs/2026-12-04-power-save-design.md`

## Global Constraints

- Work on `beta` only. Verification is backend unit tests, Ruff and the frontend build; no browser walkthroughs unless asked.
- Routes in `api/routers/`, shared logic in `core/`, app-specific hold logic only in `core/power_hold.py` (per app) using the existing client helpers in `core/integrations/`.
- Feature is off by default (`power_save_enabled=False`).
- Never touch media libraries; never log or return credentials.
- Settings persisted like the update/backup schedules (`_PERSISTED_KEYS`, env alias `AMM_POWER_SAVE_*`).
- Translations for new UI text go in `frontend/src/i18n/locales/table.js` for en, nl, de and fr.
- Manual backups and manual update checks are never blocked by quiet mode; only the scheduled paths defer.
- Slow-loop intervals (quiet): notifications 300s, restart watcher 5s, VPN isolation 30s, timed-pause resume 120s.

## Review Focus

- Window crossing midnight (start 23:00, end 06:00) must be in-window at 02:00 and out at 12:00.
- Start equal to end means the window is off (never quiet), not 24h.
- A stream or download starting mid-window ends quiet mode on the next tick and restores held apps.
- Crash mid-quiet: state file exists at startup, apps get restored before anything else.
- A hold that fails for one app must not stop the others, and a failed restore must keep that app in the state file for retry.
- Disabling the feature while quiet mode is active restores apps immediately.
- A download that blips on and off must not flap quiet mode: entering requires 10 continuous idle minutes (`IDLE_MINUTES = 10`); leaving on activity is immediate.
- Seeding, paused or completed torrents are not activity; only items with `speed_bps > 0` are.
- Repair after a crash must run only after apps are booted; leftover state entries are retried on every non-quiet tick and dropped for apps no longer installed.

---

### Task 1: Settings fields and API patch

**Files:**
- Modify: `core/settings.py` (fields, `_PERSISTED_KEYS`, `_PERSISTED_ENV`, public dict near line 414, validators)
- Modify: `api/routers/settings.py` (patch model near line 168, apply block near line 400)
- Test: `tests/test_settings_api.py`

**Interfaces:**
- Produces: settings attributes `power_save_enabled: bool = False`, `power_save_start: str = "01:00"`, `power_save_end: str = "07:00"`, `power_save_days: str = "0,1,2,3,4,5,6"` (weekday numbers the window starts on, Monday=0). Included in the public settings payload under the same names.

- [ ] **Step 1: Write the failing tests** in `tests/test_settings_api.py`: `test_power_save_defaults_off` (public settings show `power_save_enabled is False`, start `"01:00"`, end `"07:00"`), `test_power_save_patch_roundtrip` (PATCH all four fields, GET returns them), `test_power_save_rejects_bad_time` (`power_save_start="25:99"` returns 422/400 like the existing `update_time` handling), `test_power_save_rejects_bad_days` (`"1,9"` rejected).
- [ ] **Step 2: Run** `poetry run pytest tests/test_settings_api.py -k power_save -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the four fields, persistence and env aliases in `core/settings.py`, and the patch model fields plus apply block in `api/routers/settings.py`. Reuse `parse_hhmm` from `core/update_schedule.py` for time validation; validate days as a comma list of 0-6.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Commit** `feat(power-save): settings fields`.

### Task 2: Window, idle check and state machine

**Files:**
- Create: `core/power_state.py` (no imports from other `core` modules, so the loops can import it without cycles), `core/power_save.py`
- Test: `tests/test_power_save.py`

**Interfaces:**
- Consumes: Task 1 settings; `core.update_schedule.local_now`, `parse_hhmm`; `core.homepage_queues.homepage_downloads()`; `core.homepage_status.now_playing(host)`; `core.maintenance.pause_reason()`.
- Produces:
  - `core/power_state.py`: `set_quiet(value: bool) -> None`, `is_quiet() -> bool`, `scaled(base: float, quiet: float) -> float` (returns `quiet` when quiet else `base`).
  - `core/power_save.py`: `IDLE_MINUTES = 10`; `in_window(now: datetime, start: str, end: str, days: str) -> bool`
  - `activity_reason() -> str | None` (`"download"`, `"playback"`, `"maintenance"`, or None). Download activity means any item from `homepage_downloads()["downloads"]` with `speed_bps > 0` (items also carry `status`; seeding, paused and completed items have speed 0 and do not count). Playback means `now_playing("127.0.0.1")` is non-empty.
  - `class PowerSave` with `async tick(self, now: datetime | None = None) -> None`, `is_quiet(self) -> bool`, `status(self) -> dict` (keys `enabled`, `quiet`, `in_window`, `blocked_reason`, `idle_minutes`, `held` as `{app: "held"|"unsupported"|"failed"}`, `window`). `tick` enters quiet mode only after activity has been absent for `IDLE_MINUTES` continuous minutes while in-window; any activity, leaving the window or disabling the feature ends it at once. It calls `power_state.set_quiet`.
  - module-level `power_save = PowerSave()`.

- [ ] **Step 1: Write failing tests** in `tests/test_power_save.py`: `test_window_same_day`, `test_window_crosses_midnight` (23:00-06:00, true at 02:00, false at 12:00), `test_window_start_equals_end_is_off`, `test_window_days_use_start_day` (a Friday-night window still covers Saturday 02:00 when the days string has Friday), `test_tick_enters_quiet_when_idle` (monkeypatch `activity_reason` to None and the hold registry to a fake), `test_tick_blocked_by_activity_sets_reason`, `test_activity_during_quiet_restores`, `test_disable_while_quiet_restores`, `test_requires_ten_idle_minutes_before_quiet` (9 idle minutes: not quiet; 10: quiet), `test_activity_blip_resets_idle_clock`, `test_seeding_item_is_not_activity` (item with `speed_bps` 0 and status `"seeding"`).
- [ ] **Step 2: Run** `poetry run pytest tests/test_power_save.py -q`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `core/power_save.py`. The days check uses the date the window started (for a post-midnight time, yesterday's weekday). `activity_reason` runs the blocking calls through `asyncio.to_thread` inside `tick`. `tick` calls `power_hold.hold_all()` on entry and `power_hold.restore_all()` on exit; `status()["held"]` reflects the last result.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Commit** `feat(power-save): window, idle check, state machine`.

### Task 3: Per-app hold and restore with crash repair

**Files:**
- Create: `core/power_hold.py`
- Test: `tests/test_power_hold.py`

**Interfaces:**
- Produces:
  - `HOLDERS: dict[str, tuple[Callable[[], dict], Callable[[dict], None]]]` mapping app name to `(hold, restore)`; `hold()` returns the original values it changed, `restore(saved)` puts them back; a holder raises `NotSupported` when the app's API lacks the setting.
  - `class NotSupported(Exception)`
  - `async def hold_all() -> dict[str, str]` (per app `"held"`, `"unsupported"` or `"failed"`; only running and installed apps are touched)
  - `async def restore_all() -> dict[str, str]` (an app whose restore fails stays in the state file)
  - `async def repair_on_startup() -> None` (restores anything left in the state file)
  - state file `power_save_held.json` under `AMM_CONFIG_DIR`, written before the first change per app.
- Holders. The controller verifies the exact endpoints and parameter names against the official docs before dispatching this task and writes them into the task brief; anything unverified raises `NotSupported`. Targets: `sonarr` and `radarr` set `rssSyncInterval` to 0 via `servarr_config_read` / `servarr_config_apply` on section `indexer`; `jellyfin` removes scheduled library-scan triggers via `/ScheduledTasks` and restores them; `plex` turns off scheduled library updates and holds its maintenance (butler) window via its prefs API, restoring the old values; `prowlarr` is `NotSupported` unless a setting is found.

- [ ] **Step 1: Write failing tests** with fake holders and `tmp_path` config dir: `test_hold_saves_originals_before_change` (state file exists even if hold raises midway), `test_failed_hold_does_not_stop_others`, `test_unsupported_reported`, `test_failed_restore_stays_in_state_file`, `test_repair_on_startup_restores_leftover_state`, `test_sonarr_holder_sets_interval_zero_and_restores` (mock `requests` with the existing test helpers; assert PUT bodies).
- [ ] **Step 2: Run** `poetry run pytest tests/test_power_hold.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `core/power_hold.py`. Resolve running apps with the same helpers `core/downloads_pause.py` `_clients` uses. Write the state file with `write_text_nofollow`.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Commit** `feat(power-save): per-app hold with crash repair`.

### Task 4: Wire the loop, slow the loops, defer scheduled jobs

**Files:**
- Modify: `api/app.py` (in `_boot_apps`, start `power_save_loop` and call `repair_on_startup()` only after `_boot_apps_in_order()` returns, because apps are not up before that; on shutdown call `restore_all()` before the supervisor stops the child apps, checking the lifespan teardown order first). The loop also retries leftover state entries on every non-quiet tick and drops entries for apps no longer installed.
- Modify: `core/power_save.py` (add `async power_save_loop(interval: float = 60.0)`)
- Modify: `core/notifications.py` (`CHECK_SECONDS` uses at lines ~1280 and 1295), `core/supervisor.py:561`, `core/integrations/lifecycle.py:297`, `core/downloads_pause.py:134` (use `scaled(base, quiet)`)
- Modify: `core/update_schedule.py` (`_tick` scheduled branch) and `core/backup_jobs.py` (scheduled `due`/tick path near line 316)
- Test: `tests/test_power_save.py`, `tests/test_update_schedule.py`, `tests/test_backups.py`

**Interfaces:**
- Consumes: `core.power_state.scaled` and `is_quiet` from Task 2 (loops import only `core.power_state`, never `core.power_save`).
- Produces: scheduled update/backup ticks return `{"status": "paused", "reason": "power_save"}` while quiet; `force_check`/`force_apply` and manual backups are unaffected (do not add the reason to `core.maintenance.pause_reason`, which also blocks manual actions).

- [ ] **Step 1: Write failing tests**: `test_scaled_returns_quiet_value_only_when_quiet`, `test_scheduled_update_tick_defers_in_quiet_mode` and `test_force_check_runs_in_quiet_mode` in `tests/test_update_schedule.py`, `test_scheduled_backup_defers_but_manual_runs` in `tests/test_backups.py`, `test_deferred_job_runs_after_window` (after quiet ends, `schedule_due` still reports due since `last_at` is older than today's slot).
- [ ] **Step 2: Run** `poetry run pytest tests/test_power_save.py tests/test_update_schedule.py tests/test_backups.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the loop (tick, swallow and log exceptions, never die), the four interval substitutions using the quiet values from Global Constraints, the two deferral checks, and the startup/shutdown wiring.
- [ ] **Step 4: Run** the same command plus `poetry run pytest -q tests/test_downloads_pause.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(power-save): loop wiring, slower loops, deferred jobs`.

### Task 5: Status route, Settings card, translations, docs

**Files:**
- Create: `api/routers/power_save.py`; register it where other routers are included in `api/app.py`
- Create: `frontend/src/settings/SettingsPowerSave.vue`; mount it in `frontend/src/SettingsPanel.vue` next to `SettingsUpdates`
- Modify: `frontend/src/i18n/locales/table.js`, `docs/ADVANCED.md` (short section)
- Test: `tests/test_api_endpoints.py` (route), frontend unit test beside existing settings tests if one pattern exists

**Interfaces:**
- Consumes: `power_save.status()`; settings fields from Task 1; the `inject('settings')` pattern (`form`, `patchSettings`) used by `SettingsUpdates.vue`.
- Produces: `GET /api/power-save/status` returning the `status()` dict, behind the same auth as other settings routes.

- [ ] **Step 1: Write failing test** `test_power_save_status_requires_auth_and_returns_shape` in `tests/test_api_endpoints.py`.
- [ ] **Step 2: Run** `poetry run pytest tests/test_api_endpoints.py -k power_save -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the router and the card: enable switch, start/end time, weekday toggles, live status line with `blocked_reason` and per-app held/unsupported list. Reuse shared controls from `frontend/src/style.css` and `UiSelect`; follow `DESIGN.md`. Add the new strings in en, nl, de and fr.
- [ ] **Step 4: Run** `poetry run pytest -q`, `poetry run ruff check core api applications tests scripts/e2e_server.py`, `npm --prefix frontend test`, `npm --prefix frontend run build`. Expected: all pass.
- [ ] **Step 5: Commit** `feat(power-save): status route, settings card, docs`.
