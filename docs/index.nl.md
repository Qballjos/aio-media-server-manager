---
hide:
  - navigation
  - toc
title: AIO Media Server Manager
---

<div class="aio-landing">
<section class="landing-hero" aria-labelledby="landing-title">
<div class="landing-intro">
<p class="eyebrow">JOUW SERVER. JOUW MEDIA. JOUW REGELS.</p>
<h1 id="landing-title">Je complete mediaserver.<br>
<span>Minder instellen. Meer kijken.</span>
</h1>
<p class="landing-lead">Eén installatie, jouw apps kiezen en AIO koppelt ondersteunde tools voor je. Begin met de installatiewizard en groei door naar back-ups, updates en geavanceerde instellingen.</p>
<div class="landing-actions">
<a class="landing-button primary" href="#install">Installeer AIO <span aria-hidden="true">↓</span>
</a>
<a class="landing-button" href="#app-preview">Ontdek het dashboard <span aria-hidden="true">↓</span>
</a>
</div>
<div class="hero-proof">
<span class="hero-platforms" role="img" aria-label="Draait op Docker, Unraid, Synology en TrueNAS"><span class="hero-platform" title="Docker"><img src="__AIO_ASSET__/assets/platforms/docker.svg" alt="" width="20" height="20"></span><span class="hero-platform" title="Unraid"><img src="__AIO_ASSET__/assets/platforms/unraid.svg" alt="" width="20" height="20"></span><span class="hero-platform" title="Synology"><img src="__AIO_ASSET__/assets/platforms/synology.svg" alt="" width="20" height="20"></span><span class="hero-platform" title="TrueNAS"><img src="__AIO_ASSET__/assets/platforms/truenas.svg" alt="" width="20" height="20"></span></span>
<span>Open source · Self-hosted</span>
</div>
</div>
<div class="showcase-wrap" id="app-preview" role="region" aria-label="Voorbeeld van de AIO-interface">
<div class="preview-controls js-only">
<div class="preview-tabs" role="tablist" aria-label="Voorbeeld van de AIO-interface">
<button type="button" role="tab" id="preview-tab-current" aria-controls="preview-panel-current" aria-selected="true" tabindex="0" data-screen="current">Huidige app</button>
<button type="button" role="tab" id="preview-tab-home" aria-controls="preview-panel-home" aria-selected="false" tabindex="-1" data-screen="home">Widgets proberen</button>
<button type="button" role="tab" id="preview-tab-catalog" aria-controls="preview-panel-catalog" aria-selected="false" tabindex="-1" data-screen="catalog">Catalogus</button>
<button type="button" role="tab" id="preview-tab-settings" aria-controls="preview-panel-settings" aria-selected="false" tabindex="-1" data-screen="settings">Instellingen</button>
</div>
<button type="button" class="preview-theme" data-preview-theme aria-pressed="false" data-light="Licht" data-dark="Donker">◐ <span>Donker</span>
</button>
</div>
<div class="browser-frame" data-preview data-theme="light">
<div class="browser-chrome">
<span class="browser-dots" aria-hidden="true">
<i>
</i>
<i>
</i>
<i>
</i>
</span>
<span>aio.home <span aria-hidden="true">/</span> <span data-screen-name>Huidige app</span>
</span>
<span class="browser-lock" aria-hidden="true">⌘</span>
</div>
<div class="preview-panel" id="preview-panel-current" role="tabpanel" aria-labelledby="preview-tab-current" data-panel="current">
<img src="__AIO_ASSET__/screenshots/light/home.png" data-preview-image="home" alt="De echte interface met fictieve voorbeelden: posters, downloads en releasedatums van afleveringen en films." width="1280" loading="eager">
<p class="preview-screenshot-caption">De echte interface met fictieve voorbeelden: posters, downloads en releasedatums van afleveringen en films.</p>
</div>
<div class="preview-panel" id="preview-panel-home" role="tabpanel" aria-labelledby="preview-tab-home" data-panel="home" hidden>
<div class="demo-dashboard" data-widget-lab>
<div class="demo-nav">
<span class="demo-brand">
<img src="__AIO_ASSET__/assets/logo-aio-media-manager.png" alt="" width="26" height="26"> AIO <span>Media Manager</span>
</span>
<span class="demo-online">
<i>
</i>Alles staat klaar</span>
</div>
<div class="demo-greeting">
<div>
<span class="demo-kicker">HOME</span>
<h3>Wat minder beheer.<br>
<span>Wat meer filmavond.</span>
</h3>
</div>
<button class="demo-edit js-only" type="button" data-edit aria-pressed="false" data-edit-label="Widgets aanpassen" data-done-label="Klaar">
<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
<rect x="3" y="3" width="7" height="10" rx="1.5"/>
<rect x="14" y="3" width="7" height="6" rx="1.5"/>
<rect x="3" y="17" width="7" height="4" rx="1.5"/>
<rect x="14" y="13" width="7" height="8" rx="1.5"/>
</svg>
<span>Widgets aanpassen</span>
</button>
</div>
<div class="demo-toolbar js-only" data-demo-toolbar hidden>
<button type="button" data-add>＋ Widget toevoegen</button>
<button type="button" data-reset>↺ Voorbeeld herstellen</button>
</div>
<div class="demo-grid" data-demo-grid>
<article class="demo-widget demo-search is-wide" data-widget="search" data-default-wide="true" tabindex="0" aria-label="Zoeken">
<div class="demo-widget-tools">
<button type="button" data-move="-1" aria-label="Naar links">←</button>
<button type="button" data-move="1" aria-label="Naar rechts">→</button>
<button type="button" data-remove aria-label="Widget verwijderen: Zoeken">×</button>
</div>
<span class="demo-grip" aria-hidden="true">⠿</span>
<h4 class="demo-sr-only">Zoeken</h4>
<form class="demo-search-form" data-demo-search-form>
<label class="demo-sr-only" for="sample-library-search">Zoek een film of serie…</label>
<span aria-hidden="true">⌕</span>
<input id="sample-library-search" type="search" data-demo-search disabled placeholder="Zoek een film of serie…" autocomplete="off">
<button type="submit" disabled aria-label="Doorzoek de voorbeeldbibliotheek">→</button>
</form>
<button class="demo-resize" type="button" data-resize aria-label="Formaat wijzigen: Zoeken">↘</button>
</article>
<article class="demo-widget demo-recent is-wide" data-widget="recent" data-default-wide="true" tabindex="0" aria-label="Recent toegevoegd">
<div class="demo-widget-tools">
<button type="button" data-move="-1" aria-label="Naar links">←</button>
<button type="button" data-move="1" aria-label="Naar rechts">→</button>
<button type="button" data-remove aria-label="Widget verwijderen: Recent toegevoegd">×</button>
</div>
<span class="demo-grip" aria-hidden="true">⠿</span>
<div class="demo-widget-heading">
<h4>Recent toegevoegd</h4>
<span class="demo-count" data-demo-count data-results-label="Resultaten in de voorbeeldbibliotheek">3</span>
</div>
<div class="demo-poster-grid">
<figure class="demo-poster" data-sample-title="Orbit">
<img src="__AIO_ASSET__/assets/demo-posters/orbit.svg" width="300" height="450" alt="Geïllustreerde voorbeeldposter: Orbit">
<figcaption>
<strong>Orbit</strong>
<span>Serie · S02 · E03</span>
</figcaption>
</figure>
<figure class="demo-poster" data-sample-title="The Last Light">
<img src="__AIO_ASSET__/assets/demo-posters/last-light.svg" width="300" height="450" alt="Geïllustreerde voorbeeldposter: The Last Light">
<figcaption>
<strong>The Last Light</strong>
<span>Film · 2026</span>
</figcaption>
</figure>
<figure class="demo-poster" data-sample-title="Northbound">
<img src="__AIO_ASSET__/assets/demo-posters/northbound.svg" width="300" height="450" alt="Geïllustreerde voorbeeldposter: Northbound">
<figcaption>
<strong>Northbound</strong>
<span>Serie · S01 · E05</span>
</figcaption>
</figure>
</div>
<p class="demo-no-results" data-demo-no-results hidden role="status">Geen resultaten. Probeer Orbit, Northbound of The Last Light.</p>
<button class="demo-resize" type="button" data-resize aria-label="Formaat wijzigen: Recent toegevoegd">↘</button>
</article>
<article class="demo-widget demo-calendar" data-widget="calendar" data-default-wide="false" tabindex="0" aria-label="Releaseagenda">
<div class="demo-widget-tools">
<button type="button" data-move="-1" aria-label="Naar links">←</button>
<button type="button" data-move="1" aria-label="Naar rechts">→</button>
<button type="button" data-remove aria-label="Widget verwijderen: Releaseagenda">×</button>
</div>
<span class="demo-grip" aria-hidden="true">⠿</span>
<h4>▦ Releaseagenda</h4>
<p class="demo-agenda-label">Komende afleveringen en filmreleases</p>
<div class="demo-release-list">
<div class="demo-release" data-release-title="Orbit">
<span class="demo-release-date">
<strong>03</strong>
<span>NOV</span>
</span>
<img src="__AIO_ASSET__/assets/demo-posters/orbit.svg" alt="" width="24" height="36">
<span class="demo-release-title">
<strong>Orbit</strong>
<small>Aflevering · S02E04</small>
</span>
</div>
<div class="demo-release" data-release-title="The Last Light">
<span class="demo-release-date">
<strong>07</strong>
<span>NOV</span>
</span>
<img src="__AIO_ASSET__/assets/demo-posters/last-light.svg" alt="" width="24" height="36">
<span class="demo-release-title">
<strong>The Last Light</strong>
<small>Filmrelease</small>
</span>
</div>
<div class="demo-release" data-release-title="Northbound">
<span class="demo-release-date">
<strong>08</strong>
<span>NOV</span>
</span>
<img src="__AIO_ASSET__/assets/demo-posters/northbound.svg" alt="" width="24" height="36">
<span class="demo-release-title">
<strong>Northbound</strong>
<small>Aflevering · S01E06</small>
</span>
</div>
</div>
<button class="demo-resize" type="button" data-resize aria-label="Formaat wijzigen: Releaseagenda">↘</button>
</article>
<article class="demo-widget demo-download" data-widget="downloads" tabindex="0" aria-label="Downloads">
<div class="demo-widget-tools">
<button type="button" data-move="-1" aria-label="Naar links">←</button>
<button type="button" data-move="1" aria-label="Naar rechts">→</button>
<button type="button" data-remove aria-label="Widget verwijderen: Downloads">×</button>
</div>
<span class="demo-grip" aria-hidden="true">⠿</span>
<h4>↓ Downloads</h4>
<div class="demo-download-line">
<span>Open filmcollectie<small>Voorbeelddownload</small>
</span>
<strong>108 <small>MB/s</small>
</strong>
</div>
<div class="demo-progress">
<span>
</span>
</div>
<span class="demo-widget-note">68% · 2.4 GB / 3.5 GB</span>
<button class="demo-resize" type="button" data-resize aria-label="Formaat wijzigen: Downloads">↘</button>
</article>
<article class="demo-widget demo-server" data-widget="server" data-default-hidden="true" hidden tabindex="0" aria-label="Server">
<div class="demo-widget-tools">
<button type="button" data-move="-1" aria-label="Naar links">←</button>
<button type="button" data-move="1" aria-label="Naar rechts">→</button>
<button type="button" data-remove aria-label="Widget verwijderen: Server">×</button>
</div>
<span class="demo-grip" aria-hidden="true">⠿</span>
<h4>⌁ Server</h4>
<div class="demo-server-numbers">
<span>
<strong>12<small>%</small>
</strong>CPU</span>
<span>
<strong>4.2<small> GB</small>
</strong>Geheugen</span>
</div>
<svg class="demo-chart" viewBox="0 0 320 55" aria-hidden="true">
<path d="M0 44 L20 40 L40 43 L60 18 L80 31 L100 26 L120 35 L140 13 L160 24 L180 20 L200 30 L220 9 L240 23 L260 17 L280 25 L300 12 L320 18"/>
</svg>
<button class="demo-resize" type="button" data-resize aria-label="Formaat wijzigen: Server">↘</button>
</article>
</div>
<div class="demo-dock" aria-label="Apps actief">
<span title="Sonarr">
<img src="__AIO_ASSET__/assets/app-icons/sonarr.svg" alt="Sonarr" width="30" height="30">
</span>
<span title="Radarr">
<img src="__AIO_ASSET__/assets/app-icons/radarr.svg" alt="Radarr" width="30" height="30">
</span>
<span title="Prowlarr">
<img src="__AIO_ASSET__/assets/app-icons/prowlarr.svg" alt="Prowlarr" width="30" height="30">
</span>
<span title="SABnzbd">
<img src="__AIO_ASSET__/assets/app-icons/sabnzbd.svg" alt="SABnzbd" width="30" height="30">
</span>
<span title="Jellyfin">
<img src="__AIO_ASSET__/assets/app-icons/jellyfin.svg" alt="Jellyfin" width="30" height="30">
</span>
<span title="Seerr">
<img src="__AIO_ASSET__/assets/app-icons/seerr.svg" alt="Seerr" width="30" height="30">
</span>
<span class="demo-dock-more">+8</span>
</div>
</div>
</div>
<div class="preview-panel" id="preview-panel-catalog" role="tabpanel" aria-labelledby="preview-tab-catalog" data-panel="catalog" hidden>
<img src="__AIO_ASSET__/screenshots/light/catalog.png?v=liquid-glass-20261125" data-preview-image="catalog" alt="Catalogus — Screenshot van AIO" width="1280" height="720" loading="lazy">
</div>
<div class="preview-panel" id="preview-panel-settings" role="tabpanel" aria-labelledby="preview-tab-settings" data-panel="settings" hidden>
<img src="__AIO_ASSET__/screenshots/light/settings.png?v=liquid-glass-20261125" data-preview-image="settings" alt="Instellingen — Screenshot van AIO" width="1280" height="720" loading="lazy">
</div>
</div>
<p class="preview-caption">Interactief voorbeeld · fictieve gegevens<span aria-hidden="true"> · </span>
<span data-preview-status role="status">Alleen een voorbeeld · er verandert niets op je server</span>
</p>
</div>
</section>
<div class="landing-note js-only">
<span class="note-icon" aria-hidden="true">
<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
<rect x="3" y="3" width="7" height="10" rx="1.5"/>
<rect x="14" y="3" width="7" height="6" rx="1.5"/>
<rect x="3" y="17" width="7" height="4" rx="1.5"/>
<rect x="14" y="13" width="7" height="8" rx="1.5"/>
</svg>
</span>
<p>Probeer het: open Widgets aanpassen en verplaats, vergroot of voeg een kaart toe. Dit is een vereenvoudigd voorbeeld, niet jouw server.</p>
</div>
<noscript>
<p class="landing-note">Zonder JavaScript blijft het voorbeeld statisch. De handleidingen en screenshots werken gewoon.</p>
</noscript>
<section class="landing-section" id="how-it-works">
<div class="section-heading">
<p class="eyebrow">VAN INSTALLATIE NAAR DAGELIJKS GEBRUIK</p>
<h2>Makkelijk beginnen. Uitgebreid doorgroeien.</h2>
</div>
<ol class="widget-steps timeline-steps">
<li><span class="step-number">1</span><div><h3>Installeer op je server</h3><p>Kies hieronder Docker, Unraid, Synology of TrueNAS. Volg de handleiding voor opslag, rechten en het starten van AIO.</p></div></li>
<li><span class="step-number">2</span><div><h3>Kies je apps</h3><p>Maak je beheerdersaccount en volg de installatiewizard. Kies de mediaserver en tools die je nodig hebt; voeg later meer toe.</p></div></li>
<li><span class="step-number">3</span><div><h3>Laat AIO ze koppelen</h3><p>AIO stelt ondersteunde koppelingen, downloadclients en bibliotheekmappen in. Je providergegevens en mediabronnen vul je zelf aan.</p></div></li>
<li><span class="step-number">4</span><div><h3>Maak het van jou</h3><p>Open je apps vanuit één dashboard. Richt widgets in en stel back-ups, updates en geavanceerde opties in wanneer je eraan toe bent.</p></div></li>
</ol>
<div class="section-actions">
<p><a class="landing-text-link" href="ADVANCED.md">Heb je al een mediaserver? Bekijk de geavanceerde handleidingen voordat je je bestaande setup aanpast.</a></p>
</div>
</section>
<section class="landing-section widget-section" id="widgets">
<div class="section-heading">
<p class="eyebrow">HOME, OP JOUW MANIER</p>
<h2>Maak plek voor wat jij wilt zien.</h2>
<p>De hoofdpagina deel je zelf in. Probeer de knoppen in het voorbeeld hierboven en doe daarna hetzelfde in AIO.</p>
<a href="#app-preview" class="landing-text-link" data-try-widgets>Probeer de widgetindeling ↑</a>
</div>
<ol class="widget-steps">
<li>
<span class="step-number">1</span>
<div>
<h3>Open de indeling</h3>
<p>Ga naar Home en klik op het pictogram met vier blokjes naast de paginatabs. Er verschijnen handgrepen en een bewerkbalk.</p>
</div>
</li>
<li>
<span class="step-number">2</span>
<div>
<h3>Schuif alles op zijn plek</h3>
<p>Sleep een widget naar een nieuwe plek. Gebruik op je telefoon de handgreep, zodat je ook kunt blijven scrollen.</p>
</div>
</li>
<li>
<span class="step-number">3</span>
<div>
<h3>Kies een passend formaat</h3>
<p>Sleep de hoek rechtsonder, of open de instellingen van de widget en kies een formaat. Daar kun je de widget ook verwijderen.</p>
</div>
</li>
<li>
<span class="step-number">4</span>
<div>
<h3>Voeg toe wat je mist</h3>
<p>Kies Widget toevoegen, daarna Dit formaat of Elk formaat en vervolgens de widget. Wijzigingen worden automatisch opgeslagen; kies Klaar als je klaar bent.</p>
</div>
</li>
</ol>
<p class="section-footnote">Telefoon, tablet en desktop kunnen elk een eigen indeling hebben. Lege widgets kunnen buiten de bewerkstand verdwijnen totdat de gekoppelde app iets heeft om te tonen.</p>
</section>
<section class="landing-section feature-row">
<div>
<p class="eyebrow">DE CATALOGUS</p>
<h2>De tools die je kent.<br>
<span class="gradient-text">Eén plek voor het beheer.</span>
</h2>
<p>Kies Ontdekken, Mijn apps of een categorie in het zijmenu. Met Open start je de webinterface; via de appnaam of het pictogram open je de app-instellingen.</p>
</div>
<figure class="feature-shot">
<img src="__AIO_ASSET__/screenshots/light/catalog.png?v=liquid-glass-20261125" data-theme-image="catalog" alt="Catalogus" width="1280" height="720" loading="lazy">
</figure>
</section>
<section class="landing-section feature-row reverse">
<div>
<p class="eyebrow">MINDER GEDOE. MEER OVERZICHT.</p>
<h2>Eén keer goed instellen.</h2>
<p>Instellingen staan in groepen met een zoekveld. Je profiel en uiterlijk vind je bij Persoonlijk, koppelingen bij Verbindingen en updates en back-ups bij Onderhoud.</p>
<p>Zwevende glazen navigatie en app-balk, met rustige oppervlakken voor je media en instellingen.</p>
<a class="landing-text-link" href="USAGE.md#screens">Leer het dashboard kennen →</a>
</div>
<figure class="feature-shot">
<img src="__AIO_ASSET__/screenshots/light/settings.png?v=liquid-glass-20261125" data-theme-image="settings" alt="Instellingen" width="1280" height="720" loading="lazy">
</figure>
</section>
<section class="landing-section" id="install">
<div class="section-heading">
<p class="eyebrow">WE HELPEN JE OP WEG</p>
<h2>Begin bij jouw server.</h2>
<p>Kies de naam die je herkent. We helpen je stap voor stap verder.</p>
</div>
<div class="platform-grid">
<a class="platform-card" href="deploy/UNRAID.md">
<span class="platform-symbol" aria-hidden="true"><img src="__AIO_ASSET__/assets/platforms/unraid.svg" alt="" width="20" height="20"></span>
<h3>Unraid</h3>
<p>Heb je Unraid? Begin met het sjabloon en de SSD-downloadopslag.</p>
<span class="platform-arrow" aria-hidden="true">→</span>
</a>
<a class="platform-card" href="deploy/SYNOLOGY.md">
<span class="platform-symbol" aria-hidden="true"><img src="__AIO_ASSET__/assets/platforms/synology.svg" alt="" width="20" height="20"></span>
<h3>Synology</h3>
<p>Een Synology NAS? Installeer eerst Container Manager en maak daarna één project.</p>
<span class="platform-arrow" aria-hidden="true">→</span>
</a>
<a class="platform-card" href="deploy/DOCKER.md">
<span class="platform-symbol" aria-hidden="true"><img src="__AIO_ASSET__/assets/platforms/docker.svg" alt="" width="20" height="20"></span>
<h3>Docker</h3>
<p>Docker op een andere server? Gebruik de installatie met één container.</p>
<span class="platform-arrow" aria-hidden="true">→</span>
</a>
<a class="platform-card" href="deploy/TRUENAS.md">
<span class="platform-symbol" aria-hidden="true"><img src="__AIO_ASSET__/assets/platforms/truenas.svg" alt="" width="20" height="20"></span>
<h3>TrueNAS</h3>
<p>TrueNAS SCALE? Volg de instructies voor een eigen app.</p>
<span class="platform-arrow" aria-hidden="true">→</span>
</a>
</div>
</section>
<section class="landing-section beginner-callout">
<span class="beginner-symbol" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5V5a2 2 0 0 1 2-2h13v15H6a2 2 0 0 0-2 2v0a2 2 0 0 0 2 2h13"/><path d="M9 8h6M9 11.5h4"/></svg></span>
<div>
<h2>Nieuw hiermee? Begin hier.</h2>
<p>Je hoeft niet elke app of instelling te kennen. De installatiegids legt uit wat je nodig hebt, waarop je klikt en wat je daarna hoort te zien.</p>
<a class="landing-button primary" href="INSTALL.md">Lees de installatiegids →</a>
</div>
<p class="advanced-route-link"><a href="ADVANCED.md" class="landing-text-link">Geavanceerde instellingen →</a></p>
</section>
<section class="landing-section landing-faq">
<div class="section-heading">
<p class="eyebrow">FAQ</p>
<h2>Goed om te weten.</h2>
</div>
<details>
<summary>Heb ik alle apps nodig?</summary>
<p>Nee. Begin met een mediaserver en de tools die je echt nodig hebt. Meer apps voeg je later toe via de catalogus.</p>
</details>
<details>
<summary>Waar staan mijn films en series?</summary>
<p>Op je eigen server. SSD-opslag voor downloaden en uitpakken kan sneller zijn; je mediabibliotheek kan op de HDD’s blijven.</p>
</details>
<details>
<summary>Heb ik een VPN of domeinnaam nodig?</summary>
<p>Niet om thuis te beginnen. Beide kun je later instellen.</p>
</details>
<details>
<summary>Is dit een echte server in mijn browser?</summary>
<p>Nee. Het dashboard is een visueel voorbeeld met fictieve gegevens. Catalogus en Instellingen tonen echte AIO-screenshots. Niets hier maakt verbinding met jouw server.</p>
</details>
</section>
<section class="landing-section landing-end">
<h2>Jouw media. Rust in het beheer.</h2>
<p>Zelf gehost. Open source. Gemaakt om je mediatools samen te brengen.</p>
<a class="landing-button primary" href="#install">Installeer AIO ↑</a>
<a class="landing-button" href="https://github.com/Qballjos/aio-media-server-manager">Bekijk op GitHub</a>
</section>
</div>
