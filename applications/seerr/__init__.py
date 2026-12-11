from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
from collections import deque
from pathlib import Path

from applications.base import BaseApplication
from applications.install_helpers import node_bin, write_runner
from applications.manifest import AppCategory, AppManifest, AppTier, InstallMethod
from core.install_jobs import set_job
from core.installer import AppInstaller, InstallResult

MANIFEST = AppManifest(
    name="seerr",
    display_name="Seerr",
    description="Request management UI that connects to Sonarr, Radarr, Jellyfin, and Plex.",
    github_repo="seerr-team/seerr",
    upstream_url="https://github.com/seerr-team/seerr",
    tier=AppTier.CORE,
    category=AppCategory.REQUESTS,
    default_port=5055,
    executable_name="seerr",
    supported_architectures=("x86_64", "arm64"),
    install_method=InstallMethod.NODE_BUNDLE,
    optional_dependencies=("sonarr", "radarr", "jellyfin", "plex"),
    health_path="/api/v1/status",
)


def _install_progress(line: str) -> str | None:
    counts = re.search(
        r"Progress: resolved (\d{1,9}), reused (\d{1,9}), downloaded (\d{1,9}), added (\d{1,9})\b",
        line,
    )
    if counts:
        resolved, reused, downloaded, added = counts.groups()
        return (
            f"Installing dependencies: {downloaded} downloaded, {reused} cached, "
            f"{added} installed ({resolved} resolved)"
        )
    pages = re.search(
        r"Generating static pages(?: using \d{1,9} workers?)?\s*\((\d{1,9})\s*/\s*(\d{1,9})\)",
        line,
    )
    if pages:
        return f"Generating Seerr pages: {pages[1]}/{pages[2]}"
    for marker, message in (
        ("Creating an optimized production build", "Building Seerr's web interface…"),
        ("Compiled successfully", "Seerr web interface compiled…"),
        ("checking validity of types", "Checking Seerr's code and types…"),
        ("Running TypeScript", "Checking Seerr's code and types…"),
        ("Collecting page data", "Collecting Seerr page data…"),
        ("Finalizing page optimization", "Optimizing Seerr pages…"),
        ("Collecting build traces", "Collecting Seerr build files…"),
        ("tsc --project server/tsconfig.build.json", "Building Seerr's server…"),
    ):
        if marker in line:
            return message
    return None


def _limit_build_memory(install_dir: Path) -> None:
    config_path = next(
        (
            install_dir / name
            for name in ("next.config.ts", "next.config.mjs")
            if (install_dir / name).is_file()
        ),
        None,
    )
    if config_path is None:
        raise RuntimeError(
            "Cannot apply Seerr build memory target: no supported Next.js config found"
        )
    source = config_path.read_text(encoding="utf-8")
    marker = "export default nextConfig;"
    if source.count(marker) != 1:
        raise RuntimeError(
            f"Cannot apply Seerr build memory target: unrecognized {config_path.name}"
        )
    schema = (install_dir / "node_modules/next/dist/server/config-schema.js").read_text(
        encoding="utf-8"
    )
    supports = (
        lambda key: re.search(r"\b" + re.escape(key) + r"\s*:", schema) is not None
    )
    if supports("turbopackMemoryLimit"):
        memory_patch = """{
const aioBuildMemoryLimit = nextConfig.experimental?.turbopackMemoryLimit;
nextConfig.experimental = {
  ...nextConfig.experimental,
  turbopackMemoryLimit:
    typeof aioBuildMemoryLimit === 'number' && Number.isFinite(aioBuildMemoryLimit) && aioBuildMemoryLimit > 0
      ? aioBuildMemoryLimit
      : 512 * 1024 * 1024,
};
}
"""
    elif supports("turbopackGc") and supports("turbopackFileSystemCacheForBuild"):
        # Recent Next.js removed the numeric cap. GC needs the filesystem cache;
        # this reduces retained build memory but is not a hard 512 MB limit.
        memory_patch = """nextConfig.experimental = {
  ...nextConfig.experimental,
  turbopackGc: true,
  turbopackFileSystemCacheForBuild: true,
};
delete nextConfig.experimental.turbopackMemoryLimit;
"""
    else:
        raise RuntimeError(
            "Cannot apply Seerr build memory target: unsupported Next.js schema"
        )
    if supports("cpus"):
        # Limit Next.js's build worker processes as well as Turbopack's threads.
        memory_patch += "nextConfig.experimental.cpus = 1;\n"
    lint_patch = (
        "nextConfig.eslint = { ...nextConfig.eslint, ignoreDuringBuilds: true };\n"
        if supports("eslint")
        else "delete nextConfig.eslint;\n"
    )
    patch = (
        "// AIO: use memory options supported by the installed Next.js.\n"
        + memory_patch
        + "// AIO: released tags passed upstream type checking.\n"
        + "nextConfig.typescript = { ...nextConfig.typescript, ignoreBuildErrors: true };\n"
        + lint_patch
        + "\n"
    )
    if patch not in source:
        from core.storage import write_text_nofollow

        write_text_nofollow(config_path, source.replace(marker, patch + marker))


