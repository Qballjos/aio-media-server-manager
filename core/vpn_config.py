"""VPN constants plus profile parsing, validation and on-disk persistence.

WireGuard and OpenVPN profile text is parsed and rewritten here, and the
uploaded profile is stored under the config directory. Nothing in this module
touches the network.
"""

from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path

from core.settings import Settings

logger = logging.getLogger("core.vpn")

PROVIDERS = ("privadovpn", "mullvad", "protonvpn", "airvpn", "ivpn", "custom")
TORRENT_NETNS = "amm-torrent"
VPN_TUNNELED_APPS = frozenset({"qbittorrent", "prowlarr", "flaresolverr", "shelfmark"})
MAX_VPN_CONFIG_BYTES = 256 * 1024
# WireGuard app isolation (main netns + policy routing). Matches Synology-safe VPN containers.
VPN_APP_USER = "ammvpn"
VPN_APP_UID = 910
VPN_APP_GID = 910
_VETH_HOST = "amm-veth-h"
_VETH_NS = "amm-veth-n"
_NS_HOST_IP = "10.200.200.1"
_NS_PEER_IP = "10.200.200.2"
TORRENT_BRIDGE_HOST = _NS_HOST_IP
_DEFAULT_PORTS = {"qbittorrent": 8081, "prowlarr": 9696, "flaresolverr": 8191, "shelfmark": 8084}
_FALLBACK_DNS = ("1.1.1.1", "9.9.9.9")
_KS_CHAIN = "AMM-KS"
_UID_KS_CHAIN = "AMM-UID-KS"
_UID_DNS_CHAIN = "AMM-UID-DNS"
# Public resolvers for the VPN uid only. They ride wg0 because that uid's
# default route is the tunnel. The container resolver (the NAS) stays in place
# for Sonarr, Radarr, Usenet and the manager. 1.0.0.1 is the second Cloudflare
# address, used when 1.1.1.1 does not answer. Provider DNS from the profile
# (Privado's 198.18.0.0/15, Surfshark, …) is not used: those resolvers are a
# frequent cause of every indexer failing together while the handshake stays up.
_VPN_UID_DNS_SERVERS = ("1.1.1.1", "9.9.9.9")
_VPN_UID_DNS = _VPN_UID_DNS_SERVERS[0]
# The local cache answers first. If it is not listening the kernel refuses the
# query at once and glibc moves to the public resolvers. single-request-reopen:
# WireGuard paths often answer only one of the parallel A/AAAA queries.
_VPN_UID_RESOLV_OPTIONS = "options single-request-reopen timeout:5 attempts:2\n"
_PREPARE_REUSE_SECONDS = 120.0
# Container and provider resolvers. Queries already aimed at a public resolver
# are left alone so the backup nameserver in resolv.conf can be reached.
_LOCAL_DNS_DESTINATIONS = (
    "127.0.0.0/8",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "198.18.0.0/15",
)
_VPN_TABLE = 200
# Tunnel default wins. The blackhole default stays when the kernel drops the
# device route, so a failed table-200 lookup cannot fall through to the house WAN.
_VPN_ROUTE_METRIC = 1
_VPN_BLACKHOLE_METRIC = 32766
_VPN_UID_RULE_PRIORITY = 100
_VPN_RULE_PRIORITY = 100
_VPN_LOCAL_RULE_PRIORITY = 99
_VPN_UID_V6_BLACKHOLE_PRIORITY = 98
# Replies to connections that arrived from the house side carry this mark and
# leave the way they came in; the rule sits before the UID rules.
_UID_REPLY_MARK = "0x2a"
_UID_REPLY_RULE_PRIORITY = 97


def default_vpn_config_filename(protocol: str) -> str:
    return "client.ovpn" if str(protocol).lower() == "openvpn" else "wg0.conf"


