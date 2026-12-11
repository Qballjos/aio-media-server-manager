"""Catalog plugins that are not Servarr core: Flaresolverr, Grimmory, Shelfmark."""

from __future__ import annotations

import io
import logging
import os
import re
import secrets
import shutil
import stat
import subprocess
import urllib.request
import zipfile
from pathlib import Path

from applications.base import SimpleApplication
from applications.install_helpers import run_app_tool, venv_bin, write_runner
from applications.manifest import AppCategory, AppManifest, AppTier, InstallMethod
from applications.shelfmark_mirrors import (
    ensure_shelfmark_venv,
    prepare_shelfmark_runtime,
    write_shelfmark_runner,
)
from core.installer import AppInstaller, InstallResult
from core.library_layout import LibraryLayout
from core.settings import settings as default_settings

logger = logging.getLogger(__name__)

GRIMMORY_DB_SECRET = "grimmory_database_password"

# FlareSolverr skips its own chromedriver download only when this path exists.
FLARESOLVERR_DRIVER_LINK = Path("/app/chromedriver")
CHROME_FOR_TESTING = "https://googlechromelabs.github.io/chrome-for-testing"
CHROMEDRIVER_BUCKET = "https://storage.googleapis.com/chrome-for-testing-public"


def grimmory_database_password() -> str:
    """Per-install MariaDB password for Grimmory, kept in the encrypted secret store."""
    from core.crypto import secret_store

    password = secret_store.get_secret(GRIMMORY_DB_SECRET)
    if not password:
        # Hex only: the runner splices it into SQL and shell quoting.
        password = secrets.token_hex(24)
        secret_store.save_secret(GRIMMORY_DB_SECRET, password)
    return password


class FlaresolverrApp(SimpleApplication):
    manifest = AppManifest(
        name="flaresolverr",
        display_name="Flaresolverr",
        description="Cloudflare challenge proxy used by Prowlarr and Shelfmark.",
        github_repo="FlareSolverr/FlareSolverr",
        upstream_url="https://github.com/FlareSolverr/FlareSolverr",
        tier=AppTier.RECOMMENDED,
        category=AppCategory.INDEXERS,
        default_port=8191,
        executable_name="flaresolverr",
        supported_architectures=("x86_64",),
        install_method=InstallMethod.GITHUB_RELEASE,
        preferred_patterns=(r"flaresolverr_linux_x64",),
        optional_dependencies=("prowlarr",),
        health_path="/",
    )

    def extra_env(self) -> dict[str, str]:
        env = {
            "HOST": "0.0.0.0",
            "PORT": str(self.port),
            "LOG_LEVEL": "info",
        }
        chrome = (
            shutil.which("chromium")
            or shutil.which("chromium-browser")
            or shutil.which("google-chrome")
        )
        if chrome:
            env["CHROME_BIN"] = chrome
        return env

    def build_start_command(self, executable: Path) -> list[str]:
        from core.vpn import vpn_manager

        self._prepare_runtime_permissions(executable.parent)
        self._provide_chromedriver(executable.parent)
        return vpn_manager.wrap_isolated_command(
            super().build_start_command(executable)
        )

    @staticmethod
    def _provide_chromedriver(runtime: Path) -> None:
        """Fetch chromedriver from the manager, which is not behind the VPN.

        FlareSolverr otherwise downloads it on every start through the tunnel,
        where Google answers some VPN exits with 403 and the app crash-loops.
        """
        from core.vpn import vpn_manager
        from core.vpn_isolation import VPN_APP_UID

        link = FLARESOLVERR_DRIVER_LINK
        chrome = runtime / "_internal" / "chrome" / "chrome"
        if (
            not chrome.is_file()
            or not link.parent.is_dir()
            or (link.exists() and not link.is_symlink())
        ):
            return
        try:
            link.unlink(missing_ok=True)  # never leave a driver for an older Chrome
            output = subprocess.run(
                [str(chrome), "--version"],
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
            ).stdout
            major = re.search(r"(\d+)(?:\.\d+){3}", output).group(1)
            driver = runtime / f"aio-chromedriver-{major}"
            if not driver.is_file():
                with urllib.request.urlopen(
                    f"{CHROME_FOR_TESTING}/LATEST_RELEASE_{major}", timeout=30
                ) as reply:
                    version = reply.read().decode().strip()
                url = (
                    f"{CHROMEDRIVER_BUCKET}/{version}/linux64/chromedriver-linux64.zip"
                )
                with urllib.request.urlopen(url, timeout=60) as reply:
                    archive = zipfile.ZipFile(io.BytesIO(reply.read()))
                partial = driver.with_suffix(".part")
                partial.write_bytes(archive.read("chromedriver-linux64/chromedriver"))
                partial.chmod(0o755)
                partial.replace(driver)
            # FlareSolverr patches the driver in place, so its user must own it.
            # Without VPN the supervisor chowns the install tree to PUID itself.
            if vpn_manager.settings.vpn_enabled and os.geteuid() == 0:
                os.chown(driver, VPN_APP_UID, -1)
            link.symlink_to(driver)
        except Exception as exc:  # FlareSolverr can still try its own download
            # ERROR so it reaches the debug report.
            logger.error(
                "Could not provide chromedriver for FlareSolverr from %s: %s",
                CHROMEDRIVER_BUCKET,
                exc,
            )

    @staticmethod
    def _prepare_runtime_permissions(runtime: Path) -> None:
        # PyInstaller imports enumerate lib-dynload. Traverse-only permissions
        # (0711) break imports when the VPN UID differs from the install owner.
        # Repair parents before walking children, and never follow symlinks.
        def ensure_mode(path: Path, required: int) -> None:
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode):
                return
            if mode & required != required:
                path.chmod(stat.S_IMODE(mode) | required)

        ensure_mode(runtime, 0o555)
        for root, dirs, files in os.walk(runtime, followlinks=False):
            for name in dirs:
                ensure_mode(Path(root) / name, 0o555)
            for name in files:
                ensure_mode(Path(root) / name, 0o444)


