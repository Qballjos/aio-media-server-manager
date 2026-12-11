"""OpenVPN profiles must not run scripts or load code in the root tunnel daemon."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import core.vpn as vpn_mod
from core.settings import Settings
from core.vpn import (
    VpnManager,
    sanitize_openvpn_profile,
    save_vpn_config_text,
    select_vpn_config_path,
)

HOSTILE = """client
dev tun
remote vpn.example.net 1194
  script-security 2
up /tmp/evil.sh
--down "/tmp/evil.sh"
Route-Up /tmp/evil.sh
plugin /tmp/evil.so
management 0.0.0.0 7505
management-client-auth
iproute /tmp/evil
log-append /etc/passwd
config /tmp/other.ovpn
<connection>
remote backup.example.net 1194
tls-verify /tmp/evil.sh
</connection>
# up /tmp/commented.sh
<ca>
-----BEGIN CERTIFICATE-----
up
-----END CERTIFICATE-----
</ca>
auth-user-pass creds.txt
"""


def _settings(tmp_path: Path) -> Settings:
    cfg = Settings(
        config_dir=tmp_path / "config",
        download_dir=tmp_path / "dl",
        media_dir=tmp_path / "media",
        vpn_protocol="openvpn",
    )
    (cfg.config_dir / "vpn").mkdir(parents=True)
    return cfg


def test_sanitizer_drops_script_plugin_and_file_directives():
    cleaned, dropped = sanitize_openvpn_profile(HOSTILE)
    for name in (
        "script-security",
        "up",
        "down",
        "route-up",
        "plugin",
        "management",
        "management-client-auth",
        "iproute",
        "log-append",
        "config",
        "tls-verify",
    ):
        assert name in dropped
    lines = [line.strip() for line in cleaned.splitlines()]
    assert not any("evil" in line for line in lines)
    assert "remote vpn.example.net 1194" in lines
    assert "remote backup.example.net 1194" in lines
    assert "auth-user-pass creds.txt" in lines
    # Comments and inline certificate payloads are kept untouched.
    assert "# up /tmp/commented.sh" in lines
    assert lines[lines.index("-----BEGIN CERTIFICATE-----") + 1] == "up"


def test_saving_openvpn_profile_strips_and_reports(tmp_path: Path):
    cfg = _settings(tmp_path)
    warnings: list[str] = []
    dest = save_vpn_config_text(cfg, HOSTILE, protocol="openvpn", warnings=warnings)
    stored = dest.read_text(encoding="utf-8")
    assert "evil" not in stored
    assert "remote vpn.example.net 1194" in stored
    assert warnings and "script-security" in warnings[0]
    # Without a warnings list (wizard caller) the profile is still sanitized.
    dest = save_vpn_config_text(cfg, HOSTILE, protocol="openvpn")
    assert "evil" not in dest.read_text(encoding="utf-8")


def test_select_vpn_config_path_stays_in_vpn_directory(tmp_path: Path):
    cfg = _settings(tmp_path)
    inside = cfg.config_dir / "vpn" / "client.ovpn"
    inside.write_text("client\n")
    assert select_vpn_config_path(cfg, str(inside)) == inside.resolve()
    assert select_vpn_config_path(cfg, "client.ovpn") == inside.resolve()
    outside = tmp_path / "secret.txt"
    outside.write_text("x")
    for bad in (str(outside), "../../secret.txt", "missing.ovpn", "/etc/passwd"):
        with pytest.raises(ValueError):
            select_vpn_config_path(cfg, bad)


def test_openvpn_launch_uses_sanitized_copy_and_script_security_1(
    tmp_path: Path, monkeypatch
):
    cfg = _settings(tmp_path)
    profile = cfg.config_dir / "vpn" / "client.ovpn"
    # A profile written by an older build that never filtered directives.
    profile.write_text(HOSTILE, encoding="utf-8")
    cfg.vpn_config_path = profile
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
    result = mgr.start()
    assert result["status"] == "started"
    cmd = commands[-1]
    runtime = Path(cmd[cmd.index("--config") + 1])
    assert runtime != profile
    assert cmd[cmd.index("--cd") + 1] == str(profile.parent)
    assert cmd.index("--script-security") > cmd.index("--config")
    assert cmd[cmd.index("--script-security") + 1] == "1"
    assert "evil" not in runtime.read_text(encoding="utf-8")
    assert runtime.stat().st_mode & 0o777 == 0o600


def test_settings_api_restricts_path_and_reports_stripped_directives(
    tmp_path: Path, monkeypatch, setup_complete
):
    from api.routers import settings as settings_api
    from tests.test_settings_api import _client

    client, cfg = _client(tmp_path, monkeypatch)
    monkeypatch.setattr(settings_api, "_ensure_authenticated", lambda request: None)
    res = client.patch(
        "/api/settings",
        json={
            "vpn_protocol": "openvpn",
            "vpn_config_text": HOSTILE,
            "vpn_config_path": "client.ovpn",
        },
    )
    assert res.status_code == 200
    stored = cfg.config_dir / "vpn" / "client.ovpn"
    assert "evil" not in stored.read_text(encoding="utf-8")
    assert "script-security" in " ".join(res.json().get("notes", []))
    outside = tmp_path / "shadow"
    outside.write_text("x")
    rejected = client.patch("/api/settings", json={"vpn_config_path": str(outside)})
    assert rejected.status_code == 422
    assert cfg.vpn_config_path == stored.resolve()
    # Re-sending the current path (what the Settings form does) stays accepted.
    same = client.patch(
        "/api/settings", json={"vpn_config_path": str(cfg.vpn_config_path)}
    )
    assert same.status_code == 200
