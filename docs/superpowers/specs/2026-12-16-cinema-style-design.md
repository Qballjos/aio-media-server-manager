# Cinema style (design)

## Intent

A second look for the app, next to Liquid Glass, that feels like the household's own media library: its newest
films and series roll past at the top of Home, and the accent colour comes from the picture on screen and changes
with it. It must still do the dashboard's job: see what is new and coming, find or request something, and see that
everything runs.

The owner approved this direction from a throwaway mock built on their own library data (2026-12-16).

## Goals

- A **Style** choice in Appearance: **Liquid Glass** (default, unchanged) or **Cinema**, for the administrator and for
  media accounts.
- A rolling header on Home: full-width backdrop, the title's own logo (text when there is none), one line about it,
  **Play** and **More info**, and small thumbnails to jump to a title.
- Only the hue is taken from the picture. Lightness and chroma are fixed, so every picture reads the same.
- Solid dark surfaces without backdrop blur, one typeface (Figtree), compact widget headings.
- The same widgets, in the same saved grid, movable and resizable as now.
- Works with Jellyfin and with Plex.
- Desktop and phone.

## Non-goals

- No change to Liquid Glass, its themes, wallpapers or saved settings. Turning Cinema off restores them exactly.
- No light version of Cinema.
- No trailers or video in the header.
- No filtering on watched state or age rating beyond what the media server already allows the account to see.

## Constraints

- A media account sees only titles its own Jellyfin or Plex sign-in may see. The administrator artwork route uses the
  server's API key and must never serve a media account. Backdrop and logo for members are fetched with the member's
  token, with the same per-title check as posters, and cached privately.
- The picture colour is never saved. It does not touch status colours, danger buttons or the focus ring, which keep
  their own colours and the saved accent.
- The sign-in screen shows no library art: it gets the Cinema surfaces on a plain background.
- Reduced motion: no drift, no automatic rolling, colour follows only a manual choice.
- Rolling pauses while the tab is hidden and while the pointer or keyboard focus is on the header.
- The header list is fetched once per visit. It does not poll the media server.
- No new dependencies. UI text in English with Dutch, German and French entries.

## Approaches

1. **A style layer over the existing Home (chosen).** A `data-style` attribute, one stylesheet, and two new
   components (header and status strip). Widgets keep their code, so fixes and new widgets arrive in both styles.
2. **A separate Cinema Home page.** More freedom in layout, but every widget, drag and resize would exist twice.
   Rejected.
3. **A theme only (colours and wallpaper).** Cheap, but it is the look the owner already rejected.

## How it looks

```
+--------------------------------------------------------------+
| brand   Home Catalog Settings        [ search ]     avatar   |
|                                                              |
|  greeting                                                    |
|  TITLE LOGO                  (backdrop of a new title)       |
|  Film from 2025                                              |
|  [Play] [More info]                        [] [] [] [] [] [] |
+--------------------------------------------------------------+
| Now playing          | Downloads | Storage   | Apps          |   admin only
+--------------------------------------------------------------+
| the person's own widget grid                                 |
+--------------------------------------------------------------+
|                          app dock                            |
```

## Parts

**Choosing the style.** Stored with the visual preferences in the profile for the administrator, and in the browser for
media accounts, like the other appearance choices. While Cinema is on, the app is dark, and the glass, wallpaper and
colour-mode controls are hidden with a short line saying why.

**Header.** The six newest films and series from the media server that have a backdrop, one every nine seconds with a
crossfade. **Play** opens the title in Jellyfin or Plex. **More info** opens the existing title card. With no media
server, no titles or an error, the header collapses to greeting and search on a plain background.

**Status strip (administrator).** Now playing, downloads, free storage and apps running, from the data Home already
loads. It is part of the style, not a grid widget.

**Widgets.** Same components with Cinema surfaces. In a wide tile, the upcoming list shows as a row of 16:9 pictures
with the time on them; in a narrow tile it stays a list.

**Other pages.** Catalog, Settings and dialogs get the same surfaces and accent. No header there.

**Phone.** The header is shorter, the logo is centred and the thumbnails become dots.

## Decisions for the owner to check

1. In Cinema, greeting and search live in the header. Their places in the grid are skipped, not deleted.
2. The status strip is fixed under the header. If Now playing, Storage or Server are also in the grid, they stay there.
3. Dark only.
4. The header takes its titles from the media server (recently added), not from Sonarr and Radarr, because that is the
   only source that respects what a media account may see. The mock used Sonarr and Radarr, so the titles and pictures
   can differ.

## Left to the builder

- Exact spacing, timing and surface values, within the above.
- Whether header data is one new endpoint or two (administrator and member), as long as the member path never uses the
  server's API key.

## Testing

- Unit tests: the header list and artwork for Jellyfin and Plex, a member refused a title outside their libraries, and
  the style value being validated and restored.
- Frontend tests: hue extraction, and choosing and leaving the style.
- One browser journey: choose Cinema, see the header, switch back.
- Plex is checked on the XPEnology appliance; the Unraid appliance only manages Jellyfin.
