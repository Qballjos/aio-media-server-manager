# Fortgeschritten

Diese Seiten behandeln eigene Konfigurationen und technische Fehlersuche. Sie sind keine verpflichtenden Schritte nach der Installation.

[Zurück zum Einstieg](INSTALL.md){ .md-button }

## App-Verbindungen, Einstellungen und Fehler

- [App-Verbindungen, Einstellungen und Fehler](USAGE_ADVANCED.md)
- [Ports und Konfigurationsvariablen](REFERENCE.md)

- [Installationsprüfung, externe Backups und Wiederherstellung](operations.md)
- [Sitzungen, HTTPS und Notfallzugriff](security-operations.md)

## Eigener Speicher, Migration und manuelle Installation

- [Unraid](deploy/UNRAID_ADVANCED.md)
- [Synology](deploy/SYNOLOGY_ADVANCED.md)
- [Docker](deploy/DOCKER_ADVANCED.md)
- [TrueNAS](deploy/TRUENAS_ADVANCED.md)
- [Linux / LXC ohne Docker](deploy/LINUX.md)

## Fernzugriff

- [Cloudflare Tunnel](deploy/CLOUDFLARE.md)
- [Cloudflare Access](deploy/CLOUDFLARE_ACCESS.md)

## Energiesparen (Ruhezeit)

Energiesparen pausiert ausgewählte Apps in einem täglichen Zeitfenster, um Strom zu sparen. Es ist standardmäßig aus. Aktivieren Sie es unter Einstellungen → Energiesparen und wählen Sie Beginn- und Endzeit sowie die Tage.

Während der Ruhezeit hält der Manager diese Apps an und stellt sie danach wieder her:

- Sonarr und Radarr: das RSS-Synchronisationsintervall wird auf 0 gesetzt.
- Jellyfin: Auslöser für Bibliotheksscans werden entfernt. Andere Jellyfin-Aufgaben bleiben unverändert.
- Plex: nur geplante Bibliotheksaktualisierungen. Server, die diese Einstellung nicht mehr anbieten, zeigen „nicht unterstützt“. Das Wartungsfenster bleibt unverändert.
- Prowlarr: nicht unterstützt.

Die Ruhezeit beginnt erst nach 10 Minuten ohne Download, Wiedergabe oder Wartung. Sobald eine dieser Aktivitäten startet, werden die Apps sofort wiederhergestellt. VPN- und Tunnel-Warnungen und -Prüfungen laufen während der Ruhezeit seltener.

Die Variablen `AMM_POWER_SAVE_ENABLED`, `AMM_POWER_SAVE_START`, `AMM_POWER_SAVE_END` und `AMM_POWER_SAVE_DAYS` (Wochentagsnummern, Montag = 0) entsprechen den Feldern in den Einstellungen.
