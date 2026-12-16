# Now playing card (design)

## Intent

See at a glance who is watching what, on which device, how hard the server is working for it, and from where.
The look follows a "now playing" card with large artwork, a playback badge, a progress line and details below.

## Goals

Restyle the existing **Now playing** Home widget, for Plex and Jellyfin:

- Artwork (backdrop) with the title logo over it; the title as text when there is no logo.
- A dot that pulses with a soft green glow while playing, steady amber when paused, and does not pulse with
  reduced motion. Paused is also written out, so colour is not the only signal.
- Year and runtime; for series also the episode code and name.
- A badge: Direct play, Direct stream, Transcode · hardware, or Transcode · software. Plain "Transcode" when the
  server does not say which.
- A progress line with elapsed time, percentage and time remaining.
- User, device and player app.
- Location: "Home" for local viewers. For remote viewers city and country plus the IP address.
- Several streams are swiped through, as now. Small widget sizes lower the artwork and drop detail lines.

## Non-goals

- No second now-playing widget: "Now playing backdrop" is retired, and saved layouts that had it show this card in
  the same spot (changed 2026-12-16, at the owner's request).
- No Dismiss button and no scrobbling status.
- No playback history, maps or stored locations.

## Location lookup

- Only public addresses of remote sessions are looked up, at `https://ipwho.is/{ip}` (free, no key, 1,000 requests
  a day, commercial use listed as allowed; checked 2026-12-16).
- Results are cached in memory per address, failures too, so the widget's polling does not repeat requests.
- A settings switch turns the lookup on. It is **off by default** (builder's call, open to correction): the manager
  is installed by others, and this sends their viewers' addresses to an outside service.
- With the switch off, or when the lookup fails, remote viewers show "Remote" and the address.
- A loopback address means a local proxy or tunnel hid the viewer. Show no location rather than "Home". Jellyfin
  behind a reverse proxy or in Docker bridge mode may still report viewers as local; this is a known limit.
- Addresses are never logged, and are not added to what Homey or TV tokens can read.

## Constraints

- Admin only, as the status endpoint is now.
- Existing session fields (`device`, `transcoding`, `minutes_left`, ...) keep their meaning; other widgets, Homey
  and power save read them.
- Server field names for hardware transcode and location must be confirmed against real Plex and Jellyfin session
  responses (read-only, private data removed before use as test fixtures).
- New strings get nl, de and fr entries. `DESIGN.md` applies.

## Approaches

Location:

- **Local database (DB-IP City Lite):** addresses stay on the server; about 125 MB on disk, a new library and a
  credit line.
- **Online lookup (chosen):** nothing to store or update; shares remote viewers' addresses and depends on the
  service.

Placement: one Now playing widget (chosen) over adding a third, or keeping the backdrop one beside it.

## Left to the builder

The lookup's settings placement, cache lifetime, the exact size breakpoints, and how Plex logos are fetched.
