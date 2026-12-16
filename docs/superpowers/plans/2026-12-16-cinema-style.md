# Cinema Style Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A second app style, Cinema, next to Liquid Glass: a rolling header of the newest titles whose hue becomes the accent, on solid dark surfaces, with the same widgets.

**Architecture:** `data-style="cinema"` on `<html>` plus one stylesheet; two new components (header, status strip) used by both Home pages. Titles come from Jellyfin or Plex through one reader used with the server key (administrator) or the member's token (media account).

**Tech Stack:** FastAPI, Vue 3, node:test, pytest, Playwright. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-16-cinema-style-design.md`

## Global Constraints

- Branch `v2`. Never push without the owner's yes.
- Liquid Glass, its themes, wallpapers and saved settings stay as they are.
- Style values: `"glass"` (default) and `"cinema"`. Cinema is dark only.
- Header: 6 titles, 9000 ms each, fetched once per visit, no polling.
- Only the hue comes from the picture: accent `oklch(0.8 0.125 <hue>)`, text on accent `oklch(0.17 0.03 <hue>)`. It is never saved and never sets `--color-primary*`, status colours, danger buttons or the focus ring.
- Member data and art use the member's token only, sent with `Cache-Control: private, no-store`.
- Every new UI string goes in `frontend/src/i18n/locales/table.js` as `[nl, de, fr]`.
- Python stays 3.11-compatible. Catalog apps are reached on `127.0.0.1`.

## Review Focus

1. Media server stopped, asleep (power save) or with no title that has a backdrop: greeting and search still work, no error box, no empty hole.
2. A title without logo or TMDB id: name shown as text; no **More info** button.
3. Arranging the grid while Cinema is on, then switching back: greeting and search are where they were.
4. A black-and-white picture: no hue, so the previous accent stays.
5. Switching back to Liquid Glass while the saved colour mode is Light: the app is light again and the wallpaper returns.

Shell setup for every test run:

```bash
export AMM_CONFIG_DIR=$(mktemp -d) AMM_DOWNLOAD_DIR=$(mktemp -d) AMM_MEDIA_DIR=$(mktemp -d)
```

---

### Task 1: The style preference

**Files:**
- Modify: `core/profile.py`, `api/routers/auth.py`
- Create: `frontend/src/uiStyle.js`, `frontend/src/settings/StylePicker.vue`
- Modify: `frontend/src/theme.js`, `frontend/src/background.js` (`applyVisualsFromProfile`), `frontend/src/visualsProfile.js`, `frontend/src/main.js`, `frontend/src/settings/SettingsVisuals.vue`, `frontend/src/settings/MemberAppearance.vue`
- Test: `tests/test_profile.py`, `frontend/tests/ui-style.test.mjs`

**Interfaces:**
- Produces: profile key `ui_style`; `uiStyle: Ref<'glass'|'cinema'>`, `applyStyle(value): string`, `initStyle()` in `uiStyle.js`; `forceTheme(theme: 'dark'|null)` in `theme.js`; `saveStyleToProfile(style)` in `visualsProfile.js`.

- [ ] **Step 1: Failing tests**

```python
def test_ui_style_defaults_to_glass_and_round_trips(tmp_path, monkeypatch):
    # use this file's existing settings fixture pattern
    assert profile.visual_preferences()["ui_style"] == "glass"
    assert profile.save_visual_preferences(ui_style="cinema")["ui_style"] == "cinema"
    assert profile.save_visual_preferences(ui_style="nonsense")["ui_style"] == "glass"
