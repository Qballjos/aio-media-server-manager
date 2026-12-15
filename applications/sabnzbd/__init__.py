from __future__ import annotations

import logging
import os
import shutil
import subprocess
from pathlib import Path

from applications.base import BaseApplication
from applications.install_helpers import (
    child_python,
    create_venv,
    launch_argv,
    run_app_tool,
    venv_bin,
    write_runner,
)
from applications.manifest import AppCategory, AppManifest, AppTier, InstallMethod
from core.installer import AppInstaller, InstallResult

logger = logging.getLogger(__name__)

# Import checks that passed, per venv. is_installed() runs on every Home poll and a fresh
# Python process can take a minute on a busy NAS; a rebuilt venv has a new inode and is checked again.
_IMPORTS_OK: set[tuple[str, int]] = set()

# SABnzbd 4.x serves its UI with CherryPy, 5.x with Starlette/uvicorn: either web stack counts.
_IMPORT_PROBE = (
    "import sabctools, importlib.util as u; "
    "assert u.find_spec('cherrypy') or u.find_spec('uvicorn')"
)

MANIFEST = AppManifest(
    name="sabnzbd",
    display_name="SABnzbd",
    description="Usenet downloader with a web interface, categories, and post-processing.",
    github_repo="sabnzbd/sabnzbd",
    upstream_url="https://github.com/sabnzbd/sabnzbd",
    tier=AppTier.CORE,
    category=AppCategory.DOWNLOADING,
    default_port=8085,
    executable_name="sabnzbd",
    supported_architectures=("x86_64", "arm64"),
    install_method=InstallMethod.GITHUB_RELEASE,
    preferred_patterns=(r"-src\.tar\.gz$",),
    health_path="/api?mode=version&output=json",
)


