# Geavanceerd

Deze pagina’s zijn voor een aangepaste opstelling en technisch uitzoekwerk. Het zijn geen extra stappen die je verplicht moet doorlopen na installatie.

[Terug naar de beginnersroute](INSTALL.md){ .md-button }

## Appkoppelingen, instellingen en problemen oplossen

- [Appkoppelingen, instellingen en problemen oplossen](USAGE_ADVANCED.md)
- [Poorten en configuratievariabelen](REFERENCE.md)

- [Installatiecontrole, externe back-ups en herstel](operations.md)
- [Sessies, HTTPS en noodherstel](security-operations.md)

## Andere opslag, migratie en handmatige installatie

- [Unraid](deploy/UNRAID_ADVANCED.md)
- [Synology](deploy/SYNOLOGY_ADVANCED.md)
- [Docker](deploy/DOCKER_ADVANCED.md)
- [TrueNAS](deploy/TRUENAS_ADVANCED.md)
- [Linux / LXC zonder Docker](deploy/LINUX.md)

## Toegang van buitenaf

- [Cloudflare Tunnel](deploy/CLOUDFLARE.md)
- [Cloudflare Access](deploy/CLOUDFLARE_ACCESS.md)

## Energiebesparing (stille uren)

Energiebesparing pauzeert geselecteerde apps tijdens een dagelijks tijdvenster om stroom te besparen. Standaard staat het uit. Zet het aan via Instellingen → Energiebesparing en kies de begin- en eindtijd en de dagen.

Tijdens stille uren houdt de manager deze apps vast en herstelt ze daarna:

- Sonarr en Radarr: het RSS-synchronisatie-interval wordt op 0 gezet.
- Jellyfin: bibliotheekscans worden verwijderd. Andere Jellyfin-taken blijven ongemoeid.
- Plex: alleen geplande bibliotheekupdates. Servers die deze instelling niet meer tonen, krijgen "niet ondersteund". Het onderhoudsvenster blijft ongemoeid.
- Prowlarr: niet ondersteund.

Stille uren beginnen pas na 10 minuten zonder download, afspelen of onderhoud. Zodra een van die activiteiten start, worden de apps meteen hersteld. VPN- en tunnelmeldingen en -controles draaien tijdens stille uren minder vaak.

De variabelen `AMM_POWER_SAVE_ENABLED`, `AMM_POWER_SAVE_START`, `AMM_POWER_SAVE_END` en `AMM_POWER_SAVE_DAYS` (weekdagnummers, maandag = 0) komen overeen met de velden in Instellingen.
