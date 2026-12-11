from __future__ import annotations

import logging
import os
import re
import tempfile
from pathlib import Path
import xml.etree.ElementTree as ET

import requests

from applications.base import BaseApplication
from applications.manifest import AppCategory, AppManifest, AppTier, InstallMethod
from core.installer.arch import detect_system_arch
from core.installer.installer import AppInstaller, InstallResult
from core.settings import settings

logger = logging.getLogger(__name__)


def _write_config_atomic(path: Path, text: str) -> None:
    """Replace a Jellyfin config file in one step, keeping its owner and mode.

    A plain write empties the file first; a container stop in that moment left a cut-off
    network.xml that Jellyfin then ignored on every start.
    """
    try:
        previous = path.stat()
    except FileNotFoundError:
        previous = None
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, previous.st_mode & 0o7777 if previous else 0o644)
        if previous is not None:
            try:
                os.chown(temporary, previous.st_uid, previous.st_gid)
            except PermissionError:
                pass
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _repair_network_xml(path: Path) -> None:
    """Make a cut-off network.xml valid again, keeping every complete setting.

    Drops trailing lines until closing the root element parses. The broken original
    is kept as network.xml.broken. If nothing is recoverable, start from an empty root
    and let the port and proxy writers fill it in.
    """
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8", errors="replace")
    try:
        ET.fromstring(text.encode("utf-8"))
        return
    except ET.ParseError:
        pass
    lines = text.rstrip().splitlines()
    repaired = None
    for keep in range(len(lines), 1, -1):
        candidate = "\n".join(lines[:keep]) + "\n</NetworkConfiguration>\n"
        try:
            if ET.fromstring(candidate.encode("utf-8")).tag == "NetworkConfiguration":
                repaired = candidate
                break
        except ET.ParseError:
            continue
    _write_config_atomic(path.with_name(path.name + ".broken"), text)
    if repaired is None:
        repaired = '<?xml version="1.0" encoding="utf-8"?>\n<NetworkConfiguration>\n</NetworkConfiguration>\n'
        logger.warning(
            "Jellyfin network.xml was unreadable; started a fresh one (original kept as network.xml.broken)"
        )
    else:
        logger.warning(
            "Jellyfin network.xml was cut off; repaired it (original kept as network.xml.broken)"
        )
    _write_config_atomic(path, repaired)


JELLYFIN_LINUX_REPO = "https://repo.jellyfin.org/files/server/linux"
JELLYFIN_FFMPEG_PATH = Path("/usr/lib/jellyfin-ffmpeg/ffmpeg")
JELLYFIN_FFMPEG_DRI = Path("/usr/lib/jellyfin-ffmpeg/lib/dri")
_ARCH_MAP = {"x86_64": "amd64", "arm64": "arm64"}
_ARCHIVE_RE = re.compile(
    r"jellyfin_([0-9][0-9A-Za-z.\-]*)-(amd64|arm64)\.tar\.(xz|gz)",
    re.IGNORECASE,
)

MANIFEST = AppManifest(
    name="jellyfin",
    display_name="Jellyfin",
    description="Free media server for movies, TV, and music with optional hardware transcoding.",
    github_repo="jellyfin/jellyfin",
    upstream_url="https://github.com/jellyfin/jellyfin",
    tier=AppTier.CORE,
    category=AppCategory.MEDIA,
    default_port=8096,
    executable_name="jellyfin",
    supported_architectures=("x86_64", "arm64"),
    # GitHub releases for jellyfin/jellyfin no longer attach Linux binaries.
    install_method=InstallMethod.OFFICIAL_BINARY,
    health_path="/health",
    config_subdir="jellyfin/config",
    data_subdir="jellyfin/data",
)


def jellyfin_repo_arch(host_arch: str | None = None) -> str:
    arch = host_arch or detect_system_arch().value
    mapped = _ARCH_MAP.get(arch)
    if mapped is None:
        raise RuntimeError(
            f"Jellyfin portable Linux builds are not published for {arch}."
        )
    return mapped


_SHA256_RE = re.compile(r"\b([0-9a-fA-F]{64})\b")


def jellyfin_archive_sha256(url: str, filename: str) -> str | None:
    """The SHA-256 repo.jellyfin.org publishes as ``<archive>.sha256sum``, when it has one.

    Not every archive has one (the latest-stable portable builds return 404), so a missing
    checksum falls back to the HTTPS download alone; a published checksum is always enforced.
    """
    try:
        response = requests.get(f"{url}.sha256sum", timeout=30)
        response.raise_for_status()
    except requests.RequestException as exc:
        logger.warning(
            "No published checksum for %s (%s); relying on HTTPS only.", filename, exc
        )
        return None
    match = _SHA256_RE.search(response.text or "")
    if not match:
        logger.warning(
            "Published checksum for %s is unreadable; relying on HTTPS only.", filename
        )
        return None
    return match.group(1).lower()


