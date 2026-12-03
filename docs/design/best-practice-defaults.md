# Design: installed-aware best-practice defaults

Status: proposed · Branch: `beta` · Date: 2026-12-03

## Goal

After an app is installed, the manager applies best-practice settings to it.
Which settings apply depends on what the appliance actually has:

- the installed apps,
- the primary media server (Plex or Jellyfin),
- the transcoding hardware that works inside the container,
- the CPU architecture.

This must work on any install, not on one reference server. Supported platforms
are Linux `amd64` and `arm64`, including Unraid and Synology. Docker Desktop on
macOS and Windows is also supported, but with no GPU passthrough.

## Non-goals

- Enforcing settings. A rule applies each setting once. After that, the setting
  belongs to the operator.
- Changing settings on existing installs without the operator's consent.
- Indexer selection beyond what Prowlarr wiring already does.
- Per-app Docker containers, or anything else outside the single-appliance
  architecture.

## Where it fits

Wiring already runs through `IntegrationEngine.run_full_wiring`
(`core/integrations/engine.py`). It runs after `finalize_application_install`,
on boot, and from **Auto-Wire** (`POST /api/integrations/run`). It already skips
apps that aren't installed (`_installed`, `_skip_unavailable`). It already sets
a few defaults: Sonarr and Radarr naming, and the NeutArr starter config in
`core/integrations/hooks.py`.

This design adds one more wiring phase, **defaults**. It runs last, after the
connections are made. Each step reports to the existing `steps` list, so the
wiring status UI shows each rule the same way it shows wiring steps.

## Concepts

### Facts

Before evaluating any rules, each wiring run collects a facts snapshot
(`core/defaults/facts.py`). Rules only read from this snapshot. They never probe
anything themselves, so tests can build a snapshot from fixtures.

| Fact | Source |
|---|---|
| `installed: set[str]` | catalog `is_installed()` |
| `primary_media_server: "plex" \| "jellyfin" \| None` | wizard `media_server` if installed; else the only installed one; else `None` |
| `media_servers: set[str]` | installed subset of `{"plex", "jellyfin"}` |
| `arch: "amd64" \| "arm64"` | `platform.machine()` |
| `gpus: list[Gpu]` | hardware probe (see "Hardware transcoding" below) |
| `plex_pass: bool \| None` | Plex `/myplex/account` subscription, `None` when unknown |
| `fresh_install: bool` | see "Fresh versus existing installs" below |

### Rules

A rule is a small declarative object (`core/defaults/rules.py`):

```python
@dataclass(frozen=True)
class Rule:
    id: str                      # stable, e.g. "sonarr.propers.do_not_prefer"
    version: int                 # bump when the recommended value changes
    target: str                  # app whose settings change
    requires: Callable[[Facts], bool]
    desired: Callable[[Facts], dict[str, Any]]   # may depend on facts (Plex vs Jellyfin)
    read: Callable[[Facts], dict[str, Any]]      # current values, same keys
    apply: Callable[[Facts, dict[str, Any]], None]
    risk: Literal["safe", "disruptive"] = "safe"
    fingerprint: Callable[[Facts], str] | None = None  # re-run trigger, e.g. GPU set
```

`read` and `apply` live in the app's integration module, for example
`core/integrations/sonarr.py`. That keeps app-specific behavior out of the rule
engine, as `CONTRIBUTING.md` requires. The app's own settings API is the write
path. For the *arr apps that means the same read-then-write round trip their UI
uses. Rules never write the app's database.

### Ledger

The ledger is a file, `/config/defaults_state.json`, with one entry per rule:

```json
{"sonarr.propers.do_not_prefer": {"version": 1, "applied_at": "…", "fingerprint": null, "outcome": "applied"}}
```

A rule is **due** when all of these hold:

- `requires(facts)` is true,
- the target app is installed and answering,
- the ledger has no entry for the rule, or its entry has an older `version`, or
  a different `fingerprint`.

The ledger records an outcome for each run: `applied`, `already_matching`,
`skipped_user_value`, `failed`, `declined` or `pending_review`. Failed rules are
retried on the next wiring run. Every other outcome is final until the rule's
`version` or `fingerprint` changes.

