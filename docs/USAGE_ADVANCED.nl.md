# Het dashboard gebruiken — Geavanceerd

!!! info "Geavanceerd"
    Dit is de technische naslag. Volg voor je eerste installatie de beginnershandleiding. [Beginnershandleiding](USAGE.md).

Deze gids is voor nadat AIO is geïnstalleerd en je de webinterface kunt openen.

!!! success "Doel"
    Rond de wizard af voor de apps die je nodig hebt, gebruik Start dagelijks en gebruik **Open** in de catalogus wanneer je het scherm van die tool wilt.

Standaardadres op je thuisnetwerk:

```text
http://YOUR-SERVER-IP:8080
```

Vervang het IP (en de poort, als je die hebt gewijzigd).

---

## Eerste keer

1. Maak het **beheerders**account wanneer daarom wordt gevraagd (gebruikersnaam, **e-mail**, wachtwoord).
2. Rond de wizard van de eerste start af: de apps die je wilt, een Usenet-server als je die gebruikt, optioneel VPN en een optionele Cloudflare Tunnel. De wizard installeert die keuze. De tunnel en de VPN starten meteen als de wizard klaar is, als je ze hebt aangezet.
3. Na het opnieuw aanmaken van de container antwoordt het dashboard terwijl apps nog starten. Met VPN aan wachten qBittorrent, Prowlarr, Flaresolverr en Shelfmark tot de WireGuard-handshake klaar is (AIO probeert de VPN opnieuw als de eerste poging mislukt). Cloudflare Tunnel start als laatste, nadat de apps antwoorden, zodat cloudflared geen connection refused logt tegen origins die nog niet luisteren.
4. Wacht tot **Catalogus** die apps als **actief** toont. Gebruik **Open** voor alles wat nog een eigen account heeft (Plex, Jellyfin, NZBGet).
5. Voeg later meer toe vanuit **Catalogus**. Je hebt niet elke app nodig.

Begin klein (bijvoorbeeld Radarr + één downloadclient + Jellyfin) en voeg de rest daarna toe.

---

**Header:** Start, Catalogus en Instellingen blijven gecentreerd over de volledige header. Op smalle schermen krijgen ze een eigen gecentreerde rij. De header scrollt mee met de pagina. Op Start staat de knop met vier blokjes rechts, naast je account. Alle app-pagina’s, bedieningselementen en labels gebruiken Figtree; als dat weblettertype niet kan laden, gebruikt de app overal dezelfde systeemlettertypen als terugval.

## De widgets op je hoofdpagina aanpassen {#customize-home}

<div class="widget-visual-guide" role="group" aria-label="De widgets op je hoofdpagina aanpassen">
<div class="widget-visual-step"><span class="visual-number">1</span><strong>De bewerkknop</strong><div class="visual-nav"><span class="visual-nav-pages"><span>Home</span><span>Catalog</span><span>Settings</span></span><span class="visual-nav-tools"><span class="visual-highlight"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><rect x="3" y="3" width="7" height="10" rx="1.5"/><rect x="14" y="3" width="7" height="6" rx="1.5"/><rect x="3" y="17" width="7" height="4" rx="1.5"/><rect x="14" y="13" width="7" height="8" rx="1.5"/></svg></span><span aria-label="Account">●</span></span></div><p>Ga naar Home en klik op het pictogram met vier blokjes rechts in de header, naast je account. Er verschijnen handgrepen en een bewerkbalk.</p></div>
<div class="widget-visual-step"><span class="visual-number">2</span><strong>Verplaatsen: sleep de handgreep</strong><div class="visual-widget"><span class="visual-grip">⠿</span><span class="visual-remove">×</span><strong>Downloads</strong><span class="visual-widget-line"></span><span class="visual-widget-line short"></span><span class="visual-corner">↘</span></div><p>Formaat: sleep deze hoek</p></div>
<div class="widget-visual-step"><span class="visual-number">3</span><strong>Kies wat je toevoegt</strong><div class="visual-toolbar"><span>＋ Widget toevoegen</span><span>Klaar</span></div><p>Kies Widget toevoegen, daarna Dit formaat of Elk formaat en vervolgens de widget. Wijzigingen worden automatisch opgeslagen; kies Klaar als je klaar bent.</p></div>
</div>

