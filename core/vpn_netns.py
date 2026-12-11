"""The torrent network namespace used by OpenVPN isolation.

Namespace lifecycle, the veth bridge and its guards, the namespace kill
switch, resolv.conf, and local Web UI port forwarding.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from pathlib import Path

from core.iptables_backend import iptables_binary
from core.vpn_proxy import vpn_webui_proxy
from core.vpn_config import (
    TORRENT_NETNS,
    VPN_TUNNELED_APPS,
    _VETH_HOST,
    _VETH_NS,
    _NS_HOST_IP,
    _NS_PEER_IP,
    _DEFAULT_PORTS,
    _FALLBACK_DNS,
    _KS_CHAIN,
)

logger = logging.getLogger("core.vpn")


class VpnNetnsMixin:
    """Torrent network namespace setup and teardown for VpnManager."""

    def _wireguard_down_netns(self, conf: Path | None = None) -> None:
        target = conf if conf and conf.is_file() else self.config_path
        if not shutil.which("wg-quick") or not target.is_file():
            return
        if self._is_linux() and self._netns_exists() and shutil.which("ip"):
            subprocess.run(
                ["ip", "netns", "exec", TORRENT_NETNS, "wg-quick", "down", str(target)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self._ip(["netns", "exec", TORRENT_NETNS, "ip", "link", "delete", "wg0"])

    def _ensure_netns(self) -> str | None:
        if shutil.which("ip") is None:
            return "iproute2 (`ip`) is required for VPN isolation."
        self._drop_stale_netns()
        if not self._netns_exists():
            Path("/var/run/netns").mkdir(parents=True, exist_ok=True)
            result = self._ip(["netns", "add", TORRENT_NETNS])
            if result.returncode != 0 and "File exists" not in (result.stderr or ""):
                return result.stderr.strip() or "Failed to create network namespace."
        self._ip(["link", "add", _VETH_HOST, "type", "veth", "peer", "name", _VETH_NS])
        self._ip(["link", "set", _VETH_NS, "netns", TORRENT_NETNS])
        self._ip(["addr", "add", f"{_NS_HOST_IP}/24", "dev", _VETH_HOST])
        self._ip(["link", "set", _VETH_HOST, "up"])
        self._ip(
            [
                "netns",
                "exec",
                TORRENT_NETNS,
                "ip",
                "addr",
                "add",
                f"{_NS_PEER_IP}/24",
                "dev",
                _VETH_NS,
            ]
        )
        self._ip(["netns", "exec", TORRENT_NETNS, "ip", "link", "set", _VETH_NS, "up"])
        self._ip(["netns", "exec", TORRENT_NETNS, "ip", "link", "set", "lo", "up"])
        subprocess.run(
            ["sysctl", "-w", "net.ipv4.ip_forward=1"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        self._write_netns_resolv()
        # Kill switch + bridge routes are applied after the tunnel is up.
        return None

    def _ns_iptables(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        iptables = iptables_binary("iptables")
        ip = shutil.which("ip")
        if iptables is None or ip is None:
            return subprocess.CompletedProcess(args, 1, "", "iptables not found")
        try:
            return subprocess.run(
                [ip, "netns", "exec", TORRENT_NETNS, iptables, *args],
                capture_output=True,
                text=True,
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return subprocess.CompletedProcess(args, 1, "", str(exc))

    def _dns_for_netns(self) -> list[str]:
        """Nameservers for amm-torrent (always reachable via the tunnel default)."""
        servers: list[str] = []
        seen: set[str] = set()
        for host in self._profile_dns_servers() + list(_FALLBACK_DNS):
            if host in seen or host.startswith("127."):
                continue
            seen.add(host)
            servers.append(host)
        return servers or list(_FALLBACK_DNS)

    def _apply_torrent_bridge_default_route(self) -> None:
        """amm-torrent reaches the internet only via the host veth → wg0 policy route."""
        result = self._ip(
            [
                "netns",
                "exec",
                TORRENT_NETNS,
                "ip",
                "-4",
                "route",
                "replace",
                "default",
                "via",
                _NS_HOST_IP,
                "dev",
                _VETH_NS,
            ]
        )
        if result.returncode != 0:
            logger.warning(
                "Could not set torrent default via bridge: %s",
                (result.stderr or "")[:200],
            )

    def _apply_bridge_forward_guard(self) -> None:
        """Forward torrent traffic only onto wg/tun; drop clear-net leaks from the veth."""
        established = [
            "FORWARD",
            "-i",
            _VETH_HOST,
            "-m",
            "conntrack",
            "--ctstate",
            "ESTABLISHED,RELATED",
            "-j",
            "ACCEPT",
        ]
        if self._host_iptables(["-C", *established]).returncode != 0:
            self._host_iptables(["-I", "FORWARD", "1", *established[1:]])
        for out_dev in ("wg+", "tun+"):
            accept = ["FORWARD", "-i", _VETH_HOST, "-o", out_dev, "-j", "ACCEPT"]
            if self._host_iptables(["-C", *accept]).returncode != 0:
                self._host_iptables(["-I", "FORWARD", "1", *accept[1:]])
            back = [
                "FORWARD",
                "-i",
                out_dev,
                "-o",
                _VETH_HOST,
                "-m",
                "conntrack",
                "--ctstate",
                "ESTABLISHED,RELATED",
                "-j",
                "ACCEPT",
            ]
            if self._host_iptables(["-C", *back]).returncode != 0:
                self._host_iptables(["-I", "FORWARD", "1", *back[1:]])
        drop = ["FORWARD", "-i", _VETH_HOST, "-j", "DROP"]
        if self._host_iptables(["-C", *drop]).returncode != 0:
            self._host_iptables(["-A", *drop])

    def _apply_host_veth_guard(self) -> None:
        """Compatibility wrapper: WireGuard uses bridge forward guard after wg is up."""
        if (
            self.settings.vpn_protocol == "wireguard"
            and self._main_tunnel_interface_names()
        ):
            self._apply_bridge_forward_guard()
            return
        # OpenVPN / legacy underlay path for handshake endpoints.
        dests = self._bootstrap_ips()
        established = [
            "FORWARD",
            "-i",
            _VETH_HOST,
            "-m",
            "conntrack",
            "--ctstate",
            "ESTABLISHED,RELATED",
            "-j",
            "ACCEPT",
        ]
        if self._host_iptables(["-C", *established]).returncode != 0:
            self._host_iptables(["-I", "FORWARD", "1", *established[1:]])
        for dest in dests:
            accept = ["FORWARD", "-i", _VETH_HOST, "-d", dest, "-j", "ACCEPT"]
            if self._host_iptables(["-C", *accept]).returncode != 0:
                self._host_iptables(
                    ["-I", "FORWARD", "1", "-i", _VETH_HOST, "-d", dest, "-j", "ACCEPT"]
                )
            nat = [
                "-t",
                "nat",
                "-C",
                "POSTROUTING",
                "-s",
                f"{_NS_PEER_IP}/32",
                "-d",
                dest,
                "-j",
                "MASQUERADE",
            ]
            if self._host_iptables(nat).returncode != 0:
                result = self._host_iptables(
                    [
                        "-t",
                        "nat",
                        "-A",
                        "POSTROUTING",
                        "-s",
                        f"{_NS_PEER_IP}/32",
                        "-d",
                        dest,
                        "-j",
                        "MASQUERADE",
                    ]
                )
                if result.returncode != 0:
                    logger.warning(
                        "VPN underlay MASQUERADE for %s failed: %s",
                        dest,
                        (result.stderr or "")[:200],
                    )
            self._ip(
                [
                    "netns",
                    "exec",
                    TORRENT_NETNS,
                    "ip",
                    "route",
                    "replace",
                    dest,
                    "via",
                    _NS_HOST_IP,
                ]
            )
        self._purge_stale_dns_underlay()
        drop = ["FORWARD", "-i", _VETH_HOST, "-j", "DROP"]
        if self._host_iptables(["-C", *drop]).returncode != 0:
            self._host_iptables(["-A", *drop])

    def _apply_netns_kill_switch(self) -> None:
        """Drop any non-bridge WAN from tunneled apps."""
        if iptables_binary("iptables") is None:
            logger.warning(
                "iptables not found; cannot install the torrent VPN kill switch."
            )
            return
        self._ns_iptables(["-N", _KS_CHAIN])
        self._ns_iptables(["-F", _KS_CHAIN])
        rules = [
            [
                "-A",
                _KS_CHAIN,
                "-m",
                "conntrack",
                "--ctstate",
                "ESTABLISHED,RELATED",
                "-j",
                "RETURN",
            ],
            [
                "-A",
                _KS_CHAIN,
                "-m",
                "state",
                "--state",
                "ESTABLISHED,RELATED",
                "-j",
                "RETURN",
            ],
            ["-A", _KS_CHAIN, "-o", "lo", "-j", "RETURN"],
            # Bridge to main netns (WebUI peers, Sonarr/Radarr, and policy-routed WAN).
            ["-A", _KS_CHAIN, "-d", "10.200.200.0/24", "-j", "RETURN"],
            ["-A", _KS_CHAIN, "-o", _VETH_NS, "-j", "RETURN"],
            # Legacy OpenVPN path may still have tun/wg inside the netns.
            ["-A", _KS_CHAIN, "-o", "wg+", "-j", "RETURN"],
            ["-A", _KS_CHAIN, "-o", "tun+", "-j", "RETURN"],
            ["-A", _KS_CHAIN, "-j", "DROP"],
        ]
        for spec in rules:
            result = self._ns_iptables(spec)
            if result.returncode != 0 and ("conntrack" in spec or "state" in spec):
                logger.debug(
                    "Kill switch reply rule skipped: %s", (result.stderr or "")[:180]
                )
        if self._ns_iptables(["-C", "OUTPUT", "-j", _KS_CHAIN]).returncode != 0:
            self._ns_iptables(["-I", "OUTPUT", "1", "-j", _KS_CHAIN])
        self._ns_iptables(["-P", "FORWARD", "DROP"])

    def _write_netns_resolv(self, servers: list[str] | None = None) -> None:
        """Docker's 127.0.0.11 resolver is not reachable from amm-torrent."""
        if not servers:
            servers = list(_FALLBACK_DNS)
        path = Path(f"/etc/netns/{TORRENT_NETNS}/resolv.conf")
        content = "".join(f"nameserver {item}\n" for item in servers)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.is_file():
                try:
                    if path.read_text(encoding="utf-8") == content:
                        return
                except OSError:
                    pass
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(content, encoding="utf-8")
            os.replace(tmp, path)
        except OSError as exc:
            logger.warning("Could not write %s: %s", path, exc)

    def _webui_ports(self) -> dict[str, int]:
        ports = dict(_DEFAULT_PORTS)
        try:
            from applications.catalog import ApplicationCatalog

            catalog = ApplicationCatalog(app_settings=self.settings)
            for name in VPN_TUNNELED_APPS:
                if catalog.has(name):
                    ports[name] = catalog.get(name).port
        except Exception:
            logger.debug("Using default VPN WebUI ports", exc_info=True)
        return ports

    def _teardown_netns(self) -> None:
        for dest in self._bootstrap_ips():
            self._host_iptables(
                ["-D", "FORWARD", "-i", _VETH_HOST, "-d", dest, "-j", "ACCEPT"]
            )
            self._host_iptables(
                [
                    "-t",
                    "nat",
                    "-D",
                    "POSTROUTING",
                    "-s",
                    f"{_NS_PEER_IP}/32",
                    "-d",
                    dest,
                    "-j",
                    "MASQUERADE",
                ]
            )
        self._host_iptables(["-D", "FORWARD", "-i", _VETH_HOST, "-j", "DROP"])
        self._ip(["link", "delete", _VETH_HOST])
        if self._netns_bind_path().exists():
            self._ip(["netns", "delete", TORRENT_NETNS])
            self._unlink_netns_bind()

    def _forward_local_ports(self) -> None:
        """Publish netns WebUIs on the main netns so Docker port maps work.

        Prefer a userspace TCP proxy (reliable with Synology/Docker userland
        proxies). Keep a light FORWARD accept so the proxy can reach the veth peer.
        """
        ports = self._webui_ports()
        ready = vpn_webui_proxy.ensure(ports.values(), dest_host=_NS_PEER_IP)
        if ready:
            logger.info(
                "VPN WebUI proxies ready on ports %s", ", ".join(str(p) for p in ready)
            )
        else:
            logger.warning(
                "VPN WebUI proxies failed to bind; falling back to iptables DNAT."
            )
            self._forward_local_ports_dnat(ports)

        subprocess.run(
            ["sysctl", "-w", "net.ipv4.ip_forward=1"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        inbound = [
            "FORWARD",
            "-o",
            _VETH_HOST,
            "-d",
            _NS_PEER_IP,
            "-p",
            "tcp",
            "-j",
            "ACCEPT",
        ]
        if self._host_iptables(["-C", *inbound]).returncode != 0:
            result = self._host_iptables(["-I", "FORWARD", "1", *inbound[1:]])
            if result.returncode != 0:
                logger.warning(
                    "VPN WebUI forward rule failed: %s", (result.stderr or "")[:200]
                )
        established = [
            "FORWARD",
            "-i",
            _VETH_HOST,
            "-m",
            "conntrack",
            "--ctstate",
            "ESTABLISHED,RELATED",
            "-j",
            "ACCEPT",
        ]
        if self._host_iptables(["-C", *established]).returncode != 0:
            self._host_iptables(["-I", "FORWARD", "1", *established[1:]])

    def _forward_local_ports_dnat(self, ports: dict[str, int]) -> None:
        iptables = iptables_binary("iptables")
        if not iptables:
            logger.warning("iptables not found; VPN WebUIs may be unreachable.")
            return
        subprocess.run(
            ["sysctl", "-w", "net.ipv4.conf.all.route_localnet=1"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        for port in ports.values():
            dest = f"{_NS_PEER_IP}:{port}"
            dnat = [
                "-p",
                "tcp",
                "--dport",
                str(port),
                "-j",
                "DNAT",
                "--to-destination",
                dest,
            ]
            self._ensure_nat_insert("PREROUTING", dnat)
            self._ensure_nat_insert("OUTPUT", ["-d", "127.0.0.1", *dnat])
            self._ensure_nat_insert("OUTPUT", ["-o", "lo", *dnat])
        masq = ["-d", f"{_NS_PEER_IP}/32", "-p", "tcp", "-j", "MASQUERADE"]
        self._ensure_nat_insert("POSTROUTING", masq)

    def _ensure_nat(self, chain: str, spec: list[str]) -> None:
        check = ["-t", "nat", "-C", chain, *spec]
        if self._host_iptables(check).returncode == 0:
            return
        result = self._host_iptables(["-t", "nat", "-A", chain, *spec])
        if result.returncode != 0:
            logger.warning(
                "VPN WebUI NAT %s %s failed: %s",
                chain,
                " ".join(spec),
                (result.stderr or "")[:200],
            )

    def _ensure_nat_insert(self, chain: str, spec: list[str]) -> None:
        check = ["-t", "nat", "-C", chain, *spec]
        if self._host_iptables(check).returncode == 0:
            return
        result = self._host_iptables(["-t", "nat", "-I", chain, "1", *spec])
        if result.returncode != 0:
            logger.warning(
                "VPN WebUI NAT %s %s failed: %s",
                chain,
                " ".join(spec),
                (result.stderr or "")[:200],
            )

    def _netns_bind_path(self) -> Path:
        return Path(f"/var/run/netns/{TORRENT_NETNS}")

    def _netns_exists(self) -> bool:
        if not self._netns_bind_path().exists():
            return False
        result = self._ip(["netns", "exec", TORRENT_NETNS, "true"])
        return result.returncode == 0

    def _unlink_netns_bind(self) -> None:
        path = self._netns_bind_path()
        if not path.exists():
            return
        subprocess.run(["umount", str(path)], capture_output=True, text=True, timeout=5)
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("Could not remove stale netns bind %s: %s", path, exc)

    def _drop_stale_netns(self) -> None:
        if not self._netns_bind_path().exists():
            return
        if self._netns_exists():
            return
        logger.warning("Dropping stale torrent netns %s", TORRENT_NETNS)
        self._ip(["netns", "delete", TORRENT_NETNS])
        self._unlink_netns_bind()