class SeerrApp(BaseApplication):
    manifest = MANIFEST

    def is_installed(self) -> bool:
        # Source metadata exists before the build; only a completed build creates the runner.
        return self.metadata_path().is_file() and any(
            (self.install_dir / name).is_file() for name in ("seerr", "run-seerr")
        )

    def extra_env(self) -> dict[str, str]:
        return {
            "NODE_ENV": "production",
            "PORT": str(self.port),
            "CONFIG_DIRECTORY": str(self.config_dir),
        }

    def install(self) -> InstallResult:
        self.require_host_arch()
        installer = AppInstaller()
        set_job(self.name, "installing", "Downloading Seerr source…")
        result = installer.install_from_github_source(
            self.github_repo,
            self.name,
            "package.json",
        )
        node = node_bin()
        if not node:
            raise FileNotFoundError("Node.js 22+ is required to install Seerr.")
        from core.process_identity import child_environment

        # Build scripts are upstream code: keep manager settings and tokens out of their env.
        env = child_environment({"CI": "true", "CYPRESS_INSTALL_BINARY": "0"})
        set_job(self.name, "installing", "Preparing Seerr's package manager…")
        subprocess.run(
            ["corepack", "enable"],
            cwd=self.install_dir,
            check=False,
            capture_output=True,
            text=True,
            env=env,
        )
        self._run_install_step(
            ["corepack", "prepare", "pnpm@10.24.0", "--activate"],
            env,
        )
        pnpm = shutil.which("pnpm") or "pnpm"
        set_job(self.name, "installing", "Installing Seerr dependencies…")
        self._run_install_step(
            [pnpm, "install", "--frozen-lockfile", "--reporter=append-only"],
            env,
        )
        self._verify_sqlite(node, pnpm, env)
        set_job(self.name, "installing", "Building Seerr from source…")
        _limit_build_memory(self.install_dir)
        try:
            self._run_install_step([pnpm, "build"], {**env, "RAYON_NUM_THREADS": "1"})
        except subprocess.CalledProcessError as exc:
            if exc.returncode not in (-signal.SIGKILL, 128 + signal.SIGKILL):
                raise
            raise RuntimeError(
                "Seerr build was killed. Check Docker's available memory and retry "
                "when other application installs have finished."
            ) from exc
        set_job(self.name, "installing", "Finishing Seerr installation…")
        runner = self.install_dir / "seerr"
        write_runner(
            runner,
            [
                "#!/bin/sh",
                f'cd "{self.install_dir}"',
                f"export NODE_ENV=production",
                f'export PORT="{self.port}"',
                f'export CONFIG_DIRECTORY="{self.config_dir}"',
                f'exec "{node}" dist/index.js "$@"',
            ],
        )
        self.post_install()
        return result

    def _verify_sqlite(self, node: str, pnpm: str, env: dict[str, str]) -> None:
        # A downloaded native binary can install successfully but require a newer glibc.
        # Exercise an in-memory database before building or publishing the runner.
        probe = [
            node,
            "-e",
            """
const sqlite = require('sqlite3');
const db = new sqlite.Database(':memory:');
db.get('SELECT 1 AS ok', (error, row) => {
  if (error) throw error;
  if (row.ok !== 1) throw new Error('SQLite validation failed');
  db.close(error => { if (error) throw error; });
});
""",
        ]
        set_job(self.name, "installing", "Checking Seerr's SQLite runtime…")
        result = subprocess.run(
            probe,
            cwd=self.install_dir,
            env=env,
            capture_output=True,
            text=True,
        )
        if result.returncode:
            set_job(self.name, "installing", "Building SQLite for this appliance…")
            self._run_install_step(
                [pnpm, "rebuild", "sqlite3"],
                {**env, "npm_config_build_from_source": "true"},
            )
            self._run_install_step(probe, env)

    def _run_install_step(self, command: list[str], env: dict[str, str]) -> None:
        tail: deque[str] = deque(maxlen=30)
        last_message = None
        with subprocess.Popen(
            command,
            cwd=self.install_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env,
        ) as process:
            assert process.stdout is not None
            for line in process.stdout:
                tail.append(line[-2048:])
                # Only known counters and fixed phase labels may reach the dashboard.
                message = _install_progress(line)
                if message and message != last_message:
                    set_job(self.name, "installing", message)
                    last_message = message
            returncode = process.wait()
        if returncode:
            raise subprocess.CalledProcessError(
                returncode, command, output="".join(tail)
            )

    def build_start_command(self, executable: Path) -> list[str]:
        # Refresh AIO's patch for existing source installations after a manager update.
        if (
            self.install_dir / "node_modules/next/dist/server/config-schema.js"
        ).is_file():
            _limit_build_memory(self.install_dir)
        return [str(executable)]