class GrimmoryApp(SimpleApplication):
    manifest = AppManifest(
        name="grimmory",
        display_name="Grimmory",
        description="Self-hosted library for ebooks, comics, and audiobooks.",
        github_repo="grimmory-tools/grimmory",
        upstream_url="https://github.com/grimmory-tools/grimmory",
        tier=AppTier.OPTIONAL,
        category=AppCategory.MEDIA,
        default_port=6060,
        executable_name="grimmory.jar",
        supported_architectures=("x86_64", "arm64"),
        install_method=InstallMethod.GITHUB_RELEASE,
        preferred_patterns=(r"grimmory\.jar$",),
        health_path="/api/v1/healthcheck",
    )

    def start_command(self) -> list[str]:
        self._write_runner()
        runner = self.install_dir / "run-grimmory"
        if runner.is_file():
            return [str(runner)]
        java = shutil.which("java")
        if not java:
            raise FileNotFoundError("Java is required to run Grimmory (install a JRE).")
        jar = self.install_dir / "grimmory.jar"
        if not jar.is_file():
            jar = self.executable_path()
        return [java, "--enable-preview", "-jar", str(jar)]

    def extra_env(self) -> dict[str, str]:
        layout = LibraryLayout.from_settings(default_settings)
        # Shared inbox with Shelfmark (ebooks + audiobooks) → complete/books.
        for path in (layout.bookdrop, layout.books, layout.comics):
            path.mkdir(parents=True, exist_ok=True)
        mysql_port = 3307
        return {
            "SERVER_PORT": str(self.port),
            "USER_ID": str(self.puid),
            "GROUP_ID": str(self.pgid),
            "TZ": "Etc/UTC",
            "APP_PATH_CONFIG": str(self.data_dir),
            "APP_BOOKDROP_FOLDER": str(layout.bookdrop),
            "DATABASE_URL": (
                f"jdbc:mariadb://127.0.0.1:{mysql_port}/grimmory"
                "?createDatabaseIfNotExist=true&connectionTimeZone=UTC"
            ),
            "DATABASE_USERNAME": "grimmory",
            "DATABASE_PASSWORD": grimmory_database_password(),
            "FORCE_DISABLE_OIDC": "true",
            "API_DOCS_ENABLED": "false",
        }

    def post_install(self) -> None:
        self._write_runner()

    def _write_runner(self) -> None:
        jar = self.install_dir / "grimmory.jar"
        datadir = self.data_dir / "mysql"
        socket = self.data_dir / "mysql.sock"
        runner = self.install_dir / "run-grimmory"
        write_runner(
            runner,
            [
                "#!/bin/sh",
                "set -e",
                f'MARIADB_DATA="{datadir}"',
                f'MARIADB_SOCK="{socket}"',
                f'MARIADB_PID="{self.data_dir / "mysql.pid"}"',
                "MARIADB_PORT=3307",
                f'JAR="{jar}"',
                "JAVA_BIN=$(command -v java || true)",
                'if [ -z "$JAVA_BIN" ]; then',
                '  echo "Java 25+ is required to run Grimmory" >&2',
                "  exit 1",
                "fi",
                "MYSQLD=$(command -v mariadbd || command -v mysqld || true)",
                'if [ -z "$MYSQLD" ]; then',
                '  echo "MariaDB/MySQL is required for Grimmory (mariadbd not found)" >&2',
                "  exit 1",
                "fi",
                'mkdir -p "$MARIADB_DATA"',
                'if [ ! -d "$MARIADB_DATA/mysql" ]; then',
                "  INIT=$(command -v mariadb-install-db || command -v mysql_install_db || true)",
                '  if [ -n "$INIT" ]; then',
                '    "$INIT" --datadir="$MARIADB_DATA" --auth-root-authentication-method=normal >/dev/null',
                "  else",
                '    "$MYSQLD" --initialize-insecure --datadir="$MARIADB_DATA"',
                "  fi",
                "fi",
                '_mariadb_up() { mariadb-admin --user=root --socket="$MARIADB_SOCK" ping >/dev/null 2>&1 || mysqladmin --user=root --socket="$MARIADB_SOCK" ping >/dev/null 2>&1; }',
                "if ! _mariadb_up; then",
                '  "$MYSQLD" --datadir="$MARIADB_DATA" --socket="$MARIADB_SOCK" --pid-file="$MARIADB_PID" --port="$MARIADB_PORT" --bind-address=127.0.0.1 --expire-logs-days=0 --binlog-expire-logs-seconds=0 &',
                "  MYSQLD_PID=$!",
                "  trap 'kill $MYSQLD_PID 2>/dev/null || true' EXIT",
                "  i=0",
                "  while [ $i -lt 30 ]; do",
                "    _mariadb_up && break",
                "    i=$((i + 1))",
                "    sleep 1",
                "  done",
                "fi",
                # DATABASE_PASSWORD comes from the secret store via the app env. ALTER USER
                # rotates installs that still use the old fixed password. printf is a shell
                # builtin, so the password never appears in a process argv.
                'case "$DATABASE_PASSWORD" in ""|*[!0-9a-f]*) echo "Grimmory database password is missing or invalid" >&2; exit 1;; esac',
                "printf \"CREATE DATABASE IF NOT EXISTS grimmory; CREATE USER IF NOT EXISTS 'grimmory'@'127.0.0.1' IDENTIFIED BY '%s'; ALTER USER 'grimmory'@'127.0.0.1' IDENTIFIED BY '%s'; GRANT ALL ON grimmory.* TO 'grimmory'@'127.0.0.1'; FLUSH PRIVILEGES;\\n\" \"$DATABASE_PASSWORD\" \"$DATABASE_PASSWORD\" | mariadb --user=root --socket=\"$MARIADB_SOCK\" >/dev/null 2>&1 || true",
                'exec "$JAVA_BIN" --enable-preview --enable-native-access=ALL-UNNAMED -jar "$JAR"',
            ],
        )