def pick_jellyfin_archive(listing_text: str, repo_arch: str) -> tuple[str, str]:
    """Return (filename, version) from a repo.jellyfin.org directory listing."""
    matches = [
        (match.group(0), match.group(1), match.group(3).lower())
        for match in _ARCHIVE_RE.finditer(listing_text)
        if match.group(2).lower() == repo_arch
    ]
    if not matches:
        raise RuntimeError(
            f"No Jellyfin portable archive found for {repo_arch} in repository listing."
        )
    matches.sort(key=lambda item: (0 if item[2] == "xz" else 1, item[1]))
    filename, version, _ext = matches[0]
    return filename, version


class JellyfinApp(BaseApplication):
    manifest = MANIFEST

    def extra_env(self) -> dict[str, str]:
        cache = settings.cache_dir / "jellyfin"
        logs = settings.config_dir / "logs" / "jellyfin"
        cache.mkdir(parents=True, exist_ok=True)
        logs.mkdir(parents=True, exist_ok=True)
        env = {
            "JELLYFIN_DATA_DIR": str(self.data_dir),
            "JELLYFIN_CONFIG_DIR": str(self.config_dir),
            "JELLYFIN_LOG_DIR": str(logs),
            "JELLYFIN_CACHE_DIR": str(cache),
        }
        if JELLYFIN_FFMPEG_PATH.is_file():
            env["JELLYFIN_FFMPEG"] = str(JELLYFIN_FFMPEG_PATH)
            if JELLYFIN_FFMPEG_DRI.is_dir():
                env["LIBVA_DRIVERS_PATH"] = str(JELLYFIN_FFMPEG_DRI)
        return env

    def apply_listen_port(self, port: int) -> None:
        super().apply_listen_port(port)
        self._write_http_port(port)

    def post_install(self) -> None:
        self._write_http_port(self.port)
        self._ensure_encoder_path()
        self._ensure_known_proxies()
        self.prepare_browser_login()

    def prepare_browser_login(self) -> bool:
        """Serve the sign-in helper from Jellyfin's own browser origin."""
        webdir = self._webdir()
        if webdir is None:
            return False
        for name in ("aio-login.html", "aio-login.js"):
            content = (Path(__file__).parent / name).read_bytes()
            target = webdir / name
            if not target.is_file() or target.read_bytes() != content:
                target.write_bytes(content)
        return True

    def _write_http_port(self, port: int | None = None) -> Path:
        """Jellyfin 12 dropped --http-port; listen port lives in network.xml."""
        listen = int(port if port is not None else self.port)
        path = self.config_dir / "network.xml"
        self.config_dir.mkdir(parents=True, exist_ok=True)
        _repair_network_xml(path)
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            updated = False
            for tag in ("InternalHttpPort", "PublicHttpPort", "HttpServerPortNumber"):
                next_text, count = re.subn(
                    rf"(<{tag}>)(\s*)\d+(\s*)(</{tag}>)",
                    rf"\g<1>\g<2>{listen}\g<3>\g<4>",
                    text,
                    flags=re.IGNORECASE,
                )
                if count:
                    text = next_text
                    updated = True
            if not re.search(r"<InternalHttpPort>", text, re.IGNORECASE):
                text = re.sub(
                    r"</NetworkConfiguration>",
                    (
                        f"  <InternalHttpPort>{listen}</InternalHttpPort>\n"
                        f"  <PublicHttpPort>{listen}</PublicHttpPort>\n"
                        "</NetworkConfiguration>"
                    ),
                    text,
                    count=1,
                    flags=re.IGNORECASE,
                )
                updated = True
            if updated:
                _write_config_atomic(path, text)
            return path
        _write_config_atomic(
            path,
            '<?xml version="1.0" encoding="utf-8"?>\n'
            "<NetworkConfiguration>\n"
            f"  <InternalHttpPort>{listen}</InternalHttpPort>\n"
            f"  <PublicHttpPort>{listen}</PublicHttpPort>\n"
            "</NetworkConfiguration>\n",
        )
        return path

    def _ensure_encoder_path(self) -> None:
        """Point Jellyfin at jellyfin-ffmpeg when the appliance ships it (Intel Arc QSV)."""
        if not JELLYFIN_FFMPEG_PATH.is_file():
            return
        ffmpeg = str(JELLYFIN_FFMPEG_PATH)
        path = self.config_dir / "encoding.xml"
        self.config_dir.mkdir(parents=True, exist_ok=True)
        if not path.is_file():
            _write_config_atomic(
                path,
                '<?xml version="1.0" encoding="utf-8"?>\n'
                "<EncodingOptions>\n"
                f"  <EncoderAppPath>{ffmpeg}</EncoderAppPath>\n"
                f"  <EncoderAppPathDisplay>{ffmpeg}</EncoderAppPathDisplay>\n"
                "</EncodingOptions>\n",
            )
            return
        text = path.read_text(encoding="utf-8")
        updated = text
        for tag in ("EncoderAppPath", "EncoderAppPathDisplay"):
            if re.search(rf"<{tag}>", updated, flags=re.IGNORECASE):
                updated, _ = re.subn(
                    rf"(<{tag}>)(.*?)(</{tag}>)",
                    rf"\g<1>{ffmpeg}\g<3>",
                    updated,
                    count=1,
                    flags=re.IGNORECASE | re.DOTALL,
                )
            else:
                updated = re.sub(
                    r"</EncodingOptions>",
                    f"  <{tag}>{ffmpeg}</{tag}>\n</EncodingOptions>",
                    updated,
                    count=1,
                    flags=re.IGNORECASE,
                )
        if updated != text:
            _write_config_atomic(path, updated)

    def _ensure_known_proxies(self) -> None:
        """Trust localhost so X-Forwarded-For from the CF origin shim is honored."""
        path = self.config_dir / "network.xml"
        self.config_dir.mkdir(parents=True, exist_ok=True)
        proxies = ("127.0.0.1", "::1", "127.0.0.0/8")
        if not path.is_file():
            body = "\n".join(f"    <string>{ip}</string>" for ip in proxies)
            _write_config_atomic(
                path,
                '<?xml version="1.0" encoding="utf-8"?>\n'
                "<NetworkConfiguration>\n"
                "  <KnownProxies>\n"
                f"{body}\n"
                "  </KnownProxies>\n"
                "</NetworkConfiguration>\n",
            )
            return
        text = path.read_text(encoding="utf-8")
        if "<KnownProxies" not in text:
            updated = re.sub(
                r"</NetworkConfiguration>",
                "  <KnownProxies>\n"
                + "\n".join(f"    <string>{ip}</string>" for ip in proxies)
                + "\n  </KnownProxies>\n</NetworkConfiguration>",
                text,
                count=1,
                flags=re.IGNORECASE,
            )
            if updated != text:
                _write_config_atomic(path, updated)
            return
        # Jellyfin maps the legacy alias to IPv4 but keeps its IPv6 /128 prefix.
        # Remove this entry from existing configurations before Jellyfin starts.
        updated = re.sub(
            r"<KnownProxies>.*?</KnownProxies>",
            lambda match: re.sub(
                r"[ \t]*<string>\s*::ffff:127\.0\.0\.1\s*</string>\r?\n?",
                "",
                match[0],
                flags=re.IGNORECASE,
            ),
            text,
            count=1,
            flags=re.IGNORECASE | re.DOTALL,
        )
        for ip in proxies:
            if re.search(
                rf"<string>\s*{re.escape(ip)}\s*</string>", updated, flags=re.IGNORECASE
            ):
                continue
            updated = re.sub(
                r"(<KnownProxies>)",
                rf"\1\n    <string>{ip}</string>",
                updated,
                count=1,
                flags=re.IGNORECASE,
            )
        if updated != text:
            _write_config_atomic(path, updated)

    def build_start_command(self, executable: Path) -> list[str]:
        self._write_http_port(self.port)
        self._ensure_encoder_path()
        self._ensure_known_proxies()
        cmd = [
            str(executable),
            "--datadir",
            str(self.data_dir),
            "--configdir",
            str(self.config_dir),
            "--logdir",
            str(settings.config_dir / "logs" / "jellyfin"),
            "--cachedir",
            str(settings.cache_dir / "jellyfin"),
        ]
        webdir = self._webdir()
        if webdir is not None:
            cmd.extend(["--webdir", str(webdir)])
        return cmd

    def install(self) -> InstallResult:
        self.require_host_arch()
        installer = AppInstaller()
        repo_arch = jellyfin_repo_arch()
        listing_url = f"{JELLYFIN_LINUX_REPO}/latest-stable/{repo_arch}/"
        logger.info("Resolving Jellyfin portable archive from %s", listing_url)
        response = requests.get(listing_url, timeout=30)
        response.raise_for_status()
        filename, version = pick_jellyfin_archive(response.text, repo_arch)
        url = f"{listing_url}{filename}"
        result = installer.install_from_url(
            url=url,
            app_name=self.name,
            executable_name=self.executable_name,
            version=version,
            expected_sha256=jellyfin_archive_sha256(url, filename),
        )
        self.post_install()
        return result

    def _webdir(self) -> Path | None:
        direct = self.install_dir / "jellyfin-web"
        if direct.is_dir():
            return direct
        if not self.install_dir.exists():
            return None
        for candidate in self.install_dir.rglob("jellyfin-web"):
            if candidate.is_dir():
                return candidate
        return None