```

```js
test('cinema forces dark and leaving it restores the saved mode', () => {
  setThemePreference('light')
  applyStyle('cinema')
  assert.equal(document.documentElement.getAttribute('data-style'), 'cinema')
  assert.equal(document.documentElement.getAttribute('data-theme'), 'dark')
  applyStyle('glass')
  assert.equal(document.documentElement.getAttribute('data-theme'), 'light')
  assert.equal(getThemePreference(), 'light')
})
test('an unknown style is glass', () => assert.equal(applyStyle('x'), 'glass'))
```

Stub `document` and `localStorage` the way the other frontend tests do.

- [ ] **Step 2:** `poetry run pytest -q tests/test_profile.py` and `(cd frontend && node --test tests/ui-style.test.mjs)`. Expected: FAIL.

- [ ] **Step 3: Implement**

Backend: `ui_style` in `_DEFAULT_META`, `_normalize_ui_style(value) -> str`, in `visual_preferences()` and `save_visual_preferences(ui_style: str | None = None)`; in `auth.py` add it to `VisualsPatch` (`Optional[Literal["glass", "cinema"]]`), `AuthStatusResponse` and `_empty_auth`.

Frontend: localStorage key `amm-style` (this is all a media account needs). `applyStyle` sets the attribute, stores the value and calls `forceTheme(style === 'cinema' ? 'dark' : null)`; a forced theme wins inside `applyThemePreference` and never changes the stored preference. The wizard's system lock still wins over it. `applyVisualsFromProfile` calls `applyStyle(payload.ui_style)` when present.

`StylePicker.vue`: a `theme-picker` group labelled `Style` with buttons `Liquid Glass` and `Cinema`, emitting `change(style)`. Administrator saves to the profile; member calls `applyStyle`. While Cinema is on, both Appearance pages hide the theme gallery, colour mode, glass and wallpaper controls and show: `Cinema has its own dark surfaces. Switch to Liquid Glass to change the theme, colour mode or glass.`

- [ ] **Step 4:** Same commands. Expected: PASS.
- [ ] **Step 5:** Commit `feat(style): choose between Liquid Glass and Cinema`.

### Task 2: Cinema surfaces

**Files:**
- Create: `frontend/src/cinema.css`
- Modify: `frontend/src/main.js` (import after `dashboard.css`), `frontend/src/App.vue` (no `WallpaperLayer` in Cinema)
- Test: `frontend/tests/ui-style.test.mjs`

**Interfaces:**
- Produces: CSS tokens under `html[data-style='cinema']`: `--cinema-h` (registered `@property`, number, initial 250, 1.6s transition), `--cinema-accent`, `--cinema-ink`, `--cinema-field: oklch(0.165 0.014 h)`, `--cinema-surface: oklch(0.215 0.018 h)`, `--cinema-line`.

- [ ] **Step 1: Failing test:** read `cinema.css`; assert every selector starts with `html[data-style='cinema']` or is an at-rule, and that the file never contains `--color-primary`, `--color-danger`, `--color-success` or `--color-warning`.
- [ ] **Step 2:** Run it. Expected: FAIL (no file).
- [ ] **Step 3: Implement.** Body on `--cinema-field`. `.glass-card`, `.glass-pill`, `.glass-chrome`, `.glass-popover`, `.glass-dialog`, `.material-content`: solid `--cinema-surface`, `1px solid var(--cinema-line)`, radius 16px (pills and controls keep theirs), no `backdrop-filter`, their `::before`/`::after` hidden. Nested cards: faint fill, no shadow. Widget headings 15px/700. Reduced motion: no hue transition.
- [ ] **Step 4:** Test passes; `npm --prefix frontend run build`. Then look at Home, Catalog, Settings and one dialog in `npm --prefix frontend run preview`, desktop and 390px, and fix unreadable or see-through surfaces.
- [ ] **Step 5:** Commit `feat(style): Cinema surfaces`.

### Task 3: Newest titles, administrator

**Files:**
- Create: `core/integrations/media_titles.py`, `core/cinema.py`
- Modify: `api/routers/homepage.py`
- Test: `tests/test_cinema.py`

**Interfaces:**
- Produces:
  - `jellyfin_titles(base: str, headers: dict, user_id: str | None, limit: int = 6) -> list[dict]`
  - `plex_titles(base: str, headers: dict, sections: set[str], limit: int = 6) -> list[dict]`
  - each row: `{"id": str, "title": str, "mediaType": "movie"|"tv", "year": int|None, "tmdbId": int|None, "hasLogo": bool}`, newest first, only rows with a backdrop.
  - `core.cinema.admin_titles(host: str, scheme: str) -> list[dict]`: rows as above with `hasLogo` replaced by `backdropUrl`, `logoUrl` (`str|None`), `playUrl`, `playProvider`.
  - `GET /api/homepage/cinema` → `{"items": [...]}`.

- [ ] **Step 1: Failing tests** (fake `requests.get` as `tests/test_member_widgets.py` does)

```python
def test_jellyfin_titles_skip_those_without_backdrop(): ...
    # 3 rows, one with BackdropImageTags == []  ->  2 rows; tmdbId from ProviderIds["Tmdb"]; hasLogo from ImageTags["Logo"]
