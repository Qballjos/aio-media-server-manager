"""Phase 5 VPN, transcoding, metrics, and reverse-proxy settings tests."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from applications.qbittorrent import QBittorrentApp
from core.metrics import collect_metrics
from core.settings import Settings
from core.transcoding import probe_transcoding
from core.vpn import (
    VPN_APP_UID,
    VPN_TUNNELED_APPS,
    VpnIsolationError,
    VpnManager,
    ensure_wireguard_persistent_keepalive,
    ensure_wireguard_table_off,
    parse_vpn_dns_servers,
    parse_vpn_underlay_hosts,
    rewrite_wireguard_endpoints,
    save_vpn_config_text,
    ensure_tun_device,
    vpn_start_failure_detail,
    wireguard_userspace_binary,
)


def test_metrics_shape():
    from core.metrics import clear_metrics_cache

    clear_metrics_cache()
    data = collect_metrics()
    assert "cpu_percent" in data
    assert "memory" in data
    assert "disk" in data
    assert "free" in data["disk"]
    assert "used" in data["disk"]
    assert "total" in data["disk"]
    assert "network" in data
    assert isinstance(data["cpu_per_core"], list)
    assert isinstance(data["processes"], list)


def test_network_totals_count_host_nics_only(monkeypatch, tmp_path):
    from core import metrics as metrics_mod

    def nic(name, rx, tx, physical):
        stats = tmp_path / name / "statistics"
        stats.mkdir(parents=True)
        (stats / "rx_bytes").write_text(f"{rx}\n")
        (stats / "tx_bytes").write_text(f"{tx}\n")
        if physical:
            (tmp_path / name / "device").mkdir()

    nic("eth0", 1000, 100, physical=True)
    nic("eth1", 10, 1, physical=True)
    nic("docker0", 5000, 5000, physical=False)
    nic("lo", 7000, 7000, physical=False)
    monkeypatch.setattr(metrics_mod, "_HOST_NET", tmp_path)
    assert metrics_mod._network_totals() == (1010, 101)


def test_network_totals_without_host_mount_skip_loopback_and_tunnels(
    monkeypatch, tmp_path
):
    from types import SimpleNamespace

    from core import metrics as metrics_mod

    monkeypatch.setattr(metrics_mod, "_HOST_NET", tmp_path / "missing")
    counters = {
        "lo": SimpleNamespace(bytes_recv=7000, bytes_sent=7000),
        "wg0": SimpleNamespace(bytes_recv=900, bytes_sent=90),
        "eth0": SimpleNamespace(bytes_recv=1000, bytes_sent=100),
    }
    monkeypatch.setattr(
        metrics_mod.psutil, "net_io_counters", lambda pernic=False: counters
    )
    assert metrics_mod._network_totals() == (1000, 100)


def test_metrics_shape_when_process_cpu_is_blocked(monkeypatch):
    from core import metrics as metrics_mod
    from core.metrics import clear_metrics_cache

    clear_metrics_cache()
    supervisor = type("Supervisor", (), {})()
    supervisor.list_processes = lambda: [
        {"name": "sonarr", "state": "running", "pid": 4242}
    ]
    monkeypatch.setattr(
        metrics_mod.ProcessSupervisor, "get", staticmethod(lambda: supervisor)
    )

    class BlockedProc:
        pid = 4242

        def is_running(self):
            return True

        def cpu_percent(self, interval=None):
            raise SystemError("cpu_count_logical")

    monkeypatch.setattr(metrics_mod.psutil, "Process", lambda pid: BlockedProc())
    monkeypatch.setattr(
        metrics_mod.psutil,
        "cpu_count",
        lambda logical=True: (_ for _ in ()).throw(SystemError("cpu_count_logical")),
    )
    data = collect_metrics()
    assert "cpu_percent" in data
    assert isinstance(data["processes"], list)
    assert data["processes"][0]["name"] == "sonarr"
    assert data["processes"][0]["cpu_percent"] is None


def test_process_metrics_include_cpu_and_memory(monkeypatch):
    from core import metrics as metrics_mod
    from core.metrics import clear_metrics_cache

    clear_metrics_cache()
    supervisor = type("Supervisor", (), {})()
    supervisor.list_processes = lambda: [
        {"name": "sonarr", "state": "running", "pid": 4242}
    ]
    monkeypatch.setattr(
        metrics_mod.ProcessSupervisor, "get", staticmethod(lambda: supervisor)
    )

    class FakeMem:
        rss = 50 * 1024 * 1024

    class FakeProc:
        pid = 4242

        def is_running(self):
            return True

        def cpu_percent(self, interval=None):
            return 12.5

        def memory_info(self):
            return FakeMem()

        def memory_percent(self):
            return 3.2

        def children(self, recursive=False):
            return []

    monkeypatch.setattr(metrics_mod.psutil, "Process", lambda pid: FakeProc())
    rows = metrics_mod._process_metrics()
    assert rows[0]["name"] == "sonarr"
    assert rows[0]["cpu_percent"] == 12.5
    assert rows[0]["memory_rss"] == 50 * 1024 * 1024
    assert rows[0]["memory_percent"] == 3.2


def test_transcoding_probe_does_not_require_gpu():
    probe = probe_transcoding()
    assert "available" in probe
    assert "vaapi" in probe
    assert "nvidia" in probe
    assert "notes" in probe


def test_vpn_status_without_tunnel(tmp_path: Path, monkeypatch):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        vpn_enabled=True,
        vpn_enforce=True,
        vpn_provider="privadovpn",
    )
    mgr = VpnManager(cfg)
    status = mgr.status()
    assert status["enabled"] is True
    assert status["usenet_bypasses_vpn"] is True
    assert status["tunneled_apps"] == [
        "flaresolverr",
        "holyarrs",
        "prowlarr",
        "qbittorrent",
        "shelfmark",
    ]
    assert status["unprotected_apps"] == []
    assert status["tunnel_up"] is False
    assert status["kill_switch"] is True
    assert status["last_error"] == ""
    assert "privadovpn" in status["supported_providers"]
    monkeypatch.setattr(mgr, "_is_linux", lambda: False)
    cmd = mgr.wrap_torrent_command(["qbittorrent-nox"])
    assert cmd[0] == "qbittorrent-nox"


def test_vpn_wraps_wireguard_with_setpriv_uid(tmp_path: Path, monkeypatch):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        vpn_enabled=True,
        vpn_protocol="wireguard",
    )
    mgr = VpnManager(cfg)
    monkeypatch.setattr(mgr, "_is_linux", lambda: True)
    monkeypatch.setattr(mgr, "_ensure_vpn_app_user", lambda: None)
    monkeypatch.setattr(
        "core.vpn.shutil.which",
        lambda name: "/usr/bin/setpriv" if name == "setpriv" else None,
    )
    wrapped = mgr.wrap_torrent_command(["qbittorrent-nox"])
    assert wrapped[:4] == [
        "setpriv",
        f"--reuid={VPN_APP_UID}",
        f"--regid={cfg.pgid}",
        "--clear-groups",
    ]
    assert "qbittorrent-nox" in wrapped


def test_vpn_wraps_wireguard_with_private_resolv(tmp_path: Path, monkeypatch):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        vpn_enabled=True,
        vpn_protocol="wireguard",
    )
    mgr = VpnManager(cfg)
    monkeypatch.setattr(mgr, "_is_linux", lambda: True)
    monkeypatch.setattr(mgr, "_ensure_vpn_app_user", lambda: None)
    monkeypatch.setattr(
        "core.vpn.shutil.which",
        lambda name: "/usr/bin/" + name if name in {"setpriv", "unshare"} else None,
    )
    # /run is not the test's to write; the config-dir fallback must be used.
    original_mkdir = Path.mkdir

    def mkdir(self, mode=0o777, parents=False, exist_ok=False):
        if str(self) == "/run/amm-vpn":
            raise OSError("no /run")
        return original_mkdir(self, mode=mode, parents=parents, exist_ok=exist_ok)

    monkeypatch.setattr(Path, "mkdir", mkdir)
    wrapped = mgr.wrap_torrent_command(["qbittorrent-nox"])
    assert wrapped[:6] == [
        "/usr/bin/unshare",
        "--mount",
        "--propagation",
        "private",
        "--",
        "sh",
    ]
    resolv = tmp_path / "config" / "vpn" / ".run" / "resolv.tunneled.conf"
    text = resolv.read_text(encoding="utf-8")
    assert text.startswith(
        "nameserver 127.0.0.153\nnameserver 1.1.1.1\nnameserver 9.9.9.9\n"
    )
    assert "single-request-reopen" in text
    assert str(resolv) in wrapped
    assert "qbittorrent-nox" in wrapped
    assert f"--reuid={VPN_APP_UID}" in wrapped
    from core.vpn import unwrap_isolation_command

    assert unwrap_isolation_command(wrapped) == ["qbittorrent-nox"]


def test_vpn_wrap_fails_closed_without_setpriv(tmp_path: Path, monkeypatch):
    from core.vpn import unwrap_isolation_command

    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        vpn_enabled=True,
        vpn_protocol="wireguard",
    )
    mgr = VpnManager(cfg)
    monkeypatch.setattr(mgr, "_is_linux", lambda: True)
    monkeypatch.setattr("core.vpn.shutil.which", lambda name: None)
    try:
        mgr.wrap_torrent_command(["qbittorrent-nox"])
        raise AssertionError("expected VpnIsolationError")
    except VpnIsolationError:
        pass

    bare = unwrap_isolation_command(
        [
            "setpriv",
            f"--reuid={VPN_APP_UID}",
            "--regid=1000",
            "--clear-groups",
            "--",
            "env",
            "HOME=/tmp/ammvpn",
            "USER=ammvpn",
            "/config/apps/qbittorrent/qbittorrent-nox",
            "--webui-port=8081",
        ]
    )
    assert bare[0].endswith("qbittorrent-nox")
    assert bare[-1] == "--webui-port=8081"


def test_uid_routing_applies_ipv6_blackhole_and_output_ks(tmp_path: Path, monkeypatch):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        vpn_enabled=True,
        vpn_protocol="wireguard",
    )
    mgr = VpnManager(cfg)
    calls: list[list[str]] = []

    def fake_ip(args):
        calls.append(list(args))
        from subprocess import CompletedProcess

        return CompletedProcess(["ip", *args], 0, "", "")

    def fake_iptables(args):
        calls.append(["iptables", *args])
        from subprocess import CompletedProcess

        return CompletedProcess(["iptables", *args], 0, "", "")

    monkeypatch.setattr(mgr, "_main_tunnel_interface_names", lambda: ["wg0"])
    monkeypatch.setattr(mgr, "_house_interface", lambda: "eth0")
    mgr._active_wg_conf = tmp_path / "wg0.conf"
    mgr._active_wg_conf.write_text("[Peer]\nEndpoint = 203.0.113.5:51820\n")
    monkeypatch.setattr(mgr, "_ip", fake_ip)
    monkeypatch.setattr(mgr, "_host_iptables", fake_iptables)
    monkeypatch.setattr(mgr, "_host_ip6tables", fake_iptables)
    assert mgr._apply_uid_wireguard_routing() is None
    flat = [" ".join(c) for c in calls]
    assert "route replace blackhole default metric 32766 table 200" in flat
    assert "route replace default dev wg0 metric 1 table 200" in flat
    assert any("uidrange" in row and "blackhole" in row and "-6" in row for row in flat)
    assert any("AMM-UID-KS" in row and "owner" in row for row in flat)
    assert any("REJECT" in row for row in flat)
    # Replies to connections that came in from the house side (published WebUI
    # ports) must leave the way they came in instead of vanishing into the tunnel.
    assert any(
        "mangle" in row
        and "PREROUTING" in row
        and "-i eth0" in row
        and "CONNMARK --set-mark 0x2a" in row
        for row in flat
    )
    assert any(
        "mangle" in row and "OUTPUT" in row and "--restore-mark" in row for row in flat
    )
    assert any(row.startswith("rule add fwmark 0x2a lookup main") for row in flat)
    ks_rows = [row for row in flat if "AMM-UID-KS" in row]
    reply_ok = next(
        i for i, row in enumerate(ks_rows) if "connmark --mark 0x2a -j RETURN" in row
    )
    reject = next(i for i, row in enumerate(ks_rows) if "REJECT" in row)
    assert reply_ok < reject
    # Kernel WireGuard attributes the encrypted UDP packets to the inner socket's
    # owner, so the kill switch must let the VPN UID reach the endpoint itself.
    endpoint_ok = next(
        i
        for i, row in enumerate(ks_rows)
        if "-p udp -d 203.0.113.5 --dport 51820 -j RETURN" in row
    )
    assert endpoint_ok < reject


def test_uid_route_pins_tunnel_source_address(tmp_path: Path, monkeypatch):
    mgr = VpnManager(Settings(config_dir=tmp_path / "config"))
    calls: list[list[str]] = []

    def fake_ip(args):
        calls.append(list(args))
        from subprocess import CompletedProcess

        return CompletedProcess(["ip", *args], 0, "", "")

    monkeypatch.setattr(mgr, "_main_tunnel_interface_names", lambda: ["wg0"])
    monkeypatch.setattr(mgr, "_house_interface", lambda: "eth0")
    monkeypatch.setattr(mgr, "_ip", fake_ip)
    monkeypatch.setattr(mgr, "_host_iptables", fake_ip)
    monkeypatch.setattr(mgr, "_host_ip6tables", fake_ip)
    monkeypatch.setattr(mgr, "_apply_uid_ipv6_blackhole", lambda: None)
    monkeypatch.setattr(mgr, "_apply_uid_reply_routing", lambda: None)
    monkeypatch.setattr(mgr, "_apply_uid_output_kill_switch", lambda iface: None)
    monkeypatch.setattr(mgr, "_apply_uid_dns_redirect", lambda: None)
    mgr._active_wg_conf = tmp_path / "wg0.conf"
    mgr._active_wg_conf.write_text("[Interface]\nAddress = 10.64.0.8/32\n")
    assert mgr._apply_uid_wireguard_routing() is None
    assert calls[0] == [
        "route",
        "replace",
        "blackhole",
        "default",
        "metric",
        "32766",
        "table",
        "200",
    ]
    assert calls[1] == [
        "route",
        "replace",
        "default",
        "dev",
        "wg0",
        "src",
        "10.64.0.8",
        "metric",
        "1",
        "table",
        "200",
    ]


def test_uid_route_stays_up_when_blackhole_is_rejected(tmp_path: Path, monkeypatch):
    mgr = VpnManager(Settings(config_dir=tmp_path / "config"))
    calls: list[list[str]] = []

    def fake_ip(args):
        calls.append(list(args))
        from subprocess import CompletedProcess

        code = 2 if args[:3] == ["route", "replace", "blackhole"] else 0
        return CompletedProcess(["ip", *args], code, "", "Operation not supported")

    monkeypatch.setattr(mgr, "_main_tunnel_interface_names", lambda: ["wg0"])
    monkeypatch.setattr(mgr, "_house_interface", lambda: "eth0")
    monkeypatch.setattr(mgr, "_ip", fake_ip)
    monkeypatch.setattr(mgr, "_host_iptables", fake_ip)
    monkeypatch.setattr(mgr, "_host_ip6tables", fake_ip)
    monkeypatch.setattr(mgr, "_apply_uid_ipv6_blackhole", lambda: None)
    monkeypatch.setattr(mgr, "_apply_uid_reply_routing", lambda: None)
    monkeypatch.setattr(mgr, "_apply_uid_output_kill_switch", lambda iface: None)
    monkeypatch.setattr(mgr, "_apply_uid_dns_redirect", lambda: None)
    mgr._active_wg_conf = tmp_path / "wg0.conf"
    mgr._active_wg_conf.write_text("[Interface]\nPrivateKey = aa\n")
    assert mgr._apply_uid_wireguard_routing() is None
    flat = [" ".join(c) for c in calls]
    assert "route replace default dev wg0 metric 1 table 200" in flat


@pytest.mark.parametrize(
    ("profile", "expected", "fail_endpoint_rule"),
    [
        pytest.param(
            "[Peer]\nEndpoint = 203.0.113.5:51820\n"
            "[Peer]\nEndpoint = 198.51.100.7:1194\n"
            "remote 192.0.2.9 443\nEndpoint = [2001:db8::1]:51820\n"
            "Endpoint = unresolved.example:51820\n",
            [("203.0.113.5", "51820"), ("198.51.100.7", "1194")],
            False,
            id="only-exact-ipv4-peer-pairs",
        ),
        pytest.param(
            "remote 192.0.2.9 443\nEndpoint = [2001:db8::1]:51820\n"
            "Endpoint = unresolved.example:51820\nEndpoint = 203.0.113.5:0\n",
            [],
            False,
            id="no-valid-wireguard-endpoint",
        ),
        pytest.param(
            "Endpoint = 203.0.113.5:51820\n",
            [("203.0.113.5", "51820")],
            True,
            id="allow-rule-fails-closed",
        ),
    ],
)
def test_uid_kill_switch_limits_endpoint_rules(
    tmp_path: Path, monkeypatch, profile, expected, fail_endpoint_rule, caplog
):
    mgr = VpnManager(Settings(config_dir=tmp_path / "config"))
    mgr._active_wg_conf = tmp_path / "wg0.conf"
    mgr._active_wg_conf.write_text(profile)
    calls = {4: [], 6: []}

    def firewall(family, args):
        calls[family].append(args)
        failed = fail_endpoint_rule and "--dport" in args
        return subprocess.CompletedProcess(
            args, int(failed), "", "endpoint denied" if failed else ""
        )

    monkeypatch.setattr(mgr, "_host_iptables", lambda args: firewall(4, args))
    monkeypatch.setattr(mgr, "_host_ip6tables", lambda args: firewall(6, args))
    mgr._apply_uid_output_kill_switch("wg0")

    assert [args for args in calls[4] if "--dport" in args] == [
        ["-A", "AMM-UID-KS", "-p", "udp", "-d", host, "--dport", port, "-j", "RETURN"]
        for host, port in expected
    ]
    assert not any("--dport" in args for args in calls[6])
    for rules in calls.values():
        reject = next(i for i, args in enumerate(rules) if "REJECT" in args)
        assert all(i < reject for i, args in enumerate(rules) if "--dport" in args)
    if fail_endpoint_rule:
        assert "Could not allow WireGuard endpoint" in caplog.text


@pytest.mark.parametrize("runtime_path", [None, "missing.conf", "."])
def test_uid_kill_switch_without_readable_runtime_config(
    tmp_path: Path, monkeypatch, runtime_path
):
    mgr = VpnManager(Settings(config_dir=tmp_path / "config"))
    mgr.config_path.parent.mkdir(parents=True, exist_ok=True)
    mgr.config_path.write_text("Endpoint = 203.0.113.5:51820\n")
    mgr._active_wg_conf = tmp_path / runtime_path if runtime_path is not None else None
    calls = []

    def firewall(args):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(mgr, "_host_iptables", firewall)
    monkeypatch.setattr(mgr, "_host_ip6tables", firewall)
    mgr._apply_uid_output_kill_switch("wg0")
    assert not any("--dport" in args for args in calls)
    assert sum("REJECT" in args for args in calls) == 2


def test_uid_dns_redirect_only_targets_vpn_uid(tmp_path: Path, monkeypatch):
    mgr = VpnManager(Settings(config_dir=tmp_path / "config"))
    calls: list[list[str]] = []

    def firewall(args):
        calls.append(args)
        code = 1 if "-C" in args else 0
        return subprocess.CompletedProcess(args, code, "", "")

    monkeypatch.setattr(mgr, "_host_iptables", firewall)
    mgr._apply_uid_dns_redirect()
    flat = [" ".join(args) for args in calls]
    local_udp = " ".join(
        [
            "-t",
            "nat",
            "-A",
            "AMM-UID-DNS",
            "-d",
            "127.0.0.0/8",
            "-p",
            "udp",
            "--dport",
            "53",
            "-j",
            "DNAT",
            "--to-destination",
            "1.1.1.1:53",
        ]
    )
    assert local_udp in flat
    cache_return = "-t nat -A AMM-UID-DNS -d 127.0.0.153/32 -j RETURN"
    assert cache_return in flat
    assert flat.index(cache_return) < flat.index(local_udp)
    assert any("-d 198.18.0.0/15" in row and "--dport 53" in row for row in flat)
    assert not any(
        row.startswith("-t nat -A AMM-UID-DNS -p ") and "-d " not in row for row in flat
    )
    assert (
        f"-t nat -I OUTPUT 1 -m owner --uid-owner {VPN_APP_UID} -j AMM-UID-DNS" in flat
    )
    assert not any(row.startswith("-A ") or row.startswith("-I ") for row in flat)

    mgr._clear_uid_dns_redirect()
    cleared = [" ".join(args) for args in calls]
    assert (
        f"-t nat -D OUTPUT -m owner --uid-owner {VPN_APP_UID} -j AMM-UID-DNS" in cleared
    )
    assert "-t nat -X AMM-UID-DNS" in cleared


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("203.0.113.5:1", ("203.0.113.5", 1)),
        ("203.0.113.5:65535", ("203.0.113.5", 65535)),
        ("203.0.113.5:51820 # comment", ("203.0.113.5", 51820)),
        ("[2001:db8::1]:51820", ("2001:db8::1", 51820)),
        ("203.0.113.5:0", None),
        ("203.0.113.5:65536", None),
        ("203.0.113.5:invalid", None),
        (":51820", None),
        ("", None),
    ],
)
def test_parse_wireguard_endpoint_ports(value, expected):
    from core.vpn import parse_wireguard_endpoint

    assert parse_wireguard_endpoint(f"Endpoint = {value}\n") == expected


def test_main_tunnel_interface_names_does_not_cache_empty(tmp_path: Path, monkeypatch):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        vpn_enabled=True,
        vpn_protocol="wireguard",
    )
    mgr = VpnManager(cfg)
    calls = {"n": 0}

    def fake_discover():
        calls["n"] += 1
        return [] if calls["n"] == 1 else ["wg0"]

    monkeypatch.setattr(mgr, "_discover_main_tunnel_interfaces", fake_discover)
    assert mgr._main_tunnel_interface_names() == []
    assert mgr._main_tunnel_interface_names() == ["wg0"]
    assert calls["n"] == 2
    # Positive result is cached.
    assert mgr._main_tunnel_interface_names() == ["wg0"]
    assert calls["n"] == 2


def test_vpn_kill_switch_blocks_tunneled_apps_when_vpn_is_on(
    tmp_path: Path, monkeypatch
):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        vpn_enabled=True,
        vpn_enforce=False,
    )
    mgr = VpnManager(cfg)
    monkeypatch.setattr(mgr, "_is_linux", lambda: True)
    monkeypatch.setattr(mgr, "_netns_exists", lambda: False)
    monkeypatch.setattr(mgr, "_tunnel_up", lambda: False)
    for name in VPN_TUNNELED_APPS:
        try:
            mgr.assert_can_start_tunneled_app(name)
            raise AssertionError(f"expected kill switch for {name}")
        except VpnIsolationError:
            pass
    mgr.assert_can_start_tunneled_app("sabnzbd")
    assert "flaresolverr" in VPN_TUNNELED_APPS
    assert mgr.status()["kill_switch"] is True
    assert mgr.tunneled_apps_allowed() is False


def test_tunneled_apps_allowed_when_vpn_off_or_tunnel_up(tmp_path: Path, monkeypatch):
    off = VpnManager(
        Settings(
            config_dir=tmp_path / "config",
            download_dir=tmp_path / "dl",
            media_dir=tmp_path / "media",
            vpn_enabled=False,
        )
    )
    assert off.tunneled_apps_allowed() is True
    for name in VPN_TUNNELED_APPS:
        off.assert_can_start_tunneled_app(name)
    assert off.wrap_isolated_command(["qbittorrent-nox"]) == ["qbittorrent-nox"]
    mgr = VpnManager(
        Settings(
            config_dir=tmp_path / "config",
            download_dir=tmp_path / "dl",
            media_dir=tmp_path / "media",
            vpn_enabled=True,
        )
    )
    monkeypatch.setattr(mgr, "_is_linux", lambda: True)
    monkeypatch.setattr(mgr, "_netns_exists", lambda: True)
    monkeypatch.setattr(mgr, "_tunnel_up", lambda: True)
    assert mgr.tunneled_apps_allowed() is True


def test_kill_switch_lifts_when_vpn_switch_turns_off(tmp_path: Path, monkeypatch):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        vpn_enabled=True,
    )
    mgr = VpnManager(cfg)
    monkeypatch.setattr(mgr, "_is_linux", lambda: True)
    monkeypatch.setattr(mgr, "_netns_exists", lambda: False)
    monkeypatch.setattr(mgr, "_tunnel_up", lambda: False)
    for name in VPN_TUNNELED_APPS:
        try:
            mgr.assert_can_start_tunneled_app(name)
            raise AssertionError(f"expected block for {name}")
        except VpnIsolationError:
            pass
    cfg.vpn_enabled = False
    assert mgr.tunneled_apps_allowed() is True
    assert mgr.status()["kill_switch"] is False
    for name in VPN_TUNNELED_APPS:
        mgr.assert_can_start_tunneled_app(name)
    assert mgr.wrap_isolated_command(["prowlarr"]) == ["prowlarr"]


@pytest.mark.asyncio
async def test_enforce_vpn_isolation_stops_qbittorrent(monkeypatch):
    from unittest.mock import MagicMock

    from core.integrations import lifecycle as lifecycle_mod

    stopped: list[str] = []
    supervisor = MagicMock()
    supervisor.status.side_effect = lambda name: MagicMock(
        value="running" if name == "qbittorrent" else "stopped"
    )

    async def fake_stop(name: str) -> None:
        stopped.append(name)

    supervisor.stop = fake_stop
    catalog = MagicMock()
    catalog.has.return_value = False
    monkeypatch.setattr(
        lifecycle_mod.vpn_manager, "tunneled_apps_allowed", lambda: False
    )
    monkeypatch.setattr(
        lifecycle_mod.ProcessSupervisor, "get", staticmethod(lambda: supervisor)
    )
    monkeypatch.setattr("applications.catalog.ApplicationCatalog", lambda: catalog)

    result = await lifecycle_mod.enforce_vpn_isolation()
    assert result == ["qbittorrent"]
    assert stopped == ["qbittorrent"]


@pytest.mark.asyncio
async def test_enforce_vpn_isolation_noop_when_allowed(monkeypatch):
    from core.integrations.lifecycle import enforce_vpn_isolation

    monkeypatch.setattr(
        "core.integrations.lifecycle.vpn_manager.tunneled_apps_allowed",
        lambda: True,
    )
    assert await enforce_vpn_isolation() == []


def test_save_vpn_config_text_writes_default_path(tmp_path: Path):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
    )
    dest = save_vpn_config_text(
        cfg,
        "client\ndev tun\nremote vpn.example 1194\n",
        protocol="openvpn",
    )
    assert dest == cfg.config_dir / "vpn" / "client.ovpn"
    assert dest.is_file()
    assert "remote vpn.example" in dest.read_text(encoding="utf-8")


def test_parse_vpn_dns_from_wireguard_and_openvpn():
    assert parse_vpn_dns_servers("DNS = 10.2.0.1, 10.2.0.2\n") == [
        "10.2.0.1",
        "10.2.0.2",
    ]
    assert parse_vpn_dns_servers("dhcp-option DNS 103.86.96.100\n") == ["103.86.96.100"]
    assert parse_vpn_dns_servers("[Interface]\nPrivateKey = x\n") == []
    assert parse_vpn_underlay_hosts("Endpoint = 203.0.113.10:51820\n") == [
        "203.0.113.10"
    ]
    assert parse_vpn_underlay_hosts("remote 198.51.100.8 1194\n") == ["198.51.100.8"]
    assert parse_vpn_underlay_hosts("Endpoint = vpn.example.com:51820\n") == [
        "vpn.example.com"
    ]


def test_rewrite_wireguard_endpoints_pins_hostname():
    text = "[Peer]\nPublicKey = abc\nEndpoint = vpn.example.com:51820\nAllowedIPs = 0.0.0.0/0\n"
    out = rewrite_wireguard_endpoints(text, {"vpn.example.com": "203.0.113.9"})
    assert "Endpoint = 203.0.113.9:51820" in out
    assert "vpn.example.com" not in out


def test_ensure_wireguard_table_off_inserts_and_replaces():
    added = ensure_wireguard_table_off(
        "[Interface]\nPrivateKey = x\nAddress = 10.0.0.2/32\n\n[Peer]\n"
    )
    assert "Table = off" in added
    assert added.index("Table = off") < added.index("[Peer]")
    replaced = ensure_wireguard_table_off("[Interface]\nTable = auto\nPrivateKey = x\n")
    assert "Table = auto" not in replaced
    assert "Table = off" in replaced
    assert replaced.count("Table =") == 1


def test_ensure_wireguard_persistent_keepalive_inserts_and_normalizes():
    added = ensure_wireguard_persistent_keepalive(
        "[Interface]\nPrivateKey = x\n\n[Peer]\nPublicKey = y\nEndpoint = 1.2.3.4:51820\n"
    )
    assert "PersistentKeepalive = 25" in added
    assert added.index("[Peer]") < added.index("PersistentKeepalive = 25")
    replaced = ensure_wireguard_persistent_keepalive(
        "[Peer]\nPublicKey = y\nPersistentKeepalive = 10\n",
        interval=25,
    )
    assert "PersistentKeepalive = 10" not in replaced
    assert "PersistentKeepalive = 25" in replaced
    assert replaced.count("PersistentKeepalive") == 1


def test_bootstrap_ips_are_underlay_endpoints_only(tmp_path: Path, monkeypatch):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        vpn_enabled=True,
    )
    mgr = VpnManager(cfg)
    monkeypatch.setattr(mgr, "_underlay_ips", lambda: ["203.0.113.10"])
    ips = mgr._bootstrap_ips()
    assert ips == ["203.0.113.10"]
    assert "1.1.1.1" not in ips
    assert "9.9.9.9" not in ips


def test_dns_for_netns_prefers_profile_then_public_fallback(
    tmp_path: Path, monkeypatch
):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        vpn_enabled=True,
    )
    mgr = VpnManager(cfg)
    monkeypatch.setattr(
        mgr, "_profile_dns_servers", lambda: ["10.64.0.1", "127.0.0.11"]
    )
    servers = mgr._dns_for_netns()
    assert servers[0] == "10.64.0.1"
    assert "127.0.0.11" not in servers
    assert "1.1.1.1" in servers
    assert "9.9.9.9" in servers


def test_wireguard_covers_default_route_and_sanitize():
    from core.vpn import (
        parse_wireguard_endpoint,
        parse_wireguard_tunnel_address,
        rewrite_wireguard_endpoint_host_port,
        sanitize_wireguard_runtime,
        wireguard_covers_default_route,
    )

    full = (
        "[Interface]\nPrivateKey = x\nAddress = 10.64.1.2/32\nDNS = 1.1.1.1\n"
        "PostUp = iptables -A FORWARD -j ACCEPT\n\n"
        "[Peer]\nEndpoint = vpn.example:51820\nAllowedIPs = 0.0.0.0/0, ::/0\n"
    )
    assert wireguard_covers_default_route(full)
    assert parse_wireguard_tunnel_address(full) == "10.64.1.2"
    assert parse_wireguard_endpoint(full) == ("vpn.example", 51820)
    relayed = rewrite_wireguard_endpoint_host_port(full, "10.200.200.1", 51820)
    assert "Endpoint = 10.200.200.1:51820" in relayed
    cleaned = sanitize_wireguard_runtime(full)
    assert "DNS" not in cleaned
    assert "PostUp" not in cleaned
    assert "AllowedIPs" in cleaned
    assert not wireguard_covers_default_route("[Peer]\nAllowedIPs = 10.0.0.0/8\n")


def test_vpn_endpoint_relay_forwards_datagrams():
    import socket
    import threading
    import time
    from core.vpn_relay import WgEndpointRelay

    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind(("127.0.0.1", 0))
    server_port = server.getsockname()[1]
    got: dict[str, bytes] = {}

    def serve() -> None:
        data, addr = server.recvfrom(256)
        got["data"] = data
        got["addr"] = addr[0].encode()
        server.sendto(b"pong", addr)

    threading.Thread(target=serve, daemon=True).start()

    listen = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    listen.bind(("127.0.0.1", 0))
    listen_port = listen.getsockname()[1]
    listen.close()

    relay = WgEndpointRelay()
    assert relay.ensure(
        listen_host="127.0.0.1",
        listen_port=listen_port,
        dest_host="127.0.0.1",
        dest_port=server_port,
    )
    client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    client.settimeout(3)
    client.sendto(b"ping", ("127.0.0.1", listen_port))
    reply, _ = client.recvfrom(256)
    assert reply == b"pong"
    time.sleep(0.05)
    assert got.get("data") == b"ping"
    client.close()
    relay.stop()
    server.close()


def test_write_netns_resolv_is_idempotent(tmp_path: Path, monkeypatch):
    import os

    resolv = tmp_path / "resolv.conf"
    writes = {"n": 0}
    real_replace = os.replace

    def counting_replace(src, dst):
        writes["n"] += 1
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", counting_replace)

    def write_resolv(servers: list[str]) -> None:
        content = "".join(f"nameserver {item}\n" for item in servers)
        if resolv.is_file() and resolv.read_text(encoding="utf-8") == content:
            return
        tmp = resolv.with_name(resolv.name + ".tmp")
        tmp.write_text(content, encoding="utf-8")
        os.replace(tmp, resolv)

    write_resolv(["1.1.1.1"])
    write_resolv(["1.1.1.1"])
    assert writes["n"] == 1
    assert resolv.read_text(encoding="utf-8") == "nameserver 1.1.1.1\n"


def test_ensure_tun_device_skips_non_linux(tmp_path: Path):
    missing = tmp_path / "net" / "tun"
    assert ensure_tun_device(missing, linux=False) is None
    assert not missing.exists()


def test_ensure_tun_device_creates_missing_node(tmp_path: Path, monkeypatch):
    node = tmp_path / "net" / "tun"
    created: list[Path] = []

    def fake_mknod(path, mode, dev):
        created.append(Path(path))
        Path(path).write_bytes(b"")

    monkeypatch.setattr("core.vpn.os.mknod", fake_mknod)
    monkeypatch.setattr("core.vpn._tun_node_ready", lambda path: Path(path).is_file())

    assert ensure_tun_device(node, linux=True) is None
    assert created == [node]
    assert node.is_file()


def test_ensure_tun_device_explains_missing_device_access(tmp_path: Path, monkeypatch):
    node = tmp_path / "net" / "tun"

    def fail_mknod(path, mode, dev):
        raise OSError(1, "Operation not permitted")

    monkeypatch.setattr("core.vpn.os.mknod", fail_mknod)
    text = ensure_tun_device(node, linux=True)
    assert text is not None
    assert "c 10:200 rwm" in text


def test_vpn_start_failure_explains_missing_wireguard_interface():
    text = vpn_start_failure_detail(
        1,
        "[#] ip link add wg0 type wireguard\nError: Unknown device type.\n"
        '[#] ip link delete dev wg0\nCannot find device "wg0"\n',
        "",
    )
    assert "/dev/net/tun" in text
    assert "privileged: true" in text


def test_vpn_start_failure_explains_missing_wireguard_go():
    text = vpn_start_failure_detail(127, "", "")
    assert "wireguard-go" in text
    assert "OpenVPN" in text


def test_kernel_wireguard_skips_userspace_binary():
    assert (
        wireguard_userspace_binary(kernel_module=True, go_bin="/usr/bin/wireguard-go")
        is None
    )
    assert (
        wireguard_userspace_binary(kernel_module=False, go_bin="/usr/bin/wireguard-go")
        == "/usr/bin/wireguard-go"
    )
    assert wireguard_userspace_binary(kernel_module=False, go_bin=None) is None


def test_vpn_start_failure_explains_missing_resolvconf():
    text = vpn_start_failure_detail(
        127,
        "[#] resolvconf -a wg0 -m 0 -x\n/usr/bin/wg-quick: line 32: resolvconf: command not found\n",
        "",
    )
    assert "resolvconf" in text.lower()
    assert "DNS" in text


def test_vpn_start_failure_explains_nft_iptables_restore():
    text = vpn_start_failure_detail(
        1,
        "[#] iptables-restore -n\niptables-restore v1.8.9 (nf_tables): "
        "Could not fetch rule set generation id: Invalid argument\n",
        "",
    )
    assert "Table = off" in text
    assert "iptables-restore" in text.lower()


def test_host_veth_guard_allows_established_webui_replies(tmp_path: Path, monkeypatch):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        vpn_enabled=True,
    )
    mgr = VpnManager(cfg)
    calls: list[list[str]] = []
    monkeypatch.setattr(mgr, "_underlay_ips", lambda: [])

    def fake_iptables(args: list[str]) -> subprocess.CompletedProcess[str]:
        calls.append(list(args))
        return subprocess.CompletedProcess(args, 1, "", "")

    monkeypatch.setattr(mgr, "_host_iptables", fake_iptables)
    mgr._apply_host_veth_guard()
    blob = " ".join(" ".join(item) for item in calls)
    assert "ESTABLISHED,RELATED" in blob
    assert any(item[:3] == ["-I", "FORWARD", "1"] for item in calls)


def test_forward_local_ports_starts_webui_proxy(tmp_path: Path, monkeypatch):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        vpn_enabled=True,
    )
    mgr = VpnManager(cfg)
    calls: list[list[str]] = []
    monkeypatch.setattr(
        mgr, "_webui_ports", lambda: {"qbittorrent": 8081, "prowlarr": 9696}
    )
    monkeypatch.setattr(
        "core.vpn.vpn_webui_proxy.ensure",
        lambda ports, dest_host="10.200.200.2": [8081, 9696],
    )
    monkeypatch.setattr(
        "core.vpn.subprocess.run",
        lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""),
    )

    def fake_iptables(args: list[str]) -> subprocess.CompletedProcess[str]:
        calls.append(list(args))
        return subprocess.CompletedProcess(args, 1, "", "")

    monkeypatch.setattr(mgr, "_host_iptables", fake_iptables)
    mgr._forward_local_ports()
    blob = " ".join(" ".join(item) for item in calls)
    assert "FORWARD" in blob
    assert "10.200.200.2" in blob


def test_forward_local_ports_dnat_fallback_when_proxy_fails(
    tmp_path: Path, monkeypatch
):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        vpn_enabled=True,
    )
    mgr = VpnManager(cfg)
    calls: list[list[str]] = []
    monkeypatch.setattr(
        mgr, "_webui_ports", lambda: {"qbittorrent": 8081, "prowlarr": 9696}
    )
    monkeypatch.setattr(
        "core.vpn.vpn_webui_proxy.ensure", lambda ports, dest_host="10.200.200.2": []
    )
    monkeypatch.setattr(
        "core.vpn.shutil.which",
        lambda name: "/sbin/iptables" if name == "iptables" else None,
    )
    monkeypatch.setattr(
        "core.vpn.subprocess.run",
        lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""),
    )

    def fake_iptables(args: list[str]) -> subprocess.CompletedProcess[str]:
        calls.append(list(args))
        return subprocess.CompletedProcess(args, 1, "", "")

    monkeypatch.setattr(mgr, "_host_iptables", fake_iptables)
    mgr._forward_local_ports()
    blob = " ".join(" ".join(item) for item in calls)
    assert "PREROUTING" in blob
    assert "127.0.0.1" in blob
    assert "8081" in blob
    assert "9696" in blob
    assert "MASQUERADE" in blob


def test_vpn_webui_proxy_forwards_bytes():
    import socket
    import threading
    import time
    from core.vpn_proxy import VpnWebUiProxy

    backend = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    backend.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    backend.bind(("127.0.0.1", 0))
    backend.listen(1)
    backend_port = backend.getsockname()[1]
    received: dict[str, bytes] = {}

    def accept_backend() -> None:
        conn, _ = backend.accept()
        received["data"] = conn.recv(64)
        conn.sendall(b"pong")
        conn.close()

    threading.Thread(target=accept_backend, daemon=True).start()

    proxy = VpnWebUiProxy()
    listen_port = None
    for _ in range(20):
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("127.0.0.1", 0))
        candidate = probe.getsockname()[1]
        probe.close()
        time.sleep(0.02)
        if proxy.ensure({candidate: backend_port}, dest_host="127.0.0.1") == [
            candidate
        ]:
            listen_port = candidate
            break
    assert listen_port is not None
    assert listen_port in proxy.listening_ports()

    client = socket.create_connection(("127.0.0.1", listen_port), timeout=3)
    client.sendall(b"ping")
    assert client.recv(64) == b"pong"
    client.close()
    proxy.stop_all()
    assert proxy.listening_ports() == []
    assert received.get("data") == b"ping"
    backend.close()


def test_stale_netns_file_is_not_ready(tmp_path: Path, monkeypatch):
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        vpn_enabled=True,
    )
    mgr = VpnManager(cfg)
    bind = tmp_path / "amm-torrent"
    bind.write_text("", encoding="utf-8")
    monkeypatch.setattr(mgr, "_netns_bind_path", lambda: bind)
    monkeypatch.setattr(
        mgr,
        "_ip",
        lambda args: subprocess.CompletedProcess(
            args, 1, "", "Peer netns reference is invalid."
        ),
    )
    assert mgr._netns_exists() is False


def test_persisted_vpn_enabled_beats_compose_env(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AMM_VPN_ENABLED", "false")
    monkeypatch.setenv("AMM_VPN_ENFORCE", "false")
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        vpn_enabled=False,
        vpn_enforce=False,
    )
    cfg.initialise()
    cfg.vpn_enabled = True
    cfg.vpn_enforce = True
    cfg.save()
    reloaded = Settings(
        config_dir=cfg.config_dir,
        download_dir=cfg.download_dir,
        media_dir=cfg.media_dir,
        vpn_enabled=False,
        vpn_enforce=False,
    )
    reloaded.initialise()
    assert reloaded.vpn_enabled is True
    assert reloaded.vpn_enforce is True


def test_persisted_cloudflare_tunnel_enabled_beats_compose_env(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("AMM_CLOUDFLARE_TUNNEL_ENABLED", "false")
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        cloudflare_tunnel_enabled=False,
    )
    cfg.initialise()
    cfg.cloudflare_tunnel_enabled = True
    cfg.save()
    reloaded = Settings(
        config_dir=cfg.config_dir,
        download_dir=cfg.download_dir,
        media_dir=cfg.media_dir,
        cloudflare_tunnel_enabled=False,
    )
    reloaded.initialise()
    assert reloaded.cloudflare_tunnel_enabled is True


def test_flaresolverr_start_command_wraps_on_linux(tmp_path: Path, monkeypatch):
    from applications.community import FlaresolverrApp
    from core import vpn as vpn_mod

    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        vpn_enabled=True,
        vpn_protocol="wireguard",
    )
    mgr = VpnManager(cfg)
    monkeypatch.setattr(mgr, "_is_linux", lambda: True)
    monkeypatch.setattr(mgr, "_ensure_vpn_app_user", lambda: None)
    monkeypatch.setattr(
        "core.vpn.shutil.which",
        lambda name: "/usr/bin/setpriv" if name == "setpriv" else None,
    )
    monkeypatch.setattr(vpn_mod, "vpn_manager", mgr)
    app = FlaresolverrApp(base_config_dir=tmp_path, base_install_dir=tmp_path)
    exe = tmp_path / "flaresolverr"
    exe.write_text("x", encoding="utf-8")
    exe.chmod(0o755)
    cmd = app.build_start_command(exe)
    assert cmd[:4] == [
        "setpriv",
        f"--reuid={VPN_APP_UID}",
        f"--regid={cfg.pgid}",
        "--clear-groups",
    ]


def test_qbittorrent_start_command_not_netns_on_non_linux(tmp_path: Path):
    app = QBittorrentApp(base_config_dir=tmp_path, base_install_dir=tmp_path)
    exe = tmp_path / "qbittorrent-nox"
    exe.write_text("x", encoding="utf-8")
    exe.chmod(0o755)
    cmd = app.build_start_command(exe)
    assert "qbittorrent-nox" in cmd[-4] or str(exe) == cmd[0]


def test_trusted_proxy_setting(tmp_path: Path):
    cfg = Settings(
        config_dir=tmp_path / "c",
        download_dir=tmp_path / "d",
        media_dir=tmp_path / "m",
        trusted_proxies="10.0.0.1,10.0.0.2",
        root_path="/amm",
    )
    assert "10.0.0.1" in cfg.trusted_proxies
    assert cfg.root_path == "/amm"
    serial = cfg.as_serialisable_dict()
    assert serial["vpn_enabled"] is False


def test_reclaim_clearnet_spares_vpn_uid_processes(tmp_path: Path, monkeypatch):
    """Isolation must not SIGTERM correctly setpriv-wrapped apps (crash-loop bug)."""
    from types import SimpleNamespace

    import psutil

    from core.vpn import VpnManager

    exe = tmp_path / "apps" / "qbittorrent" / "qbittorrent-nox"
    exe.parent.mkdir(parents=True)
    exe.write_text("#!/bin/sh\n", encoding="utf-8")
    exe.chmod(0o755)

    plugin = SimpleNamespace(
        is_installed=lambda: True,
        executable_path=lambda: exe,
    )

    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        vpn_enabled=True,
        vpn_protocol="wireguard",
    )
    mgr = VpnManager(cfg)
    monkeypatch.setattr(mgr, "uses_uid_isolation", lambda: True)
    monkeypatch.setattr(
        "applications.catalog.ApplicationCatalog.has",
        lambda self, name: name == "qbittorrent",
    )
    monkeypatch.setattr(
        "applications.catalog.ApplicationCatalog.get",
        lambda self, name: plugin,
    )

    class _Proc:
        def __init__(self, pid: int, uid: int, cmdline: list[str]) -> None:
            self.info = {
                "pid": pid,
                "cmdline": cmdline,
                "uids": SimpleNamespace(real=uid),
            }
            self.terminate_calls = 0

        def terminate(self) -> None:
            self.terminate_calls += 1

        def wait(self, timeout: float | None = None) -> None:
            return None

        def kill(self) -> None:
            return None

        def uids(self):
            return self.info["uids"]

    good = _Proc(
        4242, VPN_APP_UID, ["setpriv", f"--reuid={VPN_APP_UID}", "--", str(exe)]
    )
    bad = _Proc(4243, 1026, [str(exe), "--profile=/tmp"])

    monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: [good, bad])

    def _boom(cmd):
        raise AssertionError("UID-blind reclaim must not run from reclaim_clearnet")

    monkeypatch.setattr("core.supervisor.reclaim_leftover_processes", _boom)

    leaked = mgr.reclaim_clearnet_tunneled_processes()
    assert leaked == ["qbittorrent"]
    assert good.terminate_calls == 0
    assert bad.terminate_calls == 1


def test_house_interface_comes_from_the_main_default_route(tmp_path: Path, monkeypatch):
    from subprocess import CompletedProcess

    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
    )
    mgr = VpnManager(cfg)
    monkeypatch.setattr(
        mgr,
        "_ip",
        lambda args: CompletedProcess(
            ["ip", *args], 0, "default via 172.18.0.1 dev eth0 \n", ""
        ),
    )
    assert mgr._house_interface() == "eth0"
    monkeypatch.setattr(
        mgr, "_ip", lambda args: CompletedProcess(["ip", *args], 0, "", "")
    )
    assert mgr._house_interface() is None


@pytest.mark.parametrize(
    "escape",
    [
        "absolute",
        "traversal",
        "symlink",
        "root_symlink",
        "file_symlink",
        "root_itself",
        "null_byte",
        "backslash",
    ],
)
def test_vpn_upload_rejects_destinations_outside_managed_directory(tmp_path, escape):
    cfg = Settings(config_dir=tmp_path / "config")
    root = cfg.config_dir / "vpn"
    root.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    victim = outside / "profile.conf"
    victim.write_text("preserve")
    dest = str(victim) if escape == "absolute" else "../outside/profile.conf"
    if escape == "symlink":
        (root / "link").symlink_to(outside, target_is_directory=True)
        dest = str(root / "link" / "profile.conf")
    if escape == "root_symlink":
        root.rmdir()
        root.symlink_to(outside, target_is_directory=True)
        dest = None
    if escape == "file_symlink":
        (root / "wg0.conf").symlink_to(victim)
        dest = "wg0.conf"
    if escape == "root_itself":
        dest = str(root)
    if escape == "null_byte":
        dest = "wg0.conf\x00../../outside/profile.conf"
    if escape == "backslash":
        dest = "..\\outside\\profile.conf"
    original = cfg.vpn_config_path
    with pytest.raises(ValueError):
        save_vpn_config_text(cfg, "[Interface]\nPrivateKey = test\n", path=dest)
    assert victim.read_text() == "preserve"
    assert cfg.vpn_config_path == original
    assert not (cfg.config_dir / "outside").exists()


def test_vpn_upload_accepts_paths_inside_managed_directory(tmp_path):
    cfg = Settings(config_dir=tmp_path / "config")
    root = (cfg.config_dir / "vpn").resolve()
    profile = "[Interface]\nPrivateKey = test\n"
    assert save_vpn_config_text(cfg, profile) == root / "wg0.conf"
    assert (
        save_vpn_config_text(cfg, profile, path="nested/./home.conf")
        == root / "nested" / "home.conf"
    )
    absolute = root / "abs.conf"
    assert save_vpn_config_text(cfg, profile, path=str(absolute)) == absolute
    assert absolute.read_text().startswith("[Interface]")
    assert cfg.vpn_config_path == absolute
