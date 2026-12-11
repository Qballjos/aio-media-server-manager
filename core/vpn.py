"""
core/vpn.py — Optional VPN isolation for selected media applications.

Usenet (SABnzbd/NZBGet) always stays on the host network. WireGuard runs in the
container's main network namespace (the pattern that works on Synology). Only
Tunneled apps are forced through wg0 via UID policy
routing — no nested netns. The only NAT is a DNS redirect for that uid.
"""

from __future__ import annotations

import logging

# os, shutil and subprocess are also patched through this module by tests
# (core.vpn.os.mknod, core.vpn.shutil.which, core.vpn.subprocess.run).
import os
import shutil
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from core.settings import Settings, settings
from core.vpn_dns import vpn_dns_forwarder
from core.vpn_proxy import vpn_webui_proxy
from core.vpn_relay import vpn_endpoint_relay
from core.vpn_config import (  # noqa: F401 - re-exported, core.vpn is the public entry point
    PROVIDERS,
    TORRENT_NETNS,
    VPN_TUNNELED_APPS,
    OPENVPN_IFACE,
    MAX_VPN_CONFIG_BYTES,
    VPN_APP_USER,
    VPN_APP_UID,
    VPN_APP_GID,
    _VETH_HOST,
    _VETH_NS,
    _NS_HOST_IP,
    _NS_PEER_IP,
    TORRENT_BRIDGE_HOST,
    _DEFAULT_PORTS,
    _FALLBACK_DNS,
    _KS_CHAIN,
    _UID_KS_CHAIN,
    _UID_DNS_CHAIN,
    _VPN_UID_DNS_SERVERS,
    _VPN_UID_DNS,
    _VPN_UID_RESOLV_OPTIONS,
    _PREPARE_REUSE_SECONDS,
    _LOCAL_DNS_DESTINATIONS,
    _VPN_TABLE,
    _VPN_ROUTE_METRIC,
    _VPN_BLACKHOLE_METRIC,
    _VPN_UID_RULE_PRIORITY,
    _VPN_RULE_PRIORITY,
    _VPN_LOCAL_RULE_PRIORITY,
    _VPN_UID_V6_BLACKHOLE_PRIORITY,
    _UID_REPLY_MARK,
    _UID_REPLY_RULE_PRIORITY,
    default_vpn_config_filename,
    vpn_config_destination,
    save_vpn_config_text,
    select_vpn_config_path,
    sanitize_openvpn_profile,
    openvpn_credentials,
    openvpn_credentials_status,
    openvpn_needs_credentials,
    openvpn_remote_hosts,
    pin_openvpn_remotes,
    update_openvpn_credentials,
    forget_openvpn_password,
    parse_vpn_dns_servers,
    _is_dns_address,
    parse_vpn_underlay_hosts,
    _split_endpoint,
    rewrite_wireguard_endpoint_host_port,
    parse_wireguard_endpoint,
    rewrite_wireguard_endpoints,
    ensure_wireguard_table_off,
    sanitize_wireguard_runtime,
    ensure_wireguard_persistent_keepalive,
    wireguard_covers_default_route,
    wireguard_userspace_binary,
    parse_wireguard_tunnel_address,
    vpn_start_failure_detail,
)
from core.vpn_isolation import (  # noqa: F401 - re-exported, core.vpn is the public entry point
    unwrap_isolation_command,
    VpnIsolationError,
)
from core.vpn_isolation import VpnIsolationMixin
from core.vpn_netns import VpnNetnsMixin
from core.vpn_routing import VpnRoutingMixin
from core.vpn_status import VpnStatusMixin

logger = logging.getLogger(__name__)


def _tun_node_ready(path: Path) -> bool:
    try:
        return stat.S_ISCHR(path.stat().st_mode)
    except OSError:
        return False


