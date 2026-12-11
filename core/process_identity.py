"""Apply the configured appliance identity to catalog processes, not host helpers."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from core.settings import settings


def _own_tree(path: Path, uid: int, gid: int) -> None:
    """Migrate app-owned state without following links into libraries or host paths."""
    if path.is_symlink():
        raise RuntimeError(
            f"Cannot prepare application ownership through symlink: {path}"
        )
    path.mkdir(parents=True, exist_ok=True)
    for root, dirs, files in os.walk(path, followlinks=False):
        for target in (Path(root), *(Path(root) / name for name in dirs + files)):
            if target.is_symlink():
                continue
            try:
                info = target.lstat()
                # Leftover sockets/FIFOs (e.g. mysql.sock) are recreated by the app;
                # some filesystems (Docker Desktop virtiofs) refuse to chown them.
                if stat.S_ISSOCK(info.st_mode) or stat.S_ISFIFO(info.st_mode):
                    continue
                if (info.st_uid, info.st_gid) != (uid, gid):
                    os.chown(target, uid, gid, follow_symlinks=False)
            except FileNotFoundError:
                # Apps can remove temporary state while another service starts.
                continue


# Manager-only configuration and credentials that child apps must not inherit.
_SECRET_ENV_NAMES = frozenset({"GITHUB_TOKEN", "GH_TOKEN"})
_SECRET_ENV_MARKERS = (
    "TOKEN",
    "PASSWORD",
    "PASSWD",
    "SECRET",
    "CREDENTIAL",
    "PRIVATE_KEY",
    "API_KEY",
)


def _is_manager_only_env(name: str) -> bool:
    upper = name.upper()
    if upper.startswith("AMM_") or upper in _SECRET_ENV_NAMES or upper.endswith("_KEY"):
        return True
    return any(marker in upper for marker in _SECRET_ENV_MARKERS)


def child_environment(overlay: Mapping[str, str] | None = None) -> dict[str, str]:
    """Manager environment minus AMM_* settings and credentials, plus *overlay*.

    Children still get PATH, HOME, locale, TZ, PUID/PGID, proxies, JAVA_HOME,
    NVIDIA_*/GPU variables and so on; the app's own env (*overlay*) is applied
    last, so adapter-provided keys such as PLEX_CLAIM survive.
    """
    env = {
        key: value for key, value in os.environ.items() if not _is_manager_only_env(key)
    }
    if overlay:
        env.update(overlay)
    return env


def _drops_to_app_user() -> bool:
    return sys.platform == "linux" and os.geteuid() == 0


def app_user_spawn_options() -> dict:
    """subprocess kwargs that run a helper as PUID/PGID when the manager is root."""
    if not _drops_to_app_user():
        return {}
    return {
        "user": settings.puid,
        "group": settings.pgid,
        "extra_groups": [],
        "umask": 0o002,
    }


def own_for_app_user(*paths: Path) -> None:
    """Hand app-owned trees to PUID/PGID before a helper running as that user writes them."""
    if not _drops_to_app_user():
        return
    for path in paths:
        _own_tree(Path(path), settings.puid, settings.pgid)


def run_as_app_user(
    cmd: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
    **kwargs,
) -> subprocess.CompletedProcess:
    """Run app-owned code (venv python/pip, app binaries) as PUID, never as root.

    Those files are writable by PUID, so running them as root would let a
    compromised app escalate. *env* overlays a sanitized manager environment.
    """
    overlay = dict(env or {})
    options = app_user_spawn_options()
    if options and "HOME" not in overlay:
        overlay["HOME"] = str(_app_tool_home())
    return subprocess.run(
        [str(part) for part in cmd],
        env=child_environment(overlay),
        **options,
        **kwargs,
    )


def _app_tool_home() -> Path:
    """PUID-owned HOME (pip/npm caches) for helpers; root's HOME is not writable for PUID."""
    home = settings.cache_dir / "app-tools"
    if home.is_symlink():
        raise RuntimeError(f"Refusing symlinked helper home: {home}")
    home.mkdir(parents=True, exist_ok=True)
    os.chown(home, settings.puid, settings.pgid, follow_symlinks=False)
    return home


def prepare_process_identity(name: str, env: dict[str, str]) -> dict:
    """Return POSIX spawn options; namespace launchers drop identity inside the namespace."""
    if sys.platform != "linux":
        return {}

    from applications.catalog import PLUGIN_CLASSES
    from core.vpn import VPN_TUNNELED_APPS, vpn_manager

    plugin_class = next(
        (cls for cls in PLUGIN_CLASSES if cls.manifest.name == name), None
    )
    if plugin_class is None:
        return {}  # nginx and other privileged appliance helpers are not catalog apps.
    if name in VPN_TUNNELED_APPS and vpn_manager.uses_uid_isolation():
        # setpriv runs inside a private resolver mount namespace and selects UID 910.
        # Dropping privileges before that wrapper would break isolation.
        return {"umask": 0o002}

    uid, gid = settings.puid, settings.pgid
    if os.geteuid() != 0:
        if (os.geteuid(), os.getegid()) != (uid, gid):
            raise RuntimeError(
                f"Cannot launch {name} as PUID={uid}/PGID={gid} from this unprivileged manager"
            )
        return {"umask": 0o002}

    plugin = plugin_class(
        base_config_dir=settings.config_dir,
        base_install_dir=settings.install_dir,
        puid=uid,
        pgid=gid,
    )
    for path in (
        settings.config_dir / name,
        plugin.install_dir,
        settings.cache_dir / name,
        settings.config_dir / "logs" / name,
    ):
        _own_tree(path, uid, gid)
    plugin.config_dir.mkdir(parents=True, exist_ok=True)
    os.chown(plugin.config_dir, uid, gid, follow_symlinks=False)
    env.update(HOME=str(plugin.config_dir), USER=str(uid), LOGNAME=str(uid))

    if name in VPN_TUNNELED_APPS and vpn_manager.uses_netns_isolation():
        return {"umask": 0o002}  # ip netns exec must precede setpriv.

    # Keep GPU access without inheriting the manager's root supplementary groups.
    device_groups = {
        device.stat().st_gid
        for device in Path("/dev/dri").glob("*")
        if device.is_char_device() and device.stat().st_gid != 0
    }
    return {
        "user": uid,
        "group": gid,
        "extra_groups": sorted(device_groups),
        "umask": 0o002,
    }
