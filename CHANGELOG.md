# Changelog

## Unreleased (next stable release)

Everything on `beta` since the last stable release (`bcd6d03`).

### Upgrade notes — read before updating

- **Containers no longer need privileged mode.** New installs get only what the
  optional VPN needs (`NET_ADMIN`, `SYS_ADMIN`, `ip_forward`, TUN access,
  `apparmor:unconfined`). Existing installs keep working as they are; to drop
  privileged mode run the migration script once:
  Unraid → `deploy/unraid/migrate.sh`, Synology → `deploy/synology/migrate.sh`
  (step by step: [Synology upgrade guide](deploy/SYNOLOGY_UPGRADE.md)).
- **Synology needs DSM 7.2 or later** (Container Manager). The VPN also needs
  DSM's `tun` driver; the scripts load it now and at every boot.
- **First-run setup asks for a one-time token** printed in the container log
  (`docker logs <container> | grep "First-run setup token"`). Existing installs
  are not affected. `AMM_SETUP_TOKEN` can preset it.
- **The API is closed until an administrator exists**, and the API docs
  (`/docs`) are off unless `AMM_API_DOCS=1`.
- **Changing a notification or Usenet server host** now asks for its password
  again instead of reusing the saved one.
- **GPU passthrough** without privileged mode needs the explicit `/dev/dri`
  mapping (`compose.gpu.yml` or the Unraid device field).

### Home

- **Cinema style**: a second look next to Liquid Glass, chosen under Appearance. Home opens with the newest
  films and series from Jellyfin or Plex, the accent follows the picture, and administrators get a status line.
  Media accounts see only their own libraries.
- Titles open in one card with large artwork, the title's logo (from Radarr or Sonarr), ratings with their own marks, a trailer play button, seasons and where to stream on your own services; administrators can change quality and folder while approving a request.
- The request popup offers the Radarr or Sonarr tags, both when requesting a title and when approving a request.
- Search shows posters while you type, for media users too. **Advanced** (administrators with Prowlarr) searches everything, with filters for category, resolution, indexer, seeders, file size, age and protocol.
- All Home widgets share one title line and inset. The cover carousel, Top 10 rails and poster rows fill their card, the request list shows whole rows that fill it, and Now playing sits on the same glass as the other cards.

### Security

- Full security audit; fixes include: setup wizard requires an admin and locks
  after completion; pre-setup API gate; CORS removed; CSP, frame and nosniff
  headers; cookie-only browser sessions; origin-checked logs WebSocket.
- OpenVPN profiles are parsed like OpenVPN does and stripped of script, plugin
  and file-writing directives; `--script-security 1` is always enforced.
- The manager never follows app-owned symlinks; app tools (pip, recyclarr) run
  as the app user; child apps no longer inherit manager secrets.
- Web Push only reaches public HTTPS endpoints; log redaction covers WireGuard
  keys and tokens; Jellyfin downloads are checksum-verified when published.

### VPN

- OpenVPN profiles that ask for a login get username/password fields; the login
  is stored encrypted and never reused for a different server.
- OpenVPN runs like WireGuard (per-user routing and kill switch), which also
  works on Synology.
- The VPN now comes back on its own after the tunnel drops (it used to stay down
  until restarted); tunneled apps restart once it is up. Nothing leaks meanwhile.

### Features

- New Cleanuparr setups delete a whole torrent that carries an executable or
  script (a common fake release). Blacklist Sync stays off so qBittorrent does
  not hide those files. Existing setups keep their own settings.
- Passkey-first sign-in; smoother Plex/Jellyfin media sign-in.
- Notifications: more channels, routing, new alerts, professional formatting;
  media users can subscribe to their own notifications.
- Home: consistent poster widgets (series as SxxExx), calendar keyboard
  navigation, accessibility pass, glass surfaces driven by Appearance.
- Translations load per language on demand.

### Fixes

- The download posters widget shows posters for Sonarr and Radarr downloads.
- Scrolling in the Add widget window no longer moves the page behind it, and a swipe on a widget preview scrolls the list.
- FlareSolverr no longer crash-loops with `HTTP Error 403` behind the VPN: the
  manager downloads its chromedriver outside the tunnel and keeps it.
- Plex starts after a reboot even when its old PID now belongs to another app.
- Recyclarr sync works with Recyclarr v9.
- Synology installs keep starting after a reboot (TUN created by AIO itself).
- Jellyfin `network.xml` repair and atomic config writes.
- Debian 13 base image; jellyfin-ffmpeg as the only ffmpeg.

### Testing

- Browser journeys now run under the production CSP and setup gate; a new
  journey checks every page for CSP violations.