[Probeer het interactieve voorbeeld](index.md#app-preview){ .md-button .md-button--primary }

Hier zie je de echte bediening uitgelegd; het websitevoorbeeld gebruikt fictieve gegevens en vereenvoudigde bewegingen.

Klik in de bewerkstand op een widget om de formaatkeuzes te openen. De × verwijdert hem uit het gekozen schermformaat; gebruik meteen Ongedaan maken als je de verkeerde hebt verwijderd.

Wijzigingen worden automatisch in je AIO-profiel opgeslagen; Klaar sluit de bewerkstand. Telefoon, tablet en desktop kunnen een eigen indeling hebben. De formaatknoppen verschijnen alleen als het venster die schermgroottes kan tonen.

!!! tip "Dashboard"
    Een lege kaart? Controleer eerst de bron-app in Catalogus. Instellingen → Hulp en diagnose → Lege widgets uitleggen kan de oorzaak tonen. Het appdock stel je in bij Instellingen → Startpagina; de vormgeving verander je via Instellingen → Taal en uiterlijk.

Met het toetsenbord: Tab naar een widget in de bewerkstand; pijltjes verplaatsen, Shift + pijltjes wijzigen het formaat, Enter opent de formaatkeuzes en Delete verwijdert.


## Start

Start is een raster. Telefoon, tablet en desktop houden elk hun eigen indeling (4, 8 en 12 kolommen). De indelingsknop op het tabblad Start verplaatst, vergroot, voegt toe en verwijdert widgets. **Instellingen → Startpagina** toont of verbergt de app-balk en zet de aanmeldtekst. API-sleutels staan bij **Instellingen → App-koppelingen**.

| Widget | Wat hij toont |
|--------|----------------|
| Begroeting | Moment van de dag |
| Zoeken | Zoeken in Seerr |
| Kalender | Aankomende afleveringen en films. Een seizoen dat op één dag valt, is één regel |
| Downloaden | Actieve downloads, met alles pauzeren / alles hervatten. Vastgelopen items kun je verwijderen |
| Recent toegevoegd | Nieuwe series en films. Scrollen laadt verdere Jellyfin-pagina’s. Plex blijft bij de laatste 20 |
| Aanvragen | Seerr-aanvragen die nog niet klaar zijn, plus wat de laatste 30 dagen als beschikbaar of afgewezen is gemarkeerd |
| Trending | De trendinglijst van Seerr. Scrollen blijft laden |
| Wordt afgespeeld | Jellyfin- en Plex-sessies. Scroll of veeg zijwaarts om elke stream te bekijken |
| Opslag | Schijfgebruik van config, downloads en media |
| Server | CPU, geheugen en netwerk. Met host-`/sys` gemount op `/host/sys` zijn dit de netwerkkaarten van de server. Zonder die mount is het alleen het verkeer van deze container |
| Aandacht nodig | Dezelfde controles als Instellingen → Meldingen, met een link om elk punt op te lossen |
| Overige downloads | Standaard uit; voeg het toe via de indelingsknop. Wat SABnzbd, NZBGet en qBittorrent hebben gedownload dat geen film of serie is (muziek, boeken, games, software, archieven), elk met een icoon voor de soort |

Installeren, starten, stoppen en **Open** staan in **Catalogus**. De balk onderaan Start opent apps die al geïnstalleerd zijn.

**Open** op het LAN ziet er meestal uit als `http://YOUR-SERVER-IP:8989` (voorbeeld voor Sonarr).
Als je publieke Cloudflare-hostnamen hebt ingesteld, kan **Open** in plaats daarvan `https://sonarr.yourdomain.com` gebruiken — zie [Cloudflare Tunnel](deploy/CLOUDFLARE.md).

---

## Wat de wizard koppelt

Als een app gezond is — of als je op **Auto-koppelen** klikt — zet AIO downloadmappen en categorieën, hoofdmapen en downloadclients in Sonarr, Radarr en Lidarr, Prowlarr-sync, Seerr, Bazarr-koppeling en startconfiguraties voor Recyclarr en NeutArr. **Instellingen → Usenet** bewaart de nieuwsserver en stuurt die naar SABnzbd en NZBGet. De startset publieke indexers staat standaard uit. Schakel deze expliciet in via de wizard of Instellingen → App-koppelingen en start daarna Auto-koppelen. Uitschakelen verwijdert bestaande indexers niet. Verwijder wat je niet wilt; ze worden niet opnieuw toegevoegd.

SSD-downloadopslag en een HDD-bibliotheek werken samen; imports ertussen kopiëren bestanden. Hardlinks vereisen hetzelfde bestandssysteem.

Nog zelf af te maken:

- Een Plex-account.
- Het setup-token van de eerste start van NeutArr (hieronder), tot dat account bestaat.
- Aanmelden bij Jellyfin en NZBGet. Op het LAN meldt **Open** je al aan bij Sonarr, Radarr, Lidarr, Prowlarr, qBittorrent, SABnzbd, Bazarr en Seerr als de beheerder van de manager. Publieke hostnamen tonen altijd de eigen aanmelding van de app.
- Aanmelden bij NeutArr en Shelfmark met je AIO-gebruikersnaam en -wachtwoord. Beide vragen dit ook op het LAN, omdat de Cloudflare Tunnel de apps vanaf een lokaal adres bereikt.
- De beheerder en de wizard van de eerste start van Seerr worden voor je afgerond vanuit die gedeelde login (via Jellyfin, of een geclaimde Plex).

VPN, Cloudflare Tunnel, Recyclarr, NeutArr en back-ups zijn optioneel.

### Setup-token van de eerste start van NeutArr

De eerste keer dat NeutArr start, voordat het een account heeft, vraagt het om een eenmalig setup-token.

1. Wacht tot NeutArr **actief** is.
2. Open **Catalogus → NeutArr → Instellingen**.
3. Kopieer **Token voor de eerste start** en plak het in het setupscherm van NeutArr.

Die waarde is het bestand `/config/neutarr/.setup-token` in het apparaat (de hostmap die als `/config` is gemount). NeutArr verwijdert het bestand nadat het account is aangemaakt, en het veld in Instellingen wordt leeg. Tot NeutArr is gestart, blijft het veld leeg.

---

### Controles, voortgang en herstel

Voor een installatie of handmatige update toont AIO controles voor opslag, onderhoud en downloadtoegang. Los een blokkade op voordat je doorgaat. **Catalogus → Installatievoortgang** toont de stappen en opent de live logs; je kunt het venster sluiten en opnieuw openen. Mislukt het instellen na een geslaagde installatie, dan probeert **Opnieuw proberen** alleen het starten en koppelen opnieuw.

Via **Instellingen → App-koppelingen → Mijn installatie controleren** lees je de daadwerkelijk opgeslagen koppelingen terug. **Auto-koppelen** past de automatische configuratie toe; de controle zelf wijzigt geen app-instellingen. Publieke startindexers vereisen een expliciete keuze.

**Instellingen → Back-ups** ondersteunt versleutelde HTTPS/WebDAV-kopieën en veilige hersteltests in een tijdelijke map. Bewaar het versleutelingswachtwoord buiten de server. **Instellingen → Meldingen** bevat opslaggrenzen en recente incidenten. De app-instellingen van Recyclarr hebben een **Handmatige configuratie** om eigen YAML exact te behouden.

Lees [installatiecontrole en herstel](operations.md) en [sessies, HTTPS en noodherstel](security-operations.md).

## De interface van elke app openen

| Situatie | Wat je gebruikt |
|-----------|-------------|
| Thuis op wifi | **Open** → `http://IP:PORT` |
| Buiten huis met Cloudflare | **Open** → `https://subdomain.yourdomain.com` |
| Je hebt de luisterpoort van een app gewijzigd | AIO werkt gepubliceerde routes bij; maak de container opnieuw aan als LAN-links er nog verkeerd uitzien. De poort van de manager zelf is compose/env (`AMM_API_PORT`), te zien bij **Instellingen → Server en opslag** |

Als **Open** faalt:

- Is de app **actief** in de catalogus?
- Zit je op hetzelfde netwerk (voor LAN-links)?
- Voor HTTPS-links: is de tunnel verbonden en is **Publiceren** gelukt? ([Cloudflare-gids](deploy/CLOUDFLARE.md))

---

## Shelfmark instellen na installatie {#shelfmark-setup}

1. Klik bij Shelfmark in de **Catalogus** op **Open**. Controleer in de **Settings** van Shelfmark of de bestemming voor e-books verwijst naar `complete/books` onder de AIO-downloadmap. Gebruik je Grimmory, dan is dit de inbox voor automatische import. Houd deze map gescheiden van de permanente boekenbibliotheek.
2. AIO vult Universal Search met Open Library als zoekprovider in. Controleer of de gewenste downloadbron beschikbaar is. Gebruik je Prowlarr, test dan de verbinding en controleer welke indexers beschikbaar zijn. Controleer ook de gekozen torrent- of Usenet-client en de boekencategorie. AIO kan de clientinstellingen voor qBittorrent, SABnzbd of NZBGet invullen als die beschikbaar zijn.
3. Meld je aan met je AIO-gebruikersnaam en -wachtwoord. Start Shelfmark met authenticatie uit, dan zet AIO de ingebouwde login aan. Heb je je AIO-wachtwoord gewijzigd, herstart dan Shelfmark om het over te nemen; een wachtwoord dat je in Shelfmark zelf voor dat account instelt, wordt vervangen door dat van AIO. Een zelf gekozen methode (OIDC, proxy of Calibre-Web) en andere accounts blijven behouden. Wil je aanvragen van andere gebruikers eerst goedkeuren, maak dan hun accounts aan en stel per bron het aanvraagbeleid in. [Authenticatie en gebruikersrollen in Shelfmark](https://github.com/calibrain/shelfmark#-authentication)
4. Test met een boek dat je mag downloaden. Controleer of Shelfmark de download voltooit en, als je Grimmory gebruikt, of het boek na import in de bibliotheek verschijnt. Herhaal dit met een audioboek als je die workflow gebruikt.

### Direct Downloads en mirrors

AIO schakelt Direct Download in en vult een Anna’s Archive-mirror in als die instellingen ontbreken. Een opgeslagen keuze om de bron uit te zetten of de mirrorlijst leeg te laten blijft behouden. Loop in dat geval deze stappen door als je Direct Download wilt gebruiken.

1. Open in Shelfmark **Settings → Direct Download → Download Sources** en zet **Enable Direct Download Source** aan.
2. Open **Mirrors**, voeg bij **Anna’s Archive** de basis-URL van je mirror toe, bijvoorbeeld `https://annas-archive.gl`, en druk op Enter. Laat **Primary Mirror** op **Auto** staan. Met meerdere mirrors probeert Shelfmark ze in de volgorde van je lijst. Mirroradressen kunnen veranderen. [Shelfmark-instellingen voor mirrors](https://github.com/calibrain/shelfmark/blob/main/docs/environment-variables.md#direct-download-mirrors)
3. Sla op en controleer of **Direct Download** als bron verschijnt bij het zoeken naar een boek. Laat de bronvolgorde onder **Download Sources** eerst op de standaardwaarden staan.

## De nieuwe catalogus gebruiken {#catalog-menu}

Open bovenaan **Catalogus**. Links kies je wat je wilt zien; rechts verschijnen de apps.

Klik op de naam, het pictogram of de rij van een app om het **venster met app-instellingen** te openen. Dit opent niet de app zelf. Onder **⋯** staan onder andere Instellingen, Stoppen, Herstarten, Logs, Bijwerken en Verwijderen, afhankelijk van de appstatus. Sluit het venster met × of Escape. Sla alleen op als je die app wilt wijzigen.

**App-instellingen in Catalogus** gelden voor één app. De pagina **Instellingen** bovenaan is voor AIO zelf: je profiel, uiterlijk, koppelingen, back-ups en updates.

[De nieuwe catalogus gebruiken](USAGE.md#catalog-menu).

Instellingen gebruikt dezelfde indeling als de catalogus: een zijmenu links en de gekozen pagina rechts. Kies links een groep en onderdeel. Het zoekveld doorzoekt het menu, niet de opgeslagen instellingen. Scroll in het zijmenu voor de onderste groepen. Op een telefoon open je **Onderdelen van instellingen** en kies je daarna een pagina.

## Instellingen die je echt gebruikt

Namen in de interface kunnen kort zijn; dit is wat ze in de praktijk betekenen.

| Kies deze pagina | Wat wil je aanpassen? |
|---|---|
| **Profiel** | Je account, foto en wachtwoord. |
| **Taal en uiterlijk** | Taal, thema, achtergrond en eigen logo’s. |
| **Startpagina** | App-balk en aanmeldtekst; de widgetindeling bewerk je op Start. |
| **VPN** | De VPN-verbinding voor ondersteunde apps. |
| **Externe toegang** | Cloudflare Tunnel, publieke adressen en vertrouwde proxy’s. |
| **App-koppelingen** | Jellyfin-/Seerr-sleutels, tv-koppelingen en alleen-lezen Homey-koppelingen. |
| **Usenet** | Providergegevens voor SABnzbd en NZBGet. |
| **Updates** | App-updates en schema’s. AIO zelf werk je via je NAS/Docker bij. |
| **Back-ups** | Instellingenback-ups maken, controleren, plannen en herstellen. |
| **Meldingen** | Meldingen via e-mail en Discord. |
| **Server en opslag** | Tijdzone, logs, bestandsrechten en opslagpaden. Mounts wijzig je op de server. |
| **Hulp en diagnose** | Lege widgets uitleggen en diagnosegegevens verzamelen. |
| **Over deze app** | Versie, installeren op je apparaat en het project steunen. |

Geef apps na een belangrijke netwerk- of poortwijziging even de tijd om te herladen — of herstart AIO als links verouderd blijven.

## Schermen {#screens}

De huidige app met fictieve voorbeeldgegevens. Licht staat links, donker rechts. De gevulde hoofdpagina toont posters, downloads en releasegegevens van afleveringen en films. De screenshots gebruiken Engelse menunamen.

### Dashboard

| Light | Dark |
|---|---|
| ![Home](screenshots/light/home.png) | ![Home](screenshots/dark/home.png) |

### Externe toegang

| Light | Dark |
|---|---|
| ![Externe toegang](screenshots/light/settings-remote.png?v=app-store-20261102) | ![Externe toegang](screenshots/dark/settings-remote.png?v=app-store-20261102) |

### Gebruikers en support

Open **Instellingen → Gebruikers** om Jellyfin- of Plex-accounts via Seerr te importeren en toegang tot AIO te geven. Intrekken beëindigt hun AIO-sessies. Seerr bewaart hun aanvraaggeschiedenis.

Media-accounts kunnen vanuit **Zoeken** en **Trending** films en seizoenen aanvragen. De beheerder stelt het gedeelde Trending-filter in en kan openstaande aanvragen beoordelen op Start. Seerr past de rechten, limieten en automatische goedkeuring van het account toe.

**Nieuw beschikbaar** en de beschikbaarheidslabels volgen de bibliotheekrechten van het ingelogde account. Een goedgekeurde serieaanvraag krijgt de status Beschikbaar zodra elk aangevraagd seizoen ten minste één toegankelijke aflevering heeft. Gebruikers met een oudere AIO-sessie moeten opnieuw inloggen.

**Trending** verbergt films en series die het account al volledig kan bekijken. Openstaande en goedgekeurde aanvragen van alle accounts tellen mee. Via de poster kun je ontbrekende of onvolledige seizoenen aanvragen waarvoor nog geen aanvraag loopt.

**Agenda** toont releases die het ingelogde account in Jellyfin of Plex mag zien. Aankomende releases uit Sonarr en Radarr verschijnen als AIO de doelmap aan een gedeelde bibliotheek kan koppelen en kan verifiëren dat er geen extra inhoudsfilters gelden.

Gebruikers kunnen via de titelpopup of **Instellingen → Support** een probleem melden. Beheerders zien de meldingen in hun Support-inbox en kunnen antwoorden en de status aanpassen.

### App-koppelingen

| Light | Dark |
|---|---|
| ![App-koppelingen](screenshots/light/settings-integrations.png?v=app-store-20261102) | ![App-koppelingen](screenshots/dark/settings-integrations.png?v=app-store-20261102) |

### Over deze app

| Light | Dark |
|---|---|
| ![Over deze app](screenshots/light/settings-about.png?v=app-store-20261102) | ![Over deze app](screenshots/dark/settings-about.png?v=app-store-20261102) |

### Profiel

Ga naar **Instellingen → Profiel → Tweestapsverificatie**. Voer je huidige wachtwoord in, scan de QR-code met een TOTP-authenticator (of voer de instelsleutel in) en bevestig met een zescijferige code. Bewaar de eenmalige herstelcodes op een veilige plek. Bij volgende aanmeldingen bij de manager heb je je wachtwoord en een authenticator- of herstelcode nodig. In- en uitschakelen meldt andere managersessies af. Voor uitschakelen zijn je wachtwoord en een geldige tweede factor vereist. Bij het terugzetten van een managerback-up wordt ook de status van tweestapsverificatie en herstelcodes teruggezet naar het moment van de back-up.

Open het dashboard in Safari op je Mac via het HTTPS-adres en ga naar **Instellingen → Profiel → Passkey**. Bevestig je huidige wachtwoord en, als die aanstaat, je tweede factor. Kies **Passkey toevoegen** en volg de browsermelding voor Touch ID. Kies daarna **Aanmelden met een passkey** op het aanmeldscherm. De manager bewaart één passkey voor dat exacte dashboardadres. Bewaar je wachtwoord en eventuele 2FA-herstelcodes als terugvaloptie. Een reverse proxy die HTTPS afhandelt moet de openbare Host-header doorgeven.

| Licht | Donker |
| --- | --- |
| ![Account in Instellingen, licht thema](screenshots/light/settings.png?v=liquid-glass-20261125) | ![Account in Instellingen, donker thema](screenshots/dark/settings.png?v=liquid-glass-20261125) |

### Taal en uiterlijk

| Licht | Donker |
| --- | --- |
| ![Weergave, licht thema](screenshots/light/settings-visuals.png?v=liquid-glass-20261125) | ![Weergave, donker thema](screenshots/dark/settings-visuals.png?v=liquid-glass-20261125) |

### Server en opslag

| Licht | Donker |
| --- | --- |
| ![Systeeminstellingen, licht thema](screenshots/light/settings-system.png?v=app-store-20261102) | ![Systeeminstellingen, donker thema](screenshots/dark/settings-system.png?v=app-store-20261102) |

### Updates

| Licht | Donker |
| --- | --- |
| ![Updates, licht thema](screenshots/light/settings-updates.png?v=app-store-20261102) | ![Updates, donker thema](screenshots/dark/settings-updates.png?v=app-store-20261102) |

### Back-ups

| Licht | Donker |
| --- | --- |
| ![Back-ups, licht thema](screenshots/light/settings-backups.png?v=app-store-20261102) | ![Back-ups, donker thema](screenshots/dark/settings-backups.png?v=app-store-20261102) |

### VPN

| Licht | Donker |
| --- | --- |
| ![Netwerkinstellingen, licht thema](screenshots/light/settings-network.png?v=app-store-20261102) | ![Netwerkinstellingen, donker thema](screenshots/dark/settings-network.png?v=app-store-20261102) |

### Meldingen

| Licht | Donker |
| --- | --- |
| ![Meldingen, licht thema](screenshots/light/settings-notifications.png?v=app-store-20261102) | ![Meldingen, donker thema](screenshots/dark/settings-notifications.png?v=app-store-20261102) |

### Usenet

| Licht | Donker |
| --- | --- |
| ![Usenet-instellingen, licht thema](screenshots/light/settings-usenet.png?v=app-store-20261102) | ![Usenet-instellingen, donker thema](screenshots/dark/settings-usenet.png?v=app-store-20261102) |

### Startpagina

| Licht | Donker |
| --- | --- |
| ![Startpagina-instellingen, licht thema](screenshots/light/settings-homepage.png?v=app-store-20261102) | ![Startpagina-instellingen, donker thema](screenshots/dark/settings-homepage.png?v=app-store-20261102) |

### Hulp en diagnose

| Licht | Donker |
| --- | --- |
| ![Diagnose, licht thema](screenshots/light/settings-diagnostics.png?v=app-store-20261102) | ![Diagnose, donker thema](screenshots/dark/settings-diagnostics.png?v=app-store-20261102) |

### App-instellingen in de catalogus

| Licht | Donker |
| --- | --- |
| ![qBittorrent-instellingen in de catalogus, licht thema](screenshots/light/catalog-settings.png?v=liquid-glass-20261125) | ![qBittorrent-instellingen in de catalogus, donker thema](screenshots/dark/catalog-settings.png?v=liquid-glass-20261125) |

---

## Back-ups

- Gebruik de ingebouwde back-up als je een opstelling hebt die je wilt houden.
- Maak ook een back-up van de map **config** op de host (en van de backups-mount als je die gebruikt).
- Mediabestanden staan apart — back die up met je gewone NAS- of schijfstrategie.

---

## Apps bijwerken tegenover AIO bijwerken

| Wat | Hoe |
|------|-----|
| **AIO zelf** (dashboard + supervisor) | Haal een nieuwe Docker-image op en **maak de container opnieuw aan** ([Installeren](INSTALL.md)). Instellingen → Updates zegt alleen wanneer `:latest` is verschoven |
| **Geïnstalleerde apps** (Sonarr, Seerr en de rest) | **Instellingen → Updates**. Werk één app of allemaal bij. De voortgang staat daar, en Catalogus en Start tonen **Bezig met bijwerken…**. Het dashboard blijft antwoorden. Schema’s staan standaard **uit** |

De image werkt die apps niet vanzelf bij. Lees de release-opmerkingen op GitHub als er iets groots is veranderd.

---

## Veelvoorkomende haperingen

| Probleem | Probeer dit |
|---------|----------|
| Leeg scherm of aanmeldlus bij een app | Wis de sitegegevens van die URL; controleer of de app draait |
| NeutArr vraagt om een setup-token | **Catalogus → NeutArr → Instellingen** nadat NeutArr draait. Het token verdwijnt zodra het NeutArr-account bestaat |
| Rechtenfouten bij het schrijven van bestanden | De eigenaar van de hostmap moet overeenkomen met de containergebruiker (`PUID`/`PGID`) |
| Sonarr importeert maar kopieert bestanden | Downloads en media moeten één bestandssysteem delen voor hardlinks |
| Werkt thuis, niet op mobiele data | Tunnel nodig (+ bij voorkeur Access); LAN-IP’s zijn niet bereikbaar via mobiele data |
| Twee Sonarrs die botsen | Verwijder een extra Sonarr-container; alleen AIO mag hem draaien |
| De servergrafiek telt alleen deze container | Mount host-`/sys` alleen-lezen op `/host/sys` en maak opnieuw aan ([Docker](deploy/DOCKER.md)) |
| Recent toegevoegd van Jellyfin lijkt kort | Scroll de rij — er worden meer pagina’s geladen. Blijft de rij leeg, zet dan een Jellyfin-API-sleutel bij **Instellingen → App-koppelingen** |
| Recent toegevoegd van Plex stopt bij 20 | Die lijst is de laatste 20 van Plex |
| qBittorrent / Prowlarr / Flaresolverr / Shelfmark blijven gestopt na boot | VPN staat aan zonder live handshake. Kijk bij **Instellingen → VPN**; AIO probeert de tunnel opnieuw en start die apps als hij omhoog is. Een handmatige VPN-**Stop** annuleert die poging |
| Prowlarr-indexers niet beschikbaar / RSS-fouten | Vaak een DNS-timeout via de VPN. Maak na een AIO-update de container opnieuw aan, klik daarna **Test All** in Prowlarr (en test opnieuw in Sonarr/Radarr) zodat de oude fout-backoff weg is. Een debug-share toont hits van de VPN-DNS-cache en fouten per resolver |
| cloudflared logt connection refused bij boot | Verwacht op oudere images toen de tunnel vóór de apps startte. Huidige images starten Cloudflare als laatste; maak opnieuw aan vanaf een actuele `nightly` / `latest` |

---

## Volgende stappen

- Checklist voor een nieuwe installatie: [Installeren](INSTALL.md)
- Toegang van buitenaf: [Cloudflare Tunnel](deploy/CLOUDFLARE.md)
- De deur op slot voor publieke URL’s: [Cloudflare Access](deploy/CLOUDFLARE_ACCESS.md)

### HolyArrs

Experimenteel. [HolyArrs](https://holyarrs.com/) doet het werk van Sonarr, Radarr, Lidarr, Bazarr en Seerr in één app. Bij een nieuwe installatie kies je dus het een of het ander. Staat HolyArrs erop, dan installeert AIO die apps niet meer (en ook niet NeutArr en Cleanuparr, die alleen daarmee werken). Het draait op poort **6262**, met configuratie in `/config/holyarrs`. Voeg bij bestaande Compose-installaties `6262:6262` toe en maak de AIO-container opnieuw aan.

**Overstappen van Sonarr, Radarr, Lidarr, Bazarr en Seerr:** installeer HolyArrs er vanuit de Catalogus naast en druk op Home in de HolyArrs-widget op **Importeren**. AIO vult hun adressen en API-sleutels in, laat zien wat er overkomt en start de import na je bevestiging. HolyArrs leest de oude apps alleen en verplaatst geen bestanden. Het gebruikt een eigen downloadcategorie, dus ze pakken elkaars downloads niet op. **Oude apps verwijderen** verschijnt alleen voor apps die geïmporteerd zijn. Dat verwijdert ze met hun instellingen, dus controleer eerst in HolyArrs of alles is overgekomen; mediabestanden blijven bewaard. Wil je precies kiezen wat overkomt, gebruik dan **Settings > Import from other apps** in HolyArrs.

**Je Recyclarr-profielen behouden:** Recyclarr blijft. AIO zet de Sonarr- en Radarr-API van HolyArrs aan en stuurt je Recyclarr-profielen naar HolyArrs zodra Sonarr of Radarr verwijderd is. In een zelf geschreven `recyclarr.yml` veranderen alleen het adres en de sleutel. HolyArrs weigert een profiel te wijzigen met dezelfde naam als een profiel dat het zelf heeft gemaakt. De import vanaf Home laat de profielen daarom weg; importeer je in HolyArrs zelf, zet dan **Bring formats and scores** uit. **Oude apps verwijderen** voert daarna zelf de sync uit en geeft elke titel weer het profiel met dezelfde naam als voorheen.

AIO maakt het eigenaarsaccount met je gedeelde beheerderslogin en voegt daarna je mediamappen, geïnstalleerde downloadclients, Jellyfin of Plex en Prowlarr toe. Prowlarr blijft nuttig: HolyArrs heeft het nodig voor de meeste torrentsites.

- HolyArrs zoekt zelf bij indexers, dus het gebruikt de VPN net als Prowlarr en start niet zonder werkende tunnel als de VPN aan staat.
- Met de VPN aan draait HolyArrs als gebruiker 910 in je PGID-groep. AIO geeft die groep schrijfrechten op de film-, serie-, anime- en muziekmappen (alleen op mappen, niet op bestanden).
- Titels en artwork komen standaard van de metadataserver van het HolyArrs-project. In de instellingen kun je een eigen TMDB-sleutel gebruiken.
- Wijzig je het wachtwoord in HolyArrs, dan vervalt de API-sleutel van AIO. HolyArrs blijft werken, maar AIO kan de koppelingen niet meer bijwerken.

### Cleanuparr

Installeer **Cleanuparr** via Catalogus of selecteer de app bij de optionele wizard-apps. AIO beheert de app als proces op Linux amd64/arm64, op poort **11011**, met configuratie in `/config/cleanuparr`. Voeg bij bestaande Compose-installaties `11011:11011` toe en maak de AIO-container opnieuw aan. De test- en GPU-overlays nemen deze poort over.

Auto-Wire maakt bij een nieuwe installatie de AIO-beheerder aan en koppelt geïnstalleerde Sonarr, Radarr, Lidarr, qBittorrent en SABnzbd met hun ingestelde poorten en aanmeldgegevens. Cleanuparr ondersteunt NZBGet niet. Nieuwe installaties gebruiken **dry-run tijdens de configuratie** en schakelen dit uit zodra alle standaardregels zijn opgeslagen en gecontroleerd. AIO schakelt conservatieve wachtrij- en malwarecontroles in, maar laat het opruimen van afgeronde downloads en proactief zoeken uit. Controleer de actieve verwijderregels en voorkom overlappende zoektaken met NeutArr. Bestaande externe koppelingen, uitgeschakelde keuzes en opruimregels blijven behouden.

**Open UI** meldt de gedeelde beheerder aan op dezelfde LAN-host; openbare subdomeinen en accounts met 2FA behouden hun eigen aanmelding. Wachtwoorden en API-sleutels blijven op de server en sessietokens komen niet in URL’s. Heeft Cleanuparr al een ander account, voltooi dan de setup en bewaar de API-sleutel via **Catalogus → Cleanuparr → Instellingen**. Voer daarna Auto-Wire uit. AIO neemt geen onbekend onvoltooid account over.

**Koppelingen controleren** leest de opgeslagen adressen zonder ze te wijzigen. Updates, backups, selectief herstellen en verwijderen volgen de standaard appbediening. Verwijderen behoudt standaard de configuratie en verwijdert nooit mediabibliotheken. Pas bij een poortwijziging ook de Docker-poortkoppeling aan. Voer na het wijzigen van de AIO-beheerder Auto-Wire uit om de aanmelding te synchroniseren.

#### Standaardprofiel voor nieuwe installaties

Dit zijn conservatieve **AIO-keuzes**, gebaseerd op de officiële documentatie. Het zijn geen universeel voorgeschreven waarden. Het profiel wordt eenmalig ingesteld wanneer AIO het account aanmaakt. Bestaande accounts en latere wijzigingen blijven behouden.

| Instelling | AIO-standaard |
| --- | --- |
| Dry-run | Uit na een geslaagde configuratie |
| Internetcontrole | Aan, via HTTPS naar GitHub en Cloudflare; certificaatcontrole aan |
| Queue Cleaner | Elke 5 minuten |
| Vastgelopen publieke torrents | 12 meldingen, ongeveer 1 uur; teller reset bij voortgang; private torrents overslaan |
| Mislukte imports | 6 meldingen, ongeveer 30 minuten; alleen specifieke inhouds-/releasefouten |
| Importbeveiliging | Private torrents en ontbrekende clientitems overslaan; geforceerd importeren uit |
| Metadata-, clientfout- en traagheidsregels | Uit; geen aannames over snelheid of schijfproblemen |
| Malware Blocker | Elke minuut; officiële permissieve blacklist voor Sonarr/Radarr, niet voor muziek |
| Malwareverwijdering | Private torrents overslaan; niet de hele torrent verwijderen vanwege één geblokkeerd bestand |
| Blacklist Sync | Aan, elk uur; officiële permissieve lijst. Globaal voor qBittorrent; schakel daar bestandsuitsluitingen in |
| Download Cleaner | Uit; geen automatisch verwijderen op seedratio of weesbestanden |
| Seeker | Alleen vervangende zoekopdrachten, elke 10 minuten; proactief zoeken uit |

De importpatronen zijn `title mismatch`, `not found in the grabbed release`, `was unexpected considering`, `No files found are eligible for import`, `not imported or missing` en `Unable to parse`. Uitpakken, onvoldoende schijfruimte en onjuiste padkoppelingen vallen daar niet onder. De globale metadataregel blijft uit om private torrents te beschermen. Na de configuratie kan Cleanuparr qBittorrent-uitsluitingen toepassen. Prowlarr beheert de openbare seedstandaarden: ratio 1, seedtijd 2880 minuten en pack-seedtijd 10080 minuten.

Bronnen: [Queue Cleaner](https://cleanuparr.github.io/docs/configuration/queue-cleaner/), [Malware Blocker](https://cleanuparr.github.io/docs/configuration/malware-blocker/), [General](https://cleanuparr.github.io/docs/configuration/general/), [Seeker](https://cleanuparr.github.io/docs/configuration/seeker/). API-velden gecontroleerd voor Cleanuparr v2.11.0; de online documentatie kan nieuwere velden beschrijven.
