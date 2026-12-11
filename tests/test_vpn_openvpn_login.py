"""OpenVPN profiles that prompt for a provider login (bare ``auth-user-pass``)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import core.crypto as crypto_mod
import core.vpn as vpn_mod
from core.vpn import (
    VpnManager,
    openvpn_needs_credentials,
    openvpn_remote_hosts,
    update_openvpn_credentials,
)
from tests.test_security_vpn_openvpn import _settings

PROFILE = (
    "client\ndev tun\nremote vpn.example.net 1194\nauth-user-pass\n<ca>\nCERT\n</ca>\n"
)


class FakeSecrets:
    def __init__(self):
        self.values: dict[str, str] = {}

    def get_secret(self, name, default=None):
        return self.values.get(name, default)

    def save_secret(self, name, value):
        self.values[name] = value

    def delete_secret(self, name):
        return self.values.pop(name, None) is not None


@pytest.fixture
def secrets(monkeypatch):
    fake = FakeSecrets()
    monkeypatch.setattr(crypto_mod, "secret_store", fake)
    return fake


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (PROFILE, True),
        ("client\nremote a 1194\n'auth-user-pass'\n", True),
        ("client\nremote a 1194\nauth-user-pass login.txt\n", False),
        (
            "client\nremote a 1194\nauth-user-pass\n<auth-user-pass>\nu\np\n</auth-user-pass>\n",
            False,
        ),
        ("client\nremote a 1194\n", False),
        ("client\n<ca>\nauth-user-pass\n</ca>\n", False),
    ],
)
def test_detects_profiles_that_prompt_for_a_login(text, expected):
    assert openvpn_needs_credentials(text) is expected


def test_remote_hosts():
    assert openvpn_remote_hosts(
        "remote A.example 1194\nremote b.example 443 tcp\n"
    ) == {"a.example", "b.example"}


def test_credentials_validation(secrets):
    with pytest.raises(ValueError):
        update_openvpn_credentials("user\nx", "pw")
    with pytest.raises(ValueError):
        update_openvpn_credentials("", "pw")  # no username saved yet
    update_openvpn_credentials("user", "pw")
    update_openvpn_credentials("", "")  # blank keeps
    assert vpn_mod.openvpn_credentials() == ("user", "pw")


def _launch(tmp_path: Path, monkeypatch):
    cfg = _settings(tmp_path)
    profile = cfg.config_dir / "vpn" / "client.ovpn"
    profile.write_text(PROFILE, encoding="utf-8")
    cfg.vpn_config_path = profile
    cfg.vpn_protocol = "openvpn"
    mgr = VpnManager(cfg)
    commands: list[list[str]] = []

    def fake_run(cmd, **_kwargs):
        commands.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(vpn_mod, "ensure_tun_device", lambda: None)
    monkeypatch.setattr(vpn_mod.shutil, "which", lambda name: f"/usr/sbin/{name}")
    monkeypatch.setattr(mgr, "_is_linux", lambda: False)
    monkeypatch.setattr(mgr, "status", lambda: {})
    monkeypatch.setattr(vpn_mod.subprocess, "run", fake_run)
    return mgr.start(), commands


def test_launch_without_saved_login_explains_what_to_do(tmp_path, monkeypatch, secrets):
    result, commands = _launch(tmp_path, monkeypatch)
    assert not commands
    assert "username and password" in str(result)


def test_launch_passes_login_in_private_file(tmp_path, monkeypatch, secrets):
    update_openvpn_credentials("user", "s3cret")
    result, commands = _launch(tmp_path, monkeypatch)
    assert result["status"] == "started"
    cmd = commands[-1]
    assert "s3cret" not in " ".join(cmd)
    auth = Path(cmd[cmd.index("--auth-user-pass") + 1])
    assert cmd.index("--auth-user-pass") > cmd.index("--config")
    assert auth.read_text(encoding="utf-8") == "user\ns3cret\n"
    assert auth.stat().st_mode & 0o777 == 0o600


def test_settings_api_saves_login_and_resets_password_for_new_server(
    tmp_path, monkeypatch, setup_complete, secrets
):
    from api.routers import settings as settings_api
    from tests.test_settings_api import _client

    client, _cfg = _client(tmp_path, monkeypatch)
    monkeypatch.setattr(settings_api, "_ensure_authenticated", lambda request: None)

    first = client.patch(
        "/api/settings", json={"vpn_protocol": "openvpn", "vpn_config_text": PROFILE}
    )
    assert first.status_code == 200
    assert "username and password" in " ".join(first.json().get("notes", []))
    body = client.get("/api/settings").json()
    assert body["vpn"]["openvpn_credentials_required"] is True
    assert body["vpn"]["openvpn_credentials_saved"] is False

    saved = client.patch(
        "/api/settings", json={"vpn_username": "user", "vpn_password": "s3cret"}
    )
    assert saved.status_code == 200
    assert "s3cret" not in saved.text
    assert (
        client.get("/api/settings").json()["vpn"]["openvpn_credentials_saved"] is True
    )

    # Same server: the login stays.
    client.patch(
        "/api/settings", json={"vpn_protocol": "openvpn", "vpn_config_text": PROFILE}
    )
    assert vpn_mod.openvpn_credentials() == ("user", "s3cret")

    # A profile for another server must not reuse the saved password.
    other = PROFILE.replace("vpn.example.net", "attacker.example")
    moved = client.patch(
        "/api/settings", json={"vpn_protocol": "openvpn", "vpn_config_text": other}
    )
    assert moved.status_code == 200
    assert vpn_mod.openvpn_credentials() is None
    assert "password was removed" in " ".join(moved.json().get("notes", []))


def test_pin_openvpn_remotes_replaces_hosts_outside_inline_blocks():
    from core.vpn_config import pin_openvpn_remotes

    text = "client\nremote VPN.example.net 1194 udp\n<ca>\nremote vpn.example.net 1\n</ca>\nremote other.example 443\n"
    pinned = pin_openvpn_remotes(text, {"vpn.example.net": "203.0.113.7"})
    assert "remote 203.0.113.7 1194 udp" in pinned
    assert "<ca>\nremote vpn.example.net 1\n</ca>" in pinned  # payload untouched
    assert "remote other.example 443" in pinned  # unresolved stays as written


def _linux_manager(tmp_path, monkeypatch, *, tunnel_up=True, route_error=None):
    update_openvpn_credentials("user", "s3cret")
    cfg = _settings(tmp_path)
    profile = cfg.config_dir / "vpn" / "client.ovpn"
    profile.write_text(PROFILE, encoding="utf-8")
    cfg.vpn_config_path = profile
    cfg.vpn_protocol = "openvpn"
    cfg.vpn_enabled = True
    mgr = VpnManager(cfg)
    commands: list[list[str]] = []
    calls: list[str] = []

    def fake_run(cmd, **_kwargs):
        commands.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(vpn_mod, "ensure_tun_device", lambda: None)
    monkeypatch.setattr(vpn_mod.shutil, "which", lambda name: f"/usr/sbin/{name}")
    monkeypatch.setattr(vpn_mod.subprocess, "run", fake_run)
    monkeypatch.setattr(vpn_mod.time, "sleep", lambda _s: None)
    monkeypatch.setattr(
        vpn_mod.vpn_dns_forwarder, "ensure", lambda _iface: calls.append("dns")
    )
    monkeypatch.setattr(mgr, "_is_linux", lambda: True)
    monkeypatch.setattr(mgr, "status", lambda: {})
    monkeypatch.setattr(
        mgr, "_resolve_openvpn_remotes", lambda: {"vpn.example.net": "203.0.113.7"}
    )
    monkeypatch.setattr(
        mgr, "_openvpn_runtime_dir", lambda: cfg.config_dir / "vpn" / ".run"
    )
    (cfg.config_dir / "vpn" / ".run").mkdir(parents=True, exist_ok=True)
    for name in (
        "_ensure_vpn_app_user",
        "_teardown_netns",
        "_clear_main_wireguard_routing",
        "_clear_uid_wireguard_routing",
        "_stop_openvpn_daemons",
        "prepare_tunneled_app",
        "_ensure_netns",
        "_apply_host_veth_guard",
        "_add_tunnel_default_routes",
    ):
        monkeypatch.setattr(mgr, name, lambda *a, _n=name, **k: calls.append(_n))
    monkeypatch.setattr(
        mgr, "_main_tunnel_interface_names", lambda: ["tunamm0"] if tunnel_up else []
    )
    monkeypatch.setattr(mgr, "_openvpn_daemon_alive", lambda: tunnel_up)

    def fake_routing():
        calls.append("uid_routing")
        return route_error

    monkeypatch.setattr(mgr, "_apply_uid_wireguard_routing", fake_routing)
    return mgr, commands, calls


def test_linux_launch_runs_in_main_namespace_with_uid_routing(
    tmp_path, monkeypatch, secrets
):
    mgr, commands, calls = _linux_manager(tmp_path, monkeypatch)
    result = mgr.start()
    assert result["status"] == "started", result
    assert mgr._cached_underlay_ips == ["203.0.113.7"]
    launch = next(c for c in commands if "--config" in c)
    # No network namespace, no veth NAT: the daemon runs where WireGuard does.
    assert launch[0].endswith("openvpn")
    assert not any(c[:2] == ["ip", "netns"] for c in commands)
    assert "_ensure_netns" not in calls and "_apply_host_veth_guard" not in calls
    # The daemon must not touch the house routes; uid 910 routing does the steering.
    for flag in ("--route-nopull", "--route-noexec"):
        assert flag in launch
    assert launch[launch.index("--dev") + 1] == "tunamm0"
    assert launch[launch.index("--script-security") + 1] == "1"
    assert launch.index("--script-security") > launch.index("--config")
    assert "--writepid" in launch and "--auth-user-pass" in launch
    runtime = Path(launch[launch.index("--config") + 1])
    assert "remote 203.0.113.7 1194" in runtime.read_text(encoding="utf-8")
    assert calls.index("uid_routing") < calls.index("dns")
    assert not any(c[:1] == ["pkill"] for c in commands)  # never a blanket kill


def test_linux_launch_fails_closed_when_tunnel_never_comes_up(
    tmp_path, monkeypatch, secrets
):
    mgr, _commands, calls = _linux_manager(tmp_path, monkeypatch, tunnel_up=False)
    result = mgr.start()
    assert result["status"] == "error"
    assert "did not bring the tunnel up" in result["detail"]
    assert "uid_routing" not in calls
    assert (
        calls.count("_stop_openvpn_daemons") == 2
    )  # before launch and after the failure


def test_linux_launch_stops_daemon_when_routing_fails(tmp_path, monkeypatch, secrets):
    mgr, _commands, calls = _linux_manager(
        tmp_path, monkeypatch, route_error="no table 200"
    )
    result = mgr.start()
    assert result["status"] == "error"
    assert result["detail"] == "no table 200"
    after = calls[calls.index("uid_routing") :]
    assert "_stop_openvpn_daemons" in after and "_clear_uid_wireguard_routing" in after
    assert "dns" not in calls


def test_openvpn_uses_uid_isolation_for_tunneled_apps(tmp_path, monkeypatch):
    cfg = _settings(tmp_path)
    cfg.vpn_enabled = True
    mgr = VpnManager(cfg)
    monkeypatch.setattr(mgr, "_is_linux", lambda: True)
    monkeypatch.setattr(mgr, "_ensure_vpn_app_user", lambda: None)
    monkeypatch.setattr(mgr, "_wrap_tunneled_resolv", lambda cmd: cmd)
    monkeypatch.setattr(vpn_mod.shutil, "which", lambda name: f"/usr/bin/{name}")
    assert mgr.isolation_mode() == "uid"
    assert not mgr.uses_netns_isolation()
    wrapped = mgr.wrap_isolated_command(["qbittorrent-nox"])
    assert wrapped[0] == "setpriv" and f"--reuid={vpn_mod.VPN_APP_UID}" in wrapped
    assert "netns" not in wrapped


def test_openvpn_tunnel_detection_ignores_other_tun_devices(tmp_path, monkeypatch):
    cfg = _settings(tmp_path)
    mgr = VpnManager(cfg)
    seen: list[list[str]] = []

    def fake_ip(args, *, up):
        seen.append(args)
        out = "7: tunamm0    inet 10.8.0.6/24 scope global tunamm0\n" if up else ""
        return subprocess.CompletedProcess(args, 0 if up else 1, out, "")

    monkeypatch.setattr(mgr, "_ip", lambda args: fake_ip(args, up=False))
    assert mgr._discover_main_tunnel_interfaces() == []
    monkeypatch.setattr(mgr, "_ip", lambda args: fake_ip(args, up=True))
    assert mgr._discover_main_tunnel_interfaces() == ["tunamm0"]
    assert all("tunamm0" in args for args in seen)  # never a generic tun* scan


def test_stop_only_ends_our_own_openvpn(tmp_path, monkeypatch):
    cfg = _settings(tmp_path)
    mgr = VpnManager(cfg)
    pidfile = cfg.config_dir / "vpn" / ".run" / "openvpn.pid"
    pidfile.parent.mkdir(parents=True, exist_ok=True)
    pidfile.write_text("4242\n")
    killed: list[int] = []
    monkeypatch.setattr(mgr, "_openvpn_pidfiles", lambda: [pidfile])
    monkeypatch.setattr(vpn_mod.os, "kill", lambda pid, sig: killed.append(pid))

    real_read = Path.read_text

    def fake_read(self, *a, **k):
        if str(self) == "/proc/4242/comm":
            return comm
        return real_read(self, *a, **k)

    monkeypatch.setattr(Path, "read_text", fake_read)
    comm = "bash\n"  # pid reused by something else: leave it alone
    mgr._stop_openvpn_daemons()
    assert killed == [] and not pidfile.exists()

    pidfile.write_text("4242\n")
    comm = "openvpn\n"
    mgr._stop_openvpn_daemons()
    assert killed == [4242]
