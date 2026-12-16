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

Energiebesparing houdt geplande achtergrondtaken in sommige apps vast tijdens een dagelijks tijdvenster om stroom te besparen. Apps blijven draaien. Standaard staat het uit. Zet het aan via Instellingen → Energiebesparing en kies de begin- en eindtijd en de dagen.

Tijdens stille uren houdt de manager deze taken in de apps hieronder vast en herstelt ze daarna:

- Sonarr en Radarr: het RSS-synchronisatie-interval wordt op 0 gezet.
- Jellyfin: bibliotheekscans worden verwijderd. Andere Jellyfin-taken blijven ongemoeid.
- Plex: alleen geplande bibliotheekupdates. Servers die deze instelling niet meer tonen, krijgen "niet ondersteund". Het onderhoudsvenster blijft ongemoeid.
- Prowlarr: niet ondersteund.

Stille uren beginnen pas na 10 minuten zonder download, afspelen of onderhoud. Zodra een van die activiteiten start, eindigen de stille uren meteen en worden de vastgehouden taken hervat. Tijdens stille uren draait de VPN-isolatiecontrole elke 30 seconden in plaats van elke 5, draaien meldingscontroles (inclusief VPN- en tunnelmeldingen) elke 5 minuten in plaats van elke minuut, en kan een herstart na een crash een paar seconden langer duren. Geplande back-ups en updatecontroles die in stille uren vallen, draaien na afloop van het venster.

De variabelen `AMM_POWER_SAVE_ENABLED`, `AMM_POWER_SAVE_START`, `AMM_POWER_SAVE_END` en `AMM_POWER_SAVE_DAYS` (weekdagnummers, maandag = 0) komen overeen met de velden in Instellingen.

Nu aan het afspelen op Home kan de plaats tonen van kijkers buiten je netwerk (Instellingen → Systeem, of `AMM_VIEWER_LOCATION_LOOKUP=true`). Dit staat standaard uit, omdat hun IP-adres naar ipwho.is wordt gestuurd.
