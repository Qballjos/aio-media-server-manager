# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

AIO Media Server Manager is a self-hosted media appliance: **one** Docker container (or one native Linux service) that installs, supervises and wires together a catalog of media apps (Sonarr, Radarr, qBittorrent, Jellyfin, Plex, …) behind a single dashboard. Managed apps are child processes, never per-app containers. Backend is Python/FastAPI; frontend is Vue 3 + Vite.

Read `AGENTS.md` (workflow defaults) and `CONTRIBUTING.md` (architecture rules, runtime pins, release policy) before implementing. Also `docs/testing.md` when choosing checks, `DESIGN.md` before UI work, `docs/release-readiness.md` before claiming platform support.

## Commands

From the repository root:

```bash
# Install
poetry install
npm --prefix frontend ci

# Backend tests. Point the data dirs at temp paths (as CI does); the defaults are /config, /downloads, /media.
export AMM_CONFIG_DIR=$(mktemp -d) AMM_DOWNLOAD_DIR=$(mktemp -d) AMM_MEDIA_DIR=$(mktemp -d)
poetry run pytest -q
poetry run pytest -q tests/test_auth.py                 # one file
poetry run pytest -q tests/test_auth.py -k "<name>"     # one test

poetry run ruff check core api applications tests scripts/e2e_server.py

# Frontend. preview and test:e2e need a Python with the backend deps; set this unless ./.venv exists.
export E2E_PYTHON="$(poetry env info --executable)"
npm --prefix frontend test                              # node:test, tests/*.test.mjs
(cd frontend && node --test tests/home-grid.test.mjs)   # one file
npm --prefix frontend run build
npm --prefix frontend run dev                           # :5173, proxies /api and /health to :8080
npm --prefix frontend run preview                       # populated demo on :4173 (demo / LocalPreview123!)

# Browser journeys (build first; one-time: cd frontend && npx --no-install playwright install chromium)
npm --prefix frontend run test:e2e -- --project=desktop --grep "first installation"
npm --prefix frontend run test:webkit                   # synthetic layout and poster checks

# Real appliance in Docker, data in .docker-test/
./scripts/test-env.sh up | logs | ps | down
```

Ruff only selects `E9,F63,F7,F82` (syntax errors, undefined names), so a clean run says little. CI runs pytest on Python 3.11, 3.12 and 3.14: code must stay 3.11-compatible although the image runs 3.14.

Run only the checks and browser journeys the change affects. Playwright journeys run the real routers against synthetic app adapters (`scripts/e2e_server.py`), so they are not evidence that a real child app or NAS works. Catalog installs only work on Linux.

## Architecture

### Layers

- `api/routers/` – HTTP only, one module per area.
- `core/` – shared logic: supervisor, installer, auth, VPN, backups, updater, Home widgets.
- `core/integrations/` – API clients for the child apps, plus the wiring engine (`engine.py`) and lifecycle orchestration (`lifecycle.py`).
- `applications/` – one plugin per catalog app: an `AppManifest` plus install and launch behavior on top of `BaseApplication` (`ArrApplication` for Servarr apps). The catalog is `PLUGIN_CLASSES` in `applications/catalog.py`; adding to it needs an explicit product decision. App-specific install and launch behavior belongs here.

### Startup

`main.py` validates storage and runs uvicorn in a thread. The real boot is the lifespan in `api/app.py`: it prints the first-run setup token, then starts apps in the background so the dashboard answers immediately. Order: VPN → FlareSolverr/qBittorrent/SABnzbd → Prowlarr → everything else → full wiring, with the Cloudflare tunnel last. The same function starts the long-running loops (power save, VPN isolation, update scheduler, paused-download resume, notifications).

### App lifecycle

`ProcessSupervisor.get()` (singleton) owns every child process: restart backoff, crash-loop detection, reclaiming leftover processes. After an install, `finalize_application_install` runs: start → wait healthy → read API key → apply the shared admin login (Servarr) → `run_full_wiring`. Install progress is in-memory (`core/install_jobs.py`). Updates (`core/updater.py`) snapshot, reinstall, health check and roll back on failure. `core/defaults/` applies best-practice settings to installed apps and records them in a ledger (`docs/design/best-practice-defaults.md`).

