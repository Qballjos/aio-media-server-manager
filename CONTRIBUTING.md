# Contributing

Thank you for contributing to AIO Media Server Manager.

## Local UI preview (default for design and frontend work)

Install the host dependencies below, then run `npm --prefix frontend run preview`.
It builds the frontend and serves a populated, disposable demo at
`http://127.0.0.1:4173`. Sign in as `demo` with `LocalPreview123!`.
The demo uses synthetic apps, streams, downloads and media. It resets on restart.

Use Docker when testing real catalog installs and managed services. See
[Verification](docs/testing.md) for the populated preview and the clean-start browser journeys.

## Run the appliance

Docker is the default way to test the wizard, catalog installs, Open UI, and Auto-Wire. The image is Linux (`linux/amd64` or `linux/arm64`). macOS and Windows hosts only provide Docker Desktop; they are not a native install target.

```bash
git clone https://github.com/Qballjos/aio-media-server-manager.git
cd aio-media-server-manager
./scripts/test-env.sh up
```

Open **http://127.0.0.1:8080**. Volumes live in `.docker-test/` (gitignored). Logs: `./scripts/test-env.sh logs`. Stop: `./scripts/test-env.sh down`. Stopping does not delete `.docker-test/`; remove that directory to wipe test data.

Optional live dashboard (proxies `/api` and `/health` to the container on port 8080):

```bash
cd frontend && npm ci && npm run dev
```

Then use **http://127.0.0.1:5173**, not a host `poetry run` API.

If you need Intel/AMD transcoding on a Linux host that has `/dev/dri`, add `compose.gpu.yml` (or `compose.nvidia.yml` for NVIDIA) to a production compose command (see [deploy/DOCKER.md](deploy/DOCKER.md)). The test script does not map `/dev/dri`.

## Unit tests and lint (host)

Python 3.11+ with [Poetry](https://python-poetry.org/), and Node.js 22 for the dashboard build:

```bash
poetry install
cd frontend && npm ci && cd ..
poetry run pytest
poetry run ruff check core api applications tests
cd frontend && npm run build
```

Optional: `pre-commit install` for Ruff and basic file checks on commit.

Do not use `poetry run python main.py` on macOS or Windows to exercise catalog installs. That path is for native Linux / LXC only ([deploy/LINUX.md](deploy/LINUX.md)).

## Project rules

- One manager, many **managed processes**. Do not add per-application Docker Compose services.
- No Debrid functionality or cloud remotes.
- New catalog apps must be **well supported with an active community**. VueTorrent is a qBittorrent WebUI option, not a catalog app. Hide an entry from the catalog and wizard when the host architecture is unsupported; do not install a default “wrong-arch” build.
- The appliance image must not install Flaresolverr’s Chromium/Xvfb stack on `linux/arm64`. Shared runtimes (Python 3.13, Node 22, JRE, MariaDB, jellyfin-ffmpeg, which also provides `ffmpeg`/`ffprobe` on PATH; do not add Debian's `ffmpeg` package back, it duplicates it and adds ~270 scanner findings) stay on both published architectures.
- Application-specific behaviour lives in `applications/` plugins, not in `core/`.
- Do not log or return secrets in API responses.
- Never delete media libraries in uninstall or backup paths.
- Shared form controls live in `frontend/src/style.css` (`.ui-input`, `.ui-btn`, `.ui-btn-primary`, `.ui-btn-ghost`, `.ui-switch`). Match the first-run wizard; do not restyle inputs only in a scoped SFC.
- When you add env vars, ports, or Settings behaviour, update `.env.example`, Compose/templates (`docker-compose.yml`, `compose.test.yml`, `compose.gpu.yml`, `compose.nvidia.yml`, `deploy/synology/`, `deploy/unraid.xml`), and `docs/` / `deploy/*.md` in the same change.

## Updates and runtime pins

Agents and Dependabot often treat “not on the newest version” as a bug. In this project it is often intentional:

**Catalog apps** (Sonarr, Radarr, Seerr, …) are updated by the operator (dashboard **Update**) or by Settings update schedules. Those schedules default to **Off**. AIO does not silently bump child apps in CI or on image rebuild. Seeing an older installed app version is expected until someone applies an update.

Installation packages under `cache/downloads` are temporary: each install or update
removes its package on completion or failure. Before starting install jobs, manager
startup removes legacy package files and interrupted installer workspaces from that
directory. Other runtime caches, media downloads, libraries and rollback snapshots
are retained.

**Pinned runtimes in the appliance image / CI:**

| Runtime | Pin | Reason |
|---|---|---|
| Node (frontend build + Seerr) | **22** LTS | Seerr declares `engines.node: ^22.19.0`. The image copies Node from the Node 22 slim image for its Debian base. Do **not** merge Dependabot bumps to Node 24/25/26 until Seerr’s engines allow it (Node 26 also broke `corepack` in our Dockerfile). |
| Manager Python | **3.14** | Appliance API process |
| Child Python | **3.13** | Bazarr / SABnzbd (`AMM_CHILD_PYTHON` / `/opt/python3.13`) |
| Shelfmark Python | **3.14** | Upstream `requires-python >= 3.14`. Uses the manager interpreter so `gunicorn` is installed. |
| JRE | **25** | Grimmory |
| cloudflared | `ARG CLOUDFLARED_VERSION` | The pin is the default for local and PR builds. `nightly.yml` and `docker.yml` look up the newest release that is at least a week old and pass that exact version, so published images ship it without a bump commit; a cloudflared release never starts a build or an AIO version by itself. The running appliance downloads newer releases itself (`core/cloudflared_update.py`, `AMM_CLOUDFLARED_AUTO_UPDATE`). Do not switch the Dockerfile to floating `releases/latest`. |

**Frontend majors:** treat `vue-router` 5.x as a deliberate migration, not an auto-merge.

**Out of catalog:** analytics frontends, unpack helpers, library automation extras, and tracker automation tools that are not well supported or lack an active community. A local-only trailer manager may be considered later (never a Docker child container).

Report vulnerabilities through [GitHub private advisories](https://github.com/Qballjos/aio-media-server-manager/security/advisories/new), not public issues.

## Pull requests

- For a nightly build, target `beta`, never `main`. Pushes to `beta` run Nightly and publish `:nightly`; a push to `main` that changes what ships in the image (the paths listed in `docker.yml`) runs CI, builds both stable image architectures, and then publishes a GitHub release and its versioned image alongside `:latest`. Documentation-only pushes publish the website through `docs.yml` and create no release; use `workflow_dispatch` on `docker.yml` to force one. Releases queue instead of canceling earlier pushes. Failed tests or builds prevent publication. Patch versions increment automatically from existing stable tags; a higher version in `pyproject.toml` selects a new minor/major series. No version-bump commit is pushed back to `main`. Reruns reuse the release for the same commit. Promote to `main` only when a stable release is explicitly requested.
- Keep the change focused and explain *why* in the PR body.
- Add or update tests when behaviour changes.
- Squash merge is preferred.

Browser journeys and their real/synthetic boundaries are documented in [verification](docs/testing.md). Run affected journeys locally for changes to user flows or browser behavior; a full browser run is not required for every beta push. GitHub Actions does not run these browser journeys.