def ensure_tun_device(
    path: Path | None = None, *, linux: bool | None = None
) -> str | None:
    """Create /dev/net/tun when the node is missing.

    Synology kernels usually have no WireGuard module, so wg-quick falls back to
    wireguard-go. That binary, and OpenVPN, both need a TUN node. Privileged
    containers can create it even when the NAS never had /dev/net/tun.
    Returns an error string when the node still cannot be opened.
    """
    on_linux = sys.platform.startswith("linux") if linux is None else linux
    if not on_linux:
        return None
    node = path or Path("/dev/net/tun")
    if _tun_node_ready(node):
        return None
    try:
        node.parent.mkdir(parents=True, exist_ok=True)
        if not node.exists():
            os.mknod(node, stat.S_IFCHR | 0o666, os.makedev(10, 200))
        os.chmod(node, 0o666)
    except OSError as exc:
        logger.warning("Could not create TUN device %s: %s", node, exc)
        return (
            "VPN could not create /dev/net/tun "
            f"({exc}). The container needs access to the TUN device: add the "
            'device_cgroup_rules entry "c 10:200 rwm" (or map /dev/net/tun), '
            "then save VPN again in Settings → Network."
        )
    if _tun_node_ready(node):
        logger.info("Created TUN device at %s for userspace WireGuard/OpenVPN.", node)
        return None
    return (
        "VPN needs /dev/net/tun, and the host has not loaded the tun kernel module. "
        "Load it on the host (Synology: Task Scheduler boot-up task as root running "
        "`insmod /lib/modules/tun.ko`), then start the VPN again."
    )