def vpn_config_destination(app_settings: Settings, *, protocol: str | None = None, path: str | None = None) -> Path:
    # Configuration directories must have trusted local writers. Supporting hostile
    # concurrent directory replacement would require descriptor-relative file access.
    root = Path(app_settings.config_dir) / "vpn"
    config_root = Path(app_settings.config_dir).resolve()
    if root.is_symlink() or not root.resolve().is_relative_to(config_root):
        raise ValueError("VPN uploads require a managed VPN directory, not a symlink.")
    root_real = os.path.realpath(root)
    requested = (path or "").strip()
    proto = (protocol or app_settings.vpn_protocol or "wireguard").strip().lower()
    name = os.path.expanduser(requested) if requested else default_vpn_config_filename(proto)
    if ".." in name.replace("\\", "/").split("/"):
        raise ValueError("VPN upload paths cannot contain parent traversal.")
    # Validate with string operations before touching the filesystem: the lexical
    # path must equal its realpath (no symlinks) and stay strictly inside the root.
    lexical = os.path.normpath(os.path.join(root_real, name))
    dest = os.path.realpath(lexical)
    if dest != lexical or not dest.startswith(root_real + os.sep):
        raise ValueError("VPN uploads must stay inside the managed VPN directory. External profiles are read-only.")
    return Path(dest)


