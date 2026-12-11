"""Home launcher tiles: installed apps, their live state and the VPN banner."""

from __future__ import annotations

from typing import Any

from core.app_web_url import app_launch_url
from core.homepage_shared import _SICK_STATES, _port, hp
from core.install_jobs import get_job
from core.settings import settings
from core.vpn import VPN_TUNNELED_APPS, vpn_manager

_LAUNCHER_SKIP = frozenset({"recyclarr", "flaresolverr"})
_LAUNCHER_CATEGORY_ORDER = (
    "media",
    "requests",
    "automation",
    "indexers",
    "downloading",
    "subtitles",
    "optimization",
    "maintenance",
)


def _launcher_shell(host: str, scheme: str = "http") -> dict[str, Any]:
    catalog = hp.ApplicationCatalog()
    running = hp._running_names()
    seerr = catalog.has("seerr") and catalog.get("seerr").is_installed()
    seerr_running = seerr and "seerr" in running
    apps = _launcher_apps(catalog, running, host, scheme=scheme)
    return {
        "apps": apps,
        "vpn": _vpn_block(apps),
        "calendar": [],
        "downloads": [],
        "recent": [],
        "requests": [],
        "trending": [],
        "seerr": {
            "available": bool(seerr_running),
            "url": (
                hp._web_url("seerr", _port(catalog, "seerr", 5055), host, scheme)
                if seerr
                else None
            ),
        },
        "widgets": [
            {
                "widget": "home",
                "source": "amm",
                "level": "info",
                "detail": "Loading calendar and activity…",
            }
        ],
        "partial": True,
    }


def _launcher_apps(
    catalog: hp.ApplicationCatalog,
    running: set[str],
    host: str,
    processes: dict[str, dict[str, Any]] | None = None,
    *,
    scheme: str = "http",
) -> list[dict[str, Any]]:
    states = processes if processes is not None else hp._process_states()
    vpn_waiting = bool(settings.vpn_enabled) and not vpn_manager.tunneled_apps_allowed()
    apps: list[dict[str, Any]] = []
    for plugin in catalog.all_plugins():
        if plugin.name in _LAUNCHER_SKIP or not plugin.manifest.daemon:
            continue
        job = get_job(plugin.name) or {}
        if not plugin.is_installed() and job.get("status") not in {
            "queued",
            "installing",
            "configuring",
            "failed",
            "rollback_failed",
        }:
            continue
        proc = states.get(plugin.name) or {}
        state = str(
            proc.get("state") or ("running" if plugin.name in running else "stopped")
        )
        sick = bool(proc.get("is_crash_loop")) or state in _SICK_STATES
        tile_state, label = _launcher_state(
            plugin.name, plugin.name in running, sick, vpn_waiting
        )
        apps.append(
            {
                "name": plugin.name,
                "display_name": plugin.manifest.display_name,
                "category": plugin.manifest.category.value,
                "port": plugin.port,
                "running": plugin.name in running,
                "sick": sick,
                "state": tile_state,
                "state_label": label,
                "progress_message": job.get("message", ""),
                "progress_updated_at": job.get("updated_at"),
                "url": app_launch_url(
                    plugin.name, hp._web_url(plugin.name, plugin.port, host, scheme)
                ),
            }
        )
    order = {name: index for index, name in enumerate(_LAUNCHER_CATEGORY_ORDER)}
    apps.sort(
        key=lambda item: (
            order.get(item["category"], len(order)),
            item["display_name"].lower(),
        )
    )
    return apps


_STATE_LABELS = {
    "running": "",
    "unhealthy": "Unhealthy",
    "installing": "Installing…",
    "updating": "Updating…",
    "configuring": "Configuring…",
    "waiting_for_vpn": "Waiting for VPN",
    "stopped": "Stopped",
    "failed": "Setup failed",
    "rollback_failed": "Recovery incomplete",
}


def _launcher_state(
    name: str, running: bool, sick: bool, vpn_waiting: bool
) -> tuple[str, str]:
    """Why a launcher tile cannot be opened right now, with its label."""
    job = (get_job(name) or {}).get("status")
    if sick:
        state = "unhealthy"
    elif job in {"queued", "installing"}:
        state = "installing"
    elif job == "updating":
        state = "updating"
    elif job == "configuring":
        # The process may already run, but the post-install wiring is still busy.
        state = "configuring"
    elif job in {"failed", "rollback_failed"}:
        state = job
    elif running:
        state = "running"
    elif vpn_waiting and name in VPN_TUNNELED_APPS:
        state = "waiting_for_vpn"
    else:
        state = "stopped"
    return state, _STATE_LABELS[state]


def _vpn_block(apps: list[dict[str, Any]]) -> dict[str, Any]:
    """Tell Home why tunneled apps wait while the VPN switch is on but the tunnel is down."""
    if not settings.vpn_enabled:
        return {"enabled": False, "tunnel_up": True, "waiting": [], "last_error": ""}
    status = vpn_manager.status()
    return {
        "enabled": True,
        "tunnel_up": bool(status.get("tunnel_up")),
        "waiting": [
            app["name"] for app in apps if app.get("state") == "waiting_for_vpn"
        ],
        "last_error": str(status.get("last_error") or ""),
    }
