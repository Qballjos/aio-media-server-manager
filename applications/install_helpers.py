"""Shared install helpers for source-based catalog plugins."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path


def write_runner(path: Path, lines: list[str]) -> Path:
    """Write an executable launch script.

    GitHub source zips often unpack a package directory named after the app
    (``bazarr/``, ``sabnzbd/``). If *path* is already that directory, write
    ``run-{name}`` beside it instead of failing with EISDIR.
    """
    from core.storage import chmod_nofollow, write_text_nofollow

    target = path
    if target.is_dir() and not target.is_symlink():
        target = path.parent / f"run-{path.name}"
    # The install dir is PUID-owned: replace the entry atomically instead of
    # writing (and chmodding) through a symlink the app may have planted.
    write_text_nofollow(target, "\n".join(lines) + "\n", mode=0o755)
    mode = target.lstat().st_mode
    executable = stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
    if mode & executable != executable:
        chmod_nofollow(target, stat.S_IMODE(mode) | executable)
    return target


def child_python() -> str:
    """Interpreter for apps that do not support the manager's Python (e.g. 3.14)."""
    for candidate in (
        os.environ.get("AMM_CHILD_PYTHON"),
        os.environ.get("AMM_PYTHON_313"),
        "/opt/python3.13/bin/python3.13",
        "/opt/python3.13/bin/python3",
    ):
        if candidate and Path(candidate).is_file():
            return candidate
    return sys.executable


def run_app_tool(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    """Run venv python/pip as PUID/PGID: the install dir is app-writable, so never as root."""
    from core.process_identity import run_as_app_user

    return run_as_app_user(cmd, **kwargs)


def create_venv(install_root: Path, python: str | None = None) -> Path:
    from core.process_identity import own_for_app_user

    venv_dir = install_root / "venv"
    interpreter = python or python_bin()
    own_for_app_user(install_root)
    run_app_tool(
        [interpreter, "-m", "venv", str(venv_dir)],
        check=True,
        capture_output=True,
        text=True,
    )
    pip = venv_bin(venv_dir, "pip")
    run_app_tool(
        [str(pip), "install", "--upgrade", "pip"],
        check=True,
        capture_output=True,
        text=True,
    )
    return venv_dir


def venv_bin(venv_dir: Path, name: str) -> Path:
    posix = venv_dir / "bin" / name
    if posix.is_file():
        return posix
    windows = venv_dir / "Scripts" / f"{name}.exe"
    if windows.is_file():
        return windows
    alt = venv_dir / "Scripts" / name
    return alt if alt.is_file() else posix


def python_bin() -> str:
    return sys.executable


def launch_argv(executable: Path, extra: list[str] | None = None) -> list[str]:
    """Build an argv that can actually execve the target.

    Python sources (``bazarr.py``, ``SABnzbd.py``) are not ELF binaries; starting
    them without an interpreter yields ``OSError: [Errno 8] Exec format error``.
    """
    extra = extra or []
    if executable.suffix.lower() == ".py":
        return [python_bin(), str(executable), *extra]
    return [str(executable), *extra]


def npm_bin() -> str | None:
    return shutil.which("npm")


def node_bin() -> str | None:
    return shutil.which("node")
