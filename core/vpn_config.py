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
# HolyArrs searches indexers and trackers itself, unlike Sonarr and Radarr.
VPN_TUNNELED_APPS = frozenset(
    {"qbittorrent", "prowlarr", "flaresolverr", "shelfmark", "holyarrs"}
)
# Their config holds a login or an encryption key, so it stays readable by the app only.
VPN_PRIVATE_CONFIG_APPS = frozenset({"holyarrs"})
# They import into the media library, so the VPN user needs to write there.
VPN_LIBRARY_WRITER_APPS = frozenset({"holyarrs"})
# Fixed name for the OpenVPN tun device, so a host's own tun0 tunnels are never mistaken for ours.
OPENVPN_IFACE = "tunamm0"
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
_DEFAULT_PORTS = {
    "qbittorrent": 8081,
    "prowlarr": 9696,
    "flaresolverr": 8191,
    "shelfmark": 8084,
    "holyarrs": 6262,
}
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


def vpn_config_destination(
    app_settings: Settings, *, protocol: str | None = None, path: str | None = None
) -> Path:
    # Configuration directories must have trusted local writers. Supporting hostile
    # concurrent directory replacement would require descriptor-relative file access.
    root = Path(app_settings.config_dir) / "vpn"
    config_root = Path(app_settings.config_dir).resolve()
    if root.is_symlink() or not root.resolve().is_relative_to(config_root):
        raise ValueError("VPN uploads require a managed VPN directory, not a symlink.")
    root_real = os.path.realpath(root)
    requested = (path or "").strip()
    proto = (protocol or app_settings.vpn_protocol or "wireguard").strip().lower()
    name = (
        os.path.expanduser(requested)
        if requested
        else default_vpn_config_filename(proto)
    )
    if ".." in name.replace("\\", "/").split("/"):
        raise ValueError("VPN upload paths cannot contain parent traversal.")
    # Validate with string operations before touching the filesystem: the lexical
    # path must equal its realpath (no symlinks) and stay strictly inside the root.
    lexical = os.path.normpath(os.path.join(root_real, name))
    dest = os.path.realpath(lexical)
    if dest != lexical or not dest.startswith(root_real + os.sep):
        raise ValueError(
            "VPN uploads must stay inside the managed VPN directory. External profiles are read-only."
        )
    return Path(dest)


def select_vpn_config_path(app_settings: Settings, path: str) -> Path:
    """Resolve an existing profile chosen in Settings; it must live in the managed VPN directory."""
    requested = os.path.expanduser((path or "").strip())
    root = os.path.join(str(app_settings.config_dir), "vpn")
    if os.path.isabs(requested) and os.path.normpath(requested).startswith(
        os.path.normpath(root) + os.sep
    ):
        requested = os.path.relpath(os.path.normpath(requested), os.path.normpath(root))
    dest = vpn_config_destination(app_settings, path=requested)
    if not dest.is_file():
        raise ValueError("VPN profile not found in the managed VPN directory.")
    return dest


def save_vpn_config_text(
    app_settings: Settings,
    text: str,
    *,
    protocol: str | None = None,
    path: str | None = None,
    warnings: list[str] | None = None,
) -> Path:
    """Write an uploaded or pasted WireGuard/OpenVPN profile and point settings at it.

    OpenVPN script, plugin and file-writing directives are removed before the
    profile is stored; their names are appended to ``warnings`` when given.
    """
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
        raise ValueError(
            "That does not look like a WireGuard config ([Interface] is missing)."
        )
    if proto == "openvpn" and not any(
        token in lowered for token in ("remote ", "dev tun", "dev tap", "client")
    ):
        raise ValueError("That does not look like an OpenVPN profile.")
    if proto == "openvpn":
        raw, dropped = sanitize_openvpn_profile(raw)
        if dropped:
            message = (
                "Removed OpenVPN directives that run scripts or write host files: "
                + ", ".join(dropped)
                + "."
            )
            logger.warning(message)
            if warnings is not None:
                warnings.append(message)
    dest = vpn_config_destination(app_settings, protocol=proto, path=path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    # A private temporary file avoids exposing keys during creation and preserves
    # an existing profile if writing fails. Replacement does not follow hardlinks.
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=dest.parent,
            prefix=".aio-vpn-",
            delete=False,
        ) as stream:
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
            values = (
                line.split("DNS", 1)[-1] if "DNS" in line else line.split("dns", 1)[-1]
            )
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


# OpenVPN runs as root. These directives run programs, load code, open a control
# socket, write files or read further config, so a profile may not carry them.
_OPENVPN_DROP_DIRECTIVES = frozenset(
    {
        "script-security",
        "up",
        "down",
        "route-up",
        "route-pre-down",
        "ipchange",
        "tls-verify",
        "auth-user-pass-verify",
        "learn-address",
        "client-connect",
        "client-disconnect",
        "client-crresponse",
        "tls-crypt-v2-verify",
        "dns-updown",
        "iproute",
        "plugin",
        "config",
        "cd",
        "chroot",
        "engine",
        "providers",
        "pkcs11-providers",
        "log",
        "log-append",
        "status",
        "writepid",
        "tls-export-cert",
        "replay-persist",
        "ifconfig-pool-persist",
        "daemon",
    }
)


