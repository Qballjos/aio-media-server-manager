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

Energiesparen hält geplante Hintergrundaufgaben in einigen Apps während eines täglichen Zeitfensters zurück, um Strom zu sparen. Die Apps laufen weiter. Es ist standardmäßig aus. Aktivieren Sie es unter Einstellungen → Energiesparen und wählen Sie Beginn- und Endzeit sowie die Tage.

Während der Ruhezeit hält der Manager diese Aufgaben in den Apps unten zurück und stellt sie danach wieder her:

- Sonarr und Radarr: das RSS-Synchronisationsintervall wird auf 0 gesetzt.
- Jellyfin: Auslöser für Bibliotheksscans werden entfernt. Andere Jellyfin-Aufgaben bleiben unverändert.
- Plex: nur geplante Bibliotheksaktualisierungen. Server, die diese Einstellung nicht mehr anbieten, zeigen „nicht unterstützt“. Das Wartungsfenster bleibt unverändert.
- Prowlarr: nicht unterstützt.

Die Ruhezeit beginnt erst nach 10 Minuten ohne Download, Wiedergabe oder Wartung. Sobald eine dieser Aktivitäten startet, endet die Ruhezeit sofort und die zurückgehaltenen Aufgaben werden fortgesetzt. Während der Ruhezeit läuft die VPN-Isolationsprüfung alle 30 Sekunden statt alle 5, Benachrichtigungsprüfungen (einschließlich VPN- und Tunnel-Warnungen) alle 5 Minuten statt jede Minute, und Neustarts nach einem Absturz können einige Sekunden länger dauern. Geplante Backups und Update-Prüfungen, die in die Ruhezeit fallen, laufen nach Ende des Zeitfensters.

Die Variablen `AMM_POWER_SAVE_ENABLED`, `AMM_POWER_SAVE_START`, `AMM_POWER_SAVE_END` und `AMM_POWER_SAVE_DAYS` (Wochentagsnummern, Montag = 0) entsprechen den Feldern in den Einstellungen.

„Läuft gerade“ auf der Startseite kann den Ort von Zuschauern außerhalb deines Netzwerks anzeigen (Einstellungen → System oder `AMM_VIEWER_LOCATION_LOOKUP=true`). Standardmäßig aus, weil dabei ihre IP-Adresse an ipwho.is gesendet wird.