def test_plex_titles_merge_sections_by_added_date(): ...
    # movie section (type=1) and show section (type=2); no "art" -> skipped; tmdbId from Guid "tmdb://123"; limit respected
def test_admin_titles_are_empty_when_the_media_server_is_down(): ...
    # requests raises ConnectionError -> []
def test_cinema_route_refuses_a_member_cookie(client): ...
    # GET /api/homepage/cinema with only a media-account session -> 401
```

- [ ] **Step 2:** `poetry run pytest -q tests/test_cinema.py`. Expected: FAIL.
- [ ] **Step 3: Implement.** Jellyfin: `/Items` with `Recursive`, `IncludeItemTypes=Movie,Series`, `SortBy=DateCreated,SortName`, `Limit=30`, `Fields=ProviderIds`, `UserId` when given. Plex: `/library/sections/{key}/all` with `type`, `sort=addedAt:desc`, `includeGuids=1`, container size 15; logo is an `Image` entry of type `clearLogo`. `admin_titles` uses Jellyfin when it runs, else Plex, catches request and parse errors and returns `[]`. Art URLs point at the existing `/api/homepage/art?source=…&item_id=…&image=Backdrop&fillWidth=1920&fillHeight=1080` and `image=Logo&fillWidth=800&fillHeight=310`. The route calls `auth_manager.authenticate_request` and sends `private, no-store`.
- [ ] **Step 4:** Tests pass.
- [ ] **Step 5:** Commit `feat(cinema): newest titles for the header`.

### Task 4: Newest titles, media accounts

**Files:**
- Modify: `core/integrations/member_library.py`, `api/routers/media_discovery.py`
- Test: `tests/test_cinema.py`

**Interfaces:**
- Consumes: `jellyfin_titles`, `plex_titles` (Task 3).
- Produces: `cinema_for_member(provider, server_id, account_id, token) -> list[dict]`; `art_for_member(provider, server_id, account_id, token, item_id, kind: Literal["primary","backdrop","logo"]) -> tuple[bytes, str]` (`poster_for_member` calls it with `"primary"`); `GET /api/media-discovery/cinema` → same item shape as the admin route; `GET /api/media-discovery/cinema/art/{item_id}/{kind}` for `backdrop` and `logo`.

- [ ] **Step 1: Failing tests**

```python
def test_member_titles_use_the_member_token_and_user(): ...
    # every upstream call carries the member token; Jellyfin call has UserId=account_id; no call carries the admin key
def test_member_is_refused_art_outside_their_libraries(): ...
    # Jellyfin returns no row for Ids=item_id -> 404; Plex item in an unshared section -> 404; no image request is made
def test_member_art_is_private(): ...
    # Cache-Control "private, no-store", nosniff
