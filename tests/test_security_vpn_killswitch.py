"""The VPN kill switch must fail closed and only bypass for WebUI replies."""

from __future__ import annotations

from pathlib import Path
from subprocess import CompletedProcess

import pytest

from core.settings import Settings
from core.vpn import VpnIsolationError, VpnManager


def _manager(
    tmp_path: Path, monkeypatch, *, blackhole: bool, owner: bool
) -> VpnManager:
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        vpn_enabled=True,
        vpn_protocol="wireguard",
    )
    mgr = VpnManager(cfg)
    table = "default dev wg0 metric 1\n" + (
        "blackhole default metric 32766\n" if blackhole else ""
    )

    def fake_ip(args):
        if args[:2] == ["route", "show"]:
            return CompletedProcess(args, 0, table, "")
        return CompletedProcess(args, 0, "", "")

    def fake_iptables(args):
        ok = owner or args[:1] != ["-C"]
        return CompletedProcess(args, 0 if ok else 1, "", "")

    monkeypatch.setattr(mgr, "_is_linux", lambda: True)
    monkeypatch.setattr(mgr, "uses_uid_isolation", lambda: True)
    monkeypatch.setattr(mgr, "tunneled_apps_allowed", lambda: True)
    monkeypatch.setattr(mgr, "prepare_tunneled_app", lambda name: None)
    monkeypatch.setattr(mgr, "_ip", fake_ip)
    monkeypatch.setattr(mgr, "_host_iptables", fake_iptables)
    return mgr


def test_start_gate_refuses_without_any_kill_switch(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("core.vpn_routing.time.sleep", lambda _s: None)
    mgr = _manager(tmp_path, monkeypatch, blackhole=False, owner=False)
    with pytest.raises(VpnIsolationError, match="kill switch"):
        mgr.assert_can_start_tunneled_app("qbittorrent")


def test_kill_switch_check_survives_one_failed_ip_call(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("core.vpn_routing.time.sleep", lambda _s: None)
    mgr = _manager(tmp_path, monkeypatch, blackhole=True, owner=False)
    real_ip = mgr._ip
    calls = {"n": 0}

    def flaky_ip(args):
        if args[:2] == ["route", "show"]:
            calls["n"] += 1
            if calls["n"] == 1:
                return CompletedProcess(args, 1, "", "timed out")
        return real_ip(args)

    monkeypatch.setattr(mgr, "_ip", flaky_ip)
    mgr.assert_can_start_tunneled_app("qbittorrent")
    assert calls["n"] == 2


@pytest.mark.parametrize(
    ("blackhole", "owner"), [(True, False), (False, True), (True, True)]
)
def test_start_gate_allows_when_one_kill_switch_works(
    tmp_path: Path, monkeypatch, blackhole, owner
):
    mgr = _manager(tmp_path, monkeypatch, blackhole=blackhole, owner=owner)
    mgr.assert_can_start_tunneled_app("qbittorrent")


def test_reply_mark_only_covers_webui_tcp_ports(tmp_path: Path, monkeypatch):
    mgr = _manager(tmp_path, monkeypatch, blackhole=True, owner=True)
    calls: list[str] = []

    def record(args):
        calls.append(" ".join(args))
        return CompletedProcess(args, 1 if args[2:3] == ["-C"] else 0, "", "")

    monkeypatch.setattr(mgr, "_house_interface", lambda: "eth0")
    monkeypatch.setattr(
        mgr, "_webui_ports", lambda: {"qbittorrent": 8081, "prowlarr": 9696}
    )
    monkeypatch.setattr(mgr, "_host_iptables", record)
    monkeypatch.setattr(mgr, "_host_ip6tables", record)
    mgr._apply_uid_reply_routing()
    marks = [row for row in calls if "--set-mark" in row and "-A" in row]
    assert marks
    for row in marks:
        assert "-p tcp -m multiport --dports 8081,9696" in row
    calls.clear()
    mgr._clear_uid_reply_routing()
    deletes = [row for row in calls if "--set-mark" in row]
    # Clearing also removes the unfiltered rule older builds installed.
    assert any("--dports" not in row for row in deletes)
    assert any("--dports 8081,9696" in row for row in deletes)


def test_openvpn_start_gate_fails_closed(tmp_path: Path, monkeypatch):
    """OpenVPN uses the same uid 910 kill switch: no tunnel or no kill switch means no start."""
    mgr = _manager(tmp_path, monkeypatch, blackhole=False, owner=False)
    mgr.settings.vpn_protocol = "openvpn"
    monkeypatch.delattr(mgr, "uses_uid_isolation")
    assert mgr.uses_uid_isolation()
    with pytest.raises(VpnIsolationError, match="kill switch"):
        mgr.assert_can_start_tunneled_app("qbittorrent")
    monkeypatch.setattr(mgr, "tunneled_apps_allowed", lambda: False)
    with pytest.raises(VpnIsolationError, match="tunnel must be up"):
        mgr.assert_can_start_tunneled_app("prowlarr")
