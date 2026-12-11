"""HolyArrs releases: one app in place of the *Arr stack, supervised in the appliance."""

from __future__ import annotations

import secrets
from pathlib import Path

from applications.base import SimpleApplication
from applications.manifest import AppCategory, AppManifest, AppTier, InstallMethod
from core.crypto import secret_store
from core.file_io import write_private_text
from core.public_hostnames import subdomain_for
from core.settings import settings
from core.shared_credentials import shared_admin_credentials
from core.vpn import vpn_manager

API_KEY_SECRET = "holyarrs_api_key"
# HolyArrs refuses a shorter owner password.
MIN_PASSWORD_LENGTH = 8


def new_api_key() -> str:
    """The shape HolyArrs accepts: hak_ plus 32 random bytes, both letter cases present."""
    while True:
        body = secrets.token_urlsafe(32)
        if any(c.isupper() for c in body) and any(c.islower() for c in body):
            return f"hak_{body}"


def _owner() -> tuple[str, str] | None:
    shared = shared_admin_credentials()
    if shared and len(shared[1]) >= MIN_PASSWORD_LENGTH:
        return shared
    return None


class HolyarrsApp(SimpleApplication):
    manifest = AppManifest(
        name="holyarrs",
        display_name="HolyArrs",
        description="Movies, shows, music, subtitles and requests in one app, instead of the *Arr stack.",
        github_repo="HolyArrs/HolyArrs",
        upstream_url="https://holyarrs.com/",
        tier=AppTier.EXPERIMENTAL,
        category=AppCategory.AUTOMATION,
        default_port=6262,
        executable_name="holyarrs",
        supported_architectures=("x86_64", "arm64", "armv7"),
        install_method=InstallMethod.GITHUB_RELEASE,
        preferred_patterns=(r"^holyarrs_.*_linux_\w+\.tar\.gz$",),
        optional_dependencies=(
            "qbittorrent",
            "sabnzbd",
            "nzbget",
            "prowlarr",
            "jellyfin",
            "plex",
        ),
        health_path="/healthz",
        # Prowlarr stays: HolyArrs needs it for most torrent sites.
        replaces=(
            "sonarr",
            "radarr",
            "lidarr",
            "bazarr",
            "seerr",
            "recyclarr",
            "neutarr",
            "cleanuparr",
        ),
    )

    @property
    def password_file(self):
        return self.config_dir / "aio-owner-password"

    @property
    def api_key_file(self):
        return self.config_dir / "aio-api-key"

    @property
    def owner_ready_marker(self):
        """Written once the API key works, which proves the owner account exists."""
        return self.config_dir / ".aio-owner-ready"

    def start_args(self) -> list[str]:
        # -config defaults to /config, which is the manager's own folder.
        return ["-config", str(self.config_dir), "-addr", f":{self.port}"]

    def build_start_command(self, executable: Path) -> list[str]:
        return vpn_manager.wrap_isolated_command(
            super().build_start_command(executable)
        )

    def start_command(self) -> list[str]:
        command = super().start_command()
        self._write_login_files()
        return command

    def _write_login_files(self) -> None:
        """Give HolyArrs its owner and API key, so the first visitor cannot claim it."""
        if self.owner_ready_marker.is_file():
            self.forget_login_files()
            return
        owner = _owner()
        if not owner:
            raise RuntimeError(
                "HolyArrs needs the shared admin login with a password of at least "
                f"{MIN_PASSWORD_LENGTH} characters. Sign in to the manager again, "
                "or change your password, then start HolyArrs."
            )
        key = secret_store.get_secret(API_KEY_SECRET)
        if not key:
            key = new_api_key()
            secret_store.save_secret(API_KEY_SECRET, key)
        write_private_text(self.api_key_file, key + "\n")
        write_private_text(self.password_file, owner[1] + "\n")

    def forget_login_files(self) -> None:
        self.password_file.unlink(missing_ok=True)
        self.api_key_file.unlink(missing_ok=True)

    def extra_env(self) -> dict[str, str]:
        # The manager's updater owns the binary.
        env = {"HOLYARRS_UPDATES": "off", "HOLYARRS_UPDATE_CHECK": "off"}
        # Only until the owner exists: HolyArrs keeps both in its own database.
        owner = None if self.owner_ready_marker.is_file() else _owner()
        if owner:
            env.update(
                HOLYARRS_OWNER_NAME=owner[0],
                HOLYARRS_OWNER_PASSWORD_FILE=str(self.password_file),
                HOLYARRS_API_KEY_FILE=str(self.api_key_file),
            )
        # HolyArrs refuses changes made through a host name it does not know.
        domain = (settings.public_app_base_domain or "").strip(". ").lower()
        if domain:
            label = subdomain_for(self.name) or self.name
            env["HOLYARRS_ALLOWED_HOSTS"] = f"{label}.{domain}"
        return env
