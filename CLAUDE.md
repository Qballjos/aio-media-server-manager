## 1. Project Overview & Goal

**AIO Media Server Manager** is a self-hosted media appliance. A single Docker container or native Linux service installs, supervises, and connects selected media applications, download clients, and library folders through one dashboard.

The target use case is operating a self-hosted media stack on Linux `amd64` or `arm64`, including NAS deployments such as Unraid. macOS and Windows serve as development and Docker hosts.

The current activity is handing the project over to Claude Code. The current product milestone and its acceptance criteria were not supplied.

Git state at last inspection: branch `codex/debian13` (tracking `origin/codex/debian13`), HEAD `ee80888`. Other local branches: `main`, `beta`, `ai`, `codex/plex-reused-pid`.

## 2. Tech Stack & Environment

| Area | Established stack and constraints |
| --- | --- |
| Backend | Python, FastAPI, and Poetry. Backend tests use pytest and pytest-asyncio. Python linting uses Ruff. |
| Frontend | Vue 3, Vite, Vue Router, and vue-i18n. Frontend commands use npm. Browser journeys use Playwright, with focused WebKit scripts also documented. |
| Deployment | Single Docker container or native Linux service. Target architectures are Linux `amd64` and `arm64`, with Unraid compatibility. macOS and Windows support development and Docker workflows. Native catalog installs run on Linux. |
| Runtime versions | Verified in `Dockerfile`: manager on Python 3.14 (`python:3.14-slim-trixie`, Debian 13), separate Python 3.13 child runtime (`AMM_CHILD_PYTHON`), Node 22 (frontend build and Seerr), JRE 25, Go 1.26 (WireGuard build). `pyproject.toml` declares `>=3.11,<4.0`. Rationale for pins is in `CONTRIBUTING.md`; consult it before changing versions. |
| Database and persistence | No central database was confirmed. State lives under `AMM_CONFIG_DIR` (default `/config`) as JSON files and an encrypted secret store, with settings handled in `core/settings.py`. See `LOCAL_NOTES.md` for details. |

## 3. Architecture & Key Files

Paths are relative to the repository root.

| Path | Responsibility |
| --- | --- |
| `AGENTS.md` | Project workflow defaults, architecture guardrails, and verification commands. |
| `CONTRIBUTING.md` | Authoritative architecture rules, runtime pins, deployment compatibility, and release policy. Read before implementation. |
| `main.py` | Entry point. Runs uvicorn (`api.app:app`, default port 8080) in a background thread alongside the asyncio supervisor. |
| `api/app.py`, `api/routers/` | FastAPI app and route handlers, one module per area (auth, settings, applications, backups, vpn, cloudflare, and so on). |
| `core/` | Shared lifecycle, installation, and storage logic. |
| `applications/` | Application-specific adapters. Keep app-specific behavior in the corresponding adapter. |
| `frontend/` | Vue dashboard, routing, and localization. |
| `frontend/src/style.css` | Shared UI controls and styles to reuse. |
| `DESIGN.md` | Design conventions to read before UI work. |
| `docs/testing.md` | Verification procedures and browser journey guidance. |
| `docs/release-readiness.md` | Platform readiness guidance. |
| `.env.example`, Compose files, and NAS templates | Deployment configuration to check together with relevant documentation when changing environment variables, ports, or Settings. |
| `scripts/test-env.sh` | Real-appliance test environment with `up`, `logs`, and `down` subcommands. |
| `scripts/e2e_server.py` | Browser-test server script included in the documented Ruff command. |

The dashboard is the operator interface. The backend separates HTTP routing, shared appliance logic, and application-specific behavior. Managed applications run as processes within the appliance. Specific request paths, process supervision internals, and persistence flows were not established in the handoff.

## 4. Current State & Completed Work

The supplied project instructions describe an existing FastAPI backend, Vue dashboard, application adapter structure, and backend, frontend, browser, and appliance verification workflows. They do not establish which user-facing flows currently pass.

AI work lives only on the local `ai` branch (MCP plus external Claude, ChatGPT and Gemini APIs) and must not land on `beta` or `codex/debian13`. The uncommitted work on `codex/debian13` covers Home widget glass styling (CSS, `AppearancePreview.vue`, `DESIGN.md`, plus a Playwright journey) and a test-suite trim (deduplicated backend tests, and Pixel 7 journeys limited to `@mobile` tags). `CLAUDE.md` itself is untracked.

## 5. Known Bugs, Blockers & Technical Debt

- The handoff identified no specific product defect, incomplete feature, failing check, or active release blocker. Current defect and backlog status are unknown.
- The installed Unslop version requires React and Tailwind. This project uses Vue, so Impeccable is the active UI workflow. Reassess compatibility if a suitable Unslop version becomes available or the user explicitly requests it.

