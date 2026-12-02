---
hide:
  - navigation
  - toc
title: AIO Media Server Manager
---

<div class="aio-landing">
<section class="landing-hero" aria-labelledby="landing-title">
<div class="landing-intro">
<p class="eyebrow">DEIN SERVER. DEINE MEDIEN. DEINE REGELN.</p>
<h1 id="landing-title">Dein kompletter Medienserver.<br>
<span>Weniger einrichten. Mehr schauen.</span>
</h1>
<p class="landing-lead">Einmal installieren, Apps auswählen und unterstützte Tools von AIO verbinden lassen. Starte mit dem Einrichtungsassistenten; Backups, Updates und erweiterte Einstellungen kommen nach Bedarf dazu.</p>
<div class="landing-actions">
<a class="landing-button primary" href="#install">AIO installieren <span aria-hidden="true">↓</span>
</a>
<a class="landing-button" href="#app-preview">Dashboard entdecken <span aria-hidden="true">↓</span>
</a>
</div>
<div class="hero-proof">
<span class="hero-platforms" role="img" aria-label="Läuft auf Docker, Unraid, Synology und TrueNAS"><span class="hero-platform" title="Docker"><img src="__AIO_ASSET__/assets/platforms/docker.svg" alt="" width="20" height="20"></span><span class="hero-platform" title="Unraid"><img src="__AIO_ASSET__/assets/platforms/unraid.svg" alt="" width="20" height="20"></span><span class="hero-platform" title="Synology"><img src="__AIO_ASSET__/assets/platforms/synology.svg" alt="" width="20" height="20"></span><span class="hero-platform" title="TrueNAS"><img src="__AIO_ASSET__/assets/platforms/truenas.svg" alt="" width="20" height="20"></span></span>
<span>Open source · Self-hosted</span>
</div>
</div>
<div class="showcase-wrap" id="app-preview" role="region" aria-label="Vorschau der AIO-Oberfläche">
<div class="preview-controls js-only">
<div class="preview-tabs" role="tablist" aria-label="Vorschau der AIO-Oberfläche">
<button type="button" role="tab" id="preview-tab-current" aria-controls="preview-panel-current" aria-selected="true" tabindex="0" data-screen="current">Aktuelle App</button>
<button type="button" role="tab" id="preview-tab-home" aria-controls="preview-panel-home" aria-selected="false" tabindex="-1" data-screen="home">Widgets testen</button>
<button type="button" role="tab" id="preview-tab-catalog" aria-controls="preview-panel-catalog" aria-selected="false" tabindex="-1" data-screen="catalog">Katalog</button>
<button type="button" role="tab" id="preview-tab-settings" aria-controls="preview-panel-settings" aria-selected="false" tabindex="-1" data-screen="settings">Einstellungen</button>
</div>
<button type="button" class="preview-theme" data-preview-theme aria-pressed="false" data-light="Hell" data-dark="Dunkel">◐ <span>Dunkel</span>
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
<span>aio.home <span aria-hidden="true">/</span> <span data-screen-name>Aktuelle App</span>
</span>
<span class="browser-lock" aria-hidden="true">⌘</span>
</div>
<div class="preview-panel" id="preview-panel-current" role="tabpanel" aria-labelledby="preview-tab-current" data-panel="current">
<img src="__AIO_ASSET__/screenshots/light/home.png" data-preview-image="home" alt="Die echte Oberfläche mit fiktiven Beispielen: Poster, Downloads sowie Folgen- und Filmtermine." width="1280" loading="eager">
<p class="preview-screenshot-caption">Die echte Oberfläche mit fiktiven Beispielen: Poster, Downloads sowie Folgen- und Filmtermine.</p>
</div>
<div class="preview-panel" id="preview-panel-home" role="tabpanel" aria-labelledby="preview-tab-home" data-panel="home" hidden>
<div class="demo-dashboard" data-widget-lab>
<div class="demo-nav">
<span class="demo-brand">
<img src="__AIO_ASSET__/assets/logo-aio-media-manager.png" alt="" width="26" height="26"> AIO <span>Media Manager</span>
</span>
<span class="demo-online">
<i>
</i>Alles bereit</span>
</div>
<div class="demo-greeting">
<div>
<span class="demo-kicker">HOME</span>
<h3>Weniger verwalten.<br>
<span>Mehr Filmabend.</span>
</h3>
</div>
<button class="demo-edit js-only" type="button" data-edit aria-pressed="false" data-edit-label="Widgets anordnen" data-done-label="Fertig">
<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
<rect x="3" y="3" width="7" height="10" rx="1.5"/>
<rect x="14" y="3" width="7" height="6" rx="1.5"/>
<rect x="3" y="17" width="7" height="4" rx="1.5"/>
<rect x="14" y="13" width="7" height="8" rx="1.5"/>
</svg>
<span>Widgets anordnen</span>
</button>
</div>
<div class="demo-toolbar js-only" data-demo-toolbar hidden>
<button type="button" data-add>＋ Widget hinzufügen</button>
<button type="button" data-reset>↺ Demo zurücksetzen</button>
</div>
<div class="demo-grid" data-demo-grid>
<article class="demo-widget demo-search is-wide" data-widget="search" data-default-wide="true" tabindex="0" aria-label="Suche">
<div class="demo-widget-tools">
<button type="button" data-move="-1" aria-label="Nach links">←</button>
<button type="button" data-move="1" aria-label="Nach rechts">→</button>
<button type="button" data-remove aria-label="Widget entfernen: Suche">×</button>
</div>
<span class="demo-grip" aria-hidden="true">⠿</span>
<h4 class="demo-sr-only">Suche</h4>
<form class="demo-search-form" data-demo-search-form>
<label class="demo-sr-only" for="sample-library-search">Film oder Serie suchen…</label>
<span aria-hidden="true">⌕</span>
<input id="sample-library-search" type="search" data-demo-search disabled placeholder="Film oder Serie suchen…" autocomplete="off">
<button type="submit" disabled aria-label="Beispielbibliothek durchsuchen">→</button>
</form>
<button class="demo-resize" type="button" data-resize aria-label="Größe ändern: Suche">↘</button>
</article>
<article class="demo-widget demo-recent is-wide" data-widget="recent" data-default-wide="true" tabindex="0" aria-label="Kürzlich hinzugefügt">
<div class="demo-widget-tools">
<button type="button" data-move="-1" aria-label="Nach links">←</button>
<button type="button" data-move="1" aria-label="Nach rechts">→</button>
<button type="button" data-remove aria-label="Widget entfernen: Kürzlich hinzugefügt">×</button>
</div>
<span class="demo-grip" aria-hidden="true">⠿</span>
<div class="demo-widget-heading">
<h4>Kürzlich hinzugefügt</h4>
<span class="demo-count" data-demo-count data-results-label="Ergebnisse in der Beispielbibliothek">3</span>
</div>
<div class="demo-poster-grid">
<figure class="demo-poster" data-sample-title="Orbit">
<img src="__AIO_ASSET__/assets/demo-posters/orbit.svg" width="300" height="450" alt="Illustriertes Beispielposter: Orbit">
<figcaption>
<strong>Orbit</strong>
<span>Serie · S02 · E03</span>
</figcaption>
</figure>
<figure class="demo-poster" data-sample-title="The Last Light">
<img src="__AIO_ASSET__/assets/demo-posters/last-light.svg" width="300" height="450" alt="Illustriertes Beispielposter: The Last Light">
<figcaption>
<strong>The Last Light</strong>
<span>Film · 2026</span>
</figcaption>
</figure>
<figure class="demo-poster" data-sample-title="Northbound">
<img src="__AIO_ASSET__/assets/demo-posters/northbound.svg" width="300" height="450" alt="Illustriertes Beispielposter: Northbound">
<figcaption>
<strong>Northbound</strong>
<span>Serie · S01 · E05</span>
</figcaption>
</figure>
</div>
<p class="demo-no-results" data-demo-no-results hidden role="status">Keine Treffer. Probiere Orbit, Northbound oder The Last Light.</p>
<button class="demo-resize" type="button" data-resize aria-label="Größe ändern: Kürzlich hinzugefügt">↘</button>
</article>
<article class="demo-widget demo-calendar" data-widget="calendar" data-default-wide="false" tabindex="0" aria-label="Veröffentlichungen">
<div class="demo-widget-tools">
<button type="button" data-move="-1" aria-label="Nach links">←</button>
<button type="button" data-move="1" aria-label="Nach rechts">→</button>
<button type="button" data-remove aria-label="Widget entfernen: Veröffentlichungen">×</button>
</div>
<span class="demo-grip" aria-hidden="true">⠿</span>
<h4>▦ Veröffentlichungen</h4>
<p class="demo-agenda-label">Kommende Folgen und Filmstarts</p>
<div class="demo-release-list">
<div class="demo-release" data-release-title="Orbit">
<span class="demo-release-date">
<strong>03</strong>
<span>NOV</span>
</span>
<img src="__AIO_ASSET__/assets/demo-posters/orbit.svg" alt="" width="24" height="36">
<span class="demo-release-title">
<strong>Orbit</strong>
<small>Folge · S02E04</small>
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
<small>Filmstart</small>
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
<small>Folge · S01E06</small>
</span>
</div>
</div>
<button class="demo-resize" type="button" data-resize aria-label="Größe ändern: Veröffentlichungen">↘</button>
</article>
<article class="demo-widget demo-download" data-widget="downloads" tabindex="0" aria-label="Downloads">
<div class="demo-widget-tools">
<button type="button" data-move="-1" aria-label="Nach links">←</button>
<button type="button" data-move="1" aria-label="Nach rechts">→</button>
<button type="button" data-remove aria-label="Widget entfernen: Downloads">×</button>
</div>
<span class="demo-grip" aria-hidden="true">⠿</span>
<h4>↓ Downloads</h4>
<div class="demo-download-line">
<span>Offene Filmsammlung<small>Beispieldownload</small>
</span>
<strong>108 <small>MB/s</small>
</strong>
</div>
<div class="demo-progress">
<span>
</span>
</div>
<span class="demo-widget-note">68% · 2.4 GB / 3.5 GB</span>
<button class="demo-resize" type="button" data-resize aria-label="Größe ändern: Downloads">↘</button>
</article>
<article class="demo-widget demo-server" data-widget="server" data-default-hidden="true" hidden tabindex="0" aria-label="Server">
<div class="demo-widget-tools">
<button type="button" data-move="-1" aria-label="Nach links">←</button>
<button type="button" data-move="1" aria-label="Nach rechts">→</button>
<button type="button" data-remove aria-label="Widget entfernen: Server">×</button>
</div>
<span class="demo-grip" aria-hidden="true">⠿</span>
<h4>⌁ Server</h4>
<div class="demo-server-numbers">
<span>
<strong>12<small>%</small>
</strong>CPU</span>
<span>
<strong>4.2<small> GB</small>
</strong>Arbeitsspeicher</span>
</div>
<svg class="demo-chart" viewBox="0 0 320 55" aria-hidden="true">
<path d="M0 44 L20 40 L40 43 L60 18 L80 31 L100 26 L120 35 L140 13 L160 24 L180 20 L200 30 L220 9 L240 23 L260 17 L280 25 L300 12 L320 18"/>
</svg>
<button class="demo-resize" type="button" data-resize aria-label="Größe ändern: Server">↘</button>
</article>
</div>
<div class="demo-dock" aria-label="Apps aktiv">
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
<img src="__AIO_ASSET__/screenshots/light/catalog.png?v=liquid-glass-20261125" data-preview-image="catalog" alt="Katalog — AIO-App-Screenshot" width="1280" height="720" loading="lazy">
</div>
<div class="preview-panel" id="preview-panel-settings" role="tabpanel" aria-labelledby="preview-tab-settings" data-panel="settings" hidden>
<img src="__AIO_ASSET__/screenshots/light/settings.png?v=liquid-glass-20261125" data-preview-image="settings" alt="Einstellungen — AIO-App-Screenshot" width="1280" height="720" loading="lazy">
</div>
</div>
<p class="preview-caption">Interaktive Vorschau · Beispieldaten<span aria-hidden="true"> · </span>
<span data-preview-status role="status">Nur eine Vorschau · dein Server bleibt unverändert</span>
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
<p>Probiere es aus: Widgets anordnen öffnen, dann Karten verschieben, vergrößern oder hinzufügen. Diese vereinfachte Demo ist nicht dein Server.</p>
</div>
<noscript>
<p class="landing-note">Ohne JavaScript bleibt die Vorschau statisch. Anleitungen und Screenshots funktionieren weiterhin.</p>
</noscript>
<section class="landing-section" id="how-it-works">
<div class="section-heading">
<p class="eyebrow">VON DER INSTALLATION ZUM ALLTAG</p>
<h2>Einfach anfangen. Weiter wachsen.</h2>
</div>
<ol class="widget-steps timeline-steps">
<li><span class="step-number">1</span><div><h3>Auf deinem Server installieren</h3><p>Wähle unten Docker, Unraid, Synology oder TrueNAS. Die Anleitung erklärt Speicher, Berechtigungen und den Start von AIO.</p></div></li>
<li><span class="step-number">2</span><div><h3>Apps auswählen</h3><p>Erstelle dein Administratorkonto und folge dem Assistenten. Wähle deinen Medienserver und die benötigten Tools; weitere Apps kannst du später ergänzen.</p></div></li>
<li><span class="step-number">3</span><div><h3>AIO verbindet die Tools</h3><p>AIO richtet unterstützte Verbindungen, Download-Clients und Bibliotheksordner ein. Zugangsdaten und Medienquellen ergänzt du selbst.</p></div></li>
<li><span class="step-number">4</span><div><h3>Individuell einrichten</h3><p>Öffne deine Apps über ein Dashboard. Ordne Widgets an und richte Backups, Updates und erweiterte Optionen nach Bedarf ein.</p></div></li>
</ol>
<div class="section-actions">
<p><a class="landing-text-link" href="ADVANCED.md">Du betreibst bereits einen Medienserver? Lies die erweiterten Anleitungen, bevor du deine bestehende Einrichtung änderst.</a></p>
</div>
</section>
<section class="landing-section widget-section" id="widgets">
<div class="section-heading">
<p class="eyebrow">HOME, WIE DU ES MAGST</p>
<h2>Platz für das, was dir wichtig ist.</h2>
<p>Gestalte deine Startseite selbst. Probiere die Vorschau oben und mache es danach in AIO genauso.</p>
<a href="#app-preview" class="landing-text-link" data-try-widgets>Widget-Demo ausprobieren ↑</a>
</div>
<ol class="widget-steps">
<li>
<span class="step-number">1</span>
<div>
<h3>Layout öffnen</h3>
<p>Wähle auf Home das Symbol mit vier Blöcken neben den Seitentabs. Griffe und eine Bearbeitungsleiste erscheinen.</p>
</div>
</li>
<li>
<span class="step-number">2</span>
<div>
<h3>Widgets verschieben</h3>
<p>Ziehe ein Widget an seinen neuen Platz. Auf dem Handy benutzt du den Griff, damit du weiterhin scrollen kannst.</p>
</div>
</li>
<li>
<span class="step-number">3</span>
<div>
<h3>Größe anpassen</h3>
<p>Ziehe die untere rechte Ecke oder öffne die Widget-Einstellungen und wähle eine Größe. Dort kannst du es auch entfernen.</p>
</div>
</li>
<li>
<span class="step-number">4</span>
<div>
<h3>Fehlendes hinzufügen</h3>
<p>Wähle Widget hinzufügen, dann Diese Größe oder Jede Größe und das Widget. Änderungen werden automatisch gespeichert; beende mit Fertig.</p>
</div>
</li>
</ol>
<p class="section-footnote">Handy, Tablet und Desktop können eigene Layouts haben. Leere Widgets können außerhalb des Editors verschwinden, bis die verbundene App Inhalte liefert.</p>
</section>
<section class="landing-section feature-row">
<div>
<p class="eyebrow">DER KATALOG</p>
<h2>Deine vertrauten Tools.<br>
<span class="gradient-text">An einem Ort verwaltet.</span>
</h2>
<p>Wähle Entdecken, Meine Apps oder eine Kategorie in der Seitenleiste. Öffnen startet die App; Name oder Symbol öffnen ihre Einstellungen.</p>
</div>
<figure class="feature-shot">
<img src="__AIO_ASSET__/screenshots/light/catalog.png?v=liquid-glass-20261125" data-theme-image="catalog" alt="Katalog" width="1280" height="720" loading="lazy">
</figure>
</section>
<section class="landing-section feature-row reverse">
<div>
<p class="eyebrow">WENIGER AUFWAND. MEHR KONTROLLE.</p>
<h2>Einmal richtig einrichten.</h2>
<p>Einstellungen sind in Gruppen mit Suche aufgeteilt. Profil und Darstellung stehen unter Persönlich, Verbindungen unter Verbindungen und Updates und Sicherungen unter Wartung.</p>
<p>Schwebende Glasnavigation und App-Leiste mit ruhigen Flächen für Medien und Einstellungen.</p>
<a class="landing-text-link" href="USAGE.md#screens">Dashboard kennenlernen →</a>
</div>
<figure class="feature-shot">
<img src="__AIO_ASSET__/screenshots/light/settings.png?v=liquid-glass-20261125" data-theme-image="settings" alt="Einstellungen" width="1280" height="720" loading="lazy">
</figure>
</section>
<section class="landing-section" id="install">
<div class="section-heading">
<p class="eyebrow">LOS GEHT’S</p>
<h2>Beginne mit deinem Server.</h2>
<p>Wähle deine Plattform. Wir begleiten dich Schritt für Schritt.</p>
</div>
<div class="platform-grid">
<a class="platform-card" href="deploy/UNRAID.md">
<span class="platform-symbol" aria-hidden="true"><img src="__AIO_ASSET__/assets/platforms/unraid.svg" alt="" width="20" height="20"></span>
<h3>Unraid</h3>
<p>Unraid? Starte mit der Vorlage und SSD-Downloadspeicher.</p>
<span class="platform-arrow" aria-hidden="true">→</span>
</a>
<a class="platform-card" href="deploy/SYNOLOGY.md">
<span class="platform-symbol" aria-hidden="true"><img src="__AIO_ASSET__/assets/platforms/synology.svg" alt="" width="20" height="20"></span>
<h3>Synology</h3>
<p>Synology NAS? Zuerst Container Manager installieren, dann ein Projekt anlegen.</p>
<span class="platform-arrow" aria-hidden="true">→</span>
</a>
<a class="platform-card" href="deploy/DOCKER.md">
<span class="platform-symbol" aria-hidden="true"><img src="__AIO_ASSET__/assets/platforms/docker.svg" alt="" width="20" height="20"></span>
<h3>Docker</h3>
<p>Docker auf einem anderen Server? Nutze die Einrichtung mit einem Container.</p>
<span class="platform-arrow" aria-hidden="true">→</span>
</a>
<a class="platform-card" href="deploy/TRUENAS.md">
<span class="platform-symbol" aria-hidden="true"><img src="__AIO_ASSET__/assets/platforms/truenas.svg" alt="" width="20" height="20"></span>
<h3>TrueNAS</h3>
<p>TrueNAS SCALE? Folge der Anleitung für eine eigene App.</p>
<span class="platform-arrow" aria-hidden="true">→</span>
</a>
</div>
</section>
<section class="landing-section beginner-callout">
<span class="beginner-symbol" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5V5a2 2 0 0 1 2-2h13v15H6a2 2 0 0 0-2 2v0a2 2 0 0 0 2 2h13"/><path d="M9 8h6M9 11.5h4"/></svg></span>
<div>
<h2>Neu dabei? Hier geht’s los.</h2>
<p>Du musst nicht jede App kennen. Die Anleitung erklärt Voraussetzungen, Klicks und das Ergebnis des nächsten Schritts.</p>
<a class="landing-button primary" href="INSTALL.md">Installationsanleitung →</a>
</div>
<p class="advanced-route-link"><a href="ADVANCED.md" class="landing-text-link">Erweiterte Einrichtung →</a></p>
</section>
<section class="landing-section landing-faq">
<div class="section-heading">
<p class="eyebrow">FAQ</p>
<h2>Gut zu wissen.</h2>
</div>
<details>
<summary>Brauche ich alle Apps?</summary>
<p>Nein. Beginne mit einem Medienserver und den nötigen Tools. Weitere Apps kannst du später im Katalog hinzufügen.</p>
</details>
<details>
<summary>Wo liegen meine Filme und Serien?</summary>
<p>Auf deinem Server. SSD-Staging kann Downloads und Entpacken beschleunigen; die Bibliothek darf auf HDDs bleiben.</p>
</details>
<details>
<summary>Brauche ich VPN oder eine Domain?</summary>
<p>Nicht für den Start im Heimnetz. Beides lässt sich später einrichten.</p>
</details>
<details>
<summary>Ist das ein echter Server im Browser?</summary>
<p>Nein. Das Dashboard ist eine Demo mit Beispieldaten. Katalog und Einstellungen zeigen echte AIO-Screenshots. Es gibt keine Verbindung zu deinem Server.</p>
</details>
</section>
<section class="landing-section landing-end">
<h2>Deine Medien. Entspannter verwaltet.</h2>
<p>Selbst gehostet. Open Source. Deine Medientools zusammen.</p>
<a class="landing-button primary" href="#install">AIO installieren ↑</a>
<a class="landing-button" href="https://github.com/Qballjos/aio-media-server-manager">Auf GitHub ansehen</a>
</section>
</div>
