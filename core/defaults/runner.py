"""Glue between the integration engine and the defaults rules."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import requests

from core.defaults.catalog import build_rules
from core.defaults.engine import run_defaults
from dataclasses import replace

from core import gpu_probe
from core.defaults.facts import Facts, build_facts
from core.defaults.ledger import Ledger
from core.defaults import review
from core.integrations.credentials import get_application_api_key

LEDGER_NAME = "defaults_state.json"
APPS = (
    "sonarr",
    "radarr",
    "lidarr",
    "prowlarr",
    "sabnzbd",
    "neutarr",
    "recyclarr",
    "plex",
    "jellyfin",
    "qbittorrent",
    "cleanuparr",
    "seerr",
    "bazarr",
    "grimmory",
)
_MEDIA_LISTS = {"sonarr": "/api/v3/series", "radarr": "/api/v3/movie"}


def count_media(facts: Facts) -> dict[str, int | None]:
    """Items held by each library app; None when it cannot be read."""
    counts: dict[str, int | None] = {}
    for app, path in _MEDIA_LISTS.items():
        if not facts.answering(app):
            continue
        try:
            resp = requests.get(
                f"http://127.0.0.1:{facts.ports[app]}{path}",
                headers={"X-Api-Key": get_application_api_key(app) or ""},
                timeout=8.0,
            )
            data = resp.json() if resp.status_code == 200 else None
            counts[app] = len(data) if isinstance(data, list) else None
        except Exception:
            counts[app] = None
    return counts


def with_hardware(facts: Facts) -> Facts:
    """Add the GPU proof and Plex Pass state, only when a media server could use them."""
    if not (facts.answering("jellyfin") or facts.answering("plex")):
        return facts
    gpus = gpu_probe.probe_gpus(arch=facts.arch)
    plex_pass = None
    if facts.answering("plex"):
        from core.integrations.plex import PlexClient

        plex_pass = PlexClient(
            port=facts.ports["plex"], config_dir=facts.config_dirs.get("plex")
        ).plex_pass()
    return replace(facts, gpus=gpus, plex_pass=plex_pass)


def run_defaults_phase(
    *,
    config_dir: Path,
    installed: Callable[[str], bool],
    running: Callable[[str], bool],
    port_for: Callable[[str, int], int],
    config_dir_for: Callable[[str], Any],
    wizard_selections: dict[str, Any],
) -> list[dict[str, Any]]:
    facts = build_facts(
        installed=installed,
        running=running,
        port_for=port_for,
        config_dir_for=config_dir_for,
        wizard_selections=wizard_selections,
        apps=APPS,
    )
    facts = with_hardware(facts)
    return run_defaults(
        facts,
        build_rules(),
        Ledger(Path(config_dir) / LEDGER_NAME),
        lambda: count_media(facts),
    )


def _ledger(config_dir: Path) -> Ledger:
    return Ledger(Path(config_dir) / LEDGER_NAME)


def list_recommendations(config_dir: Path) -> list[dict[str, Any]]:
    return review.list_pending(build_rules(), _ledger(config_dir))


def apply_recommendation(config_dir: Path, rule_id: str, **facts_kwargs: Any) -> None:
    facts = with_hardware(build_facts(apps=APPS, **facts_kwargs))
    review.apply_pending(facts, build_rules(), _ledger(config_dir), rule_id)


def dismiss_recommendation(config_dir: Path, rule_id: str) -> None:
    review.dismiss_pending(build_rules(), _ledger(config_dir), rule_id)
