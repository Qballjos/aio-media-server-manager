# Now Playing Card Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restyle the Now playing Home widget as a large artwork card with playback method, progress, client and viewer location.

**Architecture:** The two session parsers add fields to each row. A small module looks up remote addresses, only for the Home status response. The widget renders the card, with its text logic in a plain JS module.

**Tech Stack:** FastAPI/Python 3.11+, Vue 3, pytest, node:test.

**Spec:** `docs/superpowers/specs/2026-12-16-now-playing-card-design.md`

## Global Constraints

- Branch `feat/now-playing-card` (from `origin/beta`). No push without the user's yes.
- Both Plex and Jellyfin.
- Existing row fields (`source user device title detail poster url progress paused transcoding minutes_left`) keep their meaning.
- Never log addresses. Homey and TV tokens gain nothing.
- Lookup is off by default.
- English string is the i18n key, with `[nl, de, fr]` in `frontend/src/i18n/locales/table.js`. Read `DESIGN.md` before UI work.

## Review Focus

- Viewer behind a tunnel or proxy (loopback address): no location, never "Home".
- IPv6 and `::ffff:192.168.x.x` addresses classify correctly.
- Lookup service slow or down: Home still answers, and the failure is not retried on every poll.
- Music, or a title without logo or backdrop: the card still shows title and poster.
- Live TV (duration 0): no progress line or time remaining.

Known limit, not testable here: in Docker bridge mode a media server may see every viewer as the Docker gateway, so all show "Home".

---

### Task 1: Session fields

**Files:**
- Modify: `core/homepage_status.py`
- Test: `tests/test_homepage_status.py`

**Interfaces — Produces** (added to every row of `parse_jellyfin_sessions` and `parse_plex_sessions`):
`year: str`, `episode: str` ("S03E03"), `episode_title: str`, `client: str`, `device_name: str`,
`method: "direct_play"|"direct_stream"|"transcode"`, `hardware: bool|None`,
`position_seconds: int`, `duration_seconds: int`,
`location: "home"|"remote"|""`, `ip: str` (remote only), `place: ""`,
`backdrop: str`, `logo: str` (art URLs; `image=Backdrop|Logo`; series id for episodes; "" for music).

| Field | Jellyfin | Plex |
|---|---|---|
| client / device_name | `Client` / `DeviceName` | `Player.product` / `Player.title` |
| method | `PlayState.PlayMethod`; "Transcode" with both `TranscodingInfo.IsVideoDirect` and `IsAudioDirect` is direct_stream | any decision "transcode" → transcode; else any "copy" → direct_stream; else direct_play |
| hardware | only when video is transcoded: `TranscodingInfo.HardwareAccelerationType`; "none" → False, other value → True, absent → None | only when `videoDecision == "transcode"`: True if `transcodeHwFullPipeline`, `transcodeHwDecoding` or `transcodeHwEncoding` is set, else False |
| location / ip | `RemoteEndPoint` via `ipaddress` (strip port, unmap IPv4): loopback or unreadable → "", global → remote, otherwise home | `Session.location` "lan"/"wan" (fallback `Player.local`); remote ip is `Player.remotePublicAddress` or `Player.address` |

- [ ] **Step 1: Confirm the field names against real responses.** With the user's yes, while something plays, read (GET only) Jellyfin `/Sessions` and Plex `/status/sessions` on the live appliance. Replace names, addresses and tokens before using them as fixtures. If nothing can be captured, use the names above and tell the user they are unverified.
- [ ] **Step 2: Write the failing tests** `test_session_rows_describe_playback_and_location`, one per server, plus a parametrized `test_viewer_location`:

```python
assert (row["method"], row["hardware"]) == ("transcode", True)
assert (row["position_seconds"], row["duration_seconds"]) == (1200, 3000)
assert (row["client"], row["device_name"]) == ("Jellyfin Android TV", "Living room TV")
assert "item_id=s1" in row["logo"] and "image=Logo" in row["logo"]
# address -> (location, ip)
# "192.168.1.5" -> ("home", ""); "::ffff:192.168.1.5" -> ("home", ""); "127.0.0.1" -> ("", "")
# "8.8.8.8:5123" -> ("remote", "8.8.8.8"); "2001:4860:4860::8888" -> ("remote", same)
# live TV (no runtime) -> duration_seconds == 0
```

- [ ] **Step 3:** Run `poetry run pytest -q tests/test_homepage_status.py`; expect the new tests to fail.
- [ ] **Step 4:** Implement the fields in both parsers, with a shared `_viewer_location(address: str) -> tuple[str, str]`.
- [ ] **Step 5:** Re-run; expect PASS. Also add to the Homey test: `project_playing(rows)[0]` has no `ip`, `place` or `location` key. Run `tests/test_homey.py`.
- [ ] **Step 6:** Commit `feat(home): report playback method and viewer location`.

### Task 2: City lookup and its switch

**Files:**
- Create: `core/viewer_location.py`, `tests/test_viewer_location.py`
- Modify: `core/homepage_status.py` (`homepage_status` only, not `now_playing`, which power save and Homey call), `core/settings.py`, `api/routers/settings.py`, `frontend/src/settings/SettingsRemote.vue`, `frontend/src/i18n/locales/table.js`, `.env.example`, the Compose files, `deploy/synology/`, `deploy/unraid.xml`, `docs/`

