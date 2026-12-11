"""Facts snapshot. Rules read this; they never probe the appliance themselves."""

from __future__ import annotations

import platform
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

MEDIA_SERVERS = ("plex", "jellyfin")


@dataclass(frozen=True)
class Facts:
    installed: frozenset[str] = frozenset()
    running: frozenset[str] = frozenset()
    primary_media_server: Literal["plex", "jellyfin"] | None = None
    arch: str = "amd64"
    gpus: tuple[Any, ...] = ()  # filled by the hardware probe (rollout step 4)
    plex_pass: bool | None = None  # filled by rollout step 4
    ports: dict[str, int] = field(default_factory=dict)
    config_dirs: dict[str, Any] = field(default_factory=dict)

    @property
    def media_servers(self) -> frozenset[str]:
        return self.installed & frozenset(MEDIA_SERVERS)

    def answering(self, app: str) -> bool:
        return app in self.installed and app in self.running


def normalize_arch(machine: str) -> str:
    return "arm64" if machine.lower() in {"aarch64", "arm64"} else "amd64"


def primary_media_server(
    installed: frozenset[str], wizard_choice: object
) -> str | None:
    servers = installed & frozenset(MEDIA_SERVERS)
    if isinstance(wizard_choice, str) and wizard_choice in servers:
        return wizard_choice
    return next(iter(servers)) if len(servers) == 1 else None


def build_facts(
    *,
    installed: Callable[[str], bool],
    running: Callable[[str], bool],
    port_for: Callable[[str, int], int],
    config_dir_for: Callable[[str], Any],
    wizard_selections: dict[str, Any],
    apps: tuple[str, ...],
) -> Facts:
    inst = frozenset(name for name in apps if installed(name))
    return Facts(
        installed=inst,
        running=frozenset(name for name in inst if running(name)),
        primary_media_server=primary_media_server(
            inst, wizard_selections.get("media_server")
        ),
        arch=normalize_arch(platform.machine()),
        ports={name: port_for(name, 0) for name in inst},
        config_dirs={name: config_dir_for(name) for name in inst},
    )