class SabnzbdApp(BaseApplication):
    manifest = MANIFEST

    def executable_path(self) -> Path | None:
        runner = self.install_dir / "run-sabnzbd"
        if runner.is_file():
            return runner
        script = self.install_dir / "SABnzbd.py"
        if script.is_file():
            return script
        return super().executable_path()

    def is_installed(self) -> bool:
        script = self.install_dir / "SABnzbd.py"
        return script.is_file() and self._runtime_imports_ok(self._venv_python())

    def start_command(self) -> list[str]:
        try:
            from core.integrations.sabnzbd import ensure_sabnzbd_public_access

            ensure_sabnzbd_public_access(self.config_dir, port=self.port)
        except Exception as exc:
            logger.debug(
                "SABnzbd public access sync failed (%s: %s)", type(exc).__name__, exc
            )
        self._ensure_runtime()
        self._write_runner()
        self._own_config()
        return super().start_command()

    def extra_env(self) -> dict[str, str]:
        lib = Path("/opt/python3.13/lib")
        if not lib.is_dir():
            return {}
        current = os.environ.get("LD_LIBRARY_PATH", "")
        if str(lib) in current.split(":"):
            return (
                {"LD_LIBRARY_PATH": current}
                if current
                else {"LD_LIBRARY_PATH": str(lib)}
            )
        return {"LD_LIBRARY_PATH": f"{lib}:{current}" if current else str(lib)}

    def _venv_python(self) -> Path:
        return venv_bin(self.install_dir / "venv", "python")

    def _runtime_imports_ok(self, python: Path) -> bool:
        if not python.is_file():
            return False
        key = (str(python), python.parent.parent.stat().st_ino)
        if key in _IMPORTS_OK:
            return True
        probe = run_app_tool(
            [str(python), "-c", _IMPORT_PROBE],
            capture_output=True,
            text=True,
        )
        if probe.returncode == 0:
            _IMPORTS_OK.add(key)
        return probe.returncode == 0

    def _venv_matches_child(self, python: Path) -> bool:
        if not python.is_file():
            return False
        child = child_python()
        child_ver = subprocess.run(
            [child, "-c", "import sys; print(sys.version_info[:2])"],
            capture_output=True,
            text=True,
        )
        venv_ver = run_app_tool(
            [str(python), "-c", "import sys; print(sys.version_info[:2])"],
            capture_output=True,
            text=True,
        )
        return (
            child_ver.returncode == 0
            and venv_ver.returncode == 0
            and child_ver.stdout.strip() == venv_ver.stdout.strip()
        )

    def _ensure_runtime(self) -> Path:
        venv_python = self._venv_python()
        if self._venv_matches_child(venv_python) and self._runtime_imports_ok(
            venv_python
        ):
            return venv_python
        venv_dir = self.install_dir / "venv"
        if venv_dir.exists():
            shutil.rmtree(venv_dir, ignore_errors=True)
        try:
            venv_dir = create_venv(self.install_dir, python=child_python())
        except subprocess.CalledProcessError as exc:
            detail = ((exc.stderr or exc.stdout or "") + str(exc))[-4000:]
            raise RuntimeError(f"SABnzbd virtualenv create failed: {detail}") from exc
        pip = venv_bin(venv_dir, "pip")
        requirements = self.install_dir / "requirements.txt"
        if requirements.is_file():
            _run_checked(
                [str(pip), "install", "-r", str(requirements)],
                "SABnzbd pip install",
            )
        return venv_bin(venv_dir, "python")

    def _write_runner(self) -> Path | None:
        script = self.install_dir / "SABnzbd.py"
        if not script.is_file():
            return None
        venv_python = self._venv_python()
        interpreter = str(venv_python) if venv_python.is_file() else child_python()
        lines = ["#!/bin/sh"]
        if Path("/opt/python3.13/lib").is_dir():
            lines.append(
                'export LD_LIBRARY_PATH="/opt/python3.13/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"'
            )
        lines.append(f'exec "{interpreter}" "{script}" "$@"')
        return write_runner(self.install_dir / "run-sabnzbd", lines)

    def install(self) -> InstallResult:
        self.require_host_arch()
        installer = AppInstaller()
        result = installer.install_from_github(
            repo=self.github_repo,
            app_name=self.name,
            executable_name="SABnzbd.py",
            preferred_patterns=self.preferred_patterns(),
        )
        self._ensure_runtime()
        self._write_runner()
        self.post_install()
        self._own_config()
        return result

    def post_install(self) -> None:
        ini = self.config_dir / "sabnzbd.ini"
        if not ini.exists():
            from core.integrations.sabnzbd import write_bootstrap_ini
            from core.integrations.usenet import load_usenet_server
            from core.library_layout import LibraryLayout
            from core.settings import settings as app_settings
            from core.shared_credentials import shared_admin_credentials
            from core.integrations.credentials import set_application_api_key

            layout = LibraryLayout.from_settings(app_settings)
            shared = shared_admin_credentials()
            username = shared[0] if shared else ""
            password = shared[1] if shared else ""
            written = write_bootstrap_ini(
                ini,
                port=self.port,
                complete_dir=str(layout.complete),
                incomplete_dir=str(layout.incomplete),
                username=username,
                password=password,
                usenet=load_usenet_server(),
            )
            from core.storage import read_text_nofollow

            try:
                text = read_text_nofollow(written)
            except OSError:
                text = ""  # a link planted by the app: never read through it as root
            for line in text.splitlines():
                if line.lower().startswith("api_key"):
                    key = line.split("=", 1)[-1].strip().strip('"')
                    if key:
                        set_application_api_key(self.name, key)
                    break
        try:
            from core.integrations.sabnzbd import ensure_sabnzbd_public_access

            ensure_sabnzbd_public_access(self.config_dir, port=self.port)
        except Exception as exc:
            logger.debug(
                "SABnzbd public access sync failed (%s: %s)", type(exc).__name__, exc
            )
        self._own_config()

    def _own_config(self) -> None:
        """SABnzbd must rewrite sabnzbd.ini; keep the config dir owned by PUID/PGID."""
        from core.settings import settings as app_settings
        from core.storage import StorageManager, chmod_nofollow

        mgr = StorageManager(app_settings)
        mgr.ensure_dir(self.config_dir, self.puid, self.pgid)
        # SABnzbd (PUID) can swap these entries for symlinks; never follow them as root.
        chmod_nofollow(self.config_dir, 0o775)
        ini = self.config_dir / "sabnzbd.ini"
        if ini.is_symlink() or not ini.is_file():
            return
        mgr.apply_permissions(ini, self.puid, self.pgid)
        chmod_nofollow(ini, 0o600)

    def build_start_command(self, executable: Path) -> list[str]:
        extra = [
            "--server",
            f"0.0.0.0:{self.port}",
            "--browser",
            "0",
            "--config-file",
            str(self.config_dir / "sabnzbd.ini"),
        ]
        if executable.suffix.lower() == ".py":
            interpreter = (
                str(self._venv_python())
                if self._venv_python().is_file()
                else child_python()
            )
            return [interpreter, str(executable), *extra]
        return launch_argv(executable, extra)


def _run_checked(cmd: list[str], label: str) -> None:
    proc = run_app_tool(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[-4000:]
        raise RuntimeError(f"{label} failed: {detail or f'exit {proc.returncode}'}")
