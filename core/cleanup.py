"""Settings → Maintenance: find and remove leftovers, and shrink app SQLite databases.

Media libraries are never touched. Leftovers are only things the manager itself created (old program folders and
settings snapshots from updates, old app logs). Shrinking runs SQLite VACUUM on each installed app's database with the
app stopped and a settings snapshot taken first.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Any

from applications.base import BaseApplication
from core.backup_manager import BackupManager
from core.settings import Settings
from core.supervisor import ProcessSupervisor

logger = logging.getLogger(__name__)

LOG_MAX_AGE_DAYS = 14
_SQLITE_MAGIC = b"SQLite format 3\x00"
# Plex's database uses custom tokenizers and is large; it is only shrunk when the user asks for it.
_PLEX = "plex"
_SKIP_DIRS = {
    "backups",
    "cache",
    "logs",
    "tmp",
    ".sessions",
    "MediaCover",
    "Backups",
    "backup",
}

_job: dict[str, Any] = {
    "state": "idle",
    "steps": [],
    "results": [],
    "started_at": None,
    "finished_at": None,
}


def _size(path: Path) -> int:
    try:
        if path.is_file():
            return path.stat().st_size
        return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())
    except OSError:
        return 0


def _is_sqlite(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            return handle.read(16) == _SQLITE_MAGIC
    except OSError:
        return False


def database_files(plugin: BaseApplication) -> list[Path]:
    """SQLite files in an app's own config folder (not its backups or caches)."""
    root = plugin.config_dir
    if not root.is_dir():
        return []
    found: list[Path] = []
    for path in root.rglob("*.db"):
        if any(part in _SKIP_DIRS for part in path.relative_to(root).parts[:-1]):
            continue
        if path.is_file() and _is_sqlite(path):
            found.append(path)
    return sorted(found)


def _leftover_installs(plugin: BaseApplication) -> list[Path]:
    return sorted(plugin.install_dir.parent.glob(f".{plugin.name}.pre-update*"))


def _update_snapshots(settings: Settings, name: str) -> list[Path]:
    folder = BackupManager(settings).snapshot_root / name
    return sorted(folder.glob(f"{name}-*.tar.gz")) if folder.is_dir() else []


def _old_logs(settings: Settings) -> list[Path]:
    folder = Path(settings.config_dir) / "logs"
    if not folder.is_dir():
        return []
    cutoff = time.time() - LOG_MAX_AGE_DAYS * 86400
    return sorted(
        p for p in folder.iterdir() if p.is_file() and p.stat().st_mtime < cutoff
    )


def scan(settings: Settings, plugins: list[BaseApplication]) -> dict[str, Any]:
    installed = [p for p in plugins if p.is_installed()]
    leftovers = {
        "old_versions": [
            str(p) for plugin in installed for p in _leftover_installs(plugin)
        ],
        "update_backups": [
            str(p)
            for plugin in installed
            for p in _update_snapshots(settings, plugin.name)
        ],
        "old_logs": [str(p) for p in _old_logs(settings)],
    }
    sizes = {
        kind: sum(_size(Path(p)) for p in paths) for kind, paths in leftovers.items()
    }
    databases = []
    supervisor = ProcessSupervisor.get()
    for plugin in installed:
        files = database_files(plugin)
        if not files:
            continue
        databases.append(
            {
                "name": plugin.name,
                "display_name": plugin.manifest.display_name,
                "bytes": sum(_size(f) for f in files),
                "files": [
                    {"name": str(f.relative_to(plugin.config_dir)), "bytes": _size(f)}
                    for f in files
                ],
                "running": supervisor.status(plugin.name).value == "running",
                "needs_opt_in": plugin.name == _PLEX,
            }
        )
    return {
        "leftovers": [
            {"kind": kind, "count": len(paths), "bytes": sizes[kind]}
            for kind, paths in leftovers.items()
        ],
        "leftover_bytes": sum(sizes.values()),
        "databases": databases,
        "job": public_job(),
    }


def drop_update_backup(settings: Settings, name: str) -> int:
    """Delete an app's settings snapshots from updates; returns the bytes freed."""
    freed = 0
    for path in _update_snapshots(settings, name):
        freed += _size(path)
        path.unlink(missing_ok=True)
    return freed


def public_job() -> dict[str, Any]:
    return {**_job, "steps": list(_job["steps"]), "results": list(_job["results"])}


def _step(message: str) -> None:
    _job["steps"].append({"at": time.time(), "message": message})
    _job["steps"] = _job["steps"][-200:]