Apps in `VPN_TUNNELED_APPS` (qBittorrent, Prowlarr, FlareSolverr, Shelfmark) must not start without a working tunnel and kill switch while the VPN is enabled; call `vpn_manager.assert_can_start_tunneled_app` on any new start path. Usenet clients stay off the VPN. `core/vpn.py` is the public entry point for the `vpn_*` modules.

### Auth

There is no global auth middleware or router dependency. `SetupGateMiddleware` closes `/api` only until the first admin exists; after that **each handler must authenticate itself** with `auth_manager.authenticate_request` (admin) or `authenticate_member_request` (media-user accounts). `authenticate_request` also accepts TV and Homey bearer tokens, limited to path allowlists in `core/tv_devices.py` and `core/homey_connections.py`. Browser sessions are an HttpOnly cookie plus an `X-CSRF-Token` header on mutating requests. The OpenAPI docs are off unless `AMM_API_DOCS=1`. There is no CORS, and the CSP in `api/app.py` must be extended for any new external resource.

A new router has to be registered in `create_app()`, and also in `scripts/e2e_server.py` if a browser journey needs it. In tests, use the `signed_in` or `admin_session` fixtures from `tests/conftest.py`.

### State

No database. Everything is files under `AMM_CONFIG_DIR`. `core/settings.py` exposes a `settings` singleton: `AMM_*` env vars plus UI-editable keys persisted to `amm_config.json`. A new persisted setting touches `_PERSISTED_KEYS`, `_PERSISTED_ENV` and `as_serialisable_dict`; keys in `_FILE_WINS_KEYS` let the saved file override the env var, others the reverse.

Credentials go in the encrypted `secret_store` (`core/crypto.py`). For files holding credentials use `write_private_text` (`core/file_io.py`); for files in child-app-writable directories use `read_text_nofollow` / `write_text_nofollow` (`core/storage.py`) to avoid following symlinks.

### Frontend

- No Pinia. Components sit flat in `frontend/src/`, with `composables/` and `settings/`.
- The router (hash history) renders empty components; `App.vue` picks the panel from `route.name`, and also switches between sign-in, member view, wizard and dashboard.
- All API calls go through `src/api.js` (handles CSRF and 401s).
- i18n: the English string **is** the key. Add `[nl, de, fr]` for it in `src/i18n/locales/table.js`; `vite-plugin-locales.js` builds one lazy chunk per language. Format dates with `regionLocale()`, not the UI language.
- Shared controls (`.ui-input`, `.ui-btn*`, `.ui-switch`) live in `src/style.css`; dropdowns use `UiSelect.vue`. Don't restyle them in scoped SFC styles.

## Constraints

- No Debrid functionality or cloud remotes.
- Uninstall, backup and restore must never delete media libraries.
- Never log or return secrets (the one-time setup token in the startup log is the deliberate exception).
- Runtime pins (Node 22, Python 3.14 manager / 3.13 child apps, JRE 25, cloudflared) are intentional; see `CONTRIBUTING.md` before touching them. Outdated child app versions are not a bug.
- Changes to env vars, ports or Settings must update `.env.example`, the Compose files, `deploy/synology/`, `deploy/unraid.xml` and the docs together.
- No `ffmpeg` Debian package (jellyfin-ffmpeg provides it), and no Chromium/Xvfb on arm64.

### NAS compatibility

Check changes to networking, processes, privileges, paths, packages or Docker against all three (details in `.cursor/rules/nas-compatibility.mdc`):

- **Unraid**: PUID/PGID often `99:100`, paths under `/mnt/user`.
- **Synology DSM**: no kernel WireGuard (uses `wireguard-go`); iptables often lacks `addrtype`, `comment` and `owner` matches.
- **TrueNAS SCALE** (not CORE): apps uid often `568`; downloads and media on one dataset for hardlinks.

If an optional kernel feature is missing, log a warning and keep the tunnel up. If a change can't work on one platform, say so.

## Branches and releases

- All work goes on `beta` or a branch cut from `origin/beta`, never `main`. Test and build only on a `beta`-based checkout; the live appliance runs the beta image.
- Pushing to `beta` publishes `:nightly`. Pushing image-affecting changes to `main` publishes a **stable release**; do that only on an explicit request.
- AI assistant features (MCP, external LLM APIs) must not land on `beta`.
