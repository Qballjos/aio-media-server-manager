# Advanced

These pages cover custom setups and troubleshooting. They are not extra steps you must complete after installing AIO.

[Back to beginner guides](INSTALL.md){ .md-button }

## App connections, settings and troubleshooting

- [App connections, settings and troubleshooting](USAGE_ADVANCED.md)
- [Ports and configuration variables](REFERENCE.md)

- [Installation checks, external backups and recovery](operations.md)
- [Sessions, HTTPS and emergency recovery](security-operations.md)

## Custom storage, migration and manual setup

- [Unraid](deploy/UNRAID_ADVANCED.md)
- [Synology](deploy/SYNOLOGY_ADVANCED.md)
- [Docker](deploy/DOCKER_ADVANCED.md)
- [TrueNAS](deploy/TRUENAS_ADVANCED.md)
- [Native Linux / LXC (without Docker)](deploy/LINUX.md)

## Remote access

- [Cloudflare Tunnel](deploy/CLOUDFLARE.md)
- [Cloudflare Access](deploy/CLOUDFLARE_ACCESS.md)

## Power save (quiet hours)

Power save holds scheduled background tasks in some apps during a daily window to save power. Apps keep running. It is off by default. Turn it on in Settings → Power save, then choose the start and end time and the days.

While quiet hours are active, the manager holds these tasks and restores them afterwards:

- Sonarr and Radarr: the RSS sync interval is set to 0.
- Jellyfin: library scan triggers are removed. Other Jellyfin tasks are untouched.
- Plex: scheduled library updates only. Servers that no longer expose this setting show "not supported". The maintenance window is untouched.
- Bazarr: the scheduled subtitle disk index and subtitle searches are paused. A disk index that falls in quiet hours runs after the window ends.
- NeutArr: hunting for Sonarr, Radarr and Lidarr is paused.
- Prowlarr: not supported.

Quiet hours start only after 10 minutes without a download, playback or maintenance. Any of these ends quiet hours at once and the held tasks resume. During quiet hours the VPN isolation check runs every 30 seconds instead of every 5, notification checks (including VPN and tunnel alerts) run every 5 minutes instead of every minute, and crash restarts can take a few seconds longer. Scheduled backups and update checks that fall in quiet hours run after the window ends.

The variables `AMM_POWER_SAVE_ENABLED`, `AMM_POWER_SAVE_START`, `AMM_POWER_SAVE_END` and `AMM_POWER_SAVE_DAYS` (weekday numbers, Monday = 0) match the Settings fields.

Now playing on Home can show the city of viewers outside your network (Settings → System, or `AMM_VIEWER_LOCATION_LOOKUP=true`). It is off by default, because it sends their IP address to ipwho.is.