def test_member_art_rejects_unknown_kind(): ...  # 422
```

- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3: Implement.** Same identity check and errors as `recent_for_member` (409 sign in again, 502 unavailable); play links through `_add_member_play_links`. Backdrop: Jellyfin `Images/Backdrop?MaxWidth=1920&Format=jpg`, Plex the item's `art` path; logo: `Images/Logo?MaxWidth=800`, Plex `clearLogo`. Size limit 6 MB for backdrop, 2 MB otherwise. Keep the path regex check on any path Plex returns.
- [ ] **Step 4:** `poetry run pytest -q tests/test_cinema.py tests/test_member_widgets.py`. Expected: PASS.
- [ ] **Step 5:** Commit `feat(cinema): header titles for media accounts`.

### Task 5: Picture colour and rolling rules

**Files:**
- Create: `frontend/src/picture.js`
- Test: `frontend/tests/picture.test.mjs`

**Interfaces:**
- Produces: `hueFromPixels(rgba: Uint8ClampedArray): number|null`; `shortestHue(from: number, to: number): number`; `shouldRoll({count, reducedMotion, hidden, held}): boolean`; `hueOfImage(url: string): Promise<number|null>` (64×36 canvas, null on any error).

- [ ] **Step 1: Failing tests**

```js
test('red and blue pictures give their own hue', () => {
  assert.ok(Math.abs(hueFromPixels(solid(255, 0, 0)) - 29) <= 8)
  assert.ok(Math.abs(hueFromPixels(solid(0, 0, 255)) - 264) <= 8)
})
test('black and white has no hue', () => assert.equal(hueFromPixels(solid(128, 128, 128)), null))
test('the hue turns the short way', () => {
  assert.equal(shortestHue(350, 10), 370)
  assert.equal(shortestHue(10, 350), -10)
})
test('rolling stops for one title, reduced motion, a hidden tab and a held header', () => {
  const on = { count: 6, reducedMotion: false, hidden: false, held: false }
  assert.equal(shouldRoll(on), true)
  for (const off of [{ count: 1 }, { reducedMotion: true }, { hidden: true }, { held: true }])
    assert.equal(shouldRoll({ ...on, ...off }), false)
})
```

- [ ] **Step 2:** `(cd frontend && node --test tests/picture.test.mjs)`. Expected: FAIL.
- [ ] **Step 3: Implement.** 24 bins of 15° in OKLab, weighted by chroma squared; return the middle of the heaviest bin, or null when the total weight is near zero.
- [ ] **Step 4:** PASS. **Step 5:** Commit `feat(cinema): hue from a picture`.

### Task 6: The header on both Home pages

**Files:**
- Create: `frontend/src/CinemaHeader.vue`, `frontend/src/composables/useCinemaTitles.js`
- Modify: `frontend/src/homeLayout.js`, `frontend/src/HomepagePanel.vue`, `frontend/src/MediaDiscovery.vue`
- Test: `frontend/tests/cinema-layout.test.mjs`

**Interfaces:**
- Consumes: Tasks 1, 3, 4, 5.
- Produces: `withoutIds(layout, ids)` and `restoreIds(changed, original, ids)` in `homeLayout.js`; `useCinemaTitles(url) -> { items }`; `<CinemaHeader :items :name @info="item">` with a `search` slot.

- [ ] **Step 1: Failing test**

```js
const saved = [
  { id: 'greeting', x: 0, y: 0, w: 6, h: 1 },
  { id: 'searchbar', x: 6, y: 0, w: 6, h: 1 },
  { id: 'arrsoon', x: 0, y: 1, w: 5, h: 6 },
]
test('greeting and search are skipped, then kept as they were', () => {
  const shown = withoutIds(saved, ['greeting', 'searchbar'])
  assert.deepEqual(shown.map((i) => i.id), ['arrsoon'])
  const back = restoreIds([{ ...shown[0], w: 8 }], saved, ['greeting', 'searchbar'])
  assert.deepEqual(back.slice(0, 2), saved.slice(0, 2))
  assert.equal(back.find((i) => i.id === 'arrsoon').w, 8)
})
```

Add a case where the moved widget now sits at `y: 0`: after `restoreIds` no two rectangles overlap (push the changed widgets below the restored rows).

- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3: Implement**

Both pages, only when `uiStyle === 'cinema'`: render `CinemaHeader` above `HomeGrid`; pass `withoutIds(layout, ['greeting', 'searchbar'])` to the grid and save through `restoreIds`; render in the `search` slot exactly what the `searchbar` grid slot renders (same component, same Prowlarr rule on the administrator page).

Header: backdrop crossfade with slow drift, logo or name, one line (`Film from {year}` / `Series from {year}`), **Play** (`playUrl`, new tab), **More info**, thumbnails (dots under 760px). Height 450px, 440px on phones, art positioned `62% 18%` there. Rolling per `shouldRoll`; held while pointer or focus is inside. On each change set `--cinema-h` to `shortestHue(current, hue)` unless hue is null. With no items or a failed request it renders greeting and search on the plain field.

**More info:** administrator → `titleCard.open({ mediaId: tmdbId, mediaType, title })`, shown only with a `tmdbId` and Seerr running; member → `lookDetails.open({ ...item, poster: <member art primary> }, 'Available')`.

- [ ] **Step 4:** `npm --prefix frontend test && npm --prefix frontend run build`. Expected: PASS.
- [ ] **Step 5:** Commit `feat(cinema): rolling header on Home`.

### Task 7: Status strip (administrator)

**Files:**
- Create: `frontend/src/CinemaStatus.vue`
- Modify: `frontend/src/HomepagePanel.vue`, `frontend/src/composables/useHomeStatus.js`
- Test: `frontend/tests/cinema-status.test.mjs`

**Interfaces:**
- Produces: `useHomeStatus({..., always: Ref<boolean>})`; `cinemaStatus({playing, storage, downloads, apps}) -> {playing, downloads: number, free: {bytes, percent}|null, up: number, total: number}` exported from a plain `cinemaStatus.js` next to the component.

- [ ] **Step 1: Failing test:** two running apps of three give `up: 2, total: 3`; empty storage gives `free: null`; no stream gives `playing: null`.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. Tiles: Now playing (only when something plays), Downloads, Storage, Apps. Apps uses the status colours, not the accent; a count below total is amber and names are one click away (opens Catalog). Status is fetched while Cinema is on even without a status widget.
- [ ] **Step 4:** PASS and build. **Step 5:** Commit `feat(cinema): status under the header`.

### Task 8: Upcoming as a row of pictures

**Files:**
- Modify: `frontend/src/HolyarrsFeed.vue`, `frontend/src/cinema.css`

- [ ] **Step 1:** In Cinema, when the upcoming widget is at least 700px wide (container query), lay its days side by side and each item as a 226px card: `item.image` at 16:9 (poster when there is none) with the time on it, then name, episode, network. Below 700px it stays a list. Liquid Glass is unchanged.
- [ ] **Step 2:** `npm --prefix frontend run build`; check both widths and both styles in the preview.
- [ ] **Step 3:** Commit `feat(cinema): upcoming as a row`.

### Task 9: Journey and docs

**Files:**
- Modify: `scripts/e2e_server.py`, `frontend/tests/e2e/` (new `cinema.spec.js`), `docs/USAGE.md`, `docs/USAGE.nl.md`, `docs/USAGE.de.md`, `docs/USAGE.fr.md`, `DESIGN.md`

- [ ] **Step 1:** Journey: sign in, Settings → Appearance → Cinema, Home shows the header with a title name, switch back, wallpaper is back. Add the synthetic `/api/homepage/cinema` data in `e2e_server.py`.
- [ ] **Step 2:** `npm --prefix frontend run test:e2e -- --project=desktop --grep cinema`. Expected: PASS.
- [ ] **Step 3:** A short paragraph per USAGE file; in `DESIGN.md` a "Cinema style" rule block with the global constraints above.
- [ ] **Step 4:** `poetry run pytest -q && poetry run ruff check core api applications tests scripts/e2e_server.py && npm --prefix frontend test && npm --prefix frontend run build`. Expected: all pass.
- [ ] **Step 5:** Commit `docs(cinema): journey and usage`.

Not covered by these steps, and to report at the end: Plex on the XPEnology appliance needs a test image and the owner's yes.