class VpnManager(VpnStatusMixin, VpnIsolationMixin, VpnRoutingMixin, VpnNetnsMixin):
    """Lifecycle entry point. Behaviour is split across the mixins by responsibility."""

    def __init__(self, app_settings: Settings | None = None) -> None:
        self.settings = app_settings or settings
        self._last_error = ""
        self._active_wg_conf: Path | None = None
        self._cached_underlay_ips: list[str] | None = None
        self._handshake_cache: bool | None = None
        self._handshake_cache_at = 0.0
        self._start_lock = threading.Lock()
        self._prepared_at: dict[str, tuple[float, int]] = {}
        self._prepared_downloads: set[str] = set()
        self._wg_ifaces_cache: list[str] | None = None
        self._wg_ifaces_cache_at = 0.0
        self._wireguard_impl = ""

    def _invalidate_runtime_cache(self) -> None:
        self._handshake_cache = None
        self._handshake_cache_at = 0.0
        self._wg_ifaces_cache = None
        self._wg_ifaces_cache_at = 0.0

    @property
    def config_path(self) -> Path:
        return Path(self.settings.vpn_config_path)

    def start(self) -> dict[str, Any]:
        # The watchdog retry and Settings can both start the VPN; one build at a time.
        with self._start_lock:
            return self._start_unlocked()

    def _start_unlocked(self) -> dict[str, Any]:
        if not self.config_path.is_file():
            return self._fail(f"VPN config missing: {self.config_path}")
        self._cached_underlay_ips = None
        proto = self.settings.vpn_protocol

        tun_error = ensure_tun_device()
        if tun_error:
            return self._fail(tun_error)

        if proto == "wireguard":
            return self._start_wireguard_uid()

        if self._is_linux():
            return self._start_openvpn_uid()
        # Non-Linux dev hosts have no isolation; launch the daemon as is.
        error = self._launch_openvpn()
        if error:
            return self._fail(error)
        self._active_wg_conf = None
        self._last_error = ""
        self._invalidate_runtime_cache()
        return {"status": "started", **self.status()}

    def _launch_openvpn(
        self, remote_ips: dict[str, str] | None = None, extra: list[str] | None = None
    ) -> str | None:
        """Start the OpenVPN daemon on a sanitized copy; an error message, or None once it runs."""
        exe = shutil.which("openvpn")
        if not exe:
            return "openvpn is not installed on this host."
        try:
            runtime_config = self._prepared_openvpn_config(remote_ips)
        except OSError as exc:
            return f"Could not prepare OpenVPN config: {exc}"
        try:
            auth_args = self._openvpn_auth_args(runtime_config)
        except OSError as exc:
            return f"Could not prepare the OpenVPN login: {exc}"
        if auth_args is None:
            return (
                "This OpenVPN profile asks for a username and password. "
                "Enter your VPN provider's login under Settings → Network → VPN and save."
            )
        # Profiles saved by older builds were never filtered: launch a sanitized
        # copy. --cd keeps relative ca/auth paths working; --script-security 1
        # after --config overrides anything the profile still sets.
        cmd = [
            exe,
            "--cd",
            str(self.config_path.parent),
            "--config",
            str(runtime_config),
            *auth_args,
            *(extra or []),
            "--script-security",
            "1",
            "--writepid",
            str(runtime_config.parent / "openvpn.pid"),
            "--daemon",
        ]
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=60)
        except subprocess.CalledProcessError as exc:
            return vpn_start_failure_detail(
                exc.returncode, exc.stderr or "", exc.stdout or ""
            )
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            return str(exc)
        return None

    def _start_openvpn_uid(self) -> dict[str, Any]:
        """OpenVPN in the main netns + UID policy routing, like WireGuard.

        No veth and no NAT into the underlay (DSM rejects MASQUERADE there). The
        daemon installs no routes at all (--route-nopull / --route-noexec), so the
        house default stays for everyone; only uid 910 is sent out the tun device
        through table 200, behind the same blackhole and owner-match kill switch.
        """
        if shutil.which("setpriv") is None:
            return self._fail(
                "setpriv (util-linux) is required for OpenVPN app isolation."
            )
        self._ensure_vpn_app_user()
        self._stop_openvpn_daemons()
        vpn_endpoint_relay.stop()
        vpn_webui_proxy.stop_all()
        self._clear_uid_wireguard_routing()
        self._clear_main_wireguard_routing()
        self._teardown_netns()
        # Resolve the servers once here and pin them, so the daemon never needs
        # DNS again and the status page can show which address it uses.
        remote_ips = self._resolve_openvpn_remotes()
        self._cached_underlay_ips = (
            list(dict.fromkeys(remote_ips.values())) or self._resolve_underlay_ips()
        )
        log_path = self._openvpn_runtime_dir() / "openvpn.log"
        error = self._launch_openvpn(
            remote_ips,
            [
                "--dev",
                OPENVPN_IFACE,
                "--dev-type",
                "tun",
                "--route-nopull",
                "--route-noexec",
                "--log",
                str(log_path),
            ],
        )
        if error:
            return self._fail(error)
        self._active_wg_conf = None
        self._invalidate_runtime_cache()
        if not self._wait_for_openvpn_tunnel():
            self._stop_openvpn_daemons()
            return self._fail(
                "OpenVPN did not bring the tunnel up. Check the provider login, that the "
                "server is reachable from the NAS, and the profile. "
                + self._openvpn_log_tail(log_path)
            )
        route_error = self._apply_uid_wireguard_routing()
        if route_error:
            self._stop_openvpn_daemons()
            self._clear_uid_wireguard_routing()
            return self._fail(route_error)
        self._last_error = ""
        vpn_dns_forwarder.ensure(self.tunnel_interface_name)
        for name in sorted(VPN_TUNNELED_APPS):
            self.prepare_tunneled_app(name)
        logger.info(
            "OpenVPN up in main netns on %s; tunneled apps use uid %s via routing table %s",
            OPENVPN_IFACE,
            VPN_APP_UID,
            _VPN_TABLE,
        )
        self._invalidate_runtime_cache()
        return {"status": "started", **self.status()}

    def _wait_for_openvpn_tunnel(self, timeout_seconds: float = 45.0) -> bool:
        """True once the tun device has its address; False if the daemon exits or time runs out."""
        started = time.monotonic()
        while True:
            self._invalidate_runtime_cache()
            if self._main_tunnel_interface_names():
                return True
            elapsed = time.monotonic() - started
            # The daemon writes its pid file just after it forks; allow for that.
            if elapsed >= timeout_seconds or (
                elapsed >= 5.0 and not self._openvpn_daemon_alive()
            ):
                return False
            time.sleep(1.0)

    @staticmethod
    def _openvpn_log_tail(path: Path, lines: int = 3) -> str:
        try:
            tail = (
                path.read_text(encoding="utf-8", errors="replace")
                .strip()
                .splitlines()[-lines:]
            )
        except OSError:
            return ""
        return " | ".join(line.strip() for line in tail)[:600]

    def _openvpn_auth_args(self, runtime_config: Path) -> list[str] | None:
        """``--auth-user-pass <file>`` for a profile that prompts for a login; None when none is saved.

        The login goes into a root-only file next to the sanitized copy; it never
        appears on the command line or in the saved profile.
        """
        auth_path = runtime_config.parent / "auth.txt"
        auth_path.unlink(missing_ok=True)
        if not openvpn_needs_credentials(
            runtime_config.read_text(encoding="utf-8", errors="replace")
        ):
            return []
        credentials = openvpn_credentials()
        if credentials is None:
            return None
        fd = os.open(
            auth_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
        )
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(f"{credentials[0]}\n{credentials[1]}\n")
        return ["--auth-user-pass", str(auth_path)]

    def _resolve_openvpn_remotes(self) -> dict[str, str]:
        """Lower-cased ``remote`` host → IPv4 address, resolved in the manager's namespace."""
        import socket

        try:
            text = self.config_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return {}
        mapping: dict[str, str] = {}
        for host in openvpn_remote_hosts(text):
            if _is_dns_address(host) and ":" not in host:
                mapping[host] = host
                continue
            try:
                infos = socket.getaddrinfo(host, None, socket.AF_INET)
            except OSError:
                logger.warning("Could not resolve OpenVPN server %s.", host)
                continue
            if infos:
                mapping[host] = infos[0][4][0]
        return mapping

    def _openvpn_runtime_dir(self) -> Path:
        runtime_dir = Path("/run/amm-vpn")
        try:
            runtime_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            runtime_dir = Path(self.settings.config_dir) / "vpn" / ".run"
            runtime_dir.mkdir(parents=True, exist_ok=True)
        return runtime_dir

    def _openvpn_daemon_alive(self) -> bool:
        """True when a pid file names a running openvpn process."""
        for pidfile in self._openvpn_pidfiles():
            try:
                pid = int(pidfile.read_text(encoding="utf-8").strip())
                comm = Path(f"/proc/{pid}/comm").read_text(encoding="utf-8").strip()
            except (OSError, ValueError):
                continue
            if comm == "openvpn":
                return True
        return False

    def _openvpn_pidfiles(self) -> list[Path]:
        return [
            Path("/run/amm-vpn") / "openvpn.pid",
            Path(self.settings.config_dir) / "vpn" / ".run" / "openvpn.pid",
        ]

    def _stop_openvpn_daemons(self) -> None:
        """Stop only the daemon this manager started (native installs may run other OpenVPN tunnels).

        Retries must not stack daemons, so the previous one is ended by its pid
        file, after checking the pid still belongs to an openvpn process.
        """
        import signal

        for pidfile in self._openvpn_pidfiles():
            try:
                pid = int(pidfile.read_text(encoding="utf-8").strip())
            except (OSError, ValueError):
                continue
            try:
                comm = Path(f"/proc/{pid}/comm").read_text(encoding="utf-8").strip()
            except OSError:
                comm = ""
            if comm == "openvpn":
                try:
                    os.kill(pid, signal.SIGTERM)
                except OSError:
                    pass
                # The next daemon reuses the tun device name; let this one release it.
                deadline = time.monotonic() + 5.0
                while Path(f"/proc/{pid}").exists() and time.monotonic() < deadline:
                    time.sleep(0.2)
            pidfile.unlink(missing_ok=True)

    def _prepared_openvpn_config(
        self, remote_ips: dict[str, str] | None = None
    ) -> Path:
        """Private sanitized copy of the OpenVPN profile for the root daemon."""
        raw = self.config_path.read_text(encoding="utf-8", errors="replace")
        cleaned, dropped = sanitize_openvpn_profile(raw)
        if dropped:
            logger.warning(
                "Ignoring OpenVPN directives at launch: %s", ", ".join(dropped)
            )
        if remote_ips:
            cleaned = pin_openvpn_remotes(cleaned, remote_ips)
        dest = self._openvpn_runtime_dir() / "client.ovpn"
        dest.unlink(missing_ok=True)
        fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(cleaned if cleaned.endswith("\n") else cleaned + "\n")
        return dest

    def _start_wireguard_uid(self) -> dict[str, Any]:
        """WireGuard in main netns + UID policy routing (Synology-safe, no iptables NAT)."""
        try:
            raw = self.config_path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return self._fail(f"Could not read WireGuard config: {exc}")
        if not wireguard_covers_default_route(raw):
            return self._fail(
                "WireGuard AllowedIPs must include 0.0.0.0/0 so indexers and DNS "
                "can use the tunnel. Split-tunnel profiles are not supported."
            )
        self._cached_underlay_ips = self._resolve_underlay_ips()
        if not self._cached_underlay_ips:
            return self._fail(
                "Could not resolve the VPN Endpoint to an IP from the house network. "
                "Check DNS on the NAS or use a numeric Endpoint in the profile."
            )
        if shutil.which("setpriv") is None:
            return self._fail(
                "setpriv (util-linux) is required for WireGuard app isolation."
            )
        self._ensure_vpn_app_user()

        # Tear down leftover nested-netns / relay experiments from older builds.
        vpn_endpoint_relay.stop()
        vpn_webui_proxy.stop_all()
        self._clear_uid_wireguard_routing()
        self._clear_main_wireguard_routing()
        if self._is_linux():
            self._teardown_netns()

        exe = shutil.which("wg-quick")
        if not exe:
            return self._fail("wireguard tools are not installed on this host.")
        try:
            up_conf = self._prepared_wireguard_config()
        except OSError as exc:
            return self._fail(f"Could not prepare WireGuard config: {exc}")
        self._wireguard_down_main(up_conf)
        env = os.environ.copy()
        env["PATH"] = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
        env.pop("WG_QUICK_USERSPACE_IMPLEMENTATION", None)
        go_bin = wireguard_userspace_binary(
            kernel_module=self._kernel_wireguard_available(),
            go_bin=shutil.which("wireguard-go"),
        )
        if go_bin:
            env["WG_QUICK_USERSPACE_IMPLEMENTATION"] = go_bin
            self._wireguard_impl = "wireguard-go"
            logger.info(
                "WireGuard using wireguard-go; this kernel has no WireGuard module."
            )
        else:
            self._wireguard_impl = "kernel"
            logger.info("WireGuard using the kernel module.")
        try:
            subprocess.run(
                [exe, "up", str(up_conf)],
                check=True,
                capture_output=True,
                text=True,
                timeout=60,
                env=env,
            )
        except subprocess.CalledProcessError as exc:
            return self._fail(
                vpn_start_failure_detail(
                    exc.returncode, exc.stderr or "", exc.stdout or ""
                )
            )
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            return self._fail(str(exc))

        self._active_wg_conf = up_conf
        # Teardown may have probed interfaces while none existed; drop that miss.
        self._wg_ifaces_cache = None
        self._wg_ifaces_cache_at = 0.0
        route_error = self._apply_uid_wireguard_routing()
        if route_error:
            self._wireguard_down_main(up_conf)
            self._clear_uid_wireguard_routing()
            return self._fail(route_error)
        if not self._wait_for_wireguard_handshake():
            self._wireguard_down_main(up_conf)
            self._clear_uid_wireguard_routing()
            return self._fail(
                "WireGuard interface is up but no handshake completed. "
                "Check the Privado profile, endpoint UDP reachability from the NAS, "
                "and that outbound UDP is not blocked."
            )
        self._last_error = ""
        vpn_dns_forwarder.ensure(self.tunnel_interface_name)
        for name in sorted(VPN_TUNNELED_APPS):
            self.prepare_tunneled_app(name)
        logger.info(
            "WireGuard up in main netns; torrent apps use uid %s via routing table %s",
            VPN_APP_UID,
            _VPN_TABLE,
        )
        self._invalidate_runtime_cache()
        return {"status": "started", **self.status()}

    def _fail(self, detail: str) -> dict[str, Any]:
        self._last_error = (detail or "VPN start failed.")[:2000]
        logger.error("VPN start failed: %s", self._last_error)
        self._invalidate_runtime_cache()
        return {"status": "error", "detail": self._last_error, **self.status()}

    def stop(self) -> dict[str, Any]:
        vpn_webui_proxy.stop_all()
        vpn_endpoint_relay.stop()
        vpn_dns_forwarder.stop()
        proto = self.settings.vpn_protocol
        if proto == "wireguard" and shutil.which("wg-quick"):
            down_conf = (
                self._active_wg_conf
                if self._active_wg_conf and self._active_wg_conf.is_file()
                else self.config_path
            )
            self._wireguard_down_main(down_conf)
            self._wireguard_down_netns(down_conf)
        self._active_wg_conf = None
        self._cached_underlay_ips = None
        if self._is_linux():
            if proto == "openvpn":
                self._stop_openvpn_daemons()
            self._clear_uid_wireguard_routing()
            self._clear_main_wireguard_routing()
            self._teardown_netns()
        self._invalidate_runtime_cache()
        return {"status": "stopped", **self.status()}

    def refresh_local_forwards(self) -> None:
        """Keep UID routes / netns proxies healthy while VPN is up."""
        if not self.settings.vpn_enabled or not self._is_linux():
            vpn_webui_proxy.stop_all()
            vpn_endpoint_relay.stop()
            return
        if not self.tunneled_apps_allowed():
            return
        if self.uses_uid_isolation():
            vpn_webui_proxy.stop_all()
            vpn_endpoint_relay.stop()
            self._apply_uid_wireguard_routing()
            vpn_dns_forwarder.ensure(self.tunnel_interface_name)
            return
        self._forward_local_ports()
        self._write_netns_resolv(self._dns_for_netns())


vpn_manager = VpnManager()