def save_vpn_config_text(
    app_settings: Settings,
    text: str,
    *,
    protocol: str | None = None,
    path: str | None = None,
) -> Path:
    """Write an uploaded or pasted WireGuard/OpenVPN profile and point settings at it."""
    raw = (text or "").replace("\x00", "").strip()
    if not raw:
        raise ValueError("VPN config is empty.")
    encoded = raw.encode("utf-8")
    if len(encoded) > MAX_VPN_CONFIG_BYTES:
        raise ValueError("VPN config is too large (256 KB maximum).")
    proto = (protocol or app_settings.vpn_protocol or "wireguard").strip().lower()
    if proto not in {"wireguard", "openvpn"}:
        raise ValueError("vpn_protocol must be wireguard or openvpn.")
    lowered = raw.lower()
    if proto == "wireguard" and "[interface]" not in lowered:
        raise ValueError("That does not look like a WireGuard config ([Interface] is missing).")
    if proto == "openvpn" and not any(token in lowered for token in ("remote ", "dev tun", "dev tap", "client")):
        raise ValueError("That does not look like an OpenVPN profile.")
    dest = vpn_config_destination(app_settings, protocol=proto, path=path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    # A private temporary file avoids exposing keys during creation and preserves
    # an existing profile if writing fails. Replacement does not follow hardlinks.
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=dest.parent, prefix=".aio-vpn-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(raw if raw.endswith("\n") else raw + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, dest)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    app_settings.vpn_config_path = dest
    return dest


def parse_vpn_dns_servers(text: str) -> list[str]:
    """Read DNS servers from a WireGuard or OpenVPN profile."""
    servers: list[str] = []
    seen: set[str] = set()
    for raw in (text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        lower = line.lower()
        values = ""
        if lower.startswith("dns"):
            _, _, values = line.partition("=")
            if not values:
                _, _, values = line.partition(" ")
        elif "dhcp-option" in lower and "dns" in lower:
            values = line.split("DNS", 1)[-1] if "DNS" in line else line.split("dns", 1)[-1]
        else:
            continue
        for token in values.replace(";", ",").split(","):
            host = token.strip().split("%", 1)[0]
            if host.count(":") == 1 and host.rsplit(":", 1)[-1].isdigit():
                host = host.rsplit(":", 1)[0]
            if _is_dns_address(host) and host not in seen:
                seen.add(host)
                servers.append(host)
    return servers


def _is_dns_address(value: str) -> bool:
    host = (value or "").strip()
    if not host or host.startswith("-"):
        return False
    if host.count(".") == 3:
        parts = host.split(".")
        try:
            return all(0 <= int(part) <= 255 for part in parts)
        except ValueError:
            return False
    return ":" in host


def parse_vpn_underlay_hosts(text: str) -> list[str]:
    """VPN server hostnames/IPs that must use the house underlay for the handshake."""
    hosts: list[str] = []
    seen: set[str] = set()
    for raw in (text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        lower = line.lower()
        host = ""
        if lower.startswith("endpoint"):
            _, _, rest = line.partition("=")
            if not rest.strip():
                _, _, rest = line.partition(" ")
            host, _port = _split_endpoint(rest.strip())
        elif lower.startswith("remote ") or lower.startswith("remote\t"):
            parts = line.split()
            if len(parts) >= 2:
                host = parts[1].strip()
        if host and host not in seen:
            seen.add(host)
            hosts.append(host)
    return hosts


def _split_endpoint(value: str) -> tuple[str, str]:
    raw = (value or "").strip()
    if raw.startswith("["):
        host, _, rest = raw[1:].partition("]")
        port = rest.lstrip(":").split()[0].strip() if rest else ""
        return host.strip(), port or "51820"
    if raw.count(":") == 1:
        host, _, port = raw.partition(":")
        return host.strip(), (port.split()[0].strip() or "51820")
    return raw, "51820"


def rewrite_wireguard_endpoint_host_port(text: str, host: str, port: str | int) -> str:
    """Force every Endpoint line to host:port (used for the local UDP relay)."""
    port_s = str(port)
    lines: list[str] = []
    for raw in text.splitlines(keepends=True):
        stripped = raw.split("#", 1)[0].strip()
        if not stripped.lower().startswith("endpoint"):
            lines.append(raw)
            continue
        prefix, sep, _rest = raw.partition("=")
        if not sep:
            prefix, sep, _rest = raw.partition(" ")
        newline = "\n" if raw.endswith("\n") else ""
        lines.append(f"{prefix}{sep} {host}:{port_s}{newline}")
    return "".join(lines)


def parse_wireguard_endpoint(text: str) -> tuple[str, int] | None:
    """Return the first Endpoint host/port from a WireGuard profile."""
    for raw in (text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line.lower().startswith("endpoint"):
            continue
        _, separator, rest = line.partition("=")
        if not separator:
            _, _, rest = line.partition(" ")
        try:
            host, port = _split_endpoint(rest.strip())
            port_number = int(port)
        except (ValueError, IndexError):
            return None
        if host and 1 <= port_number <= 65535:
            return host, port_number
        return None
    return None


def rewrite_wireguard_endpoints(text: str, resolved: dict[str, str]) -> str:
    """Pin Endpoint hostnames to IPs so wg-quick inside amm-torrent does not need DNS."""
    if not resolved:
        return text
    lines: list[str] = []
    for raw in text.splitlines(keepends=True):
        stripped = raw.split("#", 1)[0].strip()
        if not stripped.lower().startswith("endpoint"):
            lines.append(raw)
            continue
        prefix, sep, rest = raw.partition("=")
        if not sep:
            prefix, sep, rest = raw.partition(" ")
        value = rest.strip()
        if not value:
            lines.append(raw)
            continue
        host, port = _split_endpoint(value.split("#", 1)[0].strip())
        ip = resolved.get(host) or resolved.get(host.lower())
        if not ip or ip == host:
            lines.append(raw)
            continue
        newline = "\n" if raw.endswith("\n") else ""
        lines.append(f"{prefix}{sep} {ip}:{port}{newline}")
    return "".join(lines)


def ensure_wireguard_table_off(text: str) -> str:
    """Stop wg-quick from running iptables-restore (nft addrtype fails in Docker/NAS netns)."""
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    in_interface = False
    saw_table = False

    def _flush_table() -> None:
        nonlocal saw_table
        if in_interface and not saw_table:
            if out and not str(out[-1]).endswith("\n"):
                out[-1] = str(out[-1]) + "\n"
            out.append("Table = off\n")
            saw_table = True

    for raw in lines:
        stripped = raw.split("#", 1)[0].strip()
        lower = stripped.lower()
        if lower.startswith("[") and lower.endswith("]"):
            _flush_table()
            in_interface = lower == "[interface]"
            saw_table = False
            out.append(raw)
            continue
        if in_interface and lower.startswith("table"):
            newline = "\n" if raw.endswith("\n") else ""
            prefix, sep, _rest = raw.partition("=")
            if not sep:
                prefix, sep, _rest = raw.partition(" ")
            out.append(f"{prefix}{sep} off{newline}")
            saw_table = True
            continue
        out.append(raw)
    _flush_table()
    return "".join(out)


def sanitize_wireguard_runtime(text: str) -> str:
    """Drop DNS/hooks AMM already handles (or that break Synology iptables)."""
    drop = {"dns", "postup", "postdown", "preup", "predown"}
    out: list[str] = []
    for raw in text.splitlines(keepends=True):
        key = raw.split("#", 1)[0].strip().split("=", 1)[0].strip().lower()
        if key in drop:
            continue
        out.append(raw)
    return "".join(out)


def ensure_wireguard_persistent_keepalive(text: str, interval: int = 25) -> str:
    """Ensure each peer has PersistentKeepalive so handshakes start behind NAT/Table=off.

    With Table=off + UID routing, nothing sends traffic as root during start, so
    WireGuard never initiates a handshake unless keepalive is set.
    """
    if interval <= 0:
        return text
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    in_peer = False
    saw_keepalive = False

    def _flush_keepalive() -> None:
        nonlocal saw_keepalive
        if in_peer and not saw_keepalive:
            if out and not str(out[-1]).endswith("\n"):
                out[-1] = str(out[-1]) + "\n"
            out.append(f"PersistentKeepalive = {interval}\n")
            saw_keepalive = True

    for raw in lines:
        stripped = raw.split("#", 1)[0].strip()
        lower = stripped.lower()
        if lower.startswith("[") and lower.endswith("]"):
            _flush_keepalive()
            in_peer = lower == "[peer]"
            saw_keepalive = False
            out.append(raw)
            continue
        if in_peer and lower.startswith("persistentkeepalive"):
            newline = "\n" if raw.endswith("\n") else ""
            prefix, sep, _rest = raw.partition("=")
            if not sep:
                prefix, sep, _rest = raw.partition(" ")
            out.append(f"{prefix}{sep} {interval}{newline}")
            saw_keepalive = True
            continue
        out.append(raw)
    _flush_keepalive()
    return "".join(out)


def wireguard_covers_default_route(text: str) -> bool:
    """True when any peer AllowedIPs includes 0.0.0.0/0 (full-tunnel egress)."""
    for raw in (text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line.lower().startswith("allowedips"):
            continue
        _, _, values = line.partition("=")
        if not values.strip():
            _, _, values = line.partition(" ")
        tokens = {
            item.strip().lower()
            for item in values.replace(";", ",").split(",")
            if item.strip()
        }
        if "0.0.0.0/0" in tokens:
            return True
    return False


def wireguard_userspace_binary(*, kernel_module: bool, go_bin: str | None) -> str | None:
    """Use wireguard-go only when the kernel has no WireGuard module.

    Unraid and TrueNAS SCALE have the module. DSM does not, so it keeps
    wireguard-go. Forcing userspace on Unraid drops indexer DNS.
    """
    if kernel_module:
        return None
    binary = (go_bin or "").strip()
    return binary or None


def parse_wireguard_tunnel_address(text: str) -> str | None:
    """First IPv4 Address= from a WireGuard profile (without prefix length)."""
    for raw in (text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line.lower().startswith("address"):
            continue
        _, _, values = line.partition("=")
        if not values.strip():
            _, _, values = line.partition(" ")
        for token in values.replace(";", ",").split(","):
            host = token.strip().split("/", 1)[0].strip()
            if host.count(".") == 3:
                return host
    return None


def vpn_start_failure_detail(returncode: int, stderr: str, stdout: str) -> str:
    detail = (stderr or stdout or "").strip()
    lower = detail.lower()
    if "resolvconf" in lower and "command not found" in lower:
        hint = (
            "wg-quick needs resolvconf for DNS= in the WireGuard profile. "
            "The appliance should install a shim automatically; if this persists, "
            "remove the DNS line or install openresolv."
        )
        return f"{hint} {detail}".strip()[:2000]
    if (
        "iptables-restore" in lower
        or "addrtype" in lower
        or "rule set generation id" in lower
    ):
        hint = (
            "wg-quick's iptables NAT step failed inside the torrent namespace "
            "(this NAS kernel has no nft addrtype/comment). The appliance sets "
            "Table = off and adds the default route itself — recreate the container "
            "from a current image."
        )
        return f"{hint} {detail}".strip()[:2000]
    if "rtnetlink answers: operation not permitted" in lower:
        hint = (
            "WireGuard could not configure the network interface. Check that the "
            "container has NET_ADMIN and access to /dev/net/tun."
        )
        return f"{hint} {detail}".strip()[:2000]
    if "unknown device type" in lower or (
        "cannot find device" in lower and "wg0" in lower
    ):
        hint = (
            "WireGuard did not create wg0. This kernel has no WireGuard module, "
            "and the userspace fallback needs /dev/net/tun in a privileged container. "
            "Recreate the project with privileged: true, then save VPN again in "
            "Settings → Network. OpenVPN needs that same device node."
        )
        return f"{hint} {detail}".strip()[:2000]
    if returncode == 127 or "command not found" in lower:
        hint = (
            "WireGuard kernel module is not available and wg-quick could not run "
            "wireguard-go. Recreate the container from a current image, load WireGuard "
            "on the NAS, or switch the profile to OpenVPN."
        )
        return f"{hint} {detail}".strip()[:2000]
    return (detail or f"wg-quick/openvpn exited {returncode}")[:2000]
