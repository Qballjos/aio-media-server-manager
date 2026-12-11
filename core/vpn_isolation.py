"""Per-app VPN isolation: wrapping tunneled commands, the VPN app user and
download permissions, and enforcement against apps that escaped the tunnel.

A tunneled app must never fall back to the house network. Everything here
either refuses to start an app or wraps it so it runs as the VPN uid or
inside the torrent namespace.
"""

from __future__ import annotations

import logging
import os
import pwd
import shutil
import stat
import subprocess
import time
from pathlib import Path

from core.vpn_dns import LISTEN_HOST as _VPN_DNS_CACHE
from core.library_layout import LibraryLayout
from core.vpn_config import (
    VPN_TUNNELED_APPS,
    VPN_PRIVATE_CONFIG_APPS,
    VPN_LIBRARY_WRITER_APPS,
    VPN_APP_USER,
    VPN_APP_UID,
    VPN_APP_GID,
    _VPN_UID_DNS_SERVERS,
    _VPN_UID_RESOLV_OPTIONS,
    _PREPARE_REUSE_SECONDS,
)

logger = logging.getLogger("core.vpn")


def unwrap_isolation_command(cmd: list[str] | None) -> list[str]:
    """Strip setpriv / netns / resolv-mount / env wrappers so reclaim can match the real binary."""
    out = list(cmd or [])
    if out and Path(out[0]).name == "unshare":
        if "--" in out:
            out = out[out.index("--") + 1 :]
        if out and Path(out[0]).name == "sh":
            out = out[1:]
        if out and Path(out[0]).name == "enter-tunnel.sh":
            out = out[1:]
        if out and Path(out[0]).name == "resolv.tunneled.conf":
            out = out[1:]
    if len(out) >= 4 and out[0] == "ip" and out[1] == "netns" and out[2] == "exec":
        out = out[4:]
    if out and Path(out[0]).name == "setpriv":
        if "--" in out:
            out = out[out.index("--") + 1 :]
        else:
            idx = 1
            while idx < len(out) and out[idx].startswith("-"):
                idx += 1
            out = out[idx:]
    if out and Path(out[0]).name == "env":
        idx = 1
        while idx < len(out) and "=" in out[idx] and not out[idx].startswith("-"):
            idx += 1
        out = out[idx:]
    return out


class VpnIsolationError(RuntimeError):
    """Raised when a tunneled app would leak traffic off the VPN."""