### Fresh versus existing installs

- **Fresh install.** No ledger file exists, and the target app has no media yet
  (Sonarr has no series, Radarr has no movies, Jellyfin and Plex have no
  libraries with items). Due `safe` rules are applied automatically.
  `disruptive` rules are also applied automatically, but only while the target
  app has no media.
- **Existing install.** Nothing is applied automatically. The manager compares
  each due rule's `read()` with its `desired()`. Any difference becomes a
  **Recommended settings** item, with outcome `pending_review`. Values that
  already match are recorded as `already_matching`.
- **App added later.** When an app is installed onto an existing appliance, it
  counts as fresh for the rules that target it. Rules that target other apps
  and only became due because of the new app always go to review. One example
  is Sonarr's Propers rule, which becomes due when Recyclarr is installed.

Freshness needs positive evidence; unknown counts as existing (decided at
implementation):

- With no ledger file, the appliance is fresh only if Sonarr or Radarr answers
  with zero items and neither holds media. This covers targets that have no
  media notion (SABnzbd, NeutArr, Prowlarr), so the first beta deploy onto a
  live appliance goes to review, not auto-apply.
- With a ledger, a target is fresh only if it was not in the ledger's
  `apps_seen` list (the app was added later).
- A rule that failed while fresh stays fresh on retry (`fresh` is stored on the
  ledger entry).
- A setting the app version does not expose (`ConfigUnsupported`) is recorded
  `skipped`, and nothing is written.

### Operator review

A **Recommended settings** panel lists `pending_review` items. It lives under
Settings → Apps; the exact place is to be decided with Impeccable in Operate
mode, per `DESIGN.md`. Each item shows:

- the app,
- the setting in plain words,
- the current value and the recommended value,
- the reason (one sentence),
- **Apply** and **Dismiss** buttons.

`disruptive` items also explain their impact. For example, a folder-name change
says: "Sonarr renames N series folders and the media server rescans them."

New API (`api/routers/integrations.py`):

- `GET /api/integrations/recommendations`
- `POST /api/integrations/recommendations/{rule_id}/apply`
- `POST /api/integrations/recommendations/{rule_id}/dismiss`

All three require dashboard authentication, the same as wiring.

## Initial rule set

These rules come from the 2026-12-03 audit of a live appliance and from TRaSH
Guides. All values are re-checked against current upstream docs during
implementation.

### Library and download apps

