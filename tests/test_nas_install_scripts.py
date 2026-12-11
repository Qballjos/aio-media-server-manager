"""Run NAS setup scripts with temporary filesystems and fake platform commands."""

import os
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

import pytest

ROOT = Path(__file__).resolve().parents[1]


def compose_mounts(volume):
    text = (volume / "docker/aio-media-manager/docker-compose.yml").read_text()
    return [
        line.strip()[2:]
        for line in text.splitlines()
        if line.strip().startswith("- ") and ":/" in line
    ]


@pytest.fixture
def nas(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    scripts = {
        "id": 'case "$1" in -u) echo 0;; -g) echo 0;; *) echo admin;; esac',
        "chown": "exit 0",
        "synopkg": 'exit "${PACKAGE_STATUS:-0}"',
        "docker": 'exit "${DOCKER_STATUS:-0}"',
        "mountpoint": 'exit "${POOL_STATUS:-0}"',
        "curl": f'cat "{ROOT}/deploy/unraid/templates/aio-media-manager.xml"',
    }
    for name, body in scripts.items():
        p = bin_dir / name
        p.write_text("#!/bin/sh\n" + body + "\n")
        p.chmod(0o755)
    volume = tmp_path / "volume"
    volume.mkdir()
    (volume / "docker").mkdir()
    data = volume / "media" / "aio"
    data.mkdir(parents=True)
    env = dict(
        os.environ,
        PATH=f'{bin_dir}:{os.environ["PATH"]}',
        VOLUME=str(volume),
        DATA=str(data),
        PUID="99",
        PGID="100",
        CONFIG=str(volume / "config"),
        BACKUPS=str(volume / "backups"),
        TEMPLATE_DIR=str(volume / "templates"),
        SHARE_CONFIG_DIR=str(volume / "shares"),
        CACHE_ROOT=str(volume / "pool"),
        RC_DIR=str(volume / "rc.d"),
        TUN_MODULE=str(volume / "no-tun.ko"),
    )

    def run(platform, **overrides):
        return subprocess.run(
            ["sh", str(ROOT / f"deploy/{platform}/install.sh")],
            env=dict(env, **overrides),
            text=True,
            capture_output=True,
        )

    return volume, data, run


@pytest.mark.parametrize("failure", ["package", "daemon", "share"])
def test_synology_prerequisites_fail_before_creating_folders(nas, failure):
    volume, data, run = nas
    env = {}
    if failure == "package":
        env["PACKAGE_STATUS"] = "1"
    elif failure == "daemon":
        env["DOCKER_STATUS"] = "1"
    else:
        (volume / "docker").rmdir()
    result = run("synology", **env)
    assert result.returncode != 0
    assert "Container Manager" in result.stderr
    assert not (volume / "docker/aio-media-manager").exists()
    assert not (data / "downloads").exists()


def test_synology_optional_ssd_mounts_keep_library_and_torrents_on_data(nas):
    volume, data, run = nas
    ssd_share = volume / "ssd-downloads"
    ssd_share.mkdir()
    cache = ssd_share / "aio"
    result = run("synology", DOWNLOAD_CACHE=str(cache))
    assert result.returncode == 0, result.stderr
    mounts = compose_mounts(volume)
    assert f"{cache}/incomplete:/data/downloads/incomplete" in mounts
    assert f"{cache}/complete:/data/downloads/complete" in mounts
    assert f"{data}:/data" in mounts
    assert not any(
        ":/data/media" in m or ":/data/downloads/torrents" in m for m in mounts
    )
    assert (cache / "incomplete").is_dir()
    assert (cache / "complete").is_dir()


def test_synology_missing_ssd_share_does_not_get_created(nas):
    volume, _, run = nas
    result = run("synology", DOWNLOAD_CACHE=str(volume / "missing-share/aio"))
    assert result.returncode != 0
    assert not (volume / "missing-share").exists()
    assert not (volume / "docker/aio-media-manager").exists()


def test_synology_does_not_hide_existing_downloads(nas):
    volume, data, run = nas
    (volume / "ssd").mkdir()
    (data / "downloads/incomplete").mkdir(parents=True)
    active = data / "downloads/incomplete/active.part"
    active.write_text("preserve me")
    result = run("synology", DOWNLOAD_CACHE=str(volume / "ssd/aio"))
    assert result.returncode != 0
    assert active.read_text() == "preserve me"
    assert not (volume / "docker/aio-media-manager/docker-compose.yml").exists()


def test_synology_default_install_keeps_single_data_mount(nas):
    volume, data, run = nas
    result = run("synology")
    assert result.returncode == 0, result.stderr
    mounts = compose_mounts(volume)
    assert f"{data}:/data" in mounts
    assert not any(":/data/downloads/" in m for m in mounts)


def test_unraid_requires_mounted_pool_before_writing(nas):
    volume, _, run = nas
    result = run(
        "unraid",
        POOL_STATUS="1",
        CACHE_ROOT=str(volume / "pool"),
        TEMPLATE_DIR=str(volume / "templates"),
    )
    assert result.returncode != 0
    assert "pool" in result.stderr.lower()
    assert not (volume / "templates").exists()
    assert not (volume / "pool").exists()


def test_unraid_templates_stage_on_pool_and_preserve_media_mount():
    for name in ["deploy/unraid.xml", "deploy/unraid/templates/aio-media-manager.xml"]:
        root = ET.parse(ROOT / name).getroot()
        mounts = {
            n.attrib["Target"]: n.text
            for n in root.findall("Config")
            if n.attrib["Type"] == "Path"
        }
        assert mounts["/data"] == "/mnt/user/aio-media-manager"
        assert (
            mounts["/data/downloads/incomplete"]
            == "/mnt/cache/aio-download-cache/incomplete"
        )
        assert (
            mounts["/data/downloads/complete"]
            == "/mnt/cache/aio-download-cache/complete"
        )


def test_unraid_custom_pool_generates_template_and_pool_only_share(nas):
    volume, data, run = nas
    (volume / "pool").mkdir()
    result = run("unraid")
    assert result.returncode == 0, result.stderr
    root = ET.parse(volume / "templates/my-aio-media-manager.xml").getroot()
    mounts = {
        n.attrib["Target"]: n.text
        for n in root.findall("Config")
        if n.attrib["Type"] == "Path"
    }
    assert mounts["/data"] == str(data)
    assert mounts["/data/downloads/incomplete"] == str(
        volume / "pool/aio-download-cache/incomplete"
    )
    assert mounts["/data/downloads/complete"] == str(
        volume / "pool/aio-download-cache/complete"
    )
    config = (volume / "shares/aio-download-cache.cfg").read_text()
    assert 'shareUseCache="only"' in config
    assert 'shareCachePool="pool"' in config
    assert run("unraid").returncode == 0  # safe to prepare again


def test_unraid_refuses_to_hide_populated_downloads(nas):
    volume, data, run = nas
    (volume / "pool").mkdir()
    (data / "downloads/complete").mkdir(parents=True)
    active = data / "downloads/complete/movie.mkv"
    active.write_text("keep")
    result = run("unraid")
    assert result.returncode != 0
    assert active.read_text() == "keep"
    assert not (volume / "templates").exists()


def test_unraid_does_not_reconfigure_existing_cache_share(nas):
    volume, _, run = nas
    (volume / "pool").mkdir()
    (volume / "shares").mkdir()
    config = volume / "shares/aio-download-cache.cfg"
    config.write_text('shareUseCache="yes"\nshareCachePool="other"\n')
    result = run("unraid")
    assert result.returncode != 0
    assert 'shareCachePool="other"' in config.read_text()
    assert not (volume / "templates").exists()


@pytest.mark.parametrize("new_cache", ["", "different"])
def test_synology_rerun_cannot_silently_remove_or_change_ssd_mounts(nas, new_cache):
    volume, _, run = nas
    (volume / "ssd").mkdir()
    cache = volume / "ssd/aio"
    assert run("synology", DOWNLOAD_CACHE=str(cache)).returncode == 0
    compose = volume / "docker/aio-media-manager/docker-compose.yml"
    original = compose.read_text()
    requested = str(volume / "ssd/other") if new_cache else ""
    result = run("synology", DOWNLOAD_CACHE=requested)
    assert result.returncode != 0
    assert compose.read_text() == original


def test_synology_ssd_setup_can_be_prepared_again(nas):
    volume, _, run = nas
    (volume / "ssd").mkdir()
    env = dict(DOWNLOAD_CACHE=str(volume / "ssd/aio"))
    assert run("synology", **env).returncode == 0
    assert run("synology", **env).returncode == 0


def test_synology_missing_package_cannot_move_legacy_downloads(nas):
    volume, _, run = nas
    (volume / "homes/media").mkdir(parents=True)
    legacy = volume / "data/downloads/incomplete"
    legacy.mkdir(parents=True)
    active = legacy / "active.part"
    active.write_text("original")
    result = run("synology", PACKAGE_STATUS="1", DATA="", HOME_USER="media")
    assert result.returncode != 0
    assert active.read_text() == "original"
    assert not (volume / "homes/media/aio-media-manager").exists()


def test_unraid_custom_ownership_is_reflected_in_template(nas):
    volume, _, run = nas
    (volume / "pool").mkdir()
    result = run("unraid", PUID="1234", PGID="5678")
    assert result.returncode == 0, result.stderr
    root = ET.parse(volume / "templates/my-aio-media-manager.xml").getroot()
    values = {n.attrib["Target"]: n for n in root.findall("Config")}
    assert values["PUID"].text == values["PUID"].attrib["Default"] == "1234"
    assert values["PGID"].text == values["PGID"].attrib["Default"] == "5678"


def test_unraid_rerun_cannot_switch_staging_sources(nas):
    volume, _, run = nas
    (volume / "pool").mkdir()
    assert run("unraid").returncode == 0
    template = volume / "templates/my-aio-media-manager.xml"
    original = template.read_text()
    # Even if somebody updates the share configuration, don't hide the old
    # template's staging files by silently generating mounts for a new pool.
    config = volume / "shares/aio-download-cache.cfg"
    config.write_text('shareUseCache="only"\nshareCachePool="fast"\n')
    (volume / "fast").mkdir()
    result = run("unraid", CACHE_ROOT=str(volume / "fast"))
    assert result.returncode != 0
    assert template.read_text() == original


OLD_SYNOLOGY_COMPOSE = """# Generated by deploy/synology/install.sh — one AIO container only.
services:
  aio-media-manager:
    image: ghcr.io/qballjos/aio-media-server-manager:latest
    container_name: aio-media-manager
    restart: unless-stopped
    ports:
      - "8080:8080"
    volumes:
      - /volume1/docker/aio-media-manager/config:/config
    environment:
      PUID: "1026"
      TZ: UTC
    cap_add:
      - NET_ADMIN
      - SYS_MODULE
    privileged: true
    devices:
      - /dev/dri:/dev/dri
"""


def _migrate(platform, tmp_path, env):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for name, body in {
        "id": "echo 0",
        "docker": 'exit "${DOCKER_STATUS:-0}"',
        "modprobe": "exit 0",
    }.items():
        p = bin_dir / name
        p.write_text("#!/bin/sh\n" + body + "\n")
        p.chmod(0o755)
    defaults = {
        "RC_DIR": str(tmp_path / "rc.d"),
        "TUN_MODULE": str(tmp_path / "no-tun.ko"),
    }
    full = dict(
        os.environ,
        PATH=f'{bin_dir}:{os.environ["PATH"]}',
        RESTART="0",
        TUN_PATH=str(tmp_path / "no-tun"),
        **{**defaults, **env},
    )
    return subprocess.run(
        ["sh", str(ROOT / f"deploy/{platform}/migrate.sh")],
        env=full,
        text=True,
        capture_output=True,
    )


def test_synology_migration_drops_privileged_and_keeps_settings(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    compose = project / "docker-compose.yml"
    compose.write_text(OLD_SYNOLOGY_COMPOSE)

    result = _migrate("synology", tmp_path, {"PROJECT": str(project)})
    assert result.returncode == 0, result.stderr
    text = compose.read_text()
    assert "privileged: true\n" not in text.replace(
        "# Last resort if the VPN still fails: privileged: true\n", ""
    )
    assert "SYS_MODULE" not in text
    assert "      - NET_ADMIN\n      - SYS_ADMIN\n" in text
    assert 'net.ipv4.ip_forward: "1"' in text
    assert "    devices:\n      - /dev/dri:/dev/dri\n" in text
    assert (
        "/dev/net/tun:/dev/net/tun" not in text
    )  # a missing node must never block start
    assert text.count('      - "c 10:200 rwm"') == 1
    assert text.count("apparmor:unconfined") == 1
    assert '      - "8080:8080"' in text and 'PUID: "1026"' in text
    assert text.count('"6262:6262"') == 1
    assert list(project.glob("docker-compose.yml.bak-*"))

    # Running it again changes nothing.
    again = _migrate("synology", tmp_path, {"PROJECT": str(project)})
    assert again.returncode == 0, again.stderr
    assert compose.read_text() == text


def test_synology_migration_replaces_tun_mapping_with_cgroup_rule(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    compose = project / "docker-compose.yml"
    # An install migrated by an earlier script mapped the host node directly.
    compose.write_text(
        OLD_SYNOLOGY_COMPOSE.replace(
            "      - /dev/dri:/dev/dri\n", "      - /dev/net/tun:/dev/net/tun\n"
        )
    )
    result = _migrate("synology", tmp_path, {"PROJECT": str(project)})
    assert result.returncode == 0, result.stderr
    text = compose.read_text()
    assert "/dev/net/tun:/dev/net/tun" not in text and "    devices:" not in text
    assert '    device_cgroup_rules:\n      - "c 10:200 rwm"\n' in text
    assert "not supported on this NAS" in result.stdout


def test_synology_migration_refuses_custom_layouts(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    compose = project / "docker-compose.yml"
    original = OLD_SYNOLOGY_COMPOSE + "networks:\n  default: {}\n"
    compose.write_text(original)
    result = _migrate("synology", tmp_path, {"PROJECT": str(project)})
    assert result.returncode != 0
    assert compose.read_text() == original


OLD_UNRAID_TEMPLATE = """<?xml version="1.0"?>
<Container version="2">
  <Name>aio-media-manager</Name>
  <Privileged>true</Privileged>
  <ExtraParams>--cap-add=NET_ADMIN --cap-add=SYS_MODULE --memory=8g</ExtraParams>
  <Config Name="Intel/AMD GPU" Target="/dev/dri" Default="" Mode="rw" Description="" Type="Device" Display="advanced" Required="false" Mask="false">/dev/dri</Config>
</Container>
"""


def test_unraid_migration_drops_privileged_and_keeps_settings(tmp_path):
    template = tmp_path / "my-aio-media-manager.xml"
    template.write_text(OLD_UNRAID_TEMPLATE)

    result = _migrate("unraid", tmp_path, {"TEMPLATE": str(template)})
    assert result.returncode == 0, result.stderr
    root = ET.fromstring(template.read_text())
    assert root.findtext("Privileged") == "false"
    params = root.findtext("ExtraParams")
    assert "SYS_MODULE" not in params
    assert params.startswith(
        "--cap-add=NET_ADMIN --cap-add=SYS_ADMIN --sysctl net.ipv4.ip_forward=1"
    )
    assert "--memory=8g" in params
    targets = [c.get("Target") for c in root.findall("Config")]
    assert targets.count("/dev/net/tun") == 1 and "/dev/dri" in targets
    assert targets.count("6262") == 1
    assert list(tmp_path.glob("my-aio-media-manager.xml.bak-*"))

    once = template.read_text()
    again = _migrate("unraid", tmp_path, {"TEMPLATE": str(template)})
    assert again.returncode == 0, again.stderr
    assert template.read_text() == once


def test_unraid_migration_leaves_non_templates_alone(tmp_path):
    template = tmp_path / "my-aio-media-manager.xml"
    template.write_text("not a template\n")
    result = _migrate("unraid", tmp_path, {"TEMPLATE": str(template)})
    assert result.returncode != 0
    assert template.read_text() == "not a template\n"


def test_synology_migration_keeps_other_security_opts(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    compose = project / "docker-compose.yml"
    compose.write_text(
        OLD_SYNOLOGY_COMPOSE
        + "    security_opt:\n      - no-new-privileges:false\n      - apparmor:docker-default\n"
    )
    result = _migrate("synology", tmp_path, {"PROJECT": str(project)})
    assert result.returncode == 0, result.stderr
    text = compose.read_text()
    assert "      - no-new-privileges:false\n      - apparmor:unconfined\n" in text
    assert "docker-default" not in text and text.count("security_opt:") == 1
    again = _migrate("synology", tmp_path, {"PROJECT": str(project)})
    assert again.returncode == 0 and compose.read_text() == text


def test_synology_install_compose_is_unconfined_for_apparmor(nas):
    volume, _data, run = nas
    result = run("synology")
    assert result.returncode == 0, result.stderr
    text = (volume / "docker/aio-media-manager/docker-compose.yml").read_text()
    assert "    security_opt:\n      - apparmor:unconfined\n" in text
    assert "\n    privileged: true" not in text


def test_synology_migration_is_stable_without_devices(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    compose = project / "docker-compose.yml"
    compose.write_text(
        OLD_SYNOLOGY_COMPOSE.replace("    devices:\n      - /dev/dri:/dev/dri\n", "")
    )
    first = _migrate("synology", tmp_path, {"PROJECT": str(project)})
    assert first.returncode == 0, first.stderr
    once = compose.read_text()
    assert "    devices:" not in once and '"c 10:200 rwm"' in once
    second = _migrate("synology", tmp_path, {"PROJECT": str(project)})
    assert second.returncode == 0 and compose.read_text() == once


def test_synology_install_never_maps_host_tun(nas):
    volume, _data, run = nas
    result = run("synology")
    assert result.returncode == 0, result.stderr
    text = (volume / "docker/aio-media-manager/docker-compose.yml").read_text()
    assert "/dev/net/tun:/dev/net/tun" not in text
    assert '    device_cgroup_rules:\n      - "c 10:200 rwm"\n' in text


def test_synology_migration_installs_tun_boot_script_when_module_exists(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "docker-compose.yml").write_text(OLD_SYNOLOGY_COMPOSE)
    module = tmp_path / "tun.ko"
    module.write_text("")
    result = _migrate(
        "synology", tmp_path, {"PROJECT": str(project), "TUN_MODULE": str(module)}
    )
    assert result.returncode == 0, result.stderr
    boot = tmp_path / "rc.d" / "aio-media-manager-tun.sh"
    assert boot.stat().st_mode & 0o111
    text = boot.read_text()
    assert f"insmod {module}" in text and 'case "$1" in' in text
    check = subprocess.run(["sh", "-n", str(boot)], capture_output=True)
    assert check.returncode == 0


def test_synology_migration_skips_boot_script_without_module(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "docker-compose.yml").write_text(OLD_SYNOLOGY_COMPOSE)
    result = _migrate("synology", tmp_path, {"PROJECT": str(project)})
    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "rc.d" / "aio-media-manager-tun.sh").exists()


def test_synology_install_writes_tun_boot_script(nas):
    volume, _data, run = nas
    module = volume / "tun.ko"
    module.write_text("")
    result = run("synology", TUN_MODULE=str(module))
    assert result.returncode == 0, result.stderr
    assert (volume / "rc.d" / "aio-media-manager-tun.sh").exists()


def test_synology_migration_explains_driver_that_did_not_load(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "docker-compose.yml").write_text(OLD_SYNOLOGY_COMPOSE)
    module = tmp_path / "tun.ko"
    module.write_text("")  # present, but insmod cannot load it here
    result = _migrate(
        "synology", tmp_path, {"PROJECT": str(project), "TUN_MODULE": str(module)}
    )
    assert result.returncode == 0, result.stderr
    assert "could not be loaded right now" in result.stdout
    assert "not supported" not in result.stdout