class VpnIsolationMixin:
    """Per-app isolation and enforcement for VpnManager."""

    def isolation_mode(self) -> str:
        if not self.settings.vpn_enabled or not self._is_linux():
            return "off"
        # WireGuard and OpenVPN both run in the main namespace with UID routing.
        return "uid"

    def uses_uid_isolation(self) -> bool:
        return self.isolation_mode() == "uid"

    def uses_netns_isolation(self) -> bool:
        return self.isolation_mode() == "netns"

    def wrap_torrent_command(self, cmd: list[str]) -> list[str]:
        return self.wrap_isolated_command(cmd)

    def _vpn_app_gid(self) -> int:
        """Primary group for VPN-isolated apps — share PGID so downloads stay group-readable by Arr."""
        try:
            gid = int(self.settings.pgid)
        except (TypeError, ValueError):
            gid = VPN_APP_GID
        return gid if gid > 0 else VPN_APP_GID

    def wrap_isolated_command(self, cmd: list[str]) -> list[str]:
        """Force tunneled apps through the VPN without nested NAT on Synology."""
        if not self.settings.vpn_enabled:
            return cmd
        if not self._is_linux():
            return cmd
        if self.uses_uid_isolation():
            if shutil.which("setpriv") is None:
                # Fail closed: never start torrent apps on the house WAN.
                logger.error(
                    "setpriv not found; refusing to start tunneled apps without VPN UID isolation."
                )
                raise VpnIsolationError(
                    "setpriv (util-linux) is required to isolate tunneled apps "
                    "onto the VPN. Install util-linux or turn VPN off in Settings → Network."
                )
            self._ensure_vpn_app_user()
            home = f"/tmp/{VPN_APP_USER}"
            gid = self._vpn_app_gid()
            isolated = [
                "setpriv",
                f"--reuid={VPN_APP_UID}",
                f"--regid={gid}",
                "--clear-groups",
                "--",
                "env",
                f"HOME={home}",
                f"USER={VPN_APP_USER}",
                f"LOGNAME={VPN_APP_USER}",
                *cmd,
            ]
            return self._wrap_tunneled_resolv(isolated)
        # Fail closed if a future isolation mode has no wrapper here.
        raise VpnIsolationError(
            f"No VPN isolation available for mode '{self.isolation_mode()}'."
        )

    def _wrap_tunneled_resolv(self, cmd: list[str]) -> list[str]:
        """Show VPN apps a resolver of their own. Everyone else keeps the container file.

        Hotio points the whole container at one resolver. AIO cannot: Usenet and
        the Arr apps stay on the house network. A private mount of resolv.conf
        does the split without iptables NAT, which DSM often rejects.
        """
        unshare = shutil.which("unshare")
        resolv = self._write_tunneled_resolv() if unshare else None
        if not unshare or resolv is None:
            return cmd
        script = resolv.parent / "enter-tunnel.sh"
        # `sh script` still runs when the config volume is mounted noexec.
        return [
            unshare,
            "--mount",
            "--propagation",
            "private",
            "--",
            "sh",
            str(script),
            str(resolv),
            *cmd,
        ]

    def _write_tunneled_resolv(self) -> Path | None:
        servers = (_VPN_DNS_CACHE, *_VPN_UID_DNS_SERVERS)
        content = (
            "".join(f"nameserver {server}\n" for server in servers)
            + _VPN_UID_RESOLV_OPTIONS
        )
        script = '#!/bin/sh\nmount --bind "$1" /etc/resolv.conf || exit 1\nshift\nexec "$@"\n'
        for directory in (
            Path("/run/amm-vpn"),
            Path(self.settings.config_dir) / "vpn" / ".run",
        ):
            try:
                directory.mkdir(parents=True, exist_ok=True)
                path = directory / "resolv.tunneled.conf"
                if not path.is_file() or path.read_text(encoding="utf-8") != content:
                    path.write_text(content, encoding="utf-8")
                    logger.info(
                        "VPN apps resolve via %s. Other apps keep the container resolver.",
                        ", ".join(_VPN_UID_DNS_SERVERS),
                    )
                launcher = directory / "enter-tunnel.sh"
                if (
                    not launcher.is_file()
                    or launcher.read_text(encoding="utf-8") != script
                ):
                    launcher.write_text(script, encoding="utf-8")
                    launcher.chmod(0o755)
                return path
            except OSError:
                continue
        logger.warning(
            "Could not write the VPN uid resolver. Tunneled apps keep the container DNS."
        )
        return None

    def assert_can_start_tunneled_app(self, name: str) -> None:
        """Kill switch only applies while the VPN switch is on."""
        if name not in VPN_TUNNELED_APPS:
            return
        if not self.settings.vpn_enabled:
            return
        if not self._is_linux():
            logger.warning("VPN is enabled but isolation is Linux-only.")
            return
        if self.tunneled_apps_allowed():
            if self.uses_uid_isolation() and not self._uid_kill_switch_in_place():
                raise VpnIsolationError(
                    f"Refusing to start '{name}': the VPN kill switch is not in place. "
                    "Neither the table-200 blackhole route nor the iptables owner-match rule "
                    "could be installed, so traffic could leak to the house network if the "
                    "tunnel drops. Check NET_ADMIN and the xt_owner module, then restart the VPN."
                )
            self.prepare_tunneled_app(name)
            return
        raise VpnIsolationError(
            f"Refusing to start '{name}' off-VPN: the VPN tunnel must be up "
            "while VPN is enabled. Turn the VPN switch off in Settings → Network to run "
            "on the house network."
        )

    def tunneled_apps_allowed(self) -> bool:
        """True when VPN is off (house network OK) or the tunnel data plane is up."""
        if not self.settings.vpn_enabled:
            return True
        if not self._is_linux():
            return True
        return self._tunnel_up()

    def prepare_tunneled_app(self, name: str) -> None:
        """Ensure config/data paths are writable by the VPN app UID."""
        if not self.uses_uid_isolation():
            return
        from applications.catalog import ApplicationCatalog

        try:
            catalog = ApplicationCatalog(app_settings=self.settings)
            config_dir = (
                Path(catalog.get(name).config_dir) if catalog.has(name) else None
            )
        except Exception:
            logger.debug("Could not resolve config dir for %s", name, exc_info=True)
            config_dir = None
        # VPN start, the boot check, and the supervisor all prepare the same app within seconds.
        # An install in between touches the config dir, which changes its mtime and forces a redo.
        try:
            stamp = config_dir.stat().st_mtime_ns if config_dir else 0
        except OSError:
            stamp = -1
        now = time.monotonic()
        last = self._prepared_at.get(name)
        if last and last[1] == stamp and now - last[0] < _PREPARE_REUSE_SECONDS:
            return
        self._ensure_vpn_app_user()
        gid = self._vpn_app_gid()
        try:
            if config_dir is not None:
                self._chown_tree(config_dir, uid=VPN_APP_UID, gid=gid)
                self._strip_posix_acls(config_dir)
                if name in VPN_PRIVATE_CONFIG_APPS:
                    self._chmod_tree(config_dir, dir_mode=0o700, file_mode=0o600)
                else:
                    self._chmod_tree(config_dir, dir_mode=0o755, file_mode=0o644)
                if not self._vpn_uid_can_write(config_dir, gid=gid):
                    # Synology ACL often blocks uid 910 even after chown; open the app config.
                    logger.warning(
                        "VPN uid %s still cannot write %s after chown; relaxing mode (Synology ACL).",
                        VPN_APP_UID,
                        config_dir,
                    )
                    self._chmod_tree(config_dir, dir_mode=0o777, file_mode=0o666)
                    self._strip_posix_acls(config_dir)
                    if not self._vpn_uid_can_write(config_dir, gid=gid):
                        logger.error(
                            "VPN uid %s cannot write %s. On Synology run: "
                            "sudo synoacltool -del %s (host path) then chown -R %s:%s that folder.",
                            VPN_APP_UID,
                            config_dir,
                            config_dir,
                            VPN_APP_UID,
                            gid,
                        )
        except Exception:
            logger.debug("Could not resolve config dir for %s", name, exc_info=True)
        # Downloads stay owned by PUID:PGID so Arr can import; VPN uid shares PGID.
        self._prepare_shared_download_tree(Path(self.settings.download_dir), gid=gid)
        if name in VPN_LIBRARY_WRITER_APPS:
            self._prepare_library_folders(gid=gid)
        try:
            stamp = config_dir.stat().st_mtime_ns if config_dir else 0
        except OSError:
            stamp = -1
        self._prepared_at[name] = (time.monotonic(), stamp)

    def _vpn_uid_can_write(self, path: Path, *, gid: int) -> bool:
        if not path.is_dir():
            return False
        setpriv = shutil.which("setpriv")
        if not setpriv:
            return False
        probe = path / f".ammvpn_write_test_{VPN_APP_UID}"
        try:
            result = subprocess.run(
                [
                    setpriv,
                    f"--reuid={VPN_APP_UID}",
                    f"--regid={gid}",
                    "--clear-groups",
                    "--",
                    "sh",
                    "-c",
                    f"echo ok > '{probe}' && rm -f '{probe}'",
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            return result.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def _strip_posix_acls(self, path: Path) -> None:
        setfacl = shutil.which("setfacl")
        if not setfacl or not path.exists():
            return
        try:
            subprocess.run(
                [setfacl, "-b", "-R", str(path)],
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            logger.debug("setfacl -b %s failed: %s", path, exc)

    def _chmod_tree(self, path: Path, *, dir_mode: int, file_mode: int) -> None:
        if not path.exists():
            return
        try:
            if path.is_dir():
                os.chmod(path, dir_mode)
            else:
                os.chmod(path, file_mode)
                return
        except OSError as exc:
            logger.debug("chmod %s failed: %s", path, exc)
        for root, dirs, files in os.walk(path):
            for names, want in ((dirs, dir_mode), (files, file_mode)):
                for name in names:
                    target = os.path.join(root, name)
                    try:
                        if stat.S_IMODE(os.stat(target).st_mode) != want:
                            os.chmod(target, want)
                    except OSError:
                        pass

    def _prepare_shared_download_tree(self, path: Path, *, gid: int) -> None:
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            logger.warning("Could not create download dir %s: %s", path, exc)
            return
        # A full walk of the downloads share is slow on Unraid /mnt/user; once per boot is enough
        # because setgid directories keep new files in the shared group.
        key = f"{path}:{gid}"
        if key in self._prepared_downloads:
            return
        self._prepared_downloads.add(key)
        try:
            puid = int(self.settings.puid)
        except (TypeError, ValueError):
            puid = VPN_APP_UID
        # Owner stays PUID; group PGID with setgid so new files stay group-accessible.
        if not self._chown_tree(path, uid=puid, gid=gid, mode=0o2775):
            # VPN uid must be able to write into the tree even when some files are 644/755.
            self._ensure_group_writable(path)

    def _prepare_library_folders(self, *, gid: int) -> None:
        """Let the VPN user import into the library through the shared group.

        Directories only: files keep their owner and mode.
        """
        layout = LibraryLayout.from_settings(self.settings)
        for library in (layout.movies, layout.tv, layout.anime, layout.music):
            try:
                library.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                logger.warning("Could not create library folder %s: %s", library, exc)
                continue
            # os.walk does not follow symlinked directories.
            for root, _dirs, _files in os.walk(library):
                try:
                    st = os.lstat(root)
                    if st.st_gid != gid:
                        os.chown(root, -1, gid, follow_symlinks=False)
                    mode = stat.S_IMODE(st.st_mode)
                    if mode | 0o2070 != mode:
                        os.chmod(root, mode | 0o2070)
                except OSError as exc:
                    logger.warning(
                        "VPN apps may not be able to write %s: %s", root, exc
                    )

    def _ensure_group_writable(self, path: Path) -> None:
        if not path.is_dir():
            return
        for root, dirs, files in os.walk(path):
            for name in dirs:
                target = Path(root) / name
                try:
                    mode = target.stat().st_mode
                    if mode | 0o2770 != mode:
                        os.chmod(target, mode | 0o2770)
                except OSError:
                    pass
            for name in files:
                target = Path(root) / name
                try:
                    mode = target.stat().st_mode
                    if mode | 0o660 != mode:
                        os.chmod(target, mode | 0o660)
                except OSError:
                    pass

    def _ensure_vpn_app_user(self) -> None:
        home = Path(f"/tmp/{VPN_APP_USER}")
        try:
            home.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        try:
            pwd.getpwnam(VPN_APP_USER)
        except KeyError:
            cmd = [
                "useradd",
                "-u",
                str(VPN_APP_UID),
                "-g",
                str(VPN_APP_GID) if self._group_exists(VPN_APP_GID) else "nogroup",
                "-M",
                "-d",
                str(home),
                "-s",
                "/usr/sbin/nologin",
                VPN_APP_USER,
            ]
            # Prefer creating the group first.
            subprocess.run(
                ["groupadd", "-g", str(VPN_APP_GID), VPN_APP_USER],
                capture_output=True,
                text=True,
                timeout=10,
            )
            cmd = [
                "useradd",
                "-u",
                str(VPN_APP_UID),
                "-g",
                str(VPN_APP_GID),
                "-M",
                "-d",
                str(home),
                "-s",
                "/usr/sbin/nologin",
                VPN_APP_USER,
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            if (
                result.returncode != 0
                and "already exists" not in (result.stderr or "").lower()
            ):
                logger.warning(
                    "Could not create %s user: %s",
                    VPN_APP_USER,
                    (result.stderr or "")[:200],
                )
        try:
            os.chown(home, VPN_APP_UID, VPN_APP_GID)
        except OSError:
            pass

    @staticmethod
    def _group_exists(gid: int) -> bool:
        import grp

        try:
            grp.getgrgid(gid)
            return True
        except KeyError:
            return False

    def _chown_tree(
        self,
        path: Path,
        *,
        uid: int = VPN_APP_UID,
        gid: int = VPN_APP_GID,
        mode: int | None = 0o755,
    ) -> bool:
        """Own and mode the tree; False when the top-level chown failed and chown -R was tried."""
        if not path.exists():
            try:
                path.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                logger.warning("Could not create %s for VPN apps: %s", path, exc)
                return False
        try:
            os.chown(path, uid, gid)
            if mode is not None:
                os.chmod(path, mode)
        except OSError as exc:
            logger.warning("chown/chmod %s -> %s:%s failed: %s", path, uid, gid, exc)
            # Fall back to recursive chown(1) which sometimes succeeds when os.chown fails.
            self._chown_cli(path, uid, gid)
            return False
        if not path.is_dir():
            return True
        file_mode = (
            None if mode is None else (0o644 if mode == 0o755 else (mode & 0o666))
        )
        # Stat first and only write what differs: chown/chmod on every file is what makes a
        # large downloads share slow, and most entries are already right after the first boot.
        for root, dirs, files in os.walk(path):
            for name in dirs + files:
                target = os.path.join(root, name)
                try:
                    st = os.stat(target)
                    changed = st.st_uid != uid or st.st_gid != gid
                    if changed:
                        os.chown(target, uid, gid)
                    if stat.S_ISDIR(st.st_mode):
                        want = mode
                    elif stat.S_ISREG(st.st_mode):
                        want = file_mode
                    else:
                        want = None
                    if want is not None and (
                        changed or stat.S_IMODE(st.st_mode) != want
                    ):
                        os.chmod(target, want)
                except OSError:
                    pass
        return True

    def _chown_cli(self, path: Path, uid: int, gid: int) -> None:
        chown = shutil.which("chown")
        if not chown:
            return
        try:
            result = subprocess.run(
                [chown, "-R", f"{uid}:{gid}", str(path)],
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            if result.returncode != 0:
                logger.warning(
                    "chown -R %s:%s %s failed: %s",
                    uid,
                    gid,
                    path,
                    (result.stderr or result.stdout or "")[:200],
                )
        except (OSError, subprocess.TimeoutExpired) as exc:
            logger.warning("chown -R %s failed: %s", path, exc)

    def reclaim_clearnet_tunneled_processes(self) -> list[str]:
        """Kill tunneled-app processes that are not running as the VPN UID.

        Leftover house-network copies (started before VPN, or after a failed
        reclaim) are the most common real-world IP leak with WireGuard UID mode.
        """
        if not self.uses_uid_isolation():
            return []
        try:
            import psutil
        except ImportError:
            return []
        from applications.catalog import ApplicationCatalog

        catalog = ApplicationCatalog(app_settings=self.settings)
        leaked: list[str] = []
        for name in sorted(VPN_TUNNELED_APPS):
            if not catalog.has(name):
                continue
            plugin = catalog.get(name)
            if not plugin.is_installed():
                continue
            exe = plugin.executable_path()
            if exe is None:
                continue
            token_path = str(exe)
            exe_name = exe.name
            mine = {os.getpid(), os.getppid()}
            found_wrong_uid = False
            try:
                processes = list(psutil.process_iter(["pid", "cmdline", "uids"]))
            except (psutil.Error, PermissionError, OSError):
                processes = []
            for proc in processes:
                pid = proc.info.get("pid")
                if not pid or pid in mine:
                    continue
                cmdline = proc.info.get("cmdline") or []
                joined = " ".join(cmdline)
                if token_path not in joined and exe_name not in joined:
                    continue
                # Ignore unrelated processes that only mention the name in args.
                if not any(
                    token_path in part or part.endswith(exe_name) for part in cmdline
                ):
                    continue
                uids = proc.info.get("uids")
                real_uid = getattr(uids, "real", None) if uids is not None else None
                if real_uid is None:
                    try:
                        real_uid = proc.uids().real
                    except (psutil.Error, AttributeError):
                        continue
                if int(real_uid) == VPN_APP_UID:
                    continue
                found_wrong_uid = True
                try:
                    logger.error(
                        "Killing clearnet %s PID %s (uid %s; expected VPN uid %s)",
                        name,
                        pid,
                        real_uid,
                        VPN_APP_UID,
                    )
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except psutil.TimeoutExpired:
                        proc.kill()
                except (psutil.Error, OSError):
                    continue
            # Do not call reclaim_leftover_processes here — it is UID-blind and would
            # SIGTERM the correctly isolated VPN UID processes every isolation tick.
            if found_wrong_uid:
                leaked.append(name)
        return leaked
