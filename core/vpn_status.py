"""VPN runtime status and health checks: tunnel interfaces, handshake
freshness, and the status payload the dashboard reads.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from core.supervisor import ProcessSupervisor
from core.vpn_dns import vpn_dns_forwarder
from core.vpn_proxy import vpn_webui_proxy
from core.vpn_config import (
    PROVIDERS,
    OPENVPN_IFACE,
    TORRENT_NETNS,
    VPN_TUNNELED_APPS,
    VPN_APP_UID,
    openvpn_credentials_status,
    parse_wireguard_tunnel_address,
)

logger = logging.getLogger("core.vpn")


class VpnStatusMixin:
    """Runtime status and health checks for VpnManager."""

    def status(self) -> dict[str, Any]:
        # Do not cache the full payload — settings like vpn_enabled must be live.
        # Expensive wg/iface probes are cached separately for ~2s.
        tunnel_up = self._tunnel_up()
        netns = self._netns_exists()
        isolated = bool(self.settings.vpn_enabled and tunnel_up)
        supervisor = ProcessSupervisor.get()
        running: dict[str, bool] = {}
        unprotected: list[str] = []
        for name in sorted(VPN_TUNNELED_APPS):
            is_running = supervisor.status(name).value == "running"
            running[name] = is_running
            if self._unprotected(is_running, isolated):
                unprotected.append(name)
        handshake_ok = (
            self._wireguard_handshake_fresh()
            if self.settings.vpn_protocol == "wireguard"
            else tunnel_up
        )
        return {
            "enabled": self.settings.vpn_enabled,
            "enforce": self.settings.vpn_enforce,
            "provider": self.settings.vpn_provider,
            "protocol": self.settings.vpn_protocol,
            "config_present": self.config_path.is_file(),
            **openvpn_credentials_status(self.config_path, self.settings.vpn_protocol),
            "config_path": str(self.config_path),
            "tunnel_up": tunnel_up,
            "kill_switch": bool(self.settings.vpn_enabled),
            "netns": TORRENT_NETNS if os.name == "posix" else None,
            "netns_ready": netns,
            "platform_linux": self._is_linux(),
            "qbittorrent_running": running.get("qbittorrent", False),
            "qbittorrent_unprotected": "qbittorrent" in unprotected,
            "prowlarr_running": running.get("prowlarr", False),
            "prowlarr_unprotected": "prowlarr" in unprotected,
            "flaresolverr_running": running.get("flaresolverr", False),
            "flaresolverr_unprotected": "flaresolverr" in unprotected,
            "tunneled_apps": sorted(VPN_TUNNELED_APPS),
            "unprotected_apps": unprotected,
            "dns_cache": vpn_dns_forwarder.status(),
            "wireguard_impl": self._wireguard_impl,
            "supported_providers": list(PROVIDERS),
            "usenet_bypasses_vpn": True,
            "last_error": self._last_error or "",
            "endpoint_hosts": self._endpoint_hosts(),
            "endpoint_ips": list(self._cached_underlay_ips or []),
            "webui_proxy_ports": vpn_webui_proxy.listening_ports(),
            "handshake_ok": handshake_ok,
            "isolation_mode": self.isolation_mode(),
            "vpn_app_uid": VPN_APP_UID if self.uses_uid_isolation() else None,
        }

    def _tunnel_ipv4(self, wg: str) -> str | None:
        text = ""
        path = self._active_wg_conf
        if path is not None and path.is_file():
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
        addr = parse_wireguard_tunnel_address(text)
        if addr:
            return addr
        result = self._ip(["-4", "-o", "addr", "show", "dev", wg])
        for line in (result.stdout or "").splitlines():
            parts = line.split()
            if "inet" not in parts:
                continue
            host = parts[parts.index("inet") + 1].split("/", 1)[0]
            if host.count(".") == 3:
                return host
        return None

    def _warn_once(self, key: str, message: str, *args: object) -> None:
        seen = getattr(self, "_warned_once", None)
        if seen is None:
            seen = set()
            self._warned_once = seen
        if key in seen:
            return
        seen.add(key)
        logger.warning(message, *args)

    def _log_once(self, key: str, message: str, *args: object) -> None:
        seen = getattr(self, "_warned_once", None)
        if seen is None:
            seen = set()
            self._warned_once = seen
        if key in seen:
            return
        seen.add(key)
        logger.info(message, *args)

    def _unprotected(self, running: bool, isolated: bool) -> bool:
        if not running:
            return False
        if not self.settings.vpn_enabled:
            return False
        return not isolated

    def _main_tunnel_interface_names(self) -> list[str]:
        now = time.monotonic()
        if self._wg_ifaces_cache is not None and (now - self._wg_ifaces_cache_at) < 2.0:
            return list(self._wg_ifaces_cache)
        names = self._discover_main_tunnel_interfaces()
        # Never cache a miss — teardown probes before wg-quick up and would
        # hide the interface for the next 2s ("no wg interface was found").
        if names:
            self._wg_ifaces_cache = names
            self._wg_ifaces_cache_at = now
        return list(names)

    def _discover_main_tunnel_interfaces(self) -> list[str]:
        if self.settings.vpn_protocol == "openvpn":
            # Only our own device, and only once OpenVPN has given it an address.
            result = self._ip(["-4", "-o", "addr", "show", "dev", OPENVPN_IFACE])
            return (
                [OPENVPN_IFACE]
                if result.returncode == 0 and " inet " in (result.stdout or "")
                else []
            )
        names: list[str] = []
        wg = shutil.which("wg")
        if wg:
            try:
                out = subprocess.run(
                    [wg, "show", "interfaces"],
                    capture_output=True,
                    text=True,
                    timeout=3,
                    check=False,
                )
                if out.returncode == 0:
                    for token in (out.stdout or "").split():
                        if token and token not in names:
                            names.append(token)
            except (OSError, subprocess.TimeoutExpired):
                pass
        if names:
            return names
        # Prefer "up", then any link — userspace wg can briefly report DOWN.
        for args in (["-o", "link", "show", "up"], ["-o", "link", "show"]):
            result = self._ip(args)
            for line in (result.stdout or "").splitlines():
                parts = line.split(":", 2)
                if len(parts) < 2:
                    continue
                name = parts[1].strip().split("@", 1)[0]
                if (
                    name.startswith("wg") or name.startswith("tun")
                ) and name not in names:
                    names.append(name)
            if names:
                break
        return names

    def _tunnel_interface_names(self) -> list[str]:
        result = self._ip(
            ["netns", "exec", TORRENT_NETNS, "ip", "-o", "link", "show", "up"]
        )
        names: list[str] = []
        for line in (result.stdout or "").splitlines():
            parts = line.split(":", 2)
            if len(parts) < 2:
                continue
            name = parts[1].strip().split("@", 1)[0]
            if name.startswith("wg") or name.startswith("tun"):
                names.append(name)
        return names

    def _wireguard_handshake_fresh(self, max_age_seconds: int = 180) -> bool:
        """True when wg in the main netns reports a recent peer handshake."""
        now_mono = time.monotonic()
        if (
            self._handshake_cache is not None
            and (now_mono - self._handshake_cache_at) < 2.0
        ):
            return self._handshake_cache
        if not shutil.which("wg"):
            self._handshake_cache = False
            self._handshake_cache_at = now_mono
            return False
        try:
            out = subprocess.run(
                ["wg", "show", "all", "latest-handshakes"],
                capture_output=True,
                text=True,
                timeout=10,  # a busy NAS can take seconds to spawn it; a timeout reads as "tunnel down"
            )
        except (OSError, subprocess.TimeoutExpired):
            self._handshake_cache = False
            self._handshake_cache_at = now_mono
            return False
        if out.returncode != 0:
            self._handshake_cache = False
            self._handshake_cache_at = now_mono
            return False
        now = time.time()
        fresh = False
        for line in (out.stdout or "").splitlines():
            parts = line.split()
            if len(parts) < 3:
                continue
            try:
                ts = int(parts[-1])
            except ValueError:
                continue
            if ts > 0 and (now - ts) <= max_age_seconds:
                fresh = True
                break
        self._handshake_cache = fresh
        self._handshake_cache_at = now_mono
        return fresh

    def _wait_for_wireguard_handshake(self, timeout_seconds: float = 25.0) -> bool:
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            if self._wireguard_handshake_fresh():
                return True
            time.sleep(1.0)
        return self._wireguard_handshake_fresh()

    def _tunnel_up(self) -> bool:
        """True when the tunnel data plane is usable for torrent apps."""
        if not self._is_linux():
            return False
        if self.settings.vpn_protocol == "wireguard":
            return (
                bool(self._main_tunnel_interface_names())
                and self._wireguard_handshake_fresh()
            )
        return (
            bool(self._main_tunnel_interface_names()) and self._openvpn_daemon_alive()
        )

    def tunnel_interface_name(self) -> str | None:
        """Primary WireGuard/tun device used for torrent isolation, if any."""
        names = self._main_tunnel_interface_names()
        return names[0] if names else None

    def _kernel_wireguard_available(self) -> bool:
        """True when this kernel can create a WireGuard interface.

        A missing module is not fatal: the caller falls back to wireguard-go,
        which is what DSM requires. Unraid and TrueNAS load the module here
        when the container is privileged.
        """
        if Path("/sys/module/wireguard").is_dir():
            return True
        modprobe = shutil.which("modprobe")
        if not modprobe:
            return False
        try:
            result = subprocess.run(
                [modprobe, "wireguard"],
                capture_output=True,
                text=True,
                timeout=15,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            logger.info("WireGuard kernel module is not available: %s", exc)
            return False
        if result.returncode != 0 or not Path("/sys/module/wireguard").is_dir():
            logger.info(
                "WireGuard kernel module is not available (%s).",
                (result.stderr or result.stdout or "modprobe failed").strip()[:160],
            )
            return False
        return True