| Rule | Target | Requires | Desired | Risk |
|---|---|---|---|---|
| `arr.loglevel.info` | Sonarr, Radarr, Lidarr, Prowlarr | target installed | log level `info` | safe |
| `arr.propers.do_not_prefer` | Sonarr, Radarr | Recyclarr installed (repack custom formats are scored) | Propers and Repacks → Do not Prefer | safe |
| `sabnzbd.unwanted_extensions` | SABnzbd | SABnzbd installed | blocklist of executable and script extensions, action abort | safe |
| `prowlarr.public_seed_goals` | Prowlarr public indexers | Prowlarr and qBittorrent installed | ratio 1, 48 h, packs 7 days, min seeders 5 (already the manager's starter values) | safe |

### NeutArr

These rules replace the static `write_neutarr_config` values in `hooks.py`.

| Rule | Target | Requires | Desired | Risk |
|---|---|---|---|---|
| `neutarr.queue_limit` | NeutArr | NeutArr installed | `minimum_download_queue_size: 5` | safe |
| `neutarr.sonarr.season_packs` | NeutArr | Sonarr installed | missing and upgrade mode `seasons_packs`, 2 missing and 1 upgrade per cycle | safe |
| `neutarr.radarr.release_types` | NeutArr | Radarr installed | `release_types: ["digital", "physical"]`, 2 missing and 1 upgrade per cycle | safe |
| `neutarr.upgrades` | NeutArr | Recyclarr installed | upgrade hunting on (otherwise 0) | safe |
| `neutarr.swaparr.off` | NeutArr | Cleanuparr installed | Swaparr disabled | safe |

### Plex versus Jellyfin

| Rule | Target | Requires | Desired | Risk |
|---|---|---|---|---|
| `arr.folder_names.<server>` | Sonarr, Radarr | primary media server set | Plex: `{tmdb-…}` / `{imdb-…}`; Jellyfin: `[tmdbid-…]` / `[imdbid-…]` | **disruptive** |
| `arr.connect.<server>` | Sonarr, Radarr | that server installed | library-refresh connection for **every** installed server | safe |
| `bazarr.refresh.<server>` | Bazarr | that server installed | `use_plex` / `use_jellyfin` for every installed server | safe |
| `seerr.media_server` | Seerr | primary media server set | Seerr uses the primary server | safe, but only before Seerr's first sign-in |

When both servers are installed:

- Settings that can serve both servers (library refresh) cover both.
- Single-valued settings (folder names, Seerr's source) follow
  `primary_media_server`.
- Changing the primary server in the wizard bumps the fingerprint of the
  single-valued rules. They then come up for review; they never apply silently.

## Hardware transcoding

### Probe

This extends `core/transcoding.py`. The current boolean probe stays available
for `/api/system/info`.

For each `/dev/dri/renderD*` the probe reads:

- **Vendor and device.** From `/sys/class/drm/<node>/device/vendor` and
  `.../device`: `0x8086` Intel, `0x1002` AMD, `0x10de` NVIDIA.
- **Discrete or integrated.** Intel PCI bus `00:02.0` means integrated; any
  other Intel device is discrete (Arc). For AMD, the presence of `boot_vga` and
  the PCI bus decide.
- **Generation class.** Derived from the PCI device-ID table for each vendor:
  - Intel: `legacy` (before Gen9), `gen9`, `gen11plus`, `arc`
  - AMD: `vcn` versus older
- **Access.** Whether the app user (`PUID`, through `core/process_identity.py`)
  can open the node. This catches Synology and Unraid group mismatches.

NVIDIA: `/dev/nvidia*` plus `nvidia-smi --query-gpu=name,driver_version`.

On arm64 the probe looks for `/dev/mpp_service` and `/dev/rga` (Rockchip
RK3588). Nothing else on arm64 is treated as a hardware encoder.

The probe never relies on PCI IDs alone. The ID table only chooses which
options to try.

### Proof

For each candidate device, the manager runs a test encode with
`/usr/lib/jellyfin-ffmpeg/ffmpeg`, which the image already ships:

- a 1-second `testsrc2` H.264 encode on the device,
- on `gen11plus`, `arc` and NVIDIA: a 1-second 10-bit HEVC decode of a small
  fixture clip. The clip is a new image asset of a few kB, or it is generated
  at probe time with a software `libx265` encode if that is fast enough on
  low-end CPUs,
- on `arc` only: an AV1 encode.

Each test has a 15-second timeout and runs as the app user. Results go into
`Gpu.verified: dict[str, bool]`. Only verified capabilities are applied.

### Device choice

The manager picks the best device by this order, skipping any device whose
basic test encode failed:

1. NVIDIA
2. Intel Arc
3. Intel `gen11plus`
4. AMD VCN
5. Intel `gen9`
6. Rockchip RKMPP

If no device passes, transcoding stays in software.

### Rules

| Rule | Target | Desired (from verified capabilities only) |
|---|---|---|
| `jellyfin.hwaccel` | Jellyfin | **Intel:** QSV on the chosen node, 10-bit HEVC/VP9 decoding, AV1 decoding (Arc), low-power H.264/HEVC encoders, VPP tone mapping, HEVC encoding allowed (and AV1 on Arc). **NVIDIA:** NVENC, enhanced NVDEC. **AMD:** VAAPI. **RK3588:** RKMPP. Every vendor also gets throttling and segment deletion. |
| `plex.hwaccel` | Plex | Hardware decoding and encoding on, `HardwareDevicePath` set to the chosen node, HDR tone mapping on. Requires `plex_pass` to be true. When it's false, the rule records `skipped` with the reason "Plex Pass required". When it's `None`, the rule is retried later. |
| (none) | n/a | No working device: no settings change. The dashboard shows the reason and the passthrough fix for this platform (Unraid template field, Synology Compose, `compose.gpu.yml` / `compose.nvidia.yml`, or "not available on Docker Desktop for macOS"). |

Both rules use `fingerprint = hash(sorted(vendor, device, node, verified))`.
Adding, removing or swapping a GPU makes them due again. On a fresh install
they apply automatically. On an existing install they go to review.

## Implementation notes (as built)

- **Rules built:** log level, Propers, SABnzbd extensions, NeutArr, folder names
  (Sonarr uses `tvdb` ids, as TRaSH does), Jellyfin library refresh for Sonarr and
  Radarr, `jellyfin.hwaccel` and `plex.hwaccel`.
- **Not built:** `arr.connect.plex` (needs a plex.tv token), `bazarr.refresh.*` and
  `seerr.media_server` (the Bazarr setting and Seerr's existing wiring are
  unverified), `arr.propers` for apps beyond Sonarr and Radarr, `neutarr.upgrades`,
  `neutarr.swaparr.off`, `prowlarr.public_seed_goals`.
- **Folder-name impact:** changing the format renames nothing by itself. Existing
  folders change when the operator runs Rename in the app.
- **Probe:** `core/gpu_probe.py`. Proof runs as the app user, so a group mismatch
  on NAS platforms shows as a failed test encode. Results are cached per hardware
  layout for the process lifetime.
- **Plex:** tone mapping is not set (its preference key is unconfirmed). Plex Pass
  `False` records `skipped`; unknown waits without a ledger entry.
- **Not built:** the dashboard note with the platform passthrough fix.
- **Every setting is guarded:** a key the app does not expose records `skipped`
  and nothing is written.

## Researched defaults for the other apps

Sources: TRaSH Guides (qBittorrent, NZBGet, Bazarr), checked against the live
setting names. **Seeding goals are managed in Prowlarr only; no rule writes
ratio, seed time or share limits into a download client** (a test enforces it).

| Rule | Needs | Values |
|---|---|---|
| `arr.mediamanagement.<app>` | Sonarr or Radarr | hardlinks on, file analysis on |
| `arr.download_handling.<app>` | app plus a downloader | completed download handling on, redownload failed on |
| `arr.clients.remove_finished.<app>` | app plus a downloader | remove completed and failed on every client |
| `qbittorrent.category_paths` | qBittorrent plus an *arr app | automatic torrent management, category save paths, anonymous mode off, no extra trackers |
| `nzbget.checks_and_cleanup` | NZBGet | CRC check, quick par, renames, cleanup after unpack |
| `bazarr.score.series` / `.movies` | Bazarr plus Sonarr / Radarr | minimum score 90 / 80 |
| `bazarr.upgrades` | Bazarr plus Sonarr or Radarr | upgrade subs and manual subs |
| `bazarr.subsync.series` / `.movies` | Bazarr plus Sonarr / Radarr | sync on, thresholds 96 / 86 |

Recyclarr profiles: all seven profiles in Settings → Recyclarr (Sonarr Web-1080p,
older tv shows, WEB-2160p, Anime Remux-1080p; Radarr HD Bluray + WEB, Anime
Remux-1080p, UHD Bluray + WEB) are on by default. `arr.quality_profiles.recyclarr_only.<app>`
then removes Servarr's built-in profiles (Any, SD, HD-720p, HD-1080p, Ultra-HD,
HD - 720p/1080p) that no series or movie uses. It waits until Recyclarr has
synced, never touches a profile in use, and never touches profiles the operator
made. An existing install sees it in review, with the removal as the change.

Added in the second research round (TRaSH SABnzbd Basic Setup, Servarr wiki
source on GitHub):

| Rule | Needs | Values |
|---|---|---|
| `sabnzbd.trash_basics` | SABnzbd | verified-only post-processing, SFV checks, recursive unpack, flat unpack, deobfuscate, abort hopeless and encrypted-RAR jobs, tag duplicates, extension blacklist mode |
| `arr.rescan_always.<app>` | Sonarr, Radarr or Lidarr | rescan folder after refresh: Always (Radarr wiki: recommended; Never not recommended) |
| `arr.episode_title.sonarr` | Sonarr | episode title required: only for bulk season releases (Sonarr wiki recommendation) |

| `plex.library.scanning` | Plex | scan on change and partial scan on, periodic scan off, empty trash after scans (TRaSH Plex tips) |
| `plex.library.arr_managed` | Plex plus Sonarr, Radarr or Lidarr | media deletion in Plex off (TRaSH: let the Starr apps manage files) |
| `plex.library.thumbnails` | Plex | video preview thumbnails never (TRaSH) |

| `seerr.arr_server.<app>` | Seerr, Sonarr or Radarr, Recyclarr | Seerr's default server uses a Recyclarr profile (Radarr HD Bluray + WEB, Sonarr WEB-1080p), Enable Scan on, automatic search on (Seerr docs recommend scan) |

This one is logic from the installed apps, not a published value: Seerr is wired
to Servarr's built-in "Any" profile, which `arr.quality_profiles.recyclarr_only`
removes when unused. The cleanup now spares any profile Seerr uses, and waits when
Seerr cannot be read.

The SABnzbd encrypted-RAR setting aborts only archives no known password opens:
SABnzbd's `assembler.py` tries the NZB-name, metadata and password-file passwords
first and acts only when none works (or the archive is cloaked). The Plex rules
are fixture-tested only; Plex was not running on the live appliance.

| `cleanuparr.errored_downloads` | Cleanuparr, qBittorrent, Sonarr or Radarr | errored downloads removed after 3 strikes (docs minimum) |
| `cleanuparr.seeker` | Cleanuparr, Sonarr or Radarr | proactive Seeker search on only when NeutArr is absent (both would search otherwise) |

Cleanuparr's one-time setup already runs the queue cleaner, malware blocker and a
public stall rule live. Failed imports use the global 6 strikes (the per-app -1
means inherit). A download client does not remove its own errored torrents, and
SABnzbd and NZBGet failures go through the *arr failed-download handling, so only
qBittorrent needs the errored rule.

Shelfmark already seeds its basics (universal search, Open Library metadata,
direct download with mirrors, hardlinks off, qBittorrent and SABnzbd or NZBGet
with a `books` category, the ingest folder). Auto-Wire now also fills every
missing app URL right away instead of at the next start: Prowlarr with its key,
FlareSolverr as the bypasser, and Grimmory's library link and API address
(`CALIBRE_WEB_URL`, `BOOKLORE_HOST`). It never overwrites a value the operator set.
Direct download mirrors (the docs list none, so each source stays silent without
one) are seeded when missing, taken from the working appliance: Anna's Archive
`annas-archive.gl`, LibGen `libgen.li`, Z-Library `z-library.sk`, WeLib
`welib.org`, OceanofPDF `oceanofpdf.com`. The slow sources (WeLib, Z-Library,
OceanofPDF, Anna's Archive slow) sit behind Cloudflare, so they also need the
FlareSolverr bypass, which is seeded when FlareSolverr is installed.
Shelfmark has no published recommended values beyond universal search, so no
rule or review item exists for it.

| `grimmory.admin` | Grimmory | creates the first administrator from the AIO login (8+ characters) when setup was never completed |
| `grimmory.library.books` / `.comics` | Grimmory | a watched library on the managed books and comics folders, one book per file, embedded metadata |
| `grimmory.bookdrop.metadata` | Grimmory | metadata fetched for files dropped in the bookdrop |

Grimmory (source read at grimmory-tools/grimmory) has no auto-import: every
bookdrop file waits for the UI or `POST /api/v1/bookdrop/imports/finalize`, so
these rules prepare the library an import lands in and do not import anything.
If the AIO login does not open Grimmory, its admin belongs to the operator and
the rules record "skipped". The upload naming pattern is left at Grimmory's own
default, which already makes one folder per book. Not verified against a live
Grimmory: the AIO login there is unknown, so only fixtures cover these rules.

Researched and deliberately without a rule, with the evidence:

- **Cleanuparr**: its docs (queue cleaner, malware blocker, download cleaner) state
  no defaults or recommended values, only minimums (strikes at least 3). The
  download cleaner also deals in seed ratio and time, which belong to Prowlarr.
- **Seerr**: the docs recommend enabling "Scan" on Radarr and Sonarr servers but
  give no values for the rest; that one needs the Seerr admin API and a linked
  server, so it stays with the existing Seerr wiring.
- **Recyclarr**: schedule defaults to daily at midnight and quality profiles come
  from the seven defaults above; the docs say settings need no change.
- **FlareSolverr**: TRaSH says it is currently non-functional, so no proxy wiring
  is recommended. Only environment defaults exist (log level info).
- **Grimmory, Shelfmark**: docs list defaults and examples, no recommended
  values, and no Sonarr or Radarr integration.
- **Jellyfin, Plex**: docs give hardware transcoding guidance (already covered)
  and no recommended library values. Plex's support site refuses automated reads.
- **Lidarr, Prowlarr**: the wiki gives defaults, not recommendations, except
  Lidarr's rescan setting above. Prowlarr has no recycle bin or media management.
- **Sonarr and Radarr recycle bin, empty folders, extra files, unmonitor deleted**:
  the Servarr wiki states "not stated" for each. Personal preference, so no rule.

Bazarr providers and Anti-Captcha need operator accounts and are never set. NZBGet
is fixture-tested only; the others were read against a live appliance.

## Failure behavior

- A rule failure never fails wiring. The step is recorded with `ok: false` and
  a short reason, the same as the existing steps.
- A rule that would need a restart of the target app records
  `restart_required`. The manager restarts the app only when the existing
  wiring already does so for that app. The rule never kills a process itself.
  (A clean exit isn't auto-restarted by the supervisor.)
- No credentials appear in step details, logs, the ledger or the API. Logs show
  rule ids and values, but not URLs that carry keys.

## Testing

- **Unit tests (pytest)**, in `tests/defaults/`:
  - facts assembly from fixture catalogs and wizard selections;
  - each rule's `requires`, and its `desired` for the Plex, Jellyfin and both
    cases;
  - ledger transitions (due, applied, version bump, fingerprint change, failed
    then retry);
  - the fresh-versus-existing decision.
- **Probe tests.** These use a fake `/sys/class/drm` tree and a fake
  `nvidia-smi`, with one fixture each for:
  - no GPU
  - Intel UHD 630
  - Intel UHD 630 plus Arc A310
  - AMD VCN
  - NVIDIA
  - RK3588
  - a Synology group mismatch

  ffmpeg is stubbed to return pass or fail for each capability.
- **Integration tests** use the existing fake HTTP adapters. Each one checks
  that a rule's `apply` sends the round-trip payload, and that it doesn't change
  the app's login.
- **Real hardware.** Only the maintainer's Unraid box (Intel UHD 630 plus Arc
  A310, Jellyfin) gets real testing. Release notes list every other profile as
  fixture-verified only, per `docs/testing.md`.
- **Browser journey.** One Playwright journey for the Recommended settings
  panel (list, apply, dismiss), desktop and `@mobile`.

## Documentation and deployment

These change in the same change set, per `CONTRIBUTING.md`:

- **`docs/USAGE.md` and its translations (nl, de, fr):** what gets applied
  automatically, the Recommended settings panel, and how to dismiss items.
- **`docs/INSTALL.md`, `deploy/unraid.xml`, the Unraid template,
  `deploy/synology/`, `compose.gpu.yml`, `compose.nvidia.yml`:** passthrough
  text that matches the probe's messages.
- **`frontend/src/i18n`:** all new UI strings, in every locale.
- **New environment variables:** none planned. If one is added, for example to
  turn off automatic defaults, `.env.example` and every template change with
  it.

## Rollout

1. Facts, ledger and rule engine, plus the library and download rules and the
   NeutArr rules (move the `hooks.py` values into rules).
2. The Recommended settings API and panel.
3. Plex versus Jellyfin rules.
4. Hardware probe, test encodes and transcoding rules.

Each step ships separately on `beta`. Existing installs see only review items
until the operator acts.

## Open questions

- Should there be a global "apply recommended settings automatically" switch
  for operators who want enforcement? It's left out for now; the default is
  once-only.
- Plex Pass detection needs a Plex token. The manager may lack one on installs
  where Plex was claimed outside the wizard. In that case `plex_pass` stays
  `None` and the rule waits.
- Which jellyfin-ffmpeg version first supports each Intel option. Check this
  against the version pinned in the `Dockerfile` before writing `jellyfin.hwaccel`.
