"""The administrator's Cinema header: newest titles with artwork and a play link, read with the server's key."""

from __future__ import annotations

import logging
from urllib.parse import quote
from xml.etree import ElementTree as ET

import requests

import core.homepage as hp
from core.integrations.jellyfin import jellyfin_auth_headers
from core.integrations.media_titles import jellyfin_titles, plex_titles
from core.integrations.plex import PlexClient

logger = logging.getLogger(__name__)


def _art(source: str, ident: str, image: str, width: int, height: int) -> str:
    return f"/api/homepage/art?source={source}&item_id={quote(ident, safe='')}&image={image}&fillWidth={width}&fillHeight={height}"


def _jellyfin(plugin, host: str, scheme: str) -> list[dict]:
    headers = jellyfin_auth_headers(hp.get_application_api_key("jellyfin", plugin.config_dir))
    rows = jellyfin_titles(f"http://127.0.0.1:{plugin.port}", headers, None)
    web = hp._web_url("jellyfin", plugin.port, host, scheme).rstrip("/")
    for row in rows:
        row["playUrl"] = f"{web}/web/#/details?id={quote(row['id'], safe='')}"
    return rows


def _plex(plugin, host: str, scheme: str) -> list[dict]:
    client = PlexClient(port=plugin.port, config_dir=plugin.config_dir)
    headers = client._headers()
    identity = requests.get(f"{client.base_url}/identity", headers=headers, timeout=5)
    server = identity.json()["MediaContainer"]["machineIdentifier"]
    listing = requests.get(f"{client.base_url}/library/sections", headers=headers, timeout=5)
    sections = {
        str(row.get("key"))
        for row in listing.json()["MediaContainer"].get("Directory", [])
        if row.get("type") in ("movie", "show") and str(row.get("key")).isdigit()
    }
    rows = plex_titles(client.base_url, headers, sections)
    web = hp._web_url("plex", plugin.port, host, scheme).rstrip("/")
    for row in rows:
        key = quote(f"/library/metadata/{row['id']}", safe="")
        row["playUrl"] = f"{web}/web/index.html#!/server/{quote(server, safe='')}/details?key={key}"
    return rows


def admin_titles(host: str, scheme: str = "http") -> list[dict]:
    """Jellyfin's titles, else Plex's; empty when neither has any, so Home keeps a plain header."""
    catalog = hp.ApplicationCatalog()
    running = hp._running_names()
    for source, read in (("jellyfin", _jellyfin), ("plex", _plex)):
        if not (catalog.has(source) and source in running):
            continue
        try:
            rows = read(catalog.get(source), host, scheme)
        except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError, ET.ParseError) as exc:
            logger.debug("Cinema titles from %s unavailable: %s", source, type(exc).__name__)
            continue
        if not rows:
            continue
        for row in rows:
            row["backdropUrl"] = _art(source, row["id"], "Backdrop", 1920, 1080)
            row["thumbUrl"] = _art(source, row["id"], "Backdrop", 256, 144)
            row["logoUrl"] = _art(source, row["id"], "Logo", 800, 310) if row.pop("hasLogo") else None
            row["playProvider"] = source
        return rows
    return []
