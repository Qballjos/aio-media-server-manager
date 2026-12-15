"""WireGuard routing in the main network namespace.

UID policy routing, the per-uid kill switch and DNS redirect, underlay
(endpoint) routes. Low-level `ip` / iptables helpers live
here too.
"""

from __future__ import annotations

import logging
import ipaddress
import os
import shutil
import subprocess
import time
from pathlib import Path

from core.iptables_backend import iptables_binary
from core.vpn_dns import LISTEN_HOST as _VPN_DNS_CACHE
from core.vpn_config import (
    TORRENT_NETNS,
    VPN_APP_UID,
    _VETH_HOST,
    _NS_PEER_IP,
    _FALLBACK_DNS,
    _UID_KS_CHAIN,
    _UID_DNS_CHAIN,
    _VPN_UID_DNS,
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
    parse_vpn_dns_servers,
    _is_dns_address,
    parse_vpn_underlay_hosts,
    parse_wireguard_endpoint,
    rewrite_wireguard_endpoints,
    ensure_wireguard_table_off,
    sanitize_wireguard_runtime,
    ensure_wireguard_persistent_keepalive,
    parse_wireguard_tunnel_address,
)

logger = logging.getLogger("core.vpn")


_KILL_SWITCH_CHECK_ATTEMPTS = 3
_KILL_SWITCH_CHECK_DELAY = 1.0


