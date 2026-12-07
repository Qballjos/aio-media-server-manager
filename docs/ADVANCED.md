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

Power save pauses selected apps during a daily window to save power. It is off by default. Turn it on in Settings → Power save, then choose the start and end time and the days.

While quiet hours are active, the manager holds these apps and restores them afterwards:

- Sonarr and Radarr: the RSS sync interval is set to 0.
- Jellyfin: library scan triggers are removed. Other Jellyfin tasks are untouched.
- Plex: scheduled library updates only. Servers that no longer expose this setting show "not supported". The maintenance window is untouched.
- Prowlarr: not supported.

Quiet hours start only after 10 minutes without a download, playback or maintenance. Any of these restores the apps at once. VPN and tunnel alerts and checks run less often during quiet hours.

The variables `AMM_POWER_SAVE_ENABLED`, `AMM_POWER_SAVE_START`, `AMM_POWER_SAVE_END` and `AMM_POWER_SAVE_DAYS` (weekday numbers, Monday = 0) match the Settings fields.