def _remove(path: Path) -> int:
    freed = _size(path)
    if path.is_dir():
        shutil.rmtree(path, ignore_errors=True)
    else:
        path.unlink(missing_ok=True)
    return freed


def _vacuum(path: Path) -> dict[str, Any]:
    before = _size(path)
    free = shutil.disk_usage(path.parent).free
    if free < before * 1.2:
        return {
            "file": path.name,
            "ok": False,
            "reason": "Not enough free disk space to shrink it safely",
            "before": before,
            "after": before,
        }
    conn = sqlite3.connect(str(path), timeout=30)
    try:
        check = conn.execute("PRAGMA integrity_check").fetchone()
        if not check or check[0] != "ok":
            return {
                "file": path.name,
                "ok": False,
                "reason": "The database failed its integrity check, so it was left as is",
                "before": before,
                "after": before,
            }
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.execute("VACUUM")
    except sqlite3.Error as exc:
        return {
            "file": path.name,
            "ok": False,
            "reason": str(exc),
            "before": before,
            "after": _size(path),
        }
    finally:
        conn.close()
    return {
        "file": path.name,
        "ok": True,
        "reason": "",
        "before": before,
        "after": _size(path),
    }


async def _shrink_app(
    plugin: BaseApplication, settings: Settings
) -> list[dict[str, Any]]:
    label = plugin.manifest.display_name
    files = database_files(plugin)
    if not files:
        return []
    supervisor = ProcessSupervisor.get()
    was_running = supervisor.status(plugin.name).value == "running"
    results: list[dict[str, Any]] = []
    if was_running:
        _step(f"Stopping {label}…")
        await supervisor.stop(plugin.name)
    try:
        _step(f"Backing up {label}'s settings…")
        await asyncio.to_thread(
            BackupManager(settings).snapshot_application, plugin.name
        )
        for path in files:
            _step(f"Shrinking {label}: {path.name}…")
            result = await asyncio.to_thread(_vacuum, path)
            result["app"] = plugin.name
            results.append(result)
    finally:
        if was_running:
            _step(f"Starting {label}…")
            try:
                await supervisor.start(
                    name=plugin.name,
                    cmd=plugin.start_command(),
                    cwd=plugin.working_directory(),
                    env=plugin.extra_env(),
                    log_dir=Path(settings.config_dir) / "logs",
                )
            except (
                Exception
            ) as exc:  # the app stays stopped; say so instead of hiding it
                logger.warning("Shrunk %s but could not start it: %s", plugin.name, exc)
                results.append(
                    {
                        "app": plugin.name,
                        "file": "",
                        "ok": False,
                        "reason": f"{label} is stopped: {exc}",
                        "before": 0,
                        "after": 0,
                    }
                )
    return results


async def run(
    settings: Settings,
    plugins: list[BaseApplication],
    *,
    leftovers: list[str],
    shrink: list[str],
    include_plex: bool = False,
) -> None:
    """Do the chosen cleanup in the background. Poll ``public_job`` for progress."""
    _job.update(
        state="running", steps=[], results=[], started_at=time.time(), finished_at=None
    )
    by_name = {p.name: p for p in plugins if p.is_installed()}
    try:
        freed = 0
        kinds = set(leftovers)
        if "old_versions" in kinds:
            _step("Removing old program versions…")
            for plugin in by_name.values():
                for path in _leftover_installs(plugin):
                    freed += _remove(path)
        if "update_backups" in kinds:
            _step("Removing settings backups from updates…")
            for name in by_name:
                freed += drop_update_backup(settings, name)
        if "old_logs" in kinds:
            _step("Removing old logs…")
            for path in _old_logs(settings):
                freed += _remove(path)
        if kinds:
            _job["results"].append(
                {
                    "app": "",
                    "file": "leftovers",
                    "ok": True,
                    "reason": "",
                    "before": freed,
                    "after": 0,
                }
            )
        for name in shrink:
            plugin = by_name.get(name)
            if not plugin or (name == _PLEX and not include_plex):
                continue
            _job["results"].extend(await _shrink_app(plugin, settings))
        _step("Done")
        _job["state"] = "done"
    except Exception as exc:
        logger.exception("Cleanup failed")
        _step(f"Cleanup stopped: {exc}")
        _job["state"] = "failed"
    finally:
        _job["finished_at"] = time.time()


def is_running() -> bool:
    return _job["state"] == "running"