class VpnRoutingMixin:
    """Main-namespace routing and kill switch for VpnManager."""

    def _apply_uid_wireguard_routing(self) -> str | None:
        ifaces = self._main_tunnel_interface_names()
        if not ifaces:
            return "The VPN came up but no tunnel interface was found."
        wg = ifaces[0]
        # Install the blackhole before the tunnel route. iptables owner match is
        # missing on DSM, so this route is what stops uid 910 from using the house
        # default when wg0 disappears. A rejected blackhole is logged once; the
        # tunnel still comes up and the iptables reject covers kernels that have it.
        hole = self._ip(
            [
                "route",
                "replace",
                "blackhole",
                "default",
                "metric",
                str(_VPN_BLACKHOLE_METRIC),
                "table",
                str(_VPN_TABLE),
            ]
        )
        if hole.returncode != 0:
            self._warn_once(
                "uid-blackhole",
                "VPN uid %s has no routing blackhole (%s). "
                "Clear-net fallback stays possible where iptables owner match is missing.",
                VPN_APP_UID,
                (hole.stderr or "")[:160],
            )
        else:
            self._log_once(
                "uid-blackhole",
                "VPN uid %s drops clear-net traffic when the tunnel route is gone",
                VPN_APP_UID,
            )
        # Pin the tunnel address as the source. Without it, wireguard-go on DSM
        # sends uid 910 packets (DNS included) with the container's bridge address.
        # The VPN peer drops those, so lookups time out and FlareSolverr exits.
        src = self._tunnel_ipv4(wg)
        plain = [
            "route",
            "replace",
            "default",
            "dev",
            wg,
            "metric",
            str(_VPN_ROUTE_METRIC),
            "table",
            str(_VPN_TABLE),
        ]
        pinned = False
        result = None
        if src:
            result = self._ip(
                [
                    "route",
                    "replace",
                    "default",
                    "dev",
                    wg,
                    "src",
                    src,
                    "metric",
                    str(_VPN_ROUTE_METRIC),
                    "table",
                    str(_VPN_TABLE),
                ]
            )
            pinned = result.returncode == 0
        if not pinned:
            result = self._ip(plain)
        if result is None or result.returncode != 0:
            detail = "" if result is None else (result.stderr or "")
            return f"Could not install the VPN default route: {detail[:180]}"
        if pinned:
            self._log_once(
                "uid-src", "VPN uid %s egress uses tunnel address %s", VPN_APP_UID, src
            )
        # Localhost / link-local always from main table for the VPN UID.
        self._ip(
            [
                "rule",
                "add",
                "uidrange",
                f"{VPN_APP_UID}-{VPN_APP_UID}",
                "lookup",
                "main",
                "suppress_prefixlength",
                "0",
                "priority",
                str(_VPN_UID_RULE_PRIORITY - 1),
            ]
        )
        rule = self._ip(
            [
                "rule",
                "add",
                "uidrange",
                f"{VPN_APP_UID}-{VPN_APP_UID}",
                "lookup",
                str(_VPN_TABLE),
                "priority",
                str(_VPN_UID_RULE_PRIORITY),
            ]
        )
        if rule.returncode != 0 and "File exists" not in (rule.stderr or ""):
            # suppress_prefixlength may be unsupported; fall back to a single rule.
            self._ip(
                [
                    "rule",
                    "del",
                    "uidrange",
                    f"{VPN_APP_UID}-{VPN_APP_UID}",
                    "lookup",
                    "main",
                    "suppress_prefixlength",
                    "0",
                    "priority",
                    str(_VPN_UID_RULE_PRIORITY - 1),
                ]
            )
            rule = self._ip(
                [
                    "rule",
                    "add",
                    "uidrange",
                    f"{VPN_APP_UID}-{VPN_APP_UID}",
                    "lookup",
                    str(_VPN_TABLE),
                    "priority",
                    str(_VPN_UID_RULE_PRIORITY),
                ]
            )
            if rule.returncode != 0 and "File exists" not in (rule.stderr or ""):
                return (
                    f"Could not install UID routing rule: {(rule.stderr or '')[:180]}"
                )
        # Ensure VPN UID can still reach loopback services (Arr on 127.0.0.1).
        self._ip(
            ["route", "replace", "127.0.0.0/8", "dev", "lo", "table", str(_VPN_TABLE)]
        )
        # IPv4 policy routing does not cover IPv6 — blackhole IPv6 for the VPN UID
        # so Happy Eyeballs / DHT cannot leak the house address.
        self._apply_uid_ipv6_blackhole()
        self._apply_uid_reply_routing()
        self._apply_uid_output_kill_switch(wg)
        self._apply_uid_dns_redirect()
        if not self._uid_kill_switch_in_place():
            logger.error(
                "VPN kill switch unavailable: no table-%s blackhole and no owner-match rule. "
                "Tunneled apps will not start.",
                _VPN_TABLE,
            )
        return None

    def _house_interface(self) -> str | None:
        """Interface of the main table's default route: where Docker and the LAN come in."""
        result = self._ip(["-4", "route", "show", "default"])
        for line in (result.stdout or "").splitlines():
            parts = line.split()
            if "dev" in parts:
                return parts[parts.index("dev") + 1]
        return None

    def _apply_uid_reply_routing(self) -> None:
        """Answer house-side connections the way they came in.

        The UID rules send everything the VPN UID emits through the tunnel, which
        also swallows replies to the published WebUI ports of qBittorrent and
        Prowlarr (Docker Desktop's gateway and LAN clients behind DNAT are not
        directly connected networks). Mark connections that arrive on the house
        interface and route their replies via main; connections the apps open
        themselves are never marked and stay on the tunnel.
        """
        iface = self._house_interface()
        if not iface:
            return
        # Only the WebUI ports: a marked connection bypasses the kill switch, so a
        # forwarded torrent/peer port must never be answered from the house address.
        mark_new = self._uid_reply_mark_rule(iface)
        self._uid_reply_mark_applied = mark_new
        restore = [
            "OUTPUT",
            "-m",
            "conntrack",
            "--ctstate",
            "ESTABLISHED,RELATED",
            "-j",
            "CONNMARK",
            "--restore-mark",
        ]
        for helper in (self._host_iptables, self._host_ip6tables):
            for rule in (mark_new, restore):
                if helper(["-t", "mangle", "-C", *rule]).returncode != 0:
                    helper(["-t", "mangle", "-A", *rule])
        for family in ((), ("-6",)):
            self._ip(
                [
                    *family,
                    "rule",
                    "add",
                    "fwmark",
                    _UID_REPLY_MARK,
                    "lookup",
                    "main",
                    "priority",
                    str(_UID_REPLY_RULE_PRIORITY),
                ]
            )

    def _uid_reply_mark_rule(self, iface: str) -> list[str]:
        ports = ",".join(
            str(port) for port in sorted(set(self._webui_ports().values()))
        )
        return [
            "PREROUTING",
            "-i",
            iface,
            "-p",
            "tcp",
            "-m",
            "multiport",
            "--dports",
            ports,
            "-m",
            "conntrack",
            "--ctstate",
            "NEW",
            "-j",
            "CONNMARK",
            "--set-mark",
            _UID_REPLY_MARK,
        ]

    def _clear_uid_reply_routing(self) -> None:
        iface = self._house_interface()
        for family in ((), ("-6",)):
            self._ip(
                [
                    *family,
                    "rule",
                    "del",
                    "fwmark",
                    _UID_REPLY_MARK,
                    "lookup",
                    "main",
                    "priority",
                    str(_UID_REPLY_RULE_PRIORITY),
                ]
            )
        if not iface:
            return
        # The unfiltered rule is what older builds installed.
        legacy = [
            "PREROUTING",
            "-i",
            iface,
            "-m",
            "conntrack",
            "--ctstate",
            "NEW",
            "-j",
            "CONNMARK",
            "--set-mark",
            _UID_REPLY_MARK,
        ]
        mark_rules = [legacy, self._uid_reply_mark_rule(iface)]
        applied = getattr(self, "_uid_reply_mark_applied", None)
        if applied and applied not in mark_rules:
            mark_rules.append(applied)
        self._uid_reply_mark_applied = None
        for helper in (self._host_iptables, self._host_ip6tables):
            for rule in mark_rules:
                helper(["-t", "mangle", "-D", *rule])
            helper(
                [
                    "-t",
                    "mangle",
                    "-D",
                    "OUTPUT",
                    "-m",
                    "conntrack",
                    "--ctstate",
                    "ESTABLISHED,RELATED",
                    "-j",
                    "CONNMARK",
                    "--restore-mark",
                ]
            )

    def _apply_uid_ipv6_blackhole(self) -> None:
        """Block all IPv6 from the VPN UID (IPv4 tunnel only)."""
        self._ip(
            [
                "-6",
                "rule",
                "del",
                "uidrange",
                f"{VPN_APP_UID}-{VPN_APP_UID}",
                "blackhole",
                "priority",
                str(_VPN_UID_V6_BLACKHOLE_PRIORITY),
            ]
        )
        result = self._ip(
            [
                "-6",
                "rule",
                "add",
                "uidrange",
                f"{VPN_APP_UID}-{VPN_APP_UID}",
                "blackhole",
                "priority",
                str(_VPN_UID_V6_BLACKHOLE_PRIORITY),
            ]
        )
        if result.returncode == 0 or "File exists" in (result.stderr or ""):
            return
        # Fallback: blackhole default in table 200 + uid lookup.
        self._ip(
            ["-6", "route", "replace", "blackhole", "default", "table", str(_VPN_TABLE)]
        )
        fallback = self._ip(
            [
                "-6",
                "rule",
                "add",
                "uidrange",
                f"{VPN_APP_UID}-{VPN_APP_UID}",
                "lookup",
                str(_VPN_TABLE),
                "priority",
                str(_VPN_UID_RULE_PRIORITY),
            ]
        )
        if fallback.returncode != 0 and "File exists" not in (fallback.stderr or ""):
            logger.warning(
                "Could not install IPv6 blackhole for VPN uid %s: %s",
                VPN_APP_UID,
                (result.stderr or fallback.stderr or "")[:180],
            )

    def _apply_uid_output_kill_switch(self, wg_iface: str) -> None:
        """Reject clear-net OUTPUT from the VPN UID (defense in depth beyond policy routing)."""
        endpoints = []
        try:
            raw = (
                self._active_wg_conf.read_text(encoding="utf-8")
                if self._active_wg_conf
                else ""
            )
        except OSError:
            raw = ""
        for line in raw.splitlines():
            endpoint = parse_wireguard_endpoint(line)
            if endpoint:
                host, port = endpoint
                try:
                    endpoints.append((str(ipaddress.IPv4Address(host)), str(port)))
                except ValueError:
                    continue
        for family, helper in ((4, self._host_iptables), (6, self._host_ip6tables)):
            helper(["-N", _UID_KS_CHAIN])
            helper(["-F", _UID_KS_CHAIN])
            helper(["-A", _UID_KS_CHAIN, "-o", "lo", "-j", "RETURN"])
            helper(["-A", _UID_KS_CHAIN, "-o", "wg+", "-j", "RETURN"])
            helper(["-A", _UID_KS_CHAIN, "-o", "tun+", "-j", "RETURN"])
            if wg_iface and wg_iface not in {"wg+", "tun+"}:
                helper(["-A", _UID_KS_CHAIN, "-o", wg_iface, "-j", "RETURN"])
            # Answers to published WebUI ports (Docker, LAN clients) go back out
            # the house interface; the apps' own connections never carry the mark.
            helper(
                [
                    "-A",
                    _UID_KS_CHAIN,
                    "-m",
                    "connmark",
                    "--mark",
                    _UID_REPLY_MARK,
                    "-j",
                    "RETURN",
                ]
            )
            # Kernel WireGuard's outer UDP packets retain the inner socket's UID.
            if family == 4:
                for host, port in endpoints:
                    result = helper(
                        [
                            "-A",
                            _UID_KS_CHAIN,
                            "-p",
                            "udp",
                            "-d",
                            host,
                            "--dport",
                            port,
                            "-j",
                            "RETURN",
                        ]
                    )
                    if result.returncode != 0:
                        self._warn_once(
                            "uid-ks-endpoint",
                            "Could not allow WireGuard endpoint through UID kill switch: %s",
                            (result.stderr or "")[:160],
                        )
            reject = helper(
                [
                    "-A",
                    _UID_KS_CHAIN,
                    "-j",
                    "REJECT",
                    "--reject-with",
                    "icmp-net-unreachable",
                ]
            )
            if reject.returncode != 0:
                # ip6tables may want icmp6-adm-prohibited
                helper(["-A", _UID_KS_CHAIN, "-j", "REJECT"])
            jump = [
                "OUTPUT",
                "-m",
                "owner",
                "--uid-owner",
                str(VPN_APP_UID),
                "-j",
                _UID_KS_CHAIN,
            ]
            if helper(["-C", *jump]).returncode != 0:
                result = helper(["-I", "OUTPUT", "1", *jump[1:]])
                if result.returncode != 0:
                    self._warn_once(
                        "uid-ks",
                        "VPN UID OUTPUT kill switch unavailable (%s). "
                        "Install iptables owner match (xt_owner) for leak protection.",
                        (result.stderr or "")[:160],
                    )

    def _uid_kill_switch_in_place(self) -> bool:
        """True when the table-200 blackhole or the owner-match OUTPUT jump is installed.

        ``ip`` can time out or fail while a small NAS is swapping, so a miss is
        retried before it counts; one stalled call must not block tunneled apps.
        """
        for attempt in range(_KILL_SWITCH_CHECK_ATTEMPTS):
            if attempt:
                time.sleep(_KILL_SWITCH_CHECK_DELAY)
            if self._uid_kill_switch_present():
                return True
        return False

    def _uid_kill_switch_present(self) -> bool:
        routes = self._ip(["route", "show", "table", str(_VPN_TABLE)])
        if routes.returncode == 0:
            for line in (routes.stdout or "").splitlines():
                parts = line.split()
                if parts[:2] in (["blackhole", "default"], ["blackhole", "0.0.0.0/0"]):
                    return True
        jump = [
            "OUTPUT",
            "-m",
            "owner",
            "--uid-owner",
            str(VPN_APP_UID),
            "-j",
            _UID_KS_CHAIN,
        ]
        return self._host_iptables(["-C", *jump]).returncode == 0

    def _clear_uid_output_kill_switch(self) -> None:
        jump = [
            "OUTPUT",
            "-m",
            "owner",
            "--uid-owner",
            str(VPN_APP_UID),
            "-j",
            _UID_KS_CHAIN,
        ]
        for helper in (self._host_iptables, self._host_ip6tables):
            helper(["-D", *jump])
            helper(["-F", _UID_KS_CHAIN])
            helper(["-X", _UID_KS_CHAIN])

    def _apply_uid_dns_redirect(self) -> None:
        """Fallback when a tunneled app still queries the container resolver.

        The primary path is a private resolv.conf (see ``_wrap_tunneled_resolv``).
        This DNAT covers the same uid if that mount is unavailable and the
        kernel has the owner match. A missing nat table or owner match logs a
        warning and leaves the tunnel up.
        """
        helper = self._host_iptables
        helper(["-t", "nat", "-N", _UID_DNS_CHAIN])
        helper(["-t", "nat", "-F", _UID_DNS_CHAIN])
        helper(
            [
                "-t",
                "nat",
                "-A",
                _UID_DNS_CHAIN,
                "-d",
                f"{_VPN_DNS_CACHE}/32",
                "-j",
                "RETURN",
            ]
        )
        for proto in ("udp", "tcp"):
            for destination in _LOCAL_DNS_DESTINATIONS:
                result = helper(
                    [
                        "-t",
                        "nat",
                        "-A",
                        _UID_DNS_CHAIN,
                        "-d",
                        destination,
                        "-p",
                        proto,
                        "--dport",
                        "53",
                        "-j",
                        "DNAT",
                        "--to-destination",
                        f"{_VPN_UID_DNS}:53",
                    ]
                )
                if result.returncode != 0:
                    self._warn_once(
                        "uid-dns",
                        "Could not redirect VPN uid DNS to %s: %s",
                        _VPN_UID_DNS,
                        (result.stderr or "")[:160],
                    )
                    return
        jump = [
            "OUTPUT",
            "-m",
            "owner",
            "--uid-owner",
            str(VPN_APP_UID),
            "-j",
            _UID_DNS_CHAIN,
        ]
        if helper(["-t", "nat", "-C", *jump]).returncode != 0:
            result = helper(["-t", "nat", "-I", "OUTPUT", "1", *jump[1:]])
            if result.returncode != 0:
                self._warn_once(
                    "uid-dns-jump",
                    "VPN uid DNS redirect unavailable (%s). "
                    "Prowlarr keeps using the container resolver.",
                    (result.stderr or "")[:160],
                )
                return
            logger.info(
                "VPN uid %s DNS redirected to %s; other apps keep the container resolver.",
                VPN_APP_UID,
                _VPN_UID_DNS,
            )

    def _clear_uid_dns_redirect(self) -> None:
        helper = self._host_iptables
        jump = [
            "OUTPUT",
            "-m",
            "owner",
            "--uid-owner",
            str(VPN_APP_UID),
            "-j",
            _UID_DNS_CHAIN,
        ]
        helper(["-t", "nat", "-D", *jump])
        helper(["-t", "nat", "-F", _UID_DNS_CHAIN])
        helper(["-t", "nat", "-X", _UID_DNS_CHAIN])

    def _clear_uid_wireguard_routing(self) -> None:
        self._clear_uid_dns_redirect()
        self._clear_uid_output_kill_switch()
        self._clear_uid_reply_routing()
        self._ip(
            [
                "rule",
                "del",
                "uidrange",
                f"{VPN_APP_UID}-{VPN_APP_UID}",
                "lookup",
                str(_VPN_TABLE),
                "priority",
                str(_VPN_UID_RULE_PRIORITY),
            ]
        )
        self._ip(
            [
                "rule",
                "del",
                "uidrange",
                f"{VPN_APP_UID}-{VPN_APP_UID}",
                "lookup",
                "main",
                "suppress_prefixlength",
                "0",
                "priority",
                str(_VPN_UID_RULE_PRIORITY - 1),
            ]
        )
        self._ip(
            [
                "-6",
                "rule",
                "del",
                "uidrange",
                f"{VPN_APP_UID}-{VPN_APP_UID}",
                "blackhole",
                "priority",
                str(_VPN_UID_V6_BLACKHOLE_PRIORITY),
            ]
        )
        self._ip(
            [
                "-6",
                "rule",
                "del",
                "uidrange",
                f"{VPN_APP_UID}-{VPN_APP_UID}",
                "lookup",
                str(_VPN_TABLE),
                "priority",
                str(_VPN_UID_RULE_PRIORITY),
            ]
        )
        self._ip(["route", "flush", "table", str(_VPN_TABLE)])
        self._ip(["-6", "route", "flush", "table", str(_VPN_TABLE)])

    def _wireguard_down_main(self, conf: Path | None = None) -> None:
        target = conf if conf and conf.is_file() else self.config_path
        if not shutil.which("wg-quick") or not target.is_file():
            return
        subprocess.run(
            ["wg-quick", "down", str(target)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self._ip(["link", "delete", "wg0"])

    def _host_iptables(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        iptables = iptables_binary("iptables")
        if iptables is None:
            return subprocess.CompletedProcess(args, 1, "", "iptables not found")
        try:
            return subprocess.run(
                [iptables, *args], capture_output=True, text=True, timeout=5
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return subprocess.CompletedProcess(args, 1, "", str(exc))

    def _host_ip6tables(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        ip6tables = iptables_binary("ip6tables")
        if ip6tables is None:
            return subprocess.CompletedProcess(args, 1, "", "ip6tables not found")
        try:
            return subprocess.run(
                [ip6tables, *args], capture_output=True, text=True, timeout=5
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return subprocess.CompletedProcess(args, 1, "", str(exc))

    def _underlay_ips(self) -> list[str]:
        if self._cached_underlay_ips is not None:
            return list(self._cached_underlay_ips)
        return self._resolve_underlay_ips()

    def _resolve_underlay_ips(self) -> list[str]:
        import socket

        hosts: list[str] = []
        try:
            if self.config_path.is_file():
                hosts = parse_vpn_underlay_hosts(
                    self.config_path.read_text(encoding="utf-8", errors="replace")
                )
        except OSError:
            hosts = []
        ips: list[str] = []
        seen: set[str] = set()
        for host in hosts:
            resolved: list[str] = []
            if _is_dns_address(host) and ":" not in host:
                resolved = [host]
            else:
                try:
                    infos = socket.getaddrinfo(host, None, socket.AF_INET)
                    resolved = [item[4][0] for item in infos]
                except OSError:
                    resolved = []
            for ip in resolved:
                if ip not in seen:
                    seen.add(ip)
                    ips.append(ip)
        return ips

    def _endpoint_hosts(self) -> list[str]:
        try:
            if self.config_path.is_file():
                return parse_vpn_underlay_hosts(
                    self.config_path.read_text(encoding="utf-8", errors="replace")
                )
        except OSError:
            return []
        return []

    def _endpoint_ip_map(self) -> dict[str, str]:
        mapping: dict[str, str] = {}
        ips = self._underlay_ips()
        hosts = self._endpoint_hosts()
        if len(hosts) == 1 and ips:
            mapping[hosts[0]] = ips[0]
            mapping[hosts[0].lower()] = ips[0]
            return mapping
        import socket

        for host in hosts:
            if _is_dns_address(host) and ":" not in host:
                mapping[host] = host
                continue
            try:
                infos = socket.getaddrinfo(host, None, socket.AF_INET)
                ip = infos[0][4][0] if infos else ""
            except OSError:
                ip = ""
            if ip:
                mapping[host] = ip
                mapping[host.lower()] = ip
        return mapping

    def _profile_dns_servers(self) -> list[str]:
        try:
            if self.config_path.is_file():
                return parse_vpn_dns_servers(
                    self.config_path.read_text(encoding="utf-8", errors="replace")
                )
        except OSError:
            return []
        return []

    def _bootstrap_ips(self) -> list[str]:
        """Handshake endpoints that must use the house underlay.

        Do **not** pin public DNS (1.1.1.1 / 9.9.9.9) via the veth here: on
        Synology and similar hosts NAT/MASQUERADE into the underlay fails, so
        DNS must ride the tunnel default route instead.
        """
        return list(self._underlay_ips())

    def _prepared_wireguard_config(self, *, relay_port: int | None = None) -> Path:
        raw = self.config_path.read_text(encoding="utf-8", errors="replace")
        rewritten = ensure_wireguard_persistent_keepalive(
            ensure_wireguard_table_off(
                sanitize_wireguard_runtime(
                    rewrite_wireguard_endpoints(raw, self._endpoint_ip_map())
                )
            )
        )
        # relay_port kept for API compatibility with older call sites; unused in UID mode.
        _ = relay_port
        runtime_dir = Path("/run/amm-vpn")
        try:
            runtime_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            runtime_dir = Path(self.settings.config_dir) / "vpn" / ".run"
            runtime_dir.mkdir(parents=True, exist_ok=True)
        dest = runtime_dir / "wg0.conf"
        dest.write_text(
            rewritten if rewritten.endswith("\n") else rewritten + "\n",
            encoding="utf-8",
        )
        try:
            dest.chmod(0o600)
        except OSError:
            pass
        return dest

    def _apply_main_wireguard_routing(self) -> str | None:
        """Send torrent-netns traffic out wg0 in the main netns (policy routing)."""
        ifaces = self._main_tunnel_interface_names()
        if not ifaces:
            return "WireGuard came up but no wg interface was found in the main network namespace."
        wg = ifaces[0]
        self._ip(["route", "replace", "default", "dev", wg, "table", str(_VPN_TABLE)])
        # Keep LAN bridge (Prowlarr → Sonarr) on the main table.
        self._ip(
            [
                "rule",
                "add",
                "from",
                "10.200.200.0/24",
                "to",
                "10.200.200.0/24",
                "lookup",
                "main",
                "priority",
                str(_VPN_LOCAL_RULE_PRIORITY),
            ]
        )
        self._ip(
            [
                "rule",
                "add",
                "iif",
                _VETH_HOST,
                "lookup",
                str(_VPN_TABLE),
                "priority",
                str(_VPN_RULE_PRIORITY),
            ]
        )
        # wg peers only accept the tunnel Address=; SNAT bridge sources to it.
        tunnel_ip = None
        try:
            tunnel_ip = parse_wireguard_tunnel_address(
                self.config_path.read_text(encoding="utf-8", errors="replace")
            )
        except OSError:
            tunnel_ip = None
        if tunnel_ip:
            snat = [
                "-t",
                "nat",
                "-C",
                "POSTROUTING",
                "-s",
                "10.200.200.0/24",
                "-o",
                wg,
                "-j",
                "SNAT",
                "--to-source",
                tunnel_ip,
            ]
            if self._host_iptables(snat).returncode != 0:
                result = self._host_iptables(
                    [
                        "-t",
                        "nat",
                        "-A",
                        "POSTROUTING",
                        "-s",
                        "10.200.200.0/24",
                        "-o",
                        wg,
                        "-j",
                        "SNAT",
                        "--to-source",
                        tunnel_ip,
                    ]
                )
                if result.returncode != 0:
                    logger.warning(
                        "VPN SNAT to tunnel address %s failed (%s); trying MASQUERADE.",
                        tunnel_ip,
                        (result.stderr or "")[:120],
                    )
                    tunnel_ip = None
        if not tunnel_ip:
            masq = [
                "-t",
                "nat",
                "-C",
                "POSTROUTING",
                "-s",
                "10.200.200.0/24",
                "-o",
                wg,
                "-j",
                "MASQUERADE",
            ]
            if self._host_iptables(masq).returncode != 0:
                result = self._host_iptables(
                    [
                        "-t",
                        "nat",
                        "-A",
                        "POSTROUTING",
                        "-s",
                        "10.200.200.0/24",
                        "-o",
                        wg,
                        "-j",
                        "MASQUERADE",
                    ]
                )
                if result.returncode != 0:
                    return (
                        "Could not SNAT/MASQUERADE torrent traffic onto WireGuard "
                        f"({(result.stderr or 'unknown error')[:180]})."
                    )
        return None

    def _clear_main_wireguard_routing(self) -> None:
        self._ip(
            [
                "rule",
                "del",
                "iif",
                _VETH_HOST,
                "lookup",
                str(_VPN_TABLE),
                "priority",
                str(_VPN_RULE_PRIORITY),
            ]
        )
        self._ip(
            [
                "rule",
                "del",
                "from",
                "10.200.200.0/24",
                "to",
                "10.200.200.0/24",
                "lookup",
                "main",
                "priority",
                str(_VPN_LOCAL_RULE_PRIORITY),
            ]
        )
        self._ip(["route", "flush", "table", str(_VPN_TABLE)])
        for wg in self._main_tunnel_interface_names() or ["wg0"]:
            self._host_iptables(
                [
                    "-t",
                    "nat",
                    "-D",
                    "POSTROUTING",
                    "-s",
                    "10.200.200.0/24",
                    "-o",
                    wg,
                    "-j",
                    "MASQUERADE",
                ]
            )
            tunnel_ip = None
            try:
                tunnel_ip = parse_wireguard_tunnel_address(
                    self.config_path.read_text(encoding="utf-8", errors="replace")
                )
            except OSError:
                tunnel_ip = None
            if tunnel_ip:
                self._host_iptables(
                    [
                        "-t",
                        "nat",
                        "-D",
                        "POSTROUTING",
                        "-s",
                        "10.200.200.0/24",
                        "-o",
                        wg,
                        "-j",
                        "SNAT",
                        "--to-source",
                        tunnel_ip,
                    ]
                )
        for out_dev in ("wg+", "tun+"):
            self._host_iptables(
                ["-D", "FORWARD", "-i", _VETH_HOST, "-o", out_dev, "-j", "ACCEPT"]
            )
            self._host_iptables(
                [
                    "-D",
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
            )
        self._host_iptables(["-D", "FORWARD", "-i", _VETH_HOST, "-j", "DROP"])

    def _purge_stale_dns_underlay(self) -> None:
        """Remove underlay routes/NAT for public DNS left by older VPN setups."""
        for dest in _FALLBACK_DNS:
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
            if self._netns_exists():
                self._ip(["netns", "exec", TORRENT_NETNS, "ip", "route", "del", dest])

    def _add_tunnel_default_routes(self) -> None:
        """Table=off does not install 0.0.0.0/0; add default via wg/tun inside amm-torrent."""
        names = self._tunnel_interface_names()
        if not names:
            logger.warning(
                "VPN interface came up but no wg/tun device was found in %s.",
                TORRENT_NETNS,
            )
            return
        for name in names:
            v4 = self._ip(
                [
                    "netns",
                    "exec",
                    TORRENT_NETNS,
                    "ip",
                    "-4",
                    "route",
                    "replace",
                    "default",
                    "dev",
                    name,
                ]
            )
            if v4.returncode != 0:
                logger.warning(
                    "Could not add IPv4 default via %s: %s",
                    name,
                    (v4.stderr or "")[:200],
                )
            self._ip(
                [
                    "netns",
                    "exec",
                    TORRENT_NETNS,
                    "ip",
                    "-6",
                    "route",
                    "replace",
                    "default",
                    "dev",
                    name,
                ]
            )

    @staticmethod
    def _ensure_resolvconf_shim() -> None:
        if shutil.which("resolvconf"):
            return
        dest = Path("/usr/local/sbin/resolvconf")
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(
                "#!/bin/sh\n"
                "# wg-quick requires resolvconf when the profile has DNS=.\n"
                "# AMM already writes /etc/netns/<ns>/resolv.conf.\n"
                "exit 0\n",
                encoding="utf-8",
            )
            dest.chmod(0o755)
        except OSError as exc:
            logger.warning("Could not install resolvconf shim at %s: %s", dest, exc)

    @staticmethod
    def _is_linux() -> bool:
        return hasattr(os, "uname") and os.uname().sysname.lower() == "linux"

    @staticmethod
    def _ip(args: list[str]) -> subprocess.CompletedProcess[str]:
        ip = shutil.which("ip")
        if ip is None:
            return subprocess.CompletedProcess(args, 1, "", "ip not found")
        try:
            return subprocess.run(
                [ip, *args], capture_output=True, text=True, timeout=10
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return subprocess.CompletedProcess(args, 1, "", str(exc))
