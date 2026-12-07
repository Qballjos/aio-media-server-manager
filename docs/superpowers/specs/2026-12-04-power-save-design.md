# Power save (quiet hours) design

Status: approved by the user in conversation on 2026-12-04. Work on `beta` only.

## Intent and why

The appliance should draw less power at night, when nothing is downloading or playing. The manager's own loops are light. Most idle disk and CPU wake-ups come from the managed apps (Plex and Jellyfin library scans and scheduled tasks, Sonarr and Radarr RSS sync and refresh, Prowlarr indexer polling). The goal is to stop generating that work during a quiet window, so the host (for example Unraid) can spin disks down on its own.

## Goals

- A Power save setting: on/off (default off), start and end time in the configured timezone, optional weekday selection.
- Quiet mode starts only when the appliance is idle; any activity ends it immediately.
- Manager loops run slower in quiet mode.
- Scheduled update checks and backups wait until the window ends.
- Per-app hold of periodic jobs, restored on exit.
- Settings card showing the schedule, "quiet now" status and the reason when blocked.

## Non-goals and anti-goals

- No disk standby commands (`hdparm`), no privileged container or device passthrough (Option C).
- No stopping or starting apps for power reasons (Option D).
- No Docker, compose or NAS template changes.
- Never touch media libraries.
- Failure mode to avoid: an app left stuck in held state after a crash or restart.

## Constraints

- Single-appliance architecture. Routes in `api/routers/`, shared logic in `core/`, app-specific behavior in `applications/` and `core/integrations/`.
- Settings persisted like the update and backup schedules (`core/settings.py` `_PERSISTED_KEYS`, env var aliases).
- Follow `DESIGN.md` and shared controls in `frontend/src/style.css`; translations in en, nl, de and fr.
- Credentials never logged or returned by the API.

## Approaches considered

- A: Quiet the manager only. Small, but does not help disks.
- B: A plus a night schedule for the apps. Chosen.
- C: B plus the appliance spinning disks down itself. Needs privileges and can fight Unraid's own spin-down.
- D: Stop idle apps. Biggest behavior change and hardest wake-up logic.

The user picked B.

## Design

- `core/power_save.py`: one loop in the style of `core/update_schedule.py`. Computes "in window", checks idleness, enters and leaves quiet mode, and exposes status. Routes under `/api/power-save` in a new router.
- Idle check inputs: active downloads from the client adapters, active Plex and Jellyfin streams from `core/integrations/sessions.py`, install, update or backup activity from `core/maintenance.py`. A stream or download during the window ends quiet mode at once.
- Slow loops in quiet mode (the values are initial calls): notifications 60s to 5 min, restart watcher 1s to 5s, VPN isolation check 5s to 30s, timed-pause resume check 30s to 2 min. Crash restarts still happen, with a small added delay. Implementation: loops read their interval from a shared helper instead of a constant.
- Deferral: `update_schedule` and the backup scheduler skip while quiet mode is active; they run after the window ends.
- App hold: each supported app adapter gets hold and restore hooks that use the app's own API or settings. Targets: Plex scheduled scans and maintenance window; Jellyfin scheduled library scans and tasks; Sonarr and Radarr RSS sync and periodic refresh; Prowlarr indexer polling. Exact API calls are to be verified during implementation. An app that cannot be held cleanly is skipped and shown as "not supported".
- Safety: the original value of every changed app setting is saved to a state file under `AMM_CONFIG_DIR` before the change. Restore runs on window end, on activity, on shutdown, and on startup (to repair a crash).
- UI: Settings card with enable switch, times, weekdays, live status and block reason.

## Decisions left to the builder

- Exact slow-loop intervals and the helper used to share them.
- Exact API endpoints per app, once verified; which apps ship in the first cut if one proves unsafe to hold.
- Layout details of the settings card within `DESIGN.md`.

## Verification

Backend unit tests for window logic, idle gating, hold and restore (including crash repair), and loop interval selection. Frontend unit tests where applicable and the frontend build. No browser walkthroughs unless asked (user's lean-verification preference). Report which app hold hooks were verified only against mocks versus a real app.

## As built (2026-12-07)

Decisions taken during implementation, with the reason where it is not obvious.

- Holds: Sonarr and Radarr `rssSyncInterval = 0`; Jellyfin `RefreshLibrary` task triggers cleared and restored; Plex `ScheduledLibraryUpdatesEnabled = false`, only when the server's own preferences report it; Prowlarr not supported. Tested against mocks only.
- Not held: Sonarr and Radarr periodic refresh (no setting); the Plex maintenance window (setting names not confirmed in official docs, and it can only be moved); other Jellyfin tasks (a daily-trigger task inside the window would never run).
- The appliance's own Plex defaults already set scheduled library updates off, so the Plex hold changes nothing unless the operator turned them on. Newer Plex servers that replaced the setting show "not supported".
- Originals are saved before the change; a second hold never overwrites them.
- Shutdown restore runs in the process supervisor before apps stop (under `main.py` the API lifespan does not run on SIGTERM), capped at 5 seconds. Startup repair covers a miss.
- Backups, backup restores and app updates restore held settings first, so snapshots never capture them. Quiet mode then ends and can start again after the idle wait.
- A scheduled job that falls due while quiet is remembered and runs after the window ends, including slots between the window start and midnight.
- No Compose or NAS template changes; the `AMM_POWER_SAVE_*` variables are documented in `.env.example` and `docs/ADVANCED*.md`.
- The setting has its own "Power save" section under Settings, Maintenance.