class ShelfmarkApp(SimpleApplication):
    manifest = AppManifest(
        name="shelfmark",
        display_name="Shelfmark",
        description="Search and request ebooks and audiobooks for Grimmory, with Prowlarr support.",
        github_repo="calibrain/shelfmark",
        upstream_url="https://github.com/calibrain/shelfmark",
        tier=AppTier.OPTIONAL,
        category=AppCategory.REQUESTS,
        default_port=8084,
        executable_name="run-shelfmark",
        supported_architectures=("x86_64", "arm64"),
        install_method=InstallMethod.GITHUB_RELEASE,
        optional_dependencies=("prowlarr", "flaresolverr", "grimmory", "qbittorrent"),
        health_path="/api/health",
    )

    def is_installed(self) -> bool:
        # Source extraction writes metadata before the virtualenv and runner exist.
        return (
            self.metadata_path().is_file()
            and (self.install_dir / self.executable_name).is_file()
            and venv_bin(self.install_dir / "venv", "gunicorn").is_file()
        )

    def extra_env(self) -> dict[str, str]:
        from applications.shelfmark_mirrors import (
            _app_installed,
            _app_port,
            shelfmark_download_client_env,
        )
        from core.vpn import TORRENT_BRIDGE_HOST, vpn_manager

        layout = LibraryLayout.from_settings(default_settings)
        # Ebooks and audiobooks share the same Grimmory bookdrop inbox.
        bookdrop = layout.bookdrop
        bookdrop.mkdir(parents=True, exist_ok=True)
        layout.books.mkdir(parents=True, exist_ok=True)

        env = {
            "FLASK_HOST": "0.0.0.0",
            "FLASK_PORT": str(self.port),
            "CONFIG_DIR": str(self.config_dir),
            "INGEST_DIR": str(bookdrop),
            "LOG_ROOT": str(self.config_dir / "logs"),
            "DESTINATION": str(bookdrop),
            "TZ": "Etc/UTC",
            "PYTHONPATH": str(self.install_dir),
        }
        env.update(shelfmark_download_client_env())
        if _app_installed("grimmory"):
            host = (
                TORRENT_BRIDGE_HOST
                if vpn_manager.uses_netns_isolation()
                else "127.0.0.1"
            )
            env["BOOKLORE_HOST"] = f"http://{host}:{_app_port('grimmory', 6060)}"
        return env

    def build_start_command(self, executable: Path) -> list[str]:
        from core.vpn import vpn_manager

        return vpn_manager.wrap_isolated_command(
            super().build_start_command(executable)
        )

    def start_command(self) -> list[str]:
        ensure_shelfmark_venv(self.install_dir)
        prepare_shelfmark_runtime(self.config_dir, self.install_dir, port=self.port)
        return super().start_command()

    def install(self) -> InstallResult:
        self.require_host_arch()
        installer = AppInstaller()
        result = installer.install_from_github_source(
            self.github_repo,
            self.name,
            "pyproject.toml",
        )
        ensure_shelfmark_venv(self.install_dir)
        frontend = self.install_dir / "src" / "frontend"
        npm = shutil.which("npm")
        if npm and (frontend / "package.json").is_file():
            # package.json scripts live in the PUID-owned install dir: never run them as root.
            run_app_tool(
                [npm, "ci"], cwd=frontend, check=True, capture_output=True, text=True
            )
            run_app_tool(
                [npm, "run", "build"],
                cwd=frontend,
                check=True,
                capture_output=True,
                text=True,
            )
            dist = frontend / "dist"
            target = self.install_dir / "frontend-dist"
            if dist.is_dir():
                if target.exists():
                    shutil.rmtree(target)
                shutil.copytree(dist, target)
        write_shelfmark_runner(self.install_dir, port=self.port)
        prepare_shelfmark_runtime(self.config_dir, self.install_dir, port=self.port)
        self.post_install()
        return result