# Inline blocks OpenVPN accepts as file payloads. <connection> holds directives
# and is sanitized line by line; any other inline block is dropped whole.
_OPENVPN_INLINE_TAGS = frozenset(
    {
        "ca",
        "cert",
        "key",
        "tls-auth",
        "tls-crypt",
        "tls-crypt-v2",
        "auth-user-pass",
        "pkcs12",
        "extra-certs",
        "dh",
        "crl-verify",
        "secret",
        "http-proxy-user-pass",
    }
)
# OpenVPN reads config with fgets(256) and splits longer lines; a fragment of a
# long line is parsed as a fresh line. Leave a margin below that limit.
_OPENVPN_MAX_LINE_BYTES = 250
_OPENVPN_SPACE = " \t\n\v\f\r\0"


def _openvpn_tokens(line: str) -> list[str] | None:
    """Split one config line the way OpenVPN's parse_line does; None when it would not parse."""
    tokens: list[str] = []
    buf: list[str] = []
    state = "initial"
    backslash = False
    for ch in line + "\0":
        if not backslash and ch == "\\" and state != "squote":
            backslash = True
            continue
        done = False
        out = None
        if state == "initial":
            if ch not in _OPENVPN_SPACE:
                if ch in ";#":
                    break
                if not backslash and ch == '"':
                    state = "dquote"
                elif not backslash and ch == "'":
                    state = "squote"
                else:
                    out, state = ch, "unquoted"
        elif state == "unquoted":
            if not backslash and ch in _OPENVPN_SPACE:
                done = True
            else:
                out = ch
        elif state == "dquote":
            if not backslash and ch == '"':
                done = True
            else:
                out = ch
        elif ch == "'":
            done = True
        else:
            out = ch
        backslash = False
        if done:
            tokens.append("".join(buf))
            buf = []
            state = "initial"
        elif out is not None:
            buf.append(out)
    if state != "initial" or backslash:
        return None
    return tokens


def _openvpn_directive(tokens: list[str]) -> str:
    """Option name OpenVPN will act on, including the `setenv opt <option>` form."""
    index = 0
    while (
        len(tokens) > index + 2
        and tokens[index].lstrip("-").lower() == "setenv"
        and tokens[index + 1].lower() == "opt"
    ):
        index += 2
    return tokens[index].lstrip("-").lower()


def sanitize_openvpn_profile(text: str) -> tuple[str, list[str]]:
    """Drop OpenVPN directives that run scripts or touch host files; return what was dropped.

    Lines are read the way OpenVPN reads them (newline split, parse_line
    quoting and escapes, prefix match on inline close tags). Anything the
    sanitizer cannot read with certainty is dropped rather than kept.
    """
    out: list[str] = []
    dropped: list[str] = []

    def _drop(reason: str) -> None:
        if reason not in dropped:
            dropped.append(reason)

    inline_tag = ""
    inline_keep = True
    in_connection = False
    pieces = text.split("\n")
    lines = [piece + "\n" for piece in pieces[:-1]] + (
        [pieces[-1]] if pieces[-1] else []
    )
    for raw in lines:
        if "\x00" in raw:
            _drop("line with NUL byte")
            continue
        head = raw.lstrip(_OPENVPN_SPACE).lower()
        overlong = (
            len(raw.rstrip("\r\n").encode("utf-8", "surrogateescape"))
            > _OPENVPN_MAX_LINE_BYTES
        )
        if inline_tag:
            closes_connection = in_connection and head.startswith("</connection>")
            if overlong and "<" in raw:
                _drop("overlong line")
                continue
            if head.startswith(f"</{inline_tag}>") or closes_connection:
                inline_tag = ""
                in_connection = in_connection and not closes_connection
            if inline_keep or closes_connection:
                out.append(raw)
            continue
        if overlong:
            _drop("overlong line")
            continue
        if in_connection and head.startswith("</connection>"):
            in_connection = False
            out.append(raw)
            continue
        tokens = _openvpn_tokens(raw)
        if tokens is None:
            _drop("unparseable line")
            continue
        if not tokens:
            out.append(raw)
            continue
        first = tokens[0][2:] if tokens[0].startswith("--") else tokens[0]
        if first.startswith("<") or first.endswith(">"):
            tag = (
                first[1:-1]
                if len(first) >= 2 and first.startswith("<") and first.endswith(">")
                else ""
            )
            if len(tokens) != 1 or not tag or tag.startswith("/"):
                _drop("malformed inline tag")
                continue
            if tag.lower() == "connection":
                in_connection = True
                out.append(raw)
                continue
            inline_tag = tag.lower()
            inline_keep = inline_tag in _OPENVPN_INLINE_TAGS
            if inline_keep:
                out.append(raw)
            else:
                _drop(f"<{tag}>")
            continue
        key = _openvpn_directive(tokens)
        if key in _OPENVPN_DROP_DIRECTIVES or key.startswith("management"):
            _drop(key)
            continue
        out.append(raw)
    return "".join(out), dropped