## 6. Architectural Decisions & Constraints

- Preserve the single-appliance architecture. Supervise managed applications as processes. Per-app Docker containers, Debrid functionality, and cloud remotes are out of scope.
- Keep HTTP routes in `api/routers/`, shared behavior in `core/`, and application-specific behavior in `applications/`.
- Preserve media libraries during uninstall, backup, and restore. Keep credentials out of logs, API responses, screenshots, and documentation examples.
- Check `.env.example`, Compose files, NAS templates, and relevant documentation together for environment variable, port, and Settings changes. Preserve Linux and Unraid compatibility and retain intentional runtime pins.
- Preserve the Vue 3 and Vite architecture, existing themes, responsive behavior, and translation conventions. Reuse shared controls and follow `DESIGN.md`. Use Impeccable in Operate mode for UI work and verify relevant desktop and mobile behavior. Use `vue-patterns` for applicable Vue changes. Adding Pinia or Nuxt requires a project need independent of skill examples.
- Use the smallest clear change that covers affected callers, fixtures, and documentation. Add focused regression coverage when it protects meaningful behavior. Keep durable project defaults in `AGENTS.md` and record lasting decisions in the relevant authoritative document.
- Apply task-specific workflows where relevant. Use `security-review` for changes to trust boundaries, `docker-patterns` for container and installation changes, `python-testing` for meaningful pytest work, and `e2e-testing` for Playwright coverage or browser regressions. The supplied workflow calls for Context7 on dependency-specific questions when available, with official sources as fallback. Resolve the library ID first, match installed versions where possible, and exclude secrets and proprietary source code from queries.
- A push to `main` that changes image contents triggers a stable release; documentation-only pushes only republish the website. Use `beta` for requested nightly work. Promotion to `main` requires an explicit request for a stable release. Local edits carry no publication authorization.
- All changes and new code go on `beta` (or a branch cut from `origin/beta`), never on `main`. Only test and build on a `beta`-based checkout. The live appliance runs the beta image.

## 7. Immediate Next Steps

1. [ ] Read `AGENTS.md` and `CONTRIBUTING.md` (both exist and are tracked). Read `docs/testing.md` before choosing checks, `DESIGN.md` before UI work, and `docs/release-readiness.md` before assessing platform readiness.
2. [ ] Confirm what the uncommitted AI Assistant and frontend changes are meant to be, and whether they belong on `codex/debian13`. Locate the documented dependency installation commands. Vite dev (`npm --prefix frontend run dev`, port 5173) proxies to the manager on 8080.
3. [ ] Obtain the current milestone, first assigned issue, and acceptance criteria. This handoff contains no assigned implementation task.
4. [ ] Once the first task is defined, inspect its callers, tests, and configuration. Run the focused checks relevant to that task and report the results with any platform limits.

## 8. Verification & Commands

Run the documented commands from the repository root with dependencies already installed. Exact dependency installation and development server commands were not supplied.

| Purpose | Command |
| --- | --- |
| Backend tests | `poetry run pytest -q` |
| Python lint | `poetry run ruff check core api applications tests scripts/e2e_server.py` |
| Frontend unit tests | `npm --prefix frontend test` |
| Frontend build | `npm --prefix frontend run build` |
| Focused browser journey | `npm --prefix frontend run test:e2e -- --grep "<flow>"` |
| Start real-appliance test environment | `./scripts/test-env.sh up` |
| Read appliance test logs | `./scripts/test-env.sh logs` |
| Stop appliance test environment | `./scripts/test-env.sh down` |

Target affected backend tests first. Run affected browser journeys when interactions, routing, authentication, or browser rendering change. See `docs/testing.md` for the focused WebKit scripts. GitHub Actions runs only a Chromium smoke journey ("first installation", desktop project) on pushes and pull requests to `beta` via `.github/workflows/browser-smoke.yml`; other journeys stay local, and a full browser suite is not required for every beta push.

Report checks actually executed. Distinguish synthetic browser adapters from real child-app or NAS acceptance. Hardware verification requires testing on the relevant hardware.

## Missing Context

- Current product milestone, first assigned issue, priority, and acceptance criteria.
- Current branch and commit, working tree status, and any in-progress changes relevant to the handoff.
- Verified working features and supported application catalog, including which adapters and operator flows have passed acceptance.
- Current defects, incomplete work, technical debt, failing checks, and platform-specific blockers.
- Exact runtime versions, key dependency versions, dependency installation commands, development server commands, local URLs, and required environment setup.
- Database or persistence technology, storage locations, API and startup entry points, and process supervision and recovery details.
- Latest local, CI, browser, and real-appliance test results, including which target platforms have been exercised.
- Any additional architectural alternatives previously tried or rejected and the reasons for those decisions.
