# Verification and browser journeys

## Populated local preview

For manual UI testing, start with:

```sh
npm --prefix frontend run preview
```

Open `http://127.0.0.1:4173` and sign in as `demo` with `LocalPreview123!`.
The command builds the frontend, starts the browser fixture on loopback and
seeds installed apps, local poster art, two playback sessions, downloads,
requests and calendar entries. Its temporary state is discarded on exit.
It uses `.venv/bin/python` unless `E2E_PYTHON` is set. Set `AIO_E2E_PORT`
to use another port.

The automated Chromium journeys still start with an empty fixture so they
can exercise account creation, setup and installation. The WebKit layout
suite continues to use its own synthetic responses and a static Vite preview.

## Reference screenshots

Regenerate `docs/screenshots/light/` and `docs/screenshots/dark/` with:

```sh
npm --prefix frontend run screenshots
```

It builds the frontend, starts the populated preview on port 4173, signs in
with the demo account read from `scripts/e2e_server.py`, and overwrites every
reference PNG in both themes (1280px wide; login at 1024x928). It runs through
`frontend/playwright.screenshots.config.js`, so `test:e2e` never picks it up.
Review the images before committing; dates and times follow the clock.

## Local checks

Run the relevant tests from the repository root. Give pytest the affected file or
a specific test node. Use the full suite for broad changes or release acceptance.

```sh
poetry run pytest -q tests/test_settings_api.py
poetry run ruff check core api applications tests scripts/e2e_server.py
npm --prefix frontend test
npm --prefix frontend run build
```

The Node tests include direct calendar behavior tests: responsive view selection,
manual view preservation, grouped episode availability, year boundaries and
calendar link targets. Existing Home loading and failed-job tests exercise the
same extracted calendar module used by the actual page.

## Seerr native dependency validation

Seerr's Next.js patch selects memory options from the installed configuration
schema and removes unsupported ESLint settings. Older schemas retain their numeric
memory target; newer schemas use Turbopack garbage collection with the build cache.
Garbage collection reduces retained memory but does not enforce a hard 512 MB cap.
Existing source installations refresh this patch when starting after a manager update.

`tests/test_seerr_install_progress.py` covers both supported Next.js configuration
filenames and Seerr's SQLite runtime check. The installer executes an in-memory
SQLite query after dependency installation. If a downloaded native binary cannot
load (for example, because its glibc requirement exceeds the appliance runtime),
it rebuilds only SQLite from source and repeats the query. A failed rebuild or
query aborts installation before the runner is published; the updater retains
its snapshot, rollback and post-start health checks.

When accepting a new native dependency version, verify the actual query on the
Linux appliance as well as the mocked installer tests. A successful package
installation alone does not establish native binary compatibility.

## Home poster loading in WebKit

After `npm ci` in `frontend`, install WebKit with `npx --no-install playwright install webkit`,
then run `npm run test:posters`. This builds the production frontend and tests a
350-request rail on mobile and desktop WebKit with synthetic API responses and
local images. It covers cold loading, reload, scrolling to the final poster and
unloading offscreen image sources, without requiring the Python fixture. Requests
recycle a window of 20 tiles while scrolling in either direction, so large histories
cannot create an unbounded mobile scrolling surface. The test reaches the final
request, returns to the first and verifies the visible media filters.
WebKit device emulation does not reproduce physical iPhone memory limits.

`npm run test:webkit` also checks Home's title/filter layout and phone Day default,
Catalog's collapsible category filters, and the Settings section picker at mobile,
small-mobile and desktop sizes. These UI checks use Dutch labels and synthetic
API responses; they do not exercise real media services.

## Repeatable desktop and mobile journeys

Install Python dependencies as documented in Contributing, then:

```sh
cd frontend
npm ci
npm run build
npx --no-install playwright install chromium
npm run test:e2e
```

Choose verification by risk, rather than running every suite for each edit:

- Run focused unit tests for changed logic. Keep coverage for authentication,
  data loss, recovery, native dependencies and non-trivial state handling.
