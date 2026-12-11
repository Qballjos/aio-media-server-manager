"""Integration writers must not follow symlinks that a PUID-owned app planted in its config dir."""

from __future__ import annotations

import stat
from pathlib import Path

import pytest

import core.integrations  # noqa: F401  (app import order; avoids a known cycle)
from core.integrations.hooks import write_neutarr_config
from core.integrations.sabnzbd import ensure_sabnzbd_public_access, write_bootstrap_ini
from core.storage import read_text_nofollow


@pytest.fixture
def secret(tmp_path: Path) -> Path:
    path = tmp_path / "secret.key"
    path.write_text("manager-secret\n", encoding="utf-8")
    path.chmod(0o644)
    return path


def test_read_text_nofollow_refuses_symlink(tmp_path: Path, secret: Path):
    link = tmp_path / "config.xml"
    link.symlink_to(secret)
    with pytest.raises(OSError):
        read_text_nofollow(link)


def test_sabnzbd_bootstrap_does_not_write_or_chmod_through_links(
    tmp_path: Path, secret: Path
):
    config = tmp_path / "sabnzbd"
    config.mkdir()
    ini = config / "sabnzbd.ini"
    ini.symlink_to(secret)
    write_bootstrap_ini(ini, port=8085, complete_dir="/c", incomplete_dir="/i")
    assert secret.read_text(encoding="utf-8") == "manager-secret\n"
    assert stat.S_IMODE(secret.stat().st_mode) == 0o644
    assert ensure_sabnzbd_public_access(config) is False
    assert stat.S_IMODE(secret.stat().st_mode) == 0o644

    dangling_target = tmp_path / "created-by-root"
    ini.unlink()
    ini.symlink_to(dangling_target)
    write_bootstrap_ini(ini, port=8085, complete_dir="/c", incomplete_dir="/i")
    assert not dangling_target.exists()


def test_neutarr_config_replaces_dangling_link_instead_of_following(tmp_path: Path):
    config = tmp_path / "neutarr"
    config.mkdir()
    outside = tmp_path / "outside.json"
    (config / "general.json").symlink_to(outside)
    (config / "sonarr.json").symlink_to(tmp_path / "outside-sonarr.json")
    write_neutarr_config(
        config,
        sonarr_url="http://127.0.0.1:8989",
        sonarr_key="k",
        radarr_url="",
        radarr_key="",
    )
    assert not outside.exists()
    assert not (tmp_path / "outside-sonarr.json").exists()
    assert not (config / "general.json").is_symlink()
    assert not (config / "sonarr.json").is_symlink()