OPENVPN_USERNAME_SECRET = "vpn_openvpn_username"
OPENVPN_PASSWORD_SECRET = "vpn_openvpn_password"


def _openvpn_option_lines(text: str):
    """(directive, tokens) for every option line outside inline payload blocks."""
    inline_tag = ""
    for raw in (text or "").split("\n"):
        stripped = raw.strip()
        if inline_tag:
            if stripped.lower().startswith(f"</{inline_tag}>"):
                inline_tag = ""
            continue
        if (
            stripped.startswith("<")
            and stripped.endswith(">")
            and not stripped.startswith("</")
        ):
            tag = stripped[1:-1].strip().lower()
            if tag != "connection":
                inline_tag = tag
                yield f"<{tag}>", []
            continue
        tokens = _openvpn_tokens(raw)
        if tokens:
            yield _openvpn_directive(tokens), tokens


def openvpn_needs_credentials(text: str) -> bool:
    """True when the profile has a bare ``auth-user-pass`` (OpenVPN would prompt for a login).

    A file argument or an inline ``<auth-user-pass>`` block already supplies the login.
    """
    bare = False
    for directive, tokens in _openvpn_option_lines(text):
        if directive == "<auth-user-pass>":
            return False
        if directive == "auth-user-pass":
            if len(tokens) > 1:
                return False
            bare = True
    return bare


def openvpn_remote_hosts(text: str) -> set[str]:
    """Server hosts named by ``remote`` lines, used to spot a profile for another server."""
    return {
        tokens[1].lower()
        for directive, tokens in _openvpn_option_lines(text)
        if directive == "remote" and len(tokens) > 1
    }


def pin_openvpn_remotes(text: str, remote_ips: dict[str, str]) -> str:
    """Replace ``remote <host>`` with the already-resolved IP (the VPN namespace has no DNS yet)."""
    out: list[str] = []
    inline_tag = ""
    for raw in (text or "").split("\n"):
        stripped = raw.strip()
        if inline_tag:
            if stripped.lower().startswith(f"</{inline_tag}>"):
                inline_tag = ""
            out.append(raw)
            continue
        if (
            stripped.startswith("<")
            and stripped.endswith(">")
            and not stripped.startswith("</")
        ):
            tag = stripped[1:-1].strip().lower()
            if tag != "connection":
                inline_tag = tag
            out.append(raw)
            continue
        tokens = _openvpn_tokens(raw)
        if tokens and len(tokens) > 1 and tokens[0].lstrip("-").lower() == "remote":
            ip = remote_ips.get(tokens[1].lower())
            if ip:
                out.append(" ".join(["remote", ip, *tokens[2:]]))
                continue
        out.append(raw)
    return "\n".join(out)


def openvpn_credentials() -> tuple[str, str] | None:
    """The saved provider login for OpenVPN, if both parts are present."""
    from core.crypto import secret_store

    username = (secret_store.get_secret(OPENVPN_USERNAME_SECRET) or "").strip()
    password = secret_store.get_secret(OPENVPN_PASSWORD_SECRET) or ""
    return (username, password) if username and password else None


def update_openvpn_credentials(username: str | None, password: str | None) -> None:
    """Save the provider login; blank fields keep what is stored."""
    from core.crypto import secret_store

    user = (username or "").strip()
    secret = password or ""
    if any(ch in value for value in (user, secret) for ch in "\r\n\x00"):
        raise ValueError("The VPN username and password must each be a single line.")
    if len(user) > 256 or len(secret) > 1024:
        raise ValueError("The VPN username or password is too long.")
    if secret and not user and not secret_store.get_secret(OPENVPN_USERNAME_SECRET):
        raise ValueError("Enter the VPN username together with the password.")
    if user:
        secret_store.save_secret(OPENVPN_USERNAME_SECRET, user)
    if secret:
        secret_store.save_secret(OPENVPN_PASSWORD_SECRET, secret)


def forget_openvpn_password() -> None:
    from core.crypto import secret_store

    secret_store.delete_secret(OPENVPN_PASSWORD_SECRET)


def openvpn_credentials_status(config_path: Path, protocol: str) -> dict[str, bool]:
    """Whether the active OpenVPN profile needs a login and whether one is saved (never the values)."""
    required = False
    if protocol == "openvpn":
        try:
            if (
                config_path.is_file()
                and config_path.stat().st_size <= MAX_VPN_CONFIG_BYTES
            ):
                required = openvpn_needs_credentials(
                    config_path.read_text(encoding="utf-8", errors="replace")
                )
        except OSError:
            required = False
    return {
        "openvpn_credentials_required": required,
        "openvpn_credentials_saved": openvpn_credentials() is not None,
    }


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


def wireguard_userspace_binary(
    *, kernel_module: bool, go_bin: str | None
) -> str | None:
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