- Run the affected browser journey for interaction or persistence changes, using
  `npm run test:e2e -- --grep "<flow>"`. Use WebKit for the iPhone poster and mobile
  navigation regressions. The Chromium suite runs only the application journeys;
  the independent synthetic layout/poster checks belong to the WebKit suite.
- Inspect reversible styling and wording changes instead of adding tests for
  exact CSS, labels, fixed constants or duplicated viewport/language combinations.
- Use the full suites for broad changes or release acceptance. Stop after the
  relevant checks pass unless new failures or changes justify another run.

GitHub Actions runs Python tests and frontend unit/build checks. The `Browser
smoke` workflow (`.github/workflows/browser-smoke.yml`) also runs one Chromium
journey on pushes and pull requests to `beta`: the desktop project's "first
installation → connection verification → request → download → library" flow
(`--project=desktop --grep "first installation"`). It covers sign-up, the setup
wizard, synthetic installs, read-back verification, a request and an import into
Home in one run. On failure the HTML report and traces are uploaded as the
`playwright-report` artifact. All other journeys, the Pixel 7 project and WebKit
remain local checks.

The default Python executable is the repository's `.venv/bin/python`. If Poetry
uses a different environment, set `E2E_PYTHON` to the absolute path returned by
`poetry env info --executable`. `AIO_E2E_PORT` can select a free port (default
8765). Playwright starts and stops the fixture automatically and refuses to reuse
an existing server. The fixture binds only to 127.0.0.1.

`PLAYWRIGHT_BROWSERS_PATH` optionally selects a browser cache directory. On Linux,
install browser system libraries with `npx --no-install playwright install
--with-deps chromium` before running the local journeys.

### What is real, what is simulated

The tests run the **built Vue application in Chromium** against actual manager
routers, authentication/session storage, wizard persistence, catalog job state,
preflight, read-back verification, file backups, selective restore and updater
rollback. Browser requests are not replaced with canned API routes.

Media applications and their upstream/provider boundaries are synthetic adapters:
no real app binary runs, no indexer is contacted and no actual media is downloaded.
The download/import step moves a synthetic text file inside a disposable folder.
The fake provider supplies configuration for the real read-back verifier. The
settings overview substitutes host/service telemetry so tests cannot accidentally
control a host network or external account.

The fixture is `scripts/e2e_server.py`. It creates its own `TemporaryDirectory`,
never reads a production config, disables external provider requests and is not
imported by the production entry point. Its `/_test/*` routes exist only in that
fixture. Do not deploy it as the manager.

### Covered journeys

All journeys run in desktop Chromium. The Pixel 7 project runs journeys tagged
`@mobile` for setup, media sign-in, calendar, Home controls, display size and Catalog.
Server-side recovery and administrator workflows run once on desktop. The main journeys cover the following.

1. Create administrator → finish setup wizard → install synthetic apps → verify
   real configuration read-back → request a title → show queue → import a synthetic
   file → display it under Recently added.
2. Create a real filesystem backup → change an app preference → selectively
   restore that app through the UI → verify original settings are back.
3. Start an update through Catalog and its prerequisite dialog → inject an install
   failure → verify binary/config/process recovery → show the rollback job and an
   error toast, without a success toast.
4. Edit notification thresholds → save → navigate away and back → confirm the
   extracted notification form reloads persisted values.
5. Choose the calendar month view → change the viewport → confirm the manual
   view and event rendering remain intact.

Pages are checked for horizontal overflow. Playwright retains failure screenshots
and traces under `frontend/test-results` and an HTML report under
`frontend/playwright-report`. These folders are ignored by Git. After a failure,
use `npx --no-install playwright show-report` or `playwright show-trace` to inspect
artifacts. Avoid storing real credentials in these test fixtures or reports.

## Architecture and target acceptance

CI runs only the single Chromium smoke journey above, on Linux amd64. Previous native Linux
amd64 and arm64 runs are historical evidence only. A local macOS arm64 run proves
the browser journeys and manager logic there, not real Linux catalog installs or
NAS compatibility.

Continue real-app acceptance using the matrix in
[release readiness](release-readiness.md). Desktop/mobile emulation does not
certify a physical phone, Safari, Android TV or a real WebDAV destination.