**Interfaces — Produces:**
- `settings.viewer_location_lookup: bool = False`, env `AMM_VIEWER_LOCATION_LOOKUP`; wired like `cleanup_after_update` everywhere it appears.
- `add_places(rows: list[dict]) -> list[dict]`: sets `place` to "City, Country" (or just the country) on remote rows.
- Switch label: `Show the city of remote viewers`. Help text: `Sends their IP address to ipwho.is.`

- [ ] **Step 1: Write the failing tests** (patch `requests.get`):

```python
def test_remote_row_gets_a_place_once(): ...   # "Utrecht, Netherlands"; two calls to add_places, one request
def test_failure_is_cached_and_place_stays_empty(): ...  # raises Timeout; place == ""; one request
def test_home_rows_and_disabled_setting_send_nothing(): ...  # request count 0
```

- [ ] **Step 2:** Run `poetry run pytest -q tests/test_viewer_location.py`; expect import failure.
- [ ] **Step 3:** Implement: `GET https://ipwho.is/{ip}`, timeout 2 s, read `success`, `city`, `country`; in-memory cache for 24 h (failures 1 h), at most 256 addresses. Call it from `homepage_status` only when the setting is on.
- [ ] **Step 4:** Add the setting, the switch and the env/docs entries.
- [ ] **Step 5:** Run `poetry run pytest -q tests/test_viewer_location.py tests/test_settings_api.py tests/test_app_settings.py tests/test_homepage_status.py`; expect PASS.
- [ ] **Step 6:** Commit `feat(home): optional city lookup for remote viewers`.

### Task 3: Logo artwork

**Files:**
- Modify: `api/routers/homepage.py` (`image` gains `"Logo"`), `core/homepage_media.py`
- Test: `tests/test_homepage_art.py`

- [ ] **Step 1: Write the failing test** `test_missing_logo_is_404_not_the_poster`: a Jellyfin 404 for `Logo` returns `(None, ...)` with no `Primary` request; a Plex `Logo` request hits `/library/metadata/{id}/clearLogo`.
- [ ] **Step 2:** Run it; expect FAIL.
- [ ] **Step 3:** Exclude `Logo` from the Primary fallback and map it for Plex (confirm the `clearLogo` path on the live server with Task 1's capture).
- [ ] **Step 4:** Run `poetry run pytest -q tests/test_homepage_art.py`; expect PASS.
- [ ] **Step 5:** Commit `feat(home): serve title logos`.

### Task 4: The card

**Files:**
- Create: `frontend/src/nowPlaying.js`, `frontend/tests/now-playing.test.mjs`
- Modify: `frontend/src/HomepagePanel.vue` (`#playing` slot), `frontend/src/homepagePanel.css` (`.np-*`), `frontend/src/i18n/locales/table.js`, `scripts/e2e_server.py` (demo sessions, if it has any)

**Interfaces — Consumes:** the Task 1 fields and `place`.
**Produces:** `playBadge(row) -> string` (i18n key), `clock(seconds) -> string`, `locationText(row, t) -> string`.

- [ ] **Step 1: Write the failing tests:**

```js
assert.equal(playBadge({ method: 'transcode', hardware: true }), 'Transcode · hardware')
assert.equal(playBadge({ method: 'transcode', hardware: false }), 'Transcode · software')
assert.equal(playBadge({ method: 'transcode', hardware: null }), 'Transcoding')
assert.equal(playBadge({ method: 'direct_stream' }), 'Direct stream')
assert.equal(playBadge({ method: 'direct_play' }), 'Direct play')
assert.equal(clock(317), '5:17')
assert.equal(clock(7722), '2:08:42')
assert.equal(locationText({ location: 'home' }, (k) => k), 'Home')
assert.equal(locationText({ location: 'remote', place: 'Utrecht, Netherlands', ip: '8.8.8.8' }, (k) => k), 'Utrecht, Netherlands · 8.8.8.8')
assert.equal(locationText({ location: 'remote', place: '', ip: '8.8.8.8' }, (k) => k), 'Remote · 8.8.8.8')
assert.equal(locationText({ location: '' }, (k) => k), '')
```

- [ ] **Step 2:** Run `(cd frontend && node --test tests/now-playing.test.mjs)`; expect FAIL.
- [ ] **Step 3:** Implement the module.
- [ ] **Step 4:** Rebuild the slide: artwork (backdrop, else poster) with logo (else title; also on image error); dot; year and runtime, plus episode code and name; badge; progress with elapsed, percent, `-remaining` (hidden when duration is 0); `user · device_name · client`; location line. Keep the link to the media server, swiping and the `n/total` pill.
- [ ] **Step 5:** Dot: green with a pulsing glow (`box-shadow` keyframes), steady amber when paused, no animation under `prefers-reduced-motion: reduce`, and "Paused" as text. Container queries lower the artwork and hide the client and location lines on small tiles.
- [ ] **Step 6:** Run `npm --prefix frontend test && npm --prefix frontend run build`; expect PASS.
- [ ] **Step 7:** Commit `feat(home): now playing card`.
